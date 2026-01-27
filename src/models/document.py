"""文档解析数据模型

使用 Unstructured 解析 PDF 后的结构化数据模型。

v2.0 新增：
- Evidence: 结构化证据模型（位置/来源/简述/置信度）
- EvidenceType: 证据类型枚举
- EvidenceLocation: 证据位置信息
- EvidenceCollection: 证据集合（用于分析链路）
"""

from datetime import datetime
from enum import Enum
from typing import Any, Optional, Literal
import hashlib

from pydantic import BaseModel, Field, model_validator


class ElementType(str, Enum):
    """文档元素类型"""

    TITLE = "title"
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "list_item"
    TABLE = "table"
    FIGURE = "figure"
    FORMULA = "formula"
    CODE = "code"
    CAPTION = "caption"
    HEADER = "header"
    FOOTER = "footer"
    PAGE_BREAK = "page_break"
    UNKNOWN = "unknown"


class TableData(BaseModel):
    """表格数据"""

    text: str = Field(description="表格纯文本内容")
    html: str | None = Field(default=None, description="HTML格式（保留结构）")
    page: int | None = Field(default=None, description="所在页码")
    caption: str | None = Field(default=None, description="表格标题")
    rows: int | None = Field(default=None, description="行数")
    cols: int | None = Field(default=None, description="列数")

    def to_markdown(self) -> str:
        """转换为 Markdown 格式"""
        caption_line = f"**{self.caption}**\n" if self.caption else ""
        return f"{caption_line}{self.text}"


class FigureData(BaseModel):
    """图表数据"""

    page: int | None = Field(default=None, description="所在页码")
    caption: str | None = Field(default=None, description="图表标题")
    image_path: str | None = Field(default=None, description="图片保存路径")
    image_base64: str | None = Field(default=None, description="Base64编码图片")
    description: str | None = Field(default=None, description="LLM生成的描述")
    figure_type: str | None = Field(default=None, description="图表类型: chart/diagram/photo")


class Section(BaseModel):
    """文档章节"""

    type: ElementType = Field(description="元素类型")
    level: int = Field(default=1, description="标题层级（1-6）")
    content: str = Field(description="文本内容")
    page: int | None = Field(default=None, description="所在页码")
    metadata: dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class ParsedDocument(BaseModel):
    """解析后的结构化文档"""

    # 文档信息
    source_path: str | None = Field(default=None, description="源文件路径")
    page_count: int = Field(default=0, description="总页数")
    char_count: int = Field(default=0, description="总字符数")

    # 结构化内容
    sections: list[Section] = Field(default_factory=list, description="章节列表")
    tables: list[TableData] = Field(default_factory=list, description="表格列表")
    figures: list[FigureData] = Field(default_factory=list, description="图表列表")

    # 原始文本段落（非结构化）
    paragraphs: list[str] = Field(default_factory=list, description="段落列表")

    # 解析元数据
    metadata: dict[str, Any] = Field(default_factory=dict, description="解析元数据")
    parse_strategy: str = Field(default="auto", description="使用的解析策略")
    parse_success: bool = Field(default=True, description="解析是否成功")
    parse_errors: list[str] = Field(default_factory=list, description="解析错误信息")

    @property
    def full_text(self) -> str:
        """获取完整文本（用于LLM分析）"""
        parts = []

        # 添加章节内容
        for section in self.sections:
            if section.type == ElementType.TITLE:
                parts.append(f"# {section.content}")
            elif section.type == ElementType.HEADING:
                prefix = "#" * min(section.level + 1, 6)
                parts.append(f"{prefix} {section.content}")
            else:
                parts.append(section.content)

        # 添加段落
        parts.extend(self.paragraphs)

        return "\n\n".join(parts)

    @property
    def table_count(self) -> int:
        """表格数量"""
        return len(self.tables)

    @property
    def figure_count(self) -> int:
        """图表数量"""
        return len(self.figures)

    def get_tables_text(self) -> str:
        """获取所有表格的文本描述"""
        if not self.tables:
            return ""

        parts = ["## Tables\n"]
        for i, table in enumerate(self.tables, 1):
            caption = table.caption or f"Table {i}"
            parts.append(f"### {caption}")
            parts.append(table.text)
            parts.append("")

        return "\n".join(parts)

    def get_figures_text(self) -> str:
        """获取所有图表的文本描述"""
        if not self.figures:
            return ""

        parts = ["## Figures\n"]
        for i, figure in enumerate(self.figures, 1):
            caption = figure.caption or f"Figure {i}"
            description = figure.description or "(No description available)"
            parts.append(f"### {caption}")
            parts.append(description)
            parts.append("")

        return "\n".join(parts)

    def to_enhanced_text(self) -> str:
        """获取增强文本（包含表格和图表信息）"""
        parts = [self.full_text]

        if self.tables:
            parts.append("\n---\n")
            parts.append(self.get_tables_text())

        if self.figures:
            parts.append("\n---\n")
            parts.append(self.get_figures_text())

        return "\n".join(parts)

    def summary(self) -> dict[str, Any]:
        """获取文档摘要信息"""
        return {
            "page_count": self.page_count,
            "char_count": self.char_count,
            "section_count": len(self.sections),
            "table_count": self.table_count,
            "figure_count": self.figure_count,
            "paragraph_count": len(self.paragraphs),
            "parse_strategy": self.parse_strategy,
            "parse_success": self.parse_success,
        }


# =============================================================================
# 结构化证据模型 (v2.0)
# =============================================================================


class EvidenceType(str, Enum):
    """证据类型"""
    TEXT = "text"           # 文本段落
    TABLE = "table"         # 表格数据
    FIGURE = "figure"       # 图表
    FORMULA = "formula"     # 公式
    CODE = "code"           # 代码块
    CITATION = "citation"   # 引用
    CLAIM = "claim"         # 声称/结论
    RESULT = "result"       # 实验结果
    METHOD = "method"       # 方法描述
    DEFINITION = "definition"  # 定义

    @property
    def priority(self) -> int:
        """证据权重优先级（数值越高越重要）"""
        priority_map = {
            EvidenceType.RESULT: 100,      # 实验结果最重要
            EvidenceType.TABLE: 90,        # 表格数据
            EvidenceType.CLAIM: 85,        # 声称/结论
            EvidenceType.FIGURE: 80,       # 图表
            EvidenceType.FORMULA: 75,      # 公式
            EvidenceType.METHOD: 70,       # 方法描述
            EvidenceType.CODE: 65,         # 代码
            EvidenceType.DEFINITION: 60,   # 定义
            EvidenceType.TEXT: 50,         # 普通文本
            EvidenceType.CITATION: 40,     # 引用
        }
        return priority_map.get(self, 50)


class EvidenceLocation(BaseModel):
    """证据位置信息

    精确定位证据在PDF中的位置，支持高亮回跳。
    """
    page_index: int = Field(ge=0, description="页码 (0-based)")

    # bbox 归一化坐标 (x0, y0, x1, y1 in [0,1])
    bbox: Optional[tuple[float, float, float, float]] = Field(
        default=None,
        description="归一化边界框 (x0, y0, x1, y1)"
    )

    # 章节路径
    section_path: list[str] = Field(
        default_factory=list,
        description="章节路径 (如 ['Introduction', 'Background'])"
    )

    # 文本位置
    char_start: Optional[int] = Field(default=None, description="起始字符位置")
    char_end: Optional[int] = Field(default=None, description="结束字符位置")

    @property
    def location_string(self) -> str:
        """人类可读的位置描述"""
        parts = [f"Page {self.page_index + 1}"]
        if self.section_path:
            parts.append(" > ".join(self.section_path))
        return " | ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        return {
            "page_index": self.page_index,
            "bbox": list(self.bbox) if self.bbox else None,
            "section_path": self.section_path,
            "char_start": self.char_start,
            "char_end": self.char_end,
        }


class Evidence(BaseModel):
    """结构化证据

    从PDF提取的可追溯证据，用于支持分析链路中的证据引用。

    设计原则：
    - 位置可追溯：包含精确的页码和bbox
    - 来源明确：关联到具体的文档元素
    - 内容简述：提供摘要便于快速理解
    - 置信度量化：0-1的置信度评估

    使用示例：
    ```python
    evidence = Evidence(
        evidence_id="ev_abc123",
        document_id="doc_xyz",
        evidence_type=EvidenceType.RESULT,
        location=EvidenceLocation(page_index=5, section_path=["Results"]),
        content="Model achieves 95.2% accuracy on benchmark.",
        summary="95.2% accuracy achieved",
        confidence=0.95,
    )
    ```
    """
    evidence_id: str = Field(description="证据唯一ID (ev_<hash>)")
    document_id: str = Field(description="所属文档ID")
    element_id: Optional[str] = Field(default=None, description="关联的元素ID")

    # 证据类型
    evidence_type: EvidenceType = Field(description="证据类型")

    # 位置信息
    location: EvidenceLocation = Field(description="位置信息")

    # 内容
    content: str = Field(description="证据原文内容")
    summary: str = Field(description="证据简述 (≤100字)")

    # 结构化数据（可选）
    structured_data: Optional[dict[str, Any]] = Field(
        default=None,
        description="结构化数据 (表格matrix/图表描述等)"
    )

    # 元信息
    confidence: float = Field(
        ge=0.0, le=1.0, default=0.8,
        description="证据置信度 (解析准确性)"
    )
    source: str = Field(
        default="pdf_parser",
        description="证据来源 (pdf_parser/llm/manual)"
    )
    tags: list[str] = Field(
        default_factory=list,
        description="证据标签 (如 ['main_result', 'ablation'])"
    )
    created_at: datetime = Field(default_factory=datetime.now)

    @classmethod
    def compute_id(
        cls,
        document_id: str,
        page_index: int,
        evidence_type: EvidenceType,
        content_hash: str
    ) -> str:
        """计算稳定的 evidence_id"""
        data = f"{document_id}:{page_index}:{evidence_type.value}:{content_hash}"
        hash_hex = hashlib.sha1(data.encode()).hexdigest()[:16]
        return f"ev_{hash_hex}"

    @classmethod
    def content_hash(cls, content: str) -> str:
        """计算内容哈希"""
        return hashlib.sha1(content.encode()).hexdigest()[:12]

    @model_validator(mode="after")
    def validate_summary_length(self) -> "Evidence":
        """确保 summary 不超过100字"""
        if len(self.summary) > 150:
            # 自动截断并添加省略号
            self.summary = self.summary[:97] + "..."
        return self

    @property
    def priority_score(self) -> float:
        """综合优先级得分 (用于排序)"""
        # 类型权重 + 置信度
        return self.evidence_type.priority / 100.0 * 0.7 + self.confidence * 0.3

    def to_citation_dict(self) -> dict[str, Any]:
        """转换为引用格式（供分析链路使用）"""
        return {
            "evidence_id": self.evidence_id,
            "type": self.evidence_type.value,
            "location": self.location.location_string,
            "summary": self.summary,
            "confidence": self.confidence,
            "page": self.location.page_index + 1,
            "section": " > ".join(self.location.section_path) if self.location.section_path else None,
        }

    def to_dict(self) -> dict[str, Any]:
        """完整序列化"""
        return {
            "evidence_id": self.evidence_id,
            "document_id": self.document_id,
            "element_id": self.element_id,
            "evidence_type": self.evidence_type.value,
            "location": self.location.to_dict(),
            "content": self.content,
            "summary": self.summary,
            "structured_data": self.structured_data,
            "confidence": self.confidence,
            "source": self.source,
            "tags": self.tags,
        }


class EvidenceCollection(BaseModel):
    """证据集合

    管理从单个文档提取的所有证据，提供筛选和聚合功能。
    """
    document_id: str = Field(description="文档ID")
    evidences: list[Evidence] = Field(default_factory=list, description="证据列表")

    # 统计信息
    extraction_confidence: float = Field(
        ge=0.0, le=1.0, default=0.8,
        description="整体提取置信度"
    )
    extracted_at: datetime = Field(default_factory=datetime.now)

    @property
    def count(self) -> int:
        """证据数量"""
        return len(self.evidences)

    @property
    def type_counts(self) -> dict[str, int]:
        """按类型统计数量"""
        counts: dict[str, int] = {}
        for ev in self.evidences:
            t = ev.evidence_type.value
            counts[t] = counts.get(t, 0) + 1
        return counts

    def filter_by_type(self, *types: EvidenceType) -> list[Evidence]:
        """按类型筛选证据"""
        return [ev for ev in self.evidences if ev.evidence_type in types]

    def filter_by_page(self, page_index: int) -> list[Evidence]:
        """按页码筛选证据"""
        return [ev for ev in self.evidences if ev.location.page_index == page_index]

    def filter_by_confidence(self, min_confidence: float) -> list[Evidence]:
        """按置信度筛选证据"""
        return [ev for ev in self.evidences if ev.confidence >= min_confidence]

    def filter_by_tags(self, *tags: str) -> list[Evidence]:
        """按标签筛选证据"""
        tag_set = set(tags)
        return [ev for ev in self.evidences if tag_set & set(ev.tags)]

    def get_top_evidences(self, n: int = 10) -> list[Evidence]:
        """获取优先级最高的N条证据"""
        sorted_evidences = sorted(
            self.evidences,
            key=lambda ev: ev.priority_score,
            reverse=True
        )
        return sorted_evidences[:n]

    def get_results(self) -> list[Evidence]:
        """获取实验结果类证据"""
        return self.filter_by_type(EvidenceType.RESULT, EvidenceType.TABLE)

    def get_methods(self) -> list[Evidence]:
        """获取方法描述类证据"""
        return self.filter_by_type(EvidenceType.METHOD, EvidenceType.FORMULA, EvidenceType.CODE)

    def get_claims(self) -> list[Evidence]:
        """获取声称/结论类证据"""
        return self.filter_by_type(EvidenceType.CLAIM)

    def to_summary_dict(self) -> dict[str, Any]:
        """转换为摘要字典"""
        return {
            "document_id": self.document_id,
            "total_count": self.count,
            "type_counts": self.type_counts,
            "extraction_confidence": self.extraction_confidence,
            "top_evidences": [ev.to_citation_dict() for ev in self.get_top_evidences(5)],
        }

    def to_analysis_input(self) -> dict[str, Any]:
        """转换为分析链路输入格式

        供 Reader/Analyst/Critic 使用
        """
        return {
            "document_id": self.document_id,
            "evidence_count": self.count,
            "results": [ev.to_citation_dict() for ev in self.get_results()],
            "methods": [ev.to_citation_dict() for ev in self.get_methods()],
            "claims": [ev.to_citation_dict() for ev in self.get_claims()],
            "all_evidences": [ev.to_citation_dict() for ev in self.evidences],
        }

