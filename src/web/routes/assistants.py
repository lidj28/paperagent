"""Assistants Routes - 助手与话题管理 API

提供助手 CRUD、话题 CRUD 和话题消息管理接口。
"""

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional

from src.models.assistant import (
    AssistantCreateRequest,
    AssistantUpdateRequest,
    TopicCreateRequest,
    TopicUpdateRequest,
)
from src.services.assistant_service import get_assistant_service

router = APIRouter(prefix="/api/assistants", tags=["assistants"])


# ==================== Assistant Routes ====================


@router.get("")
async def list_assistants():
    """获取所有助手"""
    service = get_assistant_service()
    assistants = service.list_assistants()
    return {"success": True, "assistants": assistants}


@router.post("")
async def create_assistant(req: AssistantCreateRequest):
    """创建助手"""
    service = get_assistant_service()
    assistant = service.create_assistant(req.model_dump())
    if not assistant:
        raise HTTPException(status_code=500, detail="Failed to create assistant")
    return {"success": True, "assistant": assistant}


@router.get("/{assistant_id}")
async def get_assistant(assistant_id: str):
    """获取单个助手"""
    service = get_assistant_service()
    assistant = service.get_assistant(assistant_id)
    if not assistant:
        raise HTTPException(status_code=404, detail="Assistant not found")
    return {"success": True, "assistant": assistant}


@router.put("/{assistant_id}")
async def update_assistant(assistant_id: str, req: AssistantUpdateRequest):
    """更新助手"""
    service = get_assistant_service()
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    if not updates:
        return {"success": True, "assistant": service.get_assistant(assistant_id)}

    assistant = service.update_assistant(assistant_id, updates)
    if not assistant:
        raise HTTPException(status_code=404, detail="Assistant not found")
    return {"success": True, "assistant": assistant}


@router.delete("/{assistant_id}")
async def delete_assistant(assistant_id: str):
    """删除助手"""
    service = get_assistant_service()
    assistant = service.get_assistant(assistant_id)
    if not assistant:
        raise HTTPException(status_code=404, detail="Assistant not found")
    if assistant.get('isBuiltIn'):
        raise HTTPException(status_code=400, detail="Cannot delete built-in assistant")

    success = service.delete_assistant(assistant_id)
    return {"success": success}


@router.post("/{assistant_id}/set-default")
async def set_default_assistant(assistant_id: str):
    """设置默认助手"""
    service = get_assistant_service()
    if not service.get_assistant(assistant_id):
        raise HTTPException(status_code=404, detail="Assistant not found")

    success = service.set_default_assistant(assistant_id)
    return {"success": success}


# ==================== Topic Routes ====================


@router.get("/{assistant_id}/topics")
async def list_topics(assistant_id: str):
    """获取助手的所有话题"""
    service = get_assistant_service()
    if not service.get_assistant(assistant_id):
        raise HTTPException(status_code=404, detail="Assistant not found")

    topics = service.get_topics(assistant_id)
    return {"success": True, "topics": topics}


@router.post("/{assistant_id}/topics")
async def create_topic(assistant_id: str, req: TopicCreateRequest):
    """创建话题"""
    service = get_assistant_service()
    topic = service.create_topic(
        assistant_id,
        name=req.name,
        prompt_override=req.prompt_override,
    )
    if not topic:
        raise HTTPException(status_code=404, detail="Assistant not found")
    return {"success": True, "topic": topic}


# Topic routes use /api/topics prefix for direct access by topic_id
topics_router = APIRouter(prefix="/api/topics", tags=["topics"])


@topics_router.get("/{topic_id}")
async def get_topic(topic_id: str):
    """获取话题"""
    service = get_assistant_service()
    topic = service.get_topic(topic_id)
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found")
    return {"success": True, "topic": topic}


@topics_router.put("/{topic_id}")
async def update_topic(topic_id: str, req: TopicUpdateRequest):
    """更新话题"""
    service = get_assistant_service()
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    topic = service.update_topic(topic_id, updates)
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found")
    return {"success": True, "topic": topic}


@topics_router.delete("/{topic_id}")
async def delete_topic(topic_id: str):
    """删除话题"""
    service = get_assistant_service()
    success = service.delete_topic(topic_id)
    if not success:
        raise HTTPException(status_code=404, detail="Topic not found")
    return {"success": success}


# ==================== Topic Message Routes ====================


@topics_router.get("/{topic_id}/messages")
async def get_topic_messages(
    topic_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """获取话题消息"""
    service = get_assistant_service()
    if not service.get_topic(topic_id):
        raise HTTPException(status_code=404, detail="Topic not found")

    messages = service.get_messages(topic_id, limit, offset)

    # 估算 token 数
    total_chars = sum(len(m.get('content', '')) for m in messages)
    token_estimate = total_chars // 4

    return {
        "success": True,
        "messages": messages,
        "tokenEstimate": token_estimate,
    }


@topics_router.delete("/{topic_id}/messages")
async def clear_topic_messages(topic_id: str):
    """清除话题消息"""
    service = get_assistant_service()
    if not service.get_topic(topic_id):
        raise HTTPException(status_code=404, detail="Topic not found")

    success = service.clear_messages(topic_id)
    return {"success": success}


@topics_router.post("/{topic_id}/context-clear")
async def insert_context_clear(topic_id: str):
    """插入上下文清除标记"""
    service = get_assistant_service()
    if not service.get_topic(topic_id):
        raise HTTPException(status_code=404, detail="Topic not found")

    msg = service.insert_context_clear(topic_id)
    return {"success": bool(msg), "message": msg}


@topics_router.delete("/{topic_id}/messages/from/{message_id}")
async def delete_messages_from(topic_id: str, message_id: str):
    """删除某条消息及之后的所有消息"""
    service = get_assistant_service()
    deleted = service.delete_messages_from(topic_id, message_id)
    return {"success": True, "deleted": deleted}


class MessageVersionRequest(BaseModel):
    """切换回答版本"""
    index: int


@topics_router.put("/{topic_id}/messages/{message_id}/version")
async def set_message_version(topic_id: str, message_id: str, request: MessageVersionRequest):
    """切换某条回复展示的版本（重新生成产生的多版本之间左右切换）"""
    from src.services.database import get_database
    updated = get_database().set_active_message_version(message_id, request.index)
    if not updated:
        raise HTTPException(status_code=404, detail="消息或版本不存在")
    return {"success": True, "message": updated}
