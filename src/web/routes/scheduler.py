"""Scheduler Routes - 定时任务调度 API

提供调度器管理、任务 CRUD 和执行日志查询接口。
对齐前端 SchedulerStatusResponse / SchedulerTask / SchedulerLog 接口。
"""
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api/scheduler", tags=["scheduler"])


# ==================== Request Models ====================

class CreateTaskRequest(BaseModel):
    name: str
    description: str = ""
    taskType: str = "crawl"
    cron: Optional[str] = None
    intervalHours: Optional[int] = None
    enabled: bool = True
    params: dict = {}
    subscriptionId: Optional[str] = None
    profileId: Optional[str] = None


class UpdateTaskRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    taskType: Optional[str] = None
    cron: Optional[str] = None
    intervalHours: Optional[int] = None
    enabled: Optional[bool] = None
    params: Optional[dict] = None
    subscriptionId: Optional[str] = None
    profileId: Optional[str] = None


# ==================== Scheduler control ====================

@router.get("/status")
async def get_scheduler_status():
    """获取调度器状态（对齐前端 SchedulerStatusResponse）"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    return scheduler.get_status()


@router.post("/start")
async def start_scheduler():
    """启动调度器"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    if scheduler.is_running:
        return {"success": True, "message": "调度器已在运行"}
    scheduler.start()
    return {"success": True, "message": "调度器已启动"}


@router.post("/stop")
async def stop_scheduler():
    """停止调度器"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    if not scheduler.is_running:
        return {"success": True, "message": "调度器未运行"}
    scheduler.stop()
    return {"success": True, "message": "调度器已停止"}


# ==================== Tasks CRUD ====================

@router.get("/tasks")
async def list_tasks():
    """获取所有定时任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    tasks = scheduler.list_tasks()
    return {"tasks": [scheduler._format_task_for_frontend(t) for t in tasks]}


@router.post("/tasks")
async def create_task(req: CreateTaskRequest):
    """创建新任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    task = scheduler.create_task(req.model_dump())
    if not task:
        raise HTTPException(status_code=500, detail="创建任务失败")
    return {"task": scheduler._format_task_for_frontend(task)}


@router.put("/tasks/{task_id}")
async def update_task(task_id: str, req: UpdateTaskRequest):
    """更新任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    task = scheduler.update_task(task_id, updates)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"task": scheduler._format_task_for_frontend(task)}


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: str):
    """删除任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    if not scheduler.delete_task(task_id):
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"success": True, "message": "任务已删除"}


@router.post("/tasks/{task_id}/run")
async def run_task(task_id: str):
    """立即执行指定任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    result = await scheduler.execute_task(task_id)
    return {"task_id": task_id, "result": result}


@router.post("/tasks/{task_id}/enable")
async def enable_task(task_id: str):
    """启用任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    success = scheduler.enable_task(task_id)
    return {"task_id": task_id, "enabled": success}


@router.post("/tasks/{task_id}/disable")
async def disable_task(task_id: str):
    """禁用任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    success = scheduler.disable_task(task_id)
    return {"task_id": task_id, "disabled": success}


# ==================== Logs ====================

@router.get("/logs")
async def get_logs(
    task_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
    page: int = 1,
    page_size: int = 20,
):
    """获取执行日志"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()

    actual_limit = page_size
    offset = (page - 1) * page_size

    logs = scheduler.get_logs(task_id=task_id, status=status, limit=actual_limit, offset=offset)
    total = scheduler.get_log_count(task_id)

    return {
        "logs": logs,
        "total": total,
        "page": page,
        "page_size": page_size,
    }
