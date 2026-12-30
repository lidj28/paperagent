"""OpenAI Chat/Completions API 适配器

支持 OpenAI Chat API (GPT-3.5, GPT-4, GPT-4o 等)。
也兼容使用 OpenAI API 格式的第三方服务。

使用示例:
    adapter = OpenAIChatAdapter(
        api_key="sk-xxx",
        base_url="https://api.openai.com/v1",  # 可选
        default_model="gpt-4o"
    )

    result = await adapter.test_connection()
    if result.success:
        response = await adapter.complete(CompletionRequest(
            messages=[create_message("user", "Hello!")],
            max_tokens=100
        ))
        print(response.text)
"""

import json
import logging
import ssl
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

# 默认 OpenAI API URL
DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o"

# 请求超时配置
CONNECT_TIMEOUT = 10.0
READ_TIMEOUT = 120.0
STREAM_TIMEOUT = 60.0


class OpenAIChatAdapter(LLMAdapter):
    """OpenAI Chat/Completions API 适配器

    支持:
    - 文本生成
    - 流式输出
    - 工具调用 (Function Calling)
    - Vision (图像输入)
    """

    adapter_type = AdapterType.OPENAI_CHAT

    def __init__(self, api_key: str, base_url: Optional[str] = None,
                 default_model: Optional[str] = None, **kwargs):
        """初始化 OpenAI Chat 适配器

        Args:
            api_key: OpenAI API 密钥
            base_url: API 基础 URL，支持带或不带 /v1
            default_model: 默认模型，如 gpt-4o
        """
        super().__init__(api_key, base_url, default_model, **kwargs)
        self.base_url = self._normalize_openai_url(base_url or DEFAULT_BASE_URL)
        self._timeout = httpx.Timeout(
            connect=CONNECT_TIMEOUT,
            read=READ_TIMEOUT,
            write=30.0,
            pool=5.0
        )

    def _normalize_openai_url(self, url: str) -> str:
        """归一化 OpenAI URL，确保以 /v1 结尾"""
        url = url.rstrip("/")
        if not url.endswith("/v1"):
            url = f"{url}/v1"
        return url

    def _get_default_model(self) -> str:
        return DEFAULT_MODEL

    def _get_http_client(self) -> httpx.AsyncClient:
        """获取 HTTP 客户端"""
        if self._http_client is None:
            headers = {"Content-Type": "application/json"}
            # 只有当 api_key 存在时才添加 Authorization 头（Ollama 不需要）
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"

            url = httpx.URL(self.base_url)
            client_options = {}
            if url.scheme == "http" and url.host in {"localhost", "127.0.0.1", "::1"}:
                # 本机明文 HTTP 不会握手 TLS。跳过每次流式请求都要加载的代理配置
                # 和 CA 文件，仍要求校验证书。HTTPS 与远端地址沿用 HTTPX 默认值。
                client_options = {
                    "trust_env": False,
                    "verify": ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT),
                }
            self._http_client = httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=self._timeout,
                **client_options,
            )
        return self._http_client

    def _needs_developer_role(self, model: str) -> bool:
        """检查模型是否需要 developer 角色替代 system（OpenAI 新模型要求）"""
        m = (model or "").lower()
        # GPT-5.x, o1, o3, o4 系列以及其他新模型使用 developer 角色
        if any(m.startswith(p) for p in ("gpt-5", "o1", "o3", "o4", "chatgpt-4o")):
            return True
        return False

    def _convert_messages(self, messages: list[Message]) -> list[dict]:
        """转换消息格式为 OpenAI API 格式"""
        model = self.default_model or ""
        use_developer = self._needs_developer_role(model)

        result = []
        for msg in messages:
            role = msg.role.value
            # GPT-5.x / o-series 等新模型要求 developer 角色替代 system
            if role == "system" and use_developer:
                role = "developer"

            # 简单文本消息
            if isinstance(msg.content, str):
                result.append({"role": role, "content": msg.content})
                continue

            # 复杂内容
            content_parts = []
            tool_calls = []
            for c in msg.content:
                if c.type == "text":
                    content_parts.append({"type": "text", "text": c.text or ""})
                elif c.type == "image_url":
                    content_parts.append({
                        "type": "image_url",
                        "image_url": {"url": c.image_url}
                    })
                elif c.type == "file" and c.file_data:
                    # PDF / 文件 → Chat Completions 用 image_url + data URI
                    data_uri = f"data:{c.mime_type or 'application/pdf'};base64,{c.file_data}"
                    content_parts.append({
                        "type": "image_url",
                        "image_url": {"url": data_uri},
                    })
                elif c.type == "tool_use":
                    try:
                        args = json.dumps(c.tool_input or {}, ensure_ascii=False)
                    except (TypeError, ValueError):
                        args = "{}"
                    tool_calls.append({
                        "id": c.tool_call_id or "",
                        "type": "function",
                        "function": {
                            "name": c.tool_name or "",
                            "arguments": args,
                        },
                    })
                elif c.type == "tool_result":
                    # 工具结果作为单独消息
                    result.append({
                        "role": "tool",
                        "tool_call_id": c.tool_call_id,
                        "content": c.tool_result or ""
                    })
                    continue

            if content_parts or tool_calls:
                if len(content_parts) == 1 and content_parts[0]["type"] == "text":
                    message: dict = {"role": role, "content": content_parts[0]["text"]}
                elif content_parts:
                    message = {"role": role, "content": content_parts}
                else:
                    message = {"role": role, "content": ""}

                if tool_calls:
                    message["tool_calls"] = tool_calls

                result.append(message)

        return result

    def _convert_tools(self, tools: Optional[list[ToolDefinition]]) -> Optional[list[dict]]:
        """转换工具定义为 OpenAI API 格式"""
        if not tools:
            return None
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                }
            }
            for t in tools
        ]

    def _parse_tool_calls(self, raw_tool_calls: list[dict]) -> list[ToolCall]:
        """解析工具调用"""
        result = []
        for tc in raw_tool_calls:
            try:
                args = tc.get("function", {}).get("arguments", "{}")
                if isinstance(args, str):
                    args = json.loads(args)
                result.append(ToolCall(
                    id=tc.get("id", ""),
                    name=tc.get("function", {}).get("name", ""),
                    arguments=args
                ))
            except json.JSONDecodeError:
                logger.warning(f"Failed to parse tool call arguments: {tc}")
        return result

    def _extract_text_and_reasoning(self, content: Any) -> tuple[str, str]:
        """Extract text and reasoning content from OpenAI-compatible content formats."""
        if isinstance(content, str):
            return content, ""

        text_parts: list[str] = []
        reasoning_parts: list[str] = []

        if isinstance(content, list):
            for part in content:
                if isinstance(part, str):
                    text_parts.append(part)
                    continue
                if not isinstance(part, dict):
                    continue

                part_type = part.get("type")
                if part_type in ("text", "output_text"):
                    text_parts.append(part.get("text", "") or "")
                elif part_type in ("reasoning", "thinking"):
                    reasoning_parts.append(
                        part.get("text", "")
                        or part.get("thinking", "")
                        or part.get("reasoning", "")
                        or ""
                    )
                elif "text" in part:
                    # Fallback for providers that omit type fields
                    text_parts.append(part.get("text", "") or "")

        return "".join(text_parts), "".join(reasoning_parts)

    async def _process_stream_response(self, response: httpx.Response) -> AsyncIterator[StreamChunk]:
        """处理流式响应的通用逻辑"""
        collected_tool_calls: dict[int, dict] = {}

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

            choice = data.get("choices", [{}])[0] if data.get("choices") else {}
            delta = choice.get("delta", {})
            finish_reason = choice.get("finish_reason")

            if delta.get("tool_calls"):
                for tc in delta["tool_calls"]:
                    idx = tc.get("index", 0)
                    if idx not in collected_tool_calls:
                        collected_tool_calls[idx] = {
                            "id": tc.get("id", ""),
                            "function": {
                                "name": tc.get("function", {}).get("name", ""),
                                "arguments": ""
                            }
                        }
                    if tc.get("function", {}).get("arguments"):
                        collected_tool_calls[idx]["function"]["arguments"] += tc["function"]["arguments"]

            text, reasoning_from_parts = self._extract_text_and_reasoning(delta.get("content", ""))
            thinking = (
                delta.get("reasoning_content", "")
                or delta.get("reasoning", "")
                or reasoning_from_parts
                or ""
            )

            usage = None
            if data.get("usage"):
                usage_data = data["usage"]
                usage = UsageInfo(
                    input_tokens=usage_data.get("prompt_tokens", 0),
                    output_tokens=usage_data.get("completion_tokens", 0),
                    total_tokens=usage_data.get("total_tokens", 0),
                )

            tool_calls = None
            if finish_reason and collected_tool_calls:
                tool_calls = self._parse_tool_calls(list(collected_tool_calls.values()))

            yield StreamChunk(
                text=text,
                thinking=thinking,
                is_final=finish_reason is not None,
                usage=usage,
                tool_calls=tool_calls,
                finish_reason=finish_reason,
            )

    def _handle_error_response(self, response: httpx.Response) -> None:
        """处理错误响应"""
        status = response.status_code
        try:
            error_data = response.json()
            error_msg = error_data.get("error", {}).get("message", response.text)
            error_code = error_data.get("error", {}).get("code", "")
            error_type = error_data.get("error", {}).get("type", "")
        except Exception:
            error_msg = response.text
            error_code = ""
            error_type = ""

        # 详细日志
        logger.error(
            f"[OpenAI Chat] API Error: status={status}, code={error_code}, "
            f"type={error_type}, message={error_msg[:500]}"
        )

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
                retry_after=retry_after,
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

        对于 OpenAI 原生 API，只保留 chat 模型。
        对于兼容服务（自定义 base_url），返回所有模型。
        """
        client = self._get_http_client()
        try:
            response = await client.get("/models")
            if response.status_code != 200:
                self._handle_error_response(response)

            data = response.json()
            models = []
            is_official_openai = self.base_url.startswith("https://api.openai.com")

            for m in data.get("data", []):
                model_id = m.get("id", "")

                # 对于 OpenAI 官方 API，过滤出 chat 模型
                if is_official_openai:
                    if not any(x in model_id for x in [
                        "gpt", "o1", "o3", "o4", "chatgpt"
                    ]):
                        continue

                models.append(ModelInfo(
                    id=model_id,
                    name=model_id,
                    supports_tools=True,  # 大多数现代模型都支持
                    supports_vision="vision" in model_id or "gpt-4o" in model_id or "o1" in model_id,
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
            "messages": self._convert_messages(request.messages),
        }

        if request.max_tokens:
            payload["max_tokens"] = request.max_tokens
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.tools:
            payload["tools"] = self._convert_tools(request.tools)
            if request.tool_choice:
                payload["tool_choice"] = request.tool_choice

        # 添加额外参数
        payload.update(request.extra)

        logger.info(
            f"[OpenAI Chat] Sending request: model={model}, "
            f"tools_count={len(request.tools) if request.tools else 0}, "
            f"tool_choice={request.tool_choice}"
        )

        try:
            response = await client.post("/chat/completions", json=payload)

            # 处理 301/302/307/308 重定向 — 保留 POST 方法并更新 base_url
            if response.status_code in (301, 302, 307, 308):
                redirect_url = response.headers.get("location")
                if redirect_url:
                    logger.info(f"[OpenAI Chat] Redirect ({response.status_code}) -> {redirect_url}")
                    # 从完整 redirect URL 提取新的 base_url
                    # e.g. https://new-host.com/v1/chat/completions -> https://new-host.com/v1
                    new_base = redirect_url.rsplit("/chat/completions", 1)[0]
                    if new_base and new_base != self.base_url:
                        logger.info(f"[OpenAI Chat] Updating base_url: {self.base_url} -> {new_base}")
                        self.base_url = new_base
                        # 重建 client
                        if self._http_client:
                            await self._http_client.aclose()
                            self._http_client = None
                        client = self._get_http_client()
                    else:
                        # 无法提取 base，直接用完整 URL 重试
                        redirect_client = httpx.AsyncClient(
                            headers=dict(client.headers), timeout=self._timeout)
                        try:
                            response = await redirect_client.post(redirect_url, json=payload)
                        finally:
                            await redirect_client.aclose()
                        # 跳过下面的 re-POST
                        if response.status_code != 200:
                            self._handle_error_response(response)
                        data = response.json()
                        choice = data.get("choices", [{}])[0]
                        message = choice.get("message", {})
                        usage_data = data.get("usage", {})
                        tool_calls = []
                        if message.get("tool_calls"):
                            tool_calls = self._parse_tool_calls(message["tool_calls"])
                        text, reasoning_from_parts = self._extract_text_and_reasoning(message.get("content", ""))
                        reasoning = (
                            message.get("reasoning_content", "")
                            or message.get("reasoning", "")
                            or reasoning_from_parts or ""
                        )
                        return CompletionResponse(
                            text=text,
                            usage=UsageInfo(
                                input_tokens=usage_data.get("prompt_tokens", 0),
                                output_tokens=usage_data.get("completion_tokens", 0),
                                total_tokens=usage_data.get("total_tokens", 0)),
                            tool_calls=tool_calls,
                            finish_reason=choice.get("finish_reason", "stop"),
                            model=data.get("model", model),
                            thinking_content=reasoning,
                            raw_response=data)
                    # 用新 client 重发请求
                    response = await client.post("/chat/completions", json=payload)

            if response.status_code != 200:
                self._handle_error_response(response)

            data = response.json()
            choice = data.get("choices", [{}])[0]
            message = choice.get("message", {})
            usage_data = data.get("usage", {})

            logger.info(
                f"[OpenAI Chat] Response: finish_reason={choice.get('finish_reason')}, "
                f"has_tool_calls={bool(message.get('tool_calls'))}, "
                f"content_preview={str(message.get('content', ''))[:100]}"
            )

            # 解析工具调用
            tool_calls = []
            if message.get("tool_calls"):
                tool_calls = self._parse_tool_calls(message["tool_calls"])

            # Extract text and reasoning/thinking content (o1/o3/DeepSeek-R1 etc.)
            text, reasoning_from_parts = self._extract_text_and_reasoning(message.get("content", ""))
            reasoning = (
                message.get("reasoning_content", "")
                or message.get("reasoning", "")
                or reasoning_from_parts
                or ""
            )

            return CompletionResponse(
                text=text,
                usage=UsageInfo(
                    input_tokens=usage_data.get("prompt_tokens", 0),
                    output_tokens=usage_data.get("completion_tokens", 0),
                    total_tokens=usage_data.get("total_tokens", 0),
                ),
                tool_calls=tool_calls,
                finish_reason=choice.get("finish_reason", "stop"),
                model=data.get("model", model),
                thinking_content=reasoning,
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
            "messages": self._convert_messages(request.messages),
            "stream": True,
        }

        # 只有 OpenAI 官方 API 才添加 stream_options
        # 很多兼容 API 不支持这个参数
        is_official_openai = self.base_url.startswith("https://api.openai.com")
        if is_official_openai:
            payload["stream_options"] = {"include_usage": True}

        if request.max_tokens:
            payload["max_tokens"] = request.max_tokens
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.tools:
            payload["tools"] = self._convert_tools(request.tools)
            if request.tool_choice:
                payload["tool_choice"] = request.tool_choice

        payload.update(request.extra)

        # 详细日志记录请求内容
        import json as json_module
        logger.info(
            f"[OpenAI Chat Stream] Request to {self.base_url}/chat/completions:\n"
            f"  model={model}, tools_count={len(request.tools) if request.tools else 0}\n"
            f"  payload_keys={list(payload.keys())}"
        )
        if request.tools and len(request.tools) > 0:
            logger.debug(f"[OpenAI Chat Stream] First tool: {json_module.dumps(payload.get('tools', [{}])[0], ensure_ascii=False)[:500]}")

        try:
            async with client.stream(
                "POST",
                "/chat/completions",
                json=payload,
                timeout=httpx.Timeout(
                    connect=CONNECT_TIMEOUT,
                    read=STREAM_TIMEOUT,
                    write=30.0,
                    pool=5.0
                )
            ) as response:
                # 如果遇到重定向，更新 base_url 并重试
                if response.status_code in (301, 302, 307, 308):
                    redirect_url = response.headers.get("location", "")
                    new_base = redirect_url.rsplit("/chat/completions", 1)[0]
                    if new_base and new_base != self.base_url:
                        logger.info(f"[OpenAI Chat Stream] Redirect -> updating base_url to {new_base}")
                        self.base_url = new_base
                        if self._http_client:
                            await self._http_client.aclose()
                            self._http_client = None

                if response.status_code in (301, 302, 307, 308):
                    # 用更新后的 client 重试 stream
                    client = self._get_http_client()
                    async with client.stream(
                        "POST",
                        "/chat/completions",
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
                        async for chunk in self._process_stream_response(response):
                            yield chunk
                else:
                    if response.status_code != 200:
                        await response.aread()
                        self._handle_error_response(response)
                    async for chunk in self._process_stream_response(response):
                        yield chunk

        except httpx.ConnectError as e:
            raise ConnectionError(
                f"Failed to connect to OpenAI API: {e}",
                adapter_type=self.adapter_type
            )


__all__ = ["OpenAIChatAdapter"]
