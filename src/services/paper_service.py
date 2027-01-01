"""Paper Service - 论文爬取与管理服务

独立于 PaperAgentSystem，直接使用 SourceAdapter 进行爬取。
与 AssistantService/SkillService 保持一致的架构模式。
"""
import asyncio
import logging
import threading
from datetime import datetime
from functools import cached_property
from pathlib import Path
from typing import Optional

from src.services.database import PaperScope, get_database
from src.services.discovery import CollectionPlan, collect
from src.models.subscription import (
    generate_subscription_id,
    CrawlResult,
)

logger = logging.getLogger(__name__)


class PaperService:
    """论文爬取与管理服务"""

    def __init__(self):
        self.db = get_database()
        self._adapters: dict = {}
        self._init_adapters()

    # ==================== Adapter 初始化 ====================

    @cached_property
    def jobs(self):
        from src.services.paper_jobs import PaperJobs

        return PaperJobs(self)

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
                # DBLP must not issue ten extra Semantic Scholar requests for an
                # unselected source or replace a PDF with a fuzzy title match.
                adapter = AdapterClass(enrich_abstracts=False) if AdapterClass is DBLPAdapter else AdapterClass()
                name = getattr(adapter, 'source_name', AdapterClass.__name__.lower())
                self._adapters[name] = adapter
                logger.debug(f"Loaded adapter: {name}")
            except Exception as e:
                logger.warning(f"Failed to init adapter {AdapterClass.__name__}: {e}")

        logger.info(f"PaperService initialized with {len(self._adapters)} adapters: {list(self._adapters.keys())}")

    def source_enabled(self, name: str, saved: Optional[dict] = None) -> bool:
        """保留已有库的来源开关，未保存的来源使用启动配置。"""
        if saved is None:
            saved = self.db.general_settings().get("sources", {})
        return saved.get(name, getattr(self.db.settings.crawler, f"{name}_enabled", True))

    def adapter_available(self, name: str) -> bool:
        """区分适配器自身是否可用和用户的启用偏好。"""
        adapter = self._adapters.get(name)
        return adapter is not None and bool(getattr(adapter, 'is_available', True))

    def get_available_sources(self) -> list[dict]:
        """获取可用的数据源列表"""
        saved = self.db.general_settings().get("sources", {})
        sources = []
        for name, adapter in self._adapters.items():
            sources.append({
                "name": name,
                "displayName": getattr(adapter, 'display_name', name),
                "isAvailable": self.source_enabled(name, saved) and self.adapter_available(name),
            })
        return sources

    # ==================== Subscription CRUD ====================

    def create_subscription(self, data: dict) -> Optional[dict]:
        """创建订阅"""
        sub_id = generate_subscription_id()
        sub_data = {
            'id': sub_id,
            'name': data.get('name', '未命名订阅'),
            'description': data.get('description', ''),
            'keywords': data.get('keywords', []),
            'exclude': data.get('exclude', []),
            'pdf_only': data.get('pdf_only', False),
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

    async def crawl_subscription(self, sub_id: str, *, started_at: datetime | None = None) -> CrawlResult:
        """按订阅配置爬取论文"""
        sub = self.db.get_subscription(sub_id)
        if not sub:
            return CrawlResult(errors=[f"Subscription {sub_id} not found"])

        plan = CollectionPlan(
            sources=sub.get("sources", []),
            keywords=sub.get("keywords", []),
            exclude=sub.get("exclude", []),
            pdf_only=sub.get("pdf_only", False),
            max_results=sub.get("max_results_per_source", 20),
            arxiv_categories=sub.get("arxiv_categories", []),
        )
        started_at = started_at or datetime.now()
        result = await collect(self, plan, sub_id)
        if result.sources_used or result.papers_stored:
            self.db.update_subscription(sub_id, {
                "last_crawl_at": started_at.isoformat(),
                "total_papers_found": sub.get("total_papers_found", 0) + result.papers_stored,
            })
        return result

    @staticmethod
    def _is_due(sub: dict, now: datetime) -> bool:
        """Frequency is a minimum spacing, evaluated when the scheduler fires."""
        mode = sub.get("crawl_frequency", "daily")
        if mode == "manual" or not sub.get("enabled", True):
            return False
        try:
            last = datetime.fromisoformat(sub.get("last_crawl_at") or "")
        except ValueError:
            return True
        if last.tzinfo:
            last = last.astimezone().replace(tzinfo=None)
        if now.tzinfo:
            now = now.astimezone().replace(tzinfo=None)
        if mode in {"hourly", "twice_daily"}:
            # Cron has minute resolution. Source latency and event-loop jitter
            # must not turn an hourly task into a two-hour task.
            last = last.replace(second=0, microsecond=0)
            now = now.replace(second=0, microsecond=0)
            return (now - last).total_seconds() >= (3600 if mode == "hourly" else 43200)
        return (now.date() - last.date()).days >= (7 if mode == "weekly" else 1)

    async def crawl_all_enabled(self) -> list[CrawlResult]:
        """爬取所有启用的订阅（调度器入口）"""
        subs = self.db.get_subscriptions(enabled_only=True)
        results = []
        triggered_at = datetime.now()
        for sub in subs:
            if not self._is_due(sub, triggered_at):
                continue
            try:
                result = await self.crawl_subscription(sub['id'], started_at=triggered_at)
                results.append(result)
            except Exception as e:
                logger.error(f"Error crawling subscription {sub['id']}: {e}")
                results.append(CrawlResult(
                    subscription_id=sub['id'],
                    errors=[str(e)],
                ))
        return results

    async def crawl_manual(self, sources: list[str] | None = None, max_results: int = 20) -> CrawlResult:
        return await collect(self, CollectionPlan(sources=sources or ["arxiv"], max_results=max_results))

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
        rows = []
        for paper in papers:
            paper_id = getattr(paper, "id", "") or getattr(paper, "arxiv_id", "")
            if not paper_id or not (getattr(paper, "title", "") or "").strip():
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

            rows.append(paper_data)
        return self.db.store_discoveries(rows, subscription_id)

    # ==================== 论文查询 ====================

    def get_papers(self, limit: int = 20, offset: int = 0,
                   filter_type: str = "all", sort: str = "date",
                   search: str = "", *, source: str | None = None, min_score: float = 0,
                   topic: str | None = None, reading_status: str | None = None,
                   scope: PaperScope = PaperScope()) -> tuple[list[dict], int]:
        """获取论文列表 + 总数（列裁剪，不拖 full_text）"""
        from src.services.database import PAPER_LIST_COLUMNS
        filters = dict(filter_type=filter_type, search=search, source=source, min_score=min_score,
                       topic=topic, reading_status=reading_status, scope=scope)
        papers = self.db.get_papers(limit=limit, offset=offset, sort=sort, **filters,
                                    columns=PAPER_LIST_COLUMNS, include_status=True)
        total = self.db.get_paper_count(**filters)
        triage = self.db.get_paper_triage_batch([p["id"] for p in papers])
        for paper in papers:
            paper["triage"] = triage.get(paper["id"])
        return papers, total

    def get_paper_detail(self, paper_id: str) -> tuple[dict | None, dict | None]:
        paper = self.db.get_paper(paper_id)
        if not paper:
            return None, None
        paper.pop("full_text", None)
        return paper, self.db.get_paper_triage(paper_id)

    def get_paper(self, paper_id: str) -> Optional[dict]:
        """获取单篇论文"""
        return self.db.get_paper(paper_id)

    def get_stats(self) -> dict:
        """获取统计数据"""
        return self.db.get_stats()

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

    # ==================== 历史分析记录（只读） ====================
    # 旧五阶段管线已删，这些表不再写入，但存量记录仍要能查

    def get_analysis_logs(self, paper_id: str) -> list[dict]:
        """获取论文的分析阶段日志"""
        return self.db.get_analysis_stage_logs(paper_id)


# 全局单例
_paper_service: Optional[PaperService] = None
_paper_service_lock = threading.Lock()


def get_paper_service() -> PaperService:
    """获取全局 PaperService 实例"""
    global _paper_service
    if _paper_service is None:
        with _paper_service_lock:
            if _paper_service is None:
                _paper_service = PaperService()
    return _paper_service
