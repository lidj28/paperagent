"""Jina Rerank API adapter (/v1/rerank).

Rerank documents by relevance to a query using Jina AI's reranking models.

Usage:
    rerank = RerankService(api_key="jina_...")
    result = await rerank.rerank(
        query="What is machine learning?",
        documents=["ML is a subset of AI", "Python is a language", "Neural networks learn"],
        top_n=2
    )
    for doc in result.results:
        print(f"Index {doc.index}: score={doc.relevance_score:.4f}")
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Union

import httpx
from pydantic import BaseModel, Field, ConfigDict

logger = logging.getLogger(__name__)


class RerankRequest(BaseModel):
    """Request parameters for reranking."""
    query: str = Field(..., description="The search query to rank documents against")
    documents: list[str] = Field(
        ...,
        description="List of documents to rerank",
        min_length=1
    )
    model: str = Field(
        default="jina-reranker-v2-base-multilingual",
        description="Reranker model to use"
    )
    top_n: Optional[int] = Field(
        default=None,
        ge=1,
        description="Number of top results to return (default: all)"
    )
    return_documents: bool = Field(
        default=True,
        description="Whether to return document content in results"
    )

    model_config = ConfigDict(extra="ignore")


@dataclass
class RerankResult:
    """A single reranked document result."""
    index: int
    relevance_score: float
    document: Optional[str] = None


@dataclass
class RerankResponse:
    """Response from reranking."""
    results: list[RerankResult] = field(default_factory=list)
    model: str = ""
    usage: dict[str, int] = field(default_factory=dict)
    error: Optional[str] = None

    @property
    def success(self) -> bool:
        return self.error is None and len(self.results) > 0

    def top_indices(self) -> list[int]:
        """Get indices of documents sorted by relevance (descending)."""
        return [r.index for r in sorted(self.results, key=lambda x: x.relevance_score, reverse=True)]


class RerankServiceError(Exception):
    """Error during reranking."""
    def __init__(self, message: str, status_code: Optional[int] = None):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class RerankService:
    """Jina Rerank API client.

    Wraps /v1/rerank endpoint with error handling
    and unified response format.
    """

    DEFAULT_HOST = "https://api.jina.ai"

    def __init__(
        self,
        api_key: str,
        api_host: Optional[str] = None,
        http_client_factory: Optional[Callable[[], httpx.AsyncClient]] = None,
    ):
        """Initialize rerank service.

        Args:
            api_key: Jina API key
            api_host: API host (default: https://api.jina.ai)
            http_client_factory: Optional factory for httpx client (for testing)
        """
        if not api_key:
            raise ValueError("API key is required")

        self._api_key = api_key
        self._api_host = (api_host or self.DEFAULT_HOST).rstrip("/")
        self._http_client_factory = http_client_factory or httpx.AsyncClient

    def _build_url(self) -> str:
        """Build the API endpoint URL."""
        base = self._api_host
        if not base.endswith("/v1"):
            base = f"{base}/v1"
        return f"{base}/rerank"

    def _build_headers(self) -> dict[str, str]:
        """Build request headers (no key leakage in errors)."""
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    async def rerank(
        self,
        query: str,
        documents: list[str],
        *,
        model: str = "jina-reranker-v2-base-multilingual",
        top_n: Optional[int] = None,
        return_documents: bool = True,
    ) -> RerankResponse:
        """Rerank documents by relevance to query.

        Args:
            query: The search query
            documents: List of documents to rerank
            model: Reranker model to use
            top_n: Number of top results to return (default: all)
            return_documents: Whether to include document text in results

        Returns:
            RerankResponse with ranked results or error

        Raises:
            RerankServiceError: On API errors
        """
        if not documents:
            raise RerankServiceError("Documents list cannot be empty")

        payload: dict[str, Any] = {
            "query": query,
            "documents": documents,
            "model": model,
            "return_documents": return_documents,
        }

        if top_n is not None:
            payload["top_n"] = min(top_n, len(documents))

        url = self._build_url()
        headers = self._build_headers()

        try:
            async with self._http_client_factory() as client:
                response = await client.post(
                    url,
                    json=payload,
                    headers=headers,
                    timeout=60.0,
                )

                if response.status_code != 200:
                    error_data = response.json() if response.content else {}
                    error_msg = error_data.get("detail") or error_data.get("error", {}).get("message", "Unknown error")
                    # Sanitize: don't include API key in error
                    logger.error(f"Rerank failed: {response.status_code}")
                    raise RerankServiceError(
                        f"API error: {error_msg}",
                        status_code=response.status_code
                    )

                data = response.json()

        except httpx.RequestError as e:
            logger.error(f"Request failed: {type(e).__name__}")
            raise RerankServiceError(f"Request failed: {type(e).__name__}")

        # Parse response
        results = []
        for item in data.get("results", []):
            doc_text = None
            if return_documents:
                doc_data = item.get("document")
                if isinstance(doc_data, dict):
                    doc_text = doc_data.get("text")
                elif isinstance(doc_data, str):
                    doc_text = doc_data

            results.append(RerankResult(
                index=item.get("index", 0),
                relevance_score=item.get("relevance_score", 0.0),
                document=doc_text,
            ))

        return RerankResponse(
            results=results,
            model=data.get("model", model),
            usage=data.get("usage", {}),
        )

    async def rerank_from_request(self, request: RerankRequest) -> RerankResponse:
        """Rerank documents from a request object."""
        return await self.rerank(
            query=request.query,
            documents=request.documents,
            model=request.model,
            top_n=request.top_n,
            return_documents=request.return_documents,
        )
