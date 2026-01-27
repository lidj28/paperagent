"""Scheduler Routes

Phase 2 重构：从 app.py 提取的调度器相关 API 端点。
"""
from typing import Optional

from fastapi import APIRouter

router = APIRouter(prefix="/api/scheduler", tags=["scheduler"])


@router.get("/status")
async def api_scheduler_status():
    """获取调度器状态"""
    try:
        from src.services.scheduler import get_scheduler
        scheduler = get_scheduler()
        return scheduler.get_status()
    except Exception as e:
        return {"running": False, "error": str(e)}


@router.get("/tasks")
async def api_scheduler_tasks():
    """获取所有定时任务"""
    try:
        from src.services.scheduler import get_scheduler
        scheduler = get_scheduler()
        return {"tasks": [task.model_dump() for task in scheduler.list_tasks()]}
    except Exception as e:
        return {"tasks": [], "error": str(e)}


@router.post("/tasks/{task_id}/run")
async def api_run_task(task_id: str):
    """立即执行指定任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    result = await scheduler.execute_task(task_id)
    return {"task_id": task_id, "result": result}


@router.post("/tasks/{task_id}/enable")
async def api_enable_task(task_id: str):
    """启用任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    success = scheduler.enable_task(task_id)
    return {"task_id": task_id, "enabled": success}


@router.post("/tasks/{task_id}/disable")
async def api_disable_task(task_id: str):
    """禁用任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    success = scheduler.disable_task(task_id)
    return {"task_id": task_id, "disabled": success}


@router.get("/logs")
async def api_scheduler_logs(task_id: Optional[str] = None, limit: int = 50):
    """获取执行日志"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    logs = scheduler.get_execution_logs(task_id, limit)
    return {"logs": [log.model_dump() for log in logs]}
