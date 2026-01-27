"""Data models package (v2.0)"""
from src.models.paper import Paper, PaperSource, PaperStatus
from src.models.analysis import Analysis, AnalysisResult, QualityScore
from src.models.message import AgentMessage, MessageType

# v2.0: Agent间数据契约模型
# v2.1: 新增结构化证据模型 (Evidence, EvidenceType, EvidenceLocation)
from src.models.contracts import (
    # 基础类型
    PaperType,
    ConfidenceSource,
    InnovationType,
    IssueSeverity,
    ClaimStatus,
    RecommendationLevel,
    # v2.1新增: 证据类型
    EvidenceType,
    EvidenceLocation,
    Evidence,
    EvidenceCollection,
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
    ScoreAdjustment as ContractScoreAdjustment,
    # Evaluator契约
    FinalEvaluation,
    AggregatedScore,
    UserPreferenceAdjustment,
    # 管道类型
    PipelineStage,
    PipelineContext,
    # 类型别名
    ReaderOutput,
    AnalystOutput,
    CriticOutput,
    EvaluatorOutput,
)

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
    Answer,
    ToolUsage,
    # 选区命中
    SelectionHit,
    resolve_selection,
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
    ChatResponse,
    SSEEvent,
)

__all__ = [
    # 论文模型
    "Paper", "PaperSource", "PaperStatus",
    # 分析模型
    "Analysis", "AnalysisResult", "QualityScore",
    # 消息模型
    "AgentMessage", "MessageType",
    # 契约模型 - 基础类型
    "PaperType", "ConfidenceSource", "InnovationType",
    "IssueSeverity", "ClaimStatus", "RecommendationLevel",
    # 契约模型 - v2.1 证据类型
    "EvidenceType", "EvidenceLocation", "Evidence", "EvidenceCollection",
    # 契约模型 - Reader
    "ReadingNote", "ExtractedClaim", "ExtractedMethod",
    "ExtractedExperiment", "ExtractedLimitation",
    # 契约模型 - Analyst
    "TechnicalAnalysis", "DimensionScore",
    "InnovationAnalysis", "RigorAnalysis",
    # 契约模型 - Critic
    "CriticReport", "CriticIssue", "ClaimVerification",
    "ContractScoreAdjustment",
    # 契约模型 - Evaluator
    "FinalEvaluation", "AggregatedScore", "UserPreferenceAdjustment",
    # 管道类型
    "PipelineStage", "PipelineContext",
    # 类型别名
    "ReaderOutput", "AnalystOutput", "CriticOutput", "EvaluatorOutput",
    # Module A: 文档契约
    "BBox", "DocumentElementType", "DocumentKind",
    "Document", "DocumentElement", "TableMetadata", "FigureMetadata",
    "Citation", "Answer", "ToolUsage",
    "SelectionHit", "resolve_selection",
    # Module D: 精读/Lecture
    "LectureMode", "LectureCitation", "GlossaryTerm", "MathConcept",
    "LectureSection", "LectureOverview", "LectureReport",
    "QAMessage", "QASession",
    # Module E: PDF Chat
    "SelectionType", "QueryIntent", "SelectionContext", "AnswerCitation",
    "PDFChatSession", "PDFChatMessage", "PDFChatSessionInfo",
    "ChatRequest", "ChatResponse", "SSEEvent",
]
