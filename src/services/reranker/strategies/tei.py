"""TEI (Text Embeddings Inference) Reranker strategy.

Uses a different body format: {query, texts: [str], return_text: true}
Response is a flat array of {index, score}.
"""

from src.services.reranker.base import BaseReranker, RerankResult


class TEIReranker(BaseReranker):
    """HuggingFace Text Embeddings Inference reranker."""

    def _build_url(self) -> str:
        return f"{self.base_url}/rerank"

    def _build_headers(self) -> dict[str, str]:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _build_body(self, query: str, documents: list[str], top_n: int) -> dict:
        return {
            "query": query,
            "texts": documents,
            "return_text": False,
        }

    def _parse_response(self, data) -> list[RerankResult]:
        # TEI returns a flat array: [{index, score}, ...]
        results = data if isinstance(data, list) else data.get("results", [])
        return [
            RerankResult(
                index=r["index"],
                relevance_score=r.get("score", 0.0),
            )
            for r in results
        ]
