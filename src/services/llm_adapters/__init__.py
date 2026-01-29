"""统一 LLM 适配器层

提供统一接口支持多个 LLM 服务商：
- OpenAI Chat/Completions API (GPT 系列)
- OpenAI Responses API (o1/o3 推理模型)
- Anthropic Messages API (Claude 系列)
- Google Gemini API
- OpenAI Images API (DALL-E)
- Jina Rerank API

使用示例:
    from src.services.llm_adapters import (
        OpenAIChatAdapter,
        AnthropicAdapter,
        GeminiAdapter,
        CompletionRequest,
        create_message,
        ImageGenerator,
        RerankService,
    )

    # 创建适配器
    adapter = OpenAIChatAdapter(api_key="sk-xxx")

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

# Special capabilities
from .llm_images import ImageGenerator, ImageGenerateRequest, ImageGenerateResponse
from .llm_rerank import RerankService, RerankRequest, RerankResponse


def create_adapter(
    adapter_type: AdapterType,
    api_key: str,
    base_url: str | None = None,
    default_model: str | None = None,
    **kwargs
) -> LLMAdapter:
    """工厂函数：根据类型创建适配器

    Args:
        adapter_type: 适配器类型
        api_key: API 密钥
        base_url: API 基础 URL
        default_model: 默认模型
        **kwargs: 额外参数

    Returns:
        LLMAdapter: 适配器实例
    """
    adapters = {
        AdapterType.OPENAI_CHAT: OpenAIChatAdapter,
        AdapterType.OPENAI_RESPONSES: OpenAIResponsesAdapter,
        AdapterType.ANTHROPIC: AnthropicAdapter,
        AdapterType.GEMINI: GeminiAdapter,
    }

    adapter_class = adapters.get(adapter_type)
    if not adapter_class:
        raise ValueError(f"Unknown adapter type: {adapter_type}")

    return adapter_class(
        api_key=api_key,
        base_url=base_url,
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
    # 辅助函数
    "create_message",
    "create_tool_definition",
]