"""Scheduler Routes - 定时任务调度 API

提供调度器管理、任务 CRUD 和执行日志查询接口。
对齐前端 SchedulerStatusResponse / SchedulerTask / SchedulerLog 接口。
"""
import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

router = APIRouter(prefix="/api/scheduler", tags=["scheduler"])


# ==================== Request Models ====================

class TaskTiming(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cron: Optional[str] = None
    intervalHours: Optional[int] = Field(None, ge=1, le=8760, strict=True)

    @field_validator("cron")
    @classmethod
    def valid_schedule(cls, value):
        if value is not None:
            from apscheduler.triggers.cron import CronTrigger
            CronTrigger.from_crontab(value)
        return value

    @field_validator("params", check_fields=False)
    @classmethod
    def bounded_triage(cls, value):
        if value and "max_papers" in value:
            count = value["max_papers"]
            if type(count) is not int or not 1 <= count <= 100:
                raise ValueError("每次快筛上限为 1 至 100 篇")
        if value and "concurrency" in value:
            concurrency = value["concurrency"]
            if type(concurrency) is not int or not 1 <= concurrency <= 4:
                raise ValueError("快筛并发数为 1 到 4 的整数")
        return value


class CreateTaskRequest(TaskTiming):
    name: str
    description: str = ""
    taskType: str = "crawl"
    enabled: bool = True
    params: dict = {}
    subscriptionId: Optional[str] = None
    profileId: Optional[str] = None


class UpdateTaskRequest(TaskTiming):
    name: Optional[str] = None
    description: Optional[str] = None
    taskType: Optional[str] = None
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
    await scheduler.set_enabled(True)
    return {"success": True, "message": "调度器已启动"}


@router.post("/stop")
async def stop_scheduler():
    """停止调度器"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    await scheduler.set_enabled(False)
    return {"success": True, "message": "调度器已停止"}


# ==================== Tasks CRUD ====================

@router.get("/tasks")
async def list_tasks():
    """获取所有定时任务"""
    from src.services.scheduler import get_scheduler
    scheduler = await asyncio.to_thread(get_scheduler)

    def load_tasks():
        # Formatting an enabled task can also query pending screenings.
        return [scheduler._format_task_for_frontend(t) for t in scheduler.list_tasks()]

    return {"tasks": await scheduler.db.readers.run(load_tasks)}


@router.post("/tasks")
async def create_task(req: CreateTaskRequest):
    """创建新任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    try:
        task = scheduler.create_task(req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not task:
        raise HTTPException(status_code=500, detail="创建任务失败")
    return {"task": scheduler._format_task_for_frontend(task)}


@router.put("/tasks/{task_id}")
async def update_task(task_id: str, req: UpdateTaskRequest):
    """更新任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    updates = req.model_dump(exclude_unset=True)
    nullable = {"cron", "intervalHours", "subscriptionId", "profileId"}
    if not updates or any(v is None and k not in nullable for k, v in updates.items()):
        raise HTTPException(status_code=422, detail="请提供有效的任务设置")
    try:
        task = scheduler.update_task(task_id, updates)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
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
    if not scheduler.get_task(task_id):
        raise HTTPException(status_code=404, detail="任务不存在")
    result = await scheduler.execute_task(task_id)
    return {"task_id": task_id, "result": result}


@router.post("/tasks/{task_id}/enable")
async def enable_task(task_id: str):
    """启用任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    try:
        success = scheduler.update_task(task_id, {"enabled": True}) is not None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not success:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"task_id": task_id, "enabled": success}


@router.post("/tasks/{task_id}/disable")
async def disable_task(task_id: str):
    """禁用任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    success = scheduler.disable_task(task_id)
    if not success:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"task_id": task_id, "disabled": success}


# ==================== Logs ====================

@router.get("/digests/{report_id}")
async def get_digest(report_id: str):
    from src.services.scheduler import get_scheduler
    report = get_scheduler().db.get_report(report_id)
    if not report or report["report_type"] != "daily_digest":
        raise HTTPException(status_code=404, detail="摘要不存在或已删除")
    return {key: report[key] for key in ("id", "title", "content", "paper_count", "created_at")}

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

    if status == "success":
        status = "completed"
    logs = scheduler.get_logs(task_id=task_id, status=status, limit=actual_limit, offset=offset)
    total = scheduler.get_log_count(task_id, status)

    return {
        "logs": logs,
        "total": total,
        "page": page,
        "page_size": page_size,
    }
