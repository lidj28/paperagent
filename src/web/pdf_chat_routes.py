"""PDF Chat API 路由

提供PDF问答功能的REST API接口。
"""

import asyncio
import sqlite3
from collections import defaultdict
from datetime import datetime
from threading import Lock
from typing import Optional
from pathlib import Path
import logging
import uuid
from anyio import CancelScope, to_thread
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import json

from src.services.pdf_chat import PDFChatService, get_pdf_chat_service
from src.services.database import get_database
from src.models.pdf_chat import ChatRequest, QuickAskRequest, QuickAskAttachRequest

logger = logging.getLogger(__name__)


router = APIRouter()


# =============================================================================
# 响应模型
# =============================================================================

class UploadResponse(BaseModel):
    success: bool
    session_id: str
    title: str
    filename: str
    page_count: int
    text_length: int
    indexed_chunks: int
    created_at: str


class SessionInfo(BaseModel):
    id: str
    title: str
    filename: str
    page_count: int = 0
    message_count: int = 0
    last_message_at: Optional[str] = None
    created_at: str
    # 文档库分级分类
    folder_id: Optional[str] = None
    tags: list[str] = []
    pinned: bool = False
    archived: bool = False


class SessionListResponse(BaseModel):
    success: bool
    sessions: list[SessionInfo]
    total: int


class SessionDetail(BaseModel):
    id: str
    title: str
    filename: str
    pdf_path: str
    page_count: int
    text_length: int
    indexed_chunks: int
    created_at: str
    updated_at: Optional[str] = None
    last_message_at: Optional[str] = None
    paper_id: Optional[str] = None


class Message(BaseModel):
    id: str
    session_id: str
    role: str
    content: str
    references: list[str] = []
    timestamp: str
    blocks: list[dict] = []
    selections: list[dict] | None = None
    versions: list[dict] = []
    activeVersion: int = 0
    kbCitations: list[dict] = []


class MessageListResponse(BaseModel):
    success: bool
    messages: list[Message]
    total: int


class DeleteResponse(BaseModel):
    success: bool
    message: str


# Thread 响应模型
class ThreadInfo(BaseModel):
    id: str
    session_id: str
    title: Optional[str] = None
    message_count: int = 0
    created_at: str
    updated_at: Optional[str] = None


class ThreadListResponse(BaseModel):
    success: bool
    threads: list[ThreadInfo]


class CreateThreadRequest(BaseModel):
    title: str = "新对话"


class RenameThreadRequest(BaseModel):
    title: str


# =============================================================================
# API 端点
# =============================================================================

@router.post("/upload", response_model=UploadResponse)
async def upload_pdf(
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
):
    """上传PDF并创建问答会话

    Args:
        file: PDF文件
        title: 可选的标题，如果不提供则自动提取

    Returns:
        新创建的会话信息
    """
    # 验证文件类型
    if not file.filename or not file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="只支持PDF文件")

    # 读取文件内容
    content = await file.read()

    # 验证PDF魔数
    if not content.startswith(b'%PDF'):
        raise HTTPException(status_code=400, detail="无效的PDF文件")

    # 检查文件大小（最大50MB）
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="文件过大，最大支持50MB")

    try:
        service = get_pdf_chat_service()
        session = await service.create_session(
            pdf_content=content,
            filename=file.filename,
            title=title,
        )

        return UploadResponse(
            success=True,
            session_id=session.id,
            title=session.title,
            filename=session.filename,
            page_count=session.page_count,
            text_length=session.text_length,
            indexed_chunks=session.indexed_chunks,
            created_at=session.created_at.isoformat(),
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"处理PDF失败: {str(e)}")


@router.get("/sessions", response_model=SessionListResponse)
async def list_sessions(
    limit: int = 20,
    offset: int = 0,
):
    """获取会话列表"""
    service = get_pdf_chat_service()
    sessions = service.get_sessions(limit, offset)

    return SessionListResponse(
        success=True,
        sessions=[
            SessionInfo(
                id=s.id,
                title=s.title,
                filename=s.filename,
                page_count=s.page_count,
                message_count=s.message_count,
                last_message_at=s.last_message_at.isoformat() if s.last_message_at else None,
                created_at=s.created_at.isoformat() if isinstance(s.created_at, datetime) else s.created_at,
                folder_id=s.folder_id,
                tags=s.tags,
                pinned=s.pinned,
                archived=s.archived,
            )
            for s in sessions
        ],
        total=len(sessions),
    )


async def _require_metadata(service: PDFChatService, session_id: str) -> dict:
    """阅读和线程操作只查小字段。全文与 Markdown 由对应接口显式读取。"""
    session = await asyncio.to_thread(service.db.get_pdf_chat_metadata, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    return session


async def _require_pdf(service: PDFChatService, session_id: str) -> dict:
    session = await _require_metadata(service, session_id)
    if not session.get("pdf_path") or not Path(session["pdf_path"]).is_file():
        raise HTTPException(status_code=404, detail="PDF文件不存在")
    return session


@router.get("/sessions/{session_id}")
async def get_session(session_id: str):
    """获取会话详情"""
    service = get_pdf_chat_service()
    session = await _require_metadata(service, session_id)
    return {"success": True, "session": SessionDetail(**session)}


@router.get("/sessions/{session_id}/text")
async def get_session_text(session_id: str, max_length: int = 50000):
    """获取会话的PDF全文内容

    Args:
        session_id: 会话ID
        max_length: 最大返回长度（默认50000字符，避免超大响应）

    Returns:
        {"success": True, "text": "...", "truncated": bool}
    """
    service = get_pdf_chat_service()
    session = await asyncio.to_thread(service.get_session, session_id)

    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")

    full_text = session.full_text or ""
    truncated = len(full_text) > max_length

    return {
        "success": True,
        "text": full_text[:max_length] if truncated else full_text,
        "truncated": truncated,
        "total_length": len(full_text),
    }


@router.delete("/sessions/{session_id}", response_model=DeleteResponse)
async def delete_session(session_id: str):
    """删除会话"""
    service = get_pdf_chat_service()

    await _require_metadata(service, session_id)

    success = await asyncio.to_thread(service.delete_session, session_id)

    return DeleteResponse(
        success=success,
        message="会话已删除" if success else "删除失败",
    )


class RenameRequest(BaseModel):
    title: str


@router.patch("/sessions/{session_id}", response_model=DeleteResponse)
async def rename_session(session_id: str, request: RenameRequest):
    """重命名会话"""
    service = get_pdf_chat_service()

    await _require_metadata(service, session_id)
    success = service.rename_session(session_id, request.title)

    return DeleteResponse(
        success=success,
        message="会话已重命名" if success else "重命名失败",
    )


# =============================================================================
# 附件上传
# =============================================================================

ATTACHMENT_UPLOAD_DIR = Path("data/attachments")
MAX_ATTACHMENT_SIZES = {
    "image": 50 * 1024 * 1024,   # 50 MB
    "pdf": 200 * 1024 * 1024,    # 200 MB
    "text": 10 * 1024 * 1024,    # 10 MB
}

def _detect_attachment_type(filename: str, content_type: str) -> str:
    """检测附件类型"""
    if content_type and content_type.startswith("image/"):
        return "image"
    if content_type == "application/pdf" or (filename and filename.lower().endswith(".pdf")):
        return "pdf"
    return "text"


@router.post("/attachments/upload")
async def upload_attachment(file: UploadFile = File(...)):
    """上传附件文件（用于大文件，避免 base64 传输）

    Returns:
        server_path, name, type, mime_type, size
    """
    filename = file.filename or "unknown"
    content_type = file.content_type or "application/octet-stream"
    att_type = _detect_attachment_type(filename, content_type)

    # 读取文件内容
    content = await file.read()
    max_size = MAX_ATTACHMENT_SIZES.get(att_type, 10 * 1024 * 1024)
    if len(content) > max_size:
        raise HTTPException(
            status_code=413,
            detail=f"文件过大，{att_type} 类型最大支持 {max_size // (1024*1024)}MB",
        )

    # 保存到磁盘
    ATTACHMENT_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    file_id = uuid.uuid4().hex[:12]
    safe_name = f"{file_id}_{filename}"
    save_path = ATTACHMENT_UPLOAD_DIR / safe_name
    save_path.write_bytes(content)

    return {
        "success": True,
        "server_path": str(save_path),
        "name": filename,
        "type": att_type,
        "mime_type": content_type,
        "size": len(content),
    }


@router.post("/sessions/{session_id}/chat")
async def chat(session_id: str, request: ChatRequest):
    """发送消息并获取流式响应

    使用Server-Sent Events (SSE) 返回流式响应。

    事件类型：
    - chunk: 响应片段
    - references: 引用的文档片段
    - done: 完成，包含消息ID
    - error: 错误
    """
    service = get_pdf_chat_service()

    session = await _require_metadata(service, session_id)
    if request.thread_id:
        thread = await asyncio.to_thread(service.get_thread, request.thread_id)
        if not thread or thread["session_id"] != session_id:
            raise HTTPException(status_code=404, detail="对话不存在")
    if request.regenerate and request.regenerate_message_id:
        target = await asyncio.to_thread(
            service.db.get_pdf_chat_message, request.regenerate_message_id
        )
        if (not target or target["role"] != "assistant" or target["session_id"] != session_id
                or target["thread_id"] != request.thread_id):
            raise HTTPException(status_code=404, detail="找不到此对话中的原回答")

    # 空消息只在"带了引用/附件"时才有意义（只引用不提问 = 让模型讲解引用内容）
    if not request.message.strip() and not request.regenerate:
        if not (request.selection or request.selections or request.attachments):
            raise HTTPException(status_code=400, detail="消息不能为空")

    async def event_generator():
        try:
            async for chunk in service.chat(
                session_id,
                request.message,
                selection=request.selection,
                system_prompt=request.system_prompt,
                provider_id=request.provider_id,
                model_id=request.model_id,
                provider_type=request.provider_type,
                api_host=request.api_host,
                api_key=request.api_key,
                thread_id=request.thread_id,
                mcp_mode=request.mcp_mode,
                mcp_servers=request.mcp_servers,
                regenerate=request.regenerate,
                regenerate_message_id=request.regenerate_message_id,
                reasoning_effort=request.reasoning_effort,
                context_count=request.context_count,
                enable_pdf_context=request.enable_pdf_context,
                attachments=request.attachments,
                selections=request.selections,
                context_range=request.context_range,
                knowledge_base_ids=request.knowledge_base_ids,
                web_search_enabled=request.web_search_enabled,
                assistant_id=request.assistant_id,
                skills_enabled=request.skills_enabled,
                skill_names=request.skill_names,
                session_data=session,
            ):
                # 格式化为SSE
                data = json.dumps(chunk, ensure_ascii=False)
                yield f"data: {data}\n\n"
        except Exception as e:
            error_data = json.dumps({"type": "error", "content": str(e)}, ensure_ascii=False)
            yield f"data: {error_data}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/sessions/{session_id}/quick-ask")
async def quick_ask(session_id: str, request: QuickAskRequest):
    """选区速答。临时问答不保存原文，成功后可在本机保留主题词指纹。

    事件与 /chat 同构：chunk / thinking_* / tool_call / tool_result / notice / done / error
    """
    service = get_pdf_chat_service()

    if not request.text.strip():
        raise HTTPException(status_code=400, detail="选中内容不能为空")
    if request.action == "ask" and not (request.message or "").strip():
        raise HTTPException(status_code=400, detail="请输入追问内容")
    session = await _require_metadata(service, session_id)
    if request.page and session["page_count"] and request.page > session["page_count"]:
        raise HTTPException(status_code=400, detail="选区页码超出文档范围")

    async def event_generator():
        try:
            async for chunk in service.quick_ask(
                session_id,
                action=request.action,
                text=request.text,
                page=request.page,
                context=request.context,
                session_data=session,
                message=request.message,
                history=[turn.model_dump() for turn in (request.history or [])[-4:]],
                provider_id=request.provider_id,
                model_id=request.model_id,
                provider_type=request.provider_type,
                api_host=request.api_host,
                api_key=request.api_key,
                reasoning_effort=request.reasoning_effort,
                web_search=request.web_search,
            ):
                data = json.dumps(chunk, ensure_ascii=False)
                yield f"data: {data}\n\n"
                if chunk.get("type") == "done" and request.page and request.action != "translate":
                    # Inference and the outgoing stream never depend on memory extraction.
                    try:
                        from src.services.research_interests import remember_selection
                        await asyncio.to_thread(
                            remember_selection, service.db, session_id, request.page,
                            request.action, request.text, request.message,
                        )
                    except Exception:
                        logger.warning("选区主题提取不可用，本次速答已完成")
        except Exception as e:
            error_data = json.dumps({"type": "error", "content": str(e)}, ensure_ascii=False)
            yield f"data: {error_data}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/sessions/{session_id}/quick-ask/attach")
async def attach_quick_ask(session_id: str, request: QuickAskAttachRequest):
    """把伴随窗口的问答转入正式对话（新建对话线程，或追加到指定线程）"""
    service = get_pdf_chat_service()

    try:
        result = await asyncio.to_thread(
            service.attach_quick_ask, session_id, **request.model_dump()
        )
    except sqlite3.Error as exc:
        logger.exception("浮窗对话保存失败")
        raise HTTPException(status_code=500, detail="保存失败，未转入任何消息，请重试") from exc
    if not result:
        raise HTTPException(status_code=404, detail="对话不存在")

    return {"success": True, **result}


@router.get("/sessions/{session_id}/messages", response_model=MessageListResponse)
async def get_messages(
    session_id: str,
    limit: int = 50,
    offset: int = 0,
):
    """获取消息历史"""
    service = get_pdf_chat_service()

    await _require_metadata(service, session_id)

    messages = await asyncio.to_thread(service.get_messages, session_id, limit, offset)

    return MessageListResponse(
        success=True,
        messages=[
            Message(
                id=m.id,
                session_id=m.session_id,
                role=m.role,
                content=m.content,
                references=m.references,
                timestamp=m.timestamp.isoformat() if isinstance(m.timestamp, datetime) else m.timestamp,
                blocks=m.blocks if hasattr(m, 'blocks') else [],
                selections=m.selections if hasattr(m, 'selections') else None,
                versions=getattr(m, 'versions', []) or [],
                activeVersion=getattr(m, 'activeVersion', 0) or 0,
                kbCitations=getattr(m, 'kbCitations', []) or [],
            )
            for m in messages
        ],
        total=len(messages),
    )


@router.delete("/sessions/{session_id}/messages", response_model=DeleteResponse)
async def clear_messages(session_id: str):
    """清空会话消息"""
    service = get_pdf_chat_service()

    await _require_metadata(service, session_id)

    success = service.clear_messages(session_id)

    return DeleteResponse(
        success=success,
        message="消息已清空" if success else "清空失败",
    )


@router.get("/sessions/{session_id}/region-image")
async def get_region_image(
    session_id: str,
    page: int,
    bbox: str,
    dpi: int = 200,
):
    """裁剪 PDF 页面指定区域为 PNG 图片

    Args:
        session_id: 会话 ID
        page: 页码 (1-indexed)
        bbox: 边界框 "x0,y0,x1,y1" (归一化 0-1)
        dpi: 渲染 DPI (默认 200)

    Returns:
        PNG 图片
    """
    import fitz
    session = await _require_pdf(get_pdf_chat_service(), session_id)

    # Parse bbox
    try:
        parts = [float(x) for x in bbox.split(",")]
        if len(parts) != 4:
            raise ValueError
        x0, y0, x1, y1 = parts
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="bbox 格式错误，应为 x0,y0,x1,y1 (归一化 0-1)")

    try:
        def _crop_region() -> tuple[bytes, str]:
            """同步 fitz 渲染放线程池，避免阻塞事件循环。

            Returns: (png_bytes, error)；error 非空表示页码超范围。
            """
            doc = fitz.open(session["pdf_path"])
            try:
                if page < 1 or page > len(doc):
                    return b"", f"页码超范围 (1-{len(doc)})"

                pdf_page = doc[page - 1]
                pw, ph = pdf_page.rect.width, pdf_page.rect.height

                # Convert normalized bbox to absolute coordinates
                clip_rect = fitz.Rect(x0 * pw, y0 * ph, x1 * pw, y1 * ph)

                # Add small padding (2% of dimensions)
                pad_x = pw * 0.01
                pad_y = ph * 0.01
                clip_rect = fitz.Rect(
                    max(0, clip_rect.x0 - pad_x),
                    max(0, clip_rect.y0 - pad_y),
                    min(pw, clip_rect.x1 + pad_x),
                    min(ph, clip_rect.y1 + pad_y),
                )

                mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
                pix = pdf_page.get_pixmap(matrix=mat, clip=clip_rect)
                return pix.tobytes("png"), ""
            finally:
                doc.close()

        import asyncio
        img_bytes, err = await asyncio.to_thread(_crop_region)
        if err:
            raise HTTPException(status_code=400, detail=err)

        from fastapi.responses import Response
        return Response(
            content=img_bytes,
            media_type="image/png",
            headers={
                "Cache-Control": "private, max-age=3600",
                "Content-Disposition": f'inline; filename="region_p{page}.png"',
            },
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"裁剪失败: {str(e)}")


@router.get("/sessions/{session_id}/pdf")
async def get_pdf_file(session_id: str):
    """获取会话的PDF文件

    返回PDF文件供前端预览使用。
    """
    from fastapi.responses import FileResponse
    from urllib.parse import quote

    session = await _require_pdf(get_pdf_chat_service(), session_id)
    encoded_filename = quote(session["filename"])
    return FileResponse(
        session["pdf_path"],
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{encoded_filename}",
            "Cache-Control": "private, max-age=3600",
        }
    )


@router.get("/sessions/{session_id}/structure")
async def get_pdf_structure(session_id: str, page: int = None):
    """获取当前分区缓存，读取时不会加载解析模型。

    返回每个元素的 id、页码、类型、标签、归一化边界框和内容。
    """
    service = get_pdf_chat_service()
    session_data = await _require_pdf(service, session_id)
    db = service.db
    current_method = session_data.get("current_parse_method")

    # FIX: 检查结构化状态，允许 "parsing" 状态下也返回已解析的部分数据
    # 这样刷新页面时能保留中途解析的结果
    structure_status = (session_data or {}).get("structure_status", "disabled")
    structure_enabled = structure_status in ("completed", "parsing", "partial")

    # 尝试从数据库读取缓存的元素（按当前方法过滤）
    # FIX: 即使 status 不是 completed，只要有 current_method 就尝试读取
    elements = []
    if current_method or structure_enabled:
        elements = await asyncio.to_thread(
            db.get_structure_elements, session_id, page=page, parse_method=current_method,
        )

    if not elements and not structure_enabled:
        return {"regions": [], "structure_enabled": False, "current_parse_method": None}

    return {
        "regions": elements,
        "structure_enabled": structure_enabled or bool(elements),
        "current_parse_method": current_method,
        "structure_status": structure_status,
    }


@router.get("/sessions/{session_id}/markdown")
async def get_session_markdown(session_id: str):
    """获取 PDF 的 Markdown 转换文本"""
    service = get_pdf_chat_service()
    session = await asyncio.to_thread(service.db.get_pdf_chat_session, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    markdown = session.get("markdown_text") or session.get("full_text") or ""
    return {"success": True, "markdown": markdown}


@router.get("/sessions/{session_id}/paper-analysis")
async def get_session_paper_analysis(session_id: str):
    """获取 PDF session 关联的论文分析数据

    如果该 session 通过 import-to-pdf 导入，则返回关联论文的分析结果。
    """
    session_data = await _require_metadata(get_pdf_chat_service(), session_id)
    paper_id = session_data.get("paper_id")
    if not paper_id:
        return {"has_analysis": False, "paper_id": None}

    # 获取论文数据
    from src.services.paper_service import get_paper_service
    service = get_paper_service()
    paper = service.get_paper(paper_id)
    if not paper:
        return {"has_analysis": False, "paper_id": paper_id}

    # 解析 analysis JSON
    analysis = paper.get("analysis")
    if isinstance(analysis, str):
        try:
            analysis = json.loads(analysis)
        except Exception:
            analysis = {}

    # 扁平化 analysis 字段，让前端 AnalysisPanel 直接读取
    if analysis:
        flat = dict(analysis)
        # 评分：从 evaluation 子对象提取到顶层
        ev = analysis.get("evaluation") or {}
        for k in ("innovation_score", "rigor_score", "clarity_score",
                   "impact_score", "practicality_score", "significance_score",
                   "novelty_score", "methodology_score"):
            if k not in flat and k in ev:
                flat[k] = ev[k]

        # summary / executive_summary
        if "summary" not in flat and "executive_summary" not in flat:
            flat["summary"] = (
                analysis.get("one_sentence_summary")
                or (analysis.get("detailed_analysis") or {}).get("core_contribution")
                or ""
            )

        # key_findings
        if "key_findings" not in flat:
            da = analysis.get("detailed_analysis") or {}
            insights = da.get("key_insights") or da.get("core_contribution") or ""
            if insights:
                flat["key_findings"] = insights

        # methodology (string)
        if isinstance(flat.get("methodology"), dict):
            flat["methodology"] = flat["methodology"].get("summary", "")

        # strengths / weaknesses from critical_analysis
        ca = analysis.get("critical_analysis") or {}
        if "strengths" not in flat and ca.get("strengths"):
            s = ca["strengths"]
            flat["strengths"] = "\n".join(f"• {x}" for x in s) if isinstance(s, list) else s
        if "weaknesses" not in flat and ca.get("weaknesses"):
            w = ca["weaknesses"]
            flat["weaknesses"] = "\n".join(f"• {x}" for x in w) if isinstance(w, list) else w

        analysis = flat

    return {
        "has_analysis": bool(analysis),
        "paper_id": paper_id,
        "title": paper.get("title", ""),
        "score": paper.get("score", 0),
        "recommendation": paper.get("recommendation", ""),
        "is_analyzed": paper.get("is_analyzed", False),
        "analysis": analysis or {},
        "topics": paper.get("topics", ""),
        "authors": paper.get("authors", ""),
        "published_date": paper.get("published_date", ""),
        "source": paper.get("source", ""),
        "has_code": paper.get("has_code", False),
        "code_url": paper.get("code_url", ""),
        "citation_count": paper.get("citation_count", 0),
        "url": paper.get("url", ""),
    }


# =============================================================================
# 重解析任务管理器（防止并发重入）
# =============================================================================


class ReparseTaskManager:
    """会话级重解析任务管理器

    FIX: 增加 acquire 时间戳，支持超时自动释放陈旧锁。
    """

    STALE_TIMEOUT = 300  # 锁超过 5 分钟视为陈旧，自动释放

    def __init__(self):
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._cancel_flags: dict[str, bool] = {}
        self._acquire_times: dict[str, float] = {}

    async def acquire(self, session_id: str) -> asyncio.Lock | None:
        """尝试获取会话锁。成功返回锁实例（用于安全释放），失败返回 None。"""
        import time

        lock = self._locks[session_id]

        # 检查陈旧锁：如果锁被持有超过 STALE_TIMEOUT，强制释放
        if lock.locked():
            acquired_at = self._acquire_times.get(session_id, 0)
            if time.time() - acquired_at > self.STALE_TIMEOUT:
                logger.warning(f"[ReparseTaskManager] 会话 {session_id} 锁超时 ({self.STALE_TIMEOUT}s)，强制释放")
                self._force_release(session_id)
                lock = self._locks[session_id]

        # asyncio.Lock 没有 acquire_nowait，先检查再 await
        if lock.locked():
            return None

        await lock.acquire()
        self._cancel_flags[session_id] = False
        self._acquire_times[session_id] = time.time()
        return lock

    def cancel(self, session_id: str):
        """请求取消当前进行中的解析"""
        self._cancel_flags[session_id] = True

    def is_cancelled(self, session_id: str) -> bool:
        return self._cancel_flags.get(session_id, False)

    def release(self, session_id: str, lock_instance: asyncio.Lock = None):
        """释放会话锁。如果提供 lock_instance，只释放匹配的锁（防止释放新锁）。"""
        current_lock = self._locks.get(session_id)
        if lock_instance is not None and current_lock is not lock_instance:
            # 锁已被 _force_release 替换，不要释放新锁
            logger.info(f"[ReparseTaskManager] 会话 {session_id} 锁已被替换，跳过释放")
            return
        try:
            if current_lock:
                current_lock.release()
        except RuntimeError:
            pass
        self._cancel_flags.pop(session_id, None)
        self._acquire_times.pop(session_id, None)

    def _force_release(self, session_id: str):
        """强制释放锁（用于超时清理）"""
        try:
            self._locks[session_id].release()
        except RuntimeError:
            pass
        # 替换为新锁，避免状态不一致
        self._locks[session_id] = asyncio.Lock()
        self._cancel_flags.pop(session_id, None)
        self._acquire_times.pop(session_id, None)

    def is_busy(self, session_id: str) -> bool:
        """检查会话是否有进行中的任务"""
        return self._locks[session_id].locked()


_reparse_manager = ReparseTaskManager()
# The structure service shares a single Pix2Text instance and GPU context.
# Native parsing and complete cache hits must never wait on a model.
_pdf_model_lock = Lock()


# =============================================================================
# Reparse 请求模型
# =============================================================================
class ReparseRequestModel(BaseModel):
    method: str = "auto"
    currentPage: int = 1
    window: int = 2
    stream: bool = False
    force: bool = False


@router.post("/sessions/{session_id}/reparse")
async def reparse_pdf_structure(session_id: str, request: Request):
    """重新解析 PDF 结构（支持 SSE 渐进解析）

    请求体：
    - method: "auto" | "native" | "pymupdf" | "pix2text" | "mineru"
    - currentPage: 当前浏览页码（用于优先解析）
    - window: 当前页前后各取多少页
    - stream: 是否使用 SSE 流式返回
    - force: 是否强制重新解析（忽略缓存）
    """
    service = get_pdf_chat_service()
    metadata = await _require_pdf(service, session_id)
    session = SessionDetail(**metadata)

    # 解析请求体
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    req = ReparseRequestModel(**body)

    # 获取结构化服务
    from src.services.pdf_structure import CANONICAL_METHODS, get_pdf_structure_service

    struct_service = get_pdf_structure_service()
    resolved_method = struct_service.resolve_method(req.method)
    if resolved_method not in CANONICAL_METHODS:
        raise HTTPException(status_code=400, detail="不支持的分区方法")

    db = service.db
    total_pages = session.page_count

    # 检查缓存完整性
    cached_pages = set(await asyncio.to_thread(
        db.get_parsed_pages, session_id, parse_method=resolved_method,
    ))
    all_pages = set(range(1, total_pages + 1))

    if total_pages < 1:
        raise HTTPException(status_code=400, detail="PDF 没有可解析的页面")
    if cached_pages == all_pages:
        cache_status = "FULL_HIT"
    elif cached_pages:
        cache_status = "PARTIAL_HIT"
    else:
        cache_status = "MISS"

    # Do not force-release a running model or allow its late results to overwrite a new mode.
    if _reparse_manager.is_busy(session_id):
        _reparse_manager.cancel(session_id)
        raise HTTPException(status_code=409, detail="正在停止上一次解析，请稍后重试")

    # FULL_HIT 且非强制：直接返回 JSON
    if cache_status == "FULL_HIT" and not req.force:
        elements = await asyncio.to_thread(
            db.get_structure_elements, session_id, parse_method=resolved_method,
        )
        db.update_pdf_chat_session(session_id, {
            "structure_status": "completed",
            "current_parse_method": resolved_method,
        })
        return {
            "success": True,
            "method": resolved_method,
            "element_count": len(elements),
            "page_count": total_pages,
            "cached": True,
            "cache_status": cache_status,
        }

    # A complete cache remains readable even if the model was later uninstalled.
    if resolved_method == "pix2text" and not struct_service.is_pix2text_available():
        raise HTTPException(status_code=400, detail="服务端未安装 Pix2Text，可改用轻量分区")
    if resolved_method == "mineru" and not struct_service.is_mineru_available():
        raise HTTPException(status_code=400, detail="服务端未安装 MinerU，可改用轻量分区")

    uses_model = resolved_method in ("pix2text", "mineru")
    if uses_model and _pdf_model_lock.locked():
        raise HTTPException(status_code=409, detail="另一个文档正在使用模型，请稍后重试")

    # 非流式模式：全量解析后返回
    if not req.stream:
        if uses_model and not _pdf_model_lock.acquire(blocking=False):
            raise HTTPException(status_code=409, detail="另一个文档正在使用模型，请稍后重试")
        try:
            result = await to_thread.run_sync(
                struct_service.extract_structure, Path(session.pdf_path), session_id, resolved_method,
            )
            if result and result.parse_method != resolved_method:
                return {"success": False, "error": "模型解析失败，请改用轻量分区"}
            if result and result.elements:
                elem_dicts = [e.model_dump() for e in result.elements]
                saved = await asyncio.to_thread(
                    db.save_structure_elements, session_id, elem_dicts, parse_method=result.parse_method,
                )
                if not saved or not await service.update_parsed_document(
                    session_id, result.parse_method, result.markdown_text or "",
                ):
                    raise RuntimeError("无法保存重解析结果")
                return {
                    "success": True,
                    "method": result.parse_method,
                    "element_count": len(result.elements),
                    "page_count": result.page_count,
                    "cached": False,
                    "cache_status": cache_status,
                }
            else:
                return {"success": False, "error": "解析结果为空"}
        except ImportError as e:
            raise HTTPException(status_code=501, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"重新解析失败: {str(e)}")
        finally:
            if uses_model:
                _pdf_model_lock.release()

    return StreamingResponse(
        _stream_reparse(
            session_id=session_id,
            pdf_path=session.pdf_path,
            method=resolved_method,
            current_page=req.currentPage,
            window=req.window,
            cached_pages=cached_pages,
            total_pages=total_pages,
            force=req.force,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def _stream_reparse(
    session_id: str,
    pdf_path: str,
    method: str,
    current_page: int,
    window: int,
    cached_pages: set[int],
    total_pages: int,
    force: bool,
):
    """SSE 渐进解析生成器

    FIX: 使用 asyncio.to_thread 在线程池中运行 CPU 密集型解析，
    避免阻塞事件循环导致取消信号无法处理、客户端断连无法检测。
    """
    from src.services.pdf_structure import get_pdf_structure_service

    struct_service = get_pdf_structure_service()
    db = get_database()

    # 获取任务锁
    acquired_lock = await _reparse_manager.acquire(session_id)
    if not acquired_lock:
        yield f"data: {json.dumps({'type': 'error', 'message': '该会话已有正在进行的解析任务'})}\n\n"
        return

    def event(kind, **payload):
        return "data: " + json.dumps({"type": kind, "method": method, **payload}) + "\n\n"

    def cancelled():
        return not acquired_lock.locked() or _reparse_manager.is_cancelled(session_id)

    def select_method(status):
        if not db.update_pdf_chat_session(session_id, {
            "structure_status": status, "current_parse_method": method,
        }):
            raise RuntimeError("分区状态保存失败")

    activated = False
    completed = False
    owns_model = False
    try:
        if method in ("mineru", "pix2text"):
            owns_model = _pdf_model_lock.acquire(blocking=False)
            if not owns_model:
                yield event("error", message="另一个文档正在使用模型，请稍后重试")
                return
        # Only replace a page after the requested method has produced its result.
        # Sending cached pages with start keeps partially parsed methods isolated.
        if force:
            cached_pages = set()
        cached = await asyncio.to_thread(
            db.get_structure_elements, session_id, parse_method=method,
        ) if cached_pages else []
        done = len(cached_pages)
        yield event("start", done=done, total=total_pages,
                    parsedPages=sorted(cached_pages), elements=cached)

        current_page = max(1, min(current_page, total_pages))
        order = struct_service.schedule_pages_radiating(current_page, total_pages)
        pending = [n for n in order if n not in cached_pages]
        # Prioritize the visible page and keep subsequent batches bounded even
        # when the reader starts near the end of a long document.
        size = max(1, min(2 * window + 1, 10))
        if method == "pix2text":
            yield event("status", message="正在加载 Pix2Text 模型…")
            await to_thread.run_sync(struct_service.ensure_p2t_model)
            size = 1
        elif method == "mineru":
            yield event("status", message="MinerU 正在分析整篇论文…")
            # MinerU analyzes the whole file. Run it once, then stream its pages.
            document = await to_thread.run_sync(
                struct_service.extract_structure, Path(pdf_path), session_id, method,
            )
            if document.parse_method != method or not document.elements:
                raise RuntimeError("MinerU 未返回有效分区，请检查模型或改用轻量分区")
            by_page = defaultdict(list)
            for element in document.elements:
                by_page[element.page].append(element)

        batches = [pending[:1]] + [pending[i:i + size] for i in range(1, len(pending), size)]
        has_regions = bool(cached)
        for pages in batches:
            if not pages:
                continue
            if cancelled():
                yield event("done", done=done, total=total_pages, cancelled=True)
                return
            if method == "mineru":
                elements = [element for page in pages for element in by_page[page]]
            else:
                if method == "pix2text":
                    result = await to_thread.run_sync(
                        struct_service.extract_p2t_single_page, Path(pdf_path), session_id, pages[0],
                    )
                else:
                    result = await asyncio.to_thread(
                        struct_service.extract_pages, Path(pdf_path), session_id, pages, method,
                    )
                if not result or result.parse_method != method:
                    raise RuntimeError("所选方法解析失败，未将其他方法的结果写入缓存")
                elements = result.elements
            if cancelled():
                yield event("done", done=done, total=total_pages, cancelled=True)
                return

            items = [e.model_dump() for e in elements]
            for page in pages:
                group = [item for item in items if item["page"] == page]
                if (group or force) and not await asyncio.to_thread(
                    db.save_structure_elements_page, session_id, page, group, method,
                ):
                    raise RuntimeError(f"第 {page} 页分区保存失败")
            has_regions = has_regions or bool(items)
            if has_regions and not activated:
                select_method("parsing")
                activated = True
            done += len(pages)
            yield event("pages_done", pages=pages, elements=items, done=done, total=total_pages)

        if not has_regions and method in ("pix2text", "mineru"):
            raise RuntimeError("该模型未识别到区域，请检查模型或改用轻量分区")
        if not cancelled():
            select_method("completed")
            completed = True
            yield event("done", done=done, total=total_pages, empty=not has_regions)
    except Exception:
        logger.exception("[Reparse] %s 分区失败", method)
        message = "分区失败，请稍后重试"
        if method in ("pix2text", "mineru"):
            message = "模型加载或识别失败，请检查模型文件与设备，或改用轻量分区"
        yield event("error", message=message)
    finally:
        try:
            if activated and not completed and acquired_lock.locked():
                select_method("partial")
        finally:
            try:
                if owns_model and method == "pix2text":
                    # Starlette cancels the response scope on disconnect. Let the
                    # last inference finish and release it before the next reader.
                    with CancelScope(shield=True):
                        await to_thread.run_sync(struct_service._unload_models)
            finally:
                if owns_model:
                    _pdf_model_lock.release()
                _reparse_manager.release(session_id, lock_instance=acquired_lock)


@router.get("/parse-methods")
async def get_available_parse_methods():
    """获取可用的解析方法"""
    from src.services.pdf_structure import get_pdf_structure_service
    struct_service = get_pdf_structure_service()

    return {
        "methods": [
            {
                "id": "native", "name": "轻量分区",
                "description": "利用 PDF 文字和图形定位区域，无需下载模型",
                "available": True,
            },
            {
                "id": "pix2text", "name": "Pix2Text",
                "description": "可选模型，逐页识别公式和扫描文字",
                "available": struct_service.is_pix2text_available(),
            },
            {
                "id": "mineru", "name": "MinerU",
                "description": "可选模型，整篇分析复杂版式与表格",
                "available": struct_service.is_mineru_available(),
            },
            {
                "id": "pymupdf", "name": "PyMuPDF（旧版）",
                "description": "保留原有解析方式与缓存", "available": True,
            },
        ],
        "auto_target": struct_service.resolve_auto_method(),
    }


# =============================================================================
# 对话线程 API
# =============================================================================

@router.get("/sessions/{session_id}/threads", response_model=ThreadListResponse)
async def list_threads(session_id: str):
    """获取会话的所有对话线程"""
    service = get_pdf_chat_service()

    await _require_metadata(service, session_id)

    threads = await asyncio.to_thread(service.get_threads, session_id)

    return ThreadListResponse(
        success=True,
        threads=[
            ThreadInfo(
                id=t["id"],
                session_id=t["session_id"],
                title=t.get("title"),
                message_count=t.get("message_count", 0),
                created_at=t["created_at"],
                updated_at=t.get("updated_at"),
            )
            for t in threads
        ],
    )


@router.post("/sessions/{session_id}/threads")
async def create_thread(session_id: str, request: CreateThreadRequest):
    """创建新的对话线程"""
    service = get_pdf_chat_service()

    await _require_metadata(service, session_id)

    thread = await asyncio.to_thread(service.create_thread, session_id, request.title)
    if not thread:
        raise HTTPException(status_code=500, detail="创建线程失败")

    return {
        "success": True,
        "thread": ThreadInfo(
            id=thread["id"],
            session_id=thread["session_id"],
            title=thread.get("title"),
            message_count=thread.get("message_count", 0),
            created_at=thread["created_at"],
            updated_at=thread.get("updated_at"),
        ),
    }


@router.get("/threads/{thread_id}")
async def get_thread(thread_id: str):
    """获取单个对话线程"""
    service = get_pdf_chat_service()
    thread = service.get_thread(thread_id)

    if not thread:
        raise HTTPException(status_code=404, detail="线程不存在")

    return {
        "success": True,
        "thread": ThreadInfo(
            id=thread["id"],
            session_id=thread["session_id"],
            title=thread.get("title"),
            message_count=thread.get("message_count", 0),
            created_at=thread["created_at"],
            updated_at=thread.get("updated_at"),
        ),
    }


@router.patch("/threads/{thread_id}", response_model=DeleteResponse)
async def rename_thread(thread_id: str, request: RenameThreadRequest):
    """重命名对话线程"""
    service = get_pdf_chat_service()

    if not service.get_thread(thread_id):
        raise HTTPException(status_code=404, detail="线程不存在")

    success = service.rename_thread(thread_id, request.title)

    return DeleteResponse(
        success=success,
        message="线程已重命名" if success else "重命名失败",
    )


@router.delete("/threads/{thread_id}", response_model=DeleteResponse)
async def delete_thread(thread_id: str):
    """删除对话线程（级联删除消息）"""
    service = get_pdf_chat_service()

    if not service.get_thread(thread_id):
        raise HTTPException(status_code=404, detail="线程不存在")

    success = service.delete_thread(thread_id)

    return DeleteResponse(
        success=success,
        message="线程已删除" if success else "删除失败",
    )


@router.get("/threads/{thread_id}/messages", response_model=MessageListResponse)
async def get_thread_messages(
    thread_id: str,
    limit: int = 50,
    offset: int = 0,
):
    """获取线程的消息列表"""
    service = get_pdf_chat_service()

    thread = service.get_thread(thread_id)
    if not thread:
        raise HTTPException(status_code=404, detail="线程不存在")

    messages = service.get_thread_messages(thread_id, limit, offset)

    return MessageListResponse(
        success=True,
        messages=[
            Message(
                id=m.id,
                session_id=m.session_id,
                role=m.role,
                content=m.content,
                references=m.references,
                timestamp=m.timestamp.isoformat() if isinstance(m.timestamp, datetime) else m.timestamp,
                blocks=m.blocks if hasattr(m, 'blocks') else [],
                selections=m.selections if hasattr(m, 'selections') else None,
                versions=getattr(m, 'versions', []) or [],
                activeVersion=getattr(m, 'activeVersion', 0) or 0,
                kbCitations=getattr(m, 'kbCitations', []) or [],
            )
            for m in messages
        ],
        total=len(messages),
    )


@router.delete("/threads/{thread_id}/messages", response_model=DeleteResponse)
async def clear_thread_messages(thread_id: str):
    """清空线程消息"""
    service = get_pdf_chat_service()

    if not service.get_thread(thread_id):
        raise HTTPException(status_code=404, detail="线程不存在")

    success = service.clear_thread_messages(thread_id)

    return DeleteResponse(
        success=success,
        message="消息已清空" if success else "清空失败",
    )


class DeleteMessagesFromRequest(BaseModel):
    message_id: str


@router.delete("/messages/{message_id}", response_model=DeleteResponse)
async def delete_message(message_id: str):
    """删除单条消息"""
    service = get_pdf_chat_service()

    success = service.delete_message(message_id)

    return DeleteResponse(
        success=success,
        message="消息已删除" if success else "删除失败",
    )


class UpdateBlocksRequest(BaseModel):
    blocks: list = []


class SetVersionRequest(BaseModel):
    index: int


@router.post("/messages/{message_id}/version")
async def set_message_version(message_id: str, request: SetVersionRequest):
    """切换某条助手回答展示的版本（重新生成产生的多版本）"""
    service = get_pdf_chat_service()
    msg = service.set_message_version(message_id, request.index)
    if not msg:
        raise HTTPException(status_code=404, detail="消息或版本不存在")
    return {"success": True, "message": msg}


@router.patch("/messages/{message_id}/blocks")
async def update_message_blocks(message_id: str, request: UpdateBlocksRequest):
    """更新消息的 blocks（工具调用信息）"""
    service = get_pdf_chat_service()

    success = service.update_message_blocks(message_id, request.blocks)

    return {
        "success": success,
        "message": "blocks 已更新" if success else "更新失败",
    }


@router.post("/threads/{thread_id}/messages/delete-from", response_model=DeleteResponse)
async def delete_messages_from(thread_id: str, request: DeleteMessagesFromRequest):
    """删除从指定消息开始的所有后续消息（包括指定消息）"""
    service = get_pdf_chat_service()

    if not service.get_thread(thread_id):
        raise HTTPException(status_code=404, detail="线程不存在")

    deleted_count = service.delete_messages_from(thread_id, request.message_id)

    return DeleteResponse(
        success=deleted_count > 0,
        message=f"已删除 {deleted_count} 条消息" if deleted_count > 0 else "没有消息被删除",
    )
