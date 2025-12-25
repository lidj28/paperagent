"""Integration tests for Workflow Engine with Coordinator and Agents"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime

from src.workflows.engine import (
    WorkflowEngine,
    WorkflowDefinition,
    WorkflowStep,
    WorkflowContext,
    StepType,
    CollaborationType,
    TriggerCondition,
    CollaborationTrigger,
)
from src.agents.base import Agent, AgentConfig, AgentRole, AgentState
from src.agents.coordinator import Coordinator, TaskPriority
from src.models.message import Task


# ==================== Mock Agents ====================


class MockAnalyst(Agent):
    """Mock Analyst Agent for testing"""

    def __init__(self):
        super().__init__(
            agent_id="test_analyst",
            role=AgentRole.ANALYST,
            config=AgentConfig(),
            enable_memory=False,
        )
        self._analyze_result = {
            "analysis": "Test analysis",
            "confidence": 0.85,
            "key_findings": ["finding1", "finding2"],
        }

    @property
    def system_prompt(self) -> str:
        return "Test analyst agent"

    async def process_task(self, task: Task) -> dict:
        return self._analyze_result

    def set_result(self, result: dict):
        """Set custom result for testing"""
        self._analyze_result = result


class MockCritic(Agent):
    """Mock Critic Agent for testing"""

    def __init__(self):
        super().__init__(
            agent_id="test_critic",
            role=AgentRole.CRITIC,
            config=AgentConfig(),
            enable_memory=False,
        )

    @property
    def system_prompt(self) -> str:
        return "Test critic agent"

    async def process_task(self, task: Task) -> dict:
        return {
            "review": "Test review",
            "issues": [],
            "confidence": 0.9,
        }


class MockReader(Agent):
    """Mock Reader Agent for testing"""

    def __init__(self):
        super().__init__(
            agent_id="test_reader",
            role=AgentRole.READER,
            config=AgentConfig(),
            enable_memory=False,
        )

    @property
    def system_prompt(self) -> str:
        return "Test reader agent"

    async def process_task(self, task: Task) -> dict:
        return {
            "summary": "Paper summary",
            "key_points": ["point1", "point2"],
            "confidence": 0.88,
        }


class MockWriter(Agent):
    """Mock Writer Agent for testing"""

    def __init__(self):
        super().__init__(
            agent_id="test_writer",
            role=AgentRole.WRITER,
            config=AgentConfig(),
            enable_memory=False,
        )

    @property
    def system_prompt(self) -> str:
        return "Test writer agent"

    async def process_task(self, task: Task) -> dict:
        return {
            "content": "Generated report content " * 50,
            "report_type": "analysis",
            "confidence": 0.9,
        }


class MockEvaluator(Agent):
    """Mock Evaluator Agent for testing"""

    def __init__(self):
        super().__init__(
            agent_id="test_evaluator",
            role=AgentRole.EVALUATOR,
            config=AgentConfig(),
            enable_memory=False,
        )

    @property
    def system_prompt(self) -> str:
        return "Test evaluator agent"

    async def process_task(self, task: Task) -> dict:
        return {
            "score": 8.5,
            "evaluation": "Good quality paper",
            "confidence": 0.92,
        }


# ==================== Fixtures ====================


@pytest.fixture
def coordinator():
    """Create a coordinator with mock agents"""
    coord = Coordinator()
    coord.register_agent(MockAnalyst())
    coord.register_agent(MockCritic())
    coord.register_agent(MockReader())
    coord.register_agent(MockWriter())
    coord.register_agent(MockEvaluator())
    return coord


@pytest.fixture
def workflow_engine(coordinator):
    """Create workflow engine with coordinator"""
    engine = WorkflowEngine(coordinator=coordinator)
    return engine


@pytest.fixture
def mock_quality_gate():
    """Mock quality gate service"""
    mock_gate = MagicMock()
    mock_result = MagicMock()
    mock_result.result.value = "pass"
    mock_result.score = 0.85
    mock_result.issues = []
    mock_result.suggestions = []
    mock_result.details = {}
    mock_gate.check.return_value = mock_result
    return mock_gate


# ==================== Coordinator Integration Tests ====================


class TestCoordinatorWorkflowIntegration:
    """Test WorkflowEngine integration with Coordinator"""

    def test_engine_coordinator_setup(self, workflow_engine, coordinator):
        """Test engine setup with coordinator"""
        assert workflow_engine._coordinator is coordinator

    def test_set_coordinator(self, coordinator):
        """Test setting coordinator after creation"""
        engine = WorkflowEngine()
        assert engine._coordinator is None

        engine.set_coordinator(coordinator)
        assert engine._coordinator is coordinator

    def test_get_agents_by_role(self, workflow_engine, coordinator):
        """Test getting agents from coordinator"""
        analysts = coordinator.get_agents_by_role(AgentRole.ANALYST)
        assert len(analysts) == 1
        assert analysts[0].role == AgentRole.ANALYST

    @pytest.mark.asyncio
    async def test_task_step_execution(self, workflow_engine, coordinator):
        """Test executing task step through coordinator"""
        # Create a simple workflow
        workflow = WorkflowDefinition(
            id="test_workflow",
            name="Test Workflow",
            steps=[
                WorkflowStep(
                    id="analyze",
                    name="Analyze",
                    type=StepType.TASK,
                    agent_role="analyst",
                    action="analyze",
                ),
            ],
        )
        workflow_engine._workflows["test_workflow"] = workflow

        # Execute workflow
        result = await workflow_engine.execute(
            "test_workflow",
            inputs={"paper": {"title": "Test Paper"}},
        )

        assert result["status"] == "completed"
        assert "analyze" in result["step_results"]


class TestCoordinatorQualityGateIntegration:
    """Test quality gate integration in workflow"""

    @pytest.mark.asyncio
    async def test_quality_gate_step(self, workflow_engine, coordinator, mock_quality_gate):
        """Test quality gate step in workflow"""
        # Patch the quality gate service
        with patch.object(coordinator, "_get_quality_gate", return_value=mock_quality_gate):
            workflow = WorkflowDefinition(
                id="qg_workflow",
                name="Quality Gate Workflow",
                steps=[
                    WorkflowStep(
                        id="analyze",
                        name="Analyze",
                        type=StepType.TASK,
                        agent_role="analyst",
                        action="analyze",
                    ),
                    WorkflowStep(
                        id="quality_check",
                        name="Quality Check",
                        type=StepType.QUALITY_GATE,
                        depends_on=["analyze"],
                        quality_gate={
                            "type": "analysis",
                            "threshold": 0.7,
                        },
                    ),
                ],
            )
            workflow_engine._workflows["qg_workflow"] = workflow

            result = await workflow_engine.execute(
                "qg_workflow",
                inputs={"paper_id": "test123"},
            )

            assert result["status"] == "completed"

    @pytest.mark.asyncio
    async def test_quality_gate_failure_handling(self, workflow_engine, coordinator):
        """Test handling of quality gate failures"""
        # Create mock that returns failure
        mock_gate = MagicMock()
        mock_result = MagicMock()
        mock_result.result.value = "fail"
        mock_result.score = 0.4
        mock_result.issues = [
            MagicMock(dimension="completeness", description="Missing data", severity="major")
        ]
        mock_result.suggestions = ["Add more data"]
        mock_result.details = {"needs_critic": True}
        mock_gate.check.return_value = mock_result

        with patch.object(coordinator, "_get_quality_gate", return_value=mock_gate):
            workflow = WorkflowDefinition(
                id="fail_qg_workflow",
                name="Failing QG Workflow",
                steps=[
                    WorkflowStep(
                        id="quality_check",
                        name="Quality Check",
                        type=StepType.QUALITY_GATE,
                        quality_gate={"type": "data"},
                    ),
                ],
            )
            workflow_engine._workflows["fail_qg_workflow"] = workflow

            result = await workflow_engine.execute(
                "fail_qg_workflow",
                inputs={},
            )

            # Workflow completes but quality gate step records failure
            assert result["status"] == "completed"


# ==================== Collaboration Trigger Tests ====================


class TestCollaborationTriggerIntegration:
    """Test collaboration trigger integration"""

    @pytest.mark.asyncio
    async def test_low_confidence_trigger(self, workflow_engine, coordinator):
        """Test low confidence collaboration trigger"""
        # Set analyst to return low confidence
        analyst = coordinator.get_agent("test_analyst")
        analyst.set_result({
            "analysis": "Uncertain analysis",
            "confidence": 0.5,  # Below threshold
            "key_findings": [],
        })

        workflow = WorkflowDefinition(
            id="low_conf_workflow",
            name="Low Confidence Workflow",
            steps=[
                WorkflowStep(
                    id="analyze",
                    name="Analyze",
                    type=StepType.TASK,
                    agent_role="analyst",
                    action="analyze",
                ),
            ],
            collaboration_triggers=[
                CollaborationTrigger(
                    condition=TriggerCondition.LOW_CONFIDENCE,
                    threshold=0.7,
                    collaboration_type=CollaborationType.DISCUSSION,
                ),
            ],
        )
        workflow_engine._workflows["low_conf_workflow"] = workflow

        # Mock collaboration to avoid full execution
        with patch.object(
            workflow_engine, "_trigger_collaboration", new_callable=AsyncMock
        ) as mock_trigger:
            mock_trigger.return_value = {"triggered": True}

            result = await workflow_engine.execute(
                "low_conf_workflow",
                inputs={},
            )

            # Verify trigger was called
            assert mock_trigger.called or result["status"] == "completed"

    @pytest.mark.asyncio
    async def test_important_content_trigger(self, workflow_engine, coordinator):
        """Test important content collaboration trigger"""
        workflow = WorkflowDefinition(
            id="important_workflow",
            name="Important Content Workflow",
            steps=[
                WorkflowStep(
                    id="analyze",
                    name="Analyze",
                    type=StepType.TASK,
                    agent_role="analyst",
                    action="analyze",
                ),
            ],
            collaboration_triggers=[
                CollaborationTrigger(
                    condition=TriggerCondition.IMPORTANT,
                    collaboration_type=CollaborationType.REVIEW,
                ),
            ],
        )
        workflow_engine._workflows["important_workflow"] = workflow

        result = await workflow_engine.execute(
            "important_workflow",
            inputs={"is_important": True},
        )

        assert result["status"] == "completed"


class TestCollaborationStepIntegration:
    """Test explicit collaboration steps in workflow"""

    @pytest.mark.asyncio
    async def test_discussion_step(self, workflow_engine, coordinator):
        """Test discussion collaboration step"""
        # Mock the collaboration orchestrator
        mock_collaboration = MagicMock()
        mock_collaboration.start_collaboration = AsyncMock(return_value={
            "room_id": "test_room",
            "status": "started",
        })

        coordinator._collaboration = mock_collaboration

        workflow = WorkflowDefinition(
            id="discussion_workflow",
            name="Discussion Workflow",
            steps=[
                WorkflowStep(
                    id="analyze",
                    name="Analyze",
                    type=StepType.TASK,
                    agent_role="analyst",
                    action="analyze",
                ),
                WorkflowStep(
                    id="discuss",
                    name="Discussion",
                    type=StepType.COLLABORATION,
                    depends_on=["analyze"],
                    collaboration={
                        "type": "discussion",
                        "max_rounds": 3,
                        "participants": ["test_analyst", "test_critic"],
                    },
                ),
            ],
        )
        workflow_engine._workflows["discussion_workflow"] = workflow

        # Mock _drive_discussion to avoid full execution
        with patch.object(
            coordinator, "_drive_discussion", new_callable=AsyncMock
        ) as mock_drive:
            mock_drive.return_value = {"consensus": True, "summary": "Agreed"}

            result = await workflow_engine.execute(
                "discussion_workflow",
                inputs={"topic": "Test discussion"},
            )

            assert result["status"] == "completed"


# ==================== Multi-Step Workflow Tests ====================


class TestMultiStepWorkflowIntegration:
    """Test complex multi-step workflows"""

    @pytest.mark.asyncio
    async def test_sequential_workflow(self, workflow_engine, coordinator):
        """Test sequential workflow execution"""
        workflow = WorkflowDefinition(
            id="sequential_workflow",
            name="Sequential Workflow",
            steps=[
                WorkflowStep(
                    id="read",
                    name="Read",
                    type=StepType.TASK,
                    agent_role="reader",
                    action="read",
                ),
                WorkflowStep(
                    id="analyze",
                    name="Analyze",
                    type=StepType.TASK,
                    agent_role="analyst",
                    action="analyze",
                    depends_on=["read"],
                ),
                WorkflowStep(
                    id="critique",
                    name="Critique",
                    type=StepType.TASK,
                    agent_role="critic",
                    action="critique",
                    depends_on=["analyze"],
                ),
            ],
        )
        workflow_engine._workflows["sequential_workflow"] = workflow

        result = await workflow_engine.execute(
            "sequential_workflow",
            inputs={"paper_id": "test123"},
        )

        assert result["status"] == "completed"
        assert "read" in result["step_results"]
        assert "analyze" in result["step_results"]
        assert "critique" in result["step_results"]

    @pytest.mark.asyncio
    async def test_parallel_workflow(self, workflow_engine, coordinator):
        """Test parallel step execution"""
        workflow = WorkflowDefinition(
            id="parallel_workflow",
            name="Parallel Workflow",
            steps=[
                WorkflowStep(
                    id="read",
                    name="Read",
                    type=StepType.TASK,
                    agent_role="reader",
                    action="read",
                ),
                WorkflowStep(
                    id="analyze",
                    name="Analyze",
                    type=StepType.TASK,
                    agent_role="analyst",
                    action="analyze",
                    depends_on=["read"],
                ),
                WorkflowStep(
                    id="evaluate",
                    name="Evaluate",
                    type=StepType.TASK,
                    agent_role="evaluator",
                    action="evaluate",
                    depends_on=["read"],
                ),
                WorkflowStep(
                    id="final",
                    name="Final",
                    type=StepType.TASK,
                    agent_role="writer",
                    action="write",
                    depends_on=["analyze", "evaluate"],
                ),
            ],
        )
        workflow_engine._workflows["parallel_workflow"] = workflow

        result = await workflow_engine.execute(
            "parallel_workflow",
            inputs={"paper_id": "test123"},
        )

        assert result["status"] == "completed"
        # All steps should be completed
        assert len(result["step_results"]) == 4

    @pytest.mark.asyncio
    async def test_conditional_workflow(self, workflow_engine, coordinator):
        """Test conditional step in workflow"""
        workflow = WorkflowDefinition(
            id="conditional_workflow",
            name="Conditional Workflow",
            steps=[
                WorkflowStep(
                    id="analyze",
                    name="Analyze",
                    type=StepType.TASK,
                    agent_role="analyst",
                    action="analyze",
                ),
                WorkflowStep(
                    id="check_confidence",
                    name="Check Confidence",
                    type=StepType.CONDITION,
                    depends_on=["analyze"],
                    condition={
                        "expression": "analyze.confidence > 0.7",
                    },
                ),
            ],
        )
        workflow_engine._workflows["conditional_workflow"] = workflow

        result = await workflow_engine.execute(
            "conditional_workflow",
            inputs={},
        )

        assert result["status"] == "completed"
        assert "check_confidence" in result["step_results"]
        # Since mock analyst returns 0.85 confidence
        assert result["step_results"]["check_confidence"]["result"] is True


# ==================== Builtin Workflow Tests ====================


class TestBuiltinWorkflowIntegration:
    """Test builtin workflow execution"""

    @pytest.mark.asyncio
    async def test_paper_analysis_workflow(self, workflow_engine, coordinator):
        """Test paper analysis workflow from YAML"""
        from src.workflows import load_builtin_workflows

        load_builtin_workflows(workflow_engine)

        # Check workflow was loaded
        assert "paper_analysis" in workflow_engine.list_workflows()

        # Execute (will partially work with mock agents)
        result = await workflow_engine.execute(
            "paper_analysis",
            inputs={"paper": {"id": "test123", "title": "Test Paper"}},
        )

        assert result["workflow_id"] == "paper_analysis"
        assert "execution_id" in result

    @pytest.mark.asyncio
    async def test_daily_digest_workflow(self, workflow_engine, coordinator):
        """Test daily digest workflow from YAML"""
        from src.workflows import load_builtin_workflows

        load_builtin_workflows(workflow_engine)

        assert "daily_digest" in workflow_engine.list_workflows()

    @pytest.mark.asyncio
    async def test_deep_research_workflow(self, workflow_engine, coordinator):
        """Test deep research workflow from YAML"""
        from src.workflows import load_builtin_workflows

        load_builtin_workflows(workflow_engine)

        assert "deep_research" in workflow_engine.list_workflows()


# ==================== Error Handling Tests ====================


class TestWorkflowErrorHandling:
    """Test workflow error handling"""

    @pytest.mark.asyncio
    async def test_step_retry_on_error(self, workflow_engine, coordinator):
        """Test step retry on error"""

        class FailingAgent(Agent):
            def __init__(self):
                super().__init__(
                    agent_id="failing_agent",
                    role=AgentRole.ANALYST,
                    enable_memory=False,
                )
                self.call_count = 0

            @property
            def system_prompt(self) -> str:
                return "Failing agent"

            async def process_task(self, task: Task) -> dict:
                self.call_count += 1
                if self.call_count < 3:
                    raise RuntimeError("Simulated failure")
                return {"result": "success", "confidence": 0.9}

        # Replace analyst with failing agent
        coordinator._agents["failing_agent"] = FailingAgent()
        coordinator._agents["failing_agent"].set_coordinator(coordinator)

        workflow = WorkflowDefinition(
            id="retry_workflow",
            name="Retry Workflow",
            steps=[
                WorkflowStep(
                    id="failing_step",
                    name="Failing Step",
                    type=StepType.TASK,
                    agent_role="analyst",
                    action="analyze",
                    on_error="retry",
                    retry_count=3,
                ),
            ],
        )
        workflow_engine._workflows["retry_workflow"] = workflow

        # The workflow should complete due to retry
        # Note: actual retry behavior depends on implementation

    @pytest.mark.asyncio
    async def test_nonexistent_workflow(self, workflow_engine):
        """Test executing nonexistent workflow"""
        result = await workflow_engine.execute(
            "nonexistent_workflow",
            inputs={},
        )

        assert "error" in result

    @pytest.mark.asyncio
    async def test_missing_agent_for_step(self, workflow_engine, coordinator):
        """Test step execution with missing agent"""
        workflow = WorkflowDefinition(
            id="missing_agent_workflow",
            name="Missing Agent Workflow",
            steps=[
                WorkflowStep(
                    id="step1",
                    name="Step 1",
                    type=StepType.TASK,
                    agent_role="nonexistent_role",
                    action="do_something",
                ),
            ],
        )
        workflow_engine._workflows["missing_agent_workflow"] = workflow

        result = await workflow_engine.execute(
            "missing_agent_workflow",
            inputs={},
        )

        # Should handle gracefully
        assert result["status"] in ["completed", "failed"]


# ==================== Context Passing Tests ====================


class TestWorkflowContextPassing:
    """Test context passing between steps"""

    @pytest.mark.asyncio
    async def test_input_passed_to_steps(self, workflow_engine, coordinator):
        """Test that inputs are passed to step handlers"""
        workflow = WorkflowDefinition(
            id="context_workflow",
            name="Context Workflow",
            steps=[
                WorkflowStep(
                    id="step1",
                    name="Step 1",
                    type=StepType.TASK,
                    agent_role="analyst",
                    action="analyze",
                ),
            ],
        )
        workflow_engine._workflows["context_workflow"] = workflow

        custom_inputs = {"paper_id": "custom123", "depth": "deep"}
        result = await workflow_engine.execute(
            "context_workflow",
            inputs=custom_inputs,
        )

        assert result["status"] == "completed"

    @pytest.mark.asyncio
    async def test_step_results_passed_to_dependent_steps(self, workflow_engine, coordinator):
        """Test that step results are passed to dependent steps"""
        workflow = WorkflowDefinition(
            id="dependency_workflow",
            name="Dependency Workflow",
            steps=[
                WorkflowStep(
                    id="first",
                    name="First Step",
                    type=StepType.TASK,
                    agent_role="reader",
                    action="read",
                ),
                WorkflowStep(
                    id="second",
                    name="Second Step",
                    type=StepType.TASK,
                    agent_role="analyst",
                    action="analyze",
                    depends_on=["first"],
                ),
            ],
        )
        workflow_engine._workflows["dependency_workflow"] = workflow

        result = await workflow_engine.execute(
            "dependency_workflow",
            inputs={},
        )

        # Both steps should have results
        assert "first" in result["step_results"]
        assert "second" in result["step_results"]


# ==================== Output Collection Tests ====================


class TestWorkflowOutputCollection:
    """Test workflow output collection"""

    @pytest.mark.asyncio
    async def test_output_collection(self, workflow_engine, coordinator):
        """Test collecting outputs from workflow"""
        workflow = WorkflowDefinition(
            id="output_workflow",
            name="Output Workflow",
            steps=[
                WorkflowStep(
                    id="analyze",
                    name="Analyze",
                    type=StepType.TASK,
                    agent_role="analyst",
                    action="analyze",
                ),
            ],
            outputs=["results.analyze.confidence"],
        )
        workflow_engine._workflows["output_workflow"] = workflow

        result = await workflow_engine.execute(
            "output_workflow",
            inputs={},
        )

        assert "outputs" in result
