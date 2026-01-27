"""MCP Server 管理 API 路由"""

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.services.mcp.config import MCPServerConfig
from src.services.mcp.manager import get_mcp_manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/mcp", tags=["MCP"])


# ==================== 请求模型 ====================


class AddServerRequest(BaseModel):
    """添加 MCP Server 请求"""

    name: str
    command: str
    args: list[str] = []
    description: str = ""
    env: dict[str, str] = {}
    transport: str = "stdio"
    enabled: bool = True
    timeout: int = 30000
    auto_start: bool = False


class UpdateServerRequest(BaseModel):
    """更新 MCP Server 请求"""

    description: Optional[str] = None
    command: Optional[str] = None
    args: Optional[list[str]] = None
    env: Optional[dict[str, str]] = None
    enabled: Optional[bool] = None
    timeout: Optional[int] = None
    auto_start: Optional[bool] = None


class CallToolRequest(BaseModel):
    """调用 MCP 工具请求"""

    arguments: dict = {}


# ==================== Server 管理 ====================


@router.get("/servers")
async def list_servers():
    """列出所有 MCP Server 配置及状态"""
    manager = get_mcp_manager()
    return {
        "servers": manager.list_servers(),
        "initialized": manager.is_initialized,
    }


@router.get("/servers/{name}")
async def get_server(name: str):
    """获取指定 MCP Server 状态"""
    manager = get_mcp_manager()
    status = manager.get_server_status(name)

    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    return status


@router.post("/servers")
async def add_server(request: AddServerRequest):
    """添加新的 MCP Server 配置"""
    manager = get_mcp_manager()

    # 检查是否已存在
    existing = manager.get_server_status(request.name)
    if existing:
        raise HTTPException(
            status_code=400, detail=f"Server already exists: {request.name}"
        )

    # 创建配置
    config = MCPServerConfig(
        name=request.name,
        command=request.command,
        args=request.args,
        description=request.description,
        env=request.env,
        transport=request.transport,
        enabled=request.enabled,
        timeout=request.timeout,
        auto_start=request.auto_start,
    )

    manager.add_server(config)
    logger.info(f"Added MCP Server: {request.name}")

    return {"status": "added", "name": request.name}


@router.put("/servers/{name}")
async def update_server(name: str, request: UpdateServerRequest):
    """更新 MCP Server 配置"""
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    # 获取现有配置并更新
    config = manager._config.get_server(name)
    if config:
        if request.description is not None:
            config.description = request.description
        if request.command is not None:
            config.command = request.command
        if request.args is not None:
            config.args = request.args
        if request.env is not None:
            config.env = request.env
        if request.enabled is not None:
            config.enabled = request.enabled
        if request.timeout is not None:
            config.timeout = request.timeout
        if request.auto_start is not None:
            config.auto_start = request.auto_start

    logger.info(f"Updated MCP Server: {name}")

    return {"status": "updated", "name": name}


@router.delete("/servers/{name}")
async def remove_server(name: str):
    """删除 MCP Server 配置"""
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    await manager.remove_server(name)
    logger.info(f"Removed MCP Server: {name}")

    return {"status": "removed", "name": name}


# ==================== Server 生命周期 ====================


@router.post("/servers/{name}/start")
async def start_server(name: str):
    """启动 MCP Server"""
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    if status.get("running"):
        return {"status": "already_running", "name": name}

    try:
        await manager.start_server(name)
        return {"status": "started", "name": name}
    except Exception as e:
        logger.error(f"Failed to start MCP Server {name}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/servers/{name}/stop")
async def stop_server(name: str):
    """停止 MCP Server"""
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    if not status.get("running"):
        return {"status": "already_stopped", "name": name}

    try:
        await manager.stop_server(name)
        return {"status": "stopped", "name": name}
    except Exception as e:
        logger.error(f"Failed to stop MCP Server {name}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/servers/{name}/restart")
async def restart_server(name: str):
    """重启 MCP Server"""
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    try:
        await manager.restart_server(name)
        return {"status": "restarted", "name": name}
    except Exception as e:
        logger.error(f"Failed to restart MCP Server {name}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ==================== 工具管理 ====================


@router.get("/tools")
async def list_tools():
    """列出所有 MCP 工具"""
    manager = get_mcp_manager()
    return {"tools": manager.get_tools()}


@router.get("/tools/schema")
async def get_tools_schema():
    """获取所有 MCP 工具的 Claude API 格式"""
    manager = get_mcp_manager()
    return {"tools": manager.get_claude_tools_schema()}


@router.get("/servers/{name}/tools")
async def list_server_tools(name: str):
    """列出指定 Server 的工具"""
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    return {"tools": manager.get_tools_for_server(name)}


@router.post("/tools/{tool_name}/call")
async def call_tool(tool_name: str, request: CallToolRequest):
    """调用 MCP 工具"""
    manager = get_mcp_manager()

    try:
        result = await manager.call_tool(tool_name, request.arguments)
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Failed to call MCP tool {tool_name}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ==================== 配置管理 ====================


@router.post("/config/save")
async def save_config():
    """保存配置到文件"""
    manager = get_mcp_manager()

    try:
        manager.save_config()
        return {"status": "saved"}
    except Exception as e:
        logger.error(f"Failed to save MCP config: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/config/reload")
async def reload_config():
    """重新加载配置"""
    manager = get_mcp_manager()

    try:
        # 关闭所有 Server
        await manager.shutdown()
        # 重新初始化
        await manager.initialize()
        return {"status": "reloaded", "servers": manager.list_servers()}
    except Exception as e:
        logger.error(f"Failed to reload MCP config: {e}")
        raise HTTPException(status_code=500, detail=str(e))
