"""Observability Service - Agent日志追踪、工作流可视化、质量指标

v2.0 增强：
- OpenTelemetry 分布式追踪集成
- Prometheus 指标导出
- 追踪与指标自动关联
"""
import asyncio
import json
from collections import deque
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Optional
from pydantic import BaseModel, Field

# 导入追踪服务（可选依赖）
try:
    from src.services.tracing import (
        get_tracing_service,
        get_metrics_collector,
        TracingService,
        MetricsCollector,
    )
    TRACING_AVAILABLE = True
except ImportError:
    TRACING_AVAILABLE = False
    get_tracing_service = None
    get_metrics_collector = None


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
    # 前端期望的字段
    avg_analysis_confidence: float = 0.85
    json_parse_success_rate: float = 0.95
    avg_generation_latency_ms: float = 1500.0
    papers_analyzed_today: int = 0
    reports_generated_today: int = 0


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
    # 前端期望的字段
    memory_usage_mb: float = 0.0
    cpu_percent: float = 0.0
    request_rate: float = 0.0
    error_rate: float = 0.0


class ObservabilityService:
    """可观测性服务

    v2.0 增强：
    - 集成 OpenTelemetry 分布式追踪
    - 集成 Prometheus 指标导出
    - 提供 /metrics 端点支持
    """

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

        # v2.0: OpenTelemetry 追踪服务
        self._tracing: Optional[TracingService] = None
        self._metrics: Optional[MetricsCollector] = None
        if TRACING_AVAILABLE:
            self._tracing = get_tracing_service()
            self._metrics = get_metrics_collector()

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

            # v2.0: 记录 Prometheus 指标
            if self._metrics:
                self._metrics.record_task_duration(
                    agent_role=metrics.role,
                    task_type=task_name,
                    duration_seconds=duration_ms / 1000,
                    success=success,
                )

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

        # v2.0: 记录 Prometheus 指标
        if self._metrics:
            self._metrics.record_workflow_duration(
                workflow_name=trace.workflow_name,
                duration_seconds=trace.duration_ms / 1000,
                success=success,
            )
            self._metrics.set_active_workflows(len(self._active_traces))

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

        # v2.0: 记录 Prometheus 指标
        if self._metrics:
            self._metrics.record_quality_check(
                gate_type=gate_type,
                result=result,
                score=score,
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

    # ==================== v2.0: Prometheus 指标端点 ====================

    def get_prometheus_metrics(self) -> bytes:
        """获取 Prometheus 格式的指标

        用于 /metrics 端点，支持 Prometheus 抓取。
        """
        if self._metrics:
            return self._metrics.get_metrics()
        return b"# Prometheus metrics not available\n"

    def get_prometheus_content_type(self) -> str:
        """获取 Prometheus 指标的 Content-Type"""
        if self._metrics:
            return self._metrics.get_content_type()
        return "text/plain"

    # ==================== v2.0: OpenTelemetry 追踪 ====================

    def create_agent_span(
        self,
        agent_id: str,
        agent_role: str,
        task_name: str,
    ):
        """创建 Agent 执行 Span

        使用示例：
            with observability.create_agent_span("analyst_001", "analyst", "analyze"):
                # 执行任务
                result = await agent.process_task(task)
        """
        if self._tracing:
            return self._tracing.agent_span(agent_id, agent_role, task_name)
        # 返回空上下文管理器
        from contextlib import nullcontext
        return nullcontext()

    def create_workflow_span(
        self,
        workflow_id: str,
        workflow_name: str,
    ):
        """创建工作流 Span"""
        if self._tracing:
            return self._tracing.workflow_span(workflow_id, workflow_name)
        from contextlib import nullcontext
        return nullcontext()

    @property
    def tracing_available(self) -> bool:
        """检查 OpenTelemetry 追踪是否可用"""
        return self._tracing is not None and self._tracing.is_available

    @property
    def metrics_available(self) -> bool:
        """检查 Prometheus 指标是否可用"""
        return self._metrics is not None and self._metrics.is_available

    # ==================== v2.0: 诊断包导出 ====================

    def export_diagnostic_package(
        self,
        output_path: str | None = None,
        include_days: int = 3,
    ) -> str:
        """导出诊断包

        生成一个 ZIP 文件，包含脱敏后的：
        - 系统指标
        - Agent 指标
        - 质量指标
        - 最近日志（脱敏）
        - 工作流摘要

        Args:
            output_path: 输出路径，不指定则使用默认路径
            include_days: 包含的天数（默认3天）

        Returns:
            生成的 ZIP 文件路径

        注意：
        - 不包含 PDF/上传文件/API Key/完整对话
        - 日志内容经过脱敏处理
        """
        import zipfile
        import re
        from pathlib import Path
        from datetime import timedelta

        # 确定输出路径
        if output_path is None:
            from src.config import get_settings
            settings = get_settings()
            output_dir = settings.data_dir / "diagnostics"
            output_dir.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = str(output_dir / f"diagnostic_{timestamp}.zip")

        # 计算时间范围
        cutoff_time = (datetime.now() - timedelta(days=include_days)).isoformat()

        # 脱敏函数
        def sanitize(text: str) -> str:
            """脱敏处理"""
            # 移除 API Key 模式
            text = re.sub(r'sk-[a-zA-Z0-9]{20,}', '[REDACTED_API_KEY]', text)
            text = re.sub(r'api[_-]?key\s*[:=]\s*["\'][^"\']+["\']', 'api_key=[REDACTED]', text, flags=re.IGNORECASE)
            # 移除文件路径中的用户名
            text = re.sub(r'(C:\\Users\\|/home/|/Users/)[^/\\]+', r'\1[USER]', text)
            # 移除可能的密码
            text = re.sub(r'password\s*[:=]\s*["\'][^"\']+["\']', 'password=[REDACTED]', text, flags=re.IGNORECASE)
            return text

        # 收集数据
        package_data = {
            "generated_at": datetime.now().isoformat(),
            "include_days": include_days,
            "system_metrics": self.get_system_metrics(),
            "quality_metrics": self.get_quality_metrics(),
            "agent_metrics": {},
            "logs_summary": [],
            "workflow_summary": [],
        }

        # Agent 指标（脱敏）
        for agent_id, metrics in self._agent_metrics.items():
            sanitized_id = re.sub(r'[a-f0-9]{8,}', '[ID]', agent_id)
            package_data["agent_metrics"][sanitized_id] = {
                "role": metrics.role,
                "total_tasks": metrics.total_tasks,
                "completed_tasks": metrics.completed_tasks,
                "failed_tasks": metrics.failed_tasks,
                "success_rate": metrics.success_rate,
                "avg_task_duration_ms": metrics.avg_task_duration_ms,
            }

        # 日志摘要（脱敏）
        logs = self.get_logs(limit=500, since=cutoff_time)
        for log in logs[:100]:  # 最多100条
            package_data["logs_summary"].append({
                "timestamp": log.timestamp,
                "level": log.level.value,
                "event_type": log.event_type.value,
                "source": re.sub(r'[a-f0-9]{8,}', '[ID]', log.source),
                "message": sanitize(log.message)[:200],  # 截断长消息
            })

        # 工作流摘要（脱敏）
        for trace_id, trace in list(self._traces.items())[-20:]:  # 最近20个
            package_data["workflow_summary"].append({
                "workflow_name": trace.workflow_name,
                "status": trace.status,
                "started_at": trace.started_at,
                "completed_at": trace.completed_at,
                "duration_ms": trace.duration_ms,
                "step_count": len(trace.steps),
                "error_count": len(trace.errors),
            })

        # 创建 ZIP 文件
        with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            # 主诊断数据
            zf.writestr(
                "diagnostic_data.json",
                json.dumps(package_data, indent=2, ensure_ascii=False),
            )

            # README
            readme_content = f"""# PaperAgent Diagnostic Package

Generated: {package_data['generated_at']}
Period: Last {include_days} days

## Contents
- diagnostic_data.json: System metrics, agent metrics, quality metrics, logs summary, workflow summary

## Privacy Notice
This package has been sanitized:
- API keys have been redacted
- User paths have been anonymized
- No PDF files or uploaded documents are included
- No complete conversation content is included

## Usage
Review the JSON file for system health information.
Share with support if needed for troubleshooting.
"""
            zf.writestr("README.md", readme_content)

        return output_path

    def get_stage_metrics(self) -> dict:
        """获取各阶段指标

        返回：crawl/parse/index/retrieve/generate/tool_call 各阶段的指标
        """
        # 从日志统计各阶段指标
        stage_metrics = {
            "crawl": {"count": 0, "success": 0, "failed": 0, "avg_duration_ms": 0},
            "parse": {"count": 0, "success": 0, "failed": 0, "avg_duration_ms": 0},
            "index": {"count": 0, "success": 0, "failed": 0, "avg_duration_ms": 0},
            "retrieve": {"count": 0, "success": 0, "failed": 0, "avg_duration_ms": 0},
            "generate": {"count": 0, "success": 0, "failed": 0, "avg_duration_ms": 0},
            "tool_call": {"count": 0, "success": 0, "failed": 0, "avg_duration_ms": 0},
        }

        # 映射事件类型到阶段
        event_stage_map = {
            EventType.TASK_COMPLETED: None,  # 需要检查 source
            EventType.TASK_FAILED: None,
            EventType.WORKFLOW_STEP_COMPLETED: None,
            EventType.WORKFLOW_STEP_FAILED: None,
        }

        durations = {stage: [] for stage in stage_metrics}

        for log in self._logs:
            # 从 source 或 data 中识别阶段
            stage = None
            if "crawl" in log.source.lower() or "crawler" in log.source.lower():
                stage = "crawl"
            elif "parse" in log.source.lower() or "parser" in log.source.lower():
                stage = "parse"
            elif "index" in log.source.lower() or "embed" in log.source.lower():
                stage = "index"
            elif "retriev" in log.source.lower() or "rag" in log.source.lower():
                stage = "retrieve"
            elif "generat" in log.source.lower() or "llm" in log.source.lower():
                stage = "generate"
            elif "tool" in log.source.lower():
                stage = "tool_call"

            if stage:
                stage_metrics[stage]["count"] += 1
                if log.event_type in (EventType.TASK_COMPLETED, EventType.WORKFLOW_STEP_COMPLETED):
                    stage_metrics[stage]["success"] += 1
                elif log.event_type in (EventType.TASK_FAILED, EventType.WORKFLOW_STEP_FAILED):
                    stage_metrics[stage]["failed"] += 1

                if log.duration_ms:
                    durations[stage].append(log.duration_ms)

        # 计算平均时长
        for stage, times in durations.items():
            if times:
                stage_metrics[stage]["avg_duration_ms"] = sum(times) / len(times)

        return stage_metrics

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
