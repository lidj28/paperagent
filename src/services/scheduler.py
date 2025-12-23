"""Scheduler Service - 定时任务调度系统"""
import asyncio
import json
from datetime import datetime, time
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.jobstores.memory import MemoryJobStore
from pydantic import BaseModel, Field

from src.config import get_settings


class TaskType(str, Enum):
    """任务类型"""
    CRAWL = "crawl"              # 爬取论文
    DAILY_DIGEST = "daily_digest"  # 每日摘要
    WEEKLY_REPORT = "weekly_report"  # 周报
    CLEANUP = "cleanup"          # 清理旧数据


class TaskStatus(str, Enum):
    """任务状态"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class ScheduledTask(BaseModel):
    """定时任务配置"""
    id: str
    name: str
    task_type: TaskType
    enabled: bool = True

    # 调度配置
    cron: Optional[str] = None  # Cron表达式 (如: "0 8 * * *")
    interval_hours: Optional[int] = None  # 间隔小时数

    # 任务参数
    params: dict = Field(default_factory=dict)

    # 运行统计
    last_run: Optional[datetime] = None
    next_run: Optional[datetime] = None
    run_count: int = 0
    last_status: Optional[TaskStatus] = None
    last_error: Optional[str] = None


class TaskExecutionLog(BaseModel):
    """任务执行日志"""
    task_id: str
    started_at: datetime
    ended_at: Optional[datetime] = None
    status: TaskStatus
    result: Optional[dict] = None
    error: Optional[str] = None


class SchedulerService:
    """定时任务调度服务"""

    def __init__(self):
        self.settings = get_settings()
        self.scheduler = AsyncIOScheduler(
            jobstores={'default': MemoryJobStore()},
            job_defaults={
                'coalesce': True,  # 合并错过的执行
                'max_instances': 1,  # 同一任务最多同时运行1个实例
            }
        )

        self.tasks: dict[str, ScheduledTask] = {}
        self.execution_logs: list[TaskExecutionLog] = []
        self.task_handlers: dict[TaskType, Callable] = {}
        self._system = None  # PaperAgentSystem实例（延迟加载）

        # 配置文件路径
        self.config_path = Path("data/scheduler_config.json")

        # 注册默认任务处理器
        self._register_default_handlers()

    def _register_default_handlers(self):
        """注册默认任务处理器"""
        self.task_handlers[TaskType.CRAWL] = self._handle_crawl
        self.task_handlers[TaskType.DAILY_DIGEST] = self._handle_daily_digest
        self.task_handlers[TaskType.WEEKLY_REPORT] = self._handle_weekly_report
        self.task_handlers[TaskType.CLEANUP] = self._handle_cleanup

    def _get_system(self):
        """获取PaperAgentSystem实例"""
        if self._system is None:
            from src.main import get_system
            self._system = get_system()
        return self._system

    def _notify_new_papers(self, count: int, source: str):
        """发送新论文通知"""
        try:
            from src.services.notification import get_notification_service
            notifier = get_notification_service()
            notifier.notify_new_papers(count, source)
        except Exception:
            pass  # 通知失败不影响主流程

    def _notify_report_ready(self, report_type: str, title: str):
        """发送报告生成通知"""
        try:
            from src.services.notification import get_notification_service
            notifier = get_notification_service()
            notifier.notify_report_ready(report_type, title)
        except Exception:
            pass

    def _notify_error(self, message: str):
        """发送错误通知"""
        try:
            from src.services.notification import get_notification_service
            notifier = get_notification_service()
            notifier.notify_error(message)
        except Exception:
            pass

    async def _handle_crawl(self, params: dict) -> dict:
        """处理爬取任务"""
        system = self._get_system()
        source = params.get("source", "all")
        max_results = params.get("max_results", 20)

        papers = await system.fetch_papers(source, max_results)

        # 发送通知
        if papers:
            self._notify_new_papers(len(papers), source)

        return {
            "papers_fetched": len(papers),
            "source": source,
        }

    async def _handle_daily_digest(self, params: dict) -> dict:
        """处理每日摘要任务"""
        system = self._get_system()

        # 爬取今日论文
        papers = await system.fetch_papers("all", 20)

        if not papers:
            return {"status": "no_papers", "message": "今日无新论文"}

        # 生成摘要
        report = await system.reporter.generate_digest(papers)

        # 保存到文件
        publish_result = await system.publisher.publish_to_file(
            report.get("content", ""),
            title=f"daily_digest_{datetime.now().strftime('%Y%m%d')}",
        )

        # 发送通知
        self._notify_report_ready("daily", f"每日摘要 - {len(papers)}篇论文")

        return {
            "papers_count": len(papers),
            "report_generated": True,
            "publish_result": publish_result,
        }

    async def _handle_weekly_report(self, params: dict) -> dict:
        """处理周报任务"""
        system = self._get_system()

        # 爬取本周论文 (更多)
        papers = await system.fetch_papers("all", 50)

        if not papers:
            return {"status": "no_papers"}

        # 生成周报
        report = await system.generate_report(
            papers,
            report_type="weekly"
        )

        return {
            "papers_count": len(papers),
            "report_generated": True,
        }

    async def _handle_cleanup(self, params: dict) -> dict:
        """处理清理任务"""
        # 清理30天前的执行日志
        cutoff = datetime.now().timestamp() - 30 * 24 * 3600
        before_count = len(self.execution_logs)
        self.execution_logs = [
            log for log in self.execution_logs
            if log.started_at.timestamp() > cutoff
        ]
        after_count = len(self.execution_logs)

        return {
            "logs_cleaned": before_count - after_count,
        }

    async def execute_task(self, task_id: str) -> dict:
        """执行指定任务"""
        task = self.tasks.get(task_id)
        if not task:
            return {"error": f"Task {task_id} not found"}

        # 创建执行日志
        log = TaskExecutionLog(
            task_id=task_id,
            started_at=datetime.now(),
            status=TaskStatus.RUNNING,
        )
        self.execution_logs.append(log)

        # 更新任务状态
        task.last_run = datetime.now()
        task.last_status = TaskStatus.RUNNING

        try:
            # 获取处理器
            handler = self.task_handlers.get(task.task_type)
            if not handler:
                raise ValueError(f"No handler for task type: {task.task_type}")

            # 执行任务
            result = await handler(task.params)

            # 更新状态
            log.ended_at = datetime.now()
            log.status = TaskStatus.COMPLETED
            log.result = result

            task.run_count += 1
            task.last_status = TaskStatus.COMPLETED
            task.last_error = None

            return result

        except Exception as e:
            # 记录错误
            log.ended_at = datetime.now()
            log.status = TaskStatus.FAILED
            log.error = str(e)

            task.last_status = TaskStatus.FAILED
            task.last_error = str(e)

            # 发送错误通知
            self._notify_error(f"任务 {task.name} 失败: {str(e)[:50]}")

            return {"error": str(e)}

    def add_task(self, task: ScheduledTask) -> bool:
        """添加定时任务"""
        self.tasks[task.id] = task

        if task.enabled:
            self._schedule_task(task)

        return True

    def _schedule_task(self, task: ScheduledTask):
        """调度任务到APScheduler"""
        # 移除旧的调度（如果存在）
        try:
            self.scheduler.remove_job(task.id)
        except:
            pass

        # 创建触发器
        if task.cron:
            trigger = CronTrigger.from_crontab(task.cron)
        elif task.interval_hours:
            trigger = IntervalTrigger(hours=task.interval_hours)
        else:
            return  # 没有调度配置

        # 添加任务
        def job_wrapper():
            asyncio.create_task(self.execute_task(task.id))

        job = self.scheduler.add_job(
            job_wrapper,
            trigger=trigger,
            id=task.id,
            name=task.name,
        )

        # 更新下次运行时间
        task.next_run = job.next_run_time

    def remove_task(self, task_id: str) -> bool:
        """移除任务"""
        if task_id in self.tasks:
            try:
                self.scheduler.remove_job(task_id)
            except:
                pass
            del self.tasks[task_id]
            return True
        return False

    def enable_task(self, task_id: str) -> bool:
        """启用任务"""
        task = self.tasks.get(task_id)
        if task:
            task.enabled = True
            self._schedule_task(task)
            return True
        return False

    def disable_task(self, task_id: str) -> bool:
        """禁用任务"""
        task = self.tasks.get(task_id)
        if task:
            task.enabled = False
            try:
                self.scheduler.remove_job(task_id)
            except:
                pass
            return True
        return False

    def get_task(self, task_id: str) -> Optional[ScheduledTask]:
        """获取任务"""
        return self.tasks.get(task_id)

    def list_tasks(self) -> list[ScheduledTask]:
        """列出所有任务"""
        return list(self.tasks.values())

    def get_execution_logs(self, task_id: Optional[str] = None, limit: int = 50) -> list[TaskExecutionLog]:
        """获取执行日志"""
        logs = self.execution_logs
        if task_id:
            logs = [log for log in logs if log.task_id == task_id]
        return sorted(logs, key=lambda x: x.started_at, reverse=True)[:limit]

    def start(self):
        """启动调度器"""
        if not self.scheduler.running:
            self.scheduler.start()
            self._load_default_tasks()

    def stop(self):
        """停止调度器"""
        if self.scheduler.running:
            self.scheduler.shutdown()

    def _load_default_tasks(self):
        """加载默认任务"""
        default_tasks = [
            ScheduledTask(
                id="daily_crawl",
                name="每日论文爬取",
                task_type=TaskType.CRAWL,
                cron="0 7 * * *",  # 每天早上7点
                params={"source": "all", "max_results": 30},
            ),
            ScheduledTask(
                id="daily_digest",
                name="每日摘要生成",
                task_type=TaskType.DAILY_DIGEST,
                cron="0 8 * * *",  # 每天早上8点
                params={},
            ),
            ScheduledTask(
                id="weekly_report",
                name="周报生成",
                task_type=TaskType.WEEKLY_REPORT,
                cron="0 9 * * 1",  # 每周一早上9点
                params={},
                enabled=False,  # 默认禁用
            ),
            ScheduledTask(
                id="cleanup",
                name="日志清理",
                task_type=TaskType.CLEANUP,
                cron="0 3 * * 0",  # 每周日凌晨3点
                params={},
            ),
        ]

        for task in default_tasks:
            if task.id not in self.tasks:
                self.add_task(task)

    def save_config(self):
        """保存配置到文件"""
        self.config_path.parent.mkdir(parents=True, exist_ok=True)

        config = {
            "tasks": [task.model_dump() for task in self.tasks.values()]
        }

        with open(self.config_path, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False, indent=2, default=str)

    def load_config(self):
        """从文件加载配置"""
        if not self.config_path.exists():
            return

        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)

            for task_data in config.get("tasks", []):
                task = ScheduledTask(**task_data)
                self.add_task(task)
        except Exception as e:
            print(f"Failed to load scheduler config: {e}")

    def get_status(self) -> dict:
        """获取调度器状态"""
        return {
            "running": self.scheduler.running,
            "task_count": len(self.tasks),
            "enabled_count": sum(1 for t in self.tasks.values() if t.enabled),
            "tasks": [
                {
                    "id": t.id,
                    "name": t.name,
                    "type": t.task_type.value,
                    "enabled": t.enabled,
                    "last_run": t.last_run.isoformat() if t.last_run else None,
                    "next_run": t.next_run.isoformat() if t.next_run else None,
                    "last_status": t.last_status.value if t.last_status else None,
                }
                for t in self.tasks.values()
            ]
        }


# 全局调度器实例
_scheduler: Optional[SchedulerService] = None


def get_scheduler() -> SchedulerService:
    """获取全局调度器实例"""
    global _scheduler
    if _scheduler is None:
        _scheduler = SchedulerService()
    return _scheduler
