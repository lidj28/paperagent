"""Reranker factory — create the right strategy for a given provider."""

from __future__ import annotations

import logging

from src.services.reranker.base import BaseReranker

logger = logging.getLogger(__name__)

# Provider ID -> strategy class (lazy import to avoid circular deps)
_STRATEGY_MAP: dict[str, str] = {
    "default": "src.services.reranker.strategies.default.DefaultReranker",
    "openai": "src.services.reranker.strategies.default.DefaultReranker",
    "jina": "src.services.reranker.strategies.jina.JinaReranker",
    "voyage": "src.services.reranker.strategies.voyage.VoyageReranker",
    "bailian": "src.services.reranker.strategies.bailian.BailianReranker",
    "dashscope": "src.services.reranker.strategies.bailian.BailianReranker",
    "tei": "src.services.reranker.strategies.tei.TEIReranker",
}


def create_reranker(
    provider: str,
    model: str,
    base_url: str,
    api_key: str = "",
    timeout: float = 30.0,
) -> BaseReranker:
    """Create a reranker instance for the given provider.

    Args:
        provider: Provider ID (e.g. "jina", "voyage", "bailian", "tei", "default").
        model: Model name/ID.
        base_url: API base URL.
        api_key: API key.
        timeout: Request timeout in seconds.

    Returns:
        A configured BaseReranker subclass instance.
    """
    provider_key = provider.lower().strip()
    class_path = _STRATEGY_MAP.get(provider_key)

    if not class_path:
        logger.warning(f"[Reranker] Unknown provider '{provider}', falling back to default strategy")
        class_path = _STRATEGY_MAP["default"]

    # Dynamic import
    module_path, class_name = class_path.rsplit(".", 1)
    import importlib
    module = importlib.import_module(module_path)
    cls = getattr(module, class_name)

    return cls(model=model, base_url=base_url, api_key=api_key, timeout=timeout)
