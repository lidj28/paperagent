"""LLM Routes - provider testing, model discovery, and chat completion for frontend.

These endpoints support the frontend provider management UI.
Uses the unified adapter factory pattern from llm_adapters.
"""
import json
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from src.services.llm_adapters import (
    AdapterError,
    CompletionRequest,
    Message,
    MessageRole,
    create_adapter_for_provider,
    is_anthropic_provider,
    is_google_provider,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/llm", tags=["llm"])


# =============================================================================
# Request/Response Models
# =============================================================================

class ProviderTestRequest(BaseModel):
    """Provider connection test request"""
    type: str
    apiHost: str
    apiKey: str


class ModelInfo(BaseModel):
    """Model information"""
    id: str
    name: str
    contextLength: int = 128000
    capabilities: dict = {"text": True, "stream": True, "vision": False}


class ChatMessage(BaseModel):
    """Chat message"""
    role: str
    content: str


class ChatRequest(BaseModel):
    """Chat completion request"""
    provider_type: str
    api_host: str
    api_key: str
    model: str
    messages: list[ChatMessage]
    max_tokens: Optional[int] = 4096
    temperature: Optional[float] = None
    stream: bool = True


# =============================================================================
# Provider Testing Endpoints
# =============================================================================

@router.post("/test")
async def test_provider(request: ProviderTestRequest):
    """Test connection to a provider and fetch available models

    Uses the unified adapter factory with automatic URL formatting.
    This handles different provider URL requirements automatically:
    - OpenAI/DeepSeek/etc.: Adds /v1 suffix
    - Anthropic: Removes /v1 suffix
    - Gemini: Uses /v1beta suffix
    """
    try:
        # 使用新的工厂函数，自动处理 URL 格式化
        adapter = create_adapter_for_provider(
            provider_type=request.type,
            api_key=request.apiKey,
            api_host=request.apiHost if request.apiHost else None,
        )

        try:
            result = await adapter.test_connection()

            if not result.success:
                raise HTTPException(status_code=400, detail=result.error or "Connection failed")

            # Convert models to frontend format
            models = []
            for model in (result.models or []):
                models.append({
                    "id": model.id,
                    "name": model.name or model.id,
                    "contextLength": model.context_window or 128000,
                    "capabilities": {
                        "text": True,
                        "stream": True,
                        "vision": model.supports_vision or False,
                        "tools": model.supports_tools or False,
                    },
                })

            return {
                "success": True,
                "models": models,
                "latency_ms": result.latency_ms,
            }
        finally:
            await adapter.close()

    except HTTPException:
        raise
    except AdapterError as e:
        logger.warning(f"Provider test failed: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Provider test error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/models")
async def fetch_models(request: ProviderTestRequest):
    """Fetch available models from a provider

    Uses the unified adapter factory with automatic URL formatting.
    """
    try:
        adapter = create_adapter_for_provider(
            provider_type=request.type,
            api_key=request.apiKey,
            api_host=request.apiHost if request.apiHost else None,
        )

        try:
            models = await adapter.fetch_models()

            # Convert to frontend format
            result = []
            for model in models:
                result.append({
                    "id": model.id,
                    "name": model.name or model.id,
                    "contextLength": model.context_window or 128000,
                    "capabilities": {
                        "text": True,
                        "stream": True,
                        "vision": model.supports_vision or False,
                        "tools": model.supports_tools or False,
                    },
                })

            return {"models": result}
        finally:
            await adapter.close()

    except AdapterError as e:
        logger.warning(f"Fetch models failed: {e}")
        return {"models": [], "error": str(e)}
    except Exception as e:
        logger.error(f"Fetch models error: {e}", exc_info=True)
        return {"models": [], "error": str(e)}


# =============================================================================
# Chat Completion Endpoints
# =============================================================================

@router.post("/chat")
async def chat_completion(request: ChatRequest):
    """Direct chat completion endpoint

    Supports both streaming and non-streaming responses.
    Uses the unified adapter factory with automatic URL formatting.

    For streaming:
    - Returns Server-Sent Events (SSE)
    - Event types: text (content), done (completion), error

    For non-streaming:
    - Returns JSON response with content and usage
    """
    try:
        adapter = create_adapter_for_provider(
            provider_type=request.provider_type,
            api_key=request.api_key,
            api_host=request.api_host if request.api_host else None,
            default_model=request.model,
        )

        # 转换消息格式
        messages = [
            Message(
                role=MessageRole(msg.role),
                content=msg.content
            )
            for msg in request.messages
        ]

        completion_request = CompletionRequest(
            messages=messages,
            model=request.model,
            max_tokens=request.max_tokens,
            temperature=request.temperature,
            stream=request.stream,
        )

        if request.stream:
            # 流式响应
            async def generate():
                try:
                    async for chunk in adapter.stream(completion_request):
                        if chunk.text:
                            data = {"type": "text", "content": chunk.text}
                            yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
                        if chunk.is_final:
                            final_data = {
                                "type": "done",
                                "finish_reason": chunk.finish_reason,
                            }
                            if chunk.usage:
                                final_data["usage"] = {
                                    "input_tokens": chunk.usage.input_tokens,
                                    "output_tokens": chunk.usage.output_tokens,
                                    "total_tokens": chunk.usage.total_tokens,
                                }
                            yield f"data: {json.dumps(final_data, ensure_ascii=False)}\n\n"
                except AdapterError as e:
                    logger.warning(f"Stream error: {e}")
                    error_data = {"type": "error", "content": str(e)}
                    yield f"data: {json.dumps(error_data, ensure_ascii=False)}\n\n"
                except Exception as e:
                    logger.error(f"Stream error: {e}", exc_info=True)
                    error_data = {"type": "error", "content": str(e)}
                    yield f"data: {json.dumps(error_data, ensure_ascii=False)}\n\n"
                finally:
                    await adapter.close()

            return StreamingResponse(
                generate(),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "X-Accel-Buffering": "no",
                },
            )
        else:
            # 非流式响应
            try:
                response = await adapter.complete(completion_request)
                return {
                    "success": True,
                    "content": response.text,
                    "model": response.model,
                    "finish_reason": response.finish_reason,
                    "usage": {
                        "input_tokens": response.usage.input_tokens,
                        "output_tokens": response.usage.output_tokens,
                        "total_tokens": response.usage.total_tokens,
                    },
                }
            finally:
                await adapter.close()

    except AdapterError as e:
        logger.warning(f"Chat completion failed: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Chat completion error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# Provider Information Endpoints
# =============================================================================

@router.get("/providers")
async def list_supported_providers():
    """List all supported provider types with their configurations

    Returns provider configurations for frontend UI, including:
    - Provider type identifier
    - Default API URL
    - URL formatting requirements
    - Adapter class used
    """
    from src.services.llm_adapters.url_utils import PROVIDER_URL_CONFIG

    providers = []
    for provider_type, config in PROVIDER_URL_CONFIG.items():
        adapter_class = "openai-chat"
        if is_anthropic_provider(provider_type):
            adapter_class = "anthropic"
        elif is_google_provider(provider_type):
            adapter_class = "gemini"

        providers.append({
            "type": provider_type,
            "adapter": adapter_class,
            "defaultUrl": config.get("default_url"),
            "requiresV1": config.get("requires_v1", True),
            "pathSuffix": config.get("path_suffix"),
        })

    return {"providers": providers}
