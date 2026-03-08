"""Papers Routes

Phase 2 重构：论文相关的 API 端点。
"""
from typing import Optional
import asyncio
import uuid

from fastapi import APIRouter, Query, HTTPException

from src.web.helpers import get_storage, get_real_papers, get_real_paper

router = APIRouter(prefix="/api", tags=["papers"])


# 任务状态追踪 (从 app.py 导入)
# TODO: 重构为独立的任务管理模块
def get_running_tasks():
    """获取任务状态字典"""
    from src.web.app import running_tasks
    return running_tasks


@router.get("/stats")
async def api_stats():
    """获取统计数据API"""
    from src.web.helpers import get_real_stats
    return get_real_stats()


@router.get("/papers")
async def api_papers(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    filter: str = Query("all"),
    source: Optional[str] = Query(None),
    sort: str = Query("date"),
):
    """获取论文列表API"""
    papers = get_real_papers(limit=limit * 2, filter_type=filter)  # 获取更多以供过滤

    # 源过滤
    if source and source != "all":
        papers = [p for p in papers if p.get("source") == source]

    # 排序
    if sort == "date":
        papers.sort(key=lambda x: x.get("published_date", "") or "", reverse=True)
    elif sort == "score":
        papers.sort(key=lambda x: x.get("score") or 0, reverse=True)
    elif sort == "citations":
        papers.sort(key=lambda x: x.get("citation_count") or 0, reverse=True)

    # 分页
    total = len(papers)
    papers = papers[offset:offset + limit]

    storage = get_storage()
    db_total = storage.get_paper_count() if storage else total

    return {
        "papers": papers,
        "total": db_total,
        "offset": offset,
        "limit": limit,
        "filter": filter,
        "source": source,
        "sort": sort,
    }


@router.get("/paper/{paper_id}")
async def api_get_paper(paper_id: str):
    """获取单篇论文详情API"""
    paper = get_real_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    return paper


@router.post("/paper/{paper_id}/favorite")
async def api_toggle_favorite(paper_id: str):
    """切换论文收藏状态"""
    storage = get_storage()
    if not storage:
        return {"success": False, "error": "存储服务不可用"}

    paper = storage.get_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    # 切换收藏状态
    new_status = not getattr(paper, 'is_favorite', False)
    try:
        storage.update_paper(paper_id, {"is_favorite": new_status})
        return {"success": True, "is_favorite": new_status, "message": "已收藏" if new_status else "已取消收藏"}
    except Exception as e:
        return {"success": False, "error": str(e)}


@router.get("/paper/{paper_id}/download")
async def api_download_pdf(paper_id: str):
    """获取PDF下载链接"""
    paper = get_real_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    pdf_url = paper.get("pdf_url")
    if not pdf_url:
        # 尝试构建arxiv PDF URL
        if paper.get("source") == "arxiv":
            arxiv_id = paper_id.replace("arxiv:", "")
            pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"

    if pdf_url:
        return {"success": True, "pdf_url": pdf_url, "title": paper.get("title", "paper")}
    else:
        return {"success": False, "error": "PDF链接不可用"}


@router.post("/analyze/{paper_id}")
async def api_analyze_paper(paper_id: str):
    """触发论文分析API"""
    from src.web.app import running_tasks, do_analyze_task
    
    task_id = str(uuid.uuid4())[:8]

    # 立即返回任务ID
    running_tasks[task_id] = {
        "status": "running",
        "progress": 0,
        "message": "正在初始化分析任务..."
    }

    # 使用 asyncio.create_task 在后台执行
    asyncio.create_task(do_analyze_task(task_id, paper_id))

    return {"status": "started", "task_id": task_id, "paper_id": paper_id, "message": "开始分析论文..."}


@router.get("/task/{task_id}")
async def api_task_status(task_id: str):
    """获取任务状态"""
    from src.web.app import running_tasks

    if task_id in running_tasks:
        return running_tasks[task_id]
    return {"status": "not_found", "message": "任务不存在"}

# 注意：论文用户状态 API (user-state, status) 在 subscriptions.py 的 papers_router 上
# papers.py 的 router 未被 app.py 注册，不要在此添加新端点
