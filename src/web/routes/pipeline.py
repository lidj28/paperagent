"""管道 API 路由 - Pipeline 配置与运行管理

端点：
- GET  /api/pipeline/config                  获取完整管道配置
- PUT  /api/pipeline/config                  更新全局管道配置
- PUT  /api/pipeline/config/stages/{key}     更新某阶段配置
- POST /api/pipeline/analyze/{paper_id}      触发单篇论文分析（SSE 流式进度）
- POST /api/pipeline/analyze/batch           批量分析（SSE 流式进度）
- GET  /api/pipeline/runs                    分析运行列表
- GET  /api/pipeline/runs/{run_id}           运行详情
"""

import asyncio
import json
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from src.models.paper import Paper, PaperSource

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/pipeline", tags=["pipeline"])


# =========================================================================
# 请求模型
# =========================================================================

class StageConfigUpdate(BaseModel):
    provider_id: Optional[str] = None
    model_id: Optional[str] = None
    assistant_id: Optional[str] = None
    enabled: Optional[bool] = None
    max_tokens: Optional[int] = None
    temperature: Optional[float] = None
    system_prompt: Optional[str] = None


class AnalyzeRequest(BaseModel):
    complexity: str = "standard"
    profile_id: Optional[str] = None


class BatchAnalyzeRequest(BaseModel):
    paper_ids: list[str]
    complexity: str = "standard"
    profile_id: Optional[str] = None


class PipelineConfigUpdate(BaseModel):
    enable_triage: Optional[bool] = None
    triage_threshold: Optional[float] = None
    enable_critic: Optional[bool] = None
    critic_threshold: Optional[float] = None
    enable_recommendation: Optional[bool] = None
    enable_quality_gates: Optional[bool] = None
    enable_reflexion: Optional[bool] = None
    reflexion_max_rounds: Optional[int] = None
    specter_similarity_weight: Optional[float] = None
    stage_timeout: Optional[float] = None
    max_retries: Optional[int] = None
    max_parallel: Optional[int] = None


# =========================================================================
# 辅助函数
# =========================================================================

def _get_db():
    """获取数据库服务"""
    from src.services.paper_service import get_paper_service
    service = get_paper_service()
    return service.db


def _load_pipeline_config(db) -> "PipelineConfig":
    """从 DB 加载已保存的管道配置，合并到默认值"""
    import sqlite3
    from src.services.pipeline import PipelineConfig

    config = PipelineConfig()
    try:
        with sqlite3.connect(db.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT value_json FROM user_preference_profile WHERE key = 'pipeline_config'"
            ).fetchone()
        if row and row['value_json']:
            saved = json.loads(row['value_json'])
            for key, value in saved.items():
                if hasattr(config, key):
                    setattr(config, key, value)
    except Exception as e:
        logger.warning(f"Failed to load pipeline config from DB: {e}")
    return config


def _get_pipeline():
    """获取 PaperAnalysisPipeline 实例（首次加载持久化配置）"""
    from src.services.pipeline import get_pipeline
    db = _get_db()
    # get_pipeline 内部有单例缓存，仅首次创建时使用 config
    # 后续调用只注入 db
    pipeline = get_pipeline(db=db)
    return pipeline


from src.utils.converters import paper_from_db as _paper_from_db  # noqa: E402


# =========================================================================
# 管道配置端点
# =========================================================================

@router.get("/config")
async def get_pipeline_config():
    """获取完整管道配置（阶段列表 + 全局参数）"""
    import sqlite3
    from dataclasses import asdict

    db = _get_db()

    with sqlite3.connect(db.db_path) as conn:
        conn.row_factory = sqlite3.Row
        stages = conn.execute(
            "SELECT * FROM analysis_pipeline_config ORDER BY stage_order"
        ).fetchall()

    config = _load_pipeline_config(db)

    return {
        "stages": [dict(s) for s in stages],
        "global_config": asdict(config),
    }


@router.put("/config")
async def update_pipeline_global_config(req: PipelineConfigUpdate):
    """更新管道全局配置"""
    import sqlite3
    from datetime import datetime

    db = _get_db()

    config_data = {k: v for k, v in req.model_dump().items() if v is not None}
    if not config_data:
        raise HTTPException(status_code=400, detail="No config fields provided")

    with sqlite3.connect(db.db_path) as conn:
        conn.execute(
            """INSERT OR REPLACE INTO user_preference_profile (key, value_json, version, updated_at)
               VALUES ('pipeline_config', ?, 1, ?)""",
            (json.dumps(config_data), datetime.now().isoformat()),
        )
        conn.commit()

    # 重建 pipeline 单例以应用新配置
    from src.services.pipeline import get_pipeline
    new_config = _load_pipeline_config(db)
    get_pipeline(config=new_config, db=db)

    return {"success": True, "updated": config_data}


@router.put("/config/stages/{stage_key}")
async def update_stage_config(stage_key: str, req: StageConfigUpdate):
    """更新某阶段配置"""
    import sqlite3
    from datetime import datetime

    db = _get_db()

    updates = []
    params = []

    data = req.model_dump(exclude_none=True)

    # 互斥: assistant_id 与 provider_id/model_id 不能共存
    if "assistant_id" in data and data["assistant_id"]:
        data.pop("provider_id", None)
        data.pop("model_id", None)
        updates.append("provider_id = NULL")
        updates.append("model_id = NULL")
    elif "provider_id" in data or "model_id" in data:
        data.pop("assistant_id", None)
        updates.append("assistant_id = NULL")

    for field, value in data.items():
        if field == "enabled":
            updates.append(f"{field} = ?")
            params.append(1 if value else 0)
        else:
            updates.append(f"{field} = ?")
            params.append(value)

    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")

    updates.append("updated_at = ?")
    params.append(datetime.now().isoformat())
    params.append(stage_key)

    with sqlite3.connect(db.db_path) as conn:
        result = conn.execute(
            f"UPDATE analysis_pipeline_config SET {', '.join(updates)} WHERE stage_key = ?",
            params,
        )
        conn.commit()

        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail=f"Stage '{stage_key}' not found")

    return {"success": True, "stage_key": stage_key}


# =========================================================================
# 分析执行端点
# =========================================================================

@router.post("/analyze/{paper_id}")
async def analyze_paper(paper_id: str, req: AnalyzeRequest = AnalyzeRequest()):
    """使用 PaperAnalysisPipeline 分析单篇论文 — SSE 流式返回进度"""
    db = _get_db()
    paper_row = db.get_paper(paper_id)
    if not paper_row:
        raise HTTPException(status_code=404, detail=f"Paper '{paper_id}' not found")

    paper = _paper_from_db(paper_row)
    pdf_content = (paper_row.get("full_text") or "").strip() or None
    pdf_path = paper_row.get("pdf_local_path") or None
    if not pdf_content and not pdf_path:
        raise HTTPException(status_code=409, detail="Full text required. Download PDF before analysis.")

    async def event_stream():
        pipeline = _get_pipeline()

        # SSE 进度回调
        async def progress_cb(event_type: str, data: dict):
            yield_data = {"type": event_type, **data}
            # 注意：这里不能直接 yield，需要通过队列传递
            pass

        # 用 asyncio.Queue 桥接回调和 SSE 流
        queue: asyncio.Queue = asyncio.Queue()

        async def cb(event_type: str, data: dict):
            await queue.put({"type": event_type, **data})

        async def run_pipeline():
            try:
                result = await pipeline.execute(
                    paper=paper,
                    pdf_content=pdf_content,
                    pdf_path=pdf_path,
                    progress_callback=cb,
                    complexity=req.complexity,
                )
                if not result.success:
                    await queue.put({
                        "type": "error",
                        "paper_id": paper_id,
                        "error": str(result.error),
                    })
            except Exception as e:
                logger.error(f"Pipeline failed for {paper_id}: {e}", exc_info=True)
                await queue.put({
                    "type": "error",
                    "paper_id": paper_id,
                    "error": str(e),
                })
            finally:
                await queue.put(None)  # sentinel

        # 启动管道任务
        task = asyncio.create_task(run_pipeline())

        # 发送 started
        yield f"data: {json.dumps({'type': 'started', 'paper_id': paper_id, 'complexity': req.complexity})}\n\n"

        # 流式发送进度事件
        while True:
            event = await queue.get()
            if event is None:
                break
            yield f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"

        yield "data: [DONE]\n\n"

        # 确保任务完成
        await task

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/analyze/batch")
async def batch_analyze(req: BatchAnalyzeRequest):
    """批量分析论文 — SSE 流式返回每篇进度"""
    if not req.paper_ids:
        raise HTTPException(status_code=400, detail="No paper IDs provided")
    if len(req.paper_ids) > 50:
        raise HTTPException(status_code=400, detail="Maximum 50 papers per batch")

    db = _get_db()

    async def event_stream():
        pipeline = _get_pipeline()
        total = len(req.paper_ids)
        completed = 0
        failed = 0

        yield f"data: {json.dumps({'type': 'started', 'total': total})}\n\n"

        for i, pid in enumerate(req.paper_ids):
            paper_row = db.get_paper(pid)
            if not paper_row:
                failed += 1
                yield f"data: {json.dumps({'type': 'paper_done', 'paper_id': pid, 'status': 'failed', 'error': 'Paper not found', 'index': i, 'total': total})}\n\n"
                continue

            paper = _paper_from_db(paper_row)
            pdf_content = (paper_row.get("full_text") or "").strip() or None
            pdf_path = paper_row.get("pdf_local_path") or None
            if not pdf_content and not pdf_path:
                failed += 1
                yield f"data: {json.dumps({'type': 'paper_done', 'paper_id': pid, 'status': 'failed', 'error': 'Full text required. Download PDF before analysis.', 'index': i, 'total': total})}\n\n"
                continue

            yield f"data: {json.dumps({'type': 'progress', 'paper_id': pid, 'index': i, 'total': total})}\n\n"

            try:
                result = await pipeline.execute(
                    paper=paper,
                    pdf_content=pdf_content,
                    pdf_path=pdf_path,
                    complexity=req.complexity,
                )
                if result.success:
                    completed += 1
                    status = "completed"
                else:
                    failed += 1
                    status = "failed"
                yield f"data: {json.dumps({'type': 'paper_done', 'paper_id': pid, 'status': status, 'index': i, 'total': total}, ensure_ascii=False, default=str)}\n\n"
            except Exception as e:
                failed += 1
                yield f"data: {json.dumps({'type': 'paper_done', 'paper_id': pid, 'status': 'failed', 'error': str(e), 'index': i, 'total': total})}\n\n"

        yield f"data: {json.dumps({'type': 'completed', 'total': total, 'completed': completed, 'failed': failed})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


# =========================================================================
# 运行记录查询
# =========================================================================

@router.get("/runs")
async def list_runs(
    paper_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
):
    """获取管道运行列表"""
    from src.services.pipeline import get_runs
    db = _get_db()
    runs = get_runs(db, paper_id=paper_id, status=status, limit=limit, offset=offset)
    return {"runs": runs, "total": len(runs)}


@router.get("/runs/{run_id}")
async def get_run_detail(run_id: str):
    """获取运行详情（含所有阶段追踪）"""
    from src.services.pipeline import get_run
    db = _get_db()
    run = get_run(db, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@router.get("/papers/{paper_id}/page-image/{page_num}")
async def get_paper_page_image(paper_id: str, page_num: int, dpi: int = 150):
    """渲染论文 PDF 指定页为 PNG 图片（用于分析报告内嵌图表预览）

    Args:
        paper_id: 论文 ID
        page_num: 页码 (1-based)
        dpi: 渲染分辨率 (默认 150)
    """
    import io
    import os
    from fastapi.responses import Response

    db = _get_db()
    row = db.get_paper(paper_id)
    if not row:
        raise HTTPException(status_code=404, detail="Paper not found")

    pdf_path = row.get("pdf_local_path")
    if not pdf_path or not os.path.exists(pdf_path):
        raise HTTPException(status_code=404, detail="PDF file not available")

    try:
        from pdf2image import convert_from_path

        images = convert_from_path(
            pdf_path,
            first_page=page_num,
            last_page=page_num,
            dpi=min(dpi, 200),
        )
        if not images:
            raise HTTPException(status_code=400, detail=f"Page {page_num} not found")

        buf = io.BytesIO()
        images[0].save(buf, format="PNG", optimize=True)
        img_bytes = buf.getvalue()

        return Response(
            content=img_bytes,
            media_type="image/png",
            headers={
                "Cache-Control": "public, max-age=86400",
                "Content-Disposition": f'inline; filename="paper_{paper_id}_p{page_num}.png"',
            },
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to render page image: {e}")
        raise HTTPException(status_code=500, detail="Failed to render page")
