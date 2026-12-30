"""深度分析 API —— 启动 / 续读 / 干预

事件流走 SSE，且**支持断点续读**：每条事件带 index，前端重连时带上
from_index 即可补齐缺口。运行本身跑在后台任务里，关页面不会中断分析。

干预类接口统一返回 409 而不是静默成功 —— 运行已结束还去暂停/插话时，
必须让调用方知道这次操作没有生效。
"""

import json
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from src.services.agent_profile import budget_for_complexity
from src.services.analysis.harness import AnalysisConfig
from src.services.analysis.intervention import (
    AnalysisRun,
    get_active_run_for_paper,
    get_run,
    start_run,
)
from src.services.database import get_database

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/analysis", tags=["analysis"])


class StartRunRequest(BaseModel):
    """启动一次深度分析（字段全部可选，不填走 AnalysisConfig 的默认值）"""
    paper_id: str
    profile_id: Optional[str] = None
    budget: Optional[int] = Field(None, ge=4, le=200, strict=True)
    # 收尾前至少要有几条实质核查；不填按 budget 推
    min_substantive: Optional[int] = None
    self_refute: Optional[bool] = None
    web_search: Optional[bool] = None
    skills: Optional[bool] = None
    code_exec: Optional[bool] = None
    history_search: Optional[bool] = None
    history_top_k: Optional[int] = Field(None, ge=1, le=20, strict=True)
    knowledge_base_ids: Optional[list[str]] = None
    mcp_mode: Optional[str] = None
    mcp_servers: Optional[list[str]] = None
    reasoning_effort: Optional[str] = None
    provider_id: Optional[str] = None
    model_id: Optional[str] = None


def _require_run(run_id: str) -> AnalysisRun:
    run = get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="运行不存在或已过保留期")
    return run


def _require_live_run(run_id: str) -> AnalysisRun:
    run = _require_run(run_id)
    if run.done:
        raise HTTPException(status_code=409, detail="该运行已结束，无法干预")
    return run


def _default_budget(db) -> int:
    return budget_for_complexity(db.general_settings().get("analysis_depth"), default=AnalysisConfig.budget)


@router.post("/runs")
async def create_run(request: StartRunRequest):
    """启动深度分析；该论文已有进行中的运行时直接返回那一个"""
    db = get_database()
    if not db.get_paper(request.paper_id):
        raise HTTPException(status_code=404, detail="论文不存在")

    fields = request.model_dump(exclude_none=True)
    fields.pop("paper_id", None)

    # profile 只提供默认值：请求里显式写了的字段照旧生效。
    # 顺序不能反 —— 反过来会让页面上刚调的那个旋钮被 profile 悄悄盖掉。
    if request.profile_id:
        from src.services.agent_profile import AgentProfileService, require_available_model
        service = AgentProfileService(db)
        if not service.get_profile(request.profile_id):
            raise HTTPException(status_code=404, detail="分析方案已不存在，请重新选择")
        try:
            defaults = service.resolve_analysis_defaults(request.profile_id)
            fields = {**defaults, **fields}
            require_available_model(db, fields.get("provider_id"), fields.get("model_id"))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    if "budget" not in fields:
        fields["budget"] = _default_budget(db)

    config = AnalysisConfig(paper_id=request.paper_id, **fields)

    run = start_run(config)
    return {"success": True, "run_id": run.run_id, "reused": run.status()["event_count"] > 0}


@router.get("/runs/{run_id}")
async def get_run_status(run_id: str):
    """运行现状（待办 / 结论 / 报告 / 是否暂停 / 是否在等预算）"""
    run = get_run(run_id)
    if run:
        return {"success": True, "live": True, **run.status()}

    # 内存里没有了（服务重启或过了保留期）→ 回落到库里的快照
    db = get_database()
    row = db.get_analysis_run(run_id)
    if not row:
        raise HTTPException(status_code=404, detail="运行不存在")
    return {
        "success": True,
        "live": False,
        "run_id": run_id,
        "paper_id": row["paper_id"],
        "done": row["status"] in ("done", "failed", "stopped"),
        "error": row.get("error"),
        "paused": row["status"] == "paused",
        # 库快照里没有「已受理未生效」这种中间态：进程都不在了，谈不上还在跑哪一轮
        "pause_requested": False,
        "stage": row["stage"],
        "rounds_used": row["rounds_used"],
        "budget": row["budget"],
        "awaiting_budget": False,
        "todos": db.get_analysis_todos(run_id),
        "findings": db.get_analysis_findings(run_id),
        "report": row.get("report"),
    }


@router.get("/runs/{run_id}/events")
async def stream_events(run_id: str, from_index: int = 0):
    """SSE 事件流；from_index 用于断线续读"""
    run = get_run(run_id)
    if not run:
        # 运行已不在内存：把库里的历史事件一次性补完就结束
        db = get_database()
        if not db.get_analysis_run(run_id):
            raise HTTPException(status_code=404, detail="运行不存在")
        events = db.get_analysis_events(run_id, from_index)

        async def replay():
            for ev in events:
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            yield f"data: {json.dumps({'type': 'replay_end'}, ensure_ascii=False)}\n\n"

        return _sse(replay())

    async def live():
        try:
            yield f"data: {json.dumps({'type': 'run_start', 'run_id': run.run_id}, ensure_ascii=False)}\n\n"
            async for index, event in run.follow(from_index):
                payload = dict(event)
                if index >= 0:
                    payload["index"] = index
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
        except Exception as e:
            logger.error(f"[analysis] SSE 推送异常 run={run_id}: {e}", exc_info=True)
            yield f"data: {json.dumps({'type': 'error', 'content': str(e)}, ensure_ascii=False)}\n\n"

    return _sse(live())


def _sse(generator) -> StreamingResponse:
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/runs/{run_id}/pause")
async def pause_run(run_id: str):
    """请求暂停；真正停住是在轮次边界，届时事件流会推 paused"""
    run = _require_live_run(run_id)
    if not run.pause():
        raise HTTPException(status_code=409, detail="运行已结束，暂停未生效")
    return {"success": True, "pause_requested": True}


@router.post("/runs/{run_id}/resume")
async def resume_run(run_id: str):
    run = _require_live_run(run_id)
    if not run.resume():
        raise HTTPException(status_code=409, detail="运行已结束，继续未生效")
    return {"success": True, "paused": False}


class AbortRequest(BaseModel):
    reason: str = "用户终止"


@router.post("/runs/{run_id}/abort")
async def abort_run(run_id: str, request: Optional[AbortRequest] = None):
    """终止运行；在轮次边界生效，不会打断进行中的工具调用"""
    run = _require_run(run_id)
    if run.done:
        return {"success": True, "already_done": True}
    run.abort((request.reason if request else None) or "用户终止")
    return {"success": True}


class InterveneRequest(BaseModel):
    message: str


@router.post("/runs/{run_id}/intervene")
async def intervene_run(run_id: str, request: InterveneRequest):
    """插话：下一轮开始前作为用户指令拼进上下文"""
    if not request.message.strip():
        raise HTTPException(status_code=400, detail="插话内容不能为空")
    run = _require_live_run(run_id)
    if not run.intervene(request.message.strip()):
        raise HTTPException(status_code=409, detail="运行尚未就绪或已结束")
    return {"success": True}


class BudgetRequest(BaseModel):
    extra_rounds: int = 10


@router.post("/runs/{run_id}/budget")
async def grant_budget(run_id: str, request: BudgetRequest):
    """追加轮次预算（模型正卡在预算询问上时会立刻继续）"""
    if request.extra_rounds <= 0:
        raise HTTPException(status_code=400, detail="追加轮次必须大于 0")
    run = _require_live_run(run_id)
    if not run.grant_budget(request.extra_rounds):
        raise HTTPException(status_code=409, detail="运行尚未就绪")
    return {"success": True, "budget": run.status()["budget"]}


@router.post("/runs/{run_id}/finalize")
async def finalize_run(run_id: str):
    """不加轮次，让它用现有结论收尾（与终止不同：报告还是要产出的）"""
    run = _require_live_run(run_id)
    if not run.decline_budget():
        raise HTTPException(status_code=409, detail="当前没有待决定的预算询问")
    return {"success": True}


class FindingPatch(BaseModel):
    claim: Optional[str] = None
    detail: Optional[str] = None
    anchors: Optional[list[str]] = None
    confidence: Optional[str] = None
    kind: Optional[str] = None


@router.patch("/runs/{run_id}/findings/{finding_id}")
async def patch_finding(run_id: str, finding_id: str, request: FindingPatch):
    """编辑一条结论；改动会如实告知模型，后续引用以改后版本为准

    注意路径带 run_id：结论 id（f1/f2…）是运行内编号，跨运行不唯一。
    """
    run = _require_live_run(run_id)
    try:
        updated = run.edit_finding(finding_id, request.model_dump(exclude_none=True))
    except ValueError as e:  # 锚点校验不通过
        raise HTTPException(status_code=400, detail=str(e))
    if not updated:
        raise HTTPException(status_code=404, detail="结论不存在")
    return {"success": True, "finding": updated}


class RerunRequest(BaseModel):
    note: str = ""


@router.post("/runs/{run_id}/todos/{todo_id}/rerun")
async def rerun_todo(run_id: str, todo_id: str, request: Optional[RerunRequest] = None):
    """回退重跑某条待办：作废其下结论并要求重做"""
    run = _require_live_run(run_id)
    todo = run.rerun_todo(todo_id, (request.note if request else "") or "")
    if not todo:
        raise HTTPException(status_code=404, detail="待办不存在")
    return {"success": True, "todo": todo}


@router.get("/papers/{paper_id}/active")
async def paper_active_run(paper_id: str):
    """该论文当前（或刚结束）的运行，用于页面重连"""
    run = get_active_run_for_paper(paper_id)
    if not run:
        return {"active": False}
    return {"active": not run.done, **run.status()}


@router.get("/papers/{paper_id}/runs")
async def paper_runs(paper_id: str, limit: int = 20):
    """该论文的历史运行列表"""
    db = get_database()
    return {"success": True, "runs": db.list_analysis_runs(paper_id, limit), "default_budget": _default_budget(db)}


@router.get("/papers/{paper_id}/report")
async def paper_report(paper_id: str):
    """该论文最近一次产出的报告（含结论清单，锚点可点回 pdf-reader）"""
    db = get_database()
    row = db.get_latest_analysis_report(paper_id)
    if not row:
        from src.services.analysis.archives import archived_report

        paper = db.get_paper(paper_id)
        archived = archived_report(paper)
        if archived:
            return {
                "success": True, "paper_id": paper_id, "report": archived,
                "created_at": paper.get("analyzed_at"), "run_id": None,
                "findings": [], "todos": [],
            }
        raise HTTPException(status_code=404, detail="该论文还没有分析报告")
    return {
        "success": True,
        "run_id": row["id"],
        "paper_id": paper_id,
        "report": row.get("report"),
        "created_at": row["created_at"],
        "findings": db.get_analysis_findings(row["id"]),
        "todos": db.get_analysis_todos(row["id"]),
    }


# ==================== 快筛 ====================

class TriageRequest(BaseModel):
    """批量快筛

    不传 paper_ids 时筛「还没筛过的最近 limit 篇」—— 定时任务与页面上的
    「筛一批」按钮走的是同一条路。
    """
    paper_ids: Optional[list[str]] = None
    limit: int = 30
    force: bool = False
    provider_id: Optional[str] = None
    model_id: Optional[str] = None


@router.post("/triage")
async def run_triage(request: TriageRequest):
    """快筛：一篇一次 LLM 调用，只看标题摘要，判断值不值得深读"""
    from src.services.analysis.triage import get_triage_service

    service = get_triage_service()
    limit = max(1, min(200, request.limit))
    kwargs = {
        "force": request.force,
        "provider_id": request.provider_id,
        "model_id": request.model_id,
    }
    try:
        if request.paper_ids:
            verdicts = await service.triage_papers(request.paper_ids[:limit], **kwargs)
        else:
            verdicts = await service.triage_pending(limit, **kwargs)
    except Exception as e:
        logger.error(f"快筛失败: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"快筛失败：{e}")

    return {
        "success": True,
        "triaged": len(verdicts),
        "worth_reading": sum(1 for v in verdicts if v.worth_reading and not v.failed),
        "failed": sum(1 for v in verdicts if v.failed),
        "verdicts": [v.to_dict() for v in verdicts],
    }


@router.get("/triage/pending")
async def triage_pending_count(limit: int = 200):
    """还有多少篇没筛过 —— 页面上「筛一批」按钮的角标"""
    ids = get_database().list_untriaged_paper_ids(limit)
    return {"success": True, "count": len(ids), "capped": len(ids) >= limit}
