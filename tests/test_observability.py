"""Tests for Observability Service"""
import pytest
from datetime import datetime
from unittest.mock import MagicMock, AsyncMock

from src.services.observability import (
    ObservabilityService,
    LogLevel,
    EventType,
    LogEntry,
    WorkflowTrace,
    AgentMetrics,
    QualityMetrics,
    get_observability_service,
)


class TestLogEntry:
    """Test LogEntry model"""

    def test_log_entry_creation(self):
        """Test creating a log entry"""
        entry = LogEntry(
            event_type=EventType.TASK_STARTED,
            source="test_agent",
            message="Test message",
        )

        assert entry.event_type == EventType.TASK_STARTED
        assert entry.source == "test_agent"
        assert entry.message == "Test message"
        assert entry.level == LogLevel.INFO
        assert entry.id is not None
        assert entry.timestamp is not None

    def test_log_entry_with_data(self):
        """Test log entry with additional data"""
        entry = LogEntry(
            event_type=EventType.AGENT_ERROR,
            source="test_agent",
            message="Error occurred",
            level=LogLevel.ERROR,
            data={"error_code": 500, "details": "Connection failed"},
            duration_ms=150.5,
        )

        assert entry.level == LogLevel.ERROR
        assert entry.data["error_code"] == 500
        assert entry.duration_ms == 150.5


class TestWorkflowTrace:
    """Test WorkflowTrace model"""

    def test_workflow_trace_creation(self):
        """Test creating a workflow trace"""
        trace = WorkflowTrace(
            id="exec_001",
            workflow_id="paper_analysis",
            workflow_name="Paper Analysis",
        )

        assert trace.id == "exec_001"
        assert trace.workflow_id == "paper_analysis"
        assert trace.status == "running"
        assert trace.steps == []
        assert trace.errors == []


class TestAgentMetrics:
    """Test AgentMetrics model"""

    def test_agent_metrics_defaults(self):
        """Test agent metrics default values"""
        metrics = AgentMetrics(agent_id="test_agent", role="analyst")

        assert metrics.total_tasks == 0
        assert metrics.completed_tasks == 0
        assert metrics.success_rate == 1.0
        assert metrics.current_state == "idle"


class TestObservabilityService:
    """Test ObservabilityService"""

    @pytest.fixture
    def obs_service(self):
        """Create observability service"""
        return ObservabilityService(max_logs=100, max_traces=50)

    def test_log_entry(self, obs_service):
        """Test logging entries"""
        entry = obs_service.log(
            EventType.SYSTEM_INFO,
            "System started",
            source="system",
        )

        assert entry.event_type == EventType.SYSTEM_INFO
        logs = obs_service.get_logs(limit=10)
        assert len(logs) == 1
        assert logs[0].message == "System started"

    def test_log_filtering_by_level(self, obs_service):
        """Test filtering logs by level"""
        obs_service.log(EventType.SYSTEM_INFO, "Info message", level=LogLevel.INFO)
        obs_service.log(EventType.SYSTEM_ERROR, "Error message", level=LogLevel.ERROR)
        obs_service.log(EventType.SYSTEM_WARNING, "Warning message", level=LogLevel.WARNING)

        error_logs = obs_service.get_logs(level=LogLevel.ERROR)
        assert len(error_logs) == 1
        assert error_logs[0].level == LogLevel.ERROR

    def test_log_filtering_by_event_type(self, obs_service):
        """Test filtering logs by event type"""
        obs_service.log(EventType.TASK_STARTED, "Task 1 started")
        obs_service.log(EventType.TASK_COMPLETED, "Task 1 completed")
        obs_service.log(EventType.TASK_STARTED, "Task 2 started")

        started_logs = obs_service.get_logs(event_type=EventType.TASK_STARTED)
        assert len(started_logs) == 2

    def test_log_filtering_by_source(self, obs_service):
        """Test filtering logs by source"""
        obs_service.log(EventType.TASK_STARTED, "Task started", source="agent_a")
        obs_service.log(EventType.TASK_STARTED, "Task started", source="agent_b")
        obs_service.log(EventType.TASK_STARTED, "Task started", source="agent_a")

        agent_a_logs = obs_service.get_logs(source="agent_a")
        assert len(agent_a_logs) == 2

    def test_log_max_limit(self, obs_service):
        """Test log max limit"""
        for i in range(150):
            obs_service.log(EventType.SYSTEM_INFO, f"Message {i}")

        # Should only keep max_logs (100)
        logs = obs_service.get_logs(limit=200)
        assert len(logs) == 100


class TestAgentTracking:
    """Test agent tracking functionality"""

    @pytest.fixture
    def obs_service(self):
        return ObservabilityService()

    def test_track_agent_start(self, obs_service):
        """Test tracking agent start"""
        obs_service.track_agent_start("test_agent", "analyst")

        metrics = obs_service.get_agent_metrics("test_agent")
        assert metrics["agent_id"] == "test_agent"
        assert metrics["role"] == "analyst"

    def test_track_agent_state_change(self, obs_service):
        """Test tracking agent state change"""
        obs_service.track_agent_start("test_agent", "analyst")
        obs_service.track_agent_state_change("test_agent", "idle", "working")

        metrics = obs_service.get_agent_metrics("test_agent")
        assert metrics["current_state"] == "working"
        assert metrics["last_active"] is not None

    def test_track_task_complete_success(self, obs_service):
        """Test tracking successful task completion"""
        obs_service.track_agent_start("test_agent", "analyst")
        obs_service.track_task_start("test_agent", "task_001", "analyze")
        obs_service.track_task_complete("test_agent", "task_001", "analyze", 500.0, success=True)

        metrics = obs_service.get_agent_metrics("test_agent")
        assert metrics["total_tasks"] == 1
        assert metrics["completed_tasks"] == 1
        assert metrics["failed_tasks"] == 0
        assert metrics["success_rate"] == 1.0

    def test_track_task_complete_failure(self, obs_service):
        """Test tracking failed task"""
        obs_service.track_agent_start("test_agent", "analyst")
        obs_service.track_task_start("test_agent", "task_001", "analyze")
        obs_service.track_task_complete(
            "test_agent", "task_001", "analyze", 500.0,
            success=False, error="Connection timeout"
        )

        metrics = obs_service.get_agent_metrics("test_agent")
        assert metrics["failed_tasks"] == 1
        assert metrics["success_rate"] == 0.0

    def test_get_all_agent_metrics(self, obs_service):
        """Test getting all agent metrics"""
        obs_service.track_agent_start("agent_1", "analyst")
        obs_service.track_agent_start("agent_2", "critic")

        all_metrics = obs_service.get_agent_metrics()
        assert len(all_metrics) == 2


class TestWorkflowTracking:
    """Test workflow tracking functionality"""

    @pytest.fixture
    def obs_service(self):
        return ObservabilityService()

    def test_start_workflow_trace(self, obs_service):
        """Test starting workflow trace"""
        trace = obs_service.start_workflow_trace(
            "exec_001",
            "paper_analysis",
            "Paper Analysis",
            inputs={"paper_id": "123"},
        )

        assert trace.id == "exec_001"
        assert trace.status == "running"
        assert obs_service.get_workflow_trace("exec_001") is not None

    def test_track_workflow_step(self, obs_service):
        """Test tracking workflow steps"""
        obs_service.start_workflow_trace("exec_001", "test_workflow", "Test")
        obs_service.track_workflow_step("exec_001", "step_1", "Read", "started")
        obs_service.track_workflow_step(
            "exec_001", "step_1", "Read", "completed",
            result={"summary": "Done"}, duration_ms=100.0
        )

        trace = obs_service.get_workflow_trace("exec_001")
        assert len(trace["steps"]) == 1
        assert trace["steps"][0]["status"] == "completed"

    def test_track_workflow_step_failure(self, obs_service):
        """Test tracking failed workflow step"""
        obs_service.start_workflow_trace("exec_001", "test_workflow", "Test")
        obs_service.track_workflow_step(
            "exec_001", "step_1", "Read", "failed",
            error="File not found"
        )

        trace = obs_service.get_workflow_trace("exec_001")
        assert len(trace["errors"]) == 1
        assert "File not found" in trace["errors"][0]["error"]

    def test_complete_workflow_trace_success(self, obs_service):
        """Test completing workflow trace successfully"""
        obs_service.start_workflow_trace("exec_001", "test_workflow", "Test")
        obs_service.complete_workflow_trace(
            "exec_001",
            success=True,
            outputs={"result": "success"},
        )

        trace = obs_service.get_workflow_trace("exec_001")
        assert trace["status"] == "completed"
        assert trace["completed_at"] is not None
        assert trace["outputs"]["result"] == "success"

    def test_complete_workflow_trace_failure(self, obs_service):
        """Test completing workflow trace with failure"""
        obs_service.start_workflow_trace("exec_001", "test_workflow", "Test")
        obs_service.complete_workflow_trace(
            "exec_001",
            success=False,
            error="Workflow failed",
        )

        trace = obs_service.get_workflow_trace("exec_001")
        assert trace["status"] == "failed"
        assert len(trace["errors"]) == 1

    def test_get_active_workflows(self, obs_service):
        """Test getting active workflows"""
        obs_service.start_workflow_trace("exec_001", "workflow_1", "Workflow 1")
        obs_service.start_workflow_trace("exec_002", "workflow_2", "Workflow 2")
        obs_service.complete_workflow_trace("exec_001", success=True)

        active = obs_service.get_active_workflows()
        assert len(active) == 1
        assert active[0]["id"] == "exec_002"

    def test_get_workflow_history(self, obs_service):
        """Test getting workflow history"""
        for i in range(5):
            obs_service.start_workflow_trace(f"exec_{i}", f"workflow_{i}", f"Workflow {i}")
            obs_service.complete_workflow_trace(f"exec_{i}", success=True)

        history = obs_service.get_workflow_history(limit=3)
        assert len(history) == 3


class TestQualityTracking:
    """Test quality tracking functionality"""

    @pytest.fixture
    def obs_service(self):
        return ObservabilityService()

    def test_track_quality_check_pass(self, obs_service):
        """Test tracking passed quality check"""
        obs_service.track_quality_check("data", "pass", 0.9)

        metrics = obs_service.get_quality_metrics()
        assert metrics["total_checks"] == 1
        assert metrics["passed_checks"] == 1
        assert metrics["pass_rate"] == 1.0

    def test_track_quality_check_fail(self, obs_service):
        """Test tracking failed quality check"""
        obs_service.track_quality_check(
            "analysis", "fail", 0.4,
            issues=[{"dimension": "completeness", "description": "Missing data"}]
        )

        metrics = obs_service.get_quality_metrics()
        assert metrics["failed_checks"] == 1
        assert len(metrics["recent_issues"]) == 1

    def test_track_quality_check_by_gate_type(self, obs_service):
        """Test quality metrics by gate type"""
        obs_service.track_quality_check("data", "pass", 0.9)
        obs_service.track_quality_check("data", "pass", 0.85)
        obs_service.track_quality_check("analysis", "fail", 0.5)

        metrics = obs_service.get_quality_metrics()
        assert "data" in metrics["by_gate_type"]
        assert metrics["by_gate_type"]["data"]["passed"] == 2
        assert "analysis" in metrics["by_gate_type"]


class TestSystemMetrics:
    """Test system metrics functionality"""

    @pytest.fixture
    def obs_service(self):
        return ObservabilityService()

    def test_get_system_metrics(self, obs_service):
        """Test getting system metrics"""
        metrics = obs_service.get_system_metrics()

        assert "uptime_seconds" in metrics
        assert "total_workflows" in metrics
        assert "agent_count" in metrics

    def test_update_system_metrics(self, obs_service):
        """Test updating system metrics"""
        obs_service.update_system_metrics(
            total_papers_processed=100,
            total_reports_generated=10,
        )

        metrics = obs_service.get_system_metrics()
        assert metrics["total_papers_processed"] == 100
        assert metrics["total_reports_generated"] == 10


class TestDashboard:
    """Test dashboard data functionality"""

    @pytest.fixture
    def obs_service(self):
        return ObservabilityService()

    def test_get_dashboard_data(self, obs_service):
        """Test getting dashboard data"""
        # Add some data
        obs_service.track_agent_start("agent_1", "analyst")
        obs_service.start_workflow_trace("exec_001", "test", "Test Workflow")
        obs_service.track_quality_check("data", "pass", 0.9)
        obs_service.log(EventType.SYSTEM_INFO, "Test log")

        dashboard = obs_service.get_dashboard_data()

        assert "system" in dashboard
        assert "quality" in dashboard
        assert "agents" in dashboard
        assert "active_workflows" in dashboard
        assert "recent_logs" in dashboard
        assert "timestamp" in dashboard


class TestSubscription:
    """Test subscription functionality"""

    @pytest.fixture
    def obs_service(self):
        return ObservabilityService()

    def test_subscribe_and_notify(self, obs_service):
        """Test subscribing and receiving notifications"""
        received_events = []

        def callback(event):
            received_events.append(event)

        obs_service.subscribe(callback)
        obs_service.log(EventType.SYSTEM_INFO, "Test message")

        assert len(received_events) == 1
        assert received_events[0]["type"] == "log"

    def test_unsubscribe(self, obs_service):
        """Test unsubscribing"""
        received_events = []

        def callback(event):
            received_events.append(event)

        obs_service.subscribe(callback)
        obs_service.unsubscribe(callback)
        obs_service.log(EventType.SYSTEM_INFO, "Test message")

        assert len(received_events) == 0


class TestGlobalService:
    """Test global service singleton"""

    def test_get_observability_service(self):
        """Test getting global service instance"""
        service1 = get_observability_service()
        service2 = get_observability_service()

        assert service1 is service2


class TestEventTypes:
    """Test all event types"""

    def test_all_event_types_exist(self):
        """Test all expected event types exist"""
        expected_types = [
            "AGENT_STARTED", "AGENT_STOPPED", "AGENT_STATE_CHANGE", "AGENT_ERROR",
            "TASK_CREATED", "TASK_STARTED", "TASK_COMPLETED", "TASK_FAILED",
            "WORKFLOW_STARTED", "WORKFLOW_STEP_STARTED", "WORKFLOW_STEP_COMPLETED",
            "WORKFLOW_STEP_FAILED", "WORKFLOW_COMPLETED", "WORKFLOW_FAILED",
            "QUALITY_GATE_CHECK", "QUALITY_GATE_PASS", "QUALITY_GATE_FAIL",
            "COLLABORATION_STARTED", "COLLABORATION_ROUND", "COLLABORATION_COMPLETED",
            "SYSTEM_INFO", "SYSTEM_WARNING", "SYSTEM_ERROR",
        ]

        for event_type in expected_types:
            assert hasattr(EventType, event_type)


class TestLogLevels:
    """Test all log levels"""

    def test_all_log_levels_exist(self):
        """Test all expected log levels exist"""
        expected_levels = ["DEBUG", "INFO", "WARNING", "ERROR"]

        for level in expected_levels:
            assert hasattr(LogLevel, level)
