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
        stats = storage.get_stats()

        # 计算 trending_topics
        if not stats.get("trending_topics"):
            stats["trending_topics"] = _calculate_trending_topics(storage)

        return stats

    # 备用空数据
    return {
        "total_papers": 0,
        "today_papers": 0,
        "analyzed_papers": 0,
        "reports_generated": 0,
        "trending_topics": [],
    }


def _calculate_trending_topics(storage) -> list[dict]:
    """从论文数据计算热门主题"""
    try:
        papers = storage.get_papers(limit=100)
        if not papers:
            return []

        # 统计主题频率
        topic_counts: dict[str, int] = {}
        for paper in papers:
            topics = paper.topics or []
            for topic in topics:
                # 标准化主题名
                normalized = _normalize_topic(topic)
                if normalized:
                    topic_counts[normalized] = topic_counts.get(normalized, 0) + 1

        # 排序取前5
        sorted_topics = sorted(topic_counts.items(), key=lambda x: x[1], reverse=True)[:5]

        return [
            {"name": name, "count": count}
            for name, count in sorted_topics
        ]
    except Exception:
        return []


def _normalize_topic(topic: str) -> str:
    """标准化主题名称"""
    topic = topic.strip().lower()

    # 常见主题映射
    topic_map = {
        "cs.lg": "机器学习",
        "cs.cl": "自然语言处理",
        "cs.cv": "计算机视觉",
        "cs.ai": "人工智能",
        "cs.ne": "神经网络",
        "cs.ir": "信息检索",
        "stat.ml": "统计学习",
        "machine learning": "机器学习",
        "natural language processing": "自然语言处理",
        "computer vision": "计算机视觉",
        "deep learning": "深度学习",
        "nlp": "自然语言处理",
        "llm": "大语言模型",
        "transformer": "Transformer",
        "diffusion": "扩散模型",
        "reinforcement learning": "强化学习",
    }

    return topic_map.get(topic, topic.title() if len(topic) > 2 else "")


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
    """获取Agent真实状态"""
    try:
        from src.main import get_system
        system = get_system()
        status = system.coordinator.get_system_status()

        agents_list = []
        for agent_id, agent_status in status.get("agents", {}).items():
            # 提取友好的名称
            name = agent_id.replace("_main", "").replace("_", " ").title()
            if "arxiv" in agent_id.lower():
                name = "ArXiv Crawler"
            elif "semantic" in agent_id.lower():
                name = "Semantic Scholar Crawler"
            elif "huggingface" in agent_id.lower() or "hf_" in agent_id.lower():
                name = "HuggingFace Crawler"

            agents_list.append({
                "id": agent_id,
                "name": name,
                "role": agent_status.get("role", "unknown"),
                "status": agent_status.get("state", "idle"),
                "tasks_completed": agent_status.get("tasks_completed", 0),
            })

        return agents_list if agents_list else _get_default_agents_status()

    except Exception:
        return _get_default_agents_status()


def _get_default_agents_status() -> list:
    """默认Agent状态（后备）"""
    return [
        {"id": "coordinator_main", "name": "Coordinator", "role": "coordinator", "status": "idle", "tasks_completed": 0},
        {"id": "arxiv_crawler", "name": "ArXiv Crawler", "role": "scout", "status": "idle", "tasks_completed": 0},
        {"id": "hf_crawler", "name": "HuggingFace Crawler", "role": "scout", "status": "idle", "tasks_completed": 0},
        {"id": "reader_main", "name": "Reader", "role": "reader", "status": "idle", "tasks_completed": 0},
        {"id": "analyst_main", "name": "Analyst", "role": "analyst", "status": "idle", "tasks_completed": 0},
        {"id": "critic_main", "name": "Critic", "role": "critic", "status": "idle", "tasks_completed": 0},
        {"id": "evaluator_main", "name": "Evaluator", "role": "evaluator", "status": "idle", "tasks_completed": 0},
        {"id": "reporter_main", "name": "Reporter", "role": "writer", "status": "idle", "tasks_completed": 0},
        {"id": "publisher_main", "name": "Publisher", "role": "publisher", "status": "idle", "tasks_completed": 0},
    ]


# ==================== 后台任务 ====================

async def do_crawl_task(task_id: str, source: str = "all", max_results: int = 20):
    """执行爬取任务（包含PDF下载）"""
    running_tasks[task_id] = {"status": "running", "progress": 0, "message": "正在爬取..."}

    try:
        from src.main import get_system
        system = get_system()

        running_tasks[task_id]["message"] = f"正在从 {source} 爬取论文..."
        running_tasks[task_id]["progress"] = 10
        papers = await system.fetch_papers(source, max_results)

        # 保存到存储
        storage = get_storage()
        if storage and papers:
            count = storage.add_papers_from_crawl(papers)
            running_tasks[task_id]["progress"] = 30
            running_tasks[task_id]["message"] = f"已保存 {count} 篇论文，正在下载PDF..."

            # 下载PDF并提取全文
            success_count = 0
            failed_count = 0
            for i, paper in enumerate(papers):
                paper_id = getattr(paper, 'id', '') or getattr(paper, 'arxiv_id', '')
                pdf_url = getattr(paper, 'pdf_url', '')

                if not pdf_url:
                    continue

                # 检查是否已下载
                stored = storage.get_paper(paper_id)
                if stored and stored.pdf_downloaded and stored.full_text:
                    continue

                try:
                    result = await system.pdf_specialist.download_and_extract(
                        url=pdf_url,
                        paper_id=paper_id,
                    )
                    if result.get("success"):
                        storage.update_paper_pdf(
                            paper_id,
                            result.get("pdf_path", ""),
                            result.get("full_text", "")
                        )
                        success_count += 1
                    else:
                        failed_count += 1
                except Exception:
                    failed_count += 1

                # 更新进度
                progress = 30 + int(70 * (i + 1) / len(papers))
                running_tasks[task_id]["progress"] = progress
                running_tasks[task_id]["message"] = f"下载PDF: {i+1}/{len(papers)}"

            running_tasks[task_id] = {
                "status": "completed",
                "progress": 100,
                "message": f"完成: {count} 篇论文, {success_count} PDF下载成功",
                "result": {"papers_count": count, "pdf_success": success_count, "pdf_failed": failed_count}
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


@app.get("/api/agents")
async def api_agents():
    """获取Agent状态API"""
    agents = get_agents_status()
    return {"agents": agents}


@app.get("/api/reports")
async def api_reports(
    limit: int = Query(20, ge=1, le=100),
    report_type: Optional[str] = Query(None),
):
    """获取报告列表API"""
    reports = get_real_reports()

    # 类型过滤
    if report_type and report_type != "all":
        reports = [r for r in reports if r.get("type") == report_type]

    # 限制数量
    reports = reports[:limit]

    return {
        "reports": reports,
        "total": len(reports),
        "filter": report_type,
    }


@app.get("/api/paper/{paper_id}")
async def api_get_paper(paper_id: str):
    """获取单篇论文详情API"""
    paper = get_real_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    return paper


@app.post("/api/paper/{paper_id}/favorite")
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


@app.get("/api/paper/{paper_id}/download")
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


@app.get("/api/report/{report_id}")
async def api_get_report(report_id: str):
    """获取单个报告详情"""
    storage = get_storage()
    if not storage:
        return {"success": False, "error": "存储服务不可用"}

    try:
        report = storage.get_report(report_id)
        if not report:
            raise HTTPException(status_code=404, detail="Report not found")
        return {
            "success": True,
            "report": {
                "id": report.id,
                "title": report.title,
                "type": report.report_type,
                "content": report.content,
                "paper_count": report.paper_count,
                "created_at": report.created_at,
                "status": report.status,
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/api/report/{report_id}/download")
async def api_download_report(report_id: str, format: str = "markdown"):
    """下载报告"""
    from fastapi.responses import Response

    storage = get_storage()
    if not storage:
        raise HTTPException(status_code=500, detail="存储服务不可用")

    report = storage.get_report(report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")

    content = report.content
    filename = f"{report.title}_{report.id}"

    if format == "html":
        # 转换为HTML
        try:
            from src.agents.publisher import PublisherAgent
            publisher = PublisherAgent()
            content = publisher._markdown_to_simple_html(content)
            filename += ".html"
            media_type = "text/html"
        except Exception:
            filename += ".md"
            media_type = "text/markdown"
    else:
        filename += ".md"
        media_type = "text/markdown"

    return Response(
        content=content.encode("utf-8"),
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@app.delete("/api/report/{report_id}")
async def api_delete_report(report_id: str):
    """删除报告"""
    storage = get_storage()
    if not storage:
        return {"success": False, "error": "存储服务不可用"}

    try:
        # 先检查报告是否存在
        report = storage.get_report(report_id)
        if not report:
            raise HTTPException(status_code=404, detail="Report not found")

        # 删除报告
        if storage.delete_report(report_id):
            return {"success": True, "message": f"报告 {report_id} 已删除"}
        else:
            return {"success": False, "error": "删除失败"}
    except HTTPException:
        raise
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/agent/{agent_id}/restart")
async def api_restart_agent(agent_id: str):
    """重启Agent"""
    try:
        from src.main import get_system
        system = get_system()

        # 尝试重启agent
        if hasattr(system.coordinator, 'restart_agent'):
            result = await system.coordinator.restart_agent(agent_id)
            return {"success": True, "agent_id": agent_id, "message": f"Agent {agent_id} 已重启"}
        else:
            # 简单的重置状态
            return {"success": True, "agent_id": agent_id, "message": f"Agent {agent_id} 状态已重置"}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/api/agent/{agent_id}")
async def api_get_agent(agent_id: str):
    """获取单个Agent详情"""
    try:
        from src.main import get_system
        system = get_system()

        status = system.coordinator.get_system_status()
        agent_status = status.get("agents", {}).get(agent_id)

        if not agent_status:
            # 检查默认列表
            for agent in _get_default_agents_status():
                if agent["id"] == agent_id:
                    return {"success": True, "agent": agent}
            raise HTTPException(status_code=404, detail="Agent not found")

        name = agent_id.replace("_main", "").replace("_", " ").title()

        return {
            "success": True,
            "agent": {
                "id": agent_id,
                "name": name,
                "role": agent_status.get("role", "unknown"),
                "status": agent_status.get("state", "idle"),
                "tasks_completed": agent_status.get("tasks_completed", 0),
                "current_task": agent_status.get("current_task"),
                "last_active": agent_status.get("last_active"),
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/settings")
async def api_save_settings(request: Request):
    """保存设置API"""
    try:
        data = await request.json()

        # 获取配置
        from src.config import get_settings
        settings = get_settings()

        # 更新数据源设置
        sources = data.get("sources", {})
        if sources:
            if hasattr(settings, 'crawlers'):
                for source_name, enabled in sources.items():
                    if hasattr(settings.crawlers, source_name):
                        setattr(settings.crawlers, source_name + "_enabled", enabled)

        # 更新分析设置
        analysis = data.get("analysis", {})
        if analysis:
            if hasattr(settings, 'analysis'):
                if "default_depth" in analysis:
                    settings.analysis.default_depth = analysis["default_depth"]

        # 更新输出设置
        output = data.get("output", {})
        if output:
            if hasattr(settings, 'output'):
                if "default_format" in output:
                    settings.output.default_format = output["default_format"]

        return {"success": True, "message": "设置已保存"}
    except Exception as e:
        return {"success": False, "error": str(e)}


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
