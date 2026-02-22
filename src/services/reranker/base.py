"""Reranker base class and data types."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import httpx

logger = logging.getLogger(__name__)


@dataclass
class RerankResult:
    """Single reranked document result."""
    index: int
    relevance_score: float


class BaseReranker:
    """Abstract base class for reranker strategies.

    Each strategy implements the HTTP call to a specific provider,
    translating between our internal format and the provider's API.
    """

    def __init__(
        self,
        model: str,
        base_url: str,
        api_key: str = "",
        timeout: float = 30.0,
    ):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def rerank(
        self,
        query: str,
        documents: list[str],
        top_n: Optional[int] = None,
    ) -> list[RerankResult]:
        """Rerank *documents* for *query*, return results sorted by score desc.

        Args:
            query: The search query.
            documents: List of document texts to rerank.
            top_n: Max results to return (None = return all).

        Returns:
            List[RerankResult] sorted by relevance_score descending.
        """
        if not documents:
            return []

        top_n = top_n or len(documents)

        try:
            url = self._build_url()
            headers = self._build_headers()
            body = self._build_body(query, documents, top_n)

            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(url, headers=headers, json=body)
                resp.raise_for_status()

            results = self._parse_response(resp.json())
            results.sort(key=lambda r: r.relevance_score, reverse=True)
            return results[:top_n]

        except httpx.HTTPStatusError as e:
            logger.error(f"[Reranker] HTTP {e.response.status_code}: {e.response.text[:200]}")
            raise
        except Exception as e:
            logger.error(f"[Reranker] Error: {e}")
            raise

    # ------------------------------------------------------------------
    # Strategy hooks — override in subclasses
    # ------------------------------------------------------------------

    def _build_url(self) -> str:
        """Build the full endpoint URL."""
        return f"{self.base_url}/v1/rerank"

    def _build_headers(self) -> dict[str, str]:
        """Build request headers."""
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _build_body(self, query: str, documents: list[str], top_n: int) -> dict:
        """Build the JSON request body."""
        raise NotImplementedError

    def _parse_response(self, data: dict) -> list[RerankResult]:
        """Parse the provider's JSON response into RerankResult list."""
        raise NotImplementedError
