"""OpenTelemetry 追踪和 Prometheus 指标测试"""
import pytest
from unittest.mock import MagicMock, patch
import asyncio

from src.services.observability import (
    ObservabilityService,
    get_observability_service,
    EventType,
    LogLevel,
)


class TestObservabilityServiceTracing:
    """ObservabilityService 追踪功能测试"""

    @pytest.fixture
    def service(self):
        """创建可观测性服务实例"""
        return ObservabilityService()

    def test_tracing_available_property(self, service):
        """测试追踪可用性属性"""
        # 在没有安装 OpenTelemetry 时应该返回 False
        # 这是预期的，因为是可选依赖
        assert isinstance(service.tracing_available, bool)

    def test_metrics_available_property(self, service):
        """测试指标可用性属性"""
        # 在没有安装 prometheus_client 时应该返回 False
        assert isinstance(service.metrics_available, bool)

    def test_get_prometheus_metrics_without_deps(self, service):
        """测试没有依赖时获取 Prometheus 指标"""
        metrics = service.get_prometheus_metrics()
        assert isinstance(metrics, bytes)

    def test_get_prometheus_content_type(self, service):
        """测试获取 Prometheus Content-Type"""
        content_type = service.get_prometheus_content_type()
        assert isinstance(content_type, str)
        assert "text/" in content_type

    def test_create_agent_span_fallback(self, service):
        """测试创建 Agent Span 的降级处理"""
        # 没有 tracing 时应返回 nullcontext
        span_ctx = service.create_agent_span("agent_001", "analyst", "analyze")
        # 应该可以作为上下文管理器使用
        with span_ctx:
            pass

    def test_create_workflow_span_fallback(self, service):
        """测试创建工作流 Span 的降级处理"""
        span_ctx = service.create_workflow_span("workflow_001", "paper_analysis")
        with span_ctx:
            pass


class TestObservabilityServiceMetrics:
    """ObservabilityService 指标记录测试"""

    @pytest.fixture
    def service(self):
        return ObservabilityService()

    def test_track_task_complete_with_metrics(self, service):
        """测试任务完成时记录指标"""
        # 先注册 Agent
        service.track_agent_start("agent_001", "analyst")

        # 追踪任务完成
        service.track_task_complete(
            agent_id="agent_001",
            task_id="task_001",
            task_name="analyze",
            duration_ms=1500,
            success=True,
        )

        # 验证内部指标更新
        metrics = service.get_agent_metrics("agent_001")
        assert metrics["completed_tasks"] == 1
        assert metrics["success_rate"] == 1.0
        assert metrics["avg_task_duration_ms"] == 1500

    def test_track_quality_check_with_metrics(self, service):
        """测试质量检查时记录指标"""
        service.track_quality_check(
            gate_type="analysis",
            result="pass",
            score=0.85,
            issues=None,
        )

        quality = service.get_quality_metrics()
        assert quality["total_checks"] == 1
        assert quality["passed_checks"] == 1
        assert quality["pass_rate"] == 1.0
        assert quality["avg_score"] == 0.85

    def test_track_workflow_complete_with_metrics(self, service):
        """测试工作流完成时记录指标"""
        # 启动工作流
        service.start_workflow_trace(
            execution_id="exec_001",
            workflow_id="wf_001",
            workflow_name="paper_analysis",
            inputs={"paper_id": "arxiv:2401.00001"},
        )

        # 完成工作流
        service.complete_workflow_trace(
            execution_id="exec_001",
            success=True,
            outputs={"status": "done"},
        )

        # 验证系统指标更新
        system = service.get_system_metrics()
        assert system["total_workflows"] == 1
        assert system["completed_workflows"] == 1
        assert system["active_workflows"] == 0


class TestTracingService:
    """TracingService 单元测试（模拟 OpenTelemetry）"""

    def test_tracing_service_import(self):
        """测试追踪服务导入"""
        try:
            from src.services.tracing import (
                TracingService,
                MetricsCollector,
                get_tracing_service,
                get_metrics_collector,
                traced,
                async_traced,
                timed,
            )
            # 导入成功
            assert TracingService is not None
            assert MetricsCollector is not None
        except ImportError:
            pytest.skip("Tracing service not available")

    def test_get_tracing_service_singleton(self):
        """测试追踪服务单例"""
        from src.services.tracing import get_tracing_service

        svc1 = get_tracing_service()
        svc2 = get_tracing_service()
        assert svc1 is svc2

    def test_get_metrics_collector_singleton(self):
        """测试指标收集器单例"""
        from src.services.tracing import get_metrics_collector

        mc1 = get_metrics_collector()
        mc2 = get_metrics_collector()
        assert mc1 is mc2

    def test_tracing_service_is_available(self):
        """测试追踪服务可用性检查"""
        from src.services.tracing import TracingService

        svc = TracingService(service_name="test")
        # is_available 取决于 OpenTelemetry 是否安装
        assert isinstance(svc.is_available, bool)

    def test_metrics_collector_is_available(self):
        """测试指标收集器可用性检查"""
        from src.services.tracing import MetricsCollector

        mc = MetricsCollector()
        assert isinstance(mc.is_available, bool)


class TestMetricsCollectorMethods:
    """MetricsCollector 方法测试"""

    @pytest.fixture
    def collector(self):
        from src.services.tracing import MetricsCollector
        return MetricsCollector()

    def test_record_task_duration(self, collector):
        """测试记录任务时长"""
        # 即使 Prometheus 不可用也不应抛出异常
        collector.record_task_duration(
            agent_role="analyst",
            task_type="analyze",
            duration_seconds=1.5,
            success=True,
        )

    def test_record_workflow_duration(self, collector):
        """测试记录工作流时长"""
        collector.record_workflow_duration(
            workflow_name="paper_analysis",
            duration_seconds=30.0,
            success=True,
        )

    def test_record_quality_check(self, collector):
        """测试记录质量检查"""
        collector.record_quality_check(
            gate_type="analysis",
            result="pass",
            score=0.85,
        )

    def test_record_paper_processed(self, collector):
        """测试记录论文处理"""
        collector.record_paper_processed(
            source="arxiv",
            success=True,
        )

    def test_record_analysis_confidence(self, collector):
        """测试记录分析置信度"""
        collector.record_analysis_confidence(0.87)

    def test_set_circuit_breaker_state(self, collector):
        """测试设置熔断器状态"""
        collector.set_circuit_breaker_state("llm", 0)  # closed
        collector.set_circuit_breaker_state("llm", 1)  # open

    def test_set_cache_hit_rate(self, collector):
        """测试设置缓存命中率"""
        collector.set_cache_hit_rate("paper", 0.85)

    def test_get_metrics(self, collector):
        """测试获取指标"""
        metrics = collector.get_metrics()
        assert isinstance(metrics, bytes)

    def test_get_content_type(self, collector):
        """测试获取 Content-Type"""
        content_type = collector.get_content_type()
        assert isinstance(content_type, str)


class TestTracingDecorators:
    """追踪装饰器测试"""

    def test_traced_decorator(self):
        """测试同步追踪装饰器"""
        from src.services.tracing import traced

        @traced(name="test_function")
        def my_func(x):
            return x * 2

        result = my_func(5)
        assert result == 10

    @pytest.mark.asyncio
    async def test_async_traced_decorator(self):
        """测试异步追踪装饰器"""
        from src.services.tracing import async_traced

        @async_traced(name="test_async_function")
        async def my_async_func(x):
            await asyncio.sleep(0.01)
            return x * 2

        result = await my_async_func(5)
        assert result == 10

    @pytest.mark.asyncio
    async def test_timed_decorator(self):
        """测试计时装饰器"""
        from src.services.tracing import timed

        @timed(agent_role="analyst", task_type="analyze")
        async def my_task():
            await asyncio.sleep(0.01)
            return "done"

        result = await my_task()
        assert result == "done"

    @pytest.mark.asyncio
    async def test_timed_decorator_with_exception(self):
        """测试计时装饰器异常处理"""
        from src.services.tracing import timed

        @timed(agent_role="analyst", task_type="analyze")
        async def failing_task():
            raise ValueError("Test error")

        with pytest.raises(ValueError):
            await failing_task()


class TestTracingServiceSpans:
    """TracingService Span 创建测试"""

    @pytest.fixture
    def tracing(self):
        from src.services.tracing import TracingService
        return TracingService(service_name="test")

    def test_span_context_manager(self, tracing):
        """测试 Span 上下文管理器"""
        with tracing.span("test_span", attributes={"key": "value"}):
            pass

    def test_agent_span(self, tracing):
        """测试 Agent Span"""
        with tracing.agent_span("agent_001", "analyst", "analyze"):
            pass

    def test_workflow_span(self, tracing):
        """测试工作流 Span"""
        with tracing.workflow_span("wf_001", "paper_analysis"):
            pass

    def test_workflow_step_span(self, tracing):
        """测试工作流步骤 Span"""
        with tracing.workflow_step_span("wf_001", "step_001", "read"):
            pass

    @pytest.mark.asyncio
    async def test_async_span(self, tracing):
        """测试异步 Span"""
        async with tracing.async_span("async_test"):
            await asyncio.sleep(0.01)


class TestGlobalObservabilityService:
    """全局可观测性服务测试"""

    def test_get_observability_service_singleton(self):
        """测试全局服务单例"""
        svc1 = get_observability_service()
        svc2 = get_observability_service()
        assert svc1 is svc2

    def test_dashboard_data_includes_all_sections(self):
        """测试仪表盘数据包含所有部分"""
        svc = get_observability_service()
        data = svc.get_dashboard_data()

        assert "system" in data
        assert "quality" in data
        assert "agents" in data
        assert "active_workflows" in data
        assert "recent_logs" in data
        assert "timestamp" in data
