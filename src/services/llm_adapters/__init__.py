"""统一 LLM 适配器层

提供统一接口支持多个 LLM 服务商：
- OpenAI Chat/Completions API (GPT 系列)
- OpenAI Responses API (o1/o3 推理模型)
- Anthropic Messages API (Claude 系列)
- Google Gemini API
- OpenAI 兼容服务 (DeepSeek, Moonshot, SiliconFlow 等)
- OpenAI Images API (DALL-E)
- Jina Rerank API

使用示例:
    from src.services.llm_adapters import (
        OpenAIChatAdapter,
        AnthropicAdapter,
        GeminiAdapter,
        CompletionRequest,
        create_message,
        create_adapter,
        create_adapter_for_provider,
        ImageGenerator,
        RerankService,
    )

    # 方式1: 直接创建适配器
    adapter = OpenAIChatAdapter(api_key="sk-xxx")

    # 方式2: 使用工厂函数（自动选择适配器类型）
    adapter = create_adapter(
        adapter_type=AdapterType.OPENAI_CHAT,
        api_key="sk-xxx",
    )

    # 方式3: 根据 Provider 类型创建（推荐，自动处理 URL 格式化）
    adapter = create_adapter_for_provider(
        provider_type="deepseek",
        api_key="sk-xxx",
        api_host="https://api.deepseek.com",
        default_model="deepseek-chat",
    )

    # 测试连接
    result = await adapter.test_connection()
    if result.success:
        print(f"Connected! Models: {[m.id for m in result.models]}")

    # 完成请求
    response = await adapter.complete(CompletionRequest(
        messages=[create_message("user", "Hello!")],
        max_tokens=100
    ))
    print(response.text)

    # 流式生成
    async for chunk in adapter.stream(request):
        print(chunk.text, end="", flush=True)

    # 使用完毕后关闭
    await adapter.close()

    # OpenAI Images
    gen = ImageGenerator(api_key="sk-...")
    result = await gen.generate(prompt="A cat", size="1024x1024")

    # Jina Rerank
    rerank = RerankService(api_key="jina_...")
    result = await rerank.rerank(query="search query", documents=["doc1", "doc2"])
"""

from .base import (
    # 枚举
    AdapterType,
    MessageRole,
    # 数据结构
    MessageContent,
    Message,
    ToolDefinition,
    ToolCall,
    UsageInfo,
    CompletionRequest,
    CompletionResponse,
    StreamChunk,
    ModelInfo,
    AdapterTestResult,
    # 错误类
    AdapterError,
    ConnectionError,
    AuthenticationError,
    RateLimitError,
    InvalidRequestError,
    # 基类
    LLMAdapter,
    # 辅助函数
    create_message,
    create_tool_definition,
)

from .openai_chat import OpenAIChatAdapter
from .openai_responses import OpenAIResponsesAdapter
from .anthropic import AnthropicAdapter
from .gemini import GeminiAdapter

# URL utilities
from .url_utils import (
    format_provider_url,
    get_default_url,
    is_openai_compatible,
    is_anthropic_provider,
    is_google_provider,
    PROVIDER_URL_CONFIG,
)

# Special capabilities
from .llm_images import ImageGenerator, ImageGenerateRequest, ImageGenerateResponse
from .llm_rerank import RerankService, RerankRequest, RerankResponse

# Retry utilities
from .retry_utils import is_retryable_error, retry_adapter_call

import logging

_logger = logging.getLogger(__name__)


# =============================================================================
# Provider Type -> AdapterType 映射
# =============================================================================

PROVIDER_TYPE_TO_ADAPTER: dict[str, AdapterType] = {
    # OpenAI 原生
    "openai": AdapterType.OPENAI_CHAT,
    "openai-response": AdapterType.OPENAI_RESPONSES,
    # Anthropic 原生
    "anthropic": AdapterType.ANTHROPIC,
    # Google Gemini 原生
    "gemini": AdapterType.GEMINI,
    "google": AdapterType.GEMINI,
    # Azure OpenAI (uses OpenAI Chat adapter)
    "azure": AdapterType.OPENAI_CHAT,
    "azure-openai": AdapterType.OPENAI_CHAT,
    # OpenAI 兼容服务
    "deepseek": AdapterType.OPENAI_CHAT,
    "moonshot": AdapterType.OPENAI_CHAT,
    "yi": AdapterType.OPENAI_CHAT,
    "zhipu": AdapterType.OPENAI_CHAT,
    "siliconflow": AdapterType.OPENAI_CHAT,
    "groq": AdapterType.OPENAI_CHAT,
    "together": AdapterType.OPENAI_CHAT,
    "fireworks": AdapterType.OPENAI_CHAT,
    "mistral": AdapterType.OPENAI_CHAT,
    "ollama": AdapterType.OPENAI_CHAT,
    "newapi": AdapterType.OPENAI_CHAT,
    "openrouter": AdapterType.OPENAI_CHAT,
    "cohere": AdapterType.OPENAI_CHAT,
    "perplexity": AdapterType.OPENAI_CHAT,
    "xai": AdapterType.OPENAI_CHAT,
    "sambanova": AdapterType.OPENAI_CHAT,
    "jina": AdapterType.OPENAI_CHAT,
    "github-models": AdapterType.OPENAI_CHAT,
    "baichuan": AdapterType.OPENAI_CHAT,
    "minimax": AdapterType.OPENAI_CHAT,
    "stepfun": AdapterType.OPENAI_CHAT,
    "doubao": AdapterType.OPENAI_CHAT,
    "hunyuan": AdapterType.OPENAI_CHAT,
    "spark": AdapterType.OPENAI_CHAT,
    "giteeai": AdapterType.OPENAI_CHAT,
    # Custom/fallback
    "custom": AdapterType.OPENAI_CHAT,
}

# AdapterType -> AdapterClass 映射
ADAPTER_TYPE_TO_CLASS: dict[AdapterType, type[LLMAdapter]] = {
    AdapterType.OPENAI_CHAT: OpenAIChatAdapter,
    AdapterType.OPENAI_RESPONSES: OpenAIResponsesAdapter,
    AdapterType.ANTHROPIC: AnthropicAdapter,
    AdapterType.GEMINI: GeminiAdapter,
}


def get_adapter_type(provider_type: str) -> AdapterType:
    """根据 Provider 类型获取 AdapterType

    Args:
        provider_type: Provider 类型字符串

    Returns:
        对应的 AdapterType

    Raises:
        ValueError: 未知的 Provider 类型
    """
    adapter_type = PROVIDER_TYPE_TO_ADAPTER.get(provider_type.lower())
    if adapter_type is None:
        supported = ", ".join(sorted(PROVIDER_TYPE_TO_ADAPTER.keys()))
        raise ValueError(
            f"不支持的 Provider 类型: {provider_type}。"
            f"支持的类型: {supported}"
        )
    return adapter_type


def create_adapter(
    adapter_type: AdapterType,
    api_key: str,
    base_url: str | None = None,
    default_model: str | None = None,
    **kwargs
) -> LLMAdapter:
    """工厂函数：根据 AdapterType 创建适配器

    URL 不做额外处理，由各适配器内部 normalize。

    Args:
        adapter_type: 适配器类型
        api_key: API 密钥
        base_url: API 基础 URL
        default_model: 默认模型
        **kwargs: 额外参数

    Returns:
        LLMAdapter: 适配器实例
    """
    adapter_class = ADAPTER_TYPE_TO_CLASS.get(adapter_type)
    if not adapter_class:
        raise ValueError(f"Unknown adapter type: {adapter_type}")

    return adapter_class(
        api_key=api_key,
        base_url=base_url,
        default_model=default_model,
        **kwargs
    )


def create_adapter_for_provider(
    provider_type: str,
    api_key: str,
    api_host: str | None = None,
    default_model: str | None = None,
    **kwargs
) -> LLMAdapter:
    """根据 Provider 类型创建适配器（推荐使用）

    自动处理：
    1. Provider 类型到 AdapterType 的映射
    2. URL 格式化（根据 Provider 类型自动添加/移除 /v1 等后缀）
    3. 使用默认 URL（当用户未提供时）

    这是创建适配器的推荐方式，参考了 Cherry Studio 的 Provider 工厂模式。

    Args:
        provider_type: Provider 类型（如 "openai", "anthropic", "deepseek" 等）
        api_key: API 密钥
        api_host: API Host URL（可选，不提供则使用默认值）
        default_model: 默认模型
        **kwargs: 额外参数

    Returns:
        LLMAdapter: 适配器实例

    Examples:
        # DeepSeek（自动使用 OpenAI Chat 适配器，自动格式化 URL 为 /v1 后缀）
        adapter = create_adapter_for_provider(
            provider_type="deepseek",
            api_key="sk-xxx",
            api_host="https://api.deepseek.com",
            default_model="deepseek-chat",
        )

        # Anthropic（自动使用 Anthropic 适配器，自动移除 /v1 后缀）
        adapter = create_adapter_for_provider(
            provider_type="anthropic",
            api_key="sk-ant-xxx",
        )

        # 自定义 OpenAI 兼容服务
        adapter = create_adapter_for_provider(
            provider_type="custom",
            api_key="xxx",
            api_host="https://my-llm-proxy.com",
            default_model="gpt-4o",
        )
    """
    # 1. 确定 AdapterType
    adapter_type = get_adapter_type(provider_type)

    # 2. 格式化 URL
    formatted_url = format_provider_url(provider_type, api_host) if api_host else get_default_url(provider_type)

    _logger.debug(
        f"Creating adapter: provider_type={provider_type}, "
        f"adapter_type={adapter_type.value}, "
        f"url={api_host} -> {formatted_url}"
    )

    # 3. 创建适配器
    return create_adapter(
        adapter_type=adapter_type,
        api_key=api_key,
        base_url=formatted_url,
        default_model=default_model,
        **kwargs
    )


__all__ = [
    # 枚举
    "AdapterType",
    "MessageRole",
    # 数据结构
    "MessageContent",
    "Message",
    "ToolDefinition",
    "ToolCall",
    "UsageInfo",
    "CompletionRequest",
    "CompletionResponse",
    "StreamChunk",
    "ModelInfo",
    "AdapterTestResult",
    # 错误类
    "AdapterError",
    "ConnectionError",
    "AuthenticationError",
    "RateLimitError",
    "InvalidRequestError",
    # 基类
    "LLMAdapter",
    # 适配器
    "OpenAIChatAdapter",
    "OpenAIResponsesAdapter",
    "AnthropicAdapter",
    "GeminiAdapter",
    # Special capabilities
    "ImageGenerator",
    "ImageGenerateRequest",
    "ImageGenerateResponse",
    "RerankService",
    "RerankRequest",
    "RerankResponse",
    # 工厂函数
    "create_adapter",
    "create_adapter_for_provider",
    "get_adapter_type",
    # URL 工具
    "format_provider_url",
    "get_default_url",
    "is_openai_compatible",
    "is_anthropic_provider",
    "is_google_provider",
    "PROVIDER_TYPE_TO_ADAPTER",
    # 重试工具
    "is_retryable_error",
    "retry_adapter_call",
    # 辅助函数
    "create_message",
    "create_tool_definition",
]