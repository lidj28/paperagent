"""Tests for unified Crawler (v2.0)"""
import pytest
from unittest.mock import AsyncMock, MagicMock

from src.agents.crawler import (
    Crawler,
    SourceAdapter,
    CrawlerConfig,
    FetchResult,
    create_default_crawler,
)
from src.agents.base import AgentRole
from src.models.paper import Paper, PaperSource


class MockAdapter:
    """Mock adapter for testing"""

    def __init__(self, source_name: str = "mock", papers: list[Paper] | None = None):
        self._source_name = source_name
        self._papers = papers or []

    @property
    def source_name(self) -> str:
        return self._source_name

    @property
    def display_name(self) -> str:
        return f"Mock {self._source_name}"

    @property
    def is_available(self) -> bool:
        return True

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        return self._papers[:max_results]

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        filtered = [p for p in self._papers if query.lower() in p.title.lower()]
        return filtered[:max_results]


def create_mock_paper(
    id: str,
    title: str,
    source: PaperSource = PaperSource.ARXIV,
) -> Paper:
    """Helper to create mock papers"""
    return Paper(
        id=id,
        title=title,
        authors=["Author 1"],
        abstract="Test abstract",
        source=source,
        source_id=id,
        url=f"https://example.com/{id}",
    )


class TestCrawlerBasics:
    """Test basic Crawler functionality"""

    def test_crawler_role(self):
        """Test that Crawler has correct role"""
        crawler = Crawler()
        assert crawler.role == AgentRole.CRAWLER

    def test_crawler_id(self):
        """Test crawler ID"""
        crawler = Crawler()
        assert crawler.id == "crawler"

    def test_register_adapter(self):
        """Test adapter registration"""
        crawler = Crawler()
        adapter = MockAdapter("test")
        crawler.register_adapter(adapter)

        assert "test" in crawler.adapters
        assert crawler.get_adapter("test") == adapter

    def test_unregister_adapter(self):
        """Test adapter unregistration"""
        crawler = Crawler()
        adapter = MockAdapter("test")
        crawler.register_adapter(adapter)

        assert crawler.unregister_adapter("test") is True
        assert "test" not in crawler.adapters
        assert crawler.unregister_adapter("nonexistent") is False

    def test_available_sources(self):
        """Test available sources list"""
        crawler = Crawler()
        crawler.register_adapter(MockAdapter("source1"))
        crawler.register_adapter(MockAdapter("source2"))

        sources = crawler.available_sources
        assert "source1" in sources
        assert "source2" in sources


class TestCrawlerFetch:
    """Test Crawler fetch operations"""

    @pytest.mark.asyncio
    async def test_fetch_latest_single_source(self):
        """Test fetching from single source"""
        papers = [
            create_mock_paper("1", "Paper 1"),
            create_mock_paper("2", "Paper 2"),
        ]
        # 禁用缓存避免干扰
        config = CrawlerConfig(enable_cache=False)
        crawler = Crawler(crawler_config=config)
        crawler.register_adapter(MockAdapter("test", papers))

        result = await crawler.fetch_latest(sources=["test"], limit=10)

        assert len(result) == 2
        assert result[0].title == "Paper 1"

    @pytest.mark.asyncio
    async def test_fetch_latest_multiple_sources(self):
        """Test fetching from multiple sources"""
        papers1 = [create_mock_paper("1", "Paper 1")]
        papers2 = [create_mock_paper("2", "Paper 2")]

        config = CrawlerConfig(enable_cache=False)
        crawler = Crawler(crawler_config=config)
        crawler.register_adapter(MockAdapter("source1", papers1))
        crawler.register_adapter(MockAdapter("source2", papers2))

        result = await crawler.fetch_latest(sources=["source1", "source2"])

        assert len(result) == 2

    @pytest.mark.asyncio
    async def test_fetch_with_invalid_source(self):
        """Test fetching with invalid source is ignored"""
        papers = [create_mock_paper("1", "Paper 1")]
        config = CrawlerConfig(enable_cache=False)
        crawler = Crawler(crawler_config=config)
        crawler.register_adapter(MockAdapter("valid", papers))

        result = await crawler.fetch_latest(sources=["valid", "invalid"])

        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_fetch_empty_sources(self):
        """Test fetching with no valid sources"""
        config = CrawlerConfig(enable_cache=False)
        crawler = Crawler(crawler_config=config)

        result = await crawler.fetch_latest(sources=["nonexistent"])

        assert len(result) == 0


class TestCrawlerSearch:
    """Test Crawler search operations"""

    @pytest.mark.asyncio
    async def test_search_basic(self):
        """Test basic search functionality"""
        papers = [
            create_mock_paper("1", "Machine Learning Paper"),
            create_mock_paper("2", "Deep Learning Study"),
            create_mock_paper("3", "Biology Research"),
        ]
        config = CrawlerConfig(enable_cache=False)
        crawler = Crawler(crawler_config=config)
        crawler.register_adapter(MockAdapter("test", papers))

        result = await crawler.fetch(query="learning", sources=["test"])

        assert len(result) == 2
        assert all("learning" in p.title.lower() for p in result)

    @pytest.mark.asyncio
    async def test_search_no_results(self):
        """Test search with no matches"""
        papers = [create_mock_paper("1", "Paper 1")]
        config = CrawlerConfig(enable_cache=False)
        crawler = Crawler(crawler_config=config)
        crawler.register_adapter(MockAdapter("test", papers))

        result = await crawler.fetch(query="nonexistent", sources=["test"])

        assert len(result) == 0


class TestCrawlerDeduplication:
    """Test Crawler deduplication"""

    @pytest.mark.asyncio
    async def test_dedup_by_title(self):
        """Test deduplication by title"""
        papers1 = [create_mock_paper("1", "Same Title")]
        papers2 = [create_mock_paper("2", "Same Title")]

        config = CrawlerConfig(enable_cache=False)
        crawler = Crawler(crawler_config=config)
        crawler.register_adapter(MockAdapter("source1", papers1))
        crawler.register_adapter(MockAdapter("source2", papers2))

        result = await crawler.fetch_latest(sources=["source1", "source2"])

        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_dedup_case_insensitive(self):
        """Test deduplication is case insensitive"""
        papers1 = [create_mock_paper("1", "Same Title")]
        papers2 = [create_mock_paper("2", "same title")]

        config = CrawlerConfig(enable_cache=False)
        crawler = Crawler(crawler_config=config)
        crawler.register_adapter(MockAdapter("source1", papers1))
        crawler.register_adapter(MockAdapter("source2", papers2))

        result = await crawler.fetch_latest(sources=["source1", "source2"])

        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_no_dedup_different_papers(self):
        """Test that different papers are not deduplicated"""
        papers1 = [create_mock_paper("1", "Unique Title 1")]
        papers2 = [create_mock_paper("2", "Unique Title 2")]

        config = CrawlerConfig(enable_cache=False)
        crawler = Crawler(crawler_config=config)
        crawler.register_adapter(MockAdapter("source1", papers1))
        crawler.register_adapter(MockAdapter("source2", papers2))

        result = await crawler.fetch_latest(sources=["source1", "source2"])

        assert len(result) == 2


class TestCrawlerConfig:
    """Test Crawler configuration"""

    def test_default_config(self):
        """Test default configuration"""
        config = CrawlerConfig()

        assert config.parallel_fetch is True
        assert config.dedup_by_title is True
        assert config.dedup_by_doi is True
        assert config.default_limit == 50

    def test_custom_config(self):
        """Test custom configuration"""
        config = CrawlerConfig(
            parallel_fetch=False,
            default_limit=100,
            default_sources=["arxiv"],
        )

        assert config.parallel_fetch is False
        assert config.default_limit == 100
        assert config.default_sources == ["arxiv"]

    @pytest.mark.asyncio
    async def test_config_affects_crawler(self):
        """Test that config affects crawler behavior"""
        config = CrawlerConfig(dedup_by_title=False, enable_cache=False)
        papers1 = [create_mock_paper("1", "Same Title")]
        papers2 = [create_mock_paper("2", "Same Title")]

        crawler = Crawler(crawler_config=config)
        crawler.register_adapter(MockAdapter("source1", papers1))
        crawler.register_adapter(MockAdapter("source2", papers2))

        result = await crawler.fetch_latest(sources=["source1", "source2"])

        # Without title dedup, both papers should be returned
        # (but DOI dedup is still on, so it depends on DOI)
        assert len(result) == 2


class TestCrawlerStats:
    """Test Crawler statistics"""

    @pytest.mark.asyncio
    async def test_fetch_stats(self):
        """Test fetch statistics collection"""
        papers = [create_mock_paper("1", "Paper 1")]
        config = CrawlerConfig(enable_cache=False)
        crawler = Crawler(crawler_config=config)
        crawler.register_adapter(MockAdapter("test", papers))

        await crawler.fetch_latest(sources=["test"])
        stats = crawler.get_fetch_stats()

        assert stats["total_fetches"] >= 1
        assert "test" in stats["by_source"]
        assert stats["by_source"]["test"]["success"] >= 1


class TestCrawlerProcessTask:
    """Test Crawler task processing"""

    @pytest.mark.asyncio
    async def test_process_fetch_latest_task(self):
        """Test processing fetch_latest task"""
        papers = [create_mock_paper("1", "Paper 1")]
        config = CrawlerConfig(enable_cache=False)
        crawler = Crawler(crawler_config=config)
        crawler.register_adapter(MockAdapter("test", papers))

        from src.models.message import Task

        task = Task(
            name="fetch",
            assigned_to="crawler",
            assigned_by="coordinator",
            input_data={"action": "fetch_latest", "sources": ["test"], "limit": 10},
        )

        result = await crawler.process_task(task)

        assert result["action"] == "fetch_latest"
        assert result["papers_count"] == 1
        assert result["confidence"] == 0.9

    @pytest.mark.asyncio
    async def test_process_search_task(self):
        """Test processing search task"""
        papers = [create_mock_paper("1", "ML Paper")]
        config = CrawlerConfig(enable_cache=False)
        crawler = Crawler(crawler_config=config)
        crawler.register_adapter(MockAdapter("test", papers))

        from src.models.message import Task

        task = Task(
            name="search",
            assigned_to="crawler",
            assigned_by="coordinator",
            input_data={
                "action": "search",
                "query": "ML",
                "sources": ["test"],
            },
        )

        result = await crawler.process_task(task)

        assert result["action"] == "search"
        assert result["query"] == "ML"
        assert result["papers_count"] == 1

    @pytest.mark.asyncio
    async def test_process_stats_task(self):
        """Test processing stats task"""
        config = CrawlerConfig(enable_cache=False)
        crawler = Crawler(crawler_config=config)

        from src.models.message import Task

        task = Task(
            name="stats",
            assigned_to="crawler",
            assigned_by="coordinator",
            input_data={"action": "stats"},
        )

        result = await crawler.process_task(task)

        assert result["action"] == "stats"
        assert "stats" in result
        assert result["confidence"] == 1.0


class TestFetchResult:
    """Test FetchResult model"""

    def test_fetch_result_creation(self):
        """Test FetchResult creation"""
        result = FetchResult(
            source="arxiv",
            papers=[],
            count=0,
            success=True,
            fetch_time=1.5,
        )

        assert result.source == "arxiv"
        assert result.success is True
        assert result.fetch_time == 1.5

    def test_fetch_result_with_error(self):
        """Test FetchResult with error"""
        result = FetchResult(
            source="arxiv",
            papers=[],
            count=0,
            success=False,
            error="Connection timeout",
        )

        assert result.success is False
        assert result.error == "Connection timeout"
