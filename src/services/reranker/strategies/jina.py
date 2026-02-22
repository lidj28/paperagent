"""Jina Reranker strategy.

Same as default /v1/rerank but jina-reranker-m0 supports multimodal documents.
For text-only reranking the API is identical to the default strategy.
"""

from src.services.reranker.base import BaseReranker, RerankResult


class JinaReranker(BaseReranker):
    """Jina AI reranker (https://api.jina.ai)."""

    def _build_body(self, query: str, documents: list[str], top_n: int) -> dict:
        return {
            "model": self.model,
            "query": query,
            "documents": documents,
            "top_n": top_n,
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
