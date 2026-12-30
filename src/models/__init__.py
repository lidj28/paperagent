"""Data models package (v2.0)"""
from src.models.paper import Paper, PaperSource, PaperStatus
from src.models.message import AgentMessage, MessageType

# Module A: 文档级数据契约模型
from src.models.document_contracts import (
    # BBox
    BBox,
    # 类型枚举
    ElementType as DocumentElementType,
    DocumentKind,
    # 核心契约
    Document,
    DocumentElement,
    TableMetadata,
    FigureMetadata,
    Citation,
    # 选区命中
)

# Module D: 精读/Lecture模型
from src.models.lecture import (
    LectureMode,
    Citation as LectureCitation,
    GlossaryTerm,
    MathConcept,
    LectureSection,
    LectureOverview,
    LectureReport,
    QAMessage,
    QASession,
)

# Module E: PDF Chat模型
from src.models.pdf_chat import (
    SelectionType,
    QueryIntent,
    SelectionContext,
    AnswerCitation,
    PDFChatSession,
    PDFChatMessage,
    PDFChatSessionInfo,
    ChatRequest,
    SSEEvent,
)

__all__ = [
    # 论文模型
    "Paper", "PaperSource", "PaperStatus",
    # 消息模型
    "AgentMessage", "MessageType",
    # Module A: 文档契约
    "BBox", "DocumentElementType", "DocumentKind",
    "Document", "DocumentElement", "TableMetadata", "FigureMetadata",
    "Citation",
    # Module D: 精读/Lecture
    "LectureMode", "LectureCitation", "GlossaryTerm", "MathConcept",
    "LectureSection", "LectureOverview", "LectureReport",
    "QAMessage", "QASession",
    # Module E: PDF Chat
    "SelectionType", "QueryIntent", "SelectionContext", "AnswerCitation",
    "PDFChatSession", "PDFChatMessage", "PDFChatSessionInfo",
    "ChatRequest", "SSEEvent",
]
