"""Skills API Routes — Skill 管理 CRUD + 导入导出 + Registry 只读

Endpoints:
- GET    /api/skills                  — 列出所有 Skill
- POST   /api/skills                  — 创建 Skill
- POST   /api/skills/import           — 从 JSON 导入 Skill
- GET    /api/skills/registry         — .claude/skills/ 只读列表
- POST   /api/skills/registry/reload  — 重新加载 registry
- GET    /api/skills/{skill_id}       — 获取单个 Skill
- PUT    /api/skills/{skill_id}       — 更新 Skill
- DELETE /api/skills/{skill_id}       — 删除 Skill
- POST   /api/skills/{skill_id}/duplicate     — 复制 Skill
- POST   /api/skills/{skill_id}/record-usage  — 记录使用
- GET    /api/skills/{skill_id}/export        — 导出 Skill 为 JSON
"""

import logging

from fastapi import APIRouter, HTTPException

from src.models.skill import SkillCreateRequest, SkillUpdateRequest
from src.services.skill_service import get_skill_service
from src.services.skills_registry import get_skills_registry

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/skills", tags=["Skills"])


# ==================== CRUD Routes ====================


@router.get("")
async def list_skills():
    """获取所有 Skill"""
    service = get_skill_service()
    skills = service.list_skills()
    return {"success": True, "skills": skills}


@router.post("")
async def create_skill(req: SkillCreateRequest):
    """创建 Skill"""
    service = get_skill_service()
    skill = service.create_skill(req.model_dump())
    if not skill:
        raise HTTPException(status_code=500, detail="Failed to create skill")
    return {"success": True, "skill": skill}


@router.get("/{skill_id}")
async def get_skill(skill_id: str):
    """获取单个 Skill"""
    # 跳过 registry 子路由（FastAPI 路由优先匹配）
    if skill_id == "registry":
        return await list_registry_skills()

    service = get_skill_service()
    skill = service.get_skill(skill_id)
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    return {"success": True, "skill": skill}


@router.put("/{skill_id}")
async def update_skill(skill_id: str, req: SkillUpdateRequest):
    """更新 Skill"""
    service = get_skill_service()
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    if not updates:
        skill = service.get_skill(skill_id)
        if not skill:
            raise HTTPException(status_code=404, detail="Skill not found")
        return {"success": True, "skill": skill}

    skill = service.update_skill(skill_id, updates)
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    return {"success": True, "skill": skill}


@router.delete("/{skill_id}")
async def delete_skill(skill_id: str):
    """删除 Skill"""
    service = get_skill_service()
    skill = service.get_skill(skill_id)
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    if skill.get('isSystem'):
        raise HTTPException(status_code=400, detail="Cannot delete system skill")

    success = service.delete_skill(skill_id)
    return {"success": success}


@router.post("/{skill_id}/duplicate")
async def duplicate_skill(skill_id: str):
    """复制 Skill"""
    service = get_skill_service()
    skill = service.duplicate_skill(skill_id)
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    return {"success": True, "skill": skill}


@router.post("/{skill_id}/record-usage")
async def record_skill_usage(skill_id: str):
    """记录 Skill 使用"""
    service = get_skill_service()
    success = service.record_usage(skill_id)
    return {"success": success}


# ==================== Import / Export Routes ====================


@router.get("/{skill_id}/export")
async def export_skill(skill_id: str):
    """导出 Skill 为可分享的 JSON"""
    service = get_skill_service()
    data = service.export_skill(skill_id)
    if not data:
        raise HTTPException(status_code=404, detail="Skill not found")
    return {"success": True, "data": data}


@router.post("/import")
async def import_skill(req: dict):
    """从 JSON 导入 Skill"""
    service = get_skill_service()
    if not req.get('name'):
        raise HTTPException(status_code=400, detail="Skill name is required")
    skill = service.import_skill(req)
    if not skill:
        raise HTTPException(status_code=500, detail="Failed to import skill")
    return {"success": True, "skill": skill}


# ==================== Registry Routes (.claude/skills/) ====================


@router.get("/registry")
async def list_registry_skills():
    """获取 .claude/skills/ 目录的技能列表（只读）"""
    try:
        registry = get_skills_registry()
        skills = registry.list_skills()
        return {
            "success": True,
            "skills": [s.to_dict() for s in skills],
        }
    except Exception as e:
        logger.error(f"获取 registry 技能列表失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/registry/reload")
async def reload_registry():
    """重新加载 .claude/skills/ 技能"""
    try:
        registry = get_skills_registry()
        registry.reload()
        skills = registry.list_skills()
        return {
            "success": True,
            "count": len(skills),
            "message": f"已重新加载 {len(skills)} 个技能",
        }
    except Exception as e:
        logger.error(f"重新加载 registry 失败: {e}")
        return {"success": False, "error": str(e)}
