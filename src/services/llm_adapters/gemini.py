"""Google Gemini API 适配器

支持 Google Gemini 模型 (Gemini Pro, Gemini Flash 等)。

使用示例:
    adapter = GeminiAdapter(
        api_key="AIza...",
        default_model="gemini-2.0-flash"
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

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL = "gemini-2.0-flash"

CONNECT_TIMEOUT = 10.0
READ_TIMEOUT = 120.0
STREAM_TIMEOUT = 60.0


class GeminiAdapter(LLMAdapter):
    """Google Gemini API 适配器

    支持:
    - 文本生成
    - 流式输出
    - 工具调用 (Function Calling)
    - Vision (图像输入)
    """

    adapter_type = AdapterType.GEMINI

    def __init__(self, api_key: str, base_url: Optional[str] = None,
                 default_model: Optional[str] = None, **kwargs):
        """初始化 Gemini 适配器"""
        super().__init__(api_key, base_url, default_model, **kwargs)
        self.base_url = self._normalize_gemini_url(base_url or DEFAULT_BASE_URL)
        self._timeout = httpx.Timeout(
            connect=CONNECT_TIMEOUT,
            read=READ_TIMEOUT,
            write=30.0,
            pool=5.0
        )

    def _normalize_gemini_url(self, url: str) -> str:
        """归一化 Gemini URL"""
        url = url.rstrip("/")
        # 移除可能的 /v1 后缀（Gemini 使用 /v1beta）
        if url.endswith("/v1"):
            url = url[:-3] + "/v1beta"
        elif not url.endswith("/v1beta"):
            url = f"{url}/v1beta"
        return url

    def _get_default_model(self) -> str:
        return DEFAULT_MODEL

    def _get_http_client(self) -> httpx.AsyncClient:
        """获取 HTTP 客户端"""
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "Content-Type": "application/json",
                },
                timeout=self._timeout,
            )
        return self._http_client

    def _get_endpoint(self, model: str, stream: bool = False) -> str:
        """获取 API 端点"""
        action = "streamGenerateContent" if stream else "generateContent"
        return f"/models/{model}:{action}?key={self.api_key}"

    def _convert_messages(self, messages: list[Message]) -> tuple[Optional[str], list[dict]]:
        """转换消息格式为 Gemini API 格式

        Returns:
            tuple: (system_instruction, contents)
        """
        system_instruction = None
        contents = []

        for msg in messages:
            # 提取 system instruction
            if msg.role == MessageRole.SYSTEM:
                if isinstance(msg.content, str):
                    system_instruction = msg.content
                else:
                    system_instruction = msg.get_text()
                continue

            role = "user" if msg.role == MessageRole.USER else "model"

            # 简单文本消息
            if isinstance(msg.content, str):
                contents.append({
                    "role": role,
                    "parts": [{"text": msg.content}]
                })
                continue

            # 复杂内容
            parts = []
            for c in msg.content:
                if c.type == "text":
                    parts.append({"text": c.text or ""})
                elif c.type == "image_url":
                    # 处理 base64 或 URL
                    if c.image_url and c.image_url.startswith("data:"):
                        # data:image/png;base64,xxxxx
                        url_parts = c.image_url.split(",", 1)
                        if len(url_parts) == 2:
                            media_type = url_parts[0].split(":")[1].split(";")[0]
                            parts.append({
                                "inline_data": {
                                    "mime_type": media_type,
                                    "data": url_parts[1]
                                }
                            })
                    else:
                        # URL - Gemini 需要先下载
                        parts.append({
                            "file_data": {
                                "file_uri": c.image_url
                            }
                        })
                elif c.type == "file" and c.file_data:
                    # PDF / 文件 → Gemini inline_data
                    parts.append({
                        "inline_data": {
                            "mime_type": c.mime_type or "application/pdf",
                            "data": c.file_data,
                        }
                    })
                elif c.type == "tool_result":
                    parts.append({
                        "functionResponse": {
                            "name": c.tool_name or "",
                            "response": {"result": c.tool_result or ""}
                        }
                    })

            if parts:
                contents.append({"role": role, "parts": parts})

        return system_instruction, contents

    def _convert_tools(self, tools: Optional[list[ToolDefinition]]) -> Optional[list[dict]]:
        """转换工具定义为 Gemini API 格式"""
        if not tools:
            return None

        function_declarations = []
        for t in tools:
            # Gemini 使用不同的参数格式
            parameters = t.parameters.copy()
            # 移除 additionalProperties（Gemini 不支持）
            if "additionalProperties" in parameters:
                del parameters["additionalProperties"]

            function_declarations.append({
                "name": t.name,
                "description": t.description,
                "parameters": parameters,
            })

        return [{"function_declarations": function_declarations}]

    def _parse_tool_calls(self, parts: list[dict]) -> list[ToolCall]:
        """从响应 parts 中解析工具调用"""
        result = []
        for part in parts:
            if "functionCall" in part:
                fc = part["functionCall"]
                result.append(ToolCall(
                    id=f"call_{fc.get('name', '')}_{len(result)}",
                    name=fc.get("name", ""),
                    arguments=fc.get("args", {})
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

        if status == 401 or status == 403:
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
        """获取模型列表"""
        client = self._get_http_client()
        try:
            response = await client.get(f"/models?key={self.api_key}")
            if response.status_code != 200:
                self._handle_error_response(response)

            data = response.json()
            models = []
            for m in data.get("models", []):
                name = m.get("name", "")
                # 只保留 gemini 模型
                if "gemini" in name.lower():
                    model_id = name.split("/")[-1]  # 移除 "models/" 前缀
                    supported_methods = m.get("supportedGenerationMethods", [])
                    models.append(ModelInfo(
                        id=model_id,
                        name=m.get("displayName", model_id),
                        context_window=m.get("inputTokenLimit"),
                        max_output_tokens=m.get("outputTokenLimit"),
                        supports_vision="vision" in model_id.lower() or "pro" in model_id.lower(),
                        supports_tools="generateContent" in supported_methods,
                    ))
            return sorted(models, key=lambda x: x.id)
        except httpx.ConnectError as e:
            raise ConnectionError(
                f"Failed to connect to Gemini API: {e}",
                adapter_type=self.adapter_type
            )

    async def complete(self, request: CompletionRequest) -> CompletionResponse:
        """完成请求"""
        client = self._get_http_client()
        model = self._get_model(request)
        system_instruction, contents = self._convert_messages(request.messages)

        payload = {
            "contents": contents,
        }

        # 生成配置
        generation_config = {}
        if request.max_tokens:
            generation_config["maxOutputTokens"] = request.max_tokens
        if request.temperature is not None:
            generation_config["temperature"] = request.temperature

        # Merge extra generationConfig / thinkingConfig if provided
        extra = dict(request.extra) if request.extra else {}
        extra_generation = extra.pop("generationConfig", None) or extra.pop("generation_config", None)
        extra_thinking = extra.pop("thinkingConfig", None) or extra.pop("thinking_config", None)
        if extra_thinking:
            extra_generation = {**(extra_generation or {}), "thinkingConfig": extra_thinking}
        if extra_generation:
            generation_config.update(extra_generation)
        if generation_config:
            payload["generationConfig"] = generation_config

        # System instruction
        if system_instruction:
            payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}

        # 工具
        if request.tools:
            payload["tools"] = self._convert_tools(request.tools)
            if request.tool_choice:
                # Gemini tool_config 格式
                if request.tool_choice == "auto":
                    payload["toolConfig"] = {"functionCallingConfig": {"mode": "AUTO"}}
                elif request.tool_choice == "none":
                    payload["toolConfig"] = {"functionCallingConfig": {"mode": "NONE"}}
                elif request.tool_choice == "required":
                    payload["toolConfig"] = {"functionCallingConfig": {"mode": "ANY"}}

        payload.update(extra)
        endpoint = self._get_endpoint(model, stream=False)

        try:
            response = await client.post(endpoint, json=payload)
            if response.status_code != 200:
                self._handle_error_response(response)

            data = response.json()
            candidates = data.get("candidates", [{}])
            candidate = candidates[0] if candidates else {}
            content = candidate.get("content", {})
            parts = content.get("parts", [])
            usage_data = data.get("usageMetadata", {})

            # 提取文本、思考内容和工具调用
            text_parts = []
            thinking_parts = []
            tool_calls = []
            for part in parts:
                if "text" in part:
                    text_parts.append(part["text"])
                elif any(k in part for k in ["thought", "thoughts", "thinking", "reasoning"]):
                    thinking_parts.append(
                        part.get("thought")
                        or part.get("thoughts")
                        or part.get("thinking")
                        or part.get("reasoning")
                        or ""
                    )
                elif "functionCall" in part:
                    fc = part["functionCall"]
                    tool_calls.append(ToolCall(
                        id=f"call_{fc.get('name', '')}_{len(tool_calls)}",
                        name=fc.get("name", ""),
                        arguments=fc.get("args", {})
                    ))

            # 结束原因映射
            finish_reason_map = {
                "STOP": "stop",
                "MAX_TOKENS": "length",
                "SAFETY": "content_filter",
                "RECITATION": "content_filter",
            }
            raw_reason = candidate.get("finishReason", "STOP")
            finish_reason = finish_reason_map.get(raw_reason, raw_reason.lower())

            return CompletionResponse(
                text="".join(text_parts),
                usage=UsageInfo(
                    input_tokens=usage_data.get("promptTokenCount", 0),
                    output_tokens=usage_data.get("candidatesTokenCount", 0),
                    total_tokens=usage_data.get("totalTokenCount", 0),
                ),
                tool_calls=tool_calls,
                finish_reason=finish_reason,
                model=model,
                thinking_content="".join(thinking_parts),
                raw_response=data,
            )
        except httpx.ConnectError as e:
            raise ConnectionError(
                f"Failed to connect to Gemini API: {e}",
                adapter_type=self.adapter_type
            )

    async def stream(self, request: CompletionRequest) -> AsyncIterator[StreamChunk]:
        """流式生成"""
        client = self._get_http_client()
        model = self._get_model(request)
        system_instruction, contents = self._convert_messages(request.messages)

        payload = {
            "contents": contents,
        }

        generation_config = {}
        if request.max_tokens:
            generation_config["maxOutputTokens"] = request.max_tokens
        if request.temperature is not None:
            generation_config["temperature"] = request.temperature

        # Merge extra generationConfig / thinkingConfig if provided
        extra = dict(request.extra) if request.extra else {}
        extra_generation = extra.pop("generationConfig", None) or extra.pop("generation_config", None)
        extra_thinking = extra.pop("thinkingConfig", None) or extra.pop("thinking_config", None)
        if extra_thinking:
            extra_generation = {**(extra_generation or {}), "thinkingConfig": extra_thinking}
        if extra_generation:
            generation_config.update(extra_generation)
        if generation_config:
            payload["generationConfig"] = generation_config

        if system_instruction:
            payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}

        if request.tools:
            payload["tools"] = self._convert_tools(request.tools)

        payload.update(extra)
        endpoint = self._get_endpoint(model, stream=True) + "&alt=sse"

        try:
            async with client.stream(
                "POST",
                endpoint,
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

                collected_tool_calls: list[ToolCall] = []
                last_usage: Optional[UsageInfo] = None
                last_finish_reason: Optional[str] = None

                async for line in response.aiter_lines():
                    if not line or not line.startswith("data: "):
                        continue

                    data_str = line[6:]
                    try:
                        data = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue

                    candidates = data.get("candidates", [{}])
                    candidate = candidates[0] if candidates else {}
                    content = candidate.get("content", {})
                    parts = content.get("parts", [])
                    usage_data = data.get("usageMetadata", {})

                    # 提取文本/思考
                    text = ""
                    thinking = ""
                    for part in parts:
                        if "text" in part:
                            text += part["text"]
                        elif any(k in part for k in ["thought", "thoughts", "thinking", "reasoning"]):
                            thinking += (
                                part.get("thought")
                                or part.get("thoughts")
                                or part.get("thinking")
                                or part.get("reasoning")
                                or ""
                            )
                        elif "functionCall" in part:
                            fc = part["functionCall"]
                            collected_tool_calls.append(ToolCall(
                                id=f"call_{fc.get('name', '')}_{len(collected_tool_calls)}",
                                name=fc.get("name", ""),
                                arguments=fc.get("args", {})
                            ))

                    # 使用信息
                    if usage_data:
                        last_usage = UsageInfo(
                            input_tokens=usage_data.get("promptTokenCount", 0),
                            output_tokens=usage_data.get("candidatesTokenCount", 0),
                            total_tokens=usage_data.get("totalTokenCount", 0),
                        )

                    # 结束原因
                    if candidate.get("finishReason"):
                        finish_reason_map = {
                            "STOP": "stop",
                            "MAX_TOKENS": "length",
                            "SAFETY": "content_filter",
                        }
                        raw_reason = candidate["finishReason"]
                        last_finish_reason = finish_reason_map.get(raw_reason, raw_reason.lower())

                    is_final = last_finish_reason is not None

                    yield StreamChunk(
                        text=text,
                        thinking=thinking,
                        is_final=is_final,
                        usage=last_usage if is_final else None,
                        tool_calls=collected_tool_calls if is_final and collected_tool_calls else None,
                        finish_reason=last_finish_reason,
                    )

        except httpx.ConnectError as e:
            raise ConnectionError(
                f"Failed to connect to Gemini API: {e}",
                adapter_type=self.adapter_type
            )


__all__ = ["GeminiAdapter"]
