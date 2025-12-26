"""
Unified Crawler Agent (v2.0)

统一的论文采集Agent，管理多个数据源适配器。
替代原有的 Scout/Collector/Archivist 角色。
"""
import asyncio
import warnings
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from src.agents.base import Agent, AgentConfig, AgentRole
from src.models.paper import Paper
from src.models.message import Task


class SourceAdapter(ABC):
    """
    数据源适配器抽象基类

    所有数据源（arXiv, SemanticScholar, HuggingFace等）都应实现此接口。
    适配器负责与具体数据源交互，统一返回 Paper 对象。
    """

    @property
    @abstractmethod
    def source_name(self) -> str:
        """数据源名称（唯一标识）"""
        raise NotImplementedError

    @property
    def display_name(self) -> str:
        """数据源显示名称"""
        return self.source_name

    @property
    def is_available(self) -> bool:
        """数据源是否可用"""
        return True

    @abstractmethod
    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """
        获取最新论文

        Args:
            max_results: 最大返回数量

        Returns:
            论文列表
        """
        raise NotImplementedError

    @abstractmethod
    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """
        搜索论文

        Args:
            query: 搜索查询
            max_results: 最大返回数量

        Returns:
            论文列表
        """
        raise NotImplementedError

    async def get_paper(self, paper_id: str) -> Paper | None:
        """
        获取单篇论文详情（可选实现）

        Args:
            paper_id: 论文ID

        Returns:
            论文对象或None
        """
        return None


class CrawlerConfig(BaseModel):
    """Crawler配置"""
    default_sources: list[str] = Field(
        default_factory=lambda: ["arxiv", "semantic_scholar", "dblp", "openreview", "acl_anthology", "cvf"]
    )
    default_limit: int = 50
    parallel_fetch: bool = True
    max_parallel: int = 5
    dedup_by_title: bool = True
    dedup_by_doi: bool = True
    request_timeout: int = 30
    # 鲁棒性配置
    max_retries: int = 3
    retry_delay: float = 1.0
    rate_limit_delay: float = 1.0
    # 缓存配置
    enable_cache: bool = True
    cache_ttl_hours: int = 24


class FetchResult(BaseModel):
    """采集结果"""
    source: str
    papers: list[dict] = Field(default_factory=list)
    count: int = 0
    success: bool = True
    error: str | None = None
    fetch_time: float = 0.0


class Crawler(Agent):
    """
    统一的论文采集Agent (v2.0)

    管理多个数据源适配器，提供统一的论文采集接口。

    特性：
    - 多源并行采集
    - 自动去重
    - 相关性过滤
    - 错误容错

    使用示例：
    ```python
    crawler = Crawler()
    crawler.register_adapter(ArxivAdapter())
    crawler.register_adapter(SemanticScholarAdapter())

    # 获取最新论文
    papers = await crawler.fetch_latest(sources=["arxiv", "semantic_scholar"], limit=50)

    # 搜索论文
    papers = await crawler.fetch(query="transformer attention", sources=["arxiv"])
    ```
    """

    def __init__(
        self,
        config: AgentConfig | None = None,
        crawler_config: CrawlerConfig | None = None,
    ):
        super().__init__(
            agent_id="crawler",
            role=AgentRole.CRAWLER,
            config=config,
        )
        self.crawler_config = crawler_config or CrawlerConfig()
        self._adapters: dict[str, SourceAdapter] = {}
        self._fetch_history: list[FetchResult] = []

        # 初始化缓存（如果启用）
        self._cache = None
        if self.crawler_config.enable_cache:
            try:
                from src.services.cache import CrawlerCache
                self._cache = CrawlerCache(ttl_hours=self.crawler_config.cache_ttl_hours)
            except ImportError:
                pass

    @property
    def system_prompt(self) -> str:
        return """你是统一的论文采集Agent，负责从多个数据源获取和整合论文。

你的职责：
1. 管理多个数据源适配器（arXiv、SemanticScholar、HuggingFace等）
2. 并行获取论文并合并结果
3. 去重和相关性过滤
4. 返回高质量、去重后的论文列表

质量要求：
- 确保论文元数据完整（标题、作者、摘要）
- 去除重复论文（按标题或DOI）
- 按相关性评分排序
"""

    @property
    def adapters(self) -> dict[str, SourceAdapter]:
        """获取已注册的适配器"""
        return self._adapters.copy()

    @property
    def available_sources(self) -> list[str]:
        """获取可用的数据源列表"""
        return [
            name for name, adapter in self._adapters.items()
            if adapter.is_available
        ]

    def register_adapter(self, adapter: SourceAdapter) -> None:
        """
        注册数据源适配器

        Args:
            adapter: 数据源适配器实例
        """
        self._adapters[adapter.source_name] = adapter

    def unregister_adapter(self, source_name: str) -> bool:
        """
        注销数据源适配器

        Args:
            source_name: 数据源名称

        Returns:
            是否成功注销
        """
        if source_name in self._adapters:
            del self._adapters[source_name]
            return True
        return False

    def get_adapter(self, source_name: str) -> SourceAdapter | None:
        """获取指定的适配器"""
        return self._adapters.get(source_name)

    async def fetch_latest(
        self,
        sources: list[str] | None = None,
        limit: int | None = None,
    ) -> list[Paper]:
        """
        从多个数据源获取最新论文

        Args:
            sources: 数据源列表，None表示使用默认源
            limit: 每个源的最大获取数量

        Returns:
            去重后的论文列表
        """
        sources = sources or self.crawler_config.default_sources
        limit = limit or self.crawler_config.default_limit

        # 过滤可用的源
        valid_sources = [s for s in sources if s in self._adapters]
        if not valid_sources:
            return []

        # 并行获取
        if self.crawler_config.parallel_fetch:
            papers = await self._parallel_fetch_latest(valid_sources, limit)
        else:
            papers = await self._sequential_fetch_latest(valid_sources, limit)

        # 去重
        papers = self._deduplicate(papers)

        return papers

    async def fetch(
        self,
        query: str,
        sources: list[str] | None = None,
        limit: int | None = None,
    ) -> list[Paper]:
        """
        从多个数据源搜索论文

        Args:
            query: 搜索查询
            sources: 数据源列表
            limit: 每个源的最大获取数量

        Returns:
            去重后的论文列表
        """
        sources = sources or self.crawler_config.default_sources
        limit = limit or self.crawler_config.default_limit

        valid_sources = [s for s in sources if s in self._adapters]
        if not valid_sources:
            return []

        if self.crawler_config.parallel_fetch:
            papers = await self._parallel_search(valid_sources, query, limit)
        else:
            papers = await self._sequential_search(valid_sources, query, limit)

        papers = self._deduplicate(papers)

        return papers

    async def _parallel_fetch_latest(
        self,
        sources: list[str],
        limit: int
    ) -> list[Paper]:
        """并行获取最新论文"""
        tasks = []
        for source in sources:
            adapter = self._adapters[source]
            tasks.append(self._fetch_with_timing(adapter, "fetch_latest", limit))

        results = await asyncio.gather(*tasks, return_exceptions=True)

        all_papers = []
        for source, result in zip(sources, results):
            if isinstance(result, Exception):
                self._record_fetch_result(source, [], error=str(result))
            else:
                papers, fetch_time = result
                self._record_fetch_result(source, papers, fetch_time=fetch_time)
                all_papers.extend(papers)

        return all_papers

    async def _sequential_fetch_latest(
        self,
        sources: list[str],
        limit: int
    ) -> list[Paper]:
        """顺序获取最新论文"""
        all_papers = []
        for source in sources:
            adapter = self._adapters[source]
            try:
                papers, fetch_time = await self._fetch_with_timing(
                    adapter, "fetch_latest", limit
                )
                self._record_fetch_result(source, papers, fetch_time=fetch_time)
                all_papers.extend(papers)
            except Exception as e:
                self._record_fetch_result(source, [], error=str(e))

        return all_papers

    async def _parallel_search(
        self,
        sources: list[str],
        query: str,
        limit: int
    ) -> list[Paper]:
        """并行搜索论文"""
        tasks = []
        for source in sources:
            adapter = self._adapters[source]
            tasks.append(self._search_with_timing(adapter, query, limit))

        results = await asyncio.gather(*tasks, return_exceptions=True)

        all_papers = []
        for source, result in zip(sources, results):
            if isinstance(result, Exception):
                self._record_fetch_result(source, [], error=str(result))
            else:
                papers, fetch_time = result
                self._record_fetch_result(source, papers, fetch_time=fetch_time)
                all_papers.extend(papers)

        return all_papers

    async def _sequential_search(
        self,
        sources: list[str],
        query: str,
        limit: int
    ) -> list[Paper]:
        """顺序搜索论文"""
        all_papers = []
        for source in sources:
            adapter = self._adapters[source]
            try:
                papers, fetch_time = await self._search_with_timing(
                    adapter, query, limit
                )
                self._record_fetch_result(source, papers, fetch_time=fetch_time)
                all_papers.extend(papers)
            except Exception as e:
                self._record_fetch_result(source, [], error=str(e))

        return all_papers

    async def _fetch_with_timing(
        self,
        adapter: SourceAdapter,
        method: str,
        limit: int
    ) -> tuple[list[Paper], float]:
        """带计时和缓存的获取"""
        source = adapter.source_name
        cache_params = {"limit": limit}

        # 尝试从缓存获取
        if self._cache and method == "fetch_latest":
            cached = self._cache.get(source, method, cache_params)
            if cached is not None:
                # 从缓存重建 Paper 对象
                papers = [Paper(**p) for p in cached]
                return papers, 0.0  # 缓存命中，时间为 0

        # 实际获取
        start = datetime.now()
        if method == "fetch_latest":
            papers = await adapter.fetch_latest(limit)
        else:
            papers = []
        elapsed = (datetime.now() - start).total_seconds()

        # 保存到缓存
        if self._cache and papers:
            self._cache.set(source, method, cache_params, [p.model_dump() for p in papers])

        return papers, elapsed

    async def _search_with_timing(
        self,
        adapter: SourceAdapter,
        query: str,
        limit: int
    ) -> tuple[list[Paper], float]:
        """带计时和缓存的搜索"""
        source = adapter.source_name
        cache_params = {"query": query, "limit": limit}

        # 尝试从缓存获取
        if self._cache:
            cached = self._cache.get(source, "search", cache_params)
            if cached is not None:
                papers = [Paper(**p) for p in cached]
                return papers, 0.0

        # 实际搜索
        start = datetime.now()
        papers = await adapter.search(query, limit)
        elapsed = (datetime.now() - start).total_seconds()

        # 保存到缓存
        if self._cache and papers:
            self._cache.set(source, "search", cache_params, [p.model_dump() for p in papers])

        return papers, elapsed

    def _deduplicate(self, papers: list[Paper]) -> list[Paper]:
        """论文去重"""
        seen_titles: set[str] = set()
        seen_dois: set[str] = set()
        unique_papers = []

        for paper in papers:
            # 按DOI去重（如果Paper模型有doi字段）
            doi = getattr(paper, 'doi', None)
            if self.crawler_config.dedup_by_doi and doi:
                if doi in seen_dois:
                    continue
                seen_dois.add(doi)

            # 按标题去重（规范化）
            if self.crawler_config.dedup_by_title:
                normalized_title = paper.title.lower().strip()
                if normalized_title in seen_titles:
                    continue
                seen_titles.add(normalized_title)

            unique_papers.append(paper)

        return unique_papers

    def _record_fetch_result(
        self,
        source: str,
        papers: list[Paper],
        fetch_time: float = 0.0,
        error: str | None = None
    ) -> None:
        """记录采集结果"""
        result = FetchResult(
            source=source,
            papers=[p.model_dump() for p in papers],
            count=len(papers),
            success=error is None,
            error=error,
            fetch_time=fetch_time,
        )
        self._fetch_history.append(result)

        # 保留最近100条记录
        if len(self._fetch_history) > 100:
            self._fetch_history = self._fetch_history[-100:]

    def get_fetch_stats(self) -> dict[str, Any]:
        """获取采集统计"""
        stats: dict[str, Any] = {
            "total_fetches": len(self._fetch_history),
            "by_source": {},
        }

        for result in self._fetch_history:
            if result.source not in stats["by_source"]:
                stats["by_source"][result.source] = {
                    "total": 0,
                    "success": 0,
                    "failed": 0,
                    "papers": 0,
                    "avg_time": 0.0,
                }

            source_stats = stats["by_source"][result.source]
            source_stats["total"] += 1
            if result.success:
                source_stats["success"] += 1
                source_stats["papers"] += result.count
            else:
                source_stats["failed"] += 1

        return stats

    async def process_task(self, task: Task) -> dict[str, Any]:
        """处理采集任务"""
        action = task.input_data.get("action", "fetch_latest")
        sources = task.input_data.get("sources")
        limit = task.input_data.get("limit", self.crawler_config.default_limit)

        if action == "fetch_latest":
            papers = await self.fetch_latest(sources=sources, limit=limit)
            return {
                "action": action,
                "sources": sources or self.crawler_config.default_sources,
                "papers_count": len(papers),
                "papers": [p.model_dump() for p in papers],
                "confidence": 0.9 if papers else 0.5,
            }

        elif action == "search":
            query = task.input_data.get("query", "")
            papers = await self.fetch(query=query, sources=sources, limit=limit)
            return {
                "action": action,
                "query": query,
                "sources": sources or self.crawler_config.default_sources,
                "papers_count": len(papers),
                "papers": [p.model_dump() for p in papers],
                "confidence": 0.9 if papers else 0.5,
            }

        elif action == "stats":
            return {
                "action": action,
                "stats": self.get_fetch_stats(),
                "available_sources": self.available_sources,
                "confidence": 1.0,
            }

        return {"error": f"Unknown action: {action}", "confidence": 0.0}


# ==================== 适配器工厂 ====================

def create_default_crawler() -> Crawler:
    """
    创建带有默认适配器的Crawler

    Returns:
        配置好的Crawler实例
    """
    crawler = Crawler()

    # 延迟导入适配器，避免循环依赖
    try:
        from src.agents.crawlers.arxiv import ArxivAdapter
        crawler.register_adapter(ArxivAdapter())
    except ImportError:
        pass

    try:
        from src.agents.crawlers.semantic_scholar import SemanticScholarAdapter
        crawler.register_adapter(SemanticScholarAdapter())
    except ImportError:
        pass

    try:
        from src.agents.crawlers.huggingface import HuggingFaceAdapter
        crawler.register_adapter(HuggingFaceAdapter())
    except ImportError:
        pass

    try:
        from src.agents.crawlers.papers_with_code import PapersWithCodeAdapter
        crawler.register_adapter(PapersWithCodeAdapter())
    except ImportError:
        pass

    try:
        from src.agents.crawlers.dblp import DBLPAdapter
        crawler.register_adapter(DBLPAdapter())
    except ImportError:
        pass

    # 新数据源
    try:
        from src.agents.crawlers.openreview import OpenReviewAdapter
        crawler.register_adapter(OpenReviewAdapter())
    except ImportError:
        pass

    try:
        from src.agents.crawlers.acl_anthology import ACLAnthologyAdapter
        crawler.register_adapter(ACLAnthologyAdapter())
    except ImportError:
        pass

    try:
        from src.agents.crawlers.cvf import CVFAdapter
        crawler.register_adapter(CVFAdapter())
    except ImportError:
        pass

    return crawler


# ==================== 向后兼容 ====================

class BaseCrawlerAdapter(SourceAdapter):
    """
    将旧版 BaseCrawler 子类包装为 SourceAdapter

    用于向后兼容，允许现有的爬虫类作为适配器使用。
    """

    def __init__(self, legacy_crawler: Any):
        """
        Args:
            legacy_crawler: 旧版 BaseCrawler 实例
        """
        warnings.warn(
            f"使用 BaseCrawlerAdapter 包装 {type(legacy_crawler).__name__} 已废弃。"
            "请将爬虫迁移为 SourceAdapter 实现。",
            DeprecationWarning,
            stacklevel=2,
        )
        self._crawler = legacy_crawler

    @property
    def source_name(self) -> str:
        return self._crawler.source_name

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        return await self._crawler.fetch_latest(max_results)

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        return await self._crawler.search(query, max_results)
