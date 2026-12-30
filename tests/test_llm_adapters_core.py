"""LLM 适配器单元测试

使用 MockTransport 模拟 HTTP 响应，不进行真实网络请求。

运行测试：
    python -m pytest tests/test_llm_adapters_core.py -q
"""

import json
import pytest
import httpx
from typing import Callable, Any
from unittest.mock import AsyncMock

from src.services.llm_adapters import (
    # 适配器
    OpenAIChatAdapter,
    OpenAIResponsesAdapter,
    AnthropicAdapter,
    GeminiAdapter,
    # 数据结构
    CompletionRequest,
    Message,
    MessageRole,
    ToolDefinition,
    AdapterType,
    # 错误类
    AdapterError,
    AuthenticationError,
    RateLimitError,
    InvalidRequestError,
    # 辅助函数
    create_message,
    create_tool_definition,
)


# =============================================================================
# Mock Transport
# =============================================================================

class MockTransport(httpx.AsyncBaseTransport):
    """Mock HTTP Transport for testing"""

    def __init__(self, handler: Callable[[httpx.Request], httpx.Response]):
        self.handler = handler
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handler(request)


def create_mock_response(
    status_code: int = 200,
    json_data: dict | None = None,
    text: str = "",
    headers: dict | None = None
) -> httpx.Response:
    """创建 Mock 响应"""
    content = json.dumps(json_data).encode() if json_data else text.encode()
    return httpx.Response(
        status_code=status_code,
        content=content,
        headers=headers or {"content-type": "application/json"},
    )


# =============================================================================
# OpenAI Chat Adapter Tests
# =============================================================================

class TestOpenAIChatAdapter:
    """OpenAI Chat 适配器测试"""

    @pytest.fixture
    def mock_success_response(self):
        """成功响应数据"""
        return {
            "id": "chatcmpl-123",
            "object": "chat.completion",
            "model": "gpt-4o",
            "choices": [{
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": "Hello! How can I help you?"
                },
                "finish_reason": "stop"
            }],
            "usage": {
                "prompt_tokens": 10,
                "completion_tokens": 8,
                "total_tokens": 18
            }
        }

    @pytest.fixture
    def mock_tool_response(self):
        """工具调用响应数据"""
        return {
            "id": "chatcmpl-456",
            "model": "gpt-4o",
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [{
                        "id": "call_abc123",
                        "type": "function",
                        "function": {
                            "name": "get_weather",
                            "arguments": '{"location": "San Francisco"}'
                        }
                    }]
                },
                "finish_reason": "tool_calls"
            }],
            "usage": {"prompt_tokens": 20, "completion_tokens": 15, "total_tokens": 35}
        }

    @pytest.mark.asyncio
    async def test_complete_success(self, mock_success_response):
        """测试成功完成请求"""
        def handler(request: httpx.Request) -> httpx.Response:
            return create_mock_response(json_data=mock_success_response)

        transport = MockTransport(handler)
        client = httpx.AsyncClient(transport=transport, base_url="https://api.openai.com/v1")

        adapter = OpenAIChatAdapter(api_key="sk-test-key")
        adapter._http_client = client

        request = CompletionRequest(
            messages=[create_message("user", "Hello!")],
            max_tokens=100
        )

        response = await adapter.complete(request)

        assert response.text == "Hello! How can I help you?"
        assert response.usage.input_tokens == 10
        assert response.usage.output_tokens == 8
        assert response.finish_reason == "stop"
        assert len(transport.requests) == 1

    @pytest.mark.asyncio
    async def test_complete_with_tools(self, mock_tool_response):
        """测试工具调用"""
        def handler(request: httpx.Request) -> httpx.Response:
            return create_mock_response(json_data=mock_tool_response)

        transport = MockTransport(handler)
        client = httpx.AsyncClient(transport=transport, base_url="https://api.openai.com/v1")

        adapter = OpenAIChatAdapter(api_key="sk-test-key")
        adapter._http_client = client

        tool = create_tool_definition(
            name="get_weather",
            description="Get weather info",
            parameters={"type": "object", "properties": {"location": {"type": "string"}}}
        )

        request = CompletionRequest(
            messages=[create_message("user", "What's the weather in SF?")],
            tools=[tool]
        )

        response = await adapter.complete(request)

        assert len(response.tool_calls) == 1
        assert response.tool_calls[0].name == "get_weather"
        assert response.tool_calls[0].arguments == {"location": "San Francisco"}

    @pytest.mark.asyncio
    async def test_authentication_error(self):
        """测试认证错误 - 验证脱敏"""
        def handler(request: httpx.Request) -> httpx.Response:
            return create_mock_response(
                status_code=401,
                json_data={
                    "error": {
                        "message": "Invalid API key: sk-secret-key-12345678901234567890",
                        "type": "invalid_request_error"
                    }
                }
            )

        transport = MockTransport(handler)
        client = httpx.AsyncClient(transport=transport, base_url="https://api.openai.com/v1")

        adapter = OpenAIChatAdapter(api_key="sk-secret-key-12345678901234567890")
        adapter._http_client = client

        request = CompletionRequest(messages=[create_message("user", "test")])

        with pytest.raises(AuthenticationError) as exc_info:
            await adapter.complete(request)

        # 验证 API key 已脱敏
        error_msg = str(exc_info.value)
        assert "12345678901234567890" not in error_msg
        assert "sk-***" in error_msg

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("header", "expected"), [
        ("30", 30), ("0.5", 1), ("Wed, 21 Oct 2015 07:28:00 GMT", 0), ("invalid", None),
    ])
    async def test_rate_limit_error(self, header, expected):
        """测试限流错误"""
        def handler(request: httpx.Request) -> httpx.Response:
            return create_mock_response(
                status_code=429,
                json_data={"error": {"message": "Rate limit exceeded"}},
                headers={"retry-after": header}
            )

        transport = MockTransport(handler)
        client = httpx.AsyncClient(transport=transport, base_url="https://api.openai.com/v1")

        adapter = OpenAIChatAdapter(api_key="sk-test")
        adapter._http_client = client

        request = CompletionRequest(messages=[create_message("user", "test")])

        with pytest.raises(RateLimitError) as exc_info:
            await adapter.complete(request)

        assert exc_info.value.retry_after == expected

    @pytest.mark.asyncio
    async def test_url_normalization(self):
        """测试 URL 归一化"""
        # 不带 /v1
        adapter1 = OpenAIChatAdapter(api_key="test", base_url="https://api.example.com")
        assert adapter1.base_url == "https://api.example.com/v1"

        # 带 /v1
        adapter2 = OpenAIChatAdapter(api_key="test", base_url="https://api.example.com/v1")
        assert adapter2.base_url == "https://api.example.com/v1"

        # 带尾部斜杠
        adapter3 = OpenAIChatAdapter(api_key="test", base_url="https://api.example.com/v1/")
        assert adapter3.base_url == "https://api.example.com/v1"


# =============================================================================
# OpenAI Responses Adapter Tests
# =============================================================================

class TestOpenAIResponsesAdapter:
    """OpenAI Responses 适配器测试"""

    @pytest.fixture
    def mock_success_response(self):
        return {
            "id": "resp-123",
            "model": "o1",
            "status": "completed",
            "output": [{
                "type": "message",
                "role": "assistant",
                "content": [{
                    "type": "output_text",
                    "text": "The solution is 42."
                }]
            }],
            "usage": {
                "input_tokens": 50,
                "output_tokens": 25,
                "total_tokens": 75
            }
        }

    @pytest.mark.asyncio
    async def test_complete_success(self, mock_success_response):
        """测试成功完成请求"""
        def handler(request: httpx.Request) -> httpx.Response:
            return create_mock_response(json_data=mock_success_response)

        transport = MockTransport(handler)
        client = httpx.AsyncClient(transport=transport, base_url="https://api.openai.com/v1")

        adapter = OpenAIResponsesAdapter(api_key="sk-test")
        adapter._http_client = client

        request = CompletionRequest(
            messages=[create_message("user", "What is 6 * 7?")],
        )

        response = await adapter.complete(request)

        assert response.text == "The solution is 42."
        assert response.usage.input_tokens == 50
        assert response.usage.output_tokens == 25

    @pytest.mark.asyncio
    async def test_authentication_error(self):
        """测试认证错误"""
        def handler(request: httpx.Request) -> httpx.Response:
            return create_mock_response(
                status_code=401,
                json_data={"error": {"message": "Invalid key"}}
            )

        transport = MockTransport(handler)
        client = httpx.AsyncClient(transport=transport, base_url="https://api.openai.com/v1")

        adapter = OpenAIResponsesAdapter(api_key="bad-key")
        adapter._http_client = client

        request = CompletionRequest(messages=[create_message("user", "test")])

        with pytest.raises(AuthenticationError):
            await adapter.complete(request)


# =============================================================================
# Anthropic Adapter Tests
# =============================================================================

class TestAnthropicAdapter:
    """Anthropic 适配器测试"""

    @pytest.fixture
    def mock_success_response(self):
        return {
            "id": "msg_123",
            "type": "message",
            "role": "assistant",
            "model": "claude-sonnet-4-20250514",
            "content": [{
                "type": "text",
                "text": "Hello! I'm Claude."
            }],
            "stop_reason": "end_turn",
            "usage": {
                "input_tokens": 12,
                "output_tokens": 6
            }
        }

    @pytest.fixture
    def mock_tool_response(self):
        return {
            "id": "msg_456",
            "model": "claude-sonnet-4-20250514",
            "content": [{
                "type": "tool_use",
                "id": "toolu_abc",
                "name": "search",
                "input": {"query": "python"}
            }],
            "stop_reason": "tool_use",
            "usage": {"input_tokens": 20, "output_tokens": 15}
        }

    @pytest.mark.asyncio
    async def test_complete_success(self, mock_success_response):
        """测试成功完成请求"""
        def handler(request: httpx.Request) -> httpx.Response:
            return create_mock_response(json_data=mock_success_response)

        transport = MockTransport(handler)
        client = httpx.AsyncClient(transport=transport, base_url="https://api.anthropic.com")

        adapter = AnthropicAdapter(api_key="sk-ant-test")
        adapter._http_client = client

        request = CompletionRequest(
            messages=[create_message("user", "Hello!")],
        )

        response = await adapter.complete(request)

        assert response.text == "Hello! I'm Claude."
        assert response.usage.input_tokens == 12
        assert response.usage.output_tokens == 6

    @pytest.mark.asyncio
    async def test_complete_with_tools(self, mock_tool_response):
        """测试工具调用"""
        def handler(request: httpx.Request) -> httpx.Response:
            return create_mock_response(json_data=mock_tool_response)

        transport = MockTransport(handler)
        client = httpx.AsyncClient(transport=transport, base_url="https://api.anthropic.com")

        adapter = AnthropicAdapter(api_key="sk-ant-test")
        adapter._http_client = client

        tool = create_tool_definition(
            name="search",
            description="Search for info",
            parameters={"type": "object", "properties": {"query": {"type": "string"}}}
        )

        request = CompletionRequest(
            messages=[create_message("user", "Search for python")],
            tools=[tool]
        )

        response = await adapter.complete(request)

        assert len(response.tool_calls) == 1
        assert response.tool_calls[0].name == "search"
        assert response.tool_calls[0].arguments == {"query": "python"}

    @pytest.mark.asyncio
    async def test_authentication_error(self):
        """测试认证错误 - 验证脱敏"""
        def handler(request: httpx.Request) -> httpx.Response:
            return create_mock_response(
                status_code=401,
                json_data={"error": {"message": "Invalid x-api-key"}}
            )

        transport = MockTransport(handler)
        client = httpx.AsyncClient(transport=transport, base_url="https://api.anthropic.com")

        adapter = AnthropicAdapter(api_key="sk-ant-secret-key-abc123")
        adapter._http_client = client

        request = CompletionRequest(messages=[create_message("user", "test")])

        with pytest.raises(AuthenticationError):
            await adapter.complete(request)

    @pytest.mark.asyncio
    async def test_url_normalization(self):
        """测试 URL 归一化"""
        # Anthropic 不需要 /v1
        adapter1 = AnthropicAdapter(api_key="test", base_url="https://api.anthropic.com")
        assert adapter1.base_url == "https://api.anthropic.com"

        # 移除 /v1
        adapter2 = AnthropicAdapter(api_key="test", base_url="https://api.anthropic.com/v1")
        assert adapter2.base_url == "https://api.anthropic.com"


# =============================================================================
# Gemini Adapter Tests
# =============================================================================

class TestGeminiAdapter:
    """Gemini 适配器测试"""

    @pytest.fixture
    def mock_success_response(self):
        return {
            "candidates": [{
                "content": {
                    "parts": [{"text": "Hello! I'm Gemini."}],
                    "role": "model"
                },
                "finishReason": "STOP"
            }],
            "usageMetadata": {
                "promptTokenCount": 5,
                "candidatesTokenCount": 6,
                "totalTokenCount": 11
            }
        }

    @pytest.fixture
    def mock_models_response(self):
        return {
            "models": [
                {
                    "name": "models/gemini-2.0-flash",
                    "displayName": "Gemini 2.0 Flash",
                    "supportedGenerationMethods": ["generateContent"],
                    "inputTokenLimit": 1000000,
                    "outputTokenLimit": 8192
                },
                {
                    "name": "models/gemini-1.5-pro",
                    "displayName": "Gemini 1.5 Pro",
                    "supportedGenerationMethods": ["generateContent"],
                    "inputTokenLimit": 2000000,
                    "outputTokenLimit": 8192
                }
            ]
        }

    @pytest.fixture
    def mock_tool_response(self):
        return {
            "candidates": [{
                "content": {
                    "parts": [{
                        "functionCall": {
                            "name": "get_time",
                            "args": {"timezone": "UTC"}
                        }
                    }],
                    "role": "model"
                },
                "finishReason": "STOP"
            }],
            "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 8, "totalTokenCount": 18}
        }

    @pytest.mark.asyncio
    async def test_complete_success(self, mock_success_response):
        """测试成功完成请求"""
        def handler(request: httpx.Request) -> httpx.Response:
            return create_mock_response(json_data=mock_success_response)

        transport = MockTransport(handler)
        client = httpx.AsyncClient(transport=transport, base_url="https://generativelanguage.googleapis.com/v1beta")

        adapter = GeminiAdapter(api_key="AIza-test-key")
        adapter._http_client = client

        request = CompletionRequest(
            messages=[create_message("user", "Hello!")],
        )

        response = await adapter.complete(request)

        assert response.text == "Hello! I'm Gemini."
        assert response.usage.input_tokens == 5
        assert response.usage.output_tokens == 6

    @pytest.mark.asyncio
    async def test_fetch_models(self, mock_models_response):
        """测试获取模型列表"""
        def handler(request: httpx.Request) -> httpx.Response:
            return create_mock_response(json_data=mock_models_response)

        transport = MockTransport(handler)
        client = httpx.AsyncClient(transport=transport, base_url="https://generativelanguage.googleapis.com/v1beta")

        adapter = GeminiAdapter(api_key="AIza-test")
        adapter._http_client = client

        models = await adapter.fetch_models()

        assert len(models) == 2
        assert models[0].id == "gemini-1.5-pro"
        assert models[1].id == "gemini-2.0-flash"

    @pytest.mark.asyncio
    async def test_complete_with_tools(self, mock_tool_response):
        """测试工具调用"""
        def handler(request: httpx.Request) -> httpx.Response:
            return create_mock_response(json_data=mock_tool_response)

        transport = MockTransport(handler)
        client = httpx.AsyncClient(transport=transport, base_url="https://generativelanguage.googleapis.com/v1beta")

        adapter = GeminiAdapter(api_key="AIza-test")
        adapter._http_client = client

        tool = create_tool_definition(
            name="get_time",
            description="Get current time",
            parameters={"type": "object", "properties": {"timezone": {"type": "string"}}}
        )

        request = CompletionRequest(
            messages=[create_message("user", "What time is it?")],
            tools=[tool]
        )

        response = await adapter.complete(request)

        assert len(response.tool_calls) == 1
        assert response.tool_calls[0].name == "get_time"
        assert response.tool_calls[0].arguments == {"timezone": "UTC"}

    @pytest.mark.asyncio
    async def test_authentication_error(self):
        """测试认证错误 - 验证脱敏"""
        def handler(request: httpx.Request) -> httpx.Response:
            return create_mock_response(
                status_code=403,
                json_data={"error": {"message": "API key AIzaSyABCDEFGHIJKLMNOPQRSTUVWXYZ123456 is invalid"}}
            )

        transport = MockTransport(handler)
        client = httpx.AsyncClient(transport=transport, base_url="https://generativelanguage.googleapis.com/v1beta")

        adapter = GeminiAdapter(api_key="AIzaSyABCDEFGHIJKLMNOPQRSTUVWXYZ123456")
        adapter._http_client = client

        request = CompletionRequest(messages=[create_message("user", "test")])

        with pytest.raises(AuthenticationError) as exc_info:
            await adapter.complete(request)

        # 验证 API key 已脱敏
        error_msg = str(exc_info.value)
        assert "BCDEFGHIJKLMNOPQRSTUVWXYZ123456" not in error_msg
        assert "AIza***" in error_msg


# =============================================================================
# Error Sanitization Tests
# =============================================================================

class TestErrorSanitization:
    """错误消息脱敏测试"""

    def test_openai_key_sanitization(self):
        """测试 OpenAI key 脱敏"""
        error = AdapterError("Invalid key: sk-abcdefghijklmnopqrstuvwxyz123456")
        assert "sk-abcdefghijklmnopqrstuvwxyz" not in error.message
        assert "sk-***" in error.message

    def test_anthropic_key_sanitization(self):
        """测试 Anthropic key 脱敏"""
        error = AdapterError("Bad key: key-abcdefghijklmnopqrstuvwxyz123456")
        assert "key-abcdefghijklmnopqrstuvwxyz" not in error.message
        assert "key-***" in error.message

    def test_gemini_key_sanitization(self):
        """测试 Gemini key 脱敏"""
        error = AdapterError("Invalid: AIzaSyABCDEFGHIJKLMNOPQRSTUVWXYZ123456")
        assert "BCDEFGHIJKLMNOPQRSTUVWXYZ123456" not in error.message
        assert "AIza***" in error.message

    def test_bearer_token_sanitization(self):
        """测试 Bearer token 脱敏"""
        error = AdapterError("Auth header: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.test")
        assert "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" not in error.message
        assert "Bearer ***" in error.message

    def test_json_key_sanitization(self):
        """测试 JSON 中的 key 脱敏"""
        error = AdapterError('{"api_key": "sk-secret12345678901234567890"}')
        assert "sk-secret12345678901234567890" not in error.message
        assert '"api_key": "***"' in error.message


# =============================================================================
# Factory Function Tests
# =============================================================================

class TestCreateAdapter:
    """工厂函数测试"""

    def test_create_openai_chat_adapter(self):
        from src.services.llm_adapters import create_adapter
        adapter = create_adapter(AdapterType.OPENAI_CHAT, api_key="test")
        assert isinstance(adapter, OpenAIChatAdapter)

    def test_create_openai_responses_adapter(self):
        from src.services.llm_adapters import create_adapter
        adapter = create_adapter(AdapterType.OPENAI_RESPONSES, api_key="test")
        assert isinstance(adapter, OpenAIResponsesAdapter)

    def test_create_anthropic_adapter(self):
        from src.services.llm_adapters import create_adapter
        adapter = create_adapter(AdapterType.ANTHROPIC, api_key="test")
        assert isinstance(adapter, AnthropicAdapter)

    def test_create_gemini_adapter(self):
        from src.services.llm_adapters import create_adapter
        adapter = create_adapter(AdapterType.GEMINI, api_key="test")
        assert isinstance(adapter, GeminiAdapter)

    def test_create_unknown_adapter(self):
        from src.services.llm_adapters import create_adapter
        with pytest.raises(ValueError, match="Unknown adapter type"):
            create_adapter("unknown", api_key="test")  # type: ignore
