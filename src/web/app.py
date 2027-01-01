"""FastAPI Web Application - PaperAgent Dashboard"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from src import __version__

# Phase 2: 拆分模块
from src.web.routes import health as health_routes
from src.web.routes import scheduler as scheduler_routes
from src.web.routes import lectures as lectures_routes
from src.web.routes import tools as tools_routes
from src.web.routes import knowledge_base as knowledge_base_routes
from src.web.routes import skills as skills_routes
from src.web.routes import llm as llm_routes
from src.web.routes import llm_providers as llm_providers_routes
from src.web.routes import rendering as rendering_routes
from src.web.routes import assistants as assistants_routes
from src.web.routes import assistant_chat as assistant_chat_routes
from src.web.routes import prompt_templates as prompt_templates_routes
from src.web.routes import memory as memory_routes
from src.web.routes import subscriptions as subscriptions_routes
from src.web.routes import analysis as analysis_routes
from src.web.routes import preferences as preferences_routes
from src.web.routes import research as research_routes
from src.web.routes import agent_profiles as agent_profiles_routes
from src.web.routes import web_search as web_search_routes
from src.web.routes import document_library as document_library_routes
from src.web import mcp_routes

# 创建FastAPI应用
app = FastAPI(
    title="PaperAgent",
    description="AI论文追踪与分析系统",
    version=__version__,
)

# CORS 中间件（开发环境：vite dev server 跨源访问；
# 生产/客户端模式下前端由本服务同源托管，不依赖 CORS）
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5000",  # Vite dev server
        "http://127.0.0.1:5000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# startup 后台初始化任务的强引用（防止被 GC 提前回收）
_startup_tasks: set = set()

# Phase 2: 注册拆分的路由模块
app.include_router(health_routes.router)
app.include_router(scheduler_routes.router)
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
app.include_router(assistant_chat_routes.router)
app.include_router(prompt_templates_routes.router)
app.include_router(memory_routes.router)
app.include_router(subscriptions_routes.router)
app.include_router(subscriptions_routes.papers_router)
app.include_router(analysis_routes.router)
app.include_router(preferences_routes.router)
app.include_router(research_routes.router)
app.include_router(agent_profiles_routes.router)
app.include_router(web_search_routes.router)
app.include_router(document_library_routes.router)


# ==================== MCP 生命周期 ====================

@app.on_event("startup")
async def startup_background_init():
    """启动时后台初始化 MCP 管理器与调度器（不阻塞接受请求）

    MCP auto_start 会拉起 npx/uvx 子进程（可达数十秒），
    调度器初始化会触发数据库访问；都放到后台任务，
    使 uvicorn 立即可响应请求。就绪状态可通过
    /api/mcp/servers 与 /api/scheduler/status 查询。
    """
    import asyncio
    import logging

    logger = logging.getLogger(__name__)

    async def _init_mcp():
        try:
            from src.services.mcp.manager import initialize_mcp_manager
            await initialize_mcp_manager()
        except Exception as e:
            logger.warning(f"Failed to initialize MCP manager: {e}")

    async def _init_scheduler():
        try:
            from src.services.scheduler import get_scheduler
            # get_scheduler() 构造会同步访问数据库，放线程池
            scheduler = await asyncio.to_thread(get_scheduler)
            if scheduler.autostart and not scheduler.is_running:
                scheduler.start()
                logger.info("Scheduler auto-started on app startup")
        except Exception as e:
            logger.warning(f"Failed to auto-start scheduler: {e}")

    for coro in (_init_mcp(), _init_scheduler()):
        task = asyncio.create_task(coro)
        _startup_tasks.add(task)
        task.add_done_callback(_startup_tasks.discard)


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


@app.on_event("shutdown")
async def shutdown_library_readers():
    import asyncio

    from src.services.database import close_database_readers

    await asyncio.to_thread(close_database_readers)


# ==================== PDF Chat 路由 ====================

from src.web.pdf_chat_routes import router as pdf_chat_router
app.include_router(pdf_chat_router, prefix="/api/pdf-chat", tags=["PDF Chat"])


# ==================== 前端静态托管（生产/桌面客户端模式） ====================
# frontend/dist 存在时由后端同源托管前端（Electron 壳直接加载本服务），
# 不存在时跳过（开发模式走 vite dev server 5000 + proxy）。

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

    @app.get("/", include_in_schema=False)
    async def _index():
        return FileResponse(str(index_file))

    # SPA fallback：非 API/ws/docs 的未知路径返回 index.html（vue-router history 模式），
    # 顶层静态文件（favicon.svg、pdf.worker.min.mjs 等）直接回源文件
    @app.get("/{full_path:path}", include_in_schema=False)
    async def _spa_fallback(full_path: str):
        reserved = ("api/", "ws/", "docs", "redoc", "openapi.json", "health", "metrics")
        if full_path.startswith(reserved):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (dist_dir / full_path).resolve()
        # 防路径穿越：解析后必须仍在 dist 目录树内
        if candidate.is_file() and candidate.is_relative_to(dist_dir.resolve()):
            # Windows 注册表可能给 .js/.mjs 错误 MIME，显式指定
            media_type = None
            if candidate.suffix in (".js", ".mjs"):
                media_type = "text/javascript"
            elif candidate.suffix == ".css":
                media_type = "text/css"
            return FileResponse(str(candidate), media_type=media_type)
        return FileResponse(str(index_file))

    logger.info(f"Serving frontend from {dist_dir}")


_mount_frontend(app)


# ==================== 启动入口 ====================

def _pick_free_port(host: str) -> int:
    """让操作系统分配一个空闲端口"""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


def run_server(host: str = "127.0.0.1", port: int = 8200):
    """运行Web服务器

    port=0 时自动选择空闲端口（供桌面客户端使用）。
    启动前输出 PAPERAGENT_URL=... 标记行并写 data/runtime.json，
    供外部进程（Electron 壳）发现实际地址。
    """
    import json
    import os
    import sys
    import uvicorn

    if port == 0:
        port = _pick_free_port(host)

    url = f"http://{host}:{port}"

    # 结构化标记：Electron 壳按行解析 stdout 获取后端地址
    print(f"PAPERAGENT_URL={url}", flush=True)

    # 运行时信息落盘，便于调试与其他工具发现
    try:
        from src.config import get_settings
        runtime_file = get_settings().data_dir / "runtime.json"
        runtime_file.write_text(
            json.dumps({"url": url, "pid": os.getpid()}, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as e:
        print(f"Warning: failed to write runtime.json: {e}", file=sys.stderr)

    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run_server()
