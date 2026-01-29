"""Tests for LLM special capabilities (Images, Rerank).

Run with: python -m pytest tests/test_llm_special_caps.py -q
"""
import json
import pytest
import httpx
from unittest.mock import MagicMock

from src.services.llm_adapters.llm_images import (
    ImageGenerator,
    ImageGenerateRequest,
    ImageGeneratorError,
)
from src.services.llm_adapters.llm_rerank import (
    RerankService,
    RerankRequest,
    RerankServiceError,
)


# =============================================================================
# Mock Transport for httpx
# =============================================================================

class MockTransport(httpx.AsyncBaseTransport):
    """Mock transport for testing httpx async client."""

    def __init__(self, response_data: dict, status_code: int = 200):
        self.response_data = response_data
        self.status_code = status_code
        self.last_request: httpx.Request | None = None

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.last_request = request
        return httpx.Response(
            status_code=self.status_code,
            json=self.response_data,
        )


def mock_client_factory(transport: MockTransport):
    """Create a factory that returns a client with the mock transport."""
    def factory():
        return httpx.AsyncClient(transport=transport)
    return factory


# =============================================================================
# OpenAI Images Tests
# =============================================================================

class TestImageGenerator:
    """Tests for ImageGenerator."""

    @pytest.mark.asyncio
    async def test_generate_success(self):
        """Test successful image generation."""
        # Mock response
        mock_response = {
            "created": 1700000000,
            "data": [
                {
                    "url": "https://oaidalleapiprodscus.blob.core.windows.net/test-image.png",
                    "revised_prompt": "A fluffy white cat sitting on a windowsill"
                }
            ]
        }
        transport = MockTransport(mock_response)

        gen = ImageGenerator(
            api_key="sk-test-key",
            http_client_factory=mock_client_factory(transport)
        )

        result = await gen.generate(
            prompt="A white cat",
            model="dall-e-3",
            size="1024x1024",
            n=1,
            response_format="url"
        )

        # Verify result
        assert result.success
        assert result.error is None
        assert len(result.images) == 1
        assert result.images[0].url == mock_response["data"][0]["url"]
        assert result.images[0].revised_prompt == mock_response["data"][0]["revised_prompt"]
        assert result.created == mock_response["created"]

        # Verify request
        assert transport.last_request is not None
        assert "/v1/images/generations" in str(transport.last_request.url)
        assert "Bearer sk-test-key" in transport.last_request.headers.get("authorization", "")

    @pytest.mark.asyncio
    async def test_generate_failure_api_error(self):
        """Test image generation API error handling."""
        # Mock error response
        mock_error = {
            "error": {
                "message": "Invalid API key provided",
                "type": "invalid_request_error",
                "code": "invalid_api_key"
            }
        }
        transport = MockTransport(mock_error, status_code=401)

        gen = ImageGenerator(
            api_key="sk-invalid-key",
            http_client_factory=mock_client_factory(transport)
        )

        with pytest.raises(ImageGeneratorError) as exc_info:
            await gen.generate(prompt="A cat")

        assert exc_info.value.status_code == 401
        assert "Invalid API key" in str(exc_info.value)
        # Ensure API key is not in error message
        assert "sk-invalid-key" not in str(exc_info.value)

    def test_generate_missing_api_key(self):
        """Test that missing API key raises error."""
        with pytest.raises(ValueError, match="API key is required"):
            ImageGenerator(api_key="")

    @pytest.mark.asyncio
    async def test_generate_b64_response(self):
        """Test image generation with base64 response."""
        mock_response = {
            "created": 1700000000,
            "data": [
                {
                    "b64_json": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
                    "revised_prompt": "A simple test image"
                }
            ]
        }
        transport = MockTransport(mock_response)

        gen = ImageGenerator(
            api_key="sk-test",
            http_client_factory=mock_client_factory(transport)
        )

        result = await gen.generate(
            prompt="Test",
            response_format="b64_json"
        )

        assert result.success
        assert result.images[0].b64_json is not None
        assert result.images[0].url is None


# =============================================================================
# Jina Rerank Tests
# =============================================================================

class TestRerankService:
    """Tests for RerankService."""

    @pytest.mark.asyncio
    async def test_rerank_success(self):
        """Test successful document reranking."""
        # Mock response
        mock_response = {
            "model": "jina-reranker-v2-base-multilingual",
            "results": [
                {
                    "index": 0,
                    "relevance_score": 0.95,
                    "document": {"text": "Machine learning is a type of AI"}
                },
                {
                    "index": 2,
                    "relevance_score": 0.82,
                    "document": {"text": "Neural networks can learn patterns"}
                },
                {
                    "index": 1,
                    "relevance_score": 0.12,
                    "document": {"text": "Python is a programming language"}
                }
            ],
            "usage": {
                "total_tokens": 100
            }
        }
        transport = MockTransport(mock_response)

        service = RerankService(
            api_key="jina_test_key",
            http_client_factory=mock_client_factory(transport)
        )

        result = await service.rerank(
            query="What is machine learning?",
            documents=[
                "Machine learning is a type of AI",
                "Python is a programming language",
                "Neural networks can learn patterns"
            ],
            top_n=3
        )

        # Verify result
        assert result.success
        assert result.error is None
        assert len(result.results) == 3
        assert result.results[0].relevance_score == 0.95
        assert result.results[0].index == 0
        assert result.model == "jina-reranker-v2-base-multilingual"

        # Verify top indices
        top_indices = result.top_indices()
        assert top_indices == [0, 2, 1]  # Sorted by relevance

        # Verify request
        assert transport.last_request is not None
        assert "/v1/rerank" in str(transport.last_request.url)
        assert "Bearer jina_test_key" in transport.last_request.headers.get("authorization", "")

    @pytest.mark.asyncio
    async def test_rerank_failure_api_error(self):
        """Test rerank API error handling."""
        # Mock error response
        mock_error = {
            "detail": "Unauthorized: Invalid API key"
        }
        transport = MockTransport(mock_error, status_code=401)

        service = RerankService(
            api_key="jina_invalid",
            http_client_factory=mock_client_factory(transport)
        )

        with pytest.raises(RerankServiceError) as exc_info:
            await service.rerank(
                query="test query",
                documents=["doc1", "doc2"]
            )

        assert exc_info.value.status_code == 401
        assert "Unauthorized" in str(exc_info.value)
        # Ensure API key is not in error message
        assert "jina_invalid" not in str(exc_info.value)

    def test_rerank_missing_api_key(self):
        """Test that missing API key raises error."""
        with pytest.raises(ValueError, match="API key is required"):
            RerankService(api_key="")

    @pytest.mark.asyncio
    async def test_rerank_empty_documents(self):
        """Test that empty documents list raises error."""
        service = RerankService(api_key="jina_test")

        with pytest.raises(RerankServiceError, match="Documents list cannot be empty"):
            await service.rerank(
                query="test",
                documents=[]
            )

    @pytest.mark.asyncio
    async def test_rerank_without_documents_in_response(self):
        """Test rerank with return_documents=False."""
        mock_response = {
            "model": "jina-reranker-v2-base-multilingual",
            "results": [
                {"index": 1, "relevance_score": 0.9},
                {"index": 0, "relevance_score": 0.5},
            ],
            "usage": {"total_tokens": 50}
        }
        transport = MockTransport(mock_response)

        service = RerankService(
            api_key="jina_test",
            http_client_factory=mock_client_factory(transport)
        )

        result = await service.rerank(
            query="test",
            documents=["doc1", "doc2"],
            return_documents=False
        )

        assert result.success
        assert len(result.results) == 2
        assert result.results[0].document is None
        assert result.results[0].relevance_score == 0.9


# =============================================================================
# ModelCapabilities Integration Tests
# =============================================================================

class TestModelCapabilities:
    """Test that model capabilities are correctly defined in provider_registry."""

    def test_image_capabilities(self):
        """Verify OPENAI_IMAGE has correct capabilities."""
        from src.services.provider_registry import ProviderType, ProviderRegistry

        registry = ProviderRegistry.__new__(ProviderRegistry)
        registry._providers = {}
        caps = registry._default_capabilities(ProviderType.OPENAI_IMAGE)

        assert caps.text is False  # Not text generation
        assert caps.stream is False  # Not streaming
        assert caps.vision is True  # Image output capability

    def test_rerank_capabilities(self):
        """Verify JINA_RERANK has correct capabilities."""
        from src.services.provider_registry import ProviderType, ProviderRegistry

        registry = ProviderRegistry.__new__(ProviderRegistry)
        registry._providers = {}
        caps = registry._default_capabilities(ProviderType.JINA_RERANK)

        assert caps.text is False  # Not text generation
        assert caps.stream is False  # Not streaming
        assert caps.vision is False  # Not vision
