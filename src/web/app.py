"""FastAPI Web Application - PaperAgent Dashboard"""

from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware

# Phase 2: 拆分模块
from src.web.routes import health as health_routes
from src.web.routes import agents as agents_routes
from src.web.routes import settings as settings_routes
from src.web.routes import scheduler as scheduler_routes
from src.web.routes import observability as observability_routes
from src.web.routes import lectures as lectures_routes
from src.web.routes import tools as tools_routes
from src.web.routes import knowledge_base as knowledge_base_routes
from src.web.routes import skills as skills_routes
from src.web.routes import llm as llm_routes
from src.web.routes import llm_providers as llm_providers_routes
from src.web.routes import rendering as rendering_routes
from src.web.routes import assistants as assistants_routes
from src.web.routes import prompt_templates as prompt_templates_routes
from src.web.routes import memory as memory_routes
from src.web.routes import subscriptions as subscriptions_routes
from src.web.routes import research as research_routes
from src.web.routes import pipeline as pipeline_routes
from src.web.routes import preferences as preferences_routes
from src.web.routes import agent_profiles as agent_profiles_routes
from src.web import mcp_routes

# 创建FastAPI应用
app = FastAPI(
    title="PaperAgent",
    description="AI论文追踪与分析系统",
    version="1.0.0",
)

# CORS 中间件（开发环境）
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",  # Vite dev server
        "http://127.0.0.1:3000",
        "http://localhost:5000",  # PDF Chat frontend
        "http://127.0.0.1:5000",
        "http://localhost:8000",  # Backend default
        "http://127.0.0.1:8000",
        "http://localhost:8080",
        "http://127.0.0.1:8080",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 任务状态追踪 (lectures.py still uses this)
running_tasks: dict[str, dict] = {}

# Phase 2: 注册拆分的路由模块
app.include_router(health_routes.router)
app.include_router(agents_routes.router)
app.include_router(settings_routes.router)
app.include_router(scheduler_routes.router)
app.include_router(observability_routes.router)
app.include_router(lectures_routes.router)
app.include_router(tools_routes.router)
app.include_router(knowledge_base_routes.router)
app.include_router(skills_routes.router)
app.include_router(llm_routes.router)
app.include_router(llm_providers_routes.router)
app.include_router(mcp_routes.router)
app.include_router(rendering_routes.router)
app.include_router(assistants_routes.router)
app.include_router(assistants_routes.topics_router)
app.include_router(prompt_templates_routes.router)
app.include_router(memory_routes.router)
app.include_router(subscriptions_routes.router)
app.include_router(subscriptions_routes.papers_router)
app.include_router(research_routes.router)
app.include_router(pipeline_routes.router)
app.include_router(preferences_routes.router)
app.include_router(agent_profiles_routes.router)


# ==================== MCP 生命周期 ====================

@app.on_event("startup")
async def startup_mcp_manager():
    """应用启动时初始化 MCP 管理器"""
    try:
        from src.services.mcp.manager import initialize_mcp_manager
        await initialize_mcp_manager()
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"Failed to initialize MCP manager: {e}")


@app.on_event("startup")
async def startup_scheduler():
    """应用启动时自动启动调度器（加载已保存的定时任务）"""
    try:
        from src.services.scheduler import get_scheduler
        scheduler = get_scheduler()
        if not scheduler.is_running:
            scheduler.start()
            import logging
            logging.getLogger(__name__).info("Scheduler auto-started on app startup")
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"Failed to auto-start scheduler: {e}")


@app.on_event("shutdown")
async def shutdown_mcp_manager():
    """应用关闭时关闭 MCP 管理器"""
    import asyncio
    try:
        from src.services.mcp.manager import shutdown_mcp_manager
        await asyncio.wait_for(shutdown_mcp_manager(), timeout=5.0)
    except asyncio.TimeoutError:
        import logging
        logging.getLogger(__name__).warning("MCP manager shutdown timed out")
    except (asyncio.CancelledError, RuntimeError) as e:
        import logging
        logging.getLogger(__name__).debug(f"MCP shutdown cancelled (expected): {e}")
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"Failed to shutdown MCP manager: {e}")


@app.on_event("shutdown")
async def shutdown_scheduler():
    """应用关闭时停止调度器"""
    try:
        from src.services.scheduler import get_scheduler
        scheduler = get_scheduler()
        if scheduler.is_running:
            scheduler.stop()
    except Exception:
        pass


# ==================== PDF Chat 路由 ====================

from src.web.pdf_chat_routes import router as pdf_chat_router
app.include_router(pdf_chat_router, prefix="/api/pdf-chat", tags=["PDF Chat"])


def _mount_frontend(app: FastAPI) -> None:
    from pathlib import Path
    import logging

    logger = logging.getLogger(__name__)
    dist_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    index_file = dist_dir / "index.html"

    if not index_file.exists():
        logger.info("frontend/dist not found; skipping static frontend mount (dev mode)")
        return

    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    # 静态资源（js/css/字体等都在 assets 下，带 hash 可长缓存）
    assets_dir = dist_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    async def index():
        return FileResponse(str(index_file))

    # Only serve Vue entry points. A catch-all GET route changes unknown
    # API requests from 404 to 405 and masks missing static resources.
    for route in (
        "/", "/papers", "/papers/{paper_id}", "/pdf-reader", "/pdf-reader/{session_id}",
        "/assistants", "/agents", "/mcp", "/skills", "/knowledge", "/settings",
        "/test-rendering", "/library", "/pipeline", "/scheduler", "/analysis/{paper_id}",
    ):
        app.add_api_route(route, index, methods=["GET"], include_in_schema=False)

    worker = dist_dir / "pdf.worker.min.mjs"
    if worker.is_file():
        @app.get("/pdf.worker.min.mjs", include_in_schema=False)
        async def pdf_worker():
            return FileResponse(str(worker), media_type="text/javascript")

    logger.info(f"Serving frontend from {dist_dir}")


_mount_frontend(app)


# ==================== 启动入口 ====================

def run_server(host: str = "127.0.0.1", port: int = 8100):
    """运行Web服务器"""
    import uvicorn
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run_server()
