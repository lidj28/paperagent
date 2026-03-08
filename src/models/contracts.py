"""Agent间数据契约模型 (v2.1)

明确定义每个Agent的输入输出边界，确保：
1. 数据流单向清晰
2. 类型安全
3. 职责边界严格
4. 证据可追溯 (v2.1新增)
5. 评分可解释 (v2.1增强)

使用示例：
```python
from src.models.contracts import ReadingNote, TechnicalAnalysis, FinalEvaluation, Evidence

# Reader 输出
reading_note = ReadingNote(
    paper_id="arxiv:2401.00001",
    paper_type="method",
    ...
)

# Analyst 使用 ReadingNote 作为输入，附带结构化证据
analysis = TechnicalAnalysis.from_reading_note(reading_note, scores={...})

# Evaluator 聚合结果
evaluation = FinalEvaluation.aggregate(analysis, critic_issues=[...])
```

质量指标命名规范（v2.1）：
=============================
每个Agent返回特定的质量指标，命名反映其职责：

| Agent     | 质量指标            | 含义                       |
|-----------|---------------------|----------------------------|
| Reader    | extraction_quality  | 信息提取的完整性（0-1）     |
| Analyst   | analysis_quality    | 技术分析的深度和准确性（0-1）|
| Critic    | review_quality      | 评审的完整性和专业性（0-1） |
| Evaluator | evaluation_quality  | 评估聚合的合理性（0-1）     |

注意：这些指标与用户反馈的quality_score不同。
用户反馈quality_score是用户对整体输出的主观评价，用于学习系统。

v2.1 变更日志（破坏性变更警告）：
================================
1. 新增 EvidenceType 枚举 - 证据类型分类
2. 新增 EvidenceLocation 模型 - 证据位置信息（页码/bbox/章节）
3. 新增 Evidence 模型 - 结构化证据，支持图表/版面信息
4. 新增 EvidenceCollection 模型 - 证据集合工具类
5. ExtractedClaim.evidence: 新增可选字段 Optional[Evidence]
6. DimensionScore.evidence: list[str] → list[Evidence | str]（向后兼容）
7. CriticIssue.evidence: str → Evidence | str（向后兼容）
8. ClaimVerification: 新增 supporting_evidence 字段

向后兼容说明：
- DimensionScore/CriticIssue 的 evidence 字段同时接受字符串和 Evidence 对象
- 提供 get_evidence_strings() 等方法用于向后兼容的字符串输出
- 旧代码无需修改即可正常运行，但建议逐步迁移到 Evidence 对象
"""

from datetime import datetime
from typing import Any, Optional, Literal
from enum import Enum
from pydantic import BaseModel, Field, field_validator, model_validator


# =============================================================================
# 基础类型定义
# =============================================================================

class PaperType(str, Enum):
    """论文类型分类"""
    METHOD = "method"           # 方法论文 - 提出新算法/模型
    SYSTEM = "system"           # 系统论文 - 构建完整系统
    EMPIRICAL = "empirical"     # 实验论文 - 实验研究/比较
    SURVEY = "survey"           # 综述论文 - 领域回顾
    THEORY = "theory"           # 理论论文 - 数学证明/理论分析
    BENCHMARK = "benchmark"     # 基准论文 - 数据集/评测
    POSITION = "position"       # 观点论文 - 立场/讨论


class ConfidenceSource(str, Enum):
    """信息可信度来源"""
    EXPLICIT = "explicit"       # 论文明确陈述
    INFERRED = "inferred"       # 从上下文推断
    UNCERTAIN = "uncertain"     # 不确定/缺失


class InnovationType(str, Enum):
    """创新类型"""
    PARADIGM_SHIFT = "paradigm_shift"     # 范式突破
    MAJOR_IMPROVEMENT = "major_improvement"  # 重要改进
    INCREMENTAL = "incremental"           # 增量改进
    COMBINATION = "combination"           # 组合创新
    APPLICATION = "application"           # 应用拓展


class IssueSeverity(str, Enum):
    """问题严重程度"""
    CRITICAL = "critical"       # 致命问题，结论不可信
    MAJOR = "major"             # 重要问题，显著影响结论
    MINOR = "minor"             # 小问题，不影响主要结论


class ClaimStatus(str, Enum):
    """声称验证状态"""
    VERIFIED = "verified"               # 完全验证
    PARTIALLY_VERIFIED = "partially"    # 部分验证
    UNVERIFIED = "unverified"           # 未验证
    CONTRADICTED = "contradicted"       # 被反驳


class RecommendationLevel(str, Enum):
    """推荐级别"""
    MUST_READ = "must_read"         # 必读
    RECOMMENDED = "recommended"      # 推荐
    OPTIONAL = "optional"           # 可选
    SKIP = "skip"                   # 跳过


class EvidenceType(str, Enum):
    """证据类型 (v2.1新增)"""
    TEXT = "text"               # 文本段落
    TABLE = "table"             # 表格
    FIGURE = "figure"           # 图表
    FORMULA = "formula"         # 公式
    CODE = "code"               # 代码块
    CITATION = "citation"       # 引用
    SECTION = "section"         # 章节标题


# =============================================================================
# 证据结构 (v2.1新增) - 支持图表/版面信息的可追溯证据
# =============================================================================

class EvidenceLocation(BaseModel):
    """证据位置信息

    支持与 document_contracts.py 的 BBox/Citation 集成。
    """
    # 页面位置
    page_index: Optional[int] = Field(
        default=None,
        ge=0,
        description="页码 (0-based)，可选"
    )

    # 章节位置
    section: Optional[str] = Field(
        default=None,
        description="章节名称/编号，如 'Section 3.2' 或 'Experiments'"
    )

    # 归一化边界框 (与 document_contracts.BBox 兼容)
    bbox: Optional[dict[str, float]] = Field(
        default=None,
        description="归一化边界框 {x0, y0, x1, y1}，值在 [0,1] 范围内"
    )

    # 元素引用
    element_id: Optional[str] = Field(
        default=None,
        description="关联的 DocumentElement ID (el_<hash>)"
    )

    # 文本位置（用于无版面信息时的回溯）
    char_start: Optional[int] = Field(
        default=None,
        description="在全文中的起始字符位置"
    )
    char_end: Optional[int] = Field(
        default=None,
        description="在全文中的结束字符位置"
    )

    def to_citation_dict(self) -> dict[str, Any]:
        """转换为 Citation 兼容格式"""
        return {
            "page_index": self.page_index,
            "section": self.section,
            "bbox": self.bbox,
            "element_id": self.element_id,
        }


class Evidence(BaseModel):
    """结构化证据 (v2.1新增)

    用于支持评分可解释、证据可追溯的分析链路。
    每个证据必须包含：内容、类型、位置信息。

    示例：
    ```python
    evidence = Evidence(
        content="Table 1 shows 5.2% improvement over baseline",
        evidence_type=EvidenceType.TABLE,
        location=EvidenceLocation(page_index=5, section="4.1 Main Results"),
        confidence=0.95,
        snippet="Accuracy: 89.3% (+5.2%)",
    )
    ```
    """
    # 必填：证据内容
    content: str = Field(
        min_length=5,
        description="证据内容描述（必填，至少5字符）"
    )

    # 必填：证据类型
    evidence_type: EvidenceType = Field(
        default=EvidenceType.TEXT,
        description="证据类型"
    )

    # 位置信息（强烈建议提供）
    location: Optional[EvidenceLocation] = Field(
        default=None,
        description="证据位置信息（建议提供以支持回跳）"
    )

    # 置信度
    confidence: float = Field(
        ge=0.0, le=1.0,
        default=0.8,
        description="证据可靠性置信度 (0-1)"
    )

    # 原文片段（用于验证）
    snippet: Optional[str] = Field(
        default=None,
        max_length=500,
        description="原文片段（最多500字符，用于漂移检测）"
    )

    # 来源标记
    source: Optional[str] = Field(
        default=None,
        description="证据来源，如 'reader' / 'analyst' / 'user'"
    )

    def has_location(self) -> bool:
        """是否有位置信息"""
        if self.location is None:
            return False
        return (
            self.location.page_index is not None or
            self.location.section is not None or
            self.location.element_id is not None
        )

    def to_simple_str(self) -> str:
        """转换为简单字符串（向后兼容）"""
        loc_str = ""
        if self.location:
            parts = []
            if self.location.section:
                parts.append(self.location.section)
            if self.location.page_index is not None:
                parts.append(f"p.{self.location.page_index + 1}")
            if parts:
                loc_str = f" [{', '.join(parts)}]"
        return f"{self.content}{loc_str}"


class EvidenceCollection(BaseModel):
    """证据集合 (v2.1新增)

    用于聚合多个证据，支持按类型/章节分组。
    """
    evidences: list[Evidence] = Field(default_factory=list)

    def add(self, evidence: Evidence) -> None:
        """添加证据"""
        self.evidences.append(evidence)

    def by_type(self, evidence_type: EvidenceType) -> list[Evidence]:
        """按类型筛选"""
        return [e for e in self.evidences if e.evidence_type == evidence_type]

    def by_section(self, section: str) -> list[Evidence]:
        """按章节筛选"""
        return [
            e for e in self.evidences
            if e.location and e.location.section and section.lower() in e.location.section.lower()
        ]

    def high_confidence(self, threshold: float = 0.8) -> list[Evidence]:
        """筛选高置信度证据"""
        return [e for e in self.evidences if e.confidence >= threshold]

    def to_string_list(self) -> list[str]:
        """转换为字符串列表（向后兼容）"""
        return [e.to_simple_str() for e in self.evidences]

    @property
    def count(self) -> int:
        return len(self.evidences)


# =============================================================================
# Reader 输出契约 - 纯事实提取，禁止评价
# =============================================================================

class ExtractedClaim(BaseModel):
    """提取的声称 (v2.1增强)

    v2.1变更：增加 evidence 字段支持结构化证据
    """
    claim: str = Field(description="声称内容")
    location: str = Field(description="论文中的位置（如 'abstract', 'Section 3'）")
    confidence: ConfidenceSource = Field(default=ConfidenceSource.EXPLICIT)

    # v2.1新增：结构化证据（可选，用于更精确的位置追溯）
    evidence: Optional[Evidence] = Field(
        default=None,
        description="结构化证据（可选，包含页码/bbox等详细位置）"
    )

    def get_evidence_or_simple(self) -> Evidence:
        """获取证据对象，如无则从 location 构造"""
        if self.evidence:
            return self.evidence
        return Evidence(
            content=self.claim,
            evidence_type=EvidenceType.TEXT,
            location=EvidenceLocation(section=self.location),
            confidence=0.8 if self.confidence == ConfidenceSource.EXPLICIT else 0.5,
        )


class ExtractedMethod(BaseModel):
    """提取的方法信息"""
    name: str = Field(description="方法名称")
    description: str = Field(description="方法描述")
    components: list[str] = Field(default_factory=list, description="核心组件")
    novelty_claims: list[ExtractedClaim] = Field(default_factory=list)


class ExtractedExperiment(BaseModel):
    """提取的实验信息"""
    datasets: list[str] = Field(default_factory=list)
    baselines: list[str] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    main_results: dict[str, Any] = Field(default_factory=dict)
    ablation_studies: list[str] = Field(default_factory=list)


class ExtractedLimitation(BaseModel):
    """提取的局限性"""
    description: str
    acknowledged_by_authors: bool = Field(default=True)
    location: str = Field(default="")


class ReadingNote(BaseModel):
    """Reader输出契约 - 纯事实提取

    职责：提取论文说了什么（WHAT）
    禁止：任何主观评价、评分、推荐

    这个模型是Analyst的输入，必须保持客观事实性。
    """
    paper_id: str = Field(description="论文ID")
    paper_type: PaperType = Field(description="论文类型")

    # 基础信息
    title: str = Field(description="标题")
    authors: list[str] = Field(default_factory=list)
    venue: str = Field(default="")
    published_date: Optional[str] = None

    # 核心提取
    problem_statement: str = Field(description="研究问题陈述")
    main_contributions: list[ExtractedClaim] = Field(
        default_factory=list,
        description="主要贡献声称（作者自述）"
    )
    methodology: ExtractedMethod = Field(description="方法论信息")
    experiments: Optional[ExtractedExperiment] = None

    # 论文自述信息
    claimed_improvements: list[ExtractedClaim] = Field(default_factory=list)
    acknowledged_limitations: list[ExtractedLimitation] = Field(default_factory=list)
    future_work: list[str] = Field(default_factory=list)

    # 相关工作
    key_references: list[str] = Field(
        default_factory=list,
        description="关键引用（论文自己认为重要的）"
    )
    compared_methods: list[str] = Field(default_factory=list)

    # 图表引用（LLM 提取的图表位置信息）
    figure_references: list[dict[str, Any]] = Field(
        default_factory=list,
        description="图表引用：[{figure_id, page, description}]"
    )

    # 补充信息
    code_available: bool = Field(default=False)
    code_url: Optional[str] = None
    data_available: bool = Field(default=False)

    @field_validator("code_available", "data_available", mode="before")
    @classmethod
    def _coerce_bool(cls, v):
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            return v.lower() in ("true", "yes", "1")
        return bool(v) if v is not None else False

    # 提取元信息
    extraction_confidence: float = Field(
        ge=0.0, le=1.0, default=0.8,
        description="信息提取的完整性置信度"
    )
    extraction_notes: list[str] = Field(
        default_factory=list,
        description="提取过程中的注意事项"
    )
    extracted_at: datetime = Field(default_factory=datetime.now)

    @field_validator("main_contributions")
    @classmethod
    def validate_contributions(cls, v):
        """确保至少有一个贡献"""
        if not v:
            raise ValueError("必须提取至少一个主要贡献")
        return v

    def to_analyst_input(self) -> dict[str, Any]:
        """转换为Analyst的输入格式"""
        return {
            "paper_id": self.paper_id,
            "paper_type": self.paper_type.value,
            "title": self.title,
            "problem": self.problem_statement,
            "contributions": [c.claim for c in self.main_contributions],
            "methodology": self.methodology.model_dump(),
            "experiments": self.experiments.model_dump() if self.experiments else None,
            "claimed_improvements": [c.claim for c in self.claimed_improvements],
            "limitations": [l.description for l in self.acknowledged_limitations],
            "has_code": self.code_available,
            "key_references": self.key_references,
        }


# =============================================================================
# Analyst 输出契约 - 技术分析 + 评分
# =============================================================================

class DimensionScore(BaseModel):
    """单维度评分（必须附带理由和证据）(v2.1增强)

    v2.1变更：evidence 支持结构化 Evidence 对象或字符串（向后兼容）
    """
    dimension: Literal["innovation", "rigor", "clarity", "impact", "practicality"]
    score: float = Field(ge=1.0, le=10.0)
    reasoning: str = Field(min_length=20, description="评分理由（必填，至少20字）")

    # v2.1: 支持结构化证据（推荐）或字符串列表（向后兼容）
    evidence: list[Evidence | str] = Field(
        default_factory=list,
        description="论文中的具体证据，支持 Evidence 对象或字符串"
    )
    confidence: float = Field(ge=0.0, le=1.0, default=0.8)

    @property
    def level(self) -> str:
        """评分等级"""
        if self.score >= 9.0:
            return "exceptional"
        elif self.score >= 7.0:
            return "strong"
        elif self.score >= 5.0:
            return "acceptable"
        elif self.score >= 3.0:
            return "weak"
        else:
            return "poor"

    def get_structured_evidence(self) -> list[Evidence]:
        """获取结构化证据列表（自动转换字符串）"""
        result = []
        for e in self.evidence:
            if isinstance(e, Evidence):
                result.append(e)
            elif isinstance(e, str):
                result.append(Evidence(
                    content=e,
                    evidence_type=EvidenceType.TEXT,
                    confidence=0.7,
                    source="legacy_string",
                ))
        return result

    def get_evidence_strings(self) -> list[str]:
        """获取证据字符串列表（向后兼容）"""
        result = []
        for e in self.evidence:
            if isinstance(e, Evidence):
                result.append(e.to_simple_str())
            elif isinstance(e, str):
                result.append(e)
        return result


class InnovationAnalysis(BaseModel):
    """创新性分析"""
    innovation_type: InnovationType
    novelty_description: str = Field(min_length=10, description="创新点描述，至少10个字符")
    technical_novelty: list[str] = Field(default_factory=list)
    conceptual_novelty: list[str] = Field(default_factory=list)
    comparison_to_prior_work: str = Field(default="")


class RigorAnalysis(BaseModel):
    """严谨性分析"""
    experimental_design_quality: str
    baseline_fairness: bool
    ablation_completeness: bool
    statistical_validity: bool
    reproducibility_assessment: str
    issues: list[str] = Field(default_factory=list)


class TechnicalAnalysis(BaseModel):
    """Analyst输出契约 - 技术分析 + 评分

    职责：分析技术原理和创新点（WHY/HOW GOOD）
    这是系统中唯一产生原始评分的地方。
    """
    paper_id: str
    paper_type: PaperType

    # 基于ReadingNote的分析
    reading_note_id: str = Field(description="对应的ReadingNote ID")

    # 创新性分析
    innovation: InnovationAnalysis

    # 技术严谨性分析
    rigor: RigorAnalysis

    # 技术深度分析
    technical_depth: str = Field(min_length=100, description="技术分析详述")
    key_insights: list[str] = Field(default_factory=list)
    potential_issues: list[str] = Field(default_factory=list)

    # 评分（Analyst是唯一的评分来源）
    scores: dict[str, DimensionScore] = Field(
        description="各维度评分，必须包含reasoning"
    )

    # 对比分析
    compared_to: list[dict[str, Any]] = Field(
        default_factory=list,
        description="与类似论文的对比"
    )

    # 元信息
    analysis_confidence: float = Field(ge=0.0, le=1.0, default=0.8)
    needs_critic_review: bool = Field(
        default=False,
        description="是否需要Critic评审（低置信度时自动设置）"
    )
    analyzed_at: datetime = Field(default_factory=datetime.now)

    @model_validator(mode="after")
    def auto_trigger_critic(self):
        """置信度低于0.7自动触发Critic评审"""
        if self.analysis_confidence < 0.7:
            self.needs_critic_review = True
        # 检查是否有低置信度的评分
        for score in self.scores.values():
            if score.confidence < 0.6:
                self.needs_critic_review = True
                break
        return self

    @property
    def weighted_score(self) -> float:
        """加权平均分"""
        weights = {
            "innovation": 0.25,
            "rigor": 0.25,
            "clarity": 0.15,
            "impact": 0.20,
            "practicality": 0.15,
        }
        total_weight = 0.0
        weighted_sum = 0.0
        for dim, score in self.scores.items():
            weight = weights.get(dim, 0.2)
            weighted_sum += score.score * weight
            total_weight += weight
        return weighted_sum / total_weight if total_weight > 0 else 0.0

    def to_critic_input(self) -> dict[str, Any]:
        """转换为Critic的输入格式"""
        return {
            "paper_id": self.paper_id,
            "analysis_summary": self.technical_depth[:500],
            "innovation_claims": self.innovation.model_dump(),
            "rigor_assessment": self.rigor.model_dump(),
            "scores": {k: v.model_dump() for k, v in self.scores.items()},
            "potential_issues": self.potential_issues,
            "confidence": self.analysis_confidence,
        }


# =============================================================================
# Critic 输出契约 - 质量审查
# =============================================================================

class CriticIssue(BaseModel):
    """Critic发现的问题 (v2.1增强)"""
    dimension: str = Field(description="问题所属维度")
    severity: IssueSeverity
    description: str = Field(min_length=20)
    # v2.1: 支持结构化证据或字符串
    evidence: Evidence | str = Field(default="", description="问题证据（支持 Evidence 或字符串）")
    suggestion: Optional[str] = None

    def get_evidence_str(self) -> str:
        """获取证据字符串（向后兼容）"""
        if isinstance(self.evidence, Evidence):
            return self.evidence.to_simple_str()
        return self.evidence


class ClaimVerification(BaseModel):
    """声称验证结果 (v2.1增强)"""
    claim: str
    status: ClaimStatus
    verification_notes: str = Field(default="")
    # v2.1: 支持结构化证据
    contradicting_evidence: Optional[Evidence | str] = None
    supporting_evidence: Optional[list[Evidence]] = Field(
        default=None,
        description="v2.1新增：支持该声称的证据列表"
    )


class ScoreAdjustment(BaseModel):
    """评分调整建议"""
    dimension: str
    original_score: float
    suggested_score: float
    adjustment_reason: str = Field(min_length=20)


class CriticReport(BaseModel):
    """Critic输出契约 - 质量审查报告

    职责：验证Analyst分析的准确性
    不产生新评分，只提供调整建议
    """
    paper_id: str
    analysis_id: str = Field(description="审查的TechnicalAnalysis ID")

    # 问题清单
    issues: list[CriticIssue] = Field(default_factory=list)

    # 声称验证
    claim_verifications: list[ClaimVerification] = Field(default_factory=list)

    # 评分调整建议
    score_adjustments: list[ScoreAdjustment] = Field(default_factory=list)

    # 总体评估
    analysis_quality: Literal["excellent", "good", "acceptable", "poor"]
    major_concerns: list[str] = Field(default_factory=list)
    minor_concerns: list[str] = Field(default_factory=list)

    # 复现性评估
    reproducibility_score: float = Field(ge=0.0, le=1.0, default=0.5)
    reproducibility_notes: str = Field(default="")

    # 元信息
    review_confidence: float = Field(ge=0.0, le=1.0, default=0.8)
    reviewed_at: datetime = Field(default_factory=datetime.now)

    @property
    def has_critical_issues(self) -> bool:
        """是否有致命问题"""
        return any(i.severity == IssueSeverity.CRITICAL for i in self.issues)

    @property
    def total_adjustment(self) -> float:
        """总调整幅度"""
        return sum(
            adj.suggested_score - adj.original_score
            for adj in self.score_adjustments
        )


# =============================================================================
# Evaluator 输出契约 - 纯聚合，不产生新评分
# =============================================================================

class AggregatedScore(BaseModel):
    """聚合后的评分"""
    dimension: str
    original_score: float = Field(description="Analyst原始评分")
    critic_adjustment: float = Field(default=0.0, description="Critic调整")
    user_weight: float = Field(default=1.0, description="用户权重")
    final_score: float = Field(description="最终分数")
    score_sources: list[str] = Field(
        default_factory=list,
        description="评分来源追踪"
    )


class UserPreferenceAdjustment(BaseModel):
    """用户偏好调整"""
    adjustment_type: Literal["domain_match", "recency", "custom"]
    adjustment_value: float
    reason: str


class FinalEvaluation(BaseModel):
    """Evaluator输出契约 - 最终评估

    职责：聚合Analyst评分 + Critic调整 + 用户偏好
    不产生新评分，只做数学聚合
    """
    paper_id: str

    # 来源追踪
    analysis_id: str = Field(description="TechnicalAnalysis ID")
    critic_report_id: Optional[str] = Field(
        default=None,
        description="CriticReport ID（如果经过评审）"
    )

    # 聚合后的评分
    aggregated_scores: dict[str, AggregatedScore] = Field(default_factory=dict)

    # 用户偏好调整
    user_adjustments: list[UserPreferenceAdjustment] = Field(default_factory=list)

    # 最终结果
    final_score: float = Field(ge=1.0, le=10.0)
    recommendation: RecommendationLevel

    # 评分分解
    score_breakdown: dict[str, Any] = Field(
        default_factory=dict,
        description="评分分解详情"
    )

    # 元信息
    evaluation_method: Literal["aggregation", "weighted_average"] = "aggregation"
    evaluated_at: datetime = Field(default_factory=datetime.now)

    @classmethod
    def aggregate(
        cls,
        analysis: TechnicalAnalysis,
        critic_report: Optional[CriticReport] = None,
        user_weights: Optional[dict[str, float]] = None,
        user_preferences: Optional[list[UserPreferenceAdjustment]] = None,
    ) -> "FinalEvaluation":
        """从Analyst分析和Critic报告聚合最终评估

        这是唯一的评分聚合入口，确保评分来源可追踪。
        """
        aggregated_scores = {}
        default_weights = {
            "innovation": 0.25,
            "rigor": 0.25,
            "clarity": 0.15,
            "impact": 0.20,
            "practicality": 0.15,
        }

        # 应用Critic调整
        adjustment_map = {}
        if critic_report:
            for adj in critic_report.score_adjustments:
                adjustment_map[adj.dimension] = adj.suggested_score - adj.original_score

        # 聚合每个维度
        for dim, score in analysis.scores.items():
            critic_adj = adjustment_map.get(dim, 0.0)
            user_w = (user_weights or {}).get(dim, default_weights.get(dim, 0.2))

            aggregated_scores[dim] = AggregatedScore(
                dimension=dim,
                original_score=score.score,
                critic_adjustment=critic_adj,
                user_weight=user_w,
                final_score=min(10.0, max(1.0, score.score + critic_adj)),
                score_sources=[
                    f"Analyst:{score.score:.1f}",
                    f"Critic:{critic_adj:+.1f}" if critic_adj != 0 else "",
                ],
            )

        # 计算最终分数
        total_weight = sum(s.user_weight for s in aggregated_scores.values())
        final_score = sum(
            s.final_score * s.user_weight
            for s in aggregated_scores.values()
        ) / total_weight if total_weight > 0 else 0.0

        # 应用用户偏好调整
        for adj in (user_preferences or []):
            final_score += adj.adjustment_value
        final_score = min(10.0, max(1.0, final_score))

        # 确定推荐级别
        if final_score >= 8.5:
            recommendation = RecommendationLevel.MUST_READ
        elif final_score >= 7.0:
            recommendation = RecommendationLevel.RECOMMENDED
        elif final_score >= 5.0:
            recommendation = RecommendationLevel.OPTIONAL
        else:
            recommendation = RecommendationLevel.SKIP

        return cls(
            paper_id=analysis.paper_id,
            analysis_id=f"{analysis.paper_id}_analysis",
            critic_report_id=f"{analysis.paper_id}_critic" if critic_report else None,
            aggregated_scores=aggregated_scores,
            user_adjustments=user_preferences or [],
            final_score=round(final_score, 2),
            recommendation=recommendation,
            score_breakdown={
                "analyst_weighted": analysis.weighted_score,
                "critic_adjustment_total": sum(adjustment_map.values()),
                "user_adjustment_total": sum(a.adjustment_value for a in (user_preferences or [])),
            },
        )


# =============================================================================
# 数据流管道类型
# =============================================================================

class PipelineStage(str, Enum):
    """管道阶段"""
    TRIAGE = "triage"
    CRAWL = "crawl"
    READ = "read"
    ANALYZE = "analyze"
    CRITIQUE = "critique"
    EVALUATE = "evaluate"
    RECOMMEND = "recommend"
    REPORT = "report"
    PUBLISH = "publish"


class PipelineContext(BaseModel):
    """管道上下文 - 在Agent间传递"""
    paper_id: str
    current_stage: PipelineStage
    started_at: datetime = Field(default_factory=datetime.now)

    # 各阶段输出（类型安全）
    triage_result: Optional["TriageResult"] = None
    reading_note: Optional[ReadingNote] = None
    technical_analysis: Optional[TechnicalAnalysis] = None
    critic_report: Optional[CriticReport] = None
    final_evaluation: Optional[FinalEvaluation] = None
    recommendation: Optional["Recommendation"] = None

    # 错误追踪
    errors: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    def advance_to(self, stage: PipelineStage) -> "PipelineContext":
        """推进到下一阶段"""
        self.current_stage = stage
        return self

    def record_error(self, stage: PipelineStage, error: str, recoverable: bool = True):
        """记录错误"""
        self.errors.append({
            "stage": stage.value,
            "error": error,
            "recoverable": recoverable,
            "timestamp": datetime.now().isoformat(),
        })

    @property
    def has_fatal_error(self) -> bool:
        """是否有不可恢复的错误"""
        return any(not e.get("recoverable", True) for e in self.errors)


# =============================================================================
# Triage 输出契约 - 快速筛选
# =============================================================================

class TriageResult(BaseModel):
    """Triage Agent 输出契约 - 快速筛选结果

    职责：判断论文是否值得深入分析
    模型：HAIKU（快速、低成本）
    """
    paper_id: str
    passed: bool = Field(description="是否通过筛选")
    confidence: float = Field(ge=0.0, le=1.0, description="筛选置信度")
    relevance_score: float = Field(ge=0.0, le=1.0, description="与用户兴趣的相关性")
    reason: str = Field(min_length=10, description="筛选理由")
    preference_match: dict[str, float] = Field(
        default_factory=dict,
        description="各偏好维度匹配度（topic/venue/method等）"
    )
    specter_similarity: Optional[float] = Field(
        default=None,
        description="与用户兴趣论文的 SPECTER2 余弦相似度"
    )
    triaged_at: datetime = Field(default_factory=datetime.now)


# =============================================================================
# Recommender 输出契约 - 推荐生成
# =============================================================================

class Recommendation(BaseModel):
    """Recommender Agent 输出契约 - 推荐结果

    职责：基于完整分析生成个性化推荐
    """
    paper_id: str
    level: RecommendationLevel
    reasoning: str = Field(min_length=20, description="推荐理由")
    related_paper_ids: list[str] = Field(
        default_factory=list,
        description="相关论文 ID 列表"
    )
    research_directions: list[str] = Field(
        default_factory=list,
        description="建议的研究方向"
    )
    personalization_factors: dict[str, str] = Field(
        default_factory=dict,
        description="个性化因素说明（如 topic_match, novelty 等）"
    )
    citation_context: Optional[dict] = Field(
        default=None,
        description="引用图谱上下文"
    )
    novelty_assessment: Optional[str] = Field(
        default=None,
        description="基于学术数据库验证的新颖性评估"
    )
    recommended_at: datetime = Field(default_factory=datetime.now)


# =============================================================================
# 学术数据库查询结果
# =============================================================================

class AcademicDBResult(BaseModel):
    """学术数据库查询结果"""
    source: str = Field(description="数据源: semantic_scholar | openalex | papers_with_code | crossref")
    query: str = Field(description="查询内容")
    results: list[dict] = Field(default_factory=list)
    total_count: int = Field(default=0)
    cached: bool = Field(default=False, description="是否来自缓存")


# =============================================================================
# 类型别名（方便导入）
# =============================================================================

ReaderOutput = ReadingNote
AnalystOutput = TechnicalAnalysis
CriticOutput = CriticReport
EvaluatorOutput = FinalEvaluation
