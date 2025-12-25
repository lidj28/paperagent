"""Tests for Workflow Engine"""
import pytest
from pathlib import Path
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
    get_workflow_engine,
)


class TestWorkflowStep:
    """Test WorkflowStep model"""

    def test_step_creation(self):
        """Test basic step creation"""
        step = WorkflowStep(
            id="test_step",
            name="Test Step",
            type=StepType.TASK,
            agent_role="analyst",
            action="analyze",
        )
        assert step.id == "test_step"
        assert step.name == "Test Step"
        assert step.type == StepType.TASK
        assert step.status == "pending"

    def test_step_with_dependencies(self):
        """Test step with dependencies"""
        step = WorkflowStep(
            id="step2",
            name="Step 2",
            depends_on=["step1"],
        )
        assert step.depends_on == ["step1"]

    def test_step_error_handling(self):
        """Test step error handling config"""
        step = WorkflowStep(
            id="test",
            name="Test",
            on_error="retry",
            retry_count=3,
            fallback_step="fallback",
        )
        assert step.on_error == "retry"
        assert step.retry_count == 3
        assert step.fallback_step == "fallback"


class TestCollaborationTrigger:
    """Test CollaborationTrigger model"""

    def test_trigger_creation(self):
        """Test basic trigger creation"""
        trigger = CollaborationTrigger(
            condition=TriggerCondition.LOW_CONFIDENCE,
            threshold=0.7,
            collaboration_type=CollaborationType.DISCUSSION,
        )
        assert trigger.condition == TriggerCondition.LOW_CONFIDENCE
        assert trigger.threshold == 0.7
        assert trigger.collaboration_type == CollaborationType.DISCUSSION

    def test_trigger_defaults(self):
        """Test trigger default values"""
        trigger = CollaborationTrigger(
            condition=TriggerCondition.EXPLICIT,
            collaboration_type=CollaborationType.REVIEW,
        )
        assert trigger.threshold == 0.7
        assert trigger.max_rounds == 3
        assert trigger.on_consensus == "continue"


class TestWorkflowDefinition:
    """Test WorkflowDefinition model"""

    def test_workflow_creation(self):
        """Test basic workflow creation"""
        workflow = WorkflowDefinition(
            id="test_workflow",
            name="Test Workflow",
            steps=[
                WorkflowStep(id="step1", name="Step 1"),
                WorkflowStep(id="step2", name="Step 2", depends_on=["step1"]),
            ],
        )
        assert workflow.id == "test_workflow"
        assert len(workflow.steps) == 2

    def test_workflow_with_triggers(self):
        """Test workflow with collaboration triggers"""
        workflow = WorkflowDefinition(
            id="test",
            name="Test",
            steps=[WorkflowStep(id="step1", name="Step 1")],
            collaboration_triggers=[
                CollaborationTrigger(
                    condition=TriggerCondition.LOW_CONFIDENCE,
                    collaboration_type=CollaborationType.DISCUSSION,
                ),
            ],
        )
        assert len(workflow.collaboration_triggers) == 1


class TestWorkflowContext:
    """Test WorkflowContext model"""

    def test_context_creation(self):
        """Test context creation"""
        ctx = WorkflowContext(
            workflow_id="test",
            inputs={"paper": {"title": "Test Paper"}},
        )
        assert ctx.workflow_id == "test"
        assert ctx.inputs["paper"]["title"] == "Test Paper"
        assert ctx.status == "running"

    def test_context_step_results(self):
        """Test storing step results"""
        ctx = WorkflowContext(workflow_id="test")
        ctx.step_results["step1"] = {"result": "success"}
        assert ctx.step_results["step1"]["result"] == "success"


class TestWorkflowEngine:
    """Test WorkflowEngine"""

    def test_engine_creation(self):
        """Test engine creation"""
        engine = WorkflowEngine()
        assert engine._workflows == {}
        assert engine._coordinator is None

    def test_register_handler(self):
        """Test registering custom handler"""
        engine = WorkflowEngine()

        async def custom_handler(step, ctx):
            return {"custom": True}

        engine.register_handler("custom_action", custom_handler)
        assert "custom_action" in engine._step_handlers

    def test_list_workflows(self):
        """Test listing workflows"""
        engine = WorkflowEngine()
        assert engine.list_workflows() == []

        # Add a workflow manually
        engine._workflows["test"] = WorkflowDefinition(
            id="test",
            name="Test",
            steps=[],
        )
        assert "test" in engine.list_workflows()


class TestWorkflowParsing:
    """Test YAML workflow parsing"""

    def test_parse_simple_workflow(self):
        """Test parsing simple workflow data"""
        engine = WorkflowEngine()

        data = {
            "id": "test_workflow",
            "name": "Test Workflow",
            "version": "1.0",
            "steps": [
                {
                    "id": "step1",
                    "name": "First Step",
                    "type": "task",
                    "agent_role": "analyst",
                    "action": "analyze",
                },
                {
                    "id": "step2",
                    "name": "Second Step",
                    "type": "task",
                    "depends_on": ["step1"],
                    "action": "report",
                },
            ],
        }

        workflow = engine._parse_workflow(data)
        assert workflow.id == "test_workflow"
        assert len(workflow.steps) == 2
        assert workflow.steps[0].agent_role == "analyst"
        assert workflow.steps[1].depends_on == ["step1"]

    def test_parse_workflow_with_quality_gate(self):
        """Test parsing workflow with quality gate"""
        engine = WorkflowEngine()

        data = {
            "id": "test",
            "name": "Test",
            "steps": [
                {
                    "id": "qg",
                    "name": "Quality Gate",
                    "type": "quality_gate",
                    "quality_gate": {
                        "type": "analysis",
                        "threshold": 0.8,
                    },
                },
            ],
        }

        workflow = engine._parse_workflow(data)
        assert workflow.steps[0].type == StepType.QUALITY_GATE
        assert workflow.steps[0].quality_gate["type"] == "analysis"

    def test_parse_workflow_with_collaboration(self):
        """Test parsing workflow with collaboration step"""
        engine = WorkflowEngine()

        data = {
            "id": "test",
            "name": "Test",
            "steps": [
                {
                    "id": "discuss",
                    "name": "Discussion",
                    "type": "collaboration",
                    "collaboration": {
                        "type": "discussion",
                        "max_rounds": 3,
                    },
                },
            ],
        }

        workflow = engine._parse_workflow(data)
        assert workflow.steps[0].type == StepType.COLLABORATION
        assert workflow.steps[0].collaboration["max_rounds"] == 3

    def test_parse_collaboration_triggers(self):
        """Test parsing collaboration triggers"""
        engine = WorkflowEngine()

        data = {
            "id": "test",
            "name": "Test",
            "steps": [],
            "collaboration_triggers": [
                {
                    "condition": "low_confidence",
                    "threshold": 0.6,
                    "type": "discussion",
                    "max_rounds": 2,
                },
                {
                    "condition": "disagreement",
                    "type": "review",
                },
            ],
        }

        workflow = engine._parse_workflow(data)
        assert len(workflow.collaboration_triggers) == 2
        assert workflow.collaboration_triggers[0].threshold == 0.6
        assert workflow.collaboration_triggers[1].condition == TriggerCondition.DISAGREEMENT


class TestConditionEvaluation:
    """Test condition evaluation"""

    def test_evaluate_less_than(self):
        """Test less than condition"""
        engine = WorkflowEngine()
        ctx = WorkflowContext(workflow_id="test")
        ctx.step_results["analyze"] = {"confidence": 0.5}

        result = engine._evaluate_condition("analyze.confidence < 0.7", ctx)
        assert result is True

        result = engine._evaluate_condition("analyze.confidence < 0.4", ctx)
        assert result is False

    def test_evaluate_greater_than(self):
        """Test greater than condition"""
        engine = WorkflowEngine()
        ctx = WorkflowContext(workflow_id="test")
        ctx.step_results["score"] = {"value": 8.5}

        result = engine._evaluate_condition("score.value > 8.0", ctx)
        assert result is True

    def test_evaluate_equals(self):
        """Test equals condition"""
        engine = WorkflowEngine()
        ctx = WorkflowContext(workflow_id="test")
        ctx.step_results["gate"] = {"passed": True}

        result = engine._evaluate_condition("gate.passed == True", ctx)
        assert result is True

        # Also test string comparison
        ctx.step_results["status"] = {"value": "success"}
        result = engine._evaluate_condition("status.value == success", ctx)
        assert result is True


class TestBuiltinWorkflows:
    """Test loading builtin workflows"""

    def test_load_paper_analysis(self):
        """Test loading paper analysis workflow"""
        from src.workflows import WORKFLOWS_DIR

        paper_analysis_path = WORKFLOWS_DIR / "paper_analysis.yaml"
        if paper_analysis_path.exists():
            engine = WorkflowEngine()
            workflow = engine.load_workflow(paper_analysis_path)
            assert workflow.id == "paper_analysis"
            assert len(workflow.steps) > 0

    def test_load_daily_digest(self):
        """Test loading daily digest workflow"""
        from src.workflows import WORKFLOWS_DIR

        daily_digest_path = WORKFLOWS_DIR / "daily_digest.yaml"
        if daily_digest_path.exists():
            engine = WorkflowEngine()
            workflow = engine.load_workflow(daily_digest_path)
            assert workflow.id == "daily_digest"

    def test_load_deep_research(self):
        """Test loading deep research workflow"""
        from src.workflows import WORKFLOWS_DIR

        deep_research_path = WORKFLOWS_DIR / "deep_research.yaml"
        if deep_research_path.exists():
            engine = WorkflowEngine()
            workflow = engine.load_workflow(deep_research_path)
            assert workflow.id == "deep_research"
            # 深度研究应包含讨论步骤
            collab_steps = [s for s in workflow.steps if s.type == StepType.COLLABORATION]
            assert len(collab_steps) > 0

    def test_load_all_builtin(self):
        """Test loading all builtin workflows"""
        from src.workflows import load_builtin_workflows

        engine = WorkflowEngine()
        workflows = load_builtin_workflows(engine)
        assert len(workflows) >= 3  # paper_analysis, daily_digest, deep_research


class TestGlobalEngine:
    """Test global engine singleton"""

    def test_get_workflow_engine(self):
        """Test getting global engine"""
        engine1 = get_workflow_engine()
        engine2 = get_workflow_engine()
        assert engine1 is engine2


class TestStepTypes:
    """Test step type enumeration"""

    def test_all_step_types(self):
        """Test all step types exist"""
        assert StepType.TASK.value == "task"
        assert StepType.QUALITY_GATE.value == "quality_gate"
        assert StepType.COLLABORATION.value == "collaboration"
        assert StepType.CONDITION.value == "condition"
        assert StepType.PARALLEL.value == "parallel"


class TestCollaborationTypes:
    """Test collaboration type enumeration"""

    def test_all_collaboration_types(self):
        """Test all collaboration types exist"""
        assert CollaborationType.DISCUSSION.value == "discussion"
        assert CollaborationType.REVIEW.value == "review"
        assert CollaborationType.VOTING.value == "voting"


class TestTriggerConditions:
    """Test trigger condition enumeration"""

    def test_all_trigger_conditions(self):
        """Test all trigger conditions exist"""
        assert TriggerCondition.LOW_CONFIDENCE.value == "low_confidence"
        assert TriggerCondition.DISAGREEMENT.value == "disagreement"
        assert TriggerCondition.IMPORTANT.value == "important"
        assert TriggerCondition.EXPLICIT.value == "explicit"
