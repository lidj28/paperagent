"""文档级数据契约 v1 (Module A)

根据 docs/architecture/contracts-v1.md 定义，实现：
- Document: PDF文档版本实体
- DocumentElement: 文档元素（段落/表格/图等）
- Citation: 可回跳的引用
- Answer: 问答输出契约
- BBox: 归一化坐标

遵循规范：
- bbox 统一为 normalized top-left (x0,y0,x1,y1 in [0,1])
- page_index 为 0-based
- element_id 稳定可复现
"""

from datetime import datetime
from typing import Any, Optional, Literal
from enum import Enum
import hashlib
import json
import uuid

from pydantic import BaseModel, Field, model_validator


# =============================================================================
# BBox 规范 (normalized top-left)
# =============================================================================

class BBox(BaseModel):
    """归一化边界框 (normalized top-left)

    坐标系：
    - 原点在页面左上角
    - x 向右增加，y 向下增加
    - 所有坐标归一化到 [0, 1]
    """
    x0: float = Field(ge=0.0, le=1.0, description="左边界 (归一化)")
    y0: float = Field(ge=0.0, le=1.0, description="上边界 (归一化)")
    x1: float = Field(ge=0.0, le=1.0, description="右边界 (归一化)")
    y1: float = Field(ge=0.0, le=1.0, description="下边界 (归一化)")

    @model_validator(mode="after")
    def validate_bbox(self) -> "BBox":
        """验证 bbox 有效性"""
        if self.x0 >= self.x1:
            raise ValueError(f"x0 ({self.x0}) must be less than x1 ({self.x1})")
        if self.y0 >= self.y1:
            raise ValueError(f"y0 ({self.y0}) must be less than y1 ({self.y1})")
        return self

    @classmethod
    def from_absolute(
        cls,
        left: float,
        top: float,
        right: float,
        bottom: float,
        page_width: float,
        page_height: float
    ) -> "BBox":
        """从绝对坐标创建归一化 bbox"""
        return cls(
            x0=left / page_width,
            y0=top / page_height,
            x1=right / page_width,
            y1=bottom / page_height
        )

    @classmethod
    def from_bottom_left(
        cls,
        left: float,
        bottom: float,
        right: float,
        top: float,
        page_width: float,
        page_height: float
    ) -> "BBox":
        """从 PDF 原生坐标系 (bottom-left) 转换

        PDF 原生坐标系原点在左下角，y 向上增加
        """
        return cls(
            x0=left / page_width,
            y0=(page_height - top) / page_height,
            x1=right / page_width,
            y1=(page_height - bottom) / page_height
        )

    def to_absolute(self, page_width: float, page_height: float) -> tuple[float, float, float, float]:
        """转换为绝对坐标 (left, top, right, bottom)"""
        return (
            self.x0 * page_width,
            self.y0 * page_height,
            self.x1 * page_width,
            self.y1 * page_height
        )

    @property
    def area(self) -> float:
        """计算面积 (归一化)"""
        return (self.x1 - self.x0) * (self.y1 - self.y0)

    @property
    def center(self) -> tuple[float, float]:
        """计算中心点"""
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)

    def iou(self, other: "BBox") -> float:
        """计算与另一个 bbox 的 IoU (交并比)"""
        # 计算交集
        inter_x0 = max(self.x0, other.x0)
        inter_y0 = max(self.y0, other.y0)
        inter_x1 = min(self.x1, other.x1)
        inter_y1 = min(self.y1, other.y1)

        if inter_x0 >= inter_x1 or inter_y0 >= inter_y1:
            return 0.0

        inter_area = (inter_x1 - inter_x0) * (inter_y1 - inter_y0)
        union_area = self.area + other.area - inter_area

        return inter_area / union_area if union_area > 0 else 0.0

    def contains(self, other: "BBox") -> bool:
        """判断是否包含另一个 bbox"""
        return (
            self.x0 <= other.x0 and
            self.y0 <= other.y0 and
            self.x1 >= other.x1 and
            self.y1 >= other.y1
        )

    def distance_to(self, other: "BBox") -> float:
        """计算与另一个 bbox 中心点的距离"""
        c1 = self.center
        c2 = other.center
        return ((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2) ** 0.5

    def to_dict(self) -> dict[str, float]:
        """转换为字典"""
        return {"x0": self.x0, "y0": self.y0, "x1": self.x1, "y1": self.y1}


# =============================================================================
# 元素类型
# =============================================================================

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

    @property
    def priority(self) -> int:
        """选区命中优先级 (数值越高越优先)"""
        priority_map = {
            ElementType.TABLE: 100,      # 表格最优先
            ElementType.FIGURE: 90,      # 图次之
            ElementType.FORMULA: 80,     # 公式
            ElementType.CODE: 70,        # 代码块
            ElementType.TITLE: 60,       # 标题
            ElementType.HEADING: 55,     # 章节标题
            ElementType.PARAGRAPH: 50,   # 段落
            ElementType.LIST_ITEM: 45,   # 列表项
            ElementType.CAPTION: 40,     # 说明文字
        }
        return priority_map.get(self, 0)


class DocumentKind(str, Enum):
    """文档类型"""
    PAPER = "paper"      # 论文库论文
    UPLOAD = "upload"    # 用户上传


# =============================================================================
# Document 文档实体
# =============================================================================

class Document(BaseModel):
    """PDF 文档版本实体

    document_id 是稳定主键，代表某份具体 PDF 文档版本。
    同一 paper_id 的不同版本会有不同的 document_id。
    """
    document_id: str = Field(description="稳定 UUID (doc_<uuid>)")
    kind: DocumentKind = Field(description="文档类型: paper/upload")
    paper_id: Optional[str] = Field(default=None, description="论文ID (如 arxiv:2401.12345)")
    pdf_path: str = Field(description="PDF 本地路径")
    pdf_sha256: str = Field(description="PDF 内容哈希")
    source_url: Optional[str] = Field(default=None, description="PDF 来源URL")
    language: str = Field(default="en", description="文档语言")
    created_at: datetime = Field(default_factory=datetime.now)
    metadata: dict[str, Any] = Field(default_factory=dict, description="元数据 (title/authors/venue)")

    # 解析状态
    parse_status: Literal["pending", "parsing", "completed", "failed"] = Field(default="pending")
    parse_error: Optional[str] = Field(default=None)
    element_count: int = Field(default=0, description="已解析元素数量")
    page_count: int = Field(default=0, description="总页数")

    @classmethod
    def create_id(cls) -> str:
        """生成新的 document_id"""
        return f"doc_{uuid.uuid4().hex[:24]}"

    @classmethod
    def compute_sha256(cls, pdf_content: bytes) -> str:
        """计算 PDF 内容的 SHA256"""
        return hashlib.sha256(pdf_content).hexdigest()

    def to_db_dict(self) -> dict[str, Any]:
        """转换为数据库存储格式"""
        return {
            "document_id": self.document_id,
            "kind": self.kind.value,
            "paper_id": self.paper_id,
            "pdf_path": self.pdf_path,
            "pdf_sha256": self.pdf_sha256,
            "source_url": self.source_url,
            "language": self.language,
            "created_at": self.created_at.isoformat(),
            "metadata_json": json.dumps(self.metadata, ensure_ascii=False),
            "parse_status": self.parse_status,
            "parse_error": self.parse_error,
            "element_count": self.element_count,
            "page_count": self.page_count,
        }


# =============================================================================
# DocumentElement 文档元素
# =============================================================================

class TableMetadata(BaseModel):
    """表格元素元数据"""
    caption: Optional[str] = None
    rows: Optional[int] = None
    cols: Optional[int] = None
    matrix: Optional[list[list[str]]] = Field(default=None, description="二维数组，用于单元格问答")
    csv: Optional[str] = None


class FigureMetadata(BaseModel):
    """图片元素元数据"""
    caption: Optional[str] = None
    summary: Optional[str] = Field(default=None, description="视觉LLM生成的摘要")
    figure_type: Optional[Literal["chart", "diagram", "photo", "other"]] = None


class DocumentElement(BaseModel):
    """文档元素 (段落/表格/图等)

    每个元素必须包含 page_index 和 bbox，用于：
    - 选区命中 (resolve_selection)
    - 引用回跳高亮
    """
    element_id: str = Field(description="稳定 hash (el_<hash>)")
    document_id: str = Field(description="所属文档ID")
    type: ElementType = Field(description="元素类型")
    page_index: int = Field(ge=0, description="页码 (0-based)")
    bbox: BBox = Field(description="归一化边界框")

    # 内容
    text: Optional[str] = Field(default=None, description="文本内容")
    html: Optional[str] = Field(default=None, description="HTML内容 (表格优先)")
    asset_path: Optional[str] = Field(default=None, description="资产文件路径 (图片等)")

    # 元数据
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.now)

    # 解析来源
    source: str = Field(default="unknown", description="解析器来源: pymupdf/unstructured")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="解析置信度")

    @classmethod
    def compute_id(
        cls,
        document_id: str,
        page_index: int,
        element_type: ElementType,
        bbox: BBox,
        content_hash: str
    ) -> str:
        """计算稳定的 element_id

        基于 document_id + page_index + type + bbox + content_hash
        确保重解析后 ID 尽量稳定
        """
        data = f"{document_id}:{page_index}:{element_type.value}:{bbox.x0:.4f},{bbox.y0:.4f},{bbox.x1:.4f},{bbox.y1:.4f}:{content_hash}"
        hash_hex = hashlib.sha1(data.encode()).hexdigest()[:16]
        return f"el_{hash_hex}"

    @classmethod
    def content_hash(cls, text: Optional[str], html: Optional[str]) -> str:
        """计算内容哈希"""
        content = (text or "") + (html or "")
        return hashlib.sha1(content.encode()).hexdigest()[:8]

    @property
    def snippet(self) -> str:
        """获取内容片段 (用于显示)"""
        content = self.text or self.html or ""
        if len(content) > 100:
            return content[:100] + "..."
        return content

    @property
    def section_path(self) -> list[str]:
        """获取章节路径"""
        return self.metadata.get("section_path", [])

    @property
    def table_metadata(self) -> Optional[TableMetadata]:
        """获取表格元数据"""
        if self.type == ElementType.TABLE and "table" in self.metadata:
            return TableMetadata(**self.metadata["table"])
        return None

    @property
    def figure_metadata(self) -> Optional[FigureMetadata]:
        """获取图片元数据"""
        if self.type == ElementType.FIGURE and "figure" in self.metadata:
            return FigureMetadata(**self.metadata["figure"])
        return None

    def to_db_dict(self) -> dict[str, Any]:
        """转换为数据库存储格式"""
        return {
            "element_id": self.element_id,
            "document_id": self.document_id,
            "type": self.type.value,
            "page_index": self.page_index,
            "bbox_json": json.dumps(self.bbox.to_dict()),
            "text": self.text,
            "html": self.html,
            "asset_path": self.asset_path,
            "metadata_json": json.dumps(self.metadata, ensure_ascii=False),
            "created_at": self.created_at.isoformat(),
            "source": self.source,
            "confidence": self.confidence,
        }


# =============================================================================
# Citation 引用
# =============================================================================

class Citation(BaseModel):
    """可回跳引用

    包含足够信息让客户端绘制高亮矩形并回跳到 PDF 位置。
    """
    element_id: str = Field(description="元素ID")
    page_index: int = Field(ge=0, description="页码 (0-based)")
    bbox: BBox = Field(description="归一化边界框")
    snippet_hash: str = Field(description="引用片段哈希 (用于漂移检测)")

    # 可选：便于显示
    snippet_text: Optional[str] = Field(default=None, description="引用片段文本")

    @classmethod
    def from_element(cls, element: DocumentElement, snippet_text: Optional[str] = None) -> "Citation":
        """从元素创建引用"""
        text = snippet_text or element.text or ""
        return cls(
            element_id=element.element_id,
            page_index=element.page_index,
            bbox=element.bbox,
            snippet_hash=f"sha1:{hashlib.sha1(text.encode()).hexdigest()[:16]}",
            snippet_text=text[:200] if text else None
        )

    def to_dict(self) -> dict[str, Any]:
        """转换为字典 (用于 JSON 序列化)"""
        return {
            "element_id": self.element_id,
            "page_index": self.page_index,
            "bbox": self.bbox.to_dict(),
            "snippet_hash": self.snippet_hash,
            "snippet_text": self.snippet_text,
        }


# =============================================================================
# Answer 问答输出契约
# =============================================================================

class ToolUsage(BaseModel):
    """工具使用记录"""
    name: str
    count: int = 1


class Answer(BaseModel):
    """问答输出契约

    强制包含 citations，用于引用回跳。
    """
    answer: str = Field(description="回答内容")
    citations: list[Citation] = Field(default_factory=list, description="引用列表 (必须)")
    limits: list[str] = Field(default_factory=list, description="局限性说明")
    confidence: float = Field(ge=0.0, le=1.0, default=0.8, description="回答置信度")
    used_tools: list[ToolUsage] = Field(default_factory=list, description="使用的工具")

    # 元信息
    provider: Optional[str] = Field(default=None, description="LLM Provider")
    model: Optional[str] = Field(default=None, description="模型名称")
    created_at: datetime = Field(default_factory=datetime.now)

    def to_dict(self) -> dict[str, Any]:
        """转换为字典 (用于 JSON/SSE 输出)"""
        return {
            "answer": self.answer,
            "citations": [c.to_dict() for c in self.citations],
            "limits": self.limits,
            "confidence": self.confidence,
            "used_tools": [{"name": t.name, "count": t.count} for t in self.used_tools],
        }


# =============================================================================
# 选区命中相关
# =============================================================================

class SelectionHit(BaseModel):
    """选区命中结果"""
    element: DocumentElement
    iou: float = Field(description="与选区的 IoU")
    distance: float = Field(description="与选区的距离")
    coverage: float = Field(description="选区覆盖元素的比例")
    score: float = Field(description="综合得分 (考虑 IoU + 类型优先级)")

    @classmethod
    def compute(cls, element: DocumentElement, selection_bbox: BBox) -> "SelectionHit":
        """计算选区命中得分"""
        iou = element.bbox.iou(selection_bbox)
        distance = element.bbox.distance_to(selection_bbox)

        # 计算覆盖率
        inter_x0 = max(element.bbox.x0, selection_bbox.x0)
        inter_y0 = max(element.bbox.y0, selection_bbox.y0)
        inter_x1 = min(element.bbox.x1, selection_bbox.x1)
        inter_y1 = min(element.bbox.y1, selection_bbox.y1)

        if inter_x0 < inter_x1 and inter_y0 < inter_y1:
            inter_area = (inter_x1 - inter_x0) * (inter_y1 - inter_y0)
            coverage = inter_area / element.bbox.area if element.bbox.area > 0 else 0.0
        else:
            coverage = 0.0

        # 综合得分：IoU + 类型优先级加权
        type_bonus = element.type.priority / 100.0 * 0.3  # 最多加 0.3
        score = iou * 0.7 + type_bonus + (1.0 - min(distance, 1.0)) * 0.1

        return cls(
            element=element,
            iou=iou,
            distance=distance,
            coverage=coverage,
            score=score
        )


def resolve_selection(
    elements: list[DocumentElement],
    page_index: int,
    selection_bbox: BBox,
    min_iou: float = 0.05,
    max_candidates: int = 8,
    min_area: float = 0.0001
) -> list[SelectionHit]:
    """解析选区命中的元素

    Args:
        elements: 文档元素列表
        page_index: 选区所在页码
        selection_bbox: 选区 bbox
        min_iou: 最小 IoU 阈值
        max_candidates: 最大候选数
        min_area: 最小选区面积

    Returns:
        命中结果列表，按得分降序排列
    """
    if selection_bbox.area < min_area:
        return []  # 选区太小

    # 筛选同页元素
    page_elements = [e for e in elements if e.page_index == page_index]

    # 计算命中得分
    hits = []
    for element in page_elements:
        hit = SelectionHit.compute(element, selection_bbox)
        if hit.iou >= min_iou or hit.coverage > 0.1:
            hits.append(hit)

    # 按得分降序排序
    hits.sort(key=lambda h: h.score, reverse=True)

    return hits[:max_candidates]


# =============================================================================
# 导出
# =============================================================================

__all__ = [
    # BBox
    "BBox",
    # 类型枚举
    "ElementType",
    "DocumentKind",
    # 核心契约
    "Document",
    "DocumentElement",
    "TableMetadata",
    "FigureMetadata",
    "Citation",
    "Answer",
    "ToolUsage",
    # 选区命中
    "SelectionHit",
    "resolve_selection",
]
