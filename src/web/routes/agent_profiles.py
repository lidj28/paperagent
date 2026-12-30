"""运行时只读方案列表和分析启动参数。"""

from fastapi import APIRouter, HTTPException

from src.services.agent_profile import get_agent_profile_service

router = APIRouter(prefix="/api/agent-profiles", tags=["agent-profiles"])


@router.get("")
async def list_profiles():
    """供单篇、批量和定时任务选择已有方案。"""
    return {"profiles": get_agent_profile_service().list_profiles()}


@router.get("/{profile_id}/analysis-defaults")
async def get_analysis_defaults(profile_id: str):
    """返回与后端实际执行一致的启动参数。"""
    service = get_agent_profile_service()
    if not service.get_profile(profile_id):
        raise HTTPException(status_code=404, detail="方案不存在")
    try:
        return {"defaults": service.resolve_analysis_defaults(profile_id)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="方案参数无效，请选择其他方案") from exc
