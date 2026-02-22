"""阿里百炼 (DashScope) Reranker strategy.

Uses a fixed endpoint at dashscope.aliyuncs.com with a different body format:
  {model, input: {query, documents}, parameters: {top_n}}
"""

from src.services.reranker.base import BaseReranker, RerankResult

BAILIAN_RERANK_URL = "https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank"


class BailianReranker(BaseReranker):
    """阿里百炼 DashScope reranker."""

    def _build_url(self) -> str:
        # Bailian uses a fixed URL regardless of base_url
        if self.base_url and "dashscope" not in self.base_url:
            return f"{self.base_url}/v1/rerank"
        return BAILIAN_RERANK_URL

    def _build_headers(self) -> dict[str, str]:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _build_body(self, query: str, documents: list[str], top_n: int) -> dict:
        return {
            "model": self.model,
            "input": {
                "query": query,
                "documents": documents,
            },
            "parameters": {
                "top_n": top_n,
            },
        }

    def _parse_response(self, data: dict) -> list[RerankResult]:
        # DashScope wraps results under output.results
        output = data.get("output", data)
        results = output.get("results", [])
        return [
            RerankResult(
                index=r["index"],
                relevance_score=r.get("relevance_score", 0.0),
            )
            for r in results
        ]
