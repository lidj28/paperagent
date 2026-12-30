"""Assistant Chat Routes - 助手聊天 API

提供话题级的流式对话（SSE）与停止接口。
"""

import json
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from src.services.assistant_chat import (
    get_active_run,
    get_assistant_chat_service,
    request_cancel,
    start_run,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/topics", tags=["assistant-chat"])


class TopicChatRequest(BaseModel):
    """话题聊天请求"""
    message: str = ""
    regenerate: bool = False
    # 会话级临时覆盖（不改助手配置）
    provider_id: Optional[str] = None
    model_id: Optional[str] = None
    web_search_enabled: Optional[bool] = None
    knowledge_base_ids: Optional[list[str]] = None
    mcp_mode: Optional[str] = None
    mcp_servers: Optional[list[str]] = None
    reasoning_effort: Optional[str] = None
    # 技能包（.claude/skills/）：默认常驻，这两个字段只用来缩小范围或关闭
    skills_enabled: Optional[bool] = None
    skill_names: Optional[list[str]] = None


@router.post("/{topic_id}/chat")
async def topic_chat(topic_id: str, request: TopicChatRequest):
    """发送消息并获取流式响应（SSE）

    生成跑在后台任务里，HTTP 连接只是事件缓冲的订阅者——切页/刷新/断网都不会
    中断生成，重连走 GET /{topic_id}/stream?from=N 续读。

    事件类型：message_start / chunk / thinking_start / thinking_delta /
    thinking_complete / tool_call / tool_result / notice / pending_approval /
    topic_updated / done / error（每条附带 index 用于断点续读）
    """
    if not request.message.strip() and not request.regenerate:
        raise HTTPException(status_code=400, detail="消息不能为空")

    overrides = {
        'regenerate': request.regenerate,
        'providerId': request.provider_id,
        'modelId': request.model_id,
        'webSearchEnabled': request.web_search_enabled,
        'knowledgeBaseIds': request.knowledge_base_ids,
        'mcpMode': request.mcp_mode,
        'mcpServers': request.mcp_servers,
        'reasoningEffort': request.reasoning_effort,
        'skillsEnabled': request.skills_enabled,
        'skillNames': request.skill_names,
    }
    # 去掉 None，让服务层的 fallback 逻辑生效
    overrides = {k: v for k, v in overrides.items() if v is not None}

    run = start_run(topic_id, request.message, overrides)
    return _run_stream_response(run, 0)


@router.get("/{topic_id}/stream")
async def topic_chat_stream(topic_id: str, from_index: int = 0, run_id: Optional[str] = None):
    """重连正在进行（或刚结束）的生成，从 from_index 续读事件"""
    run = get_active_run(topic_id)
    if not run or (run_id and run.run_id != run_id):
        raise HTTPException(status_code=404, detail="没有可续读的生成")
    return _run_stream_response(run, from_index)


@router.get("/{topic_id}/active")
async def topic_chat_active(topic_id: str):
    """查询该话题是否有进行中（或刚结束待补齐）的生成"""
    run = get_active_run(topic_id)
    if not run:
        return {"active": False}
    return {
        "active": not run.done,
        "run_id": run.run_id,
        "done": run.done,
        "event_count": len(run.events),
        "message_id": run.assistant_msg_id,
    }


def _run_stream_response(run, from_index: int) -> StreamingResponse:
    """把一次运行的事件缓冲包装成 SSE 响应"""

    async def event_generator():
        try:
            yield f"data: {json.dumps({'type': 'run_start', 'run_id': run.run_id}, ensure_ascii=False)}\n\n"
            async for index, event in run.follow(from_index):
                payload = dict(event)
                if index >= 0:
                    payload['index'] = index
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
        except Exception as e:
            logger.error(f"[Assistant Chat] SSE 推送异常: {e}", exc_info=True)
            yield f"data: {json.dumps({'type': 'error', 'content': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{topic_id}/stop")
async def topic_chat_stop(topic_id: str):
    """停止话题正在进行的生成"""
    cancelled = request_cancel(topic_id)
    return {"success": True, "cancelled": cancelled}


class TopicCompactRequest(BaseModel):
    """上下文压缩请求（可带会话级模型覆盖）"""
    provider_id: Optional[str] = None
    model_id: Optional[str] = None


@router.post("/{topic_id}/compact")
async def topic_compact(topic_id: str, request: Optional[TopicCompactRequest] = None):
    """将话题当前上下文压缩为摘要（插入 __COMPACT__ 边界消息）

    边界前的消息保留但不再进入上下文；后续对话自动携带摘要。
    """
    service = get_assistant_chat_service()
    overrides = {}
    if request:
        if request.provider_id:
            overrides['providerId'] = request.provider_id
        if request.model_id:
            overrides['modelId'] = request.model_id

    result = await service.compact_topic(topic_id, overrides)
    if not result.get('success'):
        raise HTTPException(
            status_code=int(result.get('status') or 500),
            detail=result.get('error') or '压缩失败',
        )
    return {"success": True, "summary": result['summary'], "message": result['message']}
