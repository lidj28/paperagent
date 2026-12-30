"""Memory Routes - 记忆管理 API

提供跨会话记忆事实的 CRUD 和自动提取接口。
"""

import sqlite3

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional

from src.models.assistant import (
    MemoryFactCreateRequest,
    MemoryFactUpdateRequest,
)
from src.services.user_memory import get_user_memory_service

router = APIRouter(prefix="/api/memory", tags=["memory"])


# ==================== Request Models ====================

class ExtractRequest(BaseModel):
    """事实提取请求"""
    messages: list[dict]
    assistant_id: Optional[str] = None
    topic_id: Optional[str] = None


# ==================== Routes ====================


@router.get("/facts")
async def list_facts(assistant_id: Optional[str] = Query(None)):
    """获取记忆事实列表"""
    service = get_user_memory_service()
    facts = service.get_facts(assistant_id)
    return {"success": True, "facts": facts}


@router.post("/facts")
async def add_fact(req: MemoryFactCreateRequest):
    """手动添加记忆事实"""
    service = get_user_memory_service()
    fact = service.add_fact(req.model_dump())
    if not fact:
        raise HTTPException(status_code=500, detail="Failed to add fact")
    return {"success": True, "fact": fact}


@router.get("/facts/{fact_id}")
async def get_fact(fact_id: str):
    """获取单个记忆事实"""
    service = get_user_memory_service()
    fact = service.get_fact(fact_id)
    if not fact:
        raise HTTPException(status_code=404, detail="Fact not found")
    return {"success": True, "fact": fact}


@router.put("/facts/{fact_id}")
async def update_fact(fact_id: str, req: MemoryFactUpdateRequest):
    """更新记忆事实"""
    service = get_user_memory_service()
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    fact = service.update_fact(fact_id, updates)
    if not fact:
        raise HTTPException(status_code=404, detail="Fact not found")
    return {"success": True, "fact": fact}


@router.delete("/facts/{fact_id}")
async def delete_fact(fact_id: str):
    """删除记忆事实"""
    service = get_user_memory_service()
    success = service.delete_fact(fact_id)
    if not success:
        raise HTTPException(status_code=404, detail="Fact not found")
    return {"success": success}


@router.delete("/facts")
async def clear_facts(assistant_id: Optional[str] = Query(None)):
    """清除记忆事实"""
    service = get_user_memory_service()
    try:
        deleted = service.clear_facts(assistant_id)
    except sqlite3.Error as exc:
        raise HTTPException(status_code=500, detail="记忆清除失败，请检查本地存储") from exc
    return {"success": True, "deleted": deleted}


@router.post("/extract")
async def extract_facts(req: ExtractRequest):
    """从对话消息中提取事实并更新记忆"""
    service = get_user_memory_service()

    # 提取事实
    facts = await service.extract_facts(req.messages)
    if not facts:
        return {"success": True, "facts": [], "stats": {"added": 0, "updated": 0, "skipped": 0}}

    # 更新记忆
    stats = await service.update_memory(
        assistant_id=req.assistant_id,
        new_facts=facts,
        source_topic_id=req.topic_id,
    )

    return {"success": True, "extractedFacts": facts, "stats": stats}
