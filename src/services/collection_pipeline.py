"""论文采集管道服务 (Module C)

实现日更采集 -> 去重 -> PDF下载 -> 评分 -> 推荐 的完整闭环。

功能：
- C1: 默认源优先级配置 (arXiv -> OpenReview -> ACL)
- C2: 日更50 + PDF全下 + 价值评分 + 阈值推荐
- C3: 低价值优先清理 (与10GB预算绑定)
"""

import asyncio
import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field

from src.config import get_settings
from src.models.paper import Paper, PaperSource, PaperStatus

logger = logging.getLogger(__name__)


# =============================================================================
# C1: 源优先级配置
# =============================================================================

class SourcePriority(str, Enum):
    """数据源优先级"""
    PRIMARY = "primary"      # 主要源 (arXiv, OpenReview, ACL)
    SECONDARY = "secondary"  # 次要源 (SemanticScholar, DBLP)
    EXTENSION = "extension"  # 扩展源 (CVF, HuggingFace, PapersWithCode)


@dataclass
class SourceConfig:
    """单个数据源配置"""
    name: str
    priority: SourcePriority
    enabled: bool = True
    # arXiv 特定配置
    categories: list[str] = field(default_factory=list)
    # OpenReview 特定配置
    venues: list[str] = field(default_factory=list)
    accepted_only: bool = True
    # 通用配置
    max_results: int = 50
    lookback_days: int = 3


class CollectionConfig(BaseModel):
    """采集配置"""
    # 日更设置
    daily_limit: int = Field(default=50, description="日更上限")
    top_n: int = Field(default=10, description="Top-N推荐数量")
    lookback_days: int = Field(default=3, description="补抓天数")

    # 评分设置
    recommend_threshold: float = Field(default=70.0, description="推荐阈值 (0-100)")
    must_read_threshold: float = Field(default=85.0, description="必读阈值 (0-100)")

    # PDF下载设置
    download_pdf: bool = Field(default=True, description="是否下载PDF")
    download_top_n_only: bool = Field(default=False, description="仅下载Top-N的PDF")

    # 去重设置
    dedup_by_title: bool = Field(default=True)
    dedup_by_doi: bool = Field(default=True)
    dedup_by_arxiv_id: bool = Field(default=True)

    # 评分权重 (对应 plan 中的默认权重)
    score_weights: dict[str, float] = Field(default_factory=lambda: {
        "novelty": 0.20,           # 新颖性
        "potential_impact": 0.25,  # 潜在影响
        "technical_depth": 0.20,   # 技术深度
        "experimental": 0.15,      # 实验充分
        "reproducibility": 0.10,   # 可复现性
        "new_framework": 0.10,     # 新框架
    })


# 默认源配置 (按优先级: arXiv -> OpenReview -> ACL)
DEFAULT_SOURCE_CONFIGS: dict[str, SourceConfig] = {
    # 主要源 (Primary)
    "arxiv": SourceConfig(
        name="arxiv",
        priority=SourcePriority.PRIMARY,
        enabled=True,
        categories=["cs.CL", "cs.LG", "cs.AI", "stat.ML"],
        max_results=50,
        lookback_days=3,
    ),
    "openreview": SourceConfig(
        name="openreview",
        priority=SourcePriority.PRIMARY,
        enabled=True,
        venues=["ICLR", "NeurIPS", "ICML"],
        accepted_only=True,
        max_results=30,
        lookback_days=7,
    ),
    "acl_anthology": SourceConfig(
        name="acl_anthology",
        priority=SourcePriority.PRIMARY,
        enabled=True,
        venues=["ACL", "EMNLP", "NAACL", "EACL"],
        max_results=30,
        lookback_days=7,
    ),
    # 次要源 (Secondary)
    "semantic_scholar": SourceConfig(
        name="semantic_scholar",
        priority=SourcePriority.SECONDARY,
        enabled=False,  # 默认关闭，可手动启用
        max_results=30,
    ),
    "dblp": SourceConfig(
        name="dblp",
        priority=SourcePriority.SECONDARY,
        enabled=False,
        max_results=30,
    ),
    # 扩展源 (Extension)
    "cvf": SourceConfig(
        name="cvf",
        priority=SourcePriority.EXTENSION,
        enabled=False,
        venues=["CVPR", "ICCV", "ECCV"],
        max_results=20,
    ),
    "huggingface": SourceConfig(
        name="huggingface",
        priority=SourcePriority.EXTENSION,
        enabled=False,
        max_results=20,
    ),
}


def get_enabled_sources(priority: Optional[SourcePriority] = None) -> list[str]:
    """获取启用的数据源列表（按优先级排序）"""
    sources = []
    priority_order = [SourcePriority.PRIMARY, SourcePriority.SECONDARY, SourcePriority.EXTENSION]

    for p in priority_order:
        if priority is not None and p != priority:
            continue
        for name, config in DEFAULT_SOURCE_CONFIGS.items():
            if config.enabled and config.priority == p:
                sources.append(name)

    return sources


# =============================================================================
# C2: 采集管道
# =============================================================================

@dataclass
class CollectionResult:
    """采集结果"""
    total_fetched: int = 0
    total_after_dedup: int = 0
    total_scored: int = 0
    total_recommended: int = 0
    total_must_read: int = 0
    pdfs_downloaded: int = 0
    errors: list[str] = field(default_factory=list)
    duration_seconds: float = 0.0
    papers: list[dict] = field(default_factory=list)


class CollectionPipeline:
    """论文采集管道

    实现完整的采集闭环：
    1. 从多源获取论文
    2. 去重与合并
    3. 下载PDF
    4. 价值评分
    5. 输出推荐榜单
    """

    def __init__(self, config: Optional[CollectionConfig] = None):
        self.config = config or CollectionConfig()
        self.settings = get_settings()
        self._crawler = None
        self._evaluator = None
        self._pdf_specialist = None

    def _get_crawler(self):
        """懒加载 Crawler"""
        if self._crawler is None:
            from src.agents.crawler import Crawler, CrawlerConfig
            from src.agents.crawlers import (
                ArxivAdapter,
                OpenReviewAdapter,
                ACLAnthologyAdapter,
                SemanticScholarAdapter,
                DBLPAdapter,
                CVFAdapter,
            )

            crawler_config = CrawlerConfig(
                default_sources=get_enabled_sources(),
                default_limit=self.config.daily_limit,
                dedup_by_title=self.config.dedup_by_title,
                dedup_by_doi=self.config.dedup_by_doi,
            )
            self._crawler = Crawler(crawler_config=crawler_config)

            # 注册适配器
            adapters = {
                "arxiv": ArxivAdapter(),
                "openreview": OpenReviewAdapter(),
                "acl_anthology": ACLAnthologyAdapter(),
                "semantic_scholar": SemanticScholarAdapter(),
                "dblp": DBLPAdapter(),
                "cvf": CVFAdapter(),
            }
            for name, adapter in adapters.items():
                if name in get_enabled_sources():
                    self._crawler.register_adapter(adapter)

        return self._crawler

    def _get_evaluator(self):
        """懒加载 Evaluator"""
        if self._evaluator is None:
            from src.agents.evaluator import EvaluatorAgent
            self._evaluator = EvaluatorAgent()
        return self._evaluator

    def _get_pdf_specialist(self):
        """懒加载 PDFSpecialist"""
        if self._pdf_specialist is None:
            from src.agents.pdf_specialist import PDFSpecialist
            self._pdf_specialist = PDFSpecialist()
        return self._pdf_specialist

    async def run_daily_collection(
        self,
        sources: Optional[list[str]] = None,
        skip_pdf_download: bool = False,
        skip_scoring: bool = False,
    ) -> CollectionResult:
        """运行日更采集

        完整流程：
        1. 从配置的源获取最新论文
        2. 去重（按 title/DOI/arXiv ID）
        3. 下载 PDF（可选）
        4. 价值评分（可选）
        5. 输出推荐榜单

        Args:
            sources: 指定数据源列表，默认使用配置的启用源
            skip_pdf_download: 跳过 PDF 下载
            skip_scoring: 跳过评分

        Returns:
            CollectionResult 采集结果
        """
        start_time = datetime.now()
        result = CollectionResult()

        logger.info("Starting daily collection pipeline...")

        # Step 1: 获取论文
        try:
            sources = sources or get_enabled_sources()
            crawler = self._get_crawler()

            logger.info(f"Fetching papers from sources: {sources}")
            papers = await crawler.fetch_latest(
                sources=sources,
                limit=self.config.daily_limit,
            )
            result.total_fetched = len(papers)
            logger.info(f"Fetched {len(papers)} papers")

        except Exception as e:
            logger.error(f"Error fetching papers: {e}")
            result.errors.append(f"Fetch error: {str(e)}")
            return result

        # Step 2: 去重
        papers = self._deduplicate(papers)
        result.total_after_dedup = len(papers)
        logger.info(f"After deduplication: {len(papers)} papers")

        # Step 3: 存储到数据库
        from src.services.storage import get_storage_service
        storage = get_storage_service()

        for paper_dict in papers:
            try:
                paper = Paper(**paper_dict) if isinstance(paper_dict, dict) else paper_dict
                storage.add_paper(paper)
            except Exception as e:
                logger.warning(f"Error saving paper: {e}")

        # Step 4: 下载 PDF（可选）
        if not skip_pdf_download and self.config.download_pdf:
            pdf_count = await self._download_pdfs(papers)
            result.pdfs_downloaded = pdf_count

        # Step 5: 价值评分（可选）
        if not skip_scoring:
            scored_papers = await self._score_papers(papers)
            result.total_scored = len(scored_papers)

            # 计算推荐
            for paper in scored_papers:
                score = paper.get("value_score", 0)
                if score >= self.config.must_read_threshold:
                    result.total_must_read += 1
                elif score >= self.config.recommend_threshold:
                    result.total_recommended += 1

            result.papers = sorted(
                scored_papers,
                key=lambda p: p.get("value_score", 0),
                reverse=True
            )[:self.config.top_n]

        else:
            result.papers = papers[:self.config.top_n]

        # 计算耗时
        result.duration_seconds = (datetime.now() - start_time).total_seconds()

        logger.info(
            f"Collection complete: {result.total_fetched} fetched, "
            f"{result.total_after_dedup} unique, "
            f"{result.total_scored} scored, "
            f"{result.total_recommended} recommended, "
            f"{result.total_must_read} must-read, "
            f"in {result.duration_seconds:.1f}s"
        )

        return result

    def _deduplicate(self, papers: list[dict]) -> list[dict]:
        """去重论文列表"""
        seen_titles = set()
        seen_dois = set()
        seen_arxiv_ids = set()
        unique_papers = []

        for paper in papers:
            # 标题去重
            if self.config.dedup_by_title:
                title = paper.get("title", "").lower().strip()
                title_hash = hashlib.md5(title.encode()).hexdigest()
                if title_hash in seen_titles:
                    continue
                seen_titles.add(title_hash)

            # DOI 去重
            if self.config.dedup_by_doi:
                doi = paper.get("doi")
                if doi and doi in seen_dois:
                    continue
                if doi:
                    seen_dois.add(doi)

            # arXiv ID 去重
            if self.config.dedup_by_arxiv_id:
                arxiv_id = paper.get("arxiv_id") or paper.get("paper_id", "")
                if arxiv_id.startswith("arxiv:"):
                    arxiv_id = arxiv_id[6:]
                if arxiv_id and arxiv_id in seen_arxiv_ids:
                    continue
                if arxiv_id:
                    seen_arxiv_ids.add(arxiv_id)

            unique_papers.append(paper)

        return unique_papers

    async def _download_pdfs(self, papers: list[dict]) -> int:
        """下载论文 PDF"""
        pdf_specialist = self._get_pdf_specialist()
        downloaded = 0

        # 如果配置为仅下载 Top-N
        if self.config.download_top_n_only:
            papers = papers[:self.config.top_n]

        for paper in papers:
            try:
                pdf_url = paper.get("pdf_url")
                if not pdf_url:
                    continue

                paper_id = paper.get("paper_id") or paper.get("id")
                if not paper_id:
                    continue

                # 调用 PDF 专家下载
                success = await pdf_specialist.download_pdf(pdf_url, paper_id)
                if success:
                    downloaded += 1

            except Exception as e:
                logger.warning(f"Error downloading PDF for {paper.get('title', 'unknown')}: {e}")

        logger.info(f"Downloaded {downloaded} PDFs")
        return downloaded

    async def _score_papers(self, papers: list[dict]) -> list[dict]:
        """对论文进行价值评分"""
        evaluator = self._get_evaluator()
        scored_papers = []

        for paper in papers:
            try:
                # 调用评估器评分
                evaluation = await evaluator.evaluate_paper(paper)

                # 将 0-10 分转换为 0-100 分
                if evaluation:
                    original_score = evaluation.get("overall_score", 5.0)
                    value_score = original_score * 10  # 0-10 -> 0-100

                    paper["value_score"] = value_score
                    paper["dimension_scores"] = evaluation.get("dimension_scores", {})
                    paper["evaluation_reasons"] = evaluation.get("reasons", [])
                    paper["citations"] = evaluation.get("citations", [])

                    # 确定推荐级别
                    if value_score >= self.config.must_read_threshold:
                        paper["recommendation"] = "must_read"
                    elif value_score >= self.config.recommend_threshold:
                        paper["recommendation"] = "recommended"
                    else:
                        paper["recommendation"] = "optional"

                scored_papers.append(paper)

            except Exception as e:
                logger.warning(f"Error scoring paper {paper.get('title', 'unknown')}: {e}")
                paper["value_score"] = 50.0  # 默认中等分数
                paper["recommendation"] = "optional"
                scored_papers.append(paper)

        return scored_papers

    async def get_recommendations(
        self,
        min_score: Optional[float] = None,
        limit: Optional[int] = None,
    ) -> list[dict]:
        """获取推荐论文列表

        Args:
            min_score: 最低分数阈值，默认使用配置的 recommend_threshold
            limit: 返回数量限制，默认使用配置的 top_n

        Returns:
            按分数排序的推荐论文列表
        """
        min_score = min_score or self.config.recommend_threshold
        limit = limit or self.config.top_n

        from src.services.storage import get_storage_service
        storage = get_storage_service()

        # 获取所有论文
        all_papers = storage.get_recent_papers(days=self.config.lookback_days)

        # 过滤和排序
        recommended = [
            p for p in all_papers
            if p.get("value_score", 0) >= min_score
        ]
        recommended.sort(key=lambda p: p.get("value_score", 0), reverse=True)

        return recommended[:limit]


# =============================================================================
# C3: 存储清理服务
# =============================================================================

@dataclass
class CleanupResult:
    """清理结果"""
    pdfs_deleted: int = 0
    bytes_freed: int = 0
    papers_affected: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class StorageCleanupService:
    """存储清理服务

    实现 10GB 磁盘预算管理：
    - 按 value_score 升序删除低价值论文的 PDF
    - 保护：收藏/精读/被问答过/上传
    - 永久保留：metadata + 解析元素 + 已读/评分 + 评分结果
    """

    # 默认磁盘预算 10GB
    DEFAULT_BUDGET_BYTES = 10 * 1024 * 1024 * 1024

    def __init__(self, budget_bytes: Optional[int] = None):
        self.budget_bytes = budget_bytes or self.DEFAULT_BUDGET_BYTES
        self.settings = get_settings()

    def get_current_usage(self) -> int:
        """获取当前存储使用量（字节）"""
        data_dir = self.settings.data_dir
        total_size = 0

        if data_dir.exists():
            for file_path in data_dir.rglob("*"):
                if file_path.is_file():
                    try:
                        total_size += file_path.stat().st_size
                    except OSError:
                        pass

        return total_size

    def get_usage_report(self) -> dict[str, Any]:
        """获取使用报告"""
        current_usage = self.get_current_usage()
        return {
            "current_bytes": current_usage,
            "current_mb": current_usage / (1024 * 1024),
            "current_gb": current_usage / (1024 * 1024 * 1024),
            "budget_bytes": self.budget_bytes,
            "budget_gb": self.budget_bytes / (1024 * 1024 * 1024),
            "usage_percent": (current_usage / self.budget_bytes) * 100 if self.budget_bytes > 0 else 0,
            "remaining_bytes": max(0, self.budget_bytes - current_usage),
        }

    async def cleanup_if_needed(self, target_free_bytes: Optional[int] = None) -> CleanupResult:
        """如果超过预算则清理

        Args:
            target_free_bytes: 目标释放空间，默认释放到 80% 预算

        Returns:
            CleanupResult 清理结果
        """
        current_usage = self.get_current_usage()
        target_usage = target_free_bytes or int(self.budget_bytes * 0.8)

        if current_usage <= target_usage:
            logger.info(f"Storage usage {current_usage / (1024*1024*1024):.2f}GB is within budget")
            return CleanupResult()

        bytes_to_free = current_usage - target_usage
        logger.info(f"Need to free {bytes_to_free / (1024*1024):.1f}MB")

        return await self._cleanup_low_value_pdfs(bytes_to_free)

    async def _cleanup_low_value_pdfs(self, bytes_to_free: int) -> CleanupResult:
        """清理低价值论文的 PDF"""
        result = CleanupResult()

        from src.services.storage import get_storage_service
        from src.services.database import get_database

        storage = get_storage_service()
        db = get_database()

        # 获取所有论文，按 value_score 升序（低价值优先）
        papers = storage.get_all_papers()
        papers.sort(key=lambda p: p.get("value_score", 50))

        bytes_freed = 0
        for paper in papers:
            if bytes_freed >= bytes_to_free:
                break

            paper_id = paper.get("paper_id") or paper.get("id")
            if not paper_id:
                continue

            # 检查保护状态
            if self._is_protected(paper, db):
                continue

            # 删除 PDF 文件
            pdf_path = paper.get("pdf_path")
            if pdf_path:
                pdf_file = Path(pdf_path)
                if pdf_file.exists():
                    try:
                        file_size = pdf_file.stat().st_size
                        pdf_file.unlink()
                        bytes_freed += file_size
                        result.pdfs_deleted += 1
                        result.papers_affected.append(paper_id)

                        # 更新数据库状态
                        storage.update_paper(paper_id, {"pdf_downloaded": False, "pdf_path": None})

                        logger.info(f"Deleted PDF for {paper_id}, freed {file_size / 1024:.1f}KB")

                    except Exception as e:
                        result.errors.append(f"Error deleting {pdf_path}: {e}")

        result.bytes_freed = bytes_freed
        logger.info(f"Cleanup complete: deleted {result.pdfs_deleted} PDFs, freed {bytes_freed / (1024*1024):.1f}MB")

        return result

    def _is_protected(self, paper: dict, db) -> bool:
        """检查论文是否受保护"""
        paper_id = paper.get("paper_id") or paper.get("id")

        # 检查用户状态
        user_state = db.get_paper_user_state(paper_id)
        if user_state:
            # 收藏保护
            if user_state.get("is_favorited"):
                return True
            # 用户评分 >= 7 保护
            if (user_state.get("user_rating") or 0) >= 7:
                return True
            # 有笔记保护
            if user_state.get("notes"):
                return True

        # 上传的论文保护
        if paper.get("source") == "upload":
            return True

        # 精读过的论文保护
        from src.services.database import get_database
        db = get_database()
        lecture = db.get_lecture(paper_id)
        if lecture and lecture.get("status") == "completed":
            return True

        # 被问答过保护（检查是否有 PDF Chat 会话）
        sessions = db.get_pdf_chat_sessions_for_paper(paper_id) if hasattr(db, 'get_pdf_chat_sessions_for_paper') else []
        if sessions:
            return True

        return False


# =============================================================================
# 全局实例
# =============================================================================

_collection_pipeline: Optional[CollectionPipeline] = None
_cleanup_service: Optional[StorageCleanupService] = None


def get_collection_pipeline(config: Optional[CollectionConfig] = None) -> CollectionPipeline:
    """获取采集管道单例"""
    global _collection_pipeline
    if _collection_pipeline is None:
        _collection_pipeline = CollectionPipeline(config)
    return _collection_pipeline


def get_cleanup_service(budget_bytes: Optional[int] = None) -> StorageCleanupService:
    """获取清理服务单例"""
    global _cleanup_service
    if _cleanup_service is None:
        _cleanup_service = StorageCleanupService(budget_bytes)
    return _cleanup_service


__all__ = [
    # 配置
    "SourcePriority",
    "SourceConfig",
    "CollectionConfig",
    "DEFAULT_SOURCE_CONFIGS",
    "get_enabled_sources",
    # 采集管道
    "CollectionResult",
    "CollectionPipeline",
    "get_collection_pipeline",
    # 清理服务
    "CleanupResult",
    "StorageCleanupService",
    "get_cleanup_service",
]
