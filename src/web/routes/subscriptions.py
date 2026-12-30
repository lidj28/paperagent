"""Subscription Routes - 论文订阅管理 API

提供订阅 CRUD 和手动爬取触发接口。
"""
import asyncio
import json
import logging
from pathlib import Path
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from src.services.paper_service import get_paper_service
from src.services.database import PaperScope, get_database
from src.services.analysis.archives import dimension_scores
from src.services.discovery import Category, CollectionPlan, Phrase, collect_source
from src.services.paper_jobs import JobConflictError, JobRequest

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/subscriptions", tags=["subscriptions"])


# ==================== Request Models ====================

CrawlFrequency = Literal["manual", "hourly", "twice_daily", "daily", "weekly"]


class CreateSubscriptionRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    name: Phrase
    description: str = ""
    keywords: list[Phrase] = Field(default_factory=list, max_length=10)
    exclude: list[Phrase] = Field(default_factory=list, max_length=10)
    pdf_only: bool = Field(False, alias="pdfOnly")
    sources: list[Phrase] = Field(default_factory=lambda: ["arxiv"], min_length=1, max_length=10)
    arxiv_categories: list[Category] = Field(default_factory=list, alias="arxivCategories", max_length=30)
    crawl_frequency: CrawlFrequency = Field("daily", alias="crawlFrequency")
    max_results_per_source: int = Field(20, ge=1, le=100, alias="maxResultsPerSource")
    enabled: bool = True


class UpdateSubscriptionRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    name: Optional[Phrase] = None
    description: Optional[str] = None
    keywords: Optional[list[Phrase]] = Field(None, max_length=10)
    exclude: Optional[list[Phrase]] = Field(None, max_length=10)
    pdf_only: Optional[bool] = Field(None, alias="pdfOnly")
    sources: Optional[list[Phrase]] = Field(None, min_length=1, max_length=10)
    arxiv_categories: Optional[list[Category]] = Field(None, alias="arxivCategories", max_length=30)
    crawl_frequency: Optional[CrawlFrequency] = Field(None, alias="crawlFrequency")
    max_results_per_source: Optional[int] = Field(None, ge=1, le=100, alias="maxResultsPerSource")
    enabled: Optional[bool] = None


class ManualCrawlRequest(CollectionPlan):
    auto_triage: bool = False


# ==================== Routes ====================

def _sub_to_camel(sub: dict) -> dict:
    """Convert subscription dict to camelCase for frontend"""
    return {
        "id": sub.get("id", ""),
        "name": sub.get("name", ""),
        "description": sub.get("description", ""),
        "keywords": sub.get("keywords", []),
        "exclude": sub.get("exclude", []),
        "pdfOnly": sub.get("pdf_only", False),
        "sources": sub.get("sources", []),
        "arxivCategories": sub.get("arxiv_categories", []),
        "crawlFrequency": sub.get("crawl_frequency", "daily"),
        "maxResultsPerSource": sub.get("max_results_per_source", 20),
        "enabled": sub.get("enabled", True),
        "lastCrawlAt": sub.get("last_crawl_at"),
        "totalPapersFound": sub.get("total_papers_found", 0),
        "createdAt": sub.get("created_at", ""),
        "updatedAt": sub.get("updated_at"),
    }


@router.get("")
async def list_subscriptions():
    """获取所有订阅"""
    service = get_paper_service()
    db = get_database()
    subs = service.list_subscriptions()
    result = []
    for sub in subs:
        out = _sub_to_camel(sub)
        # Add actual paper count from subscription_papers junction table
        out["paperCount"] = db.get_subscription_paper_count(sub["id"])
        result.append(out)
    return {"subscriptions": result}


@router.post("")
async def create_subscription(req: CreateSubscriptionRequest):
    """创建订阅"""
    service = get_paper_service()
    sub = service.create_subscription(req.model_dump())
    if not sub:
        raise HTTPException(status_code=500, detail="创建订阅失败")
    return {"subscription": _sub_to_camel(sub)}


@router.get("/{sub_id}")
async def get_subscription(sub_id: str):
    """获取单个订阅"""
    service = get_paper_service()
    sub = service.get_subscription(sub_id)
    if not sub:
        raise HTTPException(status_code=404, detail="订阅不存在")
    return {"subscription": _sub_to_camel(sub)}


@router.put("/{sub_id}")
async def update_subscription(sub_id: str, req: UpdateSubscriptionRequest):
    """更新订阅"""
    service = get_paper_service()
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="没有要更新的字段")

    sub = service.update_subscription(sub_id, updates)
    if not sub:
        raise HTTPException(status_code=404, detail="订阅不存在")
    return {"subscription": _sub_to_camel(sub)}


@router.delete("/{sub_id}")
async def delete_subscription(sub_id: str):
    """删除订阅"""
    service = get_paper_service()
    if not service.delete_subscription(sub_id):
        raise HTTPException(status_code=404, detail="订阅不存在")
    return {"success": True, "message": "订阅已删除"}


@router.post("/{sub_id}/crawl")
async def crawl_subscription(sub_id: str):
    """立即执行订阅爬取"""
    service = get_paper_service()
    sub = service.get_subscription(sub_id)
    if not sub:
        raise HTTPException(status_code=404, detail="订阅不存在")

    result = await service.crawl_subscription(sub_id)
    return {
        "success": bool(result.sources_used or result.papers_stored),
        "result": result.model_dump(),
    }


# ==================== Papers Routes (重构) ====================

papers_router = APIRouter(prefix="/api", tags=["papers"])


def _job_action(method, *args):
    try:
        return method(*args)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=exc.args[0]) from exc
    except JobConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@papers_router.get("/discovery/jobs")
async def discovery_jobs(limit: int = Query(12, ge=1, le=50)):
    return {"jobs": get_paper_service().jobs.recent(limit)}


@papers_router.post("/discovery/jobs", status_code=202)
async def create_discovery_job(req: JobRequest):
    return _job_action(get_paper_service().jobs.start, req)


@papers_router.get("/discovery/jobs/{job_id}")
async def discovery_job(job_id: str):
    return _job_action(get_paper_service().jobs.get, job_id)


@papers_router.post("/discovery/jobs/{job_id}/stop")
async def stop_discovery_job(job_id: str):
    return _job_action(get_paper_service().jobs.stop, job_id)


@papers_router.post("/discovery/jobs/{job_id}/retry", status_code=202)
async def retry_discovery_job(job_id: str, part: Literal["sources", "items"] | None = None):
    return _job_action(get_paper_service().jobs.retry, job_id, part)


@papers_router.get("/papers")
async def list_papers(
    limit: int = Query(20, ge=1),
    offset: int = Query(0, ge=0),
    filter: str = "all",
    sort: str = "date",
    source: Optional[str] = None,
    search: Optional[str] = None,
    topic: str | None = None,
    reading_status: str | None = None,
    triage: Literal["pending", "worth", "skip"] | None = None,
    published_from: date | None = None,
    published_to: date | None = None,
    has_pdf: bool = False,
    job_id: str | None = None,
    subscription_id: str | None = None,
):
    """获取论文列表

    filter 支持两种格式:
    - 枚举值: "all", "must_read", "recommended", "has_code", "analyzed"
    - 复合格式: "score_gte:7,analyzed:true" (逗号分隔)

    sort: "newest" | "score_desc" | "score_asc" | "citations"
    search: 按字面搜索标题、作者和摘要
    """
    service = get_paper_service()

    # 解析复合 filter 格式
    filter_type = "all"
    min_score = 0.0

    if ":" in filter:
        for part in filter.split(","):
            part = part.strip()
            if ":" in part:
                key, val = part.split(":", 1)
                if key == "score_gte":
                    try:
                        min_score = float(val)
                    except ValueError:
                        pass
                elif key == "analyzed":
                    filter_type = "analyzed" if val == "true" else "unanalyzed"
    elif filter in ("all", "must_read", "recommended", "has_code", "analyzed", "unanalyzed"):
        filter_type = filter

    # Map frontend sort values to DB sort
    sort_key = sort
    if sort == "newest":
        sort_key = "date"

    if reading_status and reading_status not in VALID_READING_STATUSES:
        raise HTTPException(status_code=400, detail="无效的阅读状态")
    if published_from and published_to and published_from > published_to:
        raise HTTPException(status_code=422, detail="起始日期不能晚于结束日期")
    papers, total = await asyncio.to_thread(
        service.get_papers,
        limit=limit, offset=offset, filter_type=filter_type,
        sort=sort_key, search=search or "", source=source, min_score=min_score,
        topic=topic, reading_status=reading_status,
        scope=PaperScope(triage, published_from, published_to, has_pdf, job_id, subscription_id),
    )

    # 快筛结论一次批量取：卡片上「值不值得深读」那枚 chip 读的是这个，
    # 逐篇查会把列表接口打成 N+1
    triage_map = await asyncio.to_thread(
        service.db.get_paper_triage_batch, [p["id"] for p in papers]
    ) if papers else {}

    # Extract dimension scores from analysis, then strip heavy fields
    for p in papers:
        p["triage"] = triage_map.get(p["id"])
        analysis = p.get("analysis")
        p["dimension_scores"] = dimension_scores(analysis) or None
        evidence = analysis.get("substance") if isinstance(analysis, dict) else None
        p["evidence_short"] = isinstance(evidence, dict) and evidence.get("sufficient") is False
        # Strip heavy fields to reduce payload (~80KB → ~5KB per paper)
        p.pop("analysis", None)
        p.pop("full_text", None)

    return {
        "papers": papers,
        "total": total,
        "offset": offset,
        "limit": limit,
        "filter": filter,
        "source": source,
        "sort": sort,
    }


@papers_router.get("/paper/{paper_id}")
async def get_paper(paper_id: str):
    """获取单篇论文"""
    service = get_paper_service()
    paper = service.get_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    paper.pop("full_text", None)
    paper["dimension_scores"] = dimension_scores(paper.get("analysis")) or None
    paper["triage"] = service.db.get_paper_triage(paper_id)
    return paper


@papers_router.get("/stats")
async def get_stats():
    """获取统计数据"""
    service = get_paper_service()
    stats = await asyncio.to_thread(service.get_stats)
    # 补充前端需要的字段（兼容两种命名）
    stats.setdefault('total_papers', stats.get('total_papers', 0))
    stats.setdefault('analyzed_papers', stats.get('analyzed_papers', 0))
    stats.setdefault('analyzed_count', stats.get('analyzed_papers', 0))
    stats.setdefault('pending_papers', stats.get('unanalyzed_papers', 0))
    stats.setdefault('favorite_papers', 0)
    stats.setdefault('avg_score', 0)
    stats.setdefault('today_papers', stats.get('today_papers', 0))
    stats.setdefault('today_count', stats.get('today_papers', 0))
    stats.setdefault('papers_today', stats.get('today_papers', 0))
    return stats


@papers_router.get("/recommendations")
async def get_recommendations(
    limit: int = Query(10, ge=1, le=50),
    project_only: bool = False,
    direction: str | None = Query(None, pattern="^[0-9a-f]{24}$"),
):
    """按现有报告和快筛结论选择未读候选，读取实时反馈。"""
    from src.services.paper_recommendations import reading_shortlist

    return await asyncio.to_thread(reading_shortlist, get_paper_service().db, limit, project_only, direction)


@papers_router.get("/trending")
async def get_trending(limit: int = 10):
    """获取热门主题"""
    service = get_paper_service()
    topics = service.get_trending_topics(limit=limit)
    return {"topics": topics}


@papers_router.get("/activity")
async def get_recent_activity(limit: int = 10):
    """获取最近活动"""
    service = get_paper_service()
    activities = service.get_recent_activity(limit=limit)
    return {"activities": activities}


@papers_router.get("/sources")
async def get_sources():
    """获取可用数据源列表"""
    service = get_paper_service()
    sources = service.get_available_sources()
    available = {s["name"] for s in sources if s["isAvailable"]}
    return {
        "sources": sources,
        "defaultSources": [s for s in ("arxiv", "semantic_scholar", "huggingface") if s in available],
        "autoTriage": service.db.general_settings().get("auto_analyze", False),
    }


@papers_router.get("/sources/health")
async def get_sources_health():
    """获取所有数据源的健康状态（含熔断器信息）"""
    service = get_paper_service()
    health = []
    for name, adapter in service._adapters.items():
        if hasattr(adapter, 'get_health'):
            h = adapter.get_health()
        else:
            h = adapter.get_stats()
            h['is_available'] = getattr(adapter, 'is_available', True)
        if not service.source_enabled(name):
            h = {**h, "is_available": False}
        health.append(h)
    return {"sources": health}


@papers_router.post("/crawl/manual")
async def manual_crawl(req: ManualCrawlRequest):
    """手动触发爬取 — SSE 流式返回每个源的进度，可选自动分析"""
    service = get_paper_service()
    if req.sources and not any(source in service._adapters for source in req.sources):
        raise HTTPException(status_code=400, detail="没有可用的采集来源")

    async def event_stream():
        import time
        start = time.time()
        sources = req.sources
        total_filtered = 0
        total_fetched = 0
        total_stored = 0
        total_dup = 0
        all_stored_ids: list[str] = []
        errors = []

        for i, source_name in enumerate(sources):
            # 发送"正在爬取"事件
            yield f"data: {json.dumps({'type': 'progress', 'source': source_name, 'index': i, 'total_sources': len(sources)})}\n\n"

            result = await collect_source(service, source_name, req)
            total_fetched += result["fetched"]
            total_stored += result["stored"]
            total_dup += result["duplicated"]
            total_filtered += result["filtered"]
            all_stored_ids.extend(result["paper_ids"])
            if result["error"]:
                errors.append(f"{source_name} · {result['error']}")
            yield f"data: {json.dumps(dict(type='source_done', pdf_downloaded=0, pdf_failed=0, **result))}\n\n"

        duration = round(time.time() - start, 2)
        yield f"data: {json.dumps({'type': 'done', 'papers_fetched': total_fetched, 'papers_stored': total_stored, 'papers_duplicated': total_dup, 'papers_filtered': total_filtered, 'paper_ids': all_stored_ids, 'errors': errors, 'duration_seconds': duration})}\n\n"

        # ---- 采集后快筛 ----
        # 旧行为是把每篇都送进五 agent 深度管线，几十篇要跑几十分钟且结论没有证据锚点。
        # 现在只快筛：一篇一次便宜调用，标出「值不值得深读」，深读交给用户点。
        if req.auto_triage and all_stored_ids:
            from src.services.analysis.triage import get_triage_service

            yield f"data: {json.dumps({'type': 'triage_started', 'total': len(all_stored_ids)})}\n\n"
            try:
                verdicts = await get_triage_service().triage_papers(all_stored_ids)
                worth = sum(1 for v in verdicts if v.worth_reading and not v.failed)
                failed = sum(1 for v in verdicts if v.failed)
                yield f"data: {json.dumps({'type': 'triage_done', 'triaged': len(verdicts) - failed, 'worth_reading': worth, 'failed': failed, 'total': len(all_stored_ids)})}\n\n"
            except Exception as e:
                yield f"data: {json.dumps({'type': 'triage_done', 'triaged': 0, 'worth_reading': 0, 'failed': len(all_stored_ids), 'error': str(e)})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@papers_router.post("/paper/{paper_id}/favorite")
async def toggle_favorite(paper_id: str):
    """切换论文收藏状态"""
    service = get_paper_service()
    paper = service.get_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    state = service.db.get_paper_user_state(paper_id) or {}
    favorite = not (state.get("is_favorited") or state.get("reading_status") == "favorite")
    from src.services.reading_progress import status_without_favorite

    status = "favorite" if favorite else status_without_favorite(service.db, state)
    await api_update_reading_status(paper_id, ReadingStatusRequest(reading_status=status))
    return {"success": True, "isFavorite": favorite}


@papers_router.get("/analysis/logs/{paper_id}")
async def get_analysis_logs(paper_id: str):
    """获取论文的分析阶段透明日志"""
    service = get_paper_service()
    logs = service.get_analysis_logs(paper_id)
    return {"logs": logs, "paper_id": paper_id}


# =========================================================================
# 新增端点：相似论文、引用图谱、导入PDF
# =========================================================================

@papers_router.get("/paper/{paper_id}/similar")
async def get_similar_papers(paper_id: str, limit: int = 10):
    """获取相似论文（SPECTER2 向量相似度）"""
    from src.services.specter_service import SpecterService
    service = get_paper_service()
    specter = SpecterService(service.db)

    similar = await specter.find_similar_papers(paper_id, top_k=limit)

    # 获取论文详情
    results = []
    for pid, similarity in similar:
        paper = service.get_paper(pid)
        if paper:
            results.append({
                "paper_id": pid,
                "title": paper.get("title", ""),
                "score": paper.get("score", 0),
                "similarity": round(similarity, 3),
                "source": paper.get("source", ""),
            })

    return {"paper_id": paper_id, "similar_papers": results, "total": len(results)}


@papers_router.get("/paper/{paper_id}/citation-graph")
async def get_citation_graph(paper_id: str, limit: int = 20):
    """获取论文引用图谱"""
    from src.tools.academic_db import get_citations_s2, get_impact_metrics

    # 获取引用和被引
    citations = await get_citations_s2(paper_id, direction="citations", limit=limit)
    references = await get_citations_s2(paper_id, direction="references", limit=limit)
    metrics = await get_impact_metrics(paper_id)

    return {
        "paper_id": paper_id,
        "metrics": metrics,
        "citations": citations,
        "references": references,
        "citation_count": len(citations),
        "reference_count": len(references),
    }


@papers_router.post("/paper/{paper_id}/import-to-pdf")
async def import_to_pdf_reader(paper_id: str):
    """一键导入到 PDF Reader（已导入过就复用原会话）

    分析页的每个证据锚点点击都会走这里。每次重新下载 + 新建会话的话，一篇论文
    会攒出一堆重复会话，用户在旧会话里的高亮和问答也就找不回来了 —— 所以先查
    有没有导过。
    """
    from src.services.analysis.grounding import GroundingError
    from src.services.paper_pdf import ensure_pdf, paper_lock
    from src.services.pdf_chat import get_pdf_chat_service

    db = get_database()
    async with paper_lock(db, paper_id, "reader"):
        paper = db.get_paper(paper_id)
        if not paper:
            raise HTTPException(status_code=404, detail="论文不存在")
        existing = db.get_pdf_chat_session_by_paper(paper_id)
        reused = bool(existing and existing.get("pdf_path") and Path(existing["pdf_path"]).is_file())
        if reused:
            session_id = existing["id"]
        else:
            try:
                path = await ensure_pdf(db, paper_id)
                content = await asyncio.to_thread(path.read_bytes)
                session = await get_pdf_chat_service().create_session(content, f"{paper_id}.pdf", paper["title"])
            except GroundingError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            except Exception as exc:
                logger.exception("Could not import paper %s", paper_id)
                raise HTTPException(status_code=500, detail="无法建立阅读会话") from exc
            session_id = session.id
            if not db.update_pdf_chat_session(session_id, {"paper_id": paper_id}):
                raise HTTPException(status_code=500, detail="阅读会话关联失败")
        state = db.get_paper_user_state(paper_id) or {}
        if state.get("reading_status", "unread") in {"unread", "read-later"}:
            db.update_paper_user_state(paper_id, {"reading_status": "reading"})
        return {
            "success": True, "session_id": session_id, "reused": reused,
            "redirect": f"/pdf-reader/{session_id}",
        }


# =========================================================================
# 论文用户状态 API (Phase 6.3)
# =========================================================================

VALID_READING_STATUSES = {"unread", "reading", "read", "favorite", "read-later"}


class ReadingStatusRequest(BaseModel):
    reading_status: str


class UserStateRequest(BaseModel):
    """评分 / 笔记。两个字段都可选，只改传上来的那个"""
    user_rating: Optional[float] = None
    notes: Optional[str] = None


@papers_router.get("/paper/{paper_id}/user-state")
async def api_get_user_state(paper_id: str):
    """获取论文用户状态（阅读状态、评分、收藏等）"""
    db = get_database()
    state = db.get_paper_user_state(paper_id)
    if not state:
        return {
            "paper_id": paper_id,
            "reading_status": "unread",
            "is_read": False,
            "is_favorited": False,
            "user_rating": None,
            "tags": [],
            "notes": None,
        }
    return {
        "paper_id": paper_id,
        "reading_status": "favorite" if state.get("is_favorited") else state.get("reading_status", "unread"),
        "is_read": bool(state.get("is_read", 0)),
        "is_favorited": bool(state.get("is_favorited", 0)),
        "user_rating": state.get("user_rating"),
        "tags": state.get("tags", []),
        "notes": state.get("notes"),
    }


@papers_router.patch("/paper/{paper_id}/status")
async def api_update_reading_status(paper_id: str, req: ReadingStatusRequest):
    """更新论文阅读状态"""
    if req.reading_status not in VALID_READING_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid reading_status. Must be one of: {', '.join(VALID_READING_STATUSES)}"
        )

    service = get_paper_service()
    paper = service.get_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    db = get_database()

    current = db.get_paper_user_state(paper_id) or {}
    visible = "favorite" if current.get("is_favorited") else current.get("reading_status")
    if visible == req.reading_status:
        return {"success": True, "reading_status": req.reading_status}
    if req.reading_status == "favorite":
        # Leave the independent read flag and position untouched. Legacy rows
        # that used the status itself as a star are handled on removal.
        update_data = {"is_favorited": 1}
    else:
        update_data = {
            "reading_status": req.reading_status,
            "is_favorited": 0,
            "is_read": int(req.reading_status == "read"),
        }
    success = db.update_paper_user_state(paper_id, update_data)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to update status")

    # 也记录交互到偏好系统
    try:
        from src.services.preference_manager import PreferenceManager
        pref = PreferenceManager(db)
        if req.reading_status == "favorite":
            await pref.record_interaction(paper_id, "favorite")
        elif req.reading_status == "read" and current.get("reading_status") != "read" and not current.get("is_read"):
            await pref.record_interaction(paper_id, "read")
    except Exception:
        pass  # 偏好记录失败不影响主流程

    return {"success": True, "reading_status": req.reading_status}


@papers_router.patch("/paper/{paper_id}/user-state")
async def api_update_user_state(paper_id: str, req: UserStateRequest):
    """更新评分 / 笔记

    这两项以前只写进 paper_interactions（喂推荐用），paper_user_state 里始终是空的，
    页面一刷新用户就看不到自己打过的分。现在两边都写：user_state 负责回显，
    interactions 负责偏好学习。
    """
    if req.user_rating is None and req.notes is None:
        raise HTTPException(status_code=400, detail="user_rating 与 notes 至少给一个")
    if req.user_rating is not None and not (0 <= req.user_rating <= 10):
        raise HTTPException(status_code=400, detail="user_rating 取值范围 0-10")

    service = get_paper_service()
    if not service.get_paper(paper_id):
        raise HTTPException(status_code=404, detail="Paper not found")

    db = get_database()
    current = db.get_paper_user_state(paper_id) or {}
    update_data: dict = {}
    if req.user_rating is not None and (current.get("user_rating") or 0) != req.user_rating:
        update_data["user_rating"] = req.user_rating
    if req.notes is not None and (current.get("notes") or "") != req.notes:
        update_data["notes"] = req.notes

    if update_data and not db.update_paper_user_state(paper_id, update_data):
        raise HTTPException(status_code=500, detail="Failed to update user state")

    try:
        from src.services.preference_manager import PreferenceManager
        pref = PreferenceManager(db)
        if update_data.get("user_rating"):
            await pref.record_interaction(paper_id, "rate", str(req.user_rating))
        if update_data.get("notes"):
            await pref.record_interaction(paper_id, "note", req.notes)
    except Exception:
        pass  # 偏好记录失败不影响主流程

    return {"success": True, "user_rating": req.user_rating, "notes": req.notes}
