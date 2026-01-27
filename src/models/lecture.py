"""论文精讲数据模型 (v2.0)

支持:
- quick/deep 两种精读模式
- citations 链接到文档元素 (element_id + bbox)
- 关键图表引用
- 术语表与可复现清单
"""
from datetime import datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class LectureMode(str, Enum):
    """精读模式"""
    QUICK = "quick"  # 摘要 + 贡献点 + 关键图表
    DEEP = "deep"    # 方法细节 + 实验覆盖 + 数学推导


class Citation(BaseModel):
    """引用 - 链接到文档元素"""
    element_id: str = Field(..., description="引用的元素ID")
    page_index: int = Field(0, description="页码 (0-indexed)")
    bbox: Optional[dict] = Field(None, description="边界框 {x0, y0, x1, y1}")
    snippet: Optional[str] = Field(None, description="引用片段")
    snippet_hash: Optional[str] = Field(None, description="片段哈希")


class GlossaryTerm(BaseModel):
    """术语表条目"""
    term: str = Field(..., description="术语")
    definition: str = Field(..., description="定义")
    related_elements: list[str] = Field(default_factory=list, description="相关元素ID")


class MathConcept(BaseModel):
    """数学概念"""
    name: str = Field(..., description="概念名称")
    definition: str = Field(..., description="定义")
    formula: Optional[str] = Field(None, description="公式（LaTeX格式）")
    derivation: Optional[str] = Field(None, description="推导过程")
    intuition: str = Field("", description="直觉解释")
    applications: list[str] = Field(default_factory=list, description="应用场景")
    citations: list[Citation] = Field(default_factory=list, description="来源引用")


class LectureSection(BaseModel):
    """精讲章节"""
    id: str = Field(..., description="章节ID")
    title: str = Field(..., description="章节标题")
    content: str = Field(..., description="章节内容（Markdown格式）")
    bullets: list[str] = Field(default_factory=list, description="要点列表")
    math_concepts: list[MathConcept] = Field(default_factory=list, description="涉及的数学概念")
    key_points: list[str] = Field(default_factory=list, description="关键要点")
    citations: list[Citation] = Field(default_factory=list, description="来源引用")
    order: int = Field(..., description="章节顺序")


class LectureOverview(BaseModel):
    """精读概览"""
    one_sentence: str = Field("", description="一句话总结")
    who_should_read: list[str] = Field(default_factory=list, description="适合阅读人群")
    prerequisites: list[str] = Field(default_factory=list, description="前置知识")
    risks: list[str] = Field(default_factory=list, description="风险/局限性提示")


class LectureReport(BaseModel):
    """精讲报告 (v2.0)"""
    id: str = Field(..., description="报告ID")
    paper_id: str = Field(..., description="论文ID")
    document_id: Optional[str] = Field(None, description="文档ID (解析后)")
    paper_title: str = Field(..., description="论文标题")
    mode: LectureMode = Field(LectureMode.QUICK, description="精读模式")
    overview: Optional[LectureOverview] = Field(None, description="精读概览")
    sections: list[LectureSection] = Field(default_factory=list, description="章节列表")
    key_tables: list[str] = Field(default_factory=list, description="关键表格元素ID")
    key_figures: list[str] = Field(default_factory=list, description="关键图表元素ID")
    glossary: list[GlossaryTerm] = Field(default_factory=list, description="术语表")
    repro_checklist: list[str] = Field(default_factory=list, description="可复现清单")
    summary: str = Field("", description="总结")
    prerequisites: list[str] = Field(default_factory=list, description="前置知识")
    difficulty_level: str = Field("intermediate", description="难度级别")
    estimated_reading_time: int = Field(30, description="预计阅读时间（分钟）")
    math_detail_enabled: bool = Field(False, description="数学推导详细模式")
    created_at: datetime = Field(default_factory=datetime.now)
    status: str = Field("pending", description="状态: pending/generating/completed/failed")


class QAMessage(BaseModel):
    """问答消息"""
    role: str = Field(..., description="角色: user/assistant")
    content: str = Field(..., description="消息内容")
    timestamp: datetime = Field(default_factory=datetime.now)
    references: list[str] = Field(default_factory=list, description="引用的论文段落")


class QASession(BaseModel):
    """问答会话"""
    id: str = Field(..., description="会话ID")
    lecture_id: str = Field(..., description="精讲报告ID")
    messages: list[QAMessage] = Field(default_factory=list, description="消息列表")
    paper_context: str = Field("", description="论文上下文（用于回答问题）")
