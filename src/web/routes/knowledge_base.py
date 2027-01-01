"""知识库 API 路由

前缀: /api/kb
"""

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from src.models.knowledge_base import (
    AddNoteRequest,
    AddUrlRequest,
    CreateKnowledgeBaseRequest,
    ImportDirectoryRequest,
    KnowledgeBaseResponse,
    KnowledgeItemResponse,
    SearchRequest,
    SearchResponse,
    SearchResult,
    UpdateKnowledgeBaseRequest,
)
from src.services.knowledge_base import close_knowledge_base_service, get_knowledge_base_service

logger = logging.getLogger(__name__)

@asynccontextmanager
async def _lifespan(app):
    service = get_knowledge_base_service()
    try:
        await service.resume_pending()
        yield
    finally:
        await service.stop_processing()
        close_knowledge_base_service()


router = APIRouter(prefix="/api/kb", tags=["knowledge-base"], lifespan=_lifespan)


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
        return {"success": True, "message": "知识库已更新",
                "base": KnowledgeBaseResponse(**service.get_knowledge_base(base_id))}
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


@router.post("/bases/{base_id}/directory")
async def import_directory(base_id: str, request: ImportDirectoryRequest):
    """从目录导入文件到知识库"""
    try:
        service = get_knowledge_base_service()
        base = service.get_knowledge_base(base_id)
        if not base:
            raise HTTPException(status_code=404, detail="知识库不存在")

        result = await service.add_directory(base_id, request.path, request.recursive)
        return {"success": True, **result}
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 导入目录失败: {e}", exc_info=True)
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


@router.get("/bases/{base_id}/items/{item_id}/progress")
async def stream_item_progress(base_id: str, item_id: str):
    """SSE 端点：实时推送条目处理进度

    事件格式:
    - event: progress  data: {"status","progress","error","chunk_count"}
    - event: done      data: {"status","progress","error","chunk_count"}  (终态，流结束)
    """
    service = get_knowledge_base_service()
    item = service.get_item(item_id)
    if not item or item.get("base_id") != base_id:
        raise HTTPException(status_code=404, detail="条目不存在")

    async def event_generator():
        progress_event = service.get_progress_event(item_id)
        try:
            while True:
                item = service.get_item(item_id)
                if not item:
                    yield f"event: done\ndata: {json.dumps({'status': 'error', 'progress': 0, 'error': '条目不存在', 'chunk_count': 0})}\n\n"
                    break

                payload = {
                    "status": item.get("status", "unknown"),
                    "progress": item.get("progress", 0),
                    "error": item.get("error"),
                    "chunk_count": item.get("chunk_count", 0),
                }

                status = payload["status"]
                if status in ("completed", "error", "failed"):
                    yield f"event: done\ndata: {json.dumps(payload)}\n\n"
                    break
                else:
                    yield f"event: progress\ndata: {json.dumps(payload)}\n\n"

                # 等待进度更新通知，最多 2 秒超时（兜底心跳）
                progress_event.clear()
                try:
                    await asyncio.wait_for(progress_event.wait(), timeout=2.0)
                except asyncio.TimeoutError:
                    pass
        finally:
            service.remove_progress_event(item_id)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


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

        ok = await service.retry_item(base_id, item_id)
        if not ok:
            raise HTTPException(status_code=500, detail="重试失败")

        return {"success": True, "message": "已重新开始处理"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 重试条目失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/bases/{base_id}/items/{item_id}/reprocess")
async def reprocess_item(base_id: str, item_id: str):
    """重新处理文档（增量更新）"""
    try:
        service = get_knowledge_base_service()
        item = service.get_item(item_id)
        if not item or item.get("base_id") != base_id:
            raise HTTPException(status_code=404, detail="条目不存在")

        ok = await service.reprocess_item(base_id, item_id)
        if not ok:
            raise HTTPException(status_code=500, detail="重新处理失败")

        return {"success": True, "message": "已开始增量更新"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 重新处理条目失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# 检索
# =============================================================================


@router.post("/search")
async def search(request: SearchRequest):
    """向量检索

    支持多知识库联合搜索，使用 base_ids 参数指定要搜索的知识库列表。
    """
    try:
        service = get_knowledge_base_service()

        all_results = []
        retrieval = {}

        for bid in request.base_ids:
            results = await service.search(
                base_id=bid,
                query=request.query,
                top_k=request.top_k,
                threshold=request.threshold,
                retrieval=retrieval,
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
            retrieval=retrieval,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 搜索失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# Graph RAG
# =============================================================================


@router.get("/bases/{base_id}/graph")
async def get_knowledge_graph(base_id: str, limit: int = 500):
    """获取知识图谱可视化数据（节点 + 边）"""
    try:
        service = get_knowledge_base_service()
        base = service.get_knowledge_base(base_id)
        if not base:
            raise HTTPException(status_code=404, detail="知识库不存在")

        from src.services.graph_rag import get_graph_data
        data = get_graph_data(base_id, limit=limit)
        return {"success": True, **data}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[KB API] 获取知识图谱失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/bases/{base_id}/graph/entity/{entity_id}/chunks")
async def get_entity_chunks(base_id: str, entity_id: str):
    """获取实体关联的 chunks"""
    try:
        from src.services.graph_rag import get_entity_chunks as _get_entity_chunks
        chunks = _get_entity_chunks(base_id, entity_id)
        return {"success": True, "chunks": chunks}
    except Exception as e:
        logger.error(f"[KB API] 获取实体 chunks 失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
