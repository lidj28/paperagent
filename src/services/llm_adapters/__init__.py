"""LLM Adapters for special capabilities (Images, Rerank, etc.)

Usage:
    from src.services.llm_adapters import ImageGenerator, RerankService

    # OpenAI Images
    gen = ImageGenerator(api_key="sk-...")
    result = await gen.generate(prompt="A cat", size="1024x1024")

    # Jina Rerank
    rerank = RerankService(api_key="jina_...")
    result = await rerank.rerank(query="search query", documents=["doc1", "doc2"])
"""
from .llm_images import ImageGenerator, ImageGenerateRequest, ImageGenerateResponse
from .llm_rerank import RerankService, RerankRequest, RerankResponse

__all__ = [
    "ImageGenerator",
    "ImageGenerateRequest",
    "ImageGenerateResponse",
    "RerankService",
    "RerankRequest",
    "RerankResponse",
]
