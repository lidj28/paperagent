"""LLM Providers Routes - sync frontend provider store to database.

This module provides API endpoints for managing LLM provider configurations
stored in the database, enabling cross-browser/client sync.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional, Any

from src.services.database import get_database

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


class ActiveModelRequest(BaseModel):
    """Request model for setting active model."""
    providerId: str
    modelId: str


class BulkSyncRequest(BaseModel):
    """Request model for bulk sync of providers."""
    providers: list[dict[str, Any]]
    activeModel: Optional[ActiveModelRequest] = None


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

    success = db.set_active_model(request.providerId, request.modelId)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to set active model")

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
    success = db.upsert_llm_provider(request.model_dump())
    if not success:
        raise HTTPException(status_code=500, detail="Failed to upsert provider")

    provider = db.get_llm_provider(request.id)
    return {"success": True, "provider": provider}


@router.post("/sync")
async def bulk_sync(request: BulkSyncRequest):
    """Bulk sync providers from frontend.

    This replaces all existing providers with the provided list.
    Useful for initial sync from localStorage to database.
    """
    db = get_database()

    # Get existing provider IDs
    existing_providers = db.get_llm_providers()
    existing_ids = {p['id'] for p in existing_providers}

    # Upsert all providers from request
    new_ids = set()
    for provider_data in request.providers:
        if 'id' not in provider_data:
            continue
        new_ids.add(provider_data['id'])
        db.upsert_llm_provider(provider_data)

    # Delete providers not in the new list
    for old_id in existing_ids - new_ids:
        db.delete_llm_provider(old_id)

    # Set active model if provided
    if request.activeModel:
        db.set_active_model(request.activeModel.providerId, request.activeModel.modelId)

    # Return updated state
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

    success = db.update_llm_provider(provider_id, request.model_dump())
    if not success:
        raise HTTPException(status_code=500, detail="Failed to update provider")

    provider = db.get_llm_provider(provider_id)
    return {"success": True, "provider": provider}


@router.delete("/{provider_id}")
async def delete_provider(provider_id: str):
    """Delete an LLM provider."""
    db = get_database()

    existing = db.get_llm_provider(provider_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Provider not found")

    # Check if it's the active model's provider
    active_model = db.get_active_model()
    if active_model and active_model.get('providerId') == provider_id:
        db.clear_active_model()

    success = db.delete_llm_provider(provider_id)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to delete provider")

    return {"success": True}
