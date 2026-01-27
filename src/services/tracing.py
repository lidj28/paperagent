"""OpenTelemetry Tracing Service - 分布式追踪集成

提供：
1. OpenTelemetry Tracer 初始化和配置
2. Agent/Task/Workflow Span 管理
3. Prometheus 指标导出
4. 与现有 ObservabilityService 集成
"""
import asyncio
import logging
import os
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from functools import wraps
from typing import Any, Callable, Optional, TypeVar

logger = logging.getLogger(__name__)

# 尝试导入 OpenTelemetry（可选依赖）
try:
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
    from opentelemetry.sdk.resources import Resource, SERVICE_NAME
    from opentelemetry.trace import SpanKind, Status, StatusCode
    from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

    OTEL_AVAILABLE = True
except ImportError:
    OTEL_AVAILABLE = False
    trace = None
    TracerProvider = None
    logger.info("OpenTelemetry not installed. Install with: pip install paperagent[observability]")

# 尝试导入 Prometheus（可选依赖）
try:
    from prometheus_client import Counter, Histogram, Gauge, Info, generate_latest, CONTENT_TYPE_LATEST

    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False
    logger.info("Prometheus client not installed. Install with: pip install paperagent[observability]")


# ==================== Prometheus Metrics ====================

if PROMETHEUS_AVAILABLE:
    # Agent 指标
    AGENT_TASK_DURATION = Histogram(
        "agent_task_duration_seconds",
        "Task execution duration by agent role and task type",
        ["agent_role", "task_type"],
        buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0],
    )

    AGENT_TASK_TOTAL = Counter(
        "agent_task_total",
        "Total number of tasks processed by agent",
        ["agent_role", "task_type", "status"],
    )

    AGENT_ACTIVE = Gauge(
        "agent_active_count",
        "Number of active agents by role",
        ["agent_role"],
    )

    # 工作流指标
    WORKFLOW_DURATION = Histogram(
        "workflow_duration_seconds",
        "Workflow execution duration",
        ["workflow_name", "status"],
        buckets=[1.0, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0, 600.0],
    )

    WORKFLOW_STEP_DURATION = Histogram(
        "workflow_step_duration_seconds",
        "Workflow step duration",
        ["workflow_name", "step_name"],
        buckets=[0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0],
    )

    WORKFLOW_ACTIVE = Gauge(
        "workflow_active_count",
        "Number of active workflows",
    )

    # 质量门控指标
    QUALITY_GATE_CHECKS = Counter(
        "quality_gate_checks_total",
        "Total quality gate checks",
        ["gate_type", "result"],
    )

    QUALITY_GATE_SCORE = Histogram(
        "quality_gate_score",
        "Quality gate scores distribution",
        ["gate_type"],
        buckets=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
    )

    # 论文处理指标
    PAPERS_PROCESSED = Counter(
        "papers_processed_total",
        "Total papers processed",
        ["source", "status"],
    )

    ANALYSIS_CONFIDENCE = Histogram(
        "analysis_confidence_score",
        "Analysis confidence score distribution",
        buckets=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
    )

    # 熔断器指标
    CIRCUIT_BREAKER_STATE = Gauge(
        "circuit_breaker_state",
        "Circuit breaker state (0=closed, 1=open, 2=half-open)",
        ["service"],
    )

    # 缓存指标
    CACHE_HIT_RATE = Gauge(
        "cache_hit_rate",
        "Cache hit rate",
        ["cache_type"],
    )

    # 系统信息
    SYSTEM_INFO = Info(
        "paperagent_system",
        "PaperAgent system information",
    )


# ==================== OpenTelemetry Tracer ====================

class TracingService:
    """分布式追踪服务"""

    def __init__(
        self,
        service_name: str = "paperagent",
        enable_console_export: bool = False,
        otlp_endpoint: Optional[str] = None,
    ):
        self.service_name = service_name
        self._tracer: Optional[Any] = None
        self._provider: Optional[Any] = None
        self._initialized = False

        if OTEL_AVAILABLE:
            self._initialize_tracer(enable_console_export, otlp_endpoint)

    def _initialize_tracer(
        self,
        enable_console_export: bool,
        otlp_endpoint: Optional[str],
    ) -> None:
        """初始化 OpenTelemetry Tracer"""
        if not OTEL_AVAILABLE:
            return

        # 创建资源
        resource = Resource.create({
            SERVICE_NAME: self.service_name,
            "service.version": "0.1.0",
            "deployment.environment": os.getenv("ENVIRONMENT", "development"),
        })

        # 创建 TracerProvider
        self._provider = TracerProvider(resource=resource)

        # 添加导出器
        if enable_console_export:
            console_exporter = ConsoleSpanExporter()
            self._provider.add_span_processor(BatchSpanProcessor(console_exporter))

        if otlp_endpoint:
            try:
                from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
                otlp_exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
                self._provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
            except ImportError:
                logger.warning("OTLP exporter not available")

        # 设置全局 TracerProvider
        trace.set_tracer_provider(self._provider)

        # 获取 Tracer
        self._tracer = trace.get_tracer(
            self.service_name,
            "0.1.0",
        )

        self._initialized = True
        logger.info(f"OpenTelemetry tracer initialized for {self.service_name}")

    @property
    def tracer(self):
        """获取 Tracer 实例"""
        return self._tracer

    @property
    def is_available(self) -> bool:
        """检查追踪是否可用"""
        return self._initialized and self._tracer is not None

    @contextmanager
    def span(
        self,
        name: str,
        kind: Optional[Any] = None,
        attributes: Optional[dict[str, Any]] = None,
    ):
        """创建同步 Span"""
        if not self.is_available:
            yield None
            return

        span_kind = kind or SpanKind.INTERNAL
        with self._tracer.start_as_current_span(
            name,
            kind=span_kind,
            attributes=attributes or {},
        ) as span:
            try:
                yield span
            except Exception as e:
                if span:
                    span.set_status(Status(StatusCode.ERROR, str(e)))
                    span.record_exception(e)
                raise

    @asynccontextmanager
    async def async_span(
        self,
        name: str,
        kind: Optional[Any] = None,
        attributes: Optional[dict[str, Any]] = None,
    ):
        """创建异步 Span"""
        if not self.is_available:
            yield None
            return

        span_kind = kind or SpanKind.INTERNAL
        with self._tracer.start_as_current_span(
            name,
            kind=span_kind,
            attributes=attributes or {},
        ) as span:
            try:
                yield span
            except Exception as e:
                if span:
                    span.set_status(Status(StatusCode.ERROR, str(e)))
                    span.record_exception(e)
                raise

    def agent_span(
        self,
        agent_id: str,
        agent_role: str,
        task_name: str,
    ):
        """创建 Agent 执行 Span"""
        return self.span(
            f"agent.{agent_role}.{task_name}",
            attributes={
                "agent.id": agent_id,
                "agent.role": agent_role,
                "task.name": task_name,
            },
        )

    def workflow_span(
        self,
        workflow_id: str,
        workflow_name: str,
    ):
        """创建工作流 Span"""
        return self.span(
            f"workflow.{workflow_name}",
            attributes={
                "workflow.id": workflow_id,
                "workflow.name": workflow_name,
            },
        )

    def workflow_step_span(
        self,
        workflow_id: str,
        step_id: str,
        step_name: str,
    ):
        """创建工作流步骤 Span"""
        return self.span(
            f"workflow.step.{step_name}",
            attributes={
                "workflow.id": workflow_id,
                "step.id": step_id,
                "step.name": step_name,
            },
        )

    def shutdown(self) -> None:
        """关闭追踪服务"""
        if self._provider:
            self._provider.shutdown()
            logger.info("OpenTelemetry tracer shutdown")


# ==================== Prometheus Metrics Helper ====================

class MetricsCollector:
    """Prometheus 指标收集器"""

    def __init__(self):
        self._available = PROMETHEUS_AVAILABLE

    @property
    def is_available(self) -> bool:
        return self._available

    def record_task_duration(
        self,
        agent_role: str,
        task_type: str,
        duration_seconds: float,
        success: bool,
    ) -> None:
        """记录任务执行时长"""
        if not self._available:
            return

        AGENT_TASK_DURATION.labels(
            agent_role=agent_role,
            task_type=task_type,
        ).observe(duration_seconds)

        AGENT_TASK_TOTAL.labels(
            agent_role=agent_role,
            task_type=task_type,
            status="success" if success else "failed",
        ).inc()

    def record_workflow_duration(
        self,
        workflow_name: str,
        duration_seconds: float,
        success: bool,
    ) -> None:
        """记录工作流执行时长"""
        if not self._available:
            return

        WORKFLOW_DURATION.labels(
            workflow_name=workflow_name,
            status="success" if success else "failed",
        ).observe(duration_seconds)

    def record_workflow_step_duration(
        self,
        workflow_name: str,
        step_name: str,
        duration_seconds: float,
    ) -> None:
        """记录工作流步骤时长"""
        if not self._available:
            return

        WORKFLOW_STEP_DURATION.labels(
            workflow_name=workflow_name,
            step_name=step_name,
        ).observe(duration_seconds)

    def set_active_workflows(self, count: int) -> None:
        """设置活跃工作流数"""
        if not self._available:
            return
        WORKFLOW_ACTIVE.set(count)

    def set_active_agents(self, role: str, count: int) -> None:
        """设置活跃 Agent 数"""
        if not self._available:
            return
        AGENT_ACTIVE.labels(agent_role=role).set(count)

    def record_quality_check(
        self,
        gate_type: str,
        result: str,
        score: float,
    ) -> None:
        """记录质量检查"""
        if not self._available:
            return

        QUALITY_GATE_CHECKS.labels(
            gate_type=gate_type,
            result=result,
        ).inc()

        QUALITY_GATE_SCORE.labels(gate_type=gate_type).observe(score)

    def record_paper_processed(
        self,
        source: str,
        success: bool,
    ) -> None:
        """记录论文处理"""
        if not self._available:
            return

        PAPERS_PROCESSED.labels(
            source=source,
            status="success" if success else "failed",
        ).inc()

    def record_analysis_confidence(self, confidence: float) -> None:
        """记录分析置信度"""
        if not self._available:
            return
        ANALYSIS_CONFIDENCE.observe(confidence)

    def set_circuit_breaker_state(self, service: str, state: int) -> None:
        """设置熔断器状态 (0=closed, 1=open, 2=half-open)"""
        if not self._available:
            return
        CIRCUIT_BREAKER_STATE.labels(service=service).set(state)

    def set_cache_hit_rate(self, cache_type: str, rate: float) -> None:
        """设置缓存命中率"""
        if not self._available:
            return
        CACHE_HIT_RATE.labels(cache_type=cache_type).set(rate)

    def set_system_info(self, info: dict[str, str]) -> None:
        """设置系统信息"""
        if not self._available:
            return
        SYSTEM_INFO.info(info)

    def get_metrics(self) -> bytes:
        """获取 Prometheus 格式的指标"""
        if not self._available:
            return b"# Prometheus metrics not available\n"
        return generate_latest()

    def get_content_type(self) -> str:
        """获取 Prometheus 指标的 Content-Type"""
        if not self._available:
            return "text/plain"
        return CONTENT_TYPE_LATEST


# ==================== Decorators ====================

T = TypeVar("T")


def traced(
    name: Optional[str] = None,
    attributes: Optional[dict[str, Any]] = None,
):
    """追踪装饰器（同步函数）"""
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        span_name = name or f"{func.__module__}.{func.__name__}"

        @wraps(func)
        def wrapper(*args, **kwargs) -> T:
            tracing = get_tracing_service()
            with tracing.span(span_name, attributes=attributes):
                return func(*args, **kwargs)
        return wrapper
    return decorator


def async_traced(
    name: Optional[str] = None,
    attributes: Optional[dict[str, Any]] = None,
):
    """追踪装饰器（异步函数）"""
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        span_name = name or f"{func.__module__}.{func.__name__}"

        @wraps(func)
        async def wrapper(*args, **kwargs) -> T:
            tracing = get_tracing_service()
            async with tracing.async_span(span_name, attributes=attributes):
                return await func(*args, **kwargs)
        return wrapper
    return decorator


def timed(
    agent_role: str,
    task_type: str,
):
    """计时装饰器（记录 Prometheus 指标）"""
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        async def wrapper(*args, **kwargs) -> T:
            start_time = datetime.now()
            success = True
            try:
                result = await func(*args, **kwargs)
                return result
            except Exception:
                success = False
                raise
            finally:
                duration = (datetime.now() - start_time).total_seconds()
                metrics = get_metrics_collector()
                metrics.record_task_duration(
                    agent_role=agent_role,
                    task_type=task_type,
                    duration_seconds=duration,
                    success=success,
                )
        return wrapper
    return decorator


# ==================== Global Instances ====================

_tracing_service: Optional[TracingService] = None
_metrics_collector: Optional[MetricsCollector] = None


def get_tracing_service() -> TracingService:
    """获取全局追踪服务"""
    global _tracing_service
    if _tracing_service is None:
        _tracing_service = TracingService(
            service_name="paperagent",
            enable_console_export=os.getenv("OTEL_CONSOLE_EXPORT", "").lower() == "true",
            otlp_endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"),
        )
    return _tracing_service


def get_metrics_collector() -> MetricsCollector:
    """获取全局指标收集器"""
    global _metrics_collector
    if _metrics_collector is None:
        _metrics_collector = MetricsCollector()
    return _metrics_collector


def init_observability(
    service_name: str = "paperagent",
    enable_console_export: bool = False,
    otlp_endpoint: Optional[str] = None,
) -> tuple[TracingService, MetricsCollector]:
    """初始化可观测性服务"""
    global _tracing_service, _metrics_collector

    _tracing_service = TracingService(
        service_name=service_name,
        enable_console_export=enable_console_export,
        otlp_endpoint=otlp_endpoint,
    )

    _metrics_collector = MetricsCollector()

    # 设置系统信息
    if _metrics_collector.is_available:
        _metrics_collector.set_system_info({
            "version": "0.1.0",
            "service_name": service_name,
        })

    return _tracing_service, _metrics_collector
