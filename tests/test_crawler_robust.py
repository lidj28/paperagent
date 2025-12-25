"""Tests for RobustAdapter and crawler robustness features"""
import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from aiohttp import ClientError, ClientResponseError

from src.agents.crawlers.base_adapter import RobustAdapter
from src.models.paper import Paper, PaperSource


class ConcreteRobustAdapter(RobustAdapter):
    """Concrete implementation for testing"""

    @property
    def source_name(self) -> str:
        return "test_adapter"

    @property
    def display_name(self) -> str:
        return "Test Adapter"

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        return []

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        return []


class TestRobustAdapterBasics:
    """Test basic RobustAdapter functionality"""

    def test_adapter_properties(self):
        """Test adapter properties"""
        adapter = ConcreteRobustAdapter()
        assert adapter.source_name == "test_adapter"
        assert adapter.display_name == "Test Adapter"
        assert adapter.is_available is True

    def test_default_headers(self):
        """Test default headers are set"""
        adapter = ConcreteRobustAdapter()
        headers = adapter.default_headers
        assert "User-Agent" in headers
        assert "PaperAgent" in headers["User-Agent"]
        assert "Accept" in headers

    def test_rate_limit_delay(self):
        """Test rate limit delay from settings"""
        adapter = ConcreteRobustAdapter()
        assert adapter.rate_limit_delay >= 0

    def test_max_retries(self):
        """Test max retries from settings"""
        adapter = ConcreteRobustAdapter()
        assert adapter.max_retries >= 1

    def test_request_timeout(self):
        """Test request timeout from settings"""
        adapter = ConcreteRobustAdapter()
        assert adapter.request_timeout > 0


class TestRobustAdapterStats:
    """Test adapter statistics"""

    def test_initial_stats(self):
        """Test initial statistics are zero"""
        adapter = ConcreteRobustAdapter()
        stats = adapter.get_stats()
        assert stats["request_count"] == 0
        assert stats["error_count"] == 0
        assert stats["error_rate"] == 0

    def test_stats_source_name(self):
        """Test stats include source name"""
        adapter = ConcreteRobustAdapter()
        stats = adapter.get_stats()
        assert stats["source"] == "test_adapter"


class TestRobustAdapterSession:
    """Test HTTP session management"""

    @pytest.mark.asyncio
    async def test_session_creation(self):
        """Test session is created on first request"""
        adapter = ConcreteRobustAdapter()
        assert adapter._session is None

        session = await adapter._get_session()
        assert session is not None
        assert not session.closed

        await adapter.close()

    @pytest.mark.asyncio
    async def test_session_reuse(self):
        """Test session is reused"""
        adapter = ConcreteRobustAdapter()

        session1 = await adapter._get_session()
        session2 = await adapter._get_session()

        assert session1 is session2

        await adapter.close()

    @pytest.mark.asyncio
    async def test_session_close(self):
        """Test session close"""
        adapter = ConcreteRobustAdapter()
        await adapter._get_session()

        await adapter.close()
        assert adapter._session is None

    @pytest.mark.asyncio
    async def test_context_manager(self):
        """Test async context manager"""
        async with ConcreteRobustAdapter() as adapter:
            session = await adapter._get_session()
            assert session is not None

        # Session should be closed after context exit
        assert adapter._session is None


class TestRobustAdapterRateLimit:
    """Test rate limiting"""

    @pytest.mark.asyncio
    async def test_rate_limit_wait(self):
        """Test rate limit waiting"""
        import time
        adapter = ConcreteRobustAdapter()

        # 模拟刚刚发出过请求
        adapter._last_request_time = time.time()

        start = time.time()
        await adapter._wait_for_rate_limit()
        elapsed = time.time() - start

        # Should have waited at least rate_limit_delay
        assert elapsed >= adapter.rate_limit_delay - 0.1  # Allow small tolerance

        await adapter.close()


class TestRobustAdapterRetry:
    """Test retry mechanism"""

    @pytest.mark.asyncio
    async def test_retry_on_timeout(self):
        """Test retry on timeout"""
        adapter = ConcreteRobustAdapter()

        with patch.object(adapter, '_get_session') as mock_session:
            mock_response = AsyncMock()
            mock_response.status = 200
            mock_response.headers = {"Content-Type": "application/json"}
            mock_response.json = AsyncMock(return_value={"data": "test"})

            # First call times out, second succeeds
            mock_context = AsyncMock()
            mock_context.__aenter__ = AsyncMock(side_effect=[
                asyncio.TimeoutError(),
                mock_response,
            ])
            mock_context.__aexit__ = AsyncMock(return_value=None)

            mock_session_obj = AsyncMock()
            mock_session_obj.request = MagicMock(return_value=mock_context)
            mock_session.return_value = mock_session_obj

            # Should succeed after retry
            status, data = await adapter._request_with_retry("http://test.com")
            assert status == 200
            assert data == {"data": "test"}

        await adapter.close()

    @pytest.mark.asyncio
    async def test_retry_on_server_error(self):
        """Test retry on 5xx server error"""
        adapter = ConcreteRobustAdapter()

        with patch.object(adapter, '_get_session') as mock_session:
            mock_response_500 = AsyncMock()
            mock_response_500.status = 500

            mock_response_200 = AsyncMock()
            mock_response_200.status = 200
            mock_response_200.headers = {"Content-Type": "application/json"}
            mock_response_200.json = AsyncMock(return_value={"success": True})

            mock_context = AsyncMock()
            mock_context.__aenter__ = AsyncMock(side_effect=[
                mock_response_500,
                mock_response_200,
            ])
            mock_context.__aexit__ = AsyncMock(return_value=None)

            mock_session_obj = AsyncMock()
            mock_session_obj.request = MagicMock(return_value=mock_context)
            mock_session.return_value = mock_session_obj

            status, data = await adapter._request_with_retry("http://test.com")
            assert status == 200

        await adapter.close()

    @pytest.mark.asyncio
    async def test_no_retry_on_403(self):
        """Test no retry on 403 Forbidden"""
        adapter = ConcreteRobustAdapter()

        with patch.object(adapter, '_get_session') as mock_session:
            mock_response = AsyncMock()
            mock_response.status = 403

            mock_context = AsyncMock()
            mock_context.__aenter__ = AsyncMock(return_value=mock_response)
            mock_context.__aexit__ = AsyncMock(return_value=None)

            mock_session_obj = AsyncMock()
            mock_session_obj.request = MagicMock(return_value=mock_context)
            mock_session.return_value = mock_session_obj

            status, data = await adapter._request_with_retry("http://test.com")
            assert status == 403
            assert data is None

            # Should only be called once (no retry)
            assert mock_session_obj.request.call_count == 1

        await adapter.close()


class TestRobustAdapterConvenienceMethods:
    """Test convenience methods"""

    @pytest.mark.asyncio
    async def test_request_json(self):
        """Test _request_json convenience method"""
        adapter = ConcreteRobustAdapter()

        with patch.object(adapter, '_request_with_retry') as mock_request:
            mock_request.return_value = (200, {"key": "value"})

            result = await adapter._request_json("http://test.com")
            assert result == {"key": "value"}

        await adapter.close()

    @pytest.mark.asyncio
    async def test_request_json_failure(self):
        """Test _request_json returns None on failure"""
        adapter = ConcreteRobustAdapter()

        with patch.object(adapter, '_request_with_retry') as mock_request:
            mock_request.side_effect = Exception("Network error")

            result = await adapter._request_json("http://test.com")
            assert result is None

        await adapter.close()

    @pytest.mark.asyncio
    async def test_request_text(self):
        """Test _request_text convenience method"""
        adapter = ConcreteRobustAdapter()

        with patch.object(adapter, '_request_with_retry') as mock_request:
            mock_request.return_value = (200, "<html>test</html>")

            result = await adapter._request_text("http://test.com")
            assert result == "<html>test</html>"

        await adapter.close()


class TestPDFDownloadRobustness:
    """Test PDF download robustness (integration with pdf_specialist)"""

    @pytest.mark.asyncio
    async def test_pdf_download_retry_logic(self):
        """Test that PDF download has retry logic"""
        from src.agents.pdf_specialist import PDFSpecialist
        from src.models.message import Task

        specialist = PDFSpecialist()

        # Create a task with invalid URL to test error handling
        task = Task(
            name="download_pdf",
            description="Test download",
            assigned_to="pdf_specialist",
            assigned_by="test",
            input_data={
                "url": "http://invalid-url-that-does-not-exist.test/paper.pdf",
                "paper_id": "test:123",
                "action": "download",
            },
        )

        result = await specialist.process_task(task)

        # Should fail gracefully with error message
        assert result.get("success") is False
        assert "error" in result

    @pytest.mark.asyncio
    async def test_pdf_download_no_url(self):
        """Test PDF download with no URL"""
        from src.agents.pdf_specialist import PDFSpecialist
        from src.models.message import Task

        specialist = PDFSpecialist()

        task = Task(
            name="download_pdf",
            description="Test download",
            assigned_to="pdf_specialist",
            assigned_by="test",
            input_data={
                "paper_id": "test:123",
                "action": "download",
            },
        )

        result = await specialist.process_task(task)

        assert result.get("success") is False
        assert "No URL provided" in result.get("error", "")


class TestCrawlerConfigRobustness:
    """Test crawler configuration for robustness"""

    def test_config_has_retry_settings(self):
        """Test that config includes retry settings"""
        from src.agents.crawler import CrawlerConfig

        config = CrawlerConfig()
        assert hasattr(config, 'max_retries')
        assert hasattr(config, 'retry_delay')
        assert hasattr(config, 'rate_limit_delay')
        assert config.max_retries >= 1
        assert config.retry_delay >= 0
        assert config.rate_limit_delay >= 0

    def test_config_has_cache_settings(self):
        """Test that config includes cache settings"""
        from src.agents.crawler import CrawlerConfig

        config = CrawlerConfig()
        assert hasattr(config, 'enable_cache')
        assert hasattr(config, 'cache_ttl_hours')

    def test_settings_has_crawler_config(self):
        """Test that settings includes crawler config"""
        from src.config import get_settings

        settings = get_settings()
        assert hasattr(settings.crawler, 'max_retries')
        assert hasattr(settings.crawler, 'request_delay')
        assert hasattr(settings.crawler, 'request_timeout')
