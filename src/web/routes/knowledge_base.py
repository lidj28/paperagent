"""知识库 API 路由

前缀: /api/kb
"""

import asyncio
import logging
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from src.models.knowledge_base import (
    AddNoteRequest,
    AddUrlRequest,
    CreateKnowledgeBaseRequest,
    KnowledgeBaseResponse,
    KnowledgeItemResponse,
    SearchRequest,
    SearchResponse,
    SearchResult,
    UpdateKnowledgeBaseRequest,
)
from src.services.knowledge_base import get_knowledge_base_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/kb", tags=["knowledge-base"])


# =============================================================================
# 知识库 CRUD
# =============================================================================


@router.get("/bases")
async def list_knowledge_bases(limit: int = 50, offset: int = 0):
    """列出知识库"""
    try:
        service = get_knowledge_base_service()
        bases = service.list_knowledge_bases(limit, offset)
        return {
            "success": True,
            "bases": [KnowledgeBaseResponse(**b) for b in bases],
            "total": len(bases),
        }
    except Exception as e:
        logger.error(f"[KB API] 列出知识库失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/bases")
async def create_knowledge_base(request: CreateKnowledgeBaseRequest):
    """创建知识库"""
    try:
        service = get_knowledge_base_service()
        result = service.create_knowledge_base(request.model_dump())
        return {"success": True, "base": KnowledgeBaseResponse(**result)}
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except Exception as e:
        logger.error(f"[KB API] 创建知识库失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/bases/{base_id}")
async def get_knowledge_base(base_id: str):
    """获取知识库详情（含 items 列表）"""
    try:
        service = get_knowledge_base_service()
        base = service.get_knowledge_base(base_id)
        if not base:
            raise HTTPException(status_code=404, detail="知识库不存在")
        items = service.get_items(base_id)
        return {
            "success": True,
            "base": KnowledgeBaseResponse(**base),
            "items": [KnowledgeItemResponse(**i) for i in items],
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 获取知识库失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.patch("/bases/{base_id}")
async def update_knowledge_base(base_id: str, request: UpdateKnowledgeBaseRequest):
    """更新知识库设置"""
    try:
        service = get_knowledge_base_service()
        updates = request.model_dump(exclude_none=True)
        if not updates:
            raise HTTPException(status_code=400, detail="没有需要更新的字段")
        ok = service.update_knowledge_base(base_id, updates)
        if not ok:
            raise HTTPException(status_code=404, detail="知识库不存在")
        return {"success": True, "message": "知识库已更新"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 更新知识库失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/bases/{base_id}")
async def delete_knowledge_base(base_id: str):
    """删除知识库"""
    try:
        service = get_knowledge_base_service()
        ok = service.delete_knowledge_base(base_id)
        if not ok:
            raise HTTPException(status_code=404, detail="知识库不存在")
        return {"success": True, "message": "知识库已删除"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 删除知识库失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# 知识条目管理
# =============================================================================


@router.post("/bases/{base_id}/documents")
async def upload_document(
    base_id: str,
    file: UploadFile = File(...),
):
    """上传文件到知识库"""
    try:
        service = get_knowledge_base_service()
        # 验证知识库存在
        base = service.get_knowledge_base(base_id)
        if not base:
            raise HTTPException(status_code=404, detail="知识库不存在")

        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="文件为空")

        # 100MB 限制
        if len(content) > 100 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="文件过大，最大支持 100MB")

        item = await service.add_document(
            base_id=base_id,
            file_content=content,
            filename=file.filename or "unknown",
            mime_type=file.content_type or "",
        )
        return {"success": True, "item": KnowledgeItemResponse(**item)}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 上传文档失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/bases/{base_id}/urls")
async def add_url(base_id: str, request: AddUrlRequest):
    """添加 URL 到知识库"""
    try:
        service = get_knowledge_base_service()
        base = service.get_knowledge_base(base_id)
        if not base:
            raise HTTPException(status_code=404, detail="知识库不存在")

        item = await service.add_url(base_id, request.url, request.title)
        return {"success": True, "item": KnowledgeItemResponse(**item)}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 添加 URL 失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/bases/{base_id}/notes")
async def add_note(base_id: str, request: AddNoteRequest):
    """添加笔记到知识库"""
    try:
        service = get_knowledge_base_service()
        base = service.get_knowledge_base(base_id)
        if not base:
            raise HTTPException(status_code=404, detail="知识库不存在")

        item = await service.add_note(base_id, request.title, request.content)
        return {"success": True, "item": KnowledgeItemResponse(**item)}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 添加笔记失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/bases/{base_id}/items")
async def list_items(base_id: str):
    """列出知识库的所有条目"""
    try:
        service = get_knowledge_base_service()
        base = service.get_knowledge_base(base_id)
        if not base:
            raise HTTPException(status_code=404, detail="知识库不存在")

        items = service.get_items(base_id)
        return {
            "success": True,
            "items": [KnowledgeItemResponse(**i) for i in items],
            "total": len(items),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 列出条目失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/bases/{base_id}/items/{item_id}/status")
async def get_item_status(base_id: str, item_id: str):
    """查询条目处理状态"""
    try:
        service = get_knowledge_base_service()
        item = service.get_item(item_id)
        if not item or item.get("base_id") != base_id:
            raise HTTPException(status_code=404, detail="条目不存在")
        return {
            "success": True,
            "status": item.get("status", "unknown"),
            "progress": item.get("progress", 0),
            "error": item.get("error"),
            "chunk_count": item.get("chunk_count", 0),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 查询状态失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/bases/{base_id}/items/{item_id}")
async def delete_item(base_id: str, item_id: str):
    """删除条目"""
    try:
        service = get_knowledge_base_service()
        item = service.get_item(item_id)
        if not item or item.get("base_id") != base_id:
            raise HTTPException(status_code=404, detail="条目不存在")

        ok = service.delete_item(item_id)
        if not ok:
            raise HTTPException(status_code=500, detail="删除失败")
        return {"success": True, "message": "条目已删除"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 删除条目失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/bases/{base_id}/items/{item_id}/retry")
async def retry_item(base_id: str, item_id: str):
    """重试失败的条目"""
    try:
        service = get_knowledge_base_service()
        item = service.get_item(item_id)
        if not item or item.get("base_id") != base_id:
            raise HTTPException(status_code=404, detail="条目不存在")

        if item.get("status") not in ("error", "failed"):
            raise HTTPException(status_code=400, detail="只能重试失败的条目")

        # 重置状态并重新处理
        service.db.update_knowledge_item(item_id, {
            "status": "pending",
            "progress": 0,
            "error": None,
        })
        asyncio.create_task(service._process_item(base_id, item_id))

        return {"success": True, "message": "已重新开始处理"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 重试条目失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# 检索
# =============================================================================


@router.post("/search")
async def search(request: SearchRequest):
    """向量检索

    请求体需包含 base_id 字段指定搜索的知识库，
    或在 base_ids 中指定多个知识库。
    """
    try:
        service = get_knowledge_base_service()

        if not request.base_ids and not request.base_id:
            raise HTTPException(status_code=400, detail="请指定 base_id 或 base_ids")

        all_results = []
        targets = request.base_ids if request.base_ids else [request.base_id]

        for bid in targets:
            results = await service.search(
                base_id=bid,
                query=request.query,
                top_k=request.top_k,
                threshold=request.threshold,
            )
            all_results.extend(results)

        # 按分数排序
        all_results.sort(key=lambda x: x["score"], reverse=True)
        if request.top_k:
            all_results = all_results[: request.top_k]

        return SearchResponse(
            query=request.query,
            results=[SearchResult(**r) for r in all_results],
            total=len(all_results),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 搜索失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
