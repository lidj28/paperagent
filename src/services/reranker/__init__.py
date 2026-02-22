"""Reranker module — 外部 Reranker 服务支持

支持多种 Reranker 提供商:
- Default (OpenAI 兼容 /v1/rerank)
- Jina
- VoyageAI
- 阿里百炼 (DashScope)
- TEI (Text Embeddings Inference)
"""

from src.services.reranker.base import BaseReranker, RerankResult
from src.services.reranker.factory import create_reranker

__all__ = ["BaseReranker", "RerankResult", "create_reranker"]
