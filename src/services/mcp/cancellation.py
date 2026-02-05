"""MCP Tool 取消机制

提供工具调用的取消能力，允许用户中断正在执行的工具调用。

主要组件：
- CancellationToken: 取消令牌，用于检查和触发取消
- MCPTaskManager: 管理活跃任务和其取消令牌
"""

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Coroutine, Optional, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


class TaskStatus(Enum):
    """任务状态"""
    PENDING = "pending"        # 等待执行
    RUNNING = "running"        # 执行中
    COMPLETED = "completed"    # 已完成
    CANCELLED = "cancelled"    # 已取消
    FAILED = "failed"          # 执行失败


class CancellationError(Exception):
    """取消异常"""
    pass


@dataclass
class CancellationToken:
    """取消令牌

    用于在异步操作中检查是否应该取消执行。

    使用示例：
        token = CancellationToken()

        async def my_task(token: CancellationToken):
            for i in range(100):
                token.raise_if_cancelled()  # 检查并抛出异常
                await do_work()

        # 在另一个地方取消
        token.cancel()
    """

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    _cancelled: bool = field(default=False, init=False, repr=False)
    _cancel_reason: Optional[str] = field(default=None, init=False, repr=False)
    _cancel_time: Optional[float] = field(default=None, init=False, repr=False)
    _callbacks: list[Callable[[], None]] = field(default_factory=list, init=False, repr=False)

    @property
    def is_cancelled(self) -> bool:
        """是否已取消"""
        return self._cancelled

    @property
    def cancel_reason(self) -> Optional[str]:
        """取消原因"""
        return self._cancel_reason

    def cancel(self, reason: Optional[str] = None) -> bool:
        """请求取消

        Args:
            reason: 取消原因

        Returns:
            True 如果成功触发取消，False 如果已经取消过
        """
        if self._cancelled:
            return False

        self._cancelled = True
        self._cancel_reason = reason
        self._cancel_time = time.time()

        # 执行回调
        for callback in self._callbacks:
            try:
                callback()
            except Exception as e:
                logger.warning(f"Cancellation callback error: {e}")

        logger.info(f"Task {self.id} cancelled: {reason or 'user requested'}")
        return True

    def raise_if_cancelled(self) -> None:
        """如果已取消则抛出异常

        Raises:
            CancellationError: 如果已取消
        """
        if self._cancelled:
            raise CancellationError(self._cancel_reason or "Operation cancelled")

    def on_cancel(self, callback: Callable[[], None]) -> None:
        """注册取消回调

        Args:
            callback: 取消时调用的函数
        """
        self._callbacks.append(callback)
        # 如果已经取消，立即调用
        if self._cancelled:
            try:
                callback()
            except Exception as e:
                logger.warning(f"Cancellation callback error: {e}")


@dataclass
class TaskInfo:
    """任务信息"""

    id: str
    tool_name: str
    server_name: str
    arguments: dict
    token: CancellationToken
    status: TaskStatus = TaskStatus.PENDING
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    result: Any = None
    error: Optional[str] = None

    def start(self) -> None:
        """标记为开始执行"""
        self.status = TaskStatus.RUNNING
        self.started_at = time.time()

    def complete(self, result: Any) -> None:
        """标记为完成"""
        self.status = TaskStatus.COMPLETED
        self.completed_at = time.time()
        self.result = result

    def fail(self, error: str) -> None:
        """标记为失败"""
        self.status = TaskStatus.FAILED
        self.completed_at = time.time()
        self.error = error

    def cancel(self, reason: Optional[str] = None) -> bool:
        """取消任务"""
        if self.token.cancel(reason):
            self.status = TaskStatus.CANCELLED
            self.completed_at = time.time()
            self.error = reason or "Cancelled by user"
            return True
        return False

    @property
    def is_finished(self) -> bool:
        """是否已结束（完成/取消/失败）"""
        return self.status in (TaskStatus.COMPLETED, TaskStatus.CANCELLED, TaskStatus.FAILED)

    @property
    def duration_ms(self) -> Optional[int]:
        """执行耗时（毫秒）"""
        if self.started_at is None:
            return None
        end = self.completed_at or time.time()
        return int((end - self.started_at) * 1000)

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "id": self.id,
            "tool_name": self.tool_name,
            "server_name": self.server_name,
            "status": self.status.value,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "duration_ms": self.duration_ms,
            "is_cancelled": self.token.is_cancelled,
            "error": self.error,
        }


class MCPTaskManager:
    """MCP 任务管理器

    管理工具调用任务的生命周期，支持任务取消。

    使用示例：
        manager = MCPTaskManager()

        # 创建任务
        task = manager.create_task("browser_snapshot", "playwright", {})

        # 执行任务（使用 token 检查取消）
        try:
            task.start()
            result = await execute_tool(task.tool_name, task.arguments, task.token)
            task.complete(result)
        except CancellationError:
            # 已取消
            pass
        except Exception as e:
            task.fail(str(e))

        # 在另一个地方取消
        manager.cancel_task(task.id, "User requested")
    """

    # 任务清理间隔（秒）
    CLEANUP_INTERVAL = 60
    # 已完成任务保留时间（秒）
    COMPLETED_TASK_TTL = 300
    # 最大活跃任务数
    MAX_ACTIVE_TASKS = 100

    def __init__(self):
        self._tasks: dict[str, TaskInfo] = {}
        self._lock = asyncio.Lock()
        self._last_cleanup = time.time()

    async def create_task(
        self,
        tool_name: str,
        server_name: str,
        arguments: dict,
        task_id: Optional[str] = None,
    ) -> TaskInfo:
        """创建新任务

        Args:
            tool_name: 工具名称
            server_name: Server 名称
            arguments: 调用参数
            task_id: 可选的任务 ID，如果不提供则自动生成

        Returns:
            TaskInfo 对象
        """
        async with self._lock:
            # 定期清理
            await self._cleanup_if_needed()

            # 检查任务数量
            active_count = sum(1 for t in self._tasks.values() if not t.is_finished)
            if active_count >= self.MAX_ACTIVE_TASKS:
                raise RuntimeError(f"Too many active tasks (max: {self.MAX_ACTIVE_TASKS})")

            # 创建任务
            task_id = task_id or str(uuid.uuid4())
            token = CancellationToken(id=task_id)

            task = TaskInfo(
                id=task_id,
                tool_name=tool_name,
                server_name=server_name,
                arguments=arguments,
                token=token,
            )

            self._tasks[task_id] = task
            logger.debug(f"Created task {task_id} for {server_name}/{tool_name}")

            return task

    def get_task(self, task_id: str) -> Optional[TaskInfo]:
        """获取任务信息"""
        return self._tasks.get(task_id)

    def cancel_task(self, task_id: str, reason: Optional[str] = None) -> bool:
        """取消任务

        Args:
            task_id: 任务 ID
            reason: 取消原因

        Returns:
            True 如果成功取消，False 如果任务不存在或已结束
        """
        task = self._tasks.get(task_id)
        if not task:
            logger.warning(f"Task not found: {task_id}")
            return False

        if task.is_finished:
            logger.warning(f"Task already finished: {task_id}")
            return False

        return task.cancel(reason)

    def list_tasks(
        self,
        status: Optional[TaskStatus] = None,
        server_name: Optional[str] = None,
        limit: int = 50,
    ) -> list[TaskInfo]:
        """列出任务

        Args:
            status: 按状态过滤
            server_name: 按 Server 名称过滤
            limit: 返回数量限制

        Returns:
            TaskInfo 列表
        """
        tasks = list(self._tasks.values())

        if status:
            tasks = [t for t in tasks if t.status == status]

        if server_name:
            tasks = [t for t in tasks if t.server_name == server_name]

        # 按创建时间倒序
        tasks.sort(key=lambda t: t.created_at, reverse=True)

        return tasks[:limit]

    def get_active_tasks(self) -> list[TaskInfo]:
        """获取所有活跃任务（未完成）"""
        return [t for t in self._tasks.values() if not t.is_finished]

    async def cancel_all(self, reason: str = "Shutdown") -> int:
        """取消所有活跃任务

        Args:
            reason: 取消原因

        Returns:
            取消的任务数量
        """
        count = 0
        async with self._lock:
            for task in self._tasks.values():
                if not task.is_finished:
                    task.cancel(reason)
                    count += 1

        logger.info(f"Cancelled {count} active tasks: {reason}")
        return count

    async def _cleanup_if_needed(self) -> None:
        """清理已完成的旧任务（如果需要）"""
        now = time.time()
        if now - self._last_cleanup < self.CLEANUP_INTERVAL:
            return

        self._last_cleanup = now
        cutoff = now - self.COMPLETED_TASK_TTL

        to_remove = [
            task_id
            for task_id, task in self._tasks.items()
            if task.is_finished and task.completed_at and task.completed_at < cutoff
        ]

        for task_id in to_remove:
            del self._tasks[task_id]

        if to_remove:
            logger.debug(f"Cleaned up {len(to_remove)} old tasks")

    async def run_with_cancellation(
        self,
        coro: Coroutine[Any, Any, T],
        token: CancellationToken,
        check_interval: float = 0.1,
    ) -> T:
        """运行可取消的协程

        在协程执行期间定期检查取消状态。

        Args:
            coro: 要执行的协程
            token: 取消令牌
            check_interval: 检查间隔（秒）

        Returns:
            协程的返回值

        Raises:
            CancellationError: 如果被取消
        """
        task = asyncio.create_task(coro)

        # 注册取消回调
        def on_cancel():
            if not task.done():
                task.cancel()

        token.on_cancel(on_cancel)

        try:
            while not task.done():
                # 检查取消
                if token.is_cancelled:
                    task.cancel()
                    raise CancellationError(token.cancel_reason or "Operation cancelled")

                # 等待一小段时间
                try:
                    return await asyncio.wait_for(
                        asyncio.shield(task),
                        timeout=check_interval
                    )
                except asyncio.TimeoutError:
                    continue

            return task.result()

        except asyncio.CancelledError:
            raise CancellationError(token.cancel_reason or "Operation cancelled")


# ============ 全局单例 ============

_task_manager: Optional[MCPTaskManager] = None


def get_task_manager() -> MCPTaskManager:
    """获取全局任务管理器"""
    global _task_manager
    if _task_manager is None:
        _task_manager = MCPTaskManager()
    return _task_manager


__all__ = [
    "TaskStatus",
    "CancellationError",
    "CancellationToken",
    "TaskInfo",
    "MCPTaskManager",
    "get_task_manager",
]
