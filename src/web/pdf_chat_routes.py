"""PDF Chat API 路由

提供PDF问答功能的REST API接口。
"""

from datetime import datetime
from typing import Optional
from pathlib import Path
import logging
import uuid
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import json

from src.services.pdf_chat import get_pdf_chat_service
from src.services.database import get_database
from src.models.pdf_chat import ChatRequest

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
            )
            for s in sessions
        ],
        total=len(sessions),
    )


@router.get("/sessions/{session_id}")
async def get_session(session_id: str):
    """获取会话详情"""
    service = get_pdf_chat_service()
    session = service.get_session(session_id)

    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")

    # 获取 paper_id（从 DB 读取，PDFChatSession model 可能没有此字段）
    db = get_database()
    session_data = db.get_pdf_chat_session(session_id)
    paper_id = (session_data or {}).get("paper_id")

    return {
        "success": True,
        "session": SessionDetail(
            id=session.id,
            title=session.title,
            filename=session.filename,
            pdf_path=session.pdf_path,
            page_count=session.page_count,
            text_length=session.text_length,
            indexed_chunks=session.indexed_chunks,
            created_at=session.created_at.isoformat() if isinstance(session.created_at, datetime) else session.created_at,
            updated_at=session.updated_at.isoformat() if session.updated_at else None,
            last_message_at=session.last_message_at.isoformat() if session.last_message_at else None,
            paper_id=paper_id,
        ),
    }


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
    session = service.get_session(session_id)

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

    if not service.get_session(session_id):
        raise HTTPException(status_code=404, detail="会话不存在")

    success = service.delete_session(session_id)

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

    session = service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")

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

    if not service.get_session(session_id):
        raise HTTPException(status_code=404, detail="会话不存在")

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
                reasoning_effort=request.reasoning_effort,
                skill_id=request.skill_id,
                assistant_id=request.assistant_id,
                context_count=request.context_count,
                enable_pdf_context=request.enable_pdf_context,
                attachments=request.attachments,
                selections=request.selections,
                context_range=request.context_range,
                knowledge_base_ids=request.knowledge_base_ids,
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


@router.get("/sessions/{session_id}/messages", response_model=MessageListResponse)
async def get_messages(
    session_id: str,
    limit: int = 50,
    offset: int = 0,
):
    """获取消息历史"""
    service = get_pdf_chat_service()

    if not service.get_session(session_id):
        raise HTTPException(status_code=404, detail="会话不存在")

    messages = service.get_messages(session_id, limit, offset)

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
            )
            for m in messages
        ],
        total=len(messages),
    )


@router.delete("/sessions/{session_id}/messages", response_model=DeleteResponse)
async def clear_messages(session_id: str):
    """清空会话消息"""
    service = get_pdf_chat_service()

    if not service.get_session(session_id):
        raise HTTPException(status_code=404, detail="会话不存在")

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
    import io
    import os

    service = get_pdf_chat_service()
    session = service.get_session(session_id)

    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    if not session.pdf_path or not os.path.exists(session.pdf_path):
        raise HTTPException(status_code=404, detail="PDF文件不存在")

    # Parse bbox
    try:
        parts = [float(x) for x in bbox.split(",")]
        if len(parts) != 4:
            raise ValueError
        x0, y0, x1, y1 = parts
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="bbox 格式错误，应为 x0,y0,x1,y1 (归一化 0-1)")

    try:
        doc = fitz.open(session.pdf_path)
        if page < 1 or page > len(doc):
            doc.close()
            raise HTTPException(status_code=400, detail=f"页码超范围 (1-{len(doc)})")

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
        img_bytes = pix.tobytes("png")
        doc.close()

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
    import os

    service = get_pdf_chat_service()
    session = service.get_session(session_id)

    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")

    if not session.pdf_path or not os.path.exists(session.pdf_path):
        raise HTTPException(status_code=404, detail="PDF文件不存在")

    from urllib.parse import quote

    encoded_filename = quote(session.filename)
    return FileResponse(
        session.pdf_path,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{encoded_filename}",
            "Cache-Control": "private, max-age=3600",
        }
    )


@router.get("/sessions/{session_id}/structure")
async def get_pdf_structure(session_id: str, page: int = None):
    """获取 PDF 结构化元素（从数据库缓存读取，首次请求触发懒解析）

    返回每个元素的 id、页码、类型、标签、归一化边界框和内容。
    """
    import os

    service = get_pdf_chat_service()
    session = service.get_session(session_id)

    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")

    if not session.pdf_path or not os.path.exists(session.pdf_path):
        raise HTTPException(status_code=404, detail="PDF文件不存在")

    db = get_database()

    # 获取当前使用的解析方法
    session_data = db.get_pdf_chat_session(session_id)
    current_method = (session_data or {}).get("current_parse_method", None)

    # FIX: 检查结构化状态，允许 "parsing" 状态下也返回已解析的部分数据
    # 这样刷新页面时能保留中途解析的结果
    structure_status = (session_data or {}).get("structure_status", "disabled")
    structure_enabled = structure_status in ("completed", "parsing")

    # 尝试从数据库读取缓存的元素（按当前方法过滤）
    # FIX: 即使 status 不是 completed，只要有 current_method 就尝试读取
    elements = []
    if current_method:
        elements = db.get_structure_elements(session_id, page=page, parse_method=current_method)
    elif structure_enabled:
        # 如果没有记录 current_method 但状态是已解析，尝试读取所有元素
        elements = db.get_structure_elements(session_id, page=page, parse_method=None)

    if not elements and not structure_enabled:
        return {"regions": [], "structure_enabled": False, "current_parse_method": None}

    return {"regions": elements, "structure_enabled": structure_enabled or len(elements) > 0, "current_parse_method": current_method}


@router.get("/sessions/{session_id}/markdown")
async def get_session_markdown(session_id: str):
    """获取 PDF 的 Markdown 转换文本"""
    service = get_pdf_chat_service()
    session = service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")

    db = get_database()
    session_data = db.get_pdf_chat_session(session_id)
    markdown = (session_data or {}).get("markdown_text", "") or session.full_text or ""
    return {"success": True, "markdown": markdown}


@router.get("/sessions/{session_id}/paper-analysis")
async def get_session_paper_analysis(session_id: str):
    """获取 PDF session 关联的论文分析数据

    如果该 session 通过 import-to-pdf 导入，则返回关联论文的分析结果。
    """
    db = get_database()
    session_data = db.get_pdf_chat_session(session_id)
    if not session_data:
        raise HTTPException(status_code=404, detail="会话不存在")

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
import asyncio
from collections import defaultdict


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
    - method: "auto" | "pymupdf" | "pix2text" | "mineru"
    - currentPage: 当前浏览页码（用于优先解析）
    - window: 当前页前后各取多少页
    - stream: 是否使用 SSE 流式返回
    - force: 是否强制重新解析（忽略缓存）
    """
    import os

    service = get_pdf_chat_service()
    session = service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    if not session.pdf_path or not os.path.exists(session.pdf_path):
        raise HTTPException(status_code=404, detail="PDF文件不存在")

    # 解析请求体
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    req = ReparseRequestModel(**body)

    # 获取结构化服务
    from src.services.pdf_structure import get_pdf_structure_service
    struct_service = get_pdf_structure_service()

    # 规范化 method
    resolved_method = struct_service.resolve_method(req.method)

    db = get_database()
    total_pages = session.page_count

    # 检查缓存完整性
    cached_pages = set(db.get_parsed_pages(session_id, parse_method=resolved_method))
    all_pages = set(range(1, total_pages + 1))

    if cached_pages == all_pages:
        cache_status = "FULL_HIT"
    elif cached_pages:
        cache_status = "PARTIAL_HIT"
    else:
        cache_status = "MISS"

    # FULL_HIT 且非强制：直接返回 JSON
    if cache_status == "FULL_HIT" and not req.force:
        elements = db.get_structure_elements(session_id, parse_method=resolved_method)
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

    # 非流式模式：全量解析后返回
    if not req.stream:
        try:
            result = struct_service.extract_structure(
                Path(session.pdf_path), session_id, method=resolved_method
            )
            if result and result.elements:
                elem_dicts = [e.model_dump() for e in result.elements]
                db.save_structure_elements(session_id, elem_dicts, parse_method=result.parse_method)
                db.update_pdf_chat_session(session_id, {
                    "structure_status": "completed",
                    "markdown_text": result.markdown_text or "",
                    "current_parse_method": result.parse_method,
                })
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

    # 流式模式：SSE 渐进解析
    # 检查是否已有进行中的任务，发取消信号并等待释放
    if _reparse_manager.is_busy(session_id):
        _reparse_manager.cancel(session_id)
        # 等待锁释放（最多 5 秒 — 线程池中的批次解析完成后即释放）
        for _ in range(50):
            await asyncio.sleep(0.1)
            if not _reparse_manager.is_busy(session_id):
                break
        else:
            # 超时仍未释放，强制释放陈旧锁
            logger.warning(f"[Reparse] 会话 {session_id} 等待锁释放超时，强制释放")
            _reparse_manager._force_release(session_id)

    async def _ensure_lock_released():
        """BackgroundTask: 确保锁在 SSE 结束后一定释放（防止 async generator finally 未执行）"""
        if _reparse_manager.is_busy(session_id):
            logger.warning(f"[Reparse] BackgroundTask 检测到会话 {session_id} 锁未释放，强制释放")
            _reparse_manager._force_release(session_id)

    from starlette.background import BackgroundTask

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
        background=BackgroundTask(_ensure_lock_released),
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

    try:
        # 强制模式清空缓存
        if force:
            cached_pages = set()
            db.delete_structure_elements_by_method(session_id, method)

        # 生成页面调度
        batches = struct_service.schedule_pages(current_page, window, total_pages)
        done_count = len(cached_pages)

        # Pix2Text: 预加载模型，避免逐页重复加载
        if method == "pix2text":
            try:
                await asyncio.to_thread(struct_service.ensure_p2t_model)
            except Exception as e:
                yield f"data: {json.dumps({'type': 'error', 'message': f'Pix2Text 模型加载失败: {str(e)}'})}\n\n"
                return

        # 发送 start 事件（包含方法名供前端展示）
        method_labels = {
            "pymupdf": "轻量模式 (PyMuPDF)",
            "pix2text": "标准模式 (Pix2Text)",
            "mineru": "高级模式 (MinerU)",
        }

        # FIX: 在解析开始时设置状态为 "parsing"，这样刷新页面时能返回已解析的部分结果
        db.update_pdf_chat_session(session_id, {
            "structure_status": "parsing",
            "current_parse_method": method,
        })

        yield f"data: {json.dumps({'type': 'start', 'method': method, 'methodLabel': method_labels.get(method, method), 'done': done_count, 'total': total_pages, 'parsedPages': sorted(cached_pages)})}\n\n"

        # Pix2Text: 逐页辐射式流式，从当前页向外扩展
        if method == "pix2text":
            radiating_pages = struct_service.schedule_pages_radiating(current_page, total_pages)
            for page_num in radiating_pages:
                if _reparse_manager.is_cancelled(session_id):
                    yield f"data: {json.dumps({'type': 'done', 'method': method, 'done': done_count, 'total': total_pages, 'cancelled': True})}\n\n"
                    break

                if page_num in cached_pages:
                    continue

                try:
                    await asyncio.sleep(0)
                    result = await asyncio.to_thread(
                        struct_service.extract_p2t_single_page,
                        Path(pdf_path), session_id, page_num
                    )

                    if _reparse_manager.is_cancelled(session_id):
                        yield f"data: {json.dumps({'type': 'done', 'method': method, 'done': done_count, 'total': total_pages, 'cancelled': True})}\n\n"
                        break

                    if result and result.elements:
                        db.save_structure_elements_page(
                            session_id, page_num,
                            [e.model_dump() for e in result.elements],
                            method
                        )

                    done_count += 1
                    cached_pages.add(page_num)

                    yield f"data: {json.dumps({'type': 'pages_done', 'method': method, 'pages': [page_num], 'elements': [e.model_dump() for e in (result.elements if result else [])], 'done': done_count, 'total': total_pages})}\n\n"

                except Exception as e:
                    logger.error(f"[Reparse] p2t 单页解析失败 page={page_num}: {e}")
                    yield f"data: {json.dumps({'type': 'error', 'message': f'页面 {page_num} 解析失败: {str(e)}'})}\n\n"

        # 其他方法：批量处理
        else:
            for batch in batches:
                if _reparse_manager.is_cancelled(session_id):
                    yield f"data: {json.dumps({'type': 'done', 'method': method, 'done': done_count, 'total': total_pages, 'cancelled': True})}\n\n"
                    break

                pages_to_parse = [p for p in batch if p not in cached_pages]
                if not pages_to_parse:
                    continue

                try:
                    await asyncio.sleep(0)
                    if _reparse_manager.is_cancelled(session_id):
                        yield f"data: {json.dumps({'type': 'done', 'method': method, 'done': done_count, 'total': total_pages, 'cancelled': True})}\n\n"
                        break

                    result = await asyncio.to_thread(
                        struct_service.extract_pages,
                        Path(pdf_path), session_id, pages_to_parse, method
                    )

                    if _reparse_manager.is_cancelled(session_id):
                        yield f"data: {json.dumps({'type': 'done', 'method': method, 'done': done_count, 'total': total_pages, 'cancelled': True})}\n\n"
                        break

                    if result and result.elements:
                        for page in pages_to_parse:
                            page_elements = [e for e in result.elements if e.page == page]
                            if page_elements:
                                db.save_structure_elements_page(
                                    session_id, page,
                                    [e.model_dump() for e in page_elements],
                                    method
                                )

                        done_count += len(pages_to_parse)
                        cached_pages.update(pages_to_parse)

                        yield f"data: {json.dumps({'type': 'pages_done', 'method': method, 'pages': pages_to_parse, 'elements': [e.model_dump() for e in result.elements], 'done': done_count, 'total': total_pages})}\n\n"

                except Exception as e:
                    logger.error(f"[Reparse] 批次解析失败 pages={pages_to_parse}: {e}")
                    yield f"data: {json.dumps({'type': 'error', 'message': f'页面 {pages_to_parse} 解析失败: {str(e)}'})}\n\n"

        # 更新会话状态
        db.update_pdf_chat_session(session_id, {
            "structure_status": "completed",
            "current_parse_method": method,
        })

        # 发送 done 事件
        if not _reparse_manager.is_cancelled(session_id):
            yield f"data: {json.dumps({'type': 'done', 'method': method, 'done': done_count, 'total': total_pages})}\n\n"

    except Exception as e:
        logger.error(f"[Reparse] SSE 解析失败: {e}")
        yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
    finally:
        _reparse_manager.release(session_id, lock_instance=acquired_lock)
        struct_service.clear_mineru_cache(pdf_path, session_id)
        # Pix2Text 流式模式：解析完成后卸载模型释放显存
        if method == "pix2text":
            struct_service._unload_models()


@router.get("/parse-methods")
async def get_available_parse_methods():
    """获取可用的解析方法"""
    from src.services.pdf_structure import get_pdf_structure_service
    struct_service = get_pdf_structure_service()
    
    pix2text_available = struct_service.is_pix2text_available()
    
    return {
        "methods": [
            {
                "id": "pymupdf",
                "name": "轻量模式",
                "description": "PyMuPDF4LLM — 快速解析，零额外依赖",
                "available": True,
            },
            {
                "id": "pix2text",
                "name": "标准模式",
                "description": "Pix2Text — 精确公式/表格/图片检测，小模型（~200-400MB）",
                "available": pix2text_available,
            },
            {
                "id": "mineru",
                "name": "高级模式",
                "description": "MinerU — 最精确的结构化提取，大模型（~2GB）",
                "available": struct_service.is_mineru_available(),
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

    if not service.get_session(session_id):
        raise HTTPException(status_code=404, detail="会话不存在")

    threads = service.get_threads(session_id)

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

    if not service.get_session(session_id):
        raise HTTPException(status_code=404, detail="会话不存在")

    thread = service.create_thread(session_id, request.title)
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
