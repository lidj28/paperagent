"""Skills API Routes

提供技能列表和详情的 REST API。

Endpoints:
- GET /api/skills - 获取所有技能列表
- GET /api/skills/{name} - 获取单个技能详情
- POST /api/skills/reload - 重新加载技能（可选）
"""
import logging

from fastapi import APIRouter, HTTPException

from src.services.skills_registry import get_skills_registry

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/skills", tags=["Skills"])


@router.get("")
async def list_skills():
    """获取所有技能列表

    Returns:
        {
            "skills": [
                {
                    "name": "literature-review",
                    "description": "...",
                    "allowedTools": ["Read", "Write", "Edit", "Bash"],
                    "license": "MIT",
                    "author": "K-Dense Inc.",
                    "version": null,
                    "references": ["citation_styles.md", "database_strategies.md"],
                    "scripts": [],
                    "enabled": true
                },
                ...
            ]
        }
    """
    try:
        registry = get_skills_registry()
        skills = registry.list_skills()
        return {
            "skills": [s.to_dict() for s in skills]
        }
    except Exception as e:
        logger.error(f"获取技能列表失败: {e}")
        raise HTTPException(status_code=500, detail=f"获取技能列表失败: {str(e)}")


@router.get("/{name}")
async def get_skill(name: str):
    """获取单个技能详情

    Args:
        name: 技能名称

    Returns:
        技能详情对象，与 skills 列表中的元素结构相同
    """
    try:
        registry = get_skills_registry()
        skill = registry.get_skill(name)

        if skill is None:
            raise HTTPException(status_code=404, detail=f"技能不存在: {name}")

        return skill.to_dict()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取技能详情失败: {name}, 错误: {e}")
        raise HTTPException(status_code=500, detail=f"获取技能详情失败: {str(e)}")


@router.post("/reload")
async def reload_skills():
    """重新加载所有技能

    用于开发调试，手动触发重新扫描技能目录。

    Returns:
        {"success": true, "count": <技能数量>}
    """
    try:
        registry = get_skills_registry()
        registry.reload()
        skills = registry.list_skills()
        return {
            "success": True,
            "count": len(skills),
            "message": f"已重新加载 {len(skills)} 个技能"
        }
    except Exception as e:
        logger.error(f"重新加载技能失败: {e}")
        return {
            "success": False,
            "error": str(e)
        }
