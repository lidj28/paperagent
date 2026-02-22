"""Default (OpenAI-compatible) reranker strategy.

Works with any provider that exposes POST /v1/rerank with the standard body:
  {model, query, documents: [str], top_n: int}

Response: {results: [{index, relevance_score}]}
"""

from src.services.reranker.base import BaseReranker, RerankResult


class DefaultReranker(BaseReranker):
    """OpenAI-compatible /v1/rerank endpoint."""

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
