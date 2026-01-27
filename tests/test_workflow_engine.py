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


# =============================================================================
# 统一输出格式测试 (CLAUDE.md 6.4 契约)
# =============================================================================

from src.models.contracts import (
    ReadingNote,
    TechnicalAnalysis,
    CriticReport,
    FinalEvaluation,
    ExtractedClaim,
    ExtractedMethod,
    ExtractedExperiment,
    DimensionScore,
    InnovationAnalysis,
    RigorAnalysis,
    InnovationType,
    PaperType,
    CriticIssue,
    IssueSeverity,
    ClaimVerification,
    ClaimStatus,
    ScoreAdjustment,
    ConfidenceSource,
    Evidence,
    EvidenceCollection,
    EvidenceType,
)


def _make_reading_note() -> ReadingNote:
    """创建测试用 ReadingNote"""
    return ReadingNote(
        paper_id="test_001",
        paper_type=PaperType.METHOD,
        title="Attention Is All You Need",
        authors=["Vaswani et al."],
        venue="NeurIPS 2017",
        problem_statement="序列转换模型依赖复杂的RNN/CNN架构，限制了并行化训练。",
        main_contributions=[
            ExtractedClaim(
                claim="提出Transformer架构，完全基于注意力机制",
                location="abstract",
                confidence=ConfidenceSource.EXPLICIT,
            ),
        ],
        methodology=ExtractedMethod(
            name="Transformer",
            description="完全基于自注意力机制的序列到序列模型",
            components=["Multi-Head Attention", "FFN", "Positional Encoding"],
            novelty_claims=[
                ExtractedClaim(
                    claim="首次在序列建模中完全抛弃循环和卷积",
                    location="introduction",
                    confidence=ConfidenceSource.EXPLICIT,
                ),
            ],
        ),
        experiments=ExtractedExperiment(
            datasets=["WMT 2014 EN-DE", "WMT 2014 EN-FR"],
            baselines=["ConvS2S", "ByteNet"],
            metrics=["BLEU"],
            main_results={"EN-DE": "28.4 BLEU", "EN-FR": "41.0 BLEU"},
        ),
        extraction_confidence=0.9,
        extraction_notes=["PDF提取完整"],
    )


def _make_technical_analysis(reading_note: ReadingNote) -> TechnicalAnalysis:
    """创建测试用 TechnicalAnalysis"""
    return TechnicalAnalysis(
        paper_id=reading_note.paper_id,
        paper_type=reading_note.paper_type,
        reading_note_id=f"{reading_note.paper_id}_note",
        innovation=InnovationAnalysis(
            innovation_type=InnovationType.PARADIGM_SHIFT,
            novelty_description="完全抛弃循环和卷积，提出纯注意力架构 Transformer",
            technical_novelty=["Multi-Head Attention", "Scaled Dot-Product Attention"],
        ),
        rigor=RigorAnalysis(
            experimental_design_quality="高质量，多数据集验证",
            baseline_fairness=True,
            ablation_completeness=True,
            statistical_validity=True,
            reproducibility_assessment="代码已开源，可复现性高",
        ),
        technical_depth="Transformer模型核心创新在于完全抛弃循环和卷积，" * 10,  # 确保超过100字
        key_insights=["自注意力可以替代循环结构", "多头注意力提升表达能力"],
        potential_issues=["对长序列的二次复杂度"],
        scores={
            "innovation": DimensionScore(
                dimension="innovation", score=9.5,
                reasoning="Paradigm-level breakthrough that completely abandons recurrence and convolution with far-reaching impact",
                evidence=["Table 2: BLEU scores", "Figure 3: Attention visualization"],
            ),
            "rigor": DimensionScore(
                dimension="rigor", score=8.5,
                reasoning="Multi-dataset validation with sufficient ablation studies and reasonable baseline selection",
                evidence=["Table 3: Ablation study"],
            ),
            "clarity": DimensionScore(
                dimension="clarity", score=8.0,
                reasoning="Clear paper structure with complete formula derivation and good visualization effects",
            ),
            "impact": DimensionScore(
                dimension="impact", score=9.0,
                reasoning="Defines the new NLP paradigm and has been cited over 100,000 times worldwide",
            ),
            "practicality": DimensionScore(
                dimension="practicality", score=8.0,
                reasoning="Code is open sourced with clear training methods and has been widely adopted in industry",
            ),
        },
        analysis_confidence=0.92,
    )


def _make_critic_report(analysis: TechnicalAnalysis) -> CriticReport:
    """创建测试用 CriticReport"""
    return CriticReport(
        paper_id=analysis.paper_id,
        analysis_id=f"{analysis.paper_id}_analysis",
        issues=[
            CriticIssue(
                dimension="rigor",
                severity=IssueSeverity.MINOR,
                description="Some variants in ablation experiments may have misaligned training steps affecting fair comparison",
                evidence="Training configurations of different variants in Table 3 are not fully aligned",
            ),
        ],
        claim_verifications=[
            ClaimVerification(
                claim="Transformer achieves SOTA on EN-DE translation",
                status=ClaimStatus.VERIFIED,
                verification_notes="Table 2 confirms 28.4 BLEU exceeds all baselines",
            ),
        ],
        score_adjustments=[
            ScoreAdjustment(
                dimension="rigor",
                original_score=8.5,
                suggested_score=8.0,
                adjustment_reason="Ablation experiment training configurations not fully aligned, deduct 0.5 points for fairness concerns",
            ),
        ],
        analysis_quality="good",
        major_concerns=[],
        minor_concerns=["Ablation experiment configuration alignment issue"],
        reproducibility_score=0.9,
        reproducibility_notes="Code is open sourced and reproducible",
        review_confidence=0.85,
    )


class TestUnifiedOutput:
    """测试各 Agent 的统一输出格式 (CLAUDE.md 6.4)

    每个 subagent 必须提供：
    - summary: str (结论摘要)
    - evidence: dict (EvidenceCollection 序列化)
    - confidence: float (0-1)
    - open_questions: list[str] (待验证问题)
    """

    REQUIRED_KEYS = {"summary", "evidence", "confidence", "open_questions"}

    def test_reader_unified_output(self):
        """Reader.to_unified_output() 必须输出统一格式"""
        from src.agents.reader import ReaderAgent

        agent = ReaderAgent.__new__(ReaderAgent)  # 跳过__init__（避免LLM初始化）
        note = _make_reading_note()

        output = agent.to_unified_output(note)

        # 验证必填字段存在
        assert self.REQUIRED_KEYS.issubset(output.keys()), (
            f"缺少字段: {self.REQUIRED_KEYS - output.keys()}"
        )

        # 验证 summary 是非空字符串
        assert isinstance(output["summary"], str)
        assert len(output["summary"]) > 0

        # 验证 evidence 是可反序列化的 EvidenceCollection
        assert isinstance(output["evidence"], dict)
        ec = EvidenceCollection(**output["evidence"])
        assert ec.count > 0  # Reader 至少有贡献证据

        # 验证 confidence 在 0-1
        assert 0.0 <= output["confidence"] <= 1.0

        # 验证 open_questions 是列表
        assert isinstance(output["open_questions"], list)

    def test_reader_evidence_uses_new_types(self):
        """Reader 的证据应该使用 Evidence/EvidenceCollection 类型"""
        from src.agents.reader import ReaderAgent

        agent = ReaderAgent.__new__(ReaderAgent)
        note = _make_reading_note()
        output = agent.to_unified_output(note)

        ec = EvidenceCollection(**output["evidence"])
        for ev in ec.evidences:
            # 每个证据都必须有 content 和 source
            assert len(ev.content) >= 5
            assert ev.source == "reader"

    def test_reader_low_confidence_adds_open_questions(self):
        """低提取置信度时 Reader 应该添加 open_questions"""
        from src.agents.reader import ReaderAgent

        agent = ReaderAgent.__new__(ReaderAgent)
        note = _make_reading_note()
        note.extraction_confidence = 0.5  # 低置信度

        output = agent.to_unified_output(note)
        assert any("置信度较低" in q for q in output["open_questions"])

    def test_analyst_unified_output(self):
        """Analyst.to_unified_output() 必须输出统一格式"""
        from src.agents.analyst import AnalystAgent

        agent = AnalystAgent.__new__(AnalystAgent)
        note = _make_reading_note()
        analysis = _make_technical_analysis(note)

        output = agent.to_unified_output(analysis, note)

        # 验证必填字段
        assert self.REQUIRED_KEYS.issubset(output.keys())
        assert isinstance(output["summary"], str)
        assert len(output["summary"]) > 0

        # 验证 evidence
        ec = EvidenceCollection(**output["evidence"])
        assert ec.count > 0

        # 验证所有证据来源标记为 analyst
        for ev in ec.evidences:
            assert ev.source == "analyst"

        # 验证 confidence 在 0-1
        assert 0.0 <= output["confidence"] <= 1.0

        # 验证 open_questions
        assert isinstance(output["open_questions"], list)

    def test_analyst_low_confidence_triggers_questions(self):
        """低分析置信度时 Analyst 应该生成 open_questions"""
        from src.agents.analyst import AnalystAgent

        agent = AnalystAgent.__new__(AnalystAgent)
        note = _make_reading_note()
        analysis = _make_technical_analysis(note)
        analysis.analysis_confidence = 0.5  # 低置信度

        output = agent.to_unified_output(analysis, note)
        assert any("置信度较低" in q for q in output["open_questions"])

    def test_critic_unified_output(self):
        """Critic.to_unified_output() 必须输出统一格式"""
        from src.agents.critic import CriticAgent

        agent = CriticAgent.__new__(CriticAgent)
        note = _make_reading_note()
        analysis = _make_technical_analysis(note)
        report = _make_critic_report(analysis)

        output = agent.to_unified_output(report)

        # 验证必填字段
        assert self.REQUIRED_KEYS.issubset(output.keys())
        assert isinstance(output["summary"], str)
        assert "分析质量" in output["summary"]

        # 验证 evidence
        ec = EvidenceCollection(**output["evidence"])
        assert ec.count > 0

        # 验证所有证据来源标记为 critic
        for ev in ec.evidences:
            assert ev.source == "critic"

        # 验证 confidence
        assert 0.0 <= output["confidence"] <= 1.0

        # 验证 open_questions
        assert isinstance(output["open_questions"], list)

    def test_evaluator_unified_output(self):
        """Evaluator.to_unified_output() 必须输出统一格式"""
        from src.agents.evaluator import EvaluatorAgent

        agent = EvaluatorAgent.__new__(EvaluatorAgent)
        note = _make_reading_note()
        analysis = _make_technical_analysis(note)
        report = _make_critic_report(analysis)

        evaluation = FinalEvaluation.aggregate(
            analysis=analysis,
            critic_report=report,
        )

        output = agent.to_unified_output(evaluation, analysis, report)

        # 验证必填字段
        assert self.REQUIRED_KEYS.issubset(output.keys())
        assert isinstance(output["summary"], str)
        assert "最终评分" in output["summary"]

        # 验证 evidence
        ec = EvidenceCollection(**output["evidence"])
        assert ec.count > 0

        # 验证 confidence
        assert 0.0 <= output["confidence"] <= 1.0

        # 验证 open_questions
        assert isinstance(output["open_questions"], list)

    def test_evaluator_without_critic(self):
        """Evaluator 在没有 Critic 时也应该正常工作"""
        from src.agents.evaluator import EvaluatorAgent

        agent = EvaluatorAgent.__new__(EvaluatorAgent)
        note = _make_reading_note()
        analysis = _make_technical_analysis(note)

        evaluation = FinalEvaluation.aggregate(analysis=analysis)

        output = agent.to_unified_output(evaluation, analysis, None)
        assert self.REQUIRED_KEYS.issubset(output.keys())
        assert output["confidence"] > 0

    def test_pipeline_unified_format_consistency(self):
        """验证整个 pipeline 各阶段输出的统一格式一致性"""
        from src.agents.reader import ReaderAgent
        from src.agents.analyst import AnalystAgent
        from src.agents.critic import CriticAgent
        from src.agents.evaluator import EvaluatorAgent

        note = _make_reading_note()
        analysis = _make_technical_analysis(note)
        report = _make_critic_report(analysis)
        evaluation = FinalEvaluation.aggregate(analysis=analysis, critic_report=report)

        # 各 Agent 的统一输出
        outputs = {
            "reader": ReaderAgent.__new__(ReaderAgent).to_unified_output(note),
            "analyst": AnalystAgent.__new__(AnalystAgent).to_unified_output(analysis, note),
            "critic": CriticAgent.__new__(CriticAgent).to_unified_output(report),
            "evaluator": EvaluatorAgent.__new__(EvaluatorAgent).to_unified_output(evaluation, analysis, report),
        }

        # 所有 Agent 必须有相同的顶层字段
        for agent_name, output in outputs.items():
            assert self.REQUIRED_KEYS.issubset(output.keys()), (
                f"{agent_name} 缺少字段: {self.REQUIRED_KEYS - output.keys()}"
            )
            assert isinstance(output["summary"], str), f"{agent_name}.summary 不是字符串"
            assert isinstance(output["evidence"], dict), f"{agent_name}.evidence 不是字典"
            assert isinstance(output["confidence"], (int, float)), f"{agent_name}.confidence 不是数值"
            assert isinstance(output["open_questions"], list), f"{agent_name}.open_questions 不是列表"

            # evidence 必须能反序列化为 EvidenceCollection
            ec = EvidenceCollection(**output["evidence"])
            assert ec.count >= 0, f"{agent_name} 的证据集合应有效"

    def test_backward_compatible_evidence_list(self):
        """验证各 Agent 提供向后兼容的 evidence_list 字段"""
        from src.agents.reader import ReaderAgent
        from src.agents.analyst import AnalystAgent
        from src.agents.critic import CriticAgent
        from src.agents.evaluator import EvaluatorAgent

        note = _make_reading_note()
        analysis = _make_technical_analysis(note)
        report = _make_critic_report(analysis)
        evaluation = FinalEvaluation.aggregate(analysis=analysis, critic_report=report)

        outputs = [
            ("reader", ReaderAgent.__new__(ReaderAgent).to_unified_output(note)),
            ("analyst", AnalystAgent.__new__(AnalystAgent).to_unified_output(analysis, note)),
            ("critic", CriticAgent.__new__(CriticAgent).to_unified_output(report)),
            ("evaluator", EvaluatorAgent.__new__(EvaluatorAgent).to_unified_output(evaluation, analysis, report)),
        ]

        for agent_name, output in outputs:
            assert "evidence_list" in output, f"{agent_name} 缺少 evidence_list 字段"
            assert isinstance(output["evidence_list"], list), f"{agent_name}.evidence_list 不是列表"
