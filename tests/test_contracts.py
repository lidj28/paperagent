"""测试Agent间数据契约 (v2.0)"""
import pytest
from datetime import datetime

from src.models.contracts import (
    # 基础类型
    PaperType,
    ConfidenceSource,
    InnovationType,
    IssueSeverity,
    ClaimStatus,
    RecommendationLevel,
    # Reader契约
    ReadingNote,
    ExtractedClaim,
    ExtractedMethod,
    ExtractedExperiment,
    ExtractedLimitation,
    # Analyst契约
    TechnicalAnalysis,
    DimensionScore,
    InnovationAnalysis,
    RigorAnalysis,
    # Critic契约
    CriticReport,
    CriticIssue,
    ClaimVerification,
    ScoreAdjustment,
    # Evaluator契约
    FinalEvaluation,
    AggregatedScore,
    UserPreferenceAdjustment,
    # 管道
    PipelineStage,
    PipelineContext,
)


class TestReadingNote:
    """测试Reader输出契约"""

    def test_create_basic_reading_note(self):
        """测试创建基础阅读笔记"""
        note = ReadingNote(
            paper_id="arxiv:2401.00001",
            paper_type=PaperType.METHOD,
            title="Test Paper",
            problem_statement="Testing the reading note contract",
            main_contributions=[
                ExtractedClaim(
                    claim="We propose a new method",
                    location="abstract",
                    confidence=ConfidenceSource.EXPLICIT,
                )
            ],
            methodology=ExtractedMethod(
                name="TestMethod",
                description="A test method description",
                components=["component1", "component2"],
            ),
        )

        assert note.paper_id == "arxiv:2401.00001"
        assert note.paper_type == PaperType.METHOD
        assert len(note.main_contributions) == 1
        assert note.extraction_confidence == 0.8  # 默认值

    def test_reading_note_validation(self):
        """测试阅读笔记验证"""
        # 必须有至少一个贡献
        with pytest.raises(ValueError):
            ReadingNote(
                paper_id="test",
                paper_type=PaperType.METHOD,
                title="Test",
                problem_statement="Test",
                main_contributions=[],  # 空列表应该失败
                methodology=ExtractedMethod(
                    name="Test",
                    description="Test",
                ),
            )

    def test_to_analyst_input(self):
        """测试转换为Analyst输入格式"""
        note = ReadingNote(
            paper_id="test:001",
            paper_type=PaperType.EMPIRICAL,
            title="Empirical Study",
            problem_statement="Study X",
            main_contributions=[
                ExtractedClaim(claim="Finding 1", location="sec 3"),
            ],
            methodology=ExtractedMethod(
                name="Survey",
                description="Survey methodology",
            ),
            experiments=ExtractedExperiment(
                datasets=["Dataset A", "Dataset B"],
                baselines=["Baseline 1"],
                metrics=["Accuracy", "F1"],
            ),
        )

        analyst_input = note.to_analyst_input()

        assert analyst_input["paper_id"] == "test:001"
        assert analyst_input["paper_type"] == "empirical"
        assert "Finding 1" in analyst_input["contributions"]
        assert analyst_input["experiments"]["datasets"] == ["Dataset A", "Dataset B"]


class TestTechnicalAnalysis:
    """测试Analyst输出契约"""

    def test_create_technical_analysis(self):
        """测试创建技术分析"""
        analysis = TechnicalAnalysis(
            paper_id="test:001",
            paper_type=PaperType.METHOD,
            reading_note_id="test:001_note",
            innovation=InnovationAnalysis(
                innovation_type=InnovationType.MAJOR_IMPROVEMENT,
                novelty_description="This paper proposes significant improvements to existing methods by introducing a novel attention mechanism that reduces computational complexity while maintaining accuracy.",
                technical_novelty=["New attention mechanism"],
                conceptual_novelty=["New training paradigm"],
            ),
            rigor=RigorAnalysis(
                experimental_design_quality="Well-designed experiments",
                baseline_fairness=True,
                ablation_completeness=True,
                statistical_validity=True,
                reproducibility_assessment="Code available",
            ),
            technical_depth="This paper presents a detailed technical analysis of the proposed method. The core innovation lies in the novel attention mechanism that reduces computational complexity from O(n^2) to O(n log n). The method is validated on multiple benchmarks.",
            scores={
                "innovation": DimensionScore(
                    dimension="innovation",
                    score=7.5,
                    reasoning="Novel approach with clear improvements over baselines, introducing a new paradigm for attention computation",
                ),
                "rigor": DimensionScore(
                    dimension="rigor",
                    score=8.0,
                    reasoning="Comprehensive experiments with proper baselines, including statistical significance tests and ablation studies",
                ),
            },
        )

        assert analysis.paper_id == "test:001"
        assert analysis.innovation.innovation_type == InnovationType.MAJOR_IMPROVEMENT
        assert analysis.scores["innovation"].score == 7.5
        assert not analysis.needs_critic_review  # 置信度默认0.8，不触发

    def test_weighted_score_calculation(self):
        """测试加权分数计算"""
        analysis = TechnicalAnalysis(
            paper_id="test",
            paper_type=PaperType.METHOD,
            reading_note_id="test_note",
            innovation=InnovationAnalysis(
                innovation_type=InnovationType.INCREMENTAL,
                novelty_description="Incremental improvements to the method with minor modifications to the existing architecture that provide marginal performance gains.",
            ),
            rigor=RigorAnalysis(
                experimental_design_quality="Adequate",
                baseline_fairness=True,
                ablation_completeness=False,
                statistical_validity=True,
                reproducibility_assessment="Partial",
            ),
            technical_depth="Analysis text covering the technical approach in detail. The method introduces modifications to existing architectures with proper experimental validation on standard benchmarks.",
            scores={
                "innovation": DimensionScore(dimension="innovation", score=6.0, reasoning="Incremental work with minor novelty contributions"),
                "rigor": DimensionScore(dimension="rigor", score=7.0, reasoning="Good experiments with proper baselines and metrics"),
                "clarity": DimensionScore(dimension="clarity", score=8.0, reasoning="Clear writing with well-organized structure"),
                "impact": DimensionScore(dimension="impact", score=5.0, reasoning="Limited impact on the broader research community"),
                "practicality": DimensionScore(dimension="practicality", score=7.0, reasoning="Practical implementation with code available"),
            },
        )

        # 权重: innovation=0.25, rigor=0.25, clarity=0.15, impact=0.20, practicality=0.15
        # (6*0.25 + 7*0.25 + 8*0.15 + 5*0.20 + 7*0.15) / 1.0 = 6.5
        assert abs(analysis.weighted_score - 6.5) < 0.01

    def test_auto_trigger_critic(self):
        """测试低置信度自动触发Critic"""
        analysis = TechnicalAnalysis(
            paper_id="test",
            paper_type=PaperType.METHOD,
            reading_note_id="test_note",
            innovation=InnovationAnalysis(
                innovation_type=InnovationType.INCREMENTAL,
                novelty_description="Test description for innovation analysis that provides detailed explanation of the incremental improvements made.",
            ),
            rigor=RigorAnalysis(
                experimental_design_quality="Test",
                baseline_fairness=True,
                ablation_completeness=True,
                statistical_validity=True,
                reproducibility_assessment="Test",
            ),
            technical_depth="Test technical depth analysis that covers all aspects of the proposed method with sufficient detail for proper evaluation and understanding.",
            scores={
                "innovation": DimensionScore(
                    dimension="innovation",
                    score=5.0,
                    reasoning="Test reasoning for score with adequate detail",
                    confidence=0.5,  # 低置信度
                ),
            },
            analysis_confidence=0.6,  # 低于0.7
        )

        # 低置信度应该自动触发Critic
        assert analysis.needs_critic_review


class TestFinalEvaluation:
    """测试Evaluator输出契约"""

    def test_aggregate_evaluation(self):
        """测试评估聚合"""
        # 创建Analyst分析
        analysis = TechnicalAnalysis(
            paper_id="test",
            paper_type=PaperType.METHOD,
            reading_note_id="test_note",
            innovation=InnovationAnalysis(
                innovation_type=InnovationType.MAJOR_IMPROVEMENT,
                novelty_description="Major improvements description that provides detailed analysis of the significant technical contributions made by this paper.",
            ),
            rigor=RigorAnalysis(
                experimental_design_quality="Good",
                baseline_fairness=True,
                ablation_completeness=True,
                statistical_validity=True,
                reproducibility_assessment="Reproducible",
            ),
            technical_depth="Technical details covering all aspects of the proposed method with comprehensive analysis of the algorithm design and implementation.",
            scores={
                "innovation": DimensionScore(dimension="innovation", score=8.0, reasoning="Good innovation with novel approach"),
                "rigor": DimensionScore(dimension="rigor", score=7.0, reasoning="Solid experiments with proper baselines"),
                "clarity": DimensionScore(dimension="clarity", score=8.0, reasoning="Clear paper with good structure"),
                "impact": DimensionScore(dimension="impact", score=7.0, reasoning="Good potential for research impact"),
                "practicality": DimensionScore(dimension="practicality", score=6.0, reasoning="Usable with some modifications"),
            },
        )

        # 创建Critic报告
        critic = CriticReport(
            paper_id="test",
            analysis_id="test_analysis",
            issues=[
                CriticIssue(
                    dimension="rigor",
                    severity=IssueSeverity.MINOR,
                    description="Minor issue with baseline selection",
                ),
            ],
            score_adjustments=[
                ScoreAdjustment(
                    dimension="rigor",
                    original_score=7.0,
                    suggested_score=6.5,
                    adjustment_reason="Baseline comparison could be more comprehensive",
                ),
            ],
            analysis_quality="good",
        )

        # 聚合评估
        evaluation = FinalEvaluation.aggregate(
            analysis=analysis,
            critic_report=critic,
        )

        assert evaluation.paper_id == "test"
        assert evaluation.analysis_id == "test_analysis"
        assert evaluation.critic_report_id == "test_critic"
        assert evaluation.final_score > 0
        assert evaluation.recommendation in RecommendationLevel


class TestDimensionScore:
    """测试维度评分"""

    def test_score_validation(self):
        """测试评分范围验证"""
        # 有效评分
        score = DimensionScore(
            dimension="innovation",
            score=7.5,
            reasoning="This is a valid reasoning with enough characters",
        )
        assert score.score == 7.5

        # 评分超出范围应该失败
        with pytest.raises(ValueError):
            DimensionScore(
                dimension="innovation",
                score=11.0,  # 超出1-10范围
                reasoning="Test reasoning",
            )

    def test_reasoning_validation(self):
        """测试评分理由最小长度"""
        with pytest.raises(ValueError):
            DimensionScore(
                dimension="innovation",
                score=7.0,
                reasoning="short",  # 少于20字符
            )

    def test_auto_level(self):
        """测试自动评分等级"""
        score = DimensionScore(
            dimension="innovation",
            score=9.5,
            reasoning="This is an exceptional score reasoning with sufficient detail",
        )
        assert score.level == "exceptional"

        score2 = DimensionScore(
            dimension="rigor",
            score=7.5,
            reasoning="This is a strong score reasoning text with explanation",
        )
        assert score2.level == "strong"


class TestPipelineContext:
    """测试管道上下文"""

    def test_pipeline_context_flow(self):
        """测试管道上下文流转"""
        context = PipelineContext(
            paper_id="test:001",
            current_stage=PipelineStage.READ,
        )

        assert context.paper_id == "test:001"
        assert context.current_stage == PipelineStage.READ
        assert not context.has_fatal_error

        # 记录错误
        context.record_error(PipelineStage.READ, "Test error", recoverable=True)
        assert len(context.errors) == 1
        assert not context.has_fatal_error  # 可恢复错误

        # 记录不可恢复错误
        context.record_error(PipelineStage.ANALYZE, "Fatal error", recoverable=False)
        assert context.has_fatal_error

    def test_stage_advancement(self):
        """测试阶段推进"""
        context = PipelineContext(
            paper_id="test",
            current_stage=PipelineStage.READ,
        )

        context.advance_to(PipelineStage.ANALYZE)
        assert context.current_stage == PipelineStage.ANALYZE

        context.advance_to(PipelineStage.EVALUATE)
        assert context.current_stage == PipelineStage.EVALUATE


class TestErrorHandling:
    """测试错误处理机制"""

    def test_error_handler_creation(self):
        """测试错误处理器创建"""
        from src.services.error_handling import (
            ErrorHandler,
            ErrorCategory,
            ErrorSeverity,
            get_error_handler,
        )

        handler = get_error_handler()
        assert handler is not None

        error = handler.create_error(
            category=ErrorCategory.VALIDATION_ERROR,
            message="Test validation error",
            severity=ErrorSeverity.WARNING,
        )

        assert error.category == ErrorCategory.VALIDATION_ERROR
        assert error.severity == ErrorSeverity.WARNING
        assert "Test validation error" in error.message

    def test_result_wrapper(self):
        """测试Result包装器"""
        from src.services.error_handling import Result, AgentError, ErrorCategory, ErrorSeverity

        # 成功结果
        success = Result.ok({"data": "test"})
        assert success.success
        assert success.value == {"data": "test"}
        assert success.unwrap() == {"data": "test"}

        # 错误结果
        error = AgentError(
            error_id="test",
            category=ErrorCategory.AGENT_ERROR,
            severity=ErrorSeverity.ERROR,
            message="Test error",
        )
        failure = Result.err(error)
        assert not failure.success
        assert failure.error == error
        assert failure.unwrap_or({"default": True}) == {"default": True}


class TestPipeline:
    """测试管道服务"""

    def test_pipeline_creation(self):
        """测试管道创建"""
        from src.services.pipeline import (
            PaperAnalysisPipeline,
            PipelineConfig,
            get_pipeline,
        )

        pipeline = get_pipeline()
        assert pipeline is not None

        # 自定义配置
        config = PipelineConfig(
            enable_critic=False,
            critic_threshold=0.8,
            max_retries=5,
        )
        custom_pipeline = PaperAnalysisPipeline(config)
        assert custom_pipeline.config.enable_critic is False
        assert custom_pipeline.config.critic_threshold == 0.8


class TestContractIntegration:
    """测试契约模型集成"""

    def test_full_data_flow(self):
        """测试完整数据流"""
        # 1. 创建ReadingNote (Reader输出)
        note = ReadingNote(
            paper_id="integration:001",
            paper_type=PaperType.METHOD,
            title="Integration Test Paper",
            problem_statement="Testing the full data flow",
            main_contributions=[
                ExtractedClaim(claim="Contribution 1", location="abstract"),
            ],
            methodology=ExtractedMethod(
                name="TestMethod",
                description="Description of the test method",
            ),
            extraction_confidence=0.85,
        )

        # 2. 创建TechnicalAnalysis (Analyst输出)
        analysis = TechnicalAnalysis(
            paper_id=note.paper_id,
            paper_type=note.paper_type,
            reading_note_id=f"{note.paper_id}_note",
            innovation=InnovationAnalysis(
                innovation_type=InnovationType.INCREMENTAL,
                novelty_description="Incremental improvement to existing methods with novel contributions to the field of machine learning and natural language processing.",
            ),
            rigor=RigorAnalysis(
                experimental_design_quality="Good",
                baseline_fairness=True,
                ablation_completeness=True,
                statistical_validity=True,
                reproducibility_assessment="Code available",
            ),
            technical_depth="Detailed analysis of the technical approach covering the algorithm design, implementation details, and experimental validation across multiple datasets and benchmarks.",
            scores={
                "innovation": DimensionScore(
                    dimension="innovation",
                    score=6.0,
                    reasoning="Incremental but solid improvement over existing methods",
                ),
                "rigor": DimensionScore(
                    dimension="rigor",
                    score=7.5,
                    reasoning="Well-designed experiments with proper baselines",
                ),
            },
            analysis_confidence=0.8,
        )

        # 3. 创建FinalEvaluation (Evaluator输出)
        evaluation = FinalEvaluation.aggregate(analysis=analysis)

        # 验证数据流完整性
        assert evaluation.paper_id == note.paper_id
        assert evaluation.analysis_id == f"{note.paper_id}_analysis"
        assert evaluation.final_score > 0
        assert evaluation.recommendation in RecommendationLevel

        # 验证评分来源可追踪
        for dim, agg_score in evaluation.aggregated_scores.items():
            assert agg_score.original_score > 0
            assert len(agg_score.score_sources) > 0


# =============================================================================
# v2.1 新增测试：结构化证据模型
# =============================================================================

class TestEvidence:
    """测试结构化证据模型 (v2.1)"""

    def test_create_basic_evidence(self):
        """测试创建基础证据"""
        from src.models.contracts import Evidence, EvidenceType, EvidenceLocation

        evidence = Evidence(
            content="Table 1 shows 5.2% improvement over baseline",
            evidence_type=EvidenceType.TABLE,
            location=EvidenceLocation(
                page_index=5,
                section="4.1 Main Results",
            ),
            confidence=0.95,
            snippet="Accuracy: 89.3% (+5.2%)",
        )

        assert evidence.content == "Table 1 shows 5.2% improvement over baseline"
        assert evidence.evidence_type == EvidenceType.TABLE
        assert evidence.location.page_index == 5
        assert evidence.location.section == "4.1 Main Results"
        assert evidence.confidence == 0.95
        assert evidence.has_location()

    def test_evidence_without_location(self):
        """测试无位置信息的证据"""
        from src.models.contracts import Evidence, EvidenceType

        evidence = Evidence(
            content="The method outperforms baselines",
            evidence_type=EvidenceType.TEXT,
        )

        assert not evidence.has_location()
        assert evidence.confidence == 0.8  # 默认值

    def test_evidence_to_simple_str(self):
        """测试证据转字符串"""
        from src.models.contracts import Evidence, EvidenceType, EvidenceLocation

        evidence = Evidence(
            content="Improvement shown in Figure 3",
            evidence_type=EvidenceType.FIGURE,
            location=EvidenceLocation(
                page_index=7,
                section="Experiments",
            ),
        )

        simple_str = evidence.to_simple_str()
        assert "Improvement shown in Figure 3" in simple_str
        assert "Experiments" in simple_str
        assert "p.8" in simple_str  # page_index 7 -> page 8 (1-based)

    def test_evidence_location_to_citation(self):
        """测试证据位置转 Citation 格式"""
        from src.models.contracts import EvidenceLocation

        location = EvidenceLocation(
            page_index=3,
            section="Methods",
            bbox={"x0": 0.1, "y0": 0.2, "x1": 0.9, "y1": 0.3},
            element_id="el_abc123",
        )

        citation_dict = location.to_citation_dict()
        assert citation_dict["page_index"] == 3
        assert citation_dict["section"] == "Methods"
        assert citation_dict["bbox"]["x0"] == 0.1
        assert citation_dict["element_id"] == "el_abc123"


class TestEvidenceCollection:
    """测试证据集合 (v2.1)"""

    def test_collection_operations(self):
        """测试集合操作"""
        from src.models.contracts import (
            Evidence, EvidenceType, EvidenceLocation, EvidenceCollection
        )

        collection = EvidenceCollection()

        # 添加证据
        collection.add(Evidence(
            content="Table evidence",
            evidence_type=EvidenceType.TABLE,
            location=EvidenceLocation(section="Results"),
            confidence=0.9,
        ))
        collection.add(Evidence(
            content="Figure evidence",
            evidence_type=EvidenceType.FIGURE,
            location=EvidenceLocation(section="Results"),
            confidence=0.7,
        ))
        collection.add(Evidence(
            content="Text evidence",
            evidence_type=EvidenceType.TEXT,
            location=EvidenceLocation(section="Methods"),
            confidence=0.85,
        ))

        assert collection.count == 3

        # 按类型筛选
        tables = collection.by_type(EvidenceType.TABLE)
        assert len(tables) == 1
        assert tables[0].content == "Table evidence"

        # 按章节筛选
        results = collection.by_section("Results")
        assert len(results) == 2

        # 高置信度筛选
        high_conf = collection.high_confidence(0.8)
        assert len(high_conf) == 2

        # 转字符串列表
        str_list = collection.to_string_list()
        assert len(str_list) == 3


class TestDimensionScoreEvidence:
    """测试 DimensionScore 的证据支持 (v2.1)"""

    def test_dimension_score_with_string_evidence(self):
        """测试字符串证据（向后兼容）"""
        from src.models.contracts import DimensionScore

        score = DimensionScore(
            dimension="innovation",
            score=7.5,
            reasoning="Novel approach with clear improvements",
            evidence=["Section 3.1 describes the method", "Table 1 shows results"],
        )

        assert len(score.evidence) == 2
        strings = score.get_evidence_strings()
        assert "Section 3.1 describes the method" in strings

    def test_dimension_score_with_structured_evidence(self):
        """测试结构化证据"""
        from src.models.contracts import DimensionScore, Evidence, EvidenceType, EvidenceLocation

        score = DimensionScore(
            dimension="rigor",
            score=8.0,
            reasoning="Comprehensive experiments with proper baselines",
            evidence=[
                Evidence(
                    content="Ablation study in Table 2",
                    evidence_type=EvidenceType.TABLE,
                    location=EvidenceLocation(page_index=6, section="4.2 Ablation"),
                    confidence=0.95,
                ),
                "Additional baseline comparison",  # 混合使用
            ],
        )

        assert len(score.evidence) == 2

        # 获取结构化证据
        structured = score.get_structured_evidence()
        assert len(structured) == 2
        assert structured[0].evidence_type == EvidenceType.TABLE
        assert structured[1].source == "legacy_string"  # 自动转换的标记

        # 获取字符串列表
        strings = score.get_evidence_strings()
        assert len(strings) == 2


class TestExtractedClaimEvidence:
    """测试 ExtractedClaim 的证据支持 (v2.1)"""

    def test_extracted_claim_with_evidence(self):
        """测试带结构化证据的声称"""
        from src.models.contracts import (
            ExtractedClaim, ConfidenceSource,
            Evidence, EvidenceType, EvidenceLocation
        )

        claim = ExtractedClaim(
            claim="Our method achieves state-of-the-art results",
            location="Abstract",
            confidence=ConfidenceSource.EXPLICIT,
            evidence=Evidence(
                content="SOTA claim in abstract",
                evidence_type=EvidenceType.TEXT,
                location=EvidenceLocation(page_index=0, section="Abstract"),
                confidence=0.95,
            ),
        )

        assert claim.evidence is not None
        assert claim.evidence.evidence_type == EvidenceType.TEXT
        evidence = claim.get_evidence_or_simple()
        assert evidence.location.section == "Abstract"

    def test_extracted_claim_auto_convert(self):
        """测试无证据时自动转换"""
        from src.models.contracts import ExtractedClaim, ConfidenceSource, EvidenceType

        claim = ExtractedClaim(
            claim="Novel contribution",
            location="Section 1",
            confidence=ConfidenceSource.INFERRED,
        )

        # 自动从 location 构造证据
        evidence = claim.get_evidence_or_simple()
        assert evidence.content == "Novel contribution"
        assert evidence.evidence_type == EvidenceType.TEXT
        assert evidence.location.section == "Section 1"
        assert evidence.confidence == 0.5  # INFERRED -> 0.5


class TestCriticIssueEvidence:
    """测试 CriticIssue 的证据支持 (v2.1)"""

    def test_critic_issue_with_evidence(self):
        """测试带结构化证据的问题"""
        from src.models.contracts import (
            CriticIssue, IssueSeverity,
            Evidence, EvidenceType, EvidenceLocation
        )

        issue = CriticIssue(
            dimension="rigor",
            severity=IssueSeverity.MAJOR,
            description="Missing comparison with recent baseline XYZ",
            evidence=Evidence(
                content="Table 1 lacks XYZ baseline",
                evidence_type=EvidenceType.TABLE,
                location=EvidenceLocation(page_index=5, section="4.1 Main Results"),
            ),
            suggestion="Add comparison with XYZ method",
        )

        assert isinstance(issue.evidence, Evidence)
        assert issue.get_evidence_str() == "Table 1 lacks XYZ baseline [4.1 Main Results, p.6]"

    def test_critic_issue_string_evidence(self):
        """测试字符串证据（向后兼容）"""
        from src.models.contracts import CriticIssue, IssueSeverity

        issue = CriticIssue(
            dimension="clarity",
            severity=IssueSeverity.MINOR,
            description="Some notation is not clearly defined",
            evidence="Section 2.3 uses undefined symbols",
        )

        assert issue.get_evidence_str() == "Section 2.3 uses undefined symbols"


class TestClaimVerificationEvidence:
    """测试 ClaimVerification 的证据支持 (v2.1)"""

    def test_claim_verification_with_supporting_evidence(self):
        """测试带支持证据的声称验证"""
        from src.models.contracts import (
            ClaimVerification, ClaimStatus,
            Evidence, EvidenceType, EvidenceLocation
        )

        verification = ClaimVerification(
            claim="5% improvement over baseline",
            status=ClaimStatus.VERIFIED,
            verification_notes="Claim verified through Table 1 and Figure 3",
            supporting_evidence=[
                Evidence(
                    content="Table 1 row 3 shows 5.2% gain",
                    evidence_type=EvidenceType.TABLE,
                    location=EvidenceLocation(page_index=5),
                    confidence=0.95,
                ),
                Evidence(
                    content="Figure 3 confirms the trend",
                    evidence_type=EvidenceType.FIGURE,
                    location=EvidenceLocation(page_index=6),
                    confidence=0.9,
                ),
            ],
        )

        assert verification.status == ClaimStatus.VERIFIED
        assert len(verification.supporting_evidence) == 2
        assert verification.supporting_evidence[0].evidence_type == EvidenceType.TABLE

