"""Subscription Routes - 论文订阅管理 API

提供订阅 CRUD 和手动爬取触发接口。
"""
import asyncio
import json
import logging
import uuid
from typing import Optional

logger = logging.getLogger(__name__)

from fastapi import APIRouter, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from src.services.paper_service import get_paper_service
from src.services.database import get_database

router = APIRouter(prefix="/api/subscriptions", tags=["subscriptions"])


# ==================== Request Models ====================

class CreateSubscriptionRequest(BaseModel):
    name: str
    description: str = ""
    keywords: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    arxiv_categories: list[str] = Field(default_factory=list)
    crawl_frequency: str = "daily"
    max_results_per_source: int = 20
    enabled: bool = True


class UpdateSubscriptionRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    keywords: Optional[list[str]] = None
    sources: Optional[list[str]] = None
    arxiv_categories: Optional[list[str]] = None
    crawl_frequency: Optional[str] = None
    max_results_per_source: Optional[int] = None
    enabled: Optional[bool] = None


class ManualCrawlRequest(BaseModel):
    sources: list[str] = Field(default_factory=lambda: ["arxiv"])
    maxResults: int = 20
    auto_analyze: bool = False
    profile_id: Optional[str] = None


# ==================== Routes ====================

def _sub_to_camel(sub: dict) -> dict:
    """Convert subscription dict to camelCase for frontend"""
    return {
        "id": sub.get("id", ""),
        "name": sub.get("name", ""),
        "description": sub.get("description", ""),
        "keywords": sub.get("keywords", []),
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
        "success": True,
        "result": result.model_dump(),
    }


# ==================== Papers Routes (重构) ====================

papers_router = APIRouter(prefix="/api", tags=["papers"])


@papers_router.get("/papers")
async def list_papers(
    limit: int = 20,
    offset: int = 0,
    filter: str = "all",
    sort: str = "date",
    source: Optional[str] = None,
    search: Optional[str] = None,
):
    """获取论文列表

    filter 支持两种格式:
    - 枚举值: "all", "must_read", "recommended", "has_code", "analyzed"
    - 复合格式: "score_gte:7,analyzed:true" (逗号分隔)

    sort: "newest" | "score_desc" | "score_asc" | "citations"
    search: 搜索标题和作者（模糊匹配）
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

    papers, total = service.get_papers(
        limit=limit, offset=offset, filter_type=filter_type,
        sort=sort_key, search=search or "",
    )

    # 应用分数过滤（后置过滤）
    if min_score > 0:
        papers = [p for p in papers if (p.get("score") or 0) >= min_score]

    # 源过滤
    if source and source != "all":
        papers = [p for p in papers if p.get("source") == source]

    # Extract dimension scores from analysis, then strip heavy fields
    for p in papers:
        analysis = p.get("analysis")
        if analysis and isinstance(analysis, dict):
            dim_scores = {}
            # New pipeline: evaluation.aggregated_scores.{dim}.final_score
            agg = analysis.get("evaluation", {})
            if isinstance(agg, dict):
                agg_scores = agg.get("aggregated_scores", {})
                if isinstance(agg_scores, dict):
                    for dim in ("innovation", "rigor", "clarity", "impact", "practicality"):
                        s = agg_scores.get(dim)
                        if isinstance(s, dict) and "final_score" in s:
                            dim_scores[dim] = s["final_score"]
            # Fallback: old flat format — evaluation.innovation_score etc.
            if not dim_scores:
                eval_data = analysis.get("evaluation", {})
                if isinstance(eval_data, dict):
                    for dim in ("innovation", "rigor", "clarity", "impact", "practicality"):
                        val = eval_data.get(f"{dim}_score")
                        if val is not None:
                            try:
                                dim_scores[dim] = float(val)
                            except (ValueError, TypeError):
                                pass
            p["dimension_scores"] = dim_scores if dim_scores else None
        else:
            p["dimension_scores"] = None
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
    return paper


@papers_router.get("/stats")
async def get_stats():
    """获取统计数据"""
    service = get_paper_service()
    stats = service.get_stats()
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
async def get_recommendations(limit: int = 10):
    """获取个性化推荐论文 — 三信号融合排序

    信号权重：
    1. 分析评分 (40%) — FinalEvaluation.final_score
    2. 用户偏好匹配 (35%) — 话题关键词 + 偏好画像
    3. SPECTER2 语义相似度 (25%) — 与用户收藏论文的向量距离
    """
    service = get_paper_service()

    # 获取已分析论文池
    papers = service.db.get_papers(limit=200, filter_type="analyzed")
    analyzed = [p for p in papers if p.get('score')]

    if not analyzed:
        return {"papers": [], "total": 0, "method": "empty"}

    # 加载用户偏好
    preference_weights = {}
    favorite_ids = []
    try:
        from src.services.preference_manager import PreferenceManager
        pref_mgr = PreferenceManager(service.db)
        preference_weights = await pref_mgr.get_topic_weights()
        favorite_ids = await pref_mgr.get_favorite_paper_ids(limit=50)
    except Exception as e:
        logger.warning(f"Preference loading failed, using score-only: {e}")

    # 加载 SPECTER 相似度（与收藏论文的平均相似度）
    specter_scores = {}
    if favorite_ids:
        try:
            from src.services.specter_service import SpecterService
            specter = SpecterService(service.db)

            # 获取收藏论文的平均嵌入
            fav_embeddings = await specter.batch_embeddings(favorite_ids)
            if fav_embeddings:
                import numpy as np
                fav_vectors = list(fav_embeddings.values())
                centroid = np.mean(fav_vectors, axis=0).tolist()

                # 对每篇候选论文计算与 centroid 的相似度
                for paper in analyzed:
                    try:
                        emb = await specter.get_embedding(paper['id'])
                        if emb:
                            # cosine similarity
                            dot = sum(a * b for a, b in zip(centroid, emb))
                            norm_a = sum(a * a for a in centroid) ** 0.5
                            norm_b = sum(b * b for b in emb) ** 0.5
                            if norm_a > 0 and norm_b > 0:
                                specter_scores[paper['id']] = dot / (norm_a * norm_b)
                    except Exception:
                        pass
        except ImportError:
            pass
        except Exception as e:
            logger.debug(f"SPECTER similarity failed: {e}")

    # 三信号融合排序
    w_score = 0.40
    w_pref = 0.35
    w_specter = 0.25

    # 如果没有偏好或 SPECTER 数据，调整权重
    has_pref = bool(preference_weights)
    has_specter = bool(specter_scores)
    if not has_pref and not has_specter:
        w_score = 1.0
        w_pref = 0.0
        w_specter = 0.0
    elif not has_specter:
        w_score = 0.55
        w_pref = 0.45
        w_specter = 0.0
    elif not has_pref:
        w_score = 0.60
        w_pref = 0.0
        w_specter = 0.40

    scored_papers = []
    for paper in analyzed:
        pid = paper['id']

        # Signal 1: 分析评分 (归一化到 0-1)
        analysis_score = min(paper.get('score', 0) / 10.0, 1.0)

        # Signal 2: 偏好匹配 (关键词重叠)
        pref_score = 0.0
        if preference_weights:
            title_abstract = (paper.get('title', '') + ' ' + (paper.get('abstract', '') or '')).lower()
            # 双层匹配：完整短语匹配（全权重）+ 词级匹配（半权重）
            total_weight = 0.0
            for kw, w in preference_weights.items():
                kw_lower = kw.lower()
                if kw_lower in title_abstract:
                    total_weight += w  # 完整短语匹配
                else:
                    # 词级部分匹配：topic 的每个词在文本中出现的比例
                    words = kw_lower.split()
                    if len(words) > 1:
                        hit = sum(1 for wd in words if wd in title_abstract)
                        if hit > 0:
                            total_weight += w * (hit / len(words)) * 0.5
            pref_score = min(total_weight, 1.0)  # cap at 1.0

        # Signal 3: SPECTER 相似度
        specter_score = specter_scores.get(pid, 0.0)

        # 融合
        composite = w_score * analysis_score + w_pref * pref_score + w_specter * specter_score

        paper['_composite_score'] = round(composite, 4)
        paper['_signals'] = {
            'analysis': round(analysis_score, 3),
            'preference': round(pref_score, 3),
            'specter': round(specter_score, 3),
        }
        scored_papers.append(paper)

    # 按综合分排序
    scored_papers.sort(key=lambda x: x['_composite_score'], reverse=True)
    result = scored_papers[:limit]

    # 清理内部字段，转为 reason；去掉 analysis 大字段
    STRIP_KEYS = {'analysis', 'full_text', 'abstract'}
    for p in result:
        signals = p.pop('_signals', {})
        composite = p.pop('_composite_score', 0)
        p['recommendation_score'] = composite
        p['recommendation_signals'] = signals
        for k in STRIP_KEYS:
            p.pop(k, None)

    method = "3-signal" if (has_pref or has_specter) else "score-only"
    return {"papers": result, "total": len(result), "method": method}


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


@papers_router.post("/paper/{paper_id}/analyze")
async def analyze_paper(paper_id: str):
    """触发单篇论文分析 — 重定向到新管道"""
    from src.services.pipeline import get_pipeline
    from src.utils.converters import paper_from_db as _paper_from_db

    service = get_paper_service()
    paper_row = service.get_paper(paper_id)
    if not paper_row:
        raise HTTPException(status_code=404, detail="Paper not found")

    pipeline = get_pipeline(db=service.db)
    paper = _paper_from_db(paper_row)
    pdf_content = (paper_row.get("full_text") or "").strip() or None
    pdf_path = paper_row.get("pdf_local_path") or None
    if not pdf_content and not pdf_path:
        raise HTTPException(status_code=409, detail="Full text required. Download PDF before analysis.")

    result = await pipeline.execute(paper=paper, pdf_content=pdf_content, pdf_path=pdf_path)
    if result.success:
        eval_data = result.value
        return {
            "status": "completed",
            "paper_id": paper_id,
            "score": eval_data.final_score,
            "recommendation": eval_data.recommendation.value,
        }
    else:
        return {"status": "failed", "paper_id": paper_id, "error": str(result.error)}


@papers_router.post("/analyze/batch")
async def analyze_batch(limit: int = 10):
    """批量分析未分析的论文 — 重定向到新管道"""
    from src.services.pipeline import get_pipeline
    from src.utils.converters import paper_from_db as _paper_from_db

    service = get_paper_service()
    papers = service.db.get_papers(limit=limit, filter_type="all", only_unanalyzed=True)

    if not papers:
        return {"total": 0, "success": 0, "failed": 0}

    pipeline = get_pipeline(db=service.db)
    paper_objs = [_paper_from_db(p) for p in papers]

    pdf_contents: dict[str, str] = {}
    pdf_paths: dict[str, str] = {}
    for p in papers:
        full_text = (p.get("full_text") or "").strip()
        if full_text:
            pdf_contents[p["id"]] = full_text
        pdf_path = p.get("pdf_local_path") or None
        if pdf_path:
            pdf_paths[p["id"]] = pdf_path

    results = await pipeline.execute_batch(
        papers=paper_objs,
        pdf_contents=pdf_contents,
        pdf_paths=pdf_paths,
    )

    success = sum(1 for r in results if r.success)
    return {"total": len(papers), "success": success, "failed": len(papers) - success}


@papers_router.get("/sources")
async def get_sources():
    """获取可用数据源列表"""
    service = get_paper_service()
    sources = service.get_available_sources()
    return {
        "sources": sources,
        "defaultSources": ["arxiv", "semantic_scholar", "huggingface"],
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
        health.append(h)
    return {"sources": health}


@papers_router.post("/crawl/manual")
async def manual_crawl(req: ManualCrawlRequest):
    """手动触发爬取 — SSE 流式返回每个源的进度，可选自动分析"""
    service = get_paper_service()

    async def event_stream():
        import time
        start = time.time()
        sources = req.sources or list(service._adapters.keys())[:3]
        total_fetched = 0
        total_stored = 0
        total_dup = 0
        all_stored_ids: list[str] = []
        errors = []

        for i, source_name in enumerate(sources):
            # 发送"正在爬取"事件
            yield f"data: {json.dumps({'type': 'progress', 'source': source_name, 'index': i, 'total_sources': len(sources)})}\n\n"

            adapter = service._adapters.get(source_name)
            if not adapter:
                errors.append(f"Adapter not found: {source_name}")
                yield f"data: {json.dumps({'type': 'source_done', 'source': source_name, 'fetched': 0, 'stored': 0, 'duplicated': 0, 'error': f'Adapter not found: {source_name}'})}\n\n"
                continue

            try:
                papers = await adapter.fetch_latest(max_results=req.maxResults)
                stored, dup, stored_ids = service._store_papers(papers)
                total_fetched += len(papers)
                total_stored += stored
                total_dup += dup
                all_stored_ids.extend(stored_ids)

                download_stats = {"downloaded": 0, "skipped": 0, "failed": 0, "errors": []}
                if stored_ids:
                    download_stats = await service.download_pdfs_for_papers(stored_ids)
                    if download_stats.get("failed"):
                        errors.extend(download_stats.get("errors", [])[:5])

                yield f"data: {json.dumps({'type': 'source_done', 'source': source_name, 'fetched': len(papers), 'stored': stored, 'duplicated': dup, 'pdf_downloaded': download_stats.get('downloaded', 0), 'pdf_failed': download_stats.get('failed', 0)})}\n\n"
            except Exception as e:
                errors.append(f"{source_name}: {e}")
                yield f"data: {json.dumps({'type': 'source_done', 'source': source_name, 'fetched': 0, 'stored': 0, 'duplicated': 0, 'error': str(e)})}\n\n"

        duration = round(time.time() - start, 2)
        yield f"data: {json.dumps({'type': 'done', 'papers_fetched': total_fetched, 'papers_stored': total_stored, 'papers_duplicated': total_dup, 'errors': errors, 'duration_seconds': duration})}\n\n"

        # ---- 自动分析 ----
        if req.auto_analyze and all_stored_ids:
            from src.services.pipeline import get_pipeline
            from src.utils.converters import paper_from_db as _paper_from_db

            pipeline = get_pipeline(db=service.db)

            yield f"data: {json.dumps({'type': 'analyze_started', 'total': len(all_stored_ids)})}\n\n"

            completed = 0
            failed = 0
            for idx, pid in enumerate(all_stored_ids):
                yield f"data: {json.dumps({'type': 'analyze_progress', 'paper_id': pid, 'index': idx, 'total': len(all_stored_ids)})}\n\n"
                try:
                    paper_row = service.db.get_paper(pid)
                    if not paper_row:
                        raise ValueError(f"Paper {pid} not found")
                    paper = _paper_from_db(paper_row)
                    pdf_content = (paper_row.get("full_text") or "").strip() or None
                    pdf_path = paper_row.get("pdf_local_path") or None
                    result = await pipeline.execute(
                        paper=paper,
                        pdf_content=pdf_content,
                        pdf_path=pdf_path,
                    )
                    if result.success:
                        status = "completed"
                        score = result.value.final_score if result.value else None
                        completed += 1
                    else:
                        status = "failed"
                        score = None
                        failed += 1
                    yield f"data: {json.dumps({'type': 'analyze_paper_done', 'paper_id': pid, 'status': status, 'score': score, 'index': idx, 'total': len(all_stored_ids)}, default=str)}\n\n"
                except Exception as e:
                    failed += 1
                    yield f"data: {json.dumps({'type': 'analyze_paper_done', 'paper_id': pid, 'status': 'failed', 'error': str(e), 'index': idx, 'total': len(all_stored_ids)})}\n\n"

            yield f"data: {json.dumps({'type': 'analyze_done', 'completed': completed, 'failed': failed, 'total': len(all_stored_ids)})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@papers_router.post("/paper/{paper_id}/favorite")
async def toggle_favorite(paper_id: str):
    """切换论文收藏状态"""
    service = get_paper_service()
    paper = service.get_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    current = bool(paper.get('is_favorited', False))
    new_status = not current
    try:
        service.db.update_paper_user_state(paper_id, {"is_favorited": new_status})
        return {"success": True, "isFavorite": new_status}
    except Exception as e:
        return {"success": False, "error": str(e)}


# ==================== Analysis Pipeline Config Routes ====================

class UpdateStageConfigRequest(BaseModel):
    stage_name: Optional[str] = None
    description: Optional[str] = None
    provider_id: Optional[str] = None
    model_id: Optional[str] = None
    enabled: Optional[bool] = None
    max_tokens: Optional[int] = None
    temperature: Optional[float] = None
    system_prompt: Optional[str] = None
    user_prompt_template: Optional[str] = None


class UpdateStageModelRequest(BaseModel):
    provider_id: Optional[str] = None
    model_id: Optional[str] = None


@papers_router.get("/analysis/pipeline")
async def get_pipeline_config():
    """获取分析管线配置"""
    service = get_paper_service()
    stages = service.get_pipeline_config()
    return {"stages": stages}


@papers_router.put("/analysis/pipeline/{stage_key}")
async def update_stage_config(stage_key: str, req: UpdateStageConfigRequest):
    """更新单个阶段配置"""
    service = get_paper_service()
    data = {k: v for k, v in req.model_dump().items() if v is not None}
    data['stage_key'] = stage_key
    result = service.update_stage_config(stage_key, data)
    if not result:
        raise HTTPException(status_code=404, detail="Stage not found")
    return {"stage": result}


@papers_router.put("/analysis/pipeline/{stage_key}/model")
async def update_stage_model(stage_key: str, req: UpdateStageModelRequest):
    """快捷更新阶段的 LLM 模型"""
    service = get_paper_service()
    if not service.update_stage_model(stage_key, req.provider_id, req.model_id):
        raise HTTPException(status_code=404, detail="Stage not found")
    return {"success": True}


@papers_router.get("/analysis/logs/{paper_id}")
async def get_analysis_logs(paper_id: str):
    """获取论文的分析阶段透明日志"""
    service = get_paper_service()
    logs = service.get_analysis_logs(paper_id)
    return {"logs": logs, "paper_id": paper_id}


# =========================================================================
# 新增端点：管道追踪、相似论文、引用图谱、导入PDF
# =========================================================================

@papers_router.get("/paper/{paper_id}/traces")
async def get_paper_traces(paper_id: str):
    """获取论文的管道阶段追踪"""
    from src.services.pipeline import get_runs, get_run
    service = get_paper_service()
    runs = get_runs(service.db, paper_id=paper_id, limit=10)

    # 获取最新运行的详细追踪
    traces = []
    if runs:
        latest = get_run(service.db, runs[0]["id"])
        if latest:
            traces = latest.get("traces", [])

    return {"paper_id": paper_id, "runs": runs, "latest_traces": traces}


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
    """一键导入到 PDF Reader"""
    import httpx
    from src.services.pdf_chat import get_pdf_chat_service

    service = get_paper_service()
    paper = service.get_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    pdf_url = paper.get("pdf_url") or paper.get("url", "")
    if not pdf_url:
        raise HTTPException(status_code=400, detail="No PDF URL available")

    # 下载 PDF
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=60) as client:
            resp = await client.get(pdf_url)
            resp.raise_for_status()
            pdf_content = resp.content
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to download PDF: {e}")

    # 通过 pdf_chat_service 创建会话（处理文本提取、索引等）
    title = paper.get("title", "Imported Paper")
    filename = f"{paper_id}.pdf"
    try:
        pdf_service = get_pdf_chat_service()
        session = await pdf_service.create_session(pdf_content, filename, title)
        # 关联 paper_id 到 PDF session
        db = get_database()
        db.update_pdf_chat_session(session.id, {"paper_id": paper_id})
        return {
            "success": True,
            "session_id": session.id,
            "redirect": f"/pdf-reader/{session.id}",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create PDF session: {e}")


# =========================================================================
# 论文用户状态 API (Phase 6.3)
# =========================================================================

VALID_READING_STATUSES = {"unread", "reading", "read", "favorite", "read-later"}


class ReadingStatusRequest(BaseModel):
    reading_status: str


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
        "reading_status": state.get("reading_status", "unread"),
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

    update_data: dict = {"reading_status": req.reading_status}
    # 同步 is_read 和 is_favorited 字段
    if req.reading_status == "read":
        update_data["is_read"] = 1
    elif req.reading_status == "favorite":
        update_data["is_favorited"] = 1
        update_data["is_read"] = 1
    elif req.reading_status == "unread":
        update_data["is_read"] = 0

    success = db.update_paper_user_state(paper_id, update_data)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to update status")

    # 也记录交互到偏好系统
    try:
        from src.services.preference_manager import PreferenceManager
        pref = PreferenceManager(db)
        if req.reading_status == "favorite":
            await pref.record_interaction(paper_id, "favorite")
        elif req.reading_status == "read":
            await pref.record_interaction(paper_id, "read")
    except Exception:
        pass  # 偏好记录失败不影响主流程

    return {"success": True, "reading_status": req.reading_status}

