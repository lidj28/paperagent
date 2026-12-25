"""Paper Service - 论文爬取与管理服务

独立于 PaperAgentSystem，直接使用 SourceAdapter 进行爬取。
与 AssistantService/SkillService 保持一致的架构模式。
"""
import asyncio
import json as _json
import logging
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from src.services.database import get_database
from src.models.subscription import (
    generate_subscription_id,
    CrawlResult,
)

logger = logging.getLogger(__name__)


# ==================== 管道阶段定义（用于 analysis_pipeline_config 表 UI 展示） ====================

DEFAULT_PIPELINE_STAGES = [
    {
        "stage_key": "read",
        "stage_name": "论文阅读",
        "description": "Reader Agent 提取论文结构化信息 → ReadingNote",
        "stage_order": 1,
        "max_tokens": 4000,
        "temperature": 0.3,
    },
    {
        "stage_key": "analyze",
        "stage_name": "技术分析",
        "description": "Analyst Agent 深度分析 → TechnicalAnalysis",
        "stage_order": 2,
        "max_tokens": 4000,
        "temperature": 0.4,
    },
    {
        "stage_key": "critique",
        "stage_name": "批判评审",
        "description": "Critic Agent 审查分析 → CriticReport（可选）",
        "stage_order": 3,
        "max_tokens": 3000,
        "temperature": 0.3,
    },
    {
        "stage_key": "evaluate",
        "stage_name": "综合评估",
        "description": "Evaluator 聚合评分 → FinalEvaluation（纯数学，不调 LLM）",
        "stage_order": 4,
        "max_tokens": 0,
        "temperature": 0.0,
    },
]


class PaperService:
    """论文爬取与管理服务"""

    def __init__(self):
        self.db = get_database()
        self._adapters: dict = {}
        self._init_adapters()
        self._seed_default_subscription()
        self._seed_pipeline_config()

    # ==================== Adapter 初始化 ====================

    def _init_adapters(self):
        """初始化爬虫适配器（轻量级，无 LLM 依赖）"""
        adapter_classes = []
        try:
            from src.agents.crawlers import (
                ArxivAdapter,
                SemanticScholarAdapter,
                HuggingFaceAdapter,
                DBLPAdapter,
                OpenReviewAdapter,
                ACLAnthologyAdapter,
            )
            adapter_classes = [
                ArxivAdapter,
                SemanticScholarAdapter,
                HuggingFaceAdapter,
                DBLPAdapter,
                OpenReviewAdapter,
                ACLAnthologyAdapter,
            ]
        except ImportError as e:
            logger.warning(f"Failed to import crawler adapters: {e}")

        for AdapterClass in adapter_classes:
            try:
                adapter = AdapterClass()
                name = getattr(adapter, 'source_name', AdapterClass.__name__.lower())
                self._adapters[name] = adapter
                logger.debug(f"Loaded adapter: {name}")
            except Exception as e:
                logger.warning(f"Failed to init adapter {AdapterClass.__name__}: {e}")

        logger.info(f"PaperService initialized with {len(self._adapters)} adapters: {list(self._adapters.keys())}")

    def get_available_sources(self) -> list[dict]:
        """获取可用的数据源列表"""
        sources = []
        for name, adapter in self._adapters.items():
            sources.append({
                "name": name,
                "displayName": getattr(adapter, 'display_name', name),
                "isAvailable": getattr(adapter, 'is_available', True),
            })
        return sources

    # ==================== Subscription CRUD ====================

    def _seed_default_subscription(self):
        """首次运行时创建默认订阅"""
        existing = self.db.get_subscriptions()
        if existing:
            return

        default_sub = {
            'id': generate_subscription_id(),
            'name': 'AI 研究热点',
            'description': '追踪人工智能、大语言模型、机器学习领域的最新论文',
            'keywords': ['large language model', 'transformer', 'deep learning'],
            'sources': ['arxiv', 'semantic_scholar'],
            'arxiv_categories': ['cs.AI', 'cs.LG', 'cs.CL'],
            'crawl_frequency': 'daily',
            'max_results_per_source': 20,
            'enabled': True,
            'created_at': datetime.now().isoformat(),
        }
        self.db.add_subscription(default_sub)
        logger.info("Seeded default subscription: AI 研究热点")

    def _seed_pipeline_config(self):
        """确保分析管线配置与新管道对齐"""
        existing = self.db.get_analysis_pipeline_config()
        existing_keys = {s['stage_key'] for s in existing} if existing else set()
        new_keys = {s['stage_key'] for s in DEFAULT_PIPELINE_STAGES}

        # 插入/更新新阶段
        for stage in DEFAULT_PIPELINE_STAGES:
            if stage['stage_key'] not in existing_keys:
                self.db.upsert_analysis_stage_config(stage['stage_key'], stage)

        # 删除旧阶段
        old_keys = existing_keys - new_keys
        if old_keys:
            import sqlite3
            with sqlite3.connect(self.db.db_path) as conn:
                for key in old_keys:
                    conn.execute("DELETE FROM analysis_pipeline_config WHERE stage_key = ?", (key,))
                conn.commit()
            logger.info(f"Removed old pipeline stages: {old_keys}")

    def create_subscription(self, data: dict) -> Optional[dict]:
        """创建订阅"""
        sub_id = generate_subscription_id()
        sub_data = {
            'id': sub_id,
            'name': data.get('name', '未命名订阅'),
            'description': data.get('description', ''),
            'keywords': data.get('keywords', []),
            'sources': data.get('sources', ['arxiv']),
            'arxiv_categories': data.get('arxivCategories', data.get('arxiv_categories', [])),
            'crawl_frequency': data.get('crawlFrequency', data.get('crawl_frequency', 'daily')),
            'max_results_per_source': data.get('maxResultsPerSource', data.get('max_results_per_source', 20)),
            'enabled': data.get('enabled', True),
            'created_at': datetime.now().isoformat(),
        }
        if self.db.add_subscription(sub_data):
            return self.db.get_subscription(sub_id)
        return None

    def get_subscription(self, sub_id: str) -> Optional[dict]:
        """获取订阅"""
        return self.db.get_subscription(sub_id)

    def list_subscriptions(self) -> list[dict]:
        """列出所有订阅"""
        return self.db.get_subscriptions()

    def update_subscription(self, sub_id: str, updates: dict) -> Optional[dict]:
        """更新订阅"""
        # 支持 camelCase 和 snake_case
        normalized = {}
        for key, val in updates.items():
            if key == 'arxivCategories':
                normalized['arxiv_categories'] = val
            elif key == 'crawlFrequency':
                normalized['crawl_frequency'] = val
            elif key == 'maxResultsPerSource':
                normalized['max_results_per_source'] = val
            else:
                normalized[key] = val

        if self.db.update_subscription(sub_id, normalized):
            return self.db.get_subscription(sub_id)
        return None

    def delete_subscription(self, sub_id: str) -> bool:
        """删除订阅"""
        return self.db.delete_subscription(sub_id)

    # ==================== 爬取执行 ====================

    async def crawl_subscription(self, sub_id: str) -> CrawlResult:
        """按订阅配置爬取论文"""
        sub = self.db.get_subscription(sub_id)
        if not sub:
            return CrawlResult(errors=[f"Subscription {sub_id} not found"])

        start = time.time()
        sources = sub.get('sources', [])
        keywords = sub.get('keywords', [])
        max_per_source = sub.get('max_results_per_source', sub.get('maxResultsPerSource', 20))
        arxiv_categories = sub.get('arxiv_categories', sub.get('arxivCategories', []))

        all_papers = []
        errors = []
        sources_used = []

        for source_name in sources:
            adapter = self._adapters.get(source_name)
            if not adapter:
                errors.append(f"Adapter not found: {source_name}")
                continue

            if not getattr(adapter, 'is_available', True):
                errors.append(f"{source_name}: adapter disabled")
                continue

            # 检查熔断器状态
            from src.agents.crawlers.base_adapter import CircuitState
            circuit = getattr(adapter, '_circuit_state', CircuitState.CLOSED)
            if circuit == CircuitState.OPEN:
                errors.append(f"{source_name}: circuit breaker open (recent failures)")
                continue

            sources_used.append(source_name)

            # 如果有关键词则搜索，否则获取最新
            if keywords:
                for keyword in keywords:
                    try:
                        papers = await self._call_with_retry(
                            lambda kw=keyword: adapter.search(kw, max_results=max_per_source),
                            source_name,
                        )
                        all_papers.extend(papers)
                    except Exception as e:
                        errors.append(f"{source_name} search '{keyword}': {e}")
            else:
                try:
                    # 向适配器传递订阅级别的配置
                    kwargs = {"max_results": max_per_source}
                    if source_name == "arxiv" and arxiv_categories:
                        kwargs["categories"] = arxiv_categories
                    if source_name == "semantic_scholar":
                        days_back = sub.get('days_back')
                        if days_back:
                            kwargs["days_back"] = days_back
                    papers = await self._call_with_retry(
                        lambda kw=kwargs: adapter.fetch_latest(**kw),
                        source_name,
                    )
                    all_papers.extend(papers)
                except Exception as e:
                    errors.append(f"{source_name} fetch_latest: {e}")

        # 存储并去重
        stored_count, dup_count, stored_ids = self._store_papers(all_papers, subscription_id=sub_id)
        if stored_ids:
            download_stats = await self._download_pdfs_for_papers(stored_ids)
            if download_stats["failed"] > 0:
                errors.extend(download_stats["errors"][:5])

        # 更新订阅统计
        current_total = sub.get('total_papers_found', sub.get('totalPapersFound', 0))
        self.db.update_subscription(sub_id, {
            'last_crawl_at': datetime.now().isoformat(),
            'total_papers_found': current_total + stored_count,
        })

        duration = time.time() - start
        return CrawlResult(
            subscription_id=sub_id,
            papers_fetched=len(all_papers),
            papers_stored=stored_count,
            papers_duplicated=dup_count,
            paper_ids=stored_ids,
            sources_used=sources_used,
            errors=errors,
            duration_seconds=round(duration, 2),
        )

    async def crawl_all_enabled(self) -> list[CrawlResult]:
        """爬取所有启用的订阅（调度器入口）"""
        subs = self.db.get_subscriptions(enabled_only=True)
        results = []
        for sub in subs:
            try:
                result = await self.crawl_subscription(sub['id'])
                results.append(result)
            except Exception as e:
                logger.error(f"Error crawling subscription {sub['id']}: {e}")
                results.append(CrawlResult(
                    subscription_id=sub['id'],
                    errors=[str(e)],
                ))
        return results

    async def _call_with_retry(self, fn, source_name: str,
                               max_retries: int = 2, timeout: float = 30.0) -> list:
        """带重试和超时的适配器调用

        Args:
            fn: 零参数可调用，返回协程（每次重试会重新调用）
            source_name: 数据源名称（用于日志）
            max_retries: 最大重试次数
            timeout: 超时秒数
        """
        for attempt in range(max_retries + 1):
            try:
                result = await asyncio.wait_for(fn(), timeout=timeout)
                return result
            except asyncio.TimeoutError:
                logger.warning(f"{source_name}: timeout (attempt {attempt + 1}/{max_retries + 1})")
                if attempt < max_retries:
                    await asyncio.sleep(2 ** attempt)
                else:
                    raise TimeoutError(f"{source_name}: timed out after {max_retries + 1} attempts")
            except Exception as e:
                logger.warning(f"{source_name}: error (attempt {attempt + 1}): {e}")
                if attempt < max_retries:
                    await asyncio.sleep(2 ** attempt)
                else:
                    raise

    async def crawl_manual(self, sources: list[str] = None, max_results: int = 20) -> CrawlResult:
        """手动触发爬取（不绑定订阅）"""
        start = time.time()
        if not sources:
            # 默认只使用可用的适配器
            sources = [
                name for name, adapter in self._adapters.items()
                if getattr(adapter, 'is_available', True)
            ][:3]

        all_papers = []
        errors = []
        sources_used = []

        for source_name in sources:
            adapter = self._adapters.get(source_name)
            if not adapter:
                errors.append(f"Adapter not found: {source_name}")
                continue

            if not getattr(adapter, 'is_available', True):
                continue  # 静默跳过禁用的适配器

            # 检查熔断器状态
            from src.agents.crawlers.base_adapter import CircuitState
            circuit = getattr(adapter, '_circuit_state', CircuitState.CLOSED)
            if circuit == CircuitState.OPEN:
                errors.append(f"{source_name}: circuit breaker open")
                continue

            sources_used.append(source_name)
            try:
                papers = await self._call_with_retry(
                    lambda: adapter.fetch_latest(max_results=max_results),
                    source_name,
                )
                all_papers.extend(papers)
            except Exception as e:
                errors.append(f"{source_name}: {e}")

        stored_count, dup_count, stored_ids = self._store_papers(all_papers)
        if stored_ids:
            download_stats = await self._download_pdfs_for_papers(stored_ids)
            if download_stats["failed"] > 0:
                errors.extend(download_stats["errors"][:5])
        duration = time.time() - start

        return CrawlResult(
            papers_fetched=len(all_papers),
            papers_stored=stored_count,
            papers_duplicated=dup_count,
            paper_ids=stored_ids,
            sources_used=sources_used,
            errors=errors,
            duration_seconds=round(duration, 2),
        )

    async def download_pdfs_for_papers(self, paper_ids: list[str]) -> dict:
        """å…¬å¼€æ–¹æ³•ï¼šä¸ºæŒ‡å®šè®ºæ–‡ä¸‹è½½PDFå¹¶æå–å…¨æ–‡"""
        return await self._download_pdfs_for_papers(paper_ids)

    async def _download_pdfs_for_papers(self, paper_ids: list[str]) -> dict:
        """ä¸‹è½½PDFå¹¶æå–å…¨æ–‡ï¼ˆæ— LLMè°ƒç”¨ï¼‰"""
        if not paper_ids:
            return {"downloaded": 0, "skipped": 0, "failed": 0, "errors": []}

        from src.agents.pdf_specialist import PDFSpecialist

        specialist = PDFSpecialist()
        semaphore = asyncio.Semaphore(3)

        async def handle(paper_id: str) -> tuple[str, str | None]:
            row = self.db.get_paper(paper_id)
            if not row:
                return "failed", f"{paper_id}: not found"

            full_text = (row.get("full_text") or "").strip()
            if row.get("pdf_downloaded") and full_text:
                return "skipped", None

            pdf_local_path = row.get("pdf_local_path") or ""
            if pdf_local_path:
                try:
                    path = Path(pdf_local_path)
                    if path.exists():
                        extract = specialist.extract_text_from_pdf(path)
                        if extract.get("success") and extract.get("text"):
                            self.db.update_paper_pdf(paper_id, str(path), extract.get("text", ""))
                            return "downloaded", None
                except Exception as e:
                    return "failed", f"{paper_id}: local extract failed: {e}"

            pdf_url = row.get("pdf_url") or ""
            if not pdf_url:
                return "failed", f"{paper_id}: no pdf_url"

            title = row.get("title") or ""
            async with semaphore:
                try:
                    result = await specialist.download_and_extract(
                        url=pdf_url,
                        paper_id=paper_id,
                        title=title,
                    )
                except Exception as e:
                    return "failed", f"{paper_id}: {e}"

            if result.get("success"):
                self.db.update_paper_pdf(
                    paper_id,
                    result.get("pdf_path", ""),
                    result.get("full_text", ""),
                )
                return "downloaded", None

            return "failed", f"{paper_id}: {result.get('error', 'download failed')}"

        results = await asyncio.gather(*[handle(pid) for pid in paper_ids])
        stats = {"downloaded": 0, "skipped": 0, "failed": 0, "errors": []}
        for status, err in results:
            if status in stats:
                stats[status] += 1
            if err:
                stats["errors"].append(err)

        if stats["failed"]:
            logger.warning(f"PDF download failed for {stats['failed']} papers")

        return stats

    def _store_papers(self, papers: list, subscription_id: str = None) -> tuple[int, int, list[str]]:
        """存储论文到数据库，返回 (stored_count, duplicate_count, stored_paper_ids)

        支持跨源去重：通过 arXiv ID 和标题归一化识别同一篇论文
        """
        import re
        stored = 0
        duplicated = 0
        stored_ids: list[str] = []
        seen_ids: set[str] = set()  # 批次内去重
        seen_titles: set[str] = set()  # 批次内标题去重

        for paper in papers:
            paper_id = getattr(paper, 'id', '') or getattr(paper, 'arxiv_id', '')
            if not paper_id:
                continue

            # 批次内去重（ID）
            if paper_id in seen_ids:
                duplicated += 1
                continue
            seen_ids.add(paper_id)

            # 批次内去重（标题）
            from src.services.database import _normalize_title
            norm_title = _normalize_title(getattr(paper, 'title', ''))
            if norm_title and norm_title in seen_titles:
                duplicated += 1
                if subscription_id:
                    # 关联已有论文到订阅
                    existing = self.db.find_paper_by_normalized_title(getattr(paper, 'title', ''))
                    if existing:
                        self.db.add_subscription_paper(subscription_id, existing['id'])
                continue
            if norm_title:
                seen_titles.add(norm_title)

            # 检查 DB 中是否已存在 (按 paper_id)
            existing = self.db.get_paper(paper_id)
            if existing:
                duplicated += 1
                if subscription_id:
                    self.db.add_subscription_paper(subscription_id, paper_id)
                continue

            # 跨源去重：提取 arXiv ID，检查是否以其他源 ID 存在
            arxiv_id = self._extract_arxiv_id(paper)
            if arxiv_id and not paper_id.startswith("arxiv:"):
                canonical_id = f"arxiv:{arxiv_id}"
                if canonical_id in seen_ids or self.db.get_paper(canonical_id):
                    duplicated += 1
                    if subscription_id:
                        self.db.add_subscription_paper(subscription_id, canonical_id)
                    continue
                seen_ids.add(canonical_id)

            # 标题模糊去重（针对无 arXiv ID 的论文）
            if not arxiv_id and norm_title and len(norm_title) > 15:
                existing_by_title = self.db.find_paper_by_normalized_title(getattr(paper, 'title', ''))
                if existing_by_title:
                    duplicated += 1
                    if subscription_id:
                        self.db.add_subscription_paper(subscription_id, existing_by_title['id'])
                    continue

            # 获取 source，处理枚举
            source = getattr(paper, 'source', 'unknown')
            if hasattr(source, 'value'):
                source = source.value

            paper_data = {
                'id': paper_id,
                'title': getattr(paper, 'title', ''),
                'authors': getattr(paper, 'authors', []),
                'abstract': getattr(paper, 'abstract', ''),
                'source': str(source),
                'url': getattr(paper, 'url', ''),
                'pdf_url': getattr(paper, 'pdf_url', '') or '',
                'published_date': str(getattr(paper, 'published_date', '') or ''),
                'topics': getattr(paper, 'categories', [])[:5],
                'has_code': bool(getattr(paper, 'code_url', '')),
                'code_url': getattr(paper, 'code_url', '') or '',
                'citation_count': getattr(paper, 'citation_count', 0) or 0,
                'created_at': datetime.now().isoformat(),
                'venue': getattr(paper, 'venue', '') or '',
                'source_id': getattr(paper, 'source_id', '') or '',
                'status': 'discovered',
            }

            if self.db.add_paper(paper_data):
                stored += 1
                stored_ids.append(paper_id)
                if subscription_id:
                    self.db.add_subscription_paper(subscription_id, paper_id)

        return stored, duplicated, stored_ids

    @staticmethod
    def _extract_arxiv_id(paper) -> str | None:
        """从任意来源的论文中提取 arXiv ID（用于跨源去重）"""
        import re
        arxiv_pattern = re.compile(r'(\d{4}\.\d{4,5}(?:v\d+)?)')

        # 1. ID 本身包含 arXiv
        paper_id = getattr(paper, 'id', '') or ''
        if paper_id.startswith('arxiv:'):
            return paper_id.split(':', 1)[1]

        # 2. source_id 是 arXiv ID
        source_id = getattr(paper, 'source_id', '') or ''
        m = arxiv_pattern.match(source_id)
        if m:
            return m.group(1)

        # 3. PDF URL 包含 arXiv
        pdf_url = getattr(paper, 'pdf_url', '') or ''
        m = arxiv_pattern.search(pdf_url)
        if m:
            return m.group(1)

        # 4. URL 包含 arXiv
        url = getattr(paper, 'url', '') or ''
        m = arxiv_pattern.search(url)
        if m and 'arxiv' in url.lower():
            return m.group(1)

        return None

    # ==================== 论文查询 ====================

    def get_papers(self, limit: int = 20, offset: int = 0,
                   filter_type: str = "all", sort: str = "date",
                   search: str = "", reading_status: str = "") -> tuple[list[dict], int]:
        """获取论文列表 + 总数"""
        papers = self.db.get_papers(limit=limit, offset=offset,
                                    filter_type=filter_type, search=search, sort=sort, reading_status=reading_status)
        total = self.db.get_paper_count(filter_type, search=search, reading_status=reading_status)
        return papers, total

    def get_paper(self, paper_id: str) -> Optional[dict]:
        """获取单篇论文"""
        return self.db.get_paper(paper_id)

    def get_stats(self) -> dict:
        """获取统计数据"""
        return self.db.get_stats()

    def get_recommendations(self, limit: int = 10) -> list[dict]:
        """获取推荐论文（按评分排序的已分析论文）"""
        papers = self.db.get_papers(limit=limit, filter_type="all")
        analyzed = [p for p in papers if p.get('is_analyzed') and p.get('score')]
        analyzed.sort(key=lambda x: x.get('score', 0), reverse=True)
        return analyzed[:limit]

    def get_trending_topics(self, limit: int = 10) -> list[dict]:
        """获取热门主题"""
        stats = self.db.get_stats()
        return stats.get('trending_topics', [])[:limit]

    def get_recent_activity(self, limit: int = 10) -> list[dict]:
        """获取最近活动（最近爬取/分析的论文）"""
        papers, _ = self.get_papers(limit=limit, sort='date')
        activities = []
        for p in papers:
            if p.get('analyzed_at'):
                activities.append({
                    "type": "analyzed",
                    "paper_id": p['id'],
                    "title": p.get('title', ''),
                    "score": p.get('score'),
                    "time": p['analyzed_at'],
                })
            else:
                activities.append({
                    "type": "crawled",
                    "paper_id": p['id'],
                    "title": p.get('title', ''),
                    "source": p.get('source', ''),
                    "time": p.get('created_at', ''),
                })
        return activities

    # ==================== 管线配置管理 ====================

    def get_pipeline_config(self) -> list[dict]:
        """获取分析管线配置"""
        return self.db.get_analysis_pipeline_config()

    def update_stage_config(self, stage_key: str, data: dict) -> Optional[dict]:
        """更新阶段配置"""
        if self.db.upsert_analysis_stage_config(stage_key, data):
            return self.db.get_analysis_stage_config(stage_key)
        return None

    def update_stage_model(self, stage_key: str, provider_id: Optional[str], model_id: Optional[str]) -> bool:
        """更新阶段的 LLM 模型"""
        return self.db.update_analysis_stage_model(stage_key, provider_id, model_id)

    def get_analysis_logs(self, paper_id: str) -> list[dict]:
        """获取论文的分析阶段日志"""
        return self.db.get_analysis_stage_logs(paper_id)


# 全局单例
_paper_service: Optional[PaperService] = None


def get_paper_service() -> PaperService:
    """获取全局 PaperService 实例"""
    global _paper_service
    if _paper_service is None:
        _paper_service = PaperService()
    return _paper_service
