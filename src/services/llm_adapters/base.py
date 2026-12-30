"""统一 LLM 适配器基类

提供统一的接口用于：
- test_connection(): 测试连接
- fetch_models(): 获取可用模型列表
- complete(): 文本/工具调用完成
- stream(): 流式生成

所有适配器必须继承此基类并实现这些方法。
"""

import logging
import math
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from enum import Enum
from typing import Any, AsyncIterator, Optional, Union

logger = logging.getLogger(__name__)


# =============================================================================
# 统一数据结构
# =============================================================================

class AdapterType(str, Enum):
    """适配器类型"""
    OPENAI_CHAT = "openai-chat"          # OpenAI Chat/Completions API
    OPENAI_RESPONSES = "openai-responses" # OpenAI Responses API
    ANTHROPIC = "anthropic"               # Anthropic Messages API
    GEMINI = "gemini"                     # Google Gemini API


class MessageRole(str, Enum):
    """消息角色"""
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


@dataclass
class MessageContent:
    """消息内容块"""
    type: str = "text"  # text, image_url, file, tool_use, tool_result
    text: Optional[str] = None
    image_url: Optional[str] = None  # data:image/png;base64,... 或 URL
    # file 类型（PDF 等文件附件）
    file_data: Optional[str] = None   # base64 编码数据
    file_name: Optional[str] = None   # 文件名
    mime_type: Optional[str] = None   # MIME 类型 (application/pdf 等)
    # tool 相关
    tool_call_id: Optional[str] = None
    tool_name: Optional[str] = None
    tool_input: Optional[dict] = None
    tool_result: Optional[str] = None


@dataclass
class Message:
    """统一消息格式"""
    role: MessageRole
    content: Union[str, list[MessageContent]]
    name: Optional[str] = None  # 用于工具结果

    def get_text(self) -> str:
        """获取纯文本内容"""
        if isinstance(self.content, str):
            return self.content
        return "".join(
            c.text or "" for c in self.content if c.type == "text"
        )


@dataclass
class ToolDefinition:
    """工具定义"""
    name: str
    description: str
    parameters: dict  # JSON Schema


@dataclass
class ToolCall:
    """工具调用"""
    id: str
    name: str
    arguments: dict


@dataclass
class UsageInfo:
    """Token 使用信息"""
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0

    def __post_init__(self):
        if self.total_tokens == 0:
            self.total_tokens = self.input_tokens + self.output_tokens


@dataclass
class CompletionRequest:
    """统一完成请求

    支持文本生成、工具调用、流式输出。
    """
    messages: list[Message]
    model: Optional[str] = None  # 可选，覆盖默认模型
    max_tokens: Optional[int] = None
    temperature: Optional[float] = None
    tools: Optional[list[ToolDefinition]] = None
    tool_choice: Optional[str] = None  # auto, none, required
    stream: bool = False

    # 额外参数（适配器特定）
    extra: dict = field(default_factory=dict)


@dataclass
class CompletionResponse:
    """统一完成响应"""
    text: str
    usage: UsageInfo = field(default_factory=UsageInfo)
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str = "stop"
    model: str = ""

    # Thinking/reasoning content (from models like o1/o3/DeepSeek-R1)
    thinking_content: str = ""

    # 原始响应（调试用）
    raw_response: Optional[Any] = None


@dataclass
class StreamChunk:
    """流式响应块"""
    text: str = ""
    thinking: str = ""  # Reasoning/thinking content delta
    is_final: bool = False
    usage: Optional[UsageInfo] = None
    tool_calls: Optional[list[ToolCall]] = None
    finish_reason: Optional[str] = None


@dataclass
class ModelInfo:
    """模型信息"""
    id: str
    name: str
    context_window: Optional[int] = None
    max_output_tokens: Optional[int] = None
    supports_vision: bool = False
    supports_tools: bool = False


@dataclass
class AdapterTestResult:
    """适配器测试结果"""
    success: bool
    error: Optional[str] = None
    models: list[ModelInfo] = field(default_factory=list)
    latency_ms: Optional[int] = None


class AdapterError(Exception):
    """适配器错误基类

    自动脱敏 API key 和敏感信息。
    """

    # 敏感信息模式
    SENSITIVE_PATTERNS = [
        # OpenAI key: sk-xxx (至少20字符)
        (r'sk-[a-zA-Z0-9\-_]{10,}', r'sk-***'),
        # Anthropic key: key-xxx 或 sk-ant-xxx
        (r'key-[a-zA-Z0-9\-_]{10,}', r'key-***'),
        (r'sk-ant-[a-zA-Z0-9\-_]{10,}', r'sk-ant-***'),
        # Bearer token
        (r'(Bearer\s+)[a-zA-Z0-9\-_.]+', r'\1***'),
        # JSON 中的 api_key
        (r'("api_key"\s*:\s*")[^"]+(")', r'\1***\2'),
        (r'("authorization"\s*:\s*")[^"]+(")', r'\1***\2'),
        # Gemini API key: AIza 开头，35+ 字符
        (r'AIza[a-zA-Z0-9\-_]{10,}', r'AIza***'),
    ]

    def __init__(self, message: str, status_code: Optional[int] = None,
                 adapter_type: Optional[AdapterType] = None):
        self.original_message = message
        self.message = self._sanitize(message)
        self.status_code = status_code
        self.adapter_type = adapter_type
        super().__init__(self.message)

    @classmethod
    def _sanitize(cls, text: str) -> str:
        """脱敏敏感信息"""
        result = text
        for pattern, replacement in cls.SENSITIVE_PATTERNS:
            result = re.sub(pattern, replacement, result, flags=re.IGNORECASE)
        return result

    def to_dict(self) -> dict:
        return {
            "error": self.message,
            "status_code": self.status_code,
            "adapter_type": self.adapter_type.value if self.adapter_type else None,
        }


class ConnectionError(AdapterError):
    """连接错误"""
    pass


class AuthenticationError(AdapterError):
    """认证错误"""
    pass


class RateLimitError(AdapterError):
    """限流错误"""

    def __init__(self, message: str, retry_after: int | str | None = None, **kwargs):
        super().__init__(message, **kwargs)
        self.retry_after = self._seconds(retry_after)

    @staticmethod
    def _seconds(value: int | str | None) -> int | None:
        if value is None:
            return None
        try:
            return max(0, math.ceil(float(value)))
        except (ValueError, OverflowError):
            try:
                deadline = parsedate_to_datetime(str(value))
                return max(0, math.ceil(deadline.timestamp() - time.time()))
            except (ValueError, TypeError, OverflowError, OSError):
                # An invalid timing hint must not mask the 429 itself.
                return None


class InvalidRequestError(AdapterError):
    """请求参数错误"""
    pass


# =============================================================================
# 适配器基类
# =============================================================================

class LLMAdapter(ABC):
    """LLM 适配器抽象基类

    所有适配器必须实现：
    - test_connection(): 测试连接可用性
    - fetch_models(): 获取模型列表
    - complete(): 完成请求（文本/工具调用）
    - stream(): 流式生成

    子类应在构造函数中处理 API host 归一化。
    """

    adapter_type: AdapterType

    def __init__(self, api_key: str, base_url: Optional[str] = None,
                 default_model: Optional[str] = None, **kwargs):
        """初始化适配器

        Args:
            api_key: API 密钥
            base_url: API 基础 URL（可带或不带 /v1）
            default_model: 默认模型
            **kwargs: 额外参数
        """
        self.api_key = api_key
        self.base_url = self._normalize_base_url(base_url)
        self.default_model = default_model
        self._http_client = None

    def _normalize_base_url(self, url: Optional[str]) -> Optional[str]:
        """归一化 base URL

        - 移除尾部斜杠
        - 根据适配器类型处理 /v1 后缀
        """
        if not url:
            return None
        url = url.rstrip("/")
        return url

    @abstractmethod
    async def test_connection(self) -> AdapterTestResult:
        """测试连接

        Returns:
            AdapterTestResult: 测试结果，包含是否成功、错误信息、模型列表
        """
        pass

    @abstractmethod
    async def fetch_models(self) -> list[ModelInfo]:
        """获取可用模型列表

        Returns:
            list[ModelInfo]: 模型信息列表
        """
        pass

    @abstractmethod
    async def complete(self, request: CompletionRequest) -> CompletionResponse:
        """完成请求

        支持文本生成和工具调用。

        Args:
            request: 完成请求

        Returns:
            CompletionResponse: 完成响应
        """
        pass

    @abstractmethod
    async def stream(self, request: CompletionRequest) -> AsyncIterator[StreamChunk]:
        """流式生成

        Args:
            request: 完成请求

        Yields:
            StreamChunk: 流式响应块
        """
        pass

    async def close(self):
        """关闭适配器，释放资源"""
        if self._http_client:
            await self._http_client.aclose()
            self._http_client = None

    def _get_model(self, request: CompletionRequest) -> str:
        """获取要使用的模型"""
        return request.model or self.default_model or self._get_default_model()

    @abstractmethod
    def _get_default_model(self) -> str:
        """获取默认模型（子类实现）"""
        pass

# =============================================================================
# 辅助函数
# =============================================================================

def create_message(role: str, content: str) -> Message:
    """创建简单文本消息"""
    return Message(role=MessageRole(role), content=content)


def create_tool_definition(name: str, description: str,
                           parameters: dict) -> ToolDefinition:
    """创建工具定义"""
    return ToolDefinition(name=name, description=description, parameters=parameters)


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
    # 辅助函数
    "create_message",
    "create_tool_definition",
]
