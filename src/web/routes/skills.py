"""Skills API Routes — .claude/skills/ 技能包（只读）

技能只有一种：磁盘上的技能包。这些接口与模型的 load_skill /
read_skill_file 工具读的是同一份内容、同一套路径防护，
用于让用户核对"模型到底看到了什么"。

旧的数据库侧 Skill CRUD（本质是助手预设）已并入「助手」，整体移除。

Endpoints:
- GET    /api/skills/registry              — .claude/skills/ 只读列表
- POST   /api/skills/registry/reload       — 重新加载 registry
- GET    /api/skills/registry/{name}       — 技能包详情（SKILL.md 正文 + 资源清单）
- GET    /api/skills/registry/{name}/file  — 读取技能包内文件（?path=&offset=）
"""

import logging

from fastapi import APIRouter, HTTPException

from src.services.skill_tool import MAX_FILE_CHARS
from src.services.skills_registry import SkillResourceError, get_skills_registry

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/skills", tags=["Skills"])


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


@router.get("/registry/{name}")
async def get_registry_skill(name: str):
    """获取单个技能包的完整内容（SKILL.md 正文 + 可读资源清单）

    与模型 `load_skill(name)` 拿到的是同一份正文，方便用户核对
    "模型到底看到了什么"。
    """
    registry = get_skills_registry()
    skill = registry.get_skill(name)
    if not skill:
        raise HTTPException(status_code=404, detail=f"技能不存在: {name}")

    data = skill.to_dict()
    data["body"] = skill.body or ""
    data["resources"] = registry.resource_list(name)
    return {"success": True, "skill": data}


@router.get("/registry/{name}/file")
async def read_registry_skill_file(name: str, path: str, offset: int = 0):
    """读取技能包内的一个文件（与 read_skill_file 工具共用同一套路径防护）"""
    registry = get_skills_registry()
    if not registry.get_skill(name):
        raise HTTPException(status_code=404, detail=f"技能不存在: {name}")

    try:
        content, truncated = registry.read_resource(
            name, path, offset=max(0, offset), limit=MAX_FILE_CHARS
        )
    except SkillResourceError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return {
        "success": True,
        "skill": name,
        "path": path,
        "content": content,
        "truncated": truncated,
        "next_offset": offset + len(content) if truncated else None,
    }
