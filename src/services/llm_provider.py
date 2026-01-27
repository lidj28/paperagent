"""LLM Provider 抽象层 (Module B)

提供 Provider-agnostic 接口，支持：
- text: 文本生成（sync/stream）
- tools: 工具调用
- vision: 图像分析
- 预算控制: context_budget_tokens, max_images, image_max_px
- 审计: 记录所有调用，3天保留
- 降级: provider 不支持某功能时可控降级
"""

import asyncio
import json
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, AsyncIterator, Optional, Literal

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


# =============================================================================
# 配置与枚举
# =============================================================================

class ModelTier(str, Enum):
    """模型层级"""
    OPUS = "opus"       # 最强模型，用于复杂推理
    SONNET = "sonnet"   # 平衡模型，默认选择
    HAIKU = "haiku"     # 快速模型，用于简单任务


class ProviderCapability(str, Enum):
    """Provider 能力"""
    TEXT = "text"
    STREAM = "stream"
    TOOLS = "tools"
    VISION = "vision"
    PDF = "pdf"


@dataclass
class BudgetConfig:
    """预算配置"""
    # Token 预算
    context_budget_tokens: int = 128000  # 默认 128K
    max_output_tokens: int = 8192

    # Vision 预算
    max_images: int = 10
    image_max_width: int = 1024
    image_max_height: int = 1024
    image_max_bytes: int = 5 * 1024 * 1024  # 5MB per image

    # 工具调用预算
    max_tool_rounds: int = 5
    max_total_tool_time: float = 60.0  # 秒

    # 预算档位预设
    @classmethod
    def quick(cls) -> "BudgetConfig":
        """快速模式：低预算"""
        return cls(
            context_budget_tokens=32000,
            max_output_tokens=2048,
            max_images=3,
            max_tool_rounds=2,
        )

    @classmethod
    def standard(cls) -> "BudgetConfig":
        """标准模式：默认预算"""
        return cls()

    @classmethod
    def deep(cls) -> "BudgetConfig":
        """深度模式：高预算"""
        return cls(
            context_budget_tokens=200000,
            max_output_tokens=16384,
            max_images=20,
            max_tool_rounds=10,
            max_total_tool_time=120.0,
        )


class BudgetExceededError(Exception):
    """预算超限错误"""
    def __init__(self, budget_type: str, limit: int, actual: int):
        self.budget_type = budget_type
        self.limit = limit
        self.actual = actual
        super().__init__(f"{budget_type} 预算超限: {actual} > {limit}")


@dataclass
class BudgetUsage:
    """预算使用情况"""
    input_tokens: int = 0
    output_tokens: int = 0
    images: int = 0
    tool_rounds: int = 0
    tool_time: float = 0.0

    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class BudgetManager:
    """预算管理器

    跟踪和强制执行 token/image/tool 预算限制。
    """

    def __init__(self, config: Optional[BudgetConfig] = None):
        self.config = config or BudgetConfig.standard()
        self.usage = BudgetUsage()
        self._warnings: list[str] = []

    def reset(self) -> None:
        """重置使用统计"""
        self.usage = BudgetUsage()
        self._warnings.clear()

    def check_context_budget(self, estimated_tokens: int) -> bool:
        """检查 context token 预算

        Returns:
            True 如果在预算内，False 如果超限
        """
        total = self.usage.input_tokens + estimated_tokens
        if total > self.config.context_budget_tokens:
            self._warnings.append(
                f"Context tokens ({total}) 超过预算 ({self.config.context_budget_tokens})"
            )
            return False
        return True

    def check_image_budget(self, image_count: int = 1, image_bytes: int = 0) -> bool:
        """检查图片预算

        Args:
            image_count: 图片数量
            image_bytes: 单张图片字节数

        Returns:
            True 如果在预算内
        """
        total_images = self.usage.images + image_count
        if total_images > self.config.max_images:
            self._warnings.append(
                f"图片数量 ({total_images}) 超过预算 ({self.config.max_images})"
            )
            return False

        if image_bytes > self.config.image_max_bytes:
            self._warnings.append(
                f"图片大小 ({image_bytes // 1024}KB) 超过限制 ({self.config.image_max_bytes // 1024}KB)"
            )
            return False

        return True

    def check_tool_budget(self, round_num: int, elapsed_time: float = 0.0) -> bool:
        """检查工具调用预算

        Args:
            round_num: 当前轮数
            elapsed_time: 已用时间

        Returns:
            True 如果在预算内
        """
        if round_num > self.config.max_tool_rounds:
            self._warnings.append(
                f"工具调用轮数 ({round_num}) 超过预算 ({self.config.max_tool_rounds})"
            )
            return False

        if elapsed_time > self.config.max_total_tool_time:
            self._warnings.append(
                f"工具调用时间 ({elapsed_time:.1f}s) 超过预算 ({self.config.max_total_tool_time}s)"
            )
            return False

        return True

    def record_input_tokens(self, tokens: int) -> None:
        """记录输入 token"""
        self.usage.input_tokens += tokens

    def record_output_tokens(self, tokens: int) -> None:
        """记录输出 token"""
        self.usage.output_tokens += tokens

    def record_images(self, count: int) -> None:
        """记录图片使用"""
        self.usage.images += count

    def record_tool_round(self, duration: float = 0.0) -> None:
        """记录工具调用轮次"""
        self.usage.tool_rounds += 1
        self.usage.tool_time += duration

    def get_remaining_context(self) -> int:
        """获取剩余 context token 预算"""
        return max(0, self.config.context_budget_tokens - self.usage.input_tokens)

    def get_remaining_output(self) -> int:
        """获取剩余 output token 预算"""
        return max(0, self.config.max_output_tokens - self.usage.output_tokens)

    def get_remaining_images(self) -> int:
        """获取剩余图片预算"""
        return max(0, self.config.max_images - self.usage.images)

    def get_remaining_tool_rounds(self) -> int:
        """获取剩余工具调用轮次"""
        return max(0, self.config.max_tool_rounds - self.usage.tool_rounds)

    def get_warnings(self) -> list[str]:
        """获取预算警告"""
        return self._warnings.copy()

    def to_dict(self) -> dict:
        """导出为字典"""
        return {
            "config": {
                "context_budget_tokens": self.config.context_budget_tokens,
                "max_output_tokens": self.config.max_output_tokens,
                "max_images": self.config.max_images,
                "max_tool_rounds": self.config.max_tool_rounds,
            },
            "usage": {
                "input_tokens": self.usage.input_tokens,
                "output_tokens": self.usage.output_tokens,
                "images": self.usage.images,
                "tool_rounds": self.usage.tool_rounds,
                "tool_time": self.usage.tool_time,
            },
            "remaining": {
                "context_tokens": self.get_remaining_context(),
                "output_tokens": self.get_remaining_output(),
                "images": self.get_remaining_images(),
                "tool_rounds": self.get_remaining_tool_rounds(),
            },
            "warnings": self._warnings,
        }


def estimate_tokens(text: str) -> int:
    """估算文本 token 数量

    使用简单规则：约 4 字符 = 1 token（英文）
    中文约 1.5 字符 = 1 token
    """
    # 简单估算：检测中文占比
    chinese_chars = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
    total_chars = len(text)

    if total_chars == 0:
        return 0

    chinese_ratio = chinese_chars / total_chars
    # 混合估算
    tokens_from_chinese = chinese_chars / 1.5
    tokens_from_other = (total_chars - chinese_chars) / 4

    return int(tokens_from_chinese + tokens_from_other)


@dataclass
class CallContext:
    """调用上下文（用于审计）"""
    request_id: str
    provider: str
    model: str
    tier: ModelTier
    capability: ProviderCapability
    started_at: datetime = field(default_factory=datetime.now)

    # 输入
    prompt_tokens: int = 0
    input_elements: list[str] = field(default_factory=list)  # element_id 列表
    image_count: int = 0

    # 输出
    output_tokens: int = 0
    tool_calls: list[dict] = field(default_factory=list)
    duration_ms: int = 0

    # 状态
    success: bool = False
    error: Optional[str] = None


# =============================================================================
# 消息类型
# =============================================================================

class ContentType(str, Enum):
    """内容类型"""
    TEXT = "text"
    IMAGE = "image"
    TOOL_USE = "tool_use"
    TOOL_RESULT = "tool_result"


@dataclass
class ContentBlock:
    """内容块"""
    type: ContentType
    text: Optional[str] = None
    image_data: Optional[bytes] = None
    image_media_type: Optional[str] = None
    tool_use_id: Optional[str] = None
    tool_name: Optional[str] = None
    tool_input: Optional[dict] = None
    tool_result: Optional[str] = None


@dataclass
class Message:
    """消息"""
    role: Literal["user", "assistant", "system"]
    content: list[ContentBlock]

    @classmethod
    def user_text(cls, text: str) -> "Message":
        """创建用户文本消息"""
        return cls(role="user", content=[ContentBlock(type=ContentType.TEXT, text=text)])

    @classmethod
    def assistant_text(cls, text: str) -> "Message":
        """创建助手文本消息"""
        return cls(role="assistant", content=[ContentBlock(type=ContentType.TEXT, text=text)])


@dataclass
class CompletionResponse:
    """完成响应"""
    text: str
    stop_reason: str = "end_turn"
    usage: dict = field(default_factory=dict)
    tool_calls: list[dict] = field(default_factory=list)

    @property
    def input_tokens(self) -> int:
        return self.usage.get("input_tokens", 0)

    @property
    def output_tokens(self) -> int:
        return self.usage.get("output_tokens", 0)


# =============================================================================
# Provider 抽象基类
# =============================================================================

class LLMProvider(ABC):
    """LLM Provider 抽象基类"""

    def __init__(self, name: str, capabilities: set[ProviderCapability]):
        self.name = name
        self.capabilities = capabilities

    def supports(self, capability: ProviderCapability) -> bool:
        """检查是否支持某能力"""
        return capability in self.capabilities

    @abstractmethod
    async def complete(
        self,
        messages: list[Message],
        system_prompt: Optional[str] = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        tools: Optional[list[dict]] = None,
    ) -> CompletionResponse:
        """完成请求"""
        pass

    @abstractmethod
    async def stream(
        self,
        messages: list[Message],
        system_prompt: Optional[str] = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: Optional[int] = None,
    ) -> AsyncIterator[str]:
        """流式生成"""
        pass

    def get_model_name(self, tier: ModelTier) -> str:
        """获取模型名称（子类实现）"""
        raise NotImplementedError


# =============================================================================
# Anthropic Provider
# =============================================================================

class AnthropicProvider(LLMProvider):
    """Anthropic Claude Provider"""

    MODEL_MAP = {
        ModelTier.OPUS: "claude-sonnet-4-20250514",  # 使用最新模型
        ModelTier.SONNET: "claude-sonnet-4-20250514",
        ModelTier.HAIKU: "claude-haiku-3-5-20241022",
    }

    def __init__(self, api_key: Optional[str] = None):
        super().__init__(
            name="anthropic",
            capabilities={
                ProviderCapability.TEXT,
                ProviderCapability.STREAM,
                ProviderCapability.TOOLS,
                ProviderCapability.VISION,
                ProviderCapability.PDF,
            }
        )
        self._api_key = api_key
        self._client = None

    def _get_client(self):
        """获取 Anthropic 客户端"""
        if self._client is None:
            import anthropic
            self._client = anthropic.Anthropic(api_key=self._api_key)
        return self._client

    def get_model_name(self, tier: ModelTier) -> str:
        return self.MODEL_MAP.get(tier, self.MODEL_MAP[ModelTier.SONNET])

    def _convert_messages(self, messages: list[Message]) -> list[dict]:
        """转换消息格式为 Anthropic API 格式"""
        api_messages = []
        for msg in messages:
            if msg.role == "system":
                continue  # system prompt 单独处理

            content = []
            for block in msg.content:
                if block.type == ContentType.TEXT:
                    content.append({"type": "text", "text": block.text})
                elif block.type == ContentType.IMAGE:
                    import base64
                    content.append({
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": block.image_media_type or "image/png",
                            "data": base64.b64encode(block.image_data).decode("utf-8"),
                        }
                    })
                elif block.type == ContentType.TOOL_USE:
                    content.append({
                        "type": "tool_use",
                        "id": block.tool_use_id,
                        "name": block.tool_name,
                        "input": block.tool_input,
                    })
                elif block.type == ContentType.TOOL_RESULT:
                    content.append({
                        "type": "tool_result",
                        "tool_use_id": block.tool_use_id,
                        "content": block.tool_result,
                    })

            if content:
                api_messages.append({
                    "role": msg.role,
                    "content": content if len(content) > 1 else content[0] if content else {"type": "text", "text": ""}
                })

        return api_messages

    async def complete(
        self,
        messages: list[Message],
        system_prompt: Optional[str] = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        tools: Optional[list[dict]] = None,
    ) -> CompletionResponse:
        """完成请求"""
        client = self._get_client()
        model = self.get_model_name(tier)
        api_messages = self._convert_messages(messages)

        kwargs = {
            "model": model,
            "max_tokens": max_tokens or 8192,
            "messages": api_messages,
        }

        if system_prompt:
            kwargs["system"] = system_prompt
        if temperature is not None:
            kwargs["temperature"] = temperature
        if tools:
            kwargs["tools"] = tools

        # 在线程池中运行同步调用
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: client.messages.create(**kwargs)
        )

        # 解析响应
        text_parts = []
        tool_calls = []

        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                tool_calls.append({
                    "id": block.id,
                    "name": block.name,
                    "input": block.input,
                })

        return CompletionResponse(
            text="".join(text_parts),
            stop_reason=response.stop_reason,
            usage={
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            },
            tool_calls=tool_calls,
        )

    async def stream(
        self,
        messages: list[Message],
        system_prompt: Optional[str] = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: Optional[int] = None,
    ) -> AsyncIterator[str]:
        """流式生成"""
        client = self._get_client()
        model = self.get_model_name(tier)
        api_messages = self._convert_messages(messages)

        kwargs = {
            "model": model,
            "max_tokens": max_tokens or 8192,
            "messages": api_messages,
        }

        if system_prompt:
            kwargs["system"] = system_prompt

        loop = asyncio.get_event_loop()

        def _stream_sync():
            with client.messages.stream(**kwargs) as stream:
                for text in stream.text_stream:
                    yield text

        # 使用线程池运行同步流
        import queue
        import threading

        q = queue.Queue()
        done = threading.Event()

        def producer():
            try:
                for chunk in _stream_sync():
                    q.put(chunk)
            except Exception as e:
                q.put(e)
            finally:
                done.set()

        thread = threading.Thread(target=producer)
        thread.start()

        while not done.is_set() or not q.empty():
            try:
                chunk = q.get(timeout=0.1)
                if isinstance(chunk, Exception):
                    raise chunk
                yield chunk
            except queue.Empty:
                continue

        thread.join()


# =============================================================================
# CLI Provider (使用 Claude CLI)
# =============================================================================

class CLIProvider(LLMProvider):
    """Claude CLI Provider"""

    def __init__(self):
        super().__init__(
            name="cli",
            capabilities={
                ProviderCapability.TEXT,
                ProviderCapability.STREAM,
                ProviderCapability.VISION,  # CLI 支持读取文件
            }
        )

    def get_model_name(self, tier: ModelTier) -> str:
        # CLI 使用默认模型
        return "claude-cli"

    async def complete(
        self,
        messages: list[Message],
        system_prompt: Optional[str] = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        tools: Optional[list[dict]] = None,
    ) -> CompletionResponse:
        """通过 CLI 完成请求"""
        # 将消息转换为单个 prompt
        prompt_parts = []
        for msg in messages:
            for block in msg.content:
                if block.type == ContentType.TEXT:
                    if msg.role == "user":
                        prompt_parts.append(f"User: {block.text}")
                    else:
                        prompt_parts.append(f"Assistant: {block.text}")

        prompt = "\n\n".join(prompt_parts)

        # 导入现有的 CLI 调用逻辑
        from src.services.llm import LLMService
        llm = LLMService()
        result = await llm._call_cli(prompt, system_prompt, max_tokens)

        return CompletionResponse(
            text=result,
            stop_reason="end_turn",
            usage={},  # CLI 不返回 token 统计
        )

    async def stream(
        self,
        messages: list[Message],
        system_prompt: Optional[str] = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: Optional[int] = None,
    ) -> AsyncIterator[str]:
        """CLI 流式生成（模拟）"""
        response = await self.complete(messages, system_prompt, tier, max_tokens)
        # 分块返回
        chunk_size = 50
        text = response.text
        for i in range(0, len(text), chunk_size):
            yield text[i:i + chunk_size]
            await asyncio.sleep(0.01)


# =============================================================================
# Provider 管理器
# =============================================================================

class ProviderManager:
    """Provider 管理器"""

    def __init__(self):
        self._providers: dict[str, LLMProvider] = {}
        self._default_provider: Optional[str] = None

    def register(self, provider: LLMProvider, default: bool = False) -> None:
        """注册 Provider"""
        self._providers[provider.name] = provider
        if default or self._default_provider is None:
            self._default_provider = provider.name
        logger.info(f"Registered LLM provider: {provider.name}")

    def get(self, name: Optional[str] = None) -> LLMProvider:
        """获取 Provider"""
        name = name or self._default_provider
        if name not in self._providers:
            raise ValueError(f"Unknown provider: {name}")
        return self._providers[name]

    def get_for_capability(self, capability: ProviderCapability) -> Optional[LLMProvider]:
        """获取支持指定能力的 Provider"""
        # 优先使用默认 provider
        if self._default_provider:
            provider = self._providers.get(self._default_provider)
            if provider and provider.supports(capability):
                return provider

        # 查找其他支持的 provider
        for provider in self._providers.values():
            if provider.supports(capability):
                return provider

        return None

    @property
    def default(self) -> Optional[LLMProvider]:
        """获取默认 Provider"""
        if self._default_provider:
            return self._providers.get(self._default_provider)
        return None


# =============================================================================
# 全局实例
# =============================================================================

_provider_manager: Optional[ProviderManager] = None


def get_provider_manager() -> ProviderManager:
    """获取 Provider 管理器单例"""
    global _provider_manager
    if _provider_manager is None:
        _provider_manager = ProviderManager()

        # 注册默认 providers
        try:
            # 尝试注册 Anthropic Provider
            _provider_manager.register(AnthropicProvider(), default=True)
        except Exception as e:
            logger.warning(f"Failed to register Anthropic provider: {e}")

        # 注册 CLI Provider 作为备用
        _provider_manager.register(CLIProvider())

    return _provider_manager


__all__ = [
    "ModelTier",
    "ProviderCapability",
    "BudgetConfig",
    "BudgetUsage",
    "BudgetManager",
    "BudgetExceededError",
    "estimate_tokens",
    "CallContext",
    "ContentType",
    "ContentBlock",
    "Message",
    "CompletionResponse",
    "LLMProvider",
    "AnthropicProvider",
    "CLIProvider",
    "ProviderManager",
    "get_provider_manager",
]
