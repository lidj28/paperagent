"""PDF Chat 数据模型 (v2.0)

用于PDF实时问答功能的数据模型定义。

v2.0增强:
- 选区问答支持 (text selection, bbox, table cell)
- citations 支持回跳高亮
- SSE 输出契约
"""

from datetime import datetime
from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field, model_validator
import uuid


def generate_session_id() -> str:
    """生成会话ID"""
    return f"pdfchat_{uuid.uuid4().hex[:8]}"


def generate_message_id() -> str:
    """生成消息ID"""
    return f"msg_{uuid.uuid4().hex[:8]}"


class SelectionType(str, Enum):
    """选区类型"""
    TEXT = "text"           # 文本选中
    BBOX = "bbox"           # 框选区域
    TABLE_CELL = "table_cell"  # 表格单元格点选
    ELEMENT = "element"     # 元素引用


class QueryIntent(str, Enum):
    """查询意图"""
    TABLE_DATA = "table_data"       # 表格数值问答
    FIGURE_EXPLAIN = "figure_explain"  # 图表解释
    REPRO_DETAIL = "repro_detail"   # 复现细节
    CONCEPT = "concept"             # 概念归纳
    GENERAL = "general"             # 一般问答


class SelectionContext(BaseModel):
    """选区上下文"""
    model_config = {"extra": "ignore"}

    type: SelectionType = Field(..., description="选区类型")
    text: Optional[str] = Field(None, description="选中的文本")
    page_index: Optional[int] = Field(None, description="页码 (0-indexed)")
    page: Optional[int] = Field(None, description="页码 (0-indexed, frontend alias)")
    bbox: Optional[Any] = Field(None, description="边界框，支持 dict {x0,y0,x1,y1} 或 list [x0,y0,x1,y1]")
    element_id: Optional[str] = Field(None, description="元素ID")
    element_type: Optional[str] = Field(None, description="元素类型 (table/figure 等)")
    row: Optional[int] = Field(None, description="表格行号")
    col: Optional[int] = Field(None, description="表格列号")

    @model_validator(mode="before")
    @classmethod
    def _normalize_fields(cls, values: Any) -> Any:
        """Normalize frontend field names to backend conventions."""
        if isinstance(values, dict):
            # Map 'page' -> 'page_index' if page_index not provided
            if "page" in values and "page_index" not in values:
                values["page_index"] = values["page"]
            # Map 'elementType' (camelCase from frontend) -> 'element_type'
            if "elementType" in values and "element_type" not in values:
                values["element_type"] = values["elementType"]
        return values


class AttachmentData(BaseModel):
    """附件数据"""
    name: str = Field(..., description="文件名")
    type: str = Field(..., description="类型: image/pdf/text")
    mime_type: str = Field(..., description="MIME类型")
    base64: Optional[str] = Field(None, description="Base64编码内容（小文件）")
    server_path: Optional[str] = Field(None, description="服务端文件路径（大文件分块上传后）")
    size: int = Field(0, description="文件大小（字节）")


class AnswerCitation(BaseModel):
    """回答引用 - 支持回跳高亮"""
    element_id: str = Field(..., description="元素ID")
    page_index: int = Field(0, description="页码 (0-indexed)")
    bbox: Optional[dict] = Field(None, description="边界框 {x0, y0, x1, y1}")
    snippet: Optional[str] = Field(None, description="引用片段")
    confidence: float = Field(1.0, description="置信度 0-1")


class PDFChatSession(BaseModel):
    """PDF问答会话 (v2.0)"""

    id: str = Field(default_factory=generate_session_id, description="会话ID")
    title: str = Field(..., description="PDF标题")
    filename: str = Field(..., description="原始文件名")
    pdf_path: str = Field(..., description="本地PDF路径")
    document_id: Optional[str] = Field(None, description="关联的文档ID")
    full_text: str = Field("", description="提取的全文")
    page_count: int = Field(0, description="页数")
    text_length: int = Field(0, description="文本长度")
    indexed_chunks: int = Field(0, description="索引的文本块数量")
    index_path: Optional[str] = Field(None, description="FAISS索引文件路径")
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: Optional[datetime] = None
    last_message_at: Optional[datetime] = None

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


class PDFChatMessage(BaseModel):
    """问答消息 (v2.0)"""

    id: str = Field(default_factory=generate_message_id, description="消息ID")
    session_id: str = Field(..., description="所属会话ID")
    role: str = Field(..., description="角色: user/assistant")
    content: str = Field(..., description="消息内容")
    selection: Optional[SelectionContext] = Field(None, description="用户选区上下文")
    intent: Optional[QueryIntent] = Field(None, description="查询意图")
    citations: list[AnswerCitation] = Field(default_factory=list, description="回答引用")
    references: list[str] = Field(default_factory=list, description="引用的文档片段 (legacy)")
    blocks: list[dict] = Field(default_factory=list, description="工具调用块")
    selections: Optional[list[dict]] = Field(None, description="引用选区列表")
    timestamp: datetime = Field(default_factory=datetime.now)

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


class PDFChatSessionInfo(BaseModel):
    """会话列表项（轻量级）"""

    id: str
    title: str
    filename: str
    page_count: int = 0
    message_count: int = 0
    last_message_at: Optional[datetime] = None
    created_at: datetime

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


class ChatRequest(BaseModel):
    """聊天请求 (v2.0)"""

    message: str = Field(..., min_length=1, description="用户消息")
    selection: Optional[SelectionContext] = Field(None, description="选区上下文")
    provider_id: Optional[str] = Field(None, description="LLM提供商ID")
    model_id: Optional[str] = Field(None, description="模型ID")
    system_prompt: Optional[str] = Field(None, description="系统提示词")
    # Inline provider config (optional, for direct adapter creation)
    provider_type: Optional[str] = Field(None, description="Provider类型: openai/anthropic/gemini等")
    api_host: Optional[str] = Field(None, description="API Host URL")
    api_key: Optional[str] = Field(None, description="API Key")
    # Thread support
    thread_id: Optional[str] = Field(None, description="对话线程ID")
    # MCP tools support
    mcp_mode: Optional[str] = Field(None, description="MCP工具模式: off/auto/manual")
    mcp_servers: Optional[list[str]] = Field(None, description="选中的MCP服务器列表（manual模式）")
    # Regenerate support
    regenerate: bool = Field(False, description="是否为重新生成（跳过创建用户消息）")
    # Thinking/reasoning support
    reasoning_effort: Optional[str] = Field(None, description="Thinking effort: off/low/medium/high")
    # Assistant context management
    skill_id: Optional[str] = Field(None, description="临时 Skill ID（行为配置）")
    assistant_id: Optional[str] = Field(None, description="持久 Assistant ID（记忆 + 对话管理）")
    context_count: Optional[int] = Field(None, description="上下文消息轮数（覆盖默认值）")
    # PDF context control
    enable_pdf_context: bool = Field(True, description="是否启用PDF上下文检索（RAG）")
    # Attachments
    attachments: Optional[list[AttachmentData]] = Field(None, description="附件列表")
    # Selections (quoted text contexts from PDF viewer)
    selections: Optional[list[dict]] = Field(None, description="引用选区列表 [{text, type, page, bbox, ...}]")
    # Context range around quoted selections
    context_range: Optional[int] = Field(None, description="引用上下文范围: 0=仅引用, 1/2/3/5=±N页, -1=全文")
    # Knowledge base integration
    knowledge_base_ids: Optional[list[str]] = Field(None, description="关联的知识库ID列表（用于跨文档检索）")


class ChatResponse(BaseModel):
    """聊天响应 (v2.0)"""

    message_id: str
    content: str
    citations: list[AnswerCitation] = Field(default_factory=list)
    intent: Optional[QueryIntent] = None
    references: list[str] = []  # Legacy support


class SSEEvent(BaseModel):
    """SSE 事件 (v2.0)

    事件类型:
    - chunk: 流式文本块
    - citations: 引用列表
    - intent: 识别的查询意图
    - thinking_start: 开始 thinking（reasoning）
    - thinking_delta: thinking 内容增量
    - thinking_complete: thinking 完成
    - done: 完成
    - error: 错误
    """
    type: str = Field(..., description="事件类型: chunk/citations/intent/thinking_start/thinking_delta/thinking_complete/done/error")
    content: Optional[str] = Field(None, description="文本内容 (chunk/thinking_delta类型)")
    citations: list[AnswerCitation] = Field(default_factory=list, description="引用列表 (citations类型)")
    intent: Optional[QueryIntent] = Field(None, description="查询意图 (intent类型)")
    message_id: Optional[str] = Field(None, description="消息ID (done类型)")
    error: Optional[str] = Field(None, description="错误信息 (error类型)")


class UploadResponse(BaseModel):
    """上传响应"""

    success: bool
    session_id: str
    title: str
    filename: str
    page_count: int
    text_length: int
    indexed_chunks: int
    created_at: datetime

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


class SessionListResponse(BaseModel):
    """会话列表响应"""

    success: bool
    sessions: list[PDFChatSessionInfo]
    total: int
