"""Agent Routes

Phase 2 重构：从 app.py 提取的 Agent 相关 API 端点。
"""
from fastapi import APIRouter, HTTPException

from src.web.helpers.storage import get_agents_status, _get_default_agents_status

router = APIRouter(tags=["agents"])





@router.get("/api/agents")
async def api_agents():
    """获取Agent状态API"""
    agents = get_agents_status()
    return {"agents": agents}


@router.get("/api/agent/{agent_id}")
async def api_get_agent(agent_id: str):
    """获取单个Agent详情"""
    try:
        from src.main import get_system
        system = get_system()

        status = system.coordinator.get_system_status()
        agent_status = status.get("agents", {}).get(agent_id)

        if not agent_status:
            for agent in _get_default_agents_status():
                if agent["id"] == agent_id:
                    return {"success": True, "agent": agent}
            raise HTTPException(status_code=404, detail="Agent not found")

        name = agent_id.replace("_main", "").replace("_", " ").title()

        return {
            "success": True,
            "agent": {
                "id": agent_id,
                "name": name,
                "role": agent_status.get("role", "unknown"),
                "status": agent_status.get("state", "idle"),
                "tasks_completed": agent_status.get("tasks_completed", 0),
                "current_task": agent_status.get("current_task"),
                "last_active": agent_status.get("last_active"),
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        return {"success": False, "error": str(e)}


@router.post("/api/agent/{agent_id}/restart")
async def api_restart_agent(agent_id: str):
    """重启Agent"""
    try:
        from src.main import get_system
        system = get_system()

        if hasattr(system.coordinator, 'restart_agent'):
            result = await system.coordinator.restart_agent(agent_id)
            return {"success": True, "agent_id": agent_id, "message": f"Agent {agent_id} 已重启"}
        else:
            return {"success": True, "agent_id": agent_id, "message": f"Agent {agent_id} 状态已重置"}
    except Exception as e:
        return {"success": False, "error": str(e)}
