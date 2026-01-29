"""Providers Routes - manage LLM provider configs and model discovery."""
from fastapi import APIRouter, HTTPException, Query

from src.services.provider_registry import (
    ProviderCreateRequest,
    ProviderUpdateRequest,
    get_provider_registry,
    sanitize_error,
)

router = APIRouter(prefix="/api/providers", tags=["providers"])


@router.get("")
async def list_providers():
    registry = get_provider_registry()
    providers = [p.to_public() for p in registry.list_providers()]
    return {"providers": providers, "defaultProvider": registry.get_default_provider_id()}


@router.post("")
async def create_provider(request: ProviderCreateRequest):
    registry = get_provider_registry()
    provider = registry.add_provider(request)
    return {"provider": provider.to_public()}


@router.get("/default")
async def get_default_provider():
    """Get the current default provider."""
    registry = get_provider_registry()
    default_id = registry.get_default_provider_id()
    if not default_id:
        return {"defaultProvider": None, "provider": None}
    provider = registry.get_provider(default_id)
    return {
        "defaultProvider": default_id,
        "provider": provider.to_public() if provider else None,
    }


@router.put("/default")
async def set_default_provider(provider_id: str = Query(..., alias="providerId")):
    """Set the default provider by ID."""
    registry = get_provider_registry()
    provider = registry.get_provider(provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")
    registry.set_default_provider(provider_id)
    return {"success": True, "defaultProvider": provider_id}


@router.get("/{provider_id}")
async def get_provider(provider_id: str):
    registry = get_provider_registry()
    provider = registry.get_provider(provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")
    return {"provider": provider.to_public()}


@router.put("/{provider_id}")
async def update_provider(provider_id: str, request: ProviderUpdateRequest):
    registry = get_provider_registry()
    try:
        provider = registry.update_provider(provider_id, request)
    except KeyError:
        raise HTTPException(status_code=404, detail="Provider not found")
    return {"provider": provider.to_public()}


@router.delete("/{provider_id}")
async def delete_provider(provider_id: str):
    registry = get_provider_registry()
    if not registry.delete_provider(provider_id):
        raise HTTPException(status_code=404, detail="Provider not found")
    return {"success": True}


@router.post("/{provider_id}/models/refresh")
async def refresh_models(provider_id: str):
    registry = get_provider_registry()
    try:
        models = await registry.refresh_models(provider_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Provider not found")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=sanitize_error(str(exc)))
    return {"models": [m.model_dump(by_alias=True) for m in models]}


@router.get("/{provider_id}/models")
async def list_models(provider_id: str):
    registry = get_provider_registry()
    provider = registry.get_provider(provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")
    return {"models": [m.model_dump(by_alias=True) for m in provider.models]}


@router.post("/{provider_id}/test")
async def test_provider(provider_id: str):
    registry = get_provider_registry()
    try:
        result = await registry.test_provider(provider_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Provider not found")

    if not result.success:
        raise HTTPException(status_code=400, detail=result.error or "Test failed")
    models = result.models or []
    return {"success": True, "models": [m.model_dump(by_alias=True) for m in models]}