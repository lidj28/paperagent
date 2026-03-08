"""Anthropic Messages API 适配器

支持 Anthropic Claude 模型 (Claude 3, Claude 4 系列)。

使用示例:
    adapter = AnthropicAdapter(
        api_key="sk-ant-xxx",
        default_model="claude-sonnet-4-20250514"
    )

    response = await adapter.complete(CompletionRequest(
        messages=[create_message("user", "Hello!")],
        max_tokens=1024
    ))
"""

import json
import logging
import time
from typing import Any, AsyncIterator, Optional

import httpx

from .base import (
    LLMAdapter,
    AdapterType,
    CompletionRequest,
    CompletionResponse,
    StreamChunk,
    ModelInfo,
    AdapterTestResult,
    UsageInfo,
    ToolCall,
    ToolDefinition,
    Message,
    MessageRole,
    MessageContent,
    AdapterError,
    AuthenticationError,
    RateLimitError,
    InvalidRequestError,
    ConnectionError,
)

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.anthropic.com"
DEFAULT_MODEL = "claude-sonnet-4-20250514"
API_VERSION = "2023-06-01"

CONNECT_TIMEOUT = 10.0
READ_TIMEOUT = 120.0
STREAM_TIMEOUT = 60.0

# 已知的 Claude 模型
KNOWN_MODELS = [
    ModelInfo(
        id="claude-opus-4-20250514",
        name="Claude Opus 4",
        context_window=200000,
        max_output_tokens=32000,
        supports_vision=True,
        supports_tools=True,
    ),
    ModelInfo(
        id="claude-sonnet-4-20250514",
        name="Claude Sonnet 4",
        context_window=200000,
        max_output_tokens=16000,
        supports_vision=True,
        supports_tools=True,
    ),
    ModelInfo(
        id="claude-3-5-sonnet-20241022",
        name="Claude 3.5 Sonnet",
        context_window=200000,
        max_output_tokens=8192,
        supports_vision=True,
        supports_tools=True,
    ),
    ModelInfo(
        id="claude-3-5-haiku-20241022",
        name="Claude 3.5 Haiku",
        context_window=200000,
        max_output_tokens=8192,
        supports_vision=True,
        supports_tools=True,
    ),
    ModelInfo(
        id="claude-3-opus-20240229",
        name="Claude 3 Opus",
        context_window=200000,
        max_output_tokens=4096,
        supports_vision=True,
        supports_tools=True,
    ),
    ModelInfo(
        id="claude-3-sonnet-20240229",
        name="Claude 3 Sonnet",
        context_window=200000,
        max_output_tokens=4096,
        supports_vision=True,
        supports_tools=True,
    ),
    ModelInfo(
        id="claude-3-haiku-20240307",
        name="Claude 3 Haiku",
        context_window=200000,
        max_output_tokens=4096,
        supports_vision=True,
        supports_tools=True,
    ),
]


class AnthropicAdapter(LLMAdapter):
    """Anthropic Messages API 适配器

    支持:
    - 文本生成
    - 流式输出
    - 工具调用
    - Vision (图像输入)
    - PDF 输入 (部分模型)
    """

    adapter_type = AdapterType.ANTHROPIC

    def __init__(self, api_key: str, base_url: Optional[str] = None,
                 default_model: Optional[str] = None, **kwargs):
        """初始化 Anthropic 适配器"""
        super().__init__(api_key, base_url, default_model, **kwargs)
        self.base_url = self._normalize_anthropic_url(base_url or DEFAULT_BASE_URL)
        self._timeout = httpx.Timeout(
            connect=CONNECT_TIMEOUT,
            read=READ_TIMEOUT,
            write=30.0,
            pool=5.0
        )

    def _normalize_anthropic_url(self, url: str) -> str:
        """归一化 Anthropic URL

        Anthropic API 不需要 /v1 后缀。
        """
        url = url.rstrip("/")
        # 移除可能的 /v1 后缀
        if url.endswith("/v1"):
            url = url[:-3]
        return url

    def _get_default_model(self) -> str:
        return DEFAULT_MODEL

    def _get_http_client(self) -> httpx.AsyncClient:
        """获取 HTTP 客户端"""
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": API_VERSION,
                    "Content-Type": "application/json",
                },
                timeout=self._timeout,
            )
        return self._http_client

    def _convert_messages(self, messages: list[Message]) -> tuple[Optional[str], list[dict]]:
        """转换消息格式为 Anthropic API 格式

        Returns:
            tuple: (system_prompt, messages)
        """
        system_prompt = None
        result = []

        for msg in messages:
            # 提取 system prompt
            if msg.role == MessageRole.SYSTEM:
                if isinstance(msg.content, str):
                    system_prompt = msg.content
                else:
                    system_prompt = msg.get_text()
                continue

            role = "user" if msg.role == MessageRole.USER else "assistant"

            # 简单文本消息
            if isinstance(msg.content, str):
                result.append({"role": role, "content": msg.content})
                continue

            # 复杂内容
            content_parts = []
            for c in msg.content:
                if c.type == "text":
                    content_parts.append({"type": "text", "text": c.text or ""})
                elif c.type == "image_url":
                    # 处理 base64 或 URL
                    if c.image_url and c.image_url.startswith("data:"):
                        # data:image/png;base64,xxxxx
                        parts = c.image_url.split(",", 1)
                        if len(parts) == 2:
                            media_type = parts[0].split(":")[1].split(";")[0]
                            content_parts.append({
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": media_type,
                                    "data": parts[1]
                                }
                            })
                    else:
                        # URL 格式
                        content_parts.append({
                            "type": "image",
                            "source": {
                                "type": "url",
                                "url": c.image_url
                            }
                        })
                elif c.type == "file" and c.file_data:
                    # PDF / 文件 → Anthropic document 内容块
                    content_parts.append({
                        "type": "document",
                        "source": {
                            "type": "base64",
                            "media_type": c.mime_type or "application/pdf",
                            "data": c.file_data,
                        },
                    })
                elif c.type == "tool_use":
                    content_parts.append({
                        "type": "tool_use",
                        "id": c.tool_call_id,
                        "name": c.tool_name,
                        "input": c.tool_input,
                    })
                elif c.type == "tool_result":
                    content_parts.append({
                        "type": "tool_result",
                        "tool_use_id": c.tool_call_id,
                        "content": c.tool_result or "",
                    })

            if content_parts:
                result.append({"role": role, "content": content_parts})

        return system_prompt, result

    def _convert_tools(self, tools: Optional[list[ToolDefinition]]) -> Optional[list[dict]]:
        """转换工具定义为 Anthropic API 格式"""
        if not tools:
            return None
        return [
            {
                "name": t.name,
                "description": t.description,
                "input_schema": t.parameters,
            }
            for t in tools
        ]

    def _parse_tool_calls(self, content: list[dict]) -> list[ToolCall]:
        """从响应内容中解析工具调用"""
        result = []
        for item in content:
            if item.get("type") == "tool_use":
                result.append(ToolCall(
                    id=item.get("id", ""),
                    name=item.get("name", ""),
                    arguments=item.get("input", {})
                ))
        return result

    def _handle_error_response(self, response: httpx.Response) -> None:
        """处理错误响应"""
        status = response.status_code
        try:
            error_data = response.json()
            error_msg = error_data.get("error", {}).get("message", response.text)
        except Exception:
            error_msg = response.text

        if status == 401:
            raise AuthenticationError(
                f"Authentication failed: {error_msg}",
                status_code=status,
                adapter_type=self.adapter_type
            )
        elif status == 429:
            retry_after = response.headers.get("retry-after")
            raise RateLimitError(
                f"Rate limit exceeded: {error_msg}",
                status_code=status,
                retry_after=int(retry_after) if retry_after else None,
                adapter_type=self.adapter_type
            )
        elif status == 400:
            raise InvalidRequestError(
                f"Invalid request: {error_msg}",
                status_code=status,
                adapter_type=self.adapter_type
            )
        else:
            raise AdapterError(
                f"API error ({status}): {error_msg}",
                status_code=status,
                adapter_type=self.adapter_type
            )

    async def test_connection(self) -> AdapterTestResult:
        """测试连接

        Anthropic 没有 /models 端点，使用简单的消息请求测试。
        """
        start = time.monotonic()
        try:
            # 发送一个最小请求测试连接
            client = self._get_http_client()
            response = await client.post(
                "/v1/messages",
                json={
                    "model": self._get_model(CompletionRequest(messages=[])),
                    "max_tokens": 10,
                    "messages": [{"role": "user", "content": "Hi"}]
                }
            )

            latency = int((time.monotonic() - start) * 1000)

            if response.status_code == 200:
                return AdapterTestResult(
                    success=True,
                    models=KNOWN_MODELS.copy(),
                    latency_ms=latency
                )
            else:
                self._handle_error_response(response)
                return AdapterTestResult(success=False)  # 不会到达这里

        except AdapterError as e:
            latency = int((time.monotonic() - start) * 1000)
            return AdapterTestResult(
                success=False,
                error=str(e),
                latency_ms=latency
            )
        except Exception as e:
            latency = int((time.monotonic() - start) * 1000)
            return AdapterTestResult(
                success=False,
                error=AdapterError._sanitize(str(e)),
                latency_ms=latency
            )

    async def fetch_models(self) -> list[ModelInfo]:
        """获取模型列表

        Anthropic 没有模型列表 API，返回已知模型。
        """
        return KNOWN_MODELS.copy()

    async def complete(self, request: CompletionRequest) -> CompletionResponse:
        """完成请求"""
        client = self._get_http_client()
        model = self._get_model(request)
        system_prompt, messages = self._convert_messages(request.messages)

        payload = {
            "model": model,
            "max_tokens": request.max_tokens or 4096,
            "messages": messages,
        }

        if system_prompt:
            payload["system"] = system_prompt
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.tools:
            payload["tools"] = self._convert_tools(request.tools)
            if request.tool_choice:
                # Anthropic tool_choice 格式
                if request.tool_choice == "auto":
                    payload["tool_choice"] = {"type": "auto"}
                elif request.tool_choice == "none":
                    payload["tool_choice"] = {"type": "none"}
                elif request.tool_choice == "required":
                    payload["tool_choice"] = {"type": "any"}

        payload.update(request.extra)

        try:
            response = await client.post("/v1/messages", json=payload)
            if response.status_code != 200:
                self._handle_error_response(response)

            data = response.json()
            content = data.get("content", [])
            usage_data = data.get("usage", {})

            # 提取文本、思考内容和工具调用
            text_parts = []
            thinking_parts = []
            tool_calls = []
            for item in content:
                if item.get("type") == "text":
                    text_parts.append(item.get("text", ""))
                elif item.get("type") == "thinking":
                    thinking_parts.append(item.get("thinking", "") or item.get("text", ""))
                elif item.get("type") == "tool_use":
                    tool_calls.append(ToolCall(
                        id=item.get("id", ""),
                        name=item.get("name", ""),
                        arguments=item.get("input", {})
                    ))

            return CompletionResponse(
                text="".join(text_parts),
                usage=UsageInfo(
                    input_tokens=usage_data.get("input_tokens", 0),
                    output_tokens=usage_data.get("output_tokens", 0),
                ),
                tool_calls=tool_calls,
                finish_reason=data.get("stop_reason", "end_turn"),
                model=data.get("model", model),
                thinking_content="".join(thinking_parts),
                raw_response=data,
            )
        except httpx.ConnectError as e:
            raise ConnectionError(
                f"Failed to connect to Anthropic API: {e}",
                adapter_type=self.adapter_type
            )

    async def stream(self, request: CompletionRequest) -> AsyncIterator[StreamChunk]:
        """流式生成

        Anthropic 使用 SSE 格式，每个事件包含 event: 和 data: 两行。
        事件类型：
        - message_start: 消息开始
        - content_block_start: 内容块开始（text 或 tool_use）
        - content_block_delta: 内容块增量（text_delta 或 input_json_delta）
        - content_block_stop: 内容块结束
        - message_delta: 消息增量（包含 stop_reason 和 usage）
        - message_stop: 消息结束
        - ping: 心跳
        """
        client = self._get_http_client()
        model = self._get_model(request)
        system_prompt, messages = self._convert_messages(request.messages)

        payload = {
            "model": model,
            "max_tokens": request.max_tokens or 4096,
            "messages": messages,
            "stream": True,
        }

        if system_prompt:
            payload["system"] = system_prompt
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.tools:
            payload["tools"] = self._convert_tools(request.tools)

        payload.update(request.extra)

        try:
            async with client.stream(
                "POST",
                "/v1/messages",
                json=payload,
                timeout=httpx.Timeout(
                    connect=CONNECT_TIMEOUT,
                    read=STREAM_TIMEOUT,
                    write=30.0,
                    pool=5.0
                )
            ) as response:
                if response.status_code != 200:
                    await response.aread()
                    self._handle_error_response(response)

                collected_tool_calls: dict[str, dict] = {}
                current_tool_id: Optional[str] = None
                current_event: Optional[str] = None
                input_tokens: int = 0

                async for line in response.aiter_lines():
                    if not line:
                        continue

                    # 处理 Anthropic SSE 格式：event: 行 + data: 行
                    if line.startswith("event: "):
                        current_event = line[7:].strip()
                        continue

                    if not line.startswith("data: "):
                        continue

                    data_str = line[6:]
                    if data_str == "[DONE]":
                        break

                    try:
                        data = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue

                    # 使用 event 行的类型，或 data 中的 type
                    event_type = current_event or data.get("type", "")
                    current_event = None  # 重置 event 状态

                    if event_type == "message_start":
                        # 提取 input tokens
                        msg = data.get("message", {})
                        usage = msg.get("usage", {})
                        input_tokens = usage.get("input_tokens", 0)

                    elif event_type == "content_block_start":
                        block = data.get("content_block", {})
                        if block.get("type") == "tool_use":
                            current_tool_id = block.get("id", "")
                            collected_tool_calls[current_tool_id] = {
                                "id": current_tool_id,
                                "name": block.get("name", ""),
                                "input": ""
                            }
                        elif block.get("type") == "thinking":
                            initial_thinking = block.get("thinking", "") or block.get("text", "")
                            if initial_thinking:
                                yield StreamChunk(thinking=initial_thinking, is_final=False)
                        elif block.get("type") == "text":
                            # 文本块开始，可能包含初始文本
                            initial_text = block.get("text", "")
                            if initial_text:
                                yield StreamChunk(text=initial_text, is_final=False)

                    elif event_type == "content_block_delta":
                        delta = data.get("delta", {})
                        delta_type = delta.get("type", "")

                        if delta_type == "text_delta":
                            yield StreamChunk(text=delta.get("text", ""), is_final=False)
                        elif delta_type == "thinking_delta":
                            yield StreamChunk(thinking=delta.get("thinking", ""), is_final=False)
                        elif delta_type == "input_json_delta" and current_tool_id:
                            if current_tool_id in collected_tool_calls:
                                collected_tool_calls[current_tool_id]["input"] += delta.get("partial_json", "")

                    elif event_type == "content_block_stop":
                        current_tool_id = None

                    elif event_type == "message_delta":
                        delta = data.get("delta", {})
                        usage_data = data.get("usage", {})

                        # 解析工具调用
                        tool_calls = None
                        if collected_tool_calls:
                            tool_calls = []
                            for tc in collected_tool_calls.values():
                                try:
                                    input_data = json.loads(tc["input"]) if tc["input"] else {}
                                except json.JSONDecodeError:
                                    input_data = {}
                                tool_calls.append(ToolCall(
                                    id=tc["id"],
                                    name=tc["name"],
                                    arguments=input_data
                                ))

                        yield StreamChunk(
                            text="",
                            is_final=True,
                            usage=UsageInfo(
                                input_tokens=input_tokens,
                                output_tokens=usage_data.get("output_tokens", 0),
                            ),
                            tool_calls=tool_calls,
                            finish_reason=delta.get("stop_reason", "end_turn"),
                        )

                    elif event_type == "ping":
                        # 心跳事件，忽略
                        pass

        except httpx.ConnectError as e:
            raise ConnectionError(
                f"Failed to connect to Anthropic API: {e}",
                adapter_type=self.adapter_type
            )


__all__ = ["AnthropicAdapter"]
