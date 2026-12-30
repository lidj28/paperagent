"""LLM Providers Routes - sync frontend provider store to database.

This module provides API endpoints for managing LLM provider configurations
stored in the database, enabling cross-browser/client sync.
"""
import sqlite3

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator
from typing import Optional, Any

from src.services.database import get_database
from src.services.model_runtime import ModelLimits

router = APIRouter(prefix="/api/llm-providers", tags=["llm-providers"])


# ==================== Request/Response Models ====================

class ProviderUpsertRequest(BaseModel):
    """Request model for creating/updating a provider."""
    id: str
    type: str
    name: str
    apiHost: str = ""
    anthropicApiHost: Optional[str] = None
    apiKey: str = ""
    apiVersion: Optional[str] = None
    models: list[dict[str, Any]] = []
    enabled: bool = False
    isBuiltIn: bool = False
    capabilities: Optional[dict[str, Any]] = None
    customHeaders: Optional[dict[str, str]] = None
    timeout: Optional[int] = None
    sortOrder: Optional[int] = None
    logo: Optional[str] = None
    serviceTier: Optional[str] = None
    authType: str = "apiKey"
    apiOptions: Optional[dict[str, Any]] = None
    rateLimit: Optional[int] = None
    notes: Optional[str] = None
    createdAt: Optional[str] = None
    updatedAt: Optional[str] = None

    @field_validator("models")
    @classmethod
    def validate_models(cls, models):
        for model in models:
            ModelLimits.from_model(model)
            endpoint = model.get("endpointType")
            if endpoint and endpoint not in ("openai", "openai-response", "openai-responses",
                                             "anthropic", "gemini", "ollama"):
                raise ValueError("不支持的模型端点类型")
            caps = model.get("capabilities")
            if caps is None:
                continue
            if not isinstance(caps, dict) or any(
                key in caps and not isinstance(caps[key], bool)
                for key in ("functionCall", "vision", "reasoning", "embedding")
            ):
                raise ValueError("模型能力开关必须为布尔值")
        return models


class ActiveModelRequest(BaseModel):
    """Request model for setting active model."""
    providerId: str
    modelId: str


class BulkSyncRequest(BaseModel):
    """Request model for bulk sync of providers."""
    providers: list[ProviderUpsertRequest]
    removedIds: list[str] = []
    activeModel: Optional[ActiveModelRequest] = None


def _save_changes(db, providers=(), removed=(), **options):
    try:
        db.sync_llm_providers(providers, removed, **options)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="模型配置保存失败，已保留原配置") from exc


# ==================== Routes ====================

@router.get("")
async def list_providers():
    """List all LLM providers."""
    db = get_database()
    providers = db.get_llm_providers()
    active_model = db.get_active_model()
    return {
        "success": True,
        "providers": providers,
        "activeModel": active_model,
    }


@router.post("")
async def create_provider(request: ProviderUpsertRequest):
    """Create a new LLM provider."""
    db = get_database()

    # Check if provider with same ID already exists
    existing = db.get_llm_provider(request.id)
    if existing:
        raise HTTPException(status_code=409, detail="Provider already exists")

    success = db.add_llm_provider(request.model_dump())
    if not success:
        raise HTTPException(status_code=500, detail="Failed to create provider")

    provider = db.get_llm_provider(request.id)
    return {"success": True, "provider": provider}


# NOTE: Static routes (/active-model, /upsert, /sync) MUST come BEFORE
# dynamic routes (/{provider_id}) to avoid path parameter matching issues


@router.get("/active-model")
async def get_active_model():
    """Get the currently active model."""
    db = get_database()
    active_model = db.get_active_model()
    return {"success": True, "activeModel": active_model}


@router.put("/active-model")
async def set_active_model(request: ActiveModelRequest):
    """Set the active model."""
    db = get_database()

    # Verify provider exists
    provider = db.get_llm_provider(request.providerId)
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")

    _save_changes(db, active=request.model_dump(), set_active=True)

    return {"success": True, "activeModel": {"providerId": request.providerId, "modelId": request.modelId}}


@router.delete("/active-model")
async def clear_active_model():
    """Clear the active model."""
    db = get_database()
    success = db.clear_active_model()
    if not success:
        raise HTTPException(status_code=500, detail="Failed to clear active model")

    return {"success": True}


@router.post("/upsert")
async def upsert_provider(request: ProviderUpsertRequest):
    """Create or update an LLM provider."""
    db = get_database()
    _save_changes(db, [request.model_dump()])

    provider = db.get_llm_provider(request.id)
    return {"success": True, "provider": provider}


@router.post("/sync")
async def bulk_sync(request: BulkSyncRequest):
    """Apply provider edits atomically. Omitted IDs are untouched unless listed in removedIds."""
    db = get_database()
    _save_changes(db, [p.model_dump() for p in request.providers], request.removedIds,
                  active=request.activeModel.model_dump() if request.activeModel else None,
                  set_active="activeModel" in request.model_fields_set)

    providers = db.get_llm_providers()
    active_model = db.get_active_model()

    return {
        "success": True,
        "providers": providers,
        "activeModel": active_model,
    }


# Dynamic routes with path parameters MUST come AFTER static routes

@router.get("/{provider_id}")
async def get_provider(provider_id: str):
    """Get a single LLM provider."""
    db = get_database()
    provider = db.get_llm_provider(provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")
    return {"success": True, "provider": provider}


@router.put("/{provider_id}")
async def update_provider(provider_id: str, request: ProviderUpsertRequest):
    """Update an existing LLM provider."""
    db = get_database()

    existing = db.get_llm_provider(provider_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Provider not found")

    if request.id != provider_id:
        raise HTTPException(status_code=422, detail="提供商标识不匹配")
    _save_changes(db, [{**existing, **request.model_dump(exclude_unset=True)}])

    provider = db.get_llm_provider(provider_id)
    return {"success": True, "provider": provider}


@router.delete("/{provider_id}")
async def delete_provider(provider_id: str):
    """Delete an LLM provider."""
    db = get_database()

    existing = db.get_llm_provider(provider_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Provider not found")

    _save_changes(db, removed=[provider_id])

    return {"success": True}
