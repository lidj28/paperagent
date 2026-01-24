"""Observability Routes

Phase 2 重构：从 app.py 提取的可观测性相关 API 端点。
包括：API 路由、WebSocket 实时推送、监控页面。
"""
from typing import Optional

from fastapi import APIRouter, Request, Query, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path

router = APIRouter(tags=["observability"])

# 模板引擎
TEMPLATES_DIR = Path(__file__).parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


# ==================== API 路由 ====================

@router.get("/api/observability/dashboard")
async def api_observability_dashboard():
    """获取可观测性仪表盘数据"""
    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()
        return obs.get_dashboard_data()
    except Exception as e:
        return {"error": str(e)}


@router.get("/api/observability/logs")
async def api_observability_logs(
    limit: int = Query(100, ge=1, le=500),
    level: Optional[str] = Query(None),
    event_type: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    since: Optional[str] = Query(None),
):
    """获取系统日志"""
    try:
        from src.services.observability import get_observability_service, LogLevel, EventType
        obs = get_observability_service()

        log_level = LogLevel(level) if level else None
        log_event_type = EventType(event_type) if event_type else None

        logs = obs.get_logs(
            limit=limit,
            level=log_level,
            event_type=log_event_type,
            source=source,
            since=since,
        )
        return {"logs": [l.model_dump() for l in logs]}
    except Exception as e:
        return {"error": str(e), "logs": []}


@router.get("/api/observability/agents")
async def api_observability_agents(agent_id: Optional[str] = Query(None)):
    """获取Agent指标"""
    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()
        return {"agents": obs.get_agent_metrics(agent_id)}
    except Exception as e:
        return {"error": str(e), "agents": []}


@router.get("/api/observability/workflows")
async def api_observability_workflows(
    active_only: bool = Query(False),
    limit: int = Query(20, ge=1, le=100),
):
    """获取工作流追踪"""
    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()

        if active_only:
            return {"workflows": obs.get_active_workflows()}
        else:
            return {"workflows": obs.get_workflow_history(limit)}
    except Exception as e:
        return {"error": str(e), "workflows": []}


@router.get("/api/observability/workflow/{execution_id}")
async def api_observability_workflow_detail(execution_id: str):
    """获取单个工作流追踪详情"""
    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()
        trace = obs.get_workflow_trace(execution_id)
        if trace:
            return {"workflow": trace}
        raise HTTPException(status_code=404, detail="Workflow trace not found")
    except HTTPException:
        raise
    except Exception as e:
        return {"error": str(e)}


@router.get("/api/observability/quality")
async def api_observability_quality():
    """获取质量指标"""
    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()
        return obs.get_quality_metrics()
    except Exception as e:
        return {"error": str(e)}


@router.get("/api/observability/system")
async def api_observability_system():
    """获取系统指标"""
    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()
        return obs.get_system_metrics()
    except Exception as e:
        return {"error": str(e)}


# ==================== WebSocket 实时推送 ====================

class ConnectionManager:
    """WebSocket 连接管理器"""

    def __init__(self):
        self.active_connections: list = []
        self._callbacks: dict = {}  # websocket -> callback 映射

    async def connect(self, websocket):
        await websocket.accept()
        self.active_connections.append(websocket)

        # 创建回调并注册到可观测性服务
        try:
            from src.services.observability import get_observability_service
            obs = get_observability_service()

            # 创建异步安全的回调
            async def send_callback(event):
                if websocket in self.active_connections:
                    try:
                        import json
                        await websocket.send_text(json.dumps(event))
                    except Exception:
                        # 发送失败，移除连接
                        self.disconnect(websocket)

            # 包装为同步回调
            def callback_wrapper(event):
                import asyncio
                if websocket in self.active_connections:
                    try:
                        asyncio.create_task(send_callback(event))
                    except Exception:
                        pass

            self._callbacks[websocket] = callback_wrapper
            obs.subscribe(callback_wrapper)
        except Exception:
            pass

    def disconnect(self, websocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

        # 取消订阅
        if websocket in self._callbacks:
            try:
                from src.services.observability import get_observability_service
                obs = get_observability_service()
                obs.unsubscribe(self._callbacks[websocket])
            except Exception:
                pass
            del self._callbacks[websocket]

    async def broadcast(self, message: dict):
        import json
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_text(json.dumps(message))
            except Exception:
                disconnected.append(connection)

        # 清理断开的连接
        for conn in disconnected:
            self.disconnect(conn)


ws_manager = ConnectionManager()


try:
    from fastapi import WebSocket, WebSocketDisconnect

    @router.websocket("/ws/observability")
    async def websocket_observability(websocket: WebSocket):
        """WebSocket 实时可观测性数据推送"""
        await ws_manager.connect(websocket)
        try:
            while True:
                # 保持连接，等待客户端消息（如心跳）
                data = await websocket.receive_text()
                if data == "ping":
                    await websocket.send_text("pong")
        except WebSocketDisconnect:
            ws_manager.disconnect(websocket)
        except Exception:
            ws_manager.disconnect(websocket)
except ImportError:
    pass  # WebSocket 支持可选


# ==================== 监控页面 ====================

@router.get("/monitor", response_class=HTMLResponse)
async def monitor_page(request: Request):
    """可观测性监控页面"""
    try:
        from src.services.observability import get_observability_service
        obs = get_observability_service()
        dashboard_data = obs.get_dashboard_data()
    except Exception:
        dashboard_data = {
            "system": {},
            "quality": {},
            "agents": [],
            "active_workflows": [],
            "recent_logs": [],
        }

    return templates.TemplateResponse("monitor.html", {
        "request": request,
        "page": "monitor",
        "dashboard": dashboard_data,
    })
