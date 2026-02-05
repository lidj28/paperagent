"""PDF Chat API 路由

提供PDF问答功能的REST API接口。
"""

from datetime import datetime
from typing import Optional
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import json

from src.services.pdf_chat import get_pdf_chat_service
from src.models.pdf_chat import ChatRequest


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


class Message(BaseModel):
    id: str
    session_id: str
    role: str
    content: str
    references: list[str] = []
    timestamp: str
    blocks: list[dict] = []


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

    return FileResponse(
        session.pdf_path,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{session.filename}"',
            "Cache-Control": "private, max-age=3600",
        }
    )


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
