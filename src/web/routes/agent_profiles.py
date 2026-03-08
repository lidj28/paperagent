"""Agent Profiles Routes - 分析 Agent 配置 API

提供 Agent Profile 的 CRUD 操作。
"""
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/agent-profiles", tags=["agent-profiles"])


# ==================== Request Models ====================

class AgentProfileCreate(BaseModel):
    name: str
    description: str = ""
    icon: str = "science"
    complexity_level: str = "standard"
    model_settings: dict = Field(default={}, alias="model_config")
    skill_ids: list = []
    mcp_server_ids: list = []
    knowledge_base_ids: list = []
    pipeline_params: dict = {}

    class Config:
        populate_by_name = True


class AgentProfileUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    icon: Optional[str] = None
    complexity_level: Optional[str] = None
    model_settings: Optional[dict] = Field(default=None, alias="model_config")
    skill_ids: Optional[list] = None
    mcp_server_ids: Optional[list] = None
    knowledge_base_ids: Optional[list] = None
    pipeline_params: Optional[dict] = None

    class Config:
        populate_by_name = True


class DuplicateRequest(BaseModel):
    name: str


# ==================== Endpoints ====================

@router.get("")
async def list_profiles():
    """获取所有 Agent Profile"""
    from src.services.agent_profile import get_agent_profile_service
    service = get_agent_profile_service()
    profiles = service.list_profiles()
    return {"profiles": profiles}


@router.get("/{profile_id}")
async def get_profile(profile_id: str):
    """获取单个 Agent Profile"""
    from src.services.agent_profile import get_agent_profile_service
    service = get_agent_profile_service()
    profile = service.get_profile(profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return {"profile": profile}


@router.post("")
async def create_profile(req: AgentProfileCreate):
    """创建 Agent Profile"""
    from src.services.agent_profile import get_agent_profile_service
    service = get_agent_profile_service()

    valid_levels = {"quick", "standard", "deep", "research"}
    if req.complexity_level not in valid_levels:
        raise HTTPException(status_code=400, detail=f"Invalid complexity_level. Must be one of: {valid_levels}")

    profile = service.create_profile(req.model_dump(by_alias=True))
    if not profile:
        raise HTTPException(status_code=500, detail="Failed to create profile")
    return {"profile": profile}


@router.put("/{profile_id}")
async def update_profile(profile_id: str, req: AgentProfileUpdate):
    """更新 Agent Profile"""
    from src.services.agent_profile import get_agent_profile_service
    service = get_agent_profile_service()

    updates = {k: v for k, v in req.model_dump(by_alias=True).items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")

    if "complexity_level" in updates:
        valid_levels = {"quick", "standard", "deep", "research"}
        if updates["complexity_level"] not in valid_levels:
            raise HTTPException(status_code=400, detail=f"Invalid complexity_level")

    profile = service.update_profile(profile_id, updates)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return {"profile": profile}


@router.delete("/{profile_id}")
async def delete_profile(profile_id: str):
    """删除 Agent Profile（系统 Profile 不可删除）"""
    from src.services.agent_profile import get_agent_profile_service
    service = get_agent_profile_service()

    existing = service.get_profile(profile_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Profile not found")
    if existing.get("is_system"):
        raise HTTPException(status_code=403, detail="Cannot delete system profile")

    success = service.delete_profile(profile_id)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to delete profile")
    return {"success": True}


@router.post("/{profile_id}/duplicate")
async def duplicate_profile(profile_id: str, req: DuplicateRequest):
    """复制 Agent Profile"""
    from src.services.agent_profile import get_agent_profile_service
    service = get_agent_profile_service()

    existing = service.get_profile(profile_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Profile not found")

    profile = service.duplicate_profile(profile_id, req.name)
    if not profile:
        raise HTTPException(status_code=500, detail="Failed to duplicate profile")
    return {"profile": profile}
