"""OpenAI Responses API 适配器

支持 OpenAI 的新 Responses API (o1, o3 等推理模型)。
此 API 与传统 Chat Completions API 的主要区别：
- 不同的消息格式（input 而非 messages）
- 支持推理 token 统计
- 不同的流式响应格式

使用示例:
    adapter = OpenAIResponsesAdapter(
        api_key="sk-xxx",
        base_url="https://api.openai.com/v1",
        default_model="o1"
    )

    response = await adapter.complete(CompletionRequest(
        messages=[create_message("user", "Solve this problem...")],
        max_tokens=4096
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

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "o1"

CONNECT_TIMEOUT = 10.0
READ_TIMEOUT = 180.0  # Responses API 可能需要更长时间
STREAM_TIMEOUT = 120.0


class OpenAIResponsesAdapter(LLMAdapter):
    """OpenAI Responses API 适配器

    适用于 o1、o3 等推理模型。
    支持:
    - 文本生成
    - 流式输出
    - 工具调用
    """

    adapter_type = AdapterType.OPENAI_RESPONSES

    def __init__(self, api_key: str, base_url: Optional[str] = None,
                 default_model: Optional[str] = None, **kwargs):
        """初始化 OpenAI Responses 适配器"""
        super().__init__(api_key, base_url, default_model, **kwargs)
        self.base_url = self._normalize_openai_url(base_url or DEFAULT_BASE_URL)
        self._timeout = httpx.Timeout(
            connect=CONNECT_TIMEOUT,
            read=READ_TIMEOUT,
            write=30.0,
            pool=5.0
        )

    def _normalize_openai_url(self, url: str) -> str:
        """归一化 URL"""
        url = url.rstrip("/")
        if not url.endswith("/v1"):
            url = f"{url}/v1"
        return url

    def _get_default_model(self) -> str:
        return DEFAULT_MODEL

    def _get_http_client(self) -> httpx.AsyncClient:
        """获取 HTTP 客户端"""
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                timeout=self._timeout,
            )
        return self._http_client

    def _convert_messages(self, messages: list[Message]) -> list[dict]:
        """转换消息格式为 Responses API 格式

        Responses API 使用 input 数组，支持的元素类型：
        - {"role": "user/system/developer", "content": "..."}  用户/系统消息
        - {"type": "function_call", "call_id": "...", "name": "...", "arguments": "..."}  助手的工具调用
        - {"type": "function_call_output", "call_id": "...", "output": "..."}  工具结果
        """
        result = []
        for msg in messages:
            role = msg.role.value
            # Responses API 用 "developer" 替代 "system"
            if role == "system":
                role = "developer"

            # 简单文本消息
            if isinstance(msg.content, str):
                result.append({"role": role, "content": msg.content})
                continue

            # 复杂内容 - 转换为 content 数组
            content_parts = []
            for c in msg.content:
                if c.type == "text":
                    content_parts.append({
                        "type": "input_text",
                        "text": c.text or ""
                    })
                elif c.type == "image_url":
                    # Cherry Studio: input_image 必须带 detail: "auto"
                    content_parts.append({
                        "type": "input_image",
                        "detail": "auto",
                        "image_url": c.image_url,
                    })
                elif c.type == "tool_use":
                    # 助手的工具调用 → Response API function_call 格式
                    args = c.tool_input or {}
                    if isinstance(args, dict):
                        args = json.dumps(args, ensure_ascii=False)
                    result.append({
                        "type": "function_call",
                        "call_id": c.tool_call_id or "",
                        "name": c.tool_name or "",
                        "arguments": args,
                    })
                    continue
                elif c.type == "tool_result":
                    # 工具结果 → Response API function_call_output 格式
                    result.append({
                        "type": "function_call_output",
                        "call_id": c.tool_call_id,
                        "output": c.tool_result or ""
                    })
                    continue

            if content_parts:
                if len(content_parts) == 1 and content_parts[0]["type"] == "input_text":
                    result.append({"role": role, "content": content_parts[0]["text"]})
                else:
                    result.append({"role": role, "content": content_parts})

        return result

    def _convert_tools(self, tools: Optional[list[ToolDefinition]]) -> Optional[list[dict]]:
        """转换工具定义为 OpenAI Responses API 格式

        Response API 的工具格式与 Chat API 略有不同：
        - 使用 name 而非 function.name
        - parameters 需要确保有 type: object
        - 不设置 strict: true（MCP 工具的 schema 通常不符合严格模式要求）
        """
        if not tools:
            return None

        result = []
        for t in tools:
            # 确保 parameters 有正确的格式
            params = t.parameters if t.parameters else {}
            if "type" not in params:
                params = {"type": "object", **params}

            result.append({
                "type": "function",
                "name": t.name,
                "description": t.description,
                "parameters": params,
            })
        return result

    def _parse_tool_calls(self, output: list[dict]) -> list[ToolCall]:
        """从 output 中解析工具调用"""
        result = []
        for item in output:
            if item.get("type") == "function_call":
                try:
                    args = item.get("arguments", "{}")
                    if isinstance(args, str):
                        args = json.loads(args)
                    result.append(ToolCall(
                        id=item.get("call_id", ""),
                        name=item.get("name", ""),
                        arguments=args
                    ))
                except json.JSONDecodeError:
                    logger.warning(f"Failed to parse tool call: {item}")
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
        """测试连接"""
        start = time.monotonic()
        try:
            models = await self.fetch_models()
            latency = int((time.monotonic() - start) * 1000)
            return AdapterTestResult(
                success=True,
                models=models,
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

        使用 /models 端点，过滤出支持 Responses API 的模型。
        """
        client = self._get_http_client()
        try:
            response = await client.get("/models")
            if response.status_code != 200:
                self._handle_error_response(response)

            data = response.json()
            models = []
            for m in data.get("data", []):
                model_id = m.get("id", "")
                # 过滤只保留 o1/o3 系列模型
                if any(x in model_id.lower() for x in ["o1", "o3"]):
                    models.append(ModelInfo(
                        id=model_id,
                        name=model_id,
                        supports_tools=True,
                        supports_vision="vision" in model_id,
                    ))
            return sorted(models, key=lambda x: x.id)
        except httpx.ConnectError as e:
            raise ConnectionError(
                f"Failed to connect to OpenAI API: {e}",
                adapter_type=self.adapter_type
            )

    async def complete(self, request: CompletionRequest) -> CompletionResponse:
        """完成请求"""
        client = self._get_http_client()
        model = self._get_model(request)

        payload = {
            "model": model,
            "input": self._convert_messages(request.messages),
        }

        if request.max_tokens:
            payload["max_output_tokens"] = request.max_tokens
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.tools:
            payload["tools"] = self._convert_tools(request.tools)
            if request.tool_choice:
                payload["tool_choice"] = request.tool_choice

        payload.update(request.extra)

        tools_in_payload = payload.get("tools")
        logger.info(
            f"[OpenAI Responses] Sending request: model={model}, "
            f"tools_count={len(request.tools) if request.tools else 0}, "
            f"tools_in_payload={len(tools_in_payload) if tools_in_payload else 0}, "
            f"tool_choice={request.tool_choice}"
        )
        if tools_in_payload:
            logger.info(
                f"[OpenAI Responses] Tool names: {[t.get('name') for t in tools_in_payload[:5]]}"
            )

        try:
            response = await client.post("/responses", json=payload)
            if response.status_code != 200:
                logger.error(
                    f"[OpenAI Responses] API error: status={response.status_code}, "
                    f"body={response.text[:500]}"
                )
                self._handle_error_response(response)

            data = response.json()
            output = data.get("output", [])
            usage_data = data.get("usage", {})

            logger.info(
                f"[OpenAI Responses] Response: status={data.get('status')}, "
                f"output_count={len(output)}"
            )

            # 提取文本和工具调用
            text_parts = []
            thinking_parts = []
            function_calls = []
            for item in output:
                if item.get("type") == "message":
                    for content in item.get("content", []):
                        if content.get("type") == "output_text":
                            text_parts.append(content.get("text", ""))
                elif item.get("type") == "function_call":
                    function_calls.append(item)
                elif item.get("type") == "reasoning":
                    # o1/o3 reasoning output
                    for summary in item.get("summary", []):
                        if summary.get("type") == "summary_text":
                            thinking_parts.append(summary.get("text", ""))

            # 解析所有工具调用
            tool_calls = self._parse_tool_calls(function_calls) if function_calls else []

            logger.info(
                f"[OpenAI Responses] Parsed: text_length={len(''.join(text_parts))}, "
                f"tool_calls_count={len(tool_calls)}"
            )

            return CompletionResponse(
                text="".join(text_parts),
                usage=UsageInfo(
                    input_tokens=usage_data.get("input_tokens", 0),
                    output_tokens=usage_data.get("output_tokens", 0),
                    total_tokens=usage_data.get("total_tokens", 0),
                ),
                tool_calls=tool_calls,
                finish_reason=data.get("status", "completed"),
                model=data.get("model", model),
                thinking_content="".join(thinking_parts),
                raw_response=data,
            )
        except httpx.ConnectError as e:
            raise ConnectionError(
                f"Failed to connect to OpenAI API: {e}",
                adapter_type=self.adapter_type
            )

    async def stream(self, request: CompletionRequest) -> AsyncIterator[StreamChunk]:
        """流式生成"""
        client = self._get_http_client()
        model = self._get_model(request)

        payload = {
            "model": model,
            "input": self._convert_messages(request.messages),
            "stream": True,
        }

        if request.max_tokens:
            payload["max_output_tokens"] = request.max_tokens
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.tools:
            payload["tools"] = self._convert_tools(request.tools)
            if request.tool_choice:
                payload["tool_choice"] = request.tool_choice

        payload.update(request.extra)

        try:
            async with client.stream(
                "POST",
                "/responses",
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

                collected_tool_calls: list[dict] = []

                async for line in response.aiter_lines():
                    if not line or not line.startswith("data: "):
                        continue

                    data_str = line[6:]
                    if data_str == "[DONE]":
                        break

                    try:
                        data = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue

                    event_type = data.get("type", "")
                    text = ""
                    thinking = ""

                    # 处理不同事件类型
                    if event_type == "response.output_text.delta":
                        text = data.get("delta", "")
                    elif event_type in (
                        "response.reasoning_summary_text.delta",
                        "response.reasoning_text.delta",
                        "response.reasoning.delta",
                    ) or (event_type.startswith("response.reasoning") and event_type.endswith(".delta")):
                        # o1/o3 reasoning/thinking content (summary or delta)
                        thinking = data.get("delta", "")
                    elif event_type == "response.output_item.added":
                        item = data.get("item", {})
                        if item.get("type") == "reasoning":
                            # 代理返回 reasoning 输出项（即使无 summary 文本也表示正在推理）
                            thinking = "__reasoning_start__"
                    elif event_type == "response.output_item.done":
                        item = data.get("item", {})
                        if item.get("type") == "function_call":
                            collected_tool_calls.append(item)
                        elif item.get("type") == "reasoning":
                            # Cherry Studio 模式: 不在 output_item.done 关闭思考
                            # 而是提取 item.summary 中的批量文本作为回退
                            summary_list = item.get("summary", [])
                            if summary_list:
                                parts = []
                                for s in summary_list:
                                    if s.get("type") == "summary_text" and s.get("text"):
                                        parts.append(s["text"])
                                if parts:
                                    thinking = "\n".join(parts)
                    elif event_type == "response.function_call_arguments.delta":
                        # 收集工具调用参数
                        pass
                    elif event_type == "response.completed":
                        # 最终响应
                        usage_data = data.get("response", {}).get("usage", {})
                        usage = UsageInfo(
                            input_tokens=usage_data.get("input_tokens", 0),
                            output_tokens=usage_data.get("output_tokens", 0),
                            total_tokens=usage_data.get("total_tokens", 0),
                        )
                        tool_calls = self._parse_tool_calls(collected_tool_calls) if collected_tool_calls else None
                        yield StreamChunk(
                            text="",
                            is_final=True,
                            usage=usage,
                            tool_calls=tool_calls,
                            finish_reason="completed",
                        )
                        break

                    if text or thinking:
                        yield StreamChunk(text=text, thinking=thinking, is_final=False)

        except httpx.ConnectError as e:
            raise ConnectionError(
                f"Failed to connect to OpenAI API: {e}",
                adapter_type=self.adapter_type
            )


__all__ = ["OpenAIResponsesAdapter"]
