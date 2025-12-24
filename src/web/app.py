"""FastAPI Web Application - PaperAgent Dashboard"""
import asyncio
from datetime import datetime
from pathlib import Path
from typing import Optional
import uuid

from fastapi import FastAPI, Request, Query, HTTPException, BackgroundTasks
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

# 路径配置
BASE_DIR = Path(__file__).parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

# 创建FastAPI应用
app = FastAPI(
    title="PaperAgent",
    description="AI论文追踪与分析系统",
    version="1.0.0",
)

# 挂载静态文件
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# 模板引擎
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# 任务状态追踪
running_tasks: dict[str, dict] = {}


# ==================== 数据获取（真实数据 + 备用mock） ====================

def get_storage():
    """获取存储服务"""
    try:
        from src.services.storage import get_storage as _get_storage
        return _get_storage()
    except Exception:
        return None


def get_real_stats() -> dict:
    """获取真实统计数据"""
    storage = get_storage()
    if storage:
        return storage.get_stats()

    # 备用空数据
    return {
        "total_papers": 0,
        "today_papers": 0,
        "analyzed_papers": 0,
        "reports_generated": 0,
        "trending_topics": [],
    }


def get_real_papers(limit: int = 20, filter_type: str = "all") -> list:
    """获取真实论文列表"""
    storage = get_storage()
    if storage:
        papers = storage.get_papers(limit=limit, filter_type=filter_type)
        return [p.model_dump() for p in papers]
    return []


def get_real_paper(paper_id: str) -> Optional[dict]:
    """获取单篇论文"""
    storage = get_storage()
    if storage:
        paper = storage.get_paper(paper_id)
        if paper:
            return paper.model_dump()
    return None


def get_real_reports() -> list:
    """获取真实报告列表"""
    storage = get_storage()
    if storage:
        reports = storage.get_reports()
        return [
            {
                "id": r.id,
                "title": r.title,
                "type": r.report_type,
                "created_at": r.created_at[:16].replace("T", " "),
                "paper_count": r.paper_count,
                "status": r.status,
            }
            for r in reports
        ]
    return []


def get_agents_status() -> list:
    """获取Agent状态"""
    return [
        {"name": "Coordinator", "role": "coordinator", "status": "idle", "tasks_completed": 0},
        {"name": "ArXiv Crawler", "role": "scout", "status": "idle", "tasks_completed": 0},
        {"name": "HuggingFace Crawler", "role": "scout", "status": "idle", "tasks_completed": 0},
        {"name": "Reader", "role": "reader", "status": "idle", "tasks_completed": 0},
        {"name": "Analyst", "role": "analyst", "status": "idle", "tasks_completed": 0},
        {"name": "Critic", "role": "critic", "status": "idle", "tasks_completed": 0},
        {"name": "Evaluator", "role": "evaluator", "status": "idle", "tasks_completed": 0},
        {"name": "Reporter", "role": "writer", "status": "idle", "tasks_completed": 0},
        {"name": "Publisher", "role": "publisher", "status": "idle", "tasks_completed": 0},
    ]


# ==================== 后台任务 ====================

async def do_crawl_task(task_id: str, source: str = "all", max_results: int = 20):
    """执行爬取任务"""
    running_tasks[task_id] = {"status": "running", "progress": 0, "message": "正在爬取..."}

    try:
        from src.main import get_system
        system = get_system()

        running_tasks[task_id]["message"] = f"正在从 {source} 爬取论文..."
        papers = await system.fetch_papers(source, max_results)

        # 保存到存储
        storage = get_storage()
        if storage and papers:
            count = storage.add_papers_from_crawl(papers)
            running_tasks[task_id] = {
                "status": "completed",
                "progress": 100,
                "message": f"成功爬取并保存 {count} 篇论文",
                "result": {"papers_count": count}
            }
        else:
            running_tasks[task_id] = {
                "status": "completed",
                "progress": 100,
                "message": f"爬取了 {len(papers)} 篇论文",
                "result": {"papers_count": len(papers)}
            }

    except Exception as e:
        running_tasks[task_id] = {
            "status": "failed",
            "progress": 0,
            "message": f"爬取失败: {str(e)}",
            "error": str(e)
        }


async def do_analyze_task(task_id: str, paper_id: str):
    """执行分析任务 - 使用缓存的全文分析（不下载PDF）"""
    running_tasks[task_id] = {"status": "running", "progress": 0, "message": "正在分析..."}

    try:
        storage = get_storage()
        paper_data = storage.get_paper(paper_id) if storage else None

        if not paper_data:
            running_tasks[task_id] = {
                "status": "failed",
                "message": f"论文 {paper_id} 不存在"
            }
            return

        # 检查缓存状态
        has_cached_fulltext = bool(paper_data.full_text)
        has_local_pdf = paper_data.pdf_downloaded and paper_data.pdf_local_path

        if has_cached_fulltext:
            running_tasks[task_id]["message"] = "使用全文分析中..."
        elif has_local_pdf:
            running_tasks[task_id]["message"] = "分析本地PDF..."
        else:
            running_tasks[task_id]["message"] = "摘要分析中（无全文缓存）..."

        # 创建Paper对象
        from src.main import get_system
        from src.models.paper import Paper

        source_id = paper_data.id.split(":", 1)[1] if ":" in paper_data.id else paper_data.id

        paper = Paper(
            id=paper_data.id,
            title=paper_data.title,
            authors=paper_data.authors,
            abstract=paper_data.abstract,
            source=paper_data.source,
            source_id=source_id,
            url=paper_data.url,
            pdf_url=paper_data.pdf_url or None,
        )

        system = get_system()
        running_tasks[task_id]["progress"] = 10

        # 使用 system.analyze_paper - 只使用缓存，不下载PDF
        result = await system.analyze_paper(paper, depth="standard")

        score = result.get("critic", {}).get("confidence", 0.5) * 10
        recommendation = "must_read" if score >= 8 else "recommended" if score >= 6 else "optional"

        running_tasks[task_id] = {
            "status": "completed",
            "progress": 100,
            "message": f"分析完成 (评分: {score:.1f})",
            "result": {
                "score": score,
                "recommendation": recommendation,
                "used_fulltext": result.get("has_full_text", False)
            }
        }

    except Exception as e:
        import traceback
        error_trace = traceback.format_exc()
        running_tasks[task_id] = {
            "status": "failed",
            "message": f"分析失败: {str(e)}",
            "error": str(e),
            "trace": error_trace
        }


async def do_generate_report(task_id: str, report_type: str = "daily"):
    """生成报告任务"""
    running_tasks[task_id] = {"status": "running", "progress": 0, "message": "正在生成报告..."}

    try:
        storage = get_storage()
        papers_data = storage.get_papers(limit=30) if storage else []

        if not papers_data:
            running_tasks[task_id] = {
                "status": "failed",
                "message": "没有可用的论文数据"
            }
            return

        from src.main import get_system
        from src.models.paper import Paper

        # 转换为Paper对象
        papers = []
        for pd in papers_data:
            source_id = pd.id.split(":", 1)[1] if ":" in pd.id else pd.id
            papers.append(Paper(
                id=pd.id,
                title=pd.title,
                authors=pd.authors,
                abstract=pd.abstract,
                source=pd.source,
                source_id=source_id,
                url=pd.url,
                pdf_url=pd.pdf_url or None,
            ))

        system = get_system()

        running_tasks[task_id]["message"] = "Reporter 正在生成报告..."
        running_tasks[task_id]["progress"] = 50

        if report_type == "daily":
            report = await system.reporter.generate_digest(papers)
        else:
            report = await system.reporter.generate_report(papers, report_type)

        # 保存报告
        if storage:
            from src.services.storage import StoredReport
            stored_report = StoredReport(
                id=f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
                title=report.get("title", f"{report_type}报告 - {datetime.now().strftime('%Y-%m-%d')}"),
                report_type=report_type,
                content=report.get("content", ""),
                paper_count=len(papers),
                paper_ids=[p.id for p in papers],
                status="published",
            )
            storage.add_report(stored_report)

        running_tasks[task_id] = {
            "status": "completed",
            "progress": 100,
            "message": "报告生成完成",
            "result": {"report_type": report_type, "paper_count": len(papers)}
        }

    except Exception as e:
        running_tasks[task_id] = {
            "status": "failed",
            "message": f"生成失败: {str(e)}",
            "error": str(e)
        }


# ==================== 页面路由 ====================

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    """首页仪表盘"""
    stats = get_real_stats()
    papers = get_real_papers(limit=5)
    reports = get_real_reports()[:3]
    agents = get_agents_status()

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "page": "dashboard",
        "stats": stats,
        "papers": papers,
        "reports": reports,
        "agents": agents,
    })


@app.get("/papers", response_class=HTMLResponse)
async def papers_list(
    request: Request,
    page: int = Query(1, ge=1),
    filter: str = Query("all"),
    search: str = Query(""),
):
    """论文列表页"""
    papers = get_real_papers(limit=20, filter_type=filter)

    # 搜索过滤
    if search:
        search_lower = search.lower()
        papers = [p for p in papers if search_lower in p.get("title", "").lower()]

    return templates.TemplateResponse("papers.html", {
        "request": request,
        "page": "papers",
        "papers": papers,
        "current_page": page,
        "filter": filter,
        "search": search,
    })


@app.get("/papers/{paper_id}", response_class=HTMLResponse)
async def paper_detail(request: Request, paper_id: str):
    """论文详情页"""
    paper = get_real_paper(paper_id)

    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    # 获取原始分析结果
    raw_analysis = paper.get("analysis") or {}

    # 转换为模板期望的格式
    analysis = {
        "summary": raw_analysis.get("reader", {}).get("summary", "该论文尚未分析，请点击下方按钮开始分析。"),
        "key_innovations": [],  # 可从 analyst 提取
        "methodology": raw_analysis.get("analyst", {}).get("analysis", ""),
        "experiments": {
            "datasets": [],
            "baselines": [],
            "results": ""
        },
        "critic_review": {
            "strengths": [],
            "weaknesses": [],
            "score": raw_analysis.get("critic", {}).get("confidence", 0) * 10,
            "review": raw_analysis.get("critic", {}).get("review", "")
        },
        "has_full_text": raw_analysis.get("has_full_text", False),
    }

    return templates.TemplateResponse("paper_detail.html", {
        "request": request,
        "page": "papers",
        "paper": paper,
        "analysis": analysis,
    })


@app.get("/reports", response_class=HTMLResponse)
async def reports_list(request: Request):
    """报告列表页"""
    reports = get_real_reports()

    return templates.TemplateResponse("reports.html", {
        "request": request,
        "page": "reports",
        "reports": reports,
    })


@app.get("/agents", response_class=HTMLResponse)
async def agents_status(request: Request):
    """Agent状态页"""
    agents = get_agents_status()

    return templates.TemplateResponse("agents.html", {
        "request": request,
        "page": "agents",
        "agents": agents,
    })


@app.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request):
    """设置页"""
    return templates.TemplateResponse("settings.html", {
        "request": request,
        "page": "settings",
    })


# ==================== API路由 ====================

@app.get("/api/stats")
async def api_stats():
    """获取统计数据API"""
    return get_real_stats()


@app.get("/api/papers")
async def api_papers(limit: int = 20, offset: int = 0, filter: str = "all"):
    """获取论文列表API"""
    papers = get_real_papers(limit=limit, filter_type=filter)
    storage = get_storage()
    total = storage.get_paper_count() if storage else len(papers)
    return {"papers": papers, "total": total}


@app.post("/api/crawl")
async def api_start_crawl(background_tasks: BackgroundTasks, source: str = "all", max_results: int = 20):
    """触发爬取API"""
    task_id = str(uuid.uuid4())[:8]
    background_tasks.add_task(do_crawl_task, task_id, source, max_results)
    return {"status": "started", "task_id": task_id, "message": "开始爬取论文..."}


@app.post("/api/analyze/{paper_id}")
async def api_analyze_paper(paper_id: str):
    """触发论文分析API"""
    import asyncio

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


@app.post("/api/report/generate")
async def api_generate_report(background_tasks: BackgroundTasks, report_type: str = "daily"):
    """生成报告API"""
    task_id = str(uuid.uuid4())[:8]
    background_tasks.add_task(do_generate_report, task_id, report_type)
    return {"status": "started", "task_id": task_id, "type": report_type, "message": "开始生成报告..."}


@app.get("/api/task/{task_id}")
async def api_task_status(task_id: str):
    """获取任务状态"""
    if task_id in running_tasks:
        return running_tasks[task_id]
    return {"status": "not_found", "message": "任务不存在"}


# ==================== 调度器API ====================

@app.get("/api/scheduler/status")
async def api_scheduler_status():
    """获取调度器状态"""
    try:
        from src.services.scheduler import get_scheduler
        scheduler = get_scheduler()
        return scheduler.get_status()
    except Exception as e:
        return {"running": False, "error": str(e)}


@app.get("/api/scheduler/tasks")
async def api_scheduler_tasks():
    """获取所有定时任务"""
    try:
        from src.services.scheduler import get_scheduler
        scheduler = get_scheduler()
        return {"tasks": [task.model_dump() for task in scheduler.list_tasks()]}
    except Exception as e:
        return {"tasks": [], "error": str(e)}


@app.post("/api/scheduler/tasks/{task_id}/run")
async def api_run_task(task_id: str):
    """立即执行指定任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    result = await scheduler.execute_task(task_id)
    return {"task_id": task_id, "result": result}


@app.post("/api/scheduler/tasks/{task_id}/enable")
async def api_enable_task(task_id: str):
    """启用任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    success = scheduler.enable_task(task_id)
    return {"task_id": task_id, "enabled": success}


@app.post("/api/scheduler/tasks/{task_id}/disable")
async def api_disable_task(task_id: str):
    """禁用任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    success = scheduler.disable_task(task_id)
    return {"task_id": task_id, "disabled": success}


@app.get("/api/scheduler/logs")
async def api_scheduler_logs(task_id: Optional[str] = None, limit: int = 50):
    """获取执行日志"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    logs = scheduler.get_execution_logs(task_id, limit)
    return {"logs": [log.model_dump() for log in logs]}


# ==================== 启动入口 ====================

def run_server(host: str = "127.0.0.1", port: int = 8080):
    """运行Web服务器"""
    import uvicorn
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run_server()
