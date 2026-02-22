"""VoyageAI Reranker strategy.

Same as default but uses `top_k` instead of `top_n` in the request body.
"""

from src.services.reranker.base import BaseReranker, RerankResult


class VoyageReranker(BaseReranker):
    """VoyageAI reranker (https://api.voyageai.com)."""

    def _build_body(self, query: str, documents: list[str], top_n: int) -> dict:
        return {
            "model": self.model,
            "query": query,
            "documents": documents,
            "top_k": top_n,  # Voyage uses top_k, not top_n
        }

    def _parse_response(self, data: dict) -> list[RerankResult]:
        results = data.get("results", [])
        return [
            RerankResult(
                index=r["index"],
                relevance_score=r.get("relevance_score", 0.0),
            )
            for r in results
        ]
