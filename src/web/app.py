"""FastAPI Web Application - PaperAgent Dashboard"""
import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request, Query, HTTPException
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


# ==================== 模拟数据（后续替换为真实数据） ====================

def get_mock_stats() -> dict:
    """获取统计数据"""
    return {
        "total_papers": 1247,
        "today_papers": 42,
        "analyzed_papers": 856,
        "reports_generated": 23,
        "trending_topics": [
            {"name": "LLM Agents", "count": 156, "trend": "+23%"},
            {"name": "Multimodal", "count": 134, "trend": "+18%"},
            {"name": "RAG", "count": 98, "trend": "+45%"},
            {"name": "Diffusion Models", "count": 87, "trend": "+12%"},
            {"name": "Code Generation", "count": 76, "trend": "+31%"},
        ],
    }


def get_mock_papers(limit: int = 20, filter_type: str = "all") -> list:
    """获取论文列表"""
    papers = [
        {
            "id": "2312.00001",
            "title": "GPT-5: Scaling Language Models to New Heights",
            "authors": ["OpenAI Research Team"],
            "source": "arXiv",
            "published_date": "2024-12-20",
            "abstract": "We present GPT-5, a large language model that achieves state-of-the-art performance across a wide range of NLP benchmarks...",
            "score": 9.2,
            "recommendation": "must_read",
            "topics": ["LLM", "Scaling"],
            "has_code": True,
            "citation_count": 0,
        },
        {
            "id": "2312.00002",
            "title": "Efficient Multimodal Learning with Sparse Attention",
            "authors": ["Zhang Wei", "Li Ming", "Wang Fei"],
            "source": "arXiv",
            "published_date": "2024-12-19",
            "abstract": "We propose a novel sparse attention mechanism that significantly reduces computational cost in multimodal transformers...",
            "score": 8.5,
            "recommendation": "recommended",
            "topics": ["Multimodal", "Attention"],
            "has_code": True,
            "citation_count": 12,
        },
        {
            "id": "2312.00003",
            "title": "RAG 2.0: Retrieval-Augmented Generation with Knowledge Graphs",
            "authors": ["Chen Yu", "Liu Xiaoming"],
            "source": "Semantic Scholar",
            "published_date": "2024-12-18",
            "abstract": "We enhance RAG systems by incorporating knowledge graph reasoning, achieving better factual accuracy...",
            "score": 8.8,
            "recommendation": "must_read",
            "topics": ["RAG", "Knowledge Graph"],
            "has_code": False,
            "citation_count": 5,
        },
        {
            "id": "2312.00004",
            "title": "Diffusion Transformers for Video Generation",
            "authors": ["Google DeepMind"],
            "source": "Papers With Code",
            "published_date": "2024-12-17",
            "abstract": "We introduce DiT-Video, a diffusion transformer architecture specifically designed for high-quality video generation...",
            "score": 9.0,
            "recommendation": "must_read",
            "topics": ["Diffusion", "Video"],
            "has_code": True,
            "citation_count": 28,
        },
        {
            "id": "2312.00005",
            "title": "CodeLlama-70B: A Foundation Model for Code",
            "authors": ["Meta AI"],
            "source": "HuggingFace",
            "published_date": "2024-12-16",
            "abstract": "We release CodeLlama-70B, a 70 billion parameter model fine-tuned for code generation and understanding...",
            "score": 8.7,
            "recommendation": "recommended",
            "topics": ["Code Generation", "LLM"],
            "has_code": True,
            "citation_count": 45,
        },
        {
            "id": "2312.00006",
            "title": "Constitutional AI: Training Helpful and Harmless Assistants",
            "authors": ["Anthropic"],
            "source": "arXiv",
            "published_date": "2024-12-15",
            "abstract": "We propose a method for training AI systems that are both helpful and avoid harmful outputs using constitutional principles...",
            "score": 8.9,
            "recommendation": "must_read",
            "topics": ["AI Safety", "RLHF"],
            "has_code": False,
            "citation_count": 89,
        },
        {
            "id": "2312.00007",
            "title": "Mixture of Experts at Scale: Lessons Learned",
            "authors": ["Nvidia Research"],
            "source": "arXiv",
            "published_date": "2024-12-14",
            "abstract": "We share practical insights from training and deploying large-scale mixture of experts models...",
            "score": 7.8,
            "recommendation": "recommended",
            "topics": ["MoE", "Scaling"],
            "has_code": True,
            "citation_count": 23,
        },
        {
            "id": "2312.00008",
            "title": "Self-Play Fine-Tuning for Language Models",
            "authors": ["UC Berkeley", "Stanford"],
            "source": "arXiv",
            "published_date": "2024-12-13",
            "abstract": "We introduce SPIN, a self-play mechanism that improves language model performance without additional human annotation...",
            "score": 8.3,
            "recommendation": "recommended",
            "topics": ["Fine-tuning", "Self-play"],
            "has_code": True,
            "citation_count": 17,
        },
    ]
    return papers[:limit]


def get_mock_reports() -> list:
    """获取报告列表"""
    return [
        {
            "id": "report_001",
            "title": "AI论文日报 - 2024年12月20日",
            "type": "daily",
            "created_at": "2024-12-20 08:00",
            "paper_count": 42,
            "status": "published",
        },
        {
            "id": "report_002",
            "title": "AI论文日报 - 2024年12月19日",
            "type": "daily",
            "created_at": "2024-12-19 08:00",
            "paper_count": 38,
            "status": "published",
        },
        {
            "id": "report_003",
            "title": "LLM Agent专题报告",
            "type": "topic",
            "created_at": "2024-12-18 14:30",
            "paper_count": 15,
            "status": "published",
        },
        {
            "id": "report_004",
            "title": "2024年12月第三周周报",
            "type": "weekly",
            "created_at": "2024-12-15 10:00",
            "paper_count": 156,
            "status": "published",
        },
    ]


def get_mock_agents_status() -> list:
    """获取Agent状态"""
    return [
        {"name": "Coordinator", "role": "coordinator", "status": "idle", "tasks_completed": 234},
        {"name": "ArXiv Crawler", "role": "scout", "status": "working", "tasks_completed": 1205},
        {"name": "Reader", "role": "reader", "status": "idle", "tasks_completed": 856},
        {"name": "Analyst", "role": "analyst", "status": "idle", "tasks_completed": 742},
        {"name": "Critic", "role": "critic", "status": "idle", "tasks_completed": 521},
        {"name": "Evaluator", "role": "evaluator", "status": "idle", "tasks_completed": 698},
        {"name": "Reporter", "role": "writer", "status": "idle", "tasks_completed": 89},
        {"name": "Publisher", "role": "publisher", "status": "idle", "tasks_completed": 67},
    ]


# ==================== 页面路由 ====================

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    """首页仪表盘"""
    stats = get_mock_stats()
    papers = get_mock_papers(limit=5)
    reports = get_mock_reports()[:3]
    agents = get_mock_agents_status()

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
    papers = get_mock_papers(limit=20)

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
    papers = get_mock_papers()
    paper = next((p for p in papers if p["id"] == paper_id), None)

    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    # 模拟分析结果
    analysis = {
        "summary": "这篇论文提出了一种创新的方法...",
        "key_innovations": [
            "提出了全新的注意力机制",
            "实现了更高效的计算方式",
            "在多个基准测试中取得SOTA",
        ],
        "methodology": "采用Transformer架构，结合稀疏注意力...",
        "experiments": {
            "datasets": ["ImageNet", "COCO", "WebVid"],
            "baselines": ["ViT", "CLIP", "BLIP-2"],
            "results": "在所有测试集上均超过baseline 5-10%",
        },
        "critic_review": {
            "strengths": ["创新性强", "实验充分", "代码开源"],
            "weaknesses": ["计算资源需求大", "部分细节描述不足"],
            "score": 8.5,
        },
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
    reports = get_mock_reports()

    return templates.TemplateResponse("reports.html", {
        "request": request,
        "page": "reports",
        "reports": reports,
    })


@app.get("/agents", response_class=HTMLResponse)
async def agents_status(request: Request):
    """Agent状态页"""
    agents = get_mock_agents_status()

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
    return get_mock_stats()


@app.get("/api/papers")
async def api_papers(limit: int = 20, offset: int = 0):
    """获取论文列表API"""
    papers = get_mock_papers(limit=limit)
    return {"papers": papers, "total": len(papers)}


@app.post("/api/crawl")
async def api_start_crawl():
    """触发爬取API"""
    return {"status": "started", "message": "开始爬取论文..."}


@app.post("/api/analyze/{paper_id}")
async def api_analyze_paper(paper_id: str):
    """触发论文分析API"""
    return {"status": "started", "paper_id": paper_id, "message": "开始分析论文..."}


@app.post("/api/report/generate")
async def api_generate_report(report_type: str = "daily"):
    """生成报告API"""
    return {"status": "started", "type": report_type, "message": "开始生成报告..."}


# ==================== 调度器API ====================

@app.get("/api/scheduler/status")
async def api_scheduler_status():
    """获取调度器状态"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    return scheduler.get_status()


@app.get("/api/scheduler/tasks")
async def api_scheduler_tasks():
    """获取所有定时任务"""
    from src.services.scheduler import get_scheduler
    scheduler = get_scheduler()
    return {"tasks": [task.model_dump() for task in scheduler.list_tasks()]}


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

def run_server(host: str = "127.0.0.1", port: int = 8000):
    """运行Web服务器"""
    import uvicorn
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run_server()
