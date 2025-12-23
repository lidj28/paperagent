"""Analysis and quality control models"""
from datetime import datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class AnalysisDepth(str, Enum):
    """Analysis depth levels"""
    QUICK = "quick"              # 快速浏览：摘要+结论
    STANDARD = "standard"        # 标准分析：+方法+实验
    DEEP = "deep"                # 深度分析：全文+图表+公式
    COMPREHENSIVE = "comprehensive"  # 全面分析：+代码+跨论文对比


class RecommendationLevel(str, Enum):
    """Paper recommendation level"""
    MUST_READ = "must_read"      # 必读
    RECOMMENDED = "recommended"  # 推荐
    OPTIONAL = "optional"        # 可选
    SKIP = "skip"                # 跳过


class QualityScore(BaseModel):
    """Quality scores for a paper - 质量评分"""
    innovation: float = Field(ge=0, le=10, description="创新性 0-10")
    rigor: float = Field(ge=0, le=10, description="严谨性 0-10")
    clarity: float = Field(ge=0, le=10, description="清晰度 0-10")
    impact: float = Field(ge=0, le=10, description="影响力 0-10")

    # Weighted overall score
    @property
    def overall(self) -> float:
        """Calculate weighted overall score"""
        weights = {"innovation": 0.3, "rigor": 0.25, "clarity": 0.2, "impact": 0.25}
        return (
            self.innovation * weights["innovation"] +
            self.rigor * weights["rigor"] +
            self.clarity * weights["clarity"] +
            self.impact * weights["impact"]
        )


class CriticReview(BaseModel):
    """Critic Agent的评审结果 - 质量检验核心"""
    # 评审维度
    assumption_validity: str = ""       # 假设合理性分析
    experimental_rigor: str = ""        # 实验严谨性分析
    conclusion_reliability: str = ""    # 结论可靠性分析
    reproducibility: str = ""           # 可复现性分析

    # 问题标记
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)  # 存疑之处

    # 评分
    reproducibility_score: float = Field(ge=0, le=10, default=5.0)

    # 置信度
    confidence: float = Field(ge=0, le=1, default=0.7)
    needs_human_review: bool = False
    uncertainty_reason: Optional[str] = None


class AnalysisResult(BaseModel):
    """Analysis result with quality metadata"""
    content: str
    confidence: float = Field(ge=0, le=1, description="置信度 0-1")
    uncertainty_reason: Optional[str] = None
    needs_human_review: bool = False

    # Quality flags
    is_verified: bool = False  # 是否经过Critic验证
    verified_by: Optional[str] = None  # 验证者Agent ID
    verified_at: Optional[datetime] = None


class Analysis(BaseModel):
    """Complete paper analysis"""
    paper_id: str
    depth: AnalysisDepth = AnalysisDepth.STANDARD

    # Summary
    executive_summary: str = ""      # 一句话总结
    detailed_summary: str = ""       # 详细摘要

    # Technical analysis
    problem_statement: str = ""      # 解决什么问题
    methodology: str = ""            # 方法描述
    key_innovations: list[str] = Field(default_factory=list)
    technical_details: str = ""

    # Experiment analysis
    datasets: list[str] = Field(default_factory=list)
    baselines: list[str] = Field(default_factory=list)
    main_results: str = ""
    ablation_summary: str = ""

    # Quality assessment - 质量评估
    scores: Optional[QualityScore] = None
    critic_review: Optional[CriticReview] = None  # Critic Agent评审
    recommendation: RecommendationLevel = RecommendationLevel.OPTIONAL

    # Metadata
    analysis_time: float = 0.0       # 分析耗时（秒）
    tokens_used: int = 0
    analyzed_at: datetime = Field(default_factory=datetime.now)

    # Quality control flags
    is_complete: bool = False
    is_reviewed: bool = False        # 是否经过质量审核
    reviewer_notes: str = ""         # 审核备注
