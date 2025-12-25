"""Observability Service - Agent日志追踪、工作流可视化、质量指标"""
import asyncio
import json
from collections import deque
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Optional
from pydantic import BaseModel, Field


class LogLevel(str, Enum):
    """日志级别"""
    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class EventType(str, Enum):
    """事件类型"""
    # Agent 事件
    AGENT_STARTED = "agent_started"
    AGENT_STOPPED = "agent_stopped"
    AGENT_STATE_CHANGE = "agent_state_change"
    AGENT_ERROR = "agent_error"

    # 任务事件
    TASK_CREATED = "task_created"
    TASK_STARTED = "task_started"
    TASK_COMPLETED = "task_completed"
    TASK_FAILED = "task_failed"

    # 工作流事件
    WORKFLOW_STARTED = "workflow_started"
    WORKFLOW_STEP_STARTED = "workflow_step_started"
    WORKFLOW_STEP_COMPLETED = "workflow_step_completed"
    WORKFLOW_STEP_FAILED = "workflow_step_failed"
    WORKFLOW_COMPLETED = "workflow_completed"
    WORKFLOW_FAILED = "workflow_failed"

    # 质量门控事件
    QUALITY_GATE_CHECK = "quality_gate_check"
    QUALITY_GATE_PASS = "quality_gate_pass"
    QUALITY_GATE_FAIL = "quality_gate_fail"

    # 协作事件
    COLLABORATION_STARTED = "collaboration_started"
    COLLABORATION_ROUND = "collaboration_round"
    COLLABORATION_COMPLETED = "collaboration_completed"

    # 系统事件
    SYSTEM_INFO = "system_info"
    SYSTEM_WARNING = "system_warning"
    SYSTEM_ERROR = "system_error"


class LogEntry(BaseModel):
    """日志条目"""
    id: str = Field(default_factory=lambda: datetime.now().strftime("%Y%m%d%H%M%S%f"))
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())
    level: LogLevel = LogLevel.INFO
    event_type: EventType
    source: str  # agent_id or "system"
    message: str
    data: dict[str, Any] = Field(default_factory=dict)
    duration_ms: Optional[float] = None
    parent_id: Optional[str] = None  # 用于关联事件


class WorkflowTrace(BaseModel):
    """工作流追踪"""
    id: str
    workflow_id: str
    workflow_name: str
    status: str = "running"  # running, completed, failed
    started_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    completed_at: Optional[str] = None
    duration_ms: Optional[float] = None
    inputs: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, Any] = Field(default_factory=dict)
    steps: list[dict] = Field(default_factory=list)
    errors: list[dict] = Field(default_factory=list)


class AgentMetrics(BaseModel):
    """Agent 指标"""
    agent_id: str
    role: str
    total_tasks: int = 0
    completed_tasks: int = 0
    failed_tasks: int = 0
    avg_task_duration_ms: float = 0.0
    success_rate: float = 1.0
    last_active: Optional[str] = None
    current_state: str = "idle"
    task_history: list[dict] = Field(default_factory=list)


class QualityMetrics(BaseModel):
    """质量指标"""
    total_checks: int = 0
    passed_checks: int = 0
    failed_checks: int = 0
    review_checks: int = 0
    pass_rate: float = 1.0
    avg_score: float = 0.0
    by_gate_type: dict[str, dict] = Field(default_factory=dict)
    recent_issues: list[dict] = Field(default_factory=list)


class SystemMetrics(BaseModel):
    """系统指标"""
    uptime_seconds: float = 0.0
    total_workflows: int = 0
    active_workflows: int = 0
    completed_workflows: int = 0
    failed_workflows: int = 0
    total_papers_processed: int = 0
    total_reports_generated: int = 0
    agent_count: int = 0
    active_agents: int = 0


class ObservabilityService:
    """可观测性服务"""

    def __init__(self, max_logs: int = 1000, max_traces: int = 100):
        self._logs: deque[LogEntry] = deque(maxlen=max_logs)
        self._traces: dict[str, WorkflowTrace] = {}
        self._agent_metrics: dict[str, AgentMetrics] = {}
        self._quality_metrics = QualityMetrics()
        self._system_metrics = SystemMetrics()
        self._started_at = datetime.now()

        # WebSocket 订阅者
        self._subscribers: list[Callable] = []

        # 活跃工作流追踪
        self._active_traces: dict[str, WorkflowTrace] = {}

    # ==================== 日志记录 ====================

    def log(
        self,
        event_type: EventType,
        message: str,
        source: str = "system",
        level: LogLevel = LogLevel.INFO,
        data: dict | None = None,
        duration_ms: float | None = None,
        parent_id: str | None = None,
    ) -> LogEntry:
        """记录日志"""
        entry = LogEntry(
            level=level,
            event_type=event_type,
            source=source,
            message=message,
            data=data or {},
            duration_ms=duration_ms,
            parent_id=parent_id,
        )

        self._logs.append(entry)

        # 通知订阅者
        self._notify_subscribers({
            "type": "log",
            "data": entry.model_dump(),
        })

        return entry

    def get_logs(
        self,
        limit: int = 100,
        level: LogLevel | None = None,
        event_type: EventType | None = None,
        source: str | None = None,
        since: str | None = None,
    ) -> list[LogEntry]:
        """获取日志"""
        logs = list(self._logs)

        # 过滤
        if level:
            logs = [l for l in logs if l.level == level]
        if event_type:
            logs = [l for l in logs if l.event_type == event_type]
        if source:
            logs = [l for l in logs if l.source == source]
        if since:
            logs = [l for l in logs if l.timestamp >= since]

        # 倒序（最新在前）
        logs.reverse()

        return logs[:limit]

    # ==================== Agent 追踪 ====================

    def track_agent_start(self, agent_id: str, role: str) -> None:
        """追踪 Agent 启动"""
        if agent_id not in self._agent_metrics:
            self._agent_metrics[agent_id] = AgentMetrics(
                agent_id=agent_id,
                role=role,
            )

        self.log(
            EventType.AGENT_STARTED,
            f"Agent {agent_id} 启动",
            source=agent_id,
            data={"role": role},
        )

        self._system_metrics.agent_count = len(self._agent_metrics)

    def track_agent_state_change(
        self,
        agent_id: str,
        old_state: str,
        new_state: str,
    ) -> None:
        """追踪 Agent 状态变化"""
        if agent_id in self._agent_metrics:
            self._agent_metrics[agent_id].current_state = new_state
            self._agent_metrics[agent_id].last_active = datetime.now().isoformat()

        self.log(
            EventType.AGENT_STATE_CHANGE,
            f"Agent {agent_id} 状态: {old_state} -> {new_state}",
            source=agent_id,
            data={"old_state": old_state, "new_state": new_state},
        )

        # 更新活跃 Agent 数
        self._system_metrics.active_agents = sum(
            1 for m in self._agent_metrics.values()
            if m.current_state != "idle"
        )

    def track_task_start(
        self,
        agent_id: str,
        task_id: str,
        task_name: str,
    ) -> None:
        """追踪任务开始"""
        if agent_id in self._agent_metrics:
            self._agent_metrics[agent_id].total_tasks += 1

        self.log(
            EventType.TASK_STARTED,
            f"任务 {task_name} 开始",
            source=agent_id,
            data={"task_id": task_id, "task_name": task_name},
        )

    def track_task_complete(
        self,
        agent_id: str,
        task_id: str,
        task_name: str,
        duration_ms: float,
        success: bool = True,
        error: str | None = None,
    ) -> None:
        """追踪任务完成"""
        if agent_id in self._agent_metrics:
            metrics = self._agent_metrics[agent_id]

            if success:
                metrics.completed_tasks += 1
            else:
                metrics.failed_tasks += 1

            # 更新平均时长
            total = metrics.completed_tasks + metrics.failed_tasks
            if total > 0:
                metrics.avg_task_duration_ms = (
                    (metrics.avg_task_duration_ms * (total - 1) + duration_ms) / total
                )
                metrics.success_rate = metrics.completed_tasks / total

            # 记录历史
            metrics.task_history.append({
                "task_id": task_id,
                "task_name": task_name,
                "success": success,
                "duration_ms": duration_ms,
                "timestamp": datetime.now().isoformat(),
            })
            # 只保留最近 50 条
            if len(metrics.task_history) > 50:
                metrics.task_history = metrics.task_history[-50:]

        event_type = EventType.TASK_COMPLETED if success else EventType.TASK_FAILED
        level = LogLevel.INFO if success else LogLevel.ERROR

        self.log(
            event_type,
            f"任务 {task_name} {'完成' if success else '失败'}",
            source=agent_id,
            level=level,
            data={
                "task_id": task_id,
                "task_name": task_name,
                "success": success,
                "error": error,
            },
            duration_ms=duration_ms,
        )

    def get_agent_metrics(self, agent_id: str | None = None) -> dict | list:
        """获取 Agent 指标"""
        if agent_id:
            return self._agent_metrics.get(agent_id, AgentMetrics(
                agent_id=agent_id, role="unknown"
            )).model_dump()

        return [m.model_dump() for m in self._agent_metrics.values()]

    # ==================== 工作流追踪 ====================

    def start_workflow_trace(
        self,
        execution_id: str,
        workflow_id: str,
        workflow_name: str,
        inputs: dict | None = None,
    ) -> WorkflowTrace:
        """开始工作流追踪"""
        trace = WorkflowTrace(
            id=execution_id,
            workflow_id=workflow_id,
            workflow_name=workflow_name,
            inputs=inputs or {},
        )

        self._traces[execution_id] = trace
        self._active_traces[execution_id] = trace
        self._system_metrics.total_workflows += 1
        self._system_metrics.active_workflows += 1

        self.log(
            EventType.WORKFLOW_STARTED,
            f"工作流 {workflow_name} 开始执行",
            source="workflow_engine",
            data={
                "execution_id": execution_id,
                "workflow_id": workflow_id,
                "inputs": inputs,
            },
        )

        self._notify_subscribers({
            "type": "workflow_start",
            "data": trace.model_dump(),
        })

        return trace

    def track_workflow_step(
        self,
        execution_id: str,
        step_id: str,
        step_name: str,
        status: str,  # started, completed, failed
        result: dict | None = None,
        error: str | None = None,
        duration_ms: float | None = None,
    ) -> None:
        """追踪工作流步骤"""
        trace = self._traces.get(execution_id)
        if not trace:
            return

        step_data = {
            "step_id": step_id,
            "step_name": step_name,
            "status": status,
            "timestamp": datetime.now().isoformat(),
            "duration_ms": duration_ms,
        }

        if status == "started":
            trace.steps.append(step_data)
            event_type = EventType.WORKFLOW_STEP_STARTED
        elif status == "completed":
            # 更新已有步骤
            for step in trace.steps:
                if step["step_id"] == step_id:
                    step.update(step_data)
                    step["result"] = result
                    break
            event_type = EventType.WORKFLOW_STEP_COMPLETED
        else:
            for step in trace.steps:
                if step["step_id"] == step_id:
                    step.update(step_data)
                    step["error"] = error
                    break
            trace.errors.append({
                "step_id": step_id,
                "error": error,
                "timestamp": datetime.now().isoformat(),
            })
            event_type = EventType.WORKFLOW_STEP_FAILED

        self.log(
            event_type,
            f"步骤 {step_name} {status}",
            source="workflow_engine",
            level=LogLevel.ERROR if status == "failed" else LogLevel.INFO,
            data={
                "execution_id": execution_id,
                "step_id": step_id,
                "step_name": step_name,
                "error": error,
            },
            duration_ms=duration_ms,
            parent_id=execution_id,
        )

        self._notify_subscribers({
            "type": "workflow_step",
            "data": {
                "execution_id": execution_id,
                "step": step_data,
            },
        })

    def complete_workflow_trace(
        self,
        execution_id: str,
        success: bool = True,
        outputs: dict | None = None,
        error: str | None = None,
    ) -> None:
        """完成工作流追踪"""
        trace = self._traces.get(execution_id)
        if not trace:
            return

        trace.status = "completed" if success else "failed"
        trace.completed_at = datetime.now().isoformat()
        trace.outputs = outputs or {}

        # 计算时长
        start_time = datetime.fromisoformat(trace.started_at)
        end_time = datetime.fromisoformat(trace.completed_at)
        trace.duration_ms = (end_time - start_time).total_seconds() * 1000

        if error:
            trace.errors.append({
                "step_id": "workflow",
                "error": error,
                "timestamp": datetime.now().isoformat(),
            })

        # 更新指标
        self._system_metrics.active_workflows -= 1
        if success:
            self._system_metrics.completed_workflows += 1
        else:
            self._system_metrics.failed_workflows += 1

        # 从活跃追踪中移除
        self._active_traces.pop(execution_id, None)

        event_type = EventType.WORKFLOW_COMPLETED if success else EventType.WORKFLOW_FAILED

        self.log(
            event_type,
            f"工作流 {trace.workflow_name} {'完成' if success else '失败'}",
            source="workflow_engine",
            level=LogLevel.INFO if success else LogLevel.ERROR,
            data={
                "execution_id": execution_id,
                "workflow_id": trace.workflow_id,
                "success": success,
                "error": error,
            },
            duration_ms=trace.duration_ms,
        )

        self._notify_subscribers({
            "type": "workflow_complete",
            "data": trace.model_dump(),
        })

    def get_workflow_trace(self, execution_id: str) -> dict | None:
        """获取工作流追踪"""
        trace = self._traces.get(execution_id)
        return trace.model_dump() if trace else None

    def get_active_workflows(self) -> list[dict]:
        """获取活跃工作流"""
        return [t.model_dump() for t in self._active_traces.values()]

    def get_workflow_history(self, limit: int = 20) -> list[dict]:
        """获取工作流历史"""
        traces = sorted(
            self._traces.values(),
            key=lambda t: t.started_at,
            reverse=True,
        )
        return [t.model_dump() for t in traces[:limit]]

    # ==================== 质量指标 ====================

    def track_quality_check(
        self,
        gate_type: str,
        result: str,  # pass, fail, review
        score: float,
        issues: list[dict] | None = None,
    ) -> None:
        """追踪质量检查"""
        self._quality_metrics.total_checks += 1

        if result == "pass":
            self._quality_metrics.passed_checks += 1
        elif result == "fail":
            self._quality_metrics.failed_checks += 1
        else:
            self._quality_metrics.review_checks += 1

        # 更新通过率和平均分
        total = self._quality_metrics.total_checks
        self._quality_metrics.pass_rate = self._quality_metrics.passed_checks / total
        self._quality_metrics.avg_score = (
            (self._quality_metrics.avg_score * (total - 1) + score) / total
        )

        # 按门控类型统计
        if gate_type not in self._quality_metrics.by_gate_type:
            self._quality_metrics.by_gate_type[gate_type] = {
                "total": 0,
                "passed": 0,
                "failed": 0,
                "avg_score": 0.0,
            }

        gate_stats = self._quality_metrics.by_gate_type[gate_type]
        gate_stats["total"] += 1
        if result == "pass":
            gate_stats["passed"] += 1
        elif result == "fail":
            gate_stats["failed"] += 1
        gate_stats["avg_score"] = (
            (gate_stats["avg_score"] * (gate_stats["total"] - 1) + score)
            / gate_stats["total"]
        )

        # 记录问题
        if issues:
            for issue in issues:
                self._quality_metrics.recent_issues.append({
                    "gate_type": gate_type,
                    "issue": issue,
                    "timestamp": datetime.now().isoformat(),
                })
            # 只保留最近 50 条
            if len(self._quality_metrics.recent_issues) > 50:
                self._quality_metrics.recent_issues = (
                    self._quality_metrics.recent_issues[-50:]
                )

        event_type = {
            "pass": EventType.QUALITY_GATE_PASS,
            "fail": EventType.QUALITY_GATE_FAIL,
            "review": EventType.QUALITY_GATE_CHECK,
        }.get(result, EventType.QUALITY_GATE_CHECK)

        self.log(
            event_type,
            f"质量门控 {gate_type}: {result} (分数: {score:.2f})",
            source="quality_gate",
            level=LogLevel.WARNING if result == "fail" else LogLevel.INFO,
            data={
                "gate_type": gate_type,
                "result": result,
                "score": score,
                "issues": issues,
            },
        )

    def get_quality_metrics(self) -> dict:
        """获取质量指标"""
        return self._quality_metrics.model_dump()

    # ==================== 系统指标 ====================

    def get_system_metrics(self) -> dict:
        """获取系统指标"""
        # 更新运行时间
        self._system_metrics.uptime_seconds = (
            datetime.now() - self._started_at
        ).total_seconds()

        return self._system_metrics.model_dump()

    def update_system_metrics(self, **kwargs) -> None:
        """更新系统指标"""
        for key, value in kwargs.items():
            if hasattr(self._system_metrics, key):
                setattr(self._system_metrics, key, value)

    # ==================== 仪表盘数据 ====================

    def get_dashboard_data(self) -> dict:
        """获取仪表盘综合数据"""
        return {
            "system": self.get_system_metrics(),
            "quality": self.get_quality_metrics(),
            "agents": self.get_agent_metrics(),
            "active_workflows": self.get_active_workflows(),
            "recent_logs": [l.model_dump() for l in self.get_logs(limit=20)],
            "timestamp": datetime.now().isoformat(),
        }

    # ==================== WebSocket 订阅 ====================

    def subscribe(self, callback: Callable) -> None:
        """订阅实时更新"""
        self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable) -> None:
        """取消订阅"""
        if callback in self._subscribers:
            self._subscribers.remove(callback)

    def _notify_subscribers(self, event: dict) -> None:
        """通知订阅者"""
        event["timestamp"] = datetime.now().isoformat()

        for callback in self._subscribers:
            try:
                if asyncio.iscoroutinefunction(callback):
                    asyncio.create_task(callback(event))
                else:
                    callback(event)
            except Exception:
                pass  # 忽略订阅者错误


# 全局服务实例
_observability_service: Optional[ObservabilityService] = None


def get_observability_service() -> ObservabilityService:
    """获取全局可观测性服务"""
    global _observability_service
    if _observability_service is None:
        _observability_service = ObservabilityService()
    return _observability_service
