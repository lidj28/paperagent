"""MCP Server 管理 API 路由"""

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from src.services.mcp.config import MCPServerConfig
from src.services.mcp.manager import get_mcp_manager
from src.services.mcp.cancellation import get_task_manager, TaskStatus
from src.services.mcp.permissions import (
    get_permission_manager,
    ToolPermission,
    ApprovalStatus,
)
from src.services.mcp.registry import get_mcp_registry
from src.services.mcp.telemetry import get_mcp_telemetry, SpanStatus
from src.services.mcp.naming import parse_mcp_tool_name, is_mcp_tool_name, to_camel_case

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/mcp", tags=["MCP"])


# ==================== 请求模型 ====================


class AddServerRequest(BaseModel):
    """添加 MCP Server 请求

    支持三种传输类型:
    - stdio: 需要 command + args
    - sse: 需要 url, 可选 headers
    - streamable-http: 需要 url, 可选 headers
    """

    name: str
    command: str = ""
    args: list[str] = []
    description: str = ""
    env: dict[str, str] = {}
    transport: str = "stdio"
    url: str = ""
    headers: dict[str, str] = {}
    enabled: bool = True
    timeout: int = 30
    auto_start: bool = False


class UpdateServerRequest(BaseModel):
    """更新 MCP Server 请求"""

    transport: Optional[str] = None
    description: Optional[str] = None
    command: Optional[str] = None
    args: Optional[list[str]] = None
    url: Optional[str] = None
    headers: Optional[dict[str, str]] = None
    env: Optional[dict[str, str]] = None
    enabled: Optional[bool] = None
    timeout: Optional[int] = None
    auto_start: Optional[bool] = None


class CallToolRequest(BaseModel):
    """调用 MCP 工具请求"""

    arguments: dict = {}


class HubSearchRequest(BaseModel):
    """Hub 搜索请求"""

    query: str
    limit: int = 10


class HubExecRequest(BaseModel):
    """Hub 执行请求"""

    code: str


class HubCallRequest(BaseModel):
    """Hub 工具调用请求"""

    name: str
    arguments: dict = {}


class CancelTaskRequest(BaseModel):
    """取消任务请求"""

    reason: Optional[str] = None


class SetPermissionRequest(BaseModel):
    """设置工具权限请求"""

    permission: str  # "auto", "ask", or "deny"


class RejectApprovalRequest(BaseModel):
    """拒绝审批请求"""

    reason: Optional[str] = None


class InstallFromRegistryRequest(BaseModel):
    """从注册表安装 MCP Server 请求"""

    entry_id: str
    env: dict[str, str] = {}       # 用户提供的环境变量
    auto_start: bool = False
    custom_name: Optional[str] = None  # 自定义名称（覆盖默认 id）


class UpdateSettingsRequest(BaseModel):
    """更新 MCP 设置请求"""

    defaultTimeout: Optional[int] = None
    maxRetries: Optional[int] = None
    retryDelay: Optional[int] = None
    trustMode: Optional[str] = None
    trustedServers: Optional[list[str]] = None
    logLevel: Optional[str] = None
    maxLogEntries: Optional[int] = None
    persistLogs: Optional[bool] = None
    maxConcurrentCalls: Optional[int] = None
    cacheToolResults: Optional[bool] = None
    cacheTTL: Optional[int] = None
    autoStartEnabled: Optional[bool] = None
    autoStartServers: Optional[list[str]] = None


async def _ensure_mcp_initialized() -> None:
    """确保 MCP 管理器已初始化"""
    manager = get_mcp_manager()
    if not manager.is_initialized:
        await manager.initialize()


def _timeout_ms_to_seconds(timeout_ms: Optional[int]) -> Optional[int]:
    if timeout_ms is None:
        return None
    return int(timeout_ms / 1000)


def _timeout_seconds_to_ms(timeout_seconds: Optional[int]) -> Optional[int]:
    if timeout_seconds is None:
        return None
    return int(timeout_seconds * 1000)


def _serialize_server(
    manager,
    server: dict,
    *,
    include_tools: bool = False,
) -> dict:
    data = dict(server)
    if "timeout" in data and data["timeout"] is not None:
        data["timeout"] = _timeout_ms_to_seconds(data["timeout"])

    if include_tools:
        if data.get("running"):
            try:
                data["tools"] = manager.get_tools_for_server(data["name"])
            except Exception:
                data["tools"] = []
        else:
            data["tools"] = []

    return data


def _resolve_server_name(server_token: str, manager) -> str:
    """Resolve camelCase server token back to the configured server name."""
    for server in manager.list_servers():
        name = server.get("name", "")
        if to_camel_case(name) == server_token:
            return name
    return server_token


# ==================== Server 管理 ====================


@router.get("/servers")
async def list_servers():
    """列出所有 MCP Server 配置及状态"""
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()
    servers = [
        _serialize_server(manager, server, include_tools=True)
        for server in manager.list_servers()
    ]
    return {
        "servers": servers,
        "initialized": manager.is_initialized,
    }


@router.get("/servers/{name}")
async def get_server(name: str):
    """获取指定 MCP Server 状态"""
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()
    status = manager.get_server_status(name)

    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    return _serialize_server(manager, status, include_tools=True)


@router.post("/servers")
async def add_server(request: AddServerRequest):
    """添加新的 MCP Server 配置"""
    await _ensure_mcp_initialized()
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
        url=request.url,
        headers=request.headers,
        enabled=request.enabled,
        timeout=_timeout_seconds_to_ms(request.timeout),
        auto_start=request.auto_start,
    )

    manager.add_server(config)
    manager.save_config()
    logger.info(f"Added MCP Server: {request.name}")

    return {"status": "added", "name": request.name}


@router.put("/servers/{name}")
async def update_server(name: str, request: UpdateServerRequest):
    """更新 MCP Server 配置"""
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    # 获取现有配置并更新
    config = manager._config.get_server(name)
    if config:
        if request.transport is not None:
            config.transport = request.transport
        if request.description is not None:
            config.description = request.description
        if request.command is not None:
            config.command = request.command
        if request.args is not None:
            config.args = request.args
        if request.url is not None:
            config.url = request.url
        if request.headers is not None:
            config.headers = request.headers
        if request.env is not None:
            config.env = request.env
        if request.enabled is not None:
            config.enabled = request.enabled
        if request.timeout is not None:
            config.timeout = _timeout_seconds_to_ms(request.timeout)
        if request.auto_start is not None:
            config.auto_start = request.auto_start

    manager.save_config()
    logger.info(f"Updated MCP Server: {name}")

    return {"status": "updated", "name": name}


@router.delete("/servers/{name}")
async def remove_server(name: str):
    """删除 MCP Server 配置"""
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    await manager.remove_server(name)
    manager.save_config()
    logger.info(f"Removed MCP Server: {name}")

    return {"status": "removed", "name": name}


# ==================== Server 生命周期 ====================


@router.post("/servers/{name}/start")
async def start_server(name: str):
    """启动 MCP Server"""
    await _ensure_mcp_initialized()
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
    await _ensure_mcp_initialized()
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
    await _ensure_mcp_initialized()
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
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()
    return {"tools": manager.get_tools()}


@router.get("/tools/schema")
async def get_tools_schema():
    """获取所有 MCP 工具的 Claude API 格式"""
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()
    return {"tools": manager.get_claude_tools_schema()}


@router.get("/servers/{name}/tools")
async def list_server_tools(name: str):
    """列出指定 Server 的工具"""
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    return {"tools": manager.get_tools_for_server(name)}


@router.post("/tools/{tool_name}/call")
async def call_tool(tool_name: str, request: CallToolRequest):
    """调用 MCP 工具

    执行前会检查权限：
    - auto: 直接执行
    - ask: 创建审批请求，返回 202 + request_id
    - deny: 返回 403
    """
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()
    permission_manager = get_permission_manager()

    # 解析 server_name 和 tool_name 用于权限检查
    server_token = None
    tool_token = None
    if is_mcp_tool_name(tool_name):
        try:
            server_token, tool_token = parse_mcp_tool_name(tool_name)
        except ValueError:
            pass

    # 权限检查
    resolved_server_name = None
    if server_token and tool_token:
        resolved_server_name = _resolve_server_name(server_token, manager)

    if resolved_server_name and tool_token:
        if permission_manager.is_denied(resolved_server_name, tool_token):
            raise HTTPException(
                status_code=403,
                detail={
                    "message": f"Tool {tool_name} is denied by permission policy",
                    "server": resolved_server_name,
                    "tool": tool_token,
                    "permission": "deny",
                },
            )

        if permission_manager.requires_approval(resolved_server_name, tool_token):
            approval = await permission_manager.request_approval(
                resolved_server_name, tool_token, request.arguments
            )
            return {
                "status": "pending_approval",
                "request_id": approval.id,
                "message": f"Tool {tool_name} requires approval before execution",
            }

    try:
        result = await manager.call_tool(tool_name, request.arguments)
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Failed to call MCP tool {tool_name}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ==================== 工具禁用/启用 ====================


@router.get("/servers/{name}/disabled-tools")
async def get_disabled_tools(name: str):
    """获取指定 Server 的禁用工具列表"""
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    disabled = manager.get_disabled_tools(name)
    return {"server": name, "disabled_tools": disabled}


@router.post("/servers/{name}/tools/{tool_name}/disable")
async def disable_tool(name: str, tool_name: str):
    """禁用指定 Server 的工具

    禁用后的工具不会出现在工具列表中，也不会被 Hub 发现。
    """
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    success = manager.disable_tool(name, tool_name)
    if not success:
        raise HTTPException(
            status_code=400,
            detail=f"Tool {tool_name} is already disabled or not found",
        )

    manager.save_config()
    return {
        "success": True,
        "server": name,
        "tool": tool_name,
        "status": "disabled",
    }


@router.post("/servers/{name}/tools/{tool_name}/enable")
async def enable_tool(name: str, tool_name: str):
    """启用指定 Server 的工具（从禁用列表移除）"""
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    success = manager.enable_tool(name, tool_name)
    if not success:
        raise HTTPException(
            status_code=400,
            detail=f"Tool {tool_name} was not disabled",
        )

    manager.save_config()
    return {
        "success": True,
        "server": name,
        "tool": tool_name,
        "status": "enabled",
    }


# ==================== 配置管理 ====================


@router.post("/config/save")
async def save_config():
    """保存配置到文件"""
    await _ensure_mcp_initialized()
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
        servers = [
            _serialize_server(manager, server, include_tools=True)
            for server in manager.list_servers()
        ]
        return {"status": "reloaded", "servers": servers}
    except Exception as e:
        logger.error(f"Failed to reload MCP config: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ==================== 日志管理 ====================


@router.get("/servers/{name}/logs")
async def get_server_logs(
    name: str,
    level: Optional[str] = Query(None, description="Filter by log level"),
    limit: int = Query(100, ge=1, le=1000, description="Max number of logs"),
    since: Optional[str] = Query(None, description="ISO timestamp to filter from"),
):
    """获取指定 Server 的日志"""
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    logs = manager.get_server_logs(name, level=level, limit=limit, since=since)
    return {"logs": logs, "count": len(logs)}


@router.delete("/servers/{name}/logs")
async def clear_server_logs(name: str):
    """清空指定 Server 的日志"""
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    manager.clear_server_logs(name)
    return {"status": "cleared", "name": name}


# ==================== 资源管理 ====================


@router.get("/servers/{name}/resources")
async def list_server_resources(name: str):
    """获取指定 Server 的资源列表"""
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    if not status.get("running"):
        raise HTTPException(status_code=400, detail=f"Server not running: {name}")

    try:
        resources = await manager.list_server_resources(name)
        return {"resources": resources, "count": len(resources)}
    except Exception as e:
        logger.error(f"Failed to list resources for {name}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


class ReadResourceRequest(BaseModel):
    """读取资源请求"""

    uri: str


@router.post("/servers/{name}/resources/read")
async def read_server_resource(name: str, request: ReadResourceRequest):
    """读取指定 Server 的资源"""
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    if not status.get("running"):
        raise HTTPException(status_code=400, detail=f"Server not running: {name}")

    try:
        content = await manager.read_server_resource(name, request.uri)
        return {"content": content}
    except Exception as e:
        logger.error(f"Failed to read resource {request.uri} from {name}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ==================== 健康检查 ====================


@router.get("/servers/{name}/health")
async def check_server_health(name: str):
    """检查 Server 健康状态"""
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()

    status = manager.get_server_status(name)
    if not status:
        raise HTTPException(status_code=404, detail=f"Server not found: {name}")

    health = await manager.check_server_health(name)
    return health


# ==================== Hub Server ====================


@router.get("/hub/tools")
async def get_hub_tools():
    """获取 Hub 的工具定义（search 和 exec）

    用于 Auto 模式下将 Hub 工具注入到 LLM。
    """
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()
    hub = manager.get_hub_server()
    return {"tools": hub.get_hub_tools_schema()}


@router.post("/hub/search")
async def hub_search(request: HubSearchRequest):
    """搜索可用的 MCP 工具

    通过关键词搜索所有活跃 MCP 服务器中的工具。
    返回匹配工具的 JavaScript 函数声明（带 JSDoc）。
    """
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()
    hub = manager.get_hub_server()

    try:
        result = await hub.search(request.query, request.limit)
        return {
            "success": True,
            "tools": result.tools,
            "total": result.total,
        }
    except Exception as e:
        logger.error(f"Hub search failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/hub/exec")
async def hub_exec(request: HubExecRequest):
    """执行 JavaScript 代码调用 MCP 工具

    代码在 Node.js 沙箱中执行，可以调用 search 发现的工具。
    执行结果会自动桥接到对应的 MCP 服务器。
    """
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()
    hub = manager.get_hub_server()

    try:
        result = await hub.exec(request.code)
        return {
            "success": not result.is_error,
            **result.to_dict(),
        }
    except Exception as e:
        logger.error(f"Hub exec failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/hub/call")
async def hub_call(request: HubCallRequest):
    """调用 Hub 工具（search 或 exec）

    用于 LLM 工具调用时的统一入口。
    """
    await _ensure_mcp_initialized()
    manager = get_mcp_manager()
    hub = manager.get_hub_server()

    try:
        result = await hub.call_tool(request.name, request.arguments)
        return {"success": True, **result}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Hub call failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ==================== 任务管理（取消） ====================


@router.get("/tasks")
async def list_tasks(
    status: Optional[str] = Query(None, description="Filter by status"),
    server: Optional[str] = Query(None, description="Filter by server name"),
    limit: int = Query(50, ge=1, le=200, description="Max number of tasks"),
):
    """列出 MCP 工具调用任务

    可按状态和 Server 名称过滤。
    """
    task_manager = get_task_manager()

    # 解析状态参数
    task_status = None
    if status:
        try:
            task_status = TaskStatus(status)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status: {status}. Valid values: {[s.value for s in TaskStatus]}",
            )

    tasks = task_manager.list_tasks(status=task_status, server_name=server, limit=limit)

    return {
        "tasks": [t.to_dict() for t in tasks],
        "count": len(tasks),
    }


@router.get("/tasks/active")
async def list_active_tasks():
    """列出所有活跃（未完成）的任务"""
    task_manager = get_task_manager()
    tasks = task_manager.get_active_tasks()

    return {
        "tasks": [t.to_dict() for t in tasks],
        "count": len(tasks),
    }


@router.get("/tasks/{task_id}")
async def get_task(task_id: str):
    """获取指定任务的详细信息"""
    task_manager = get_task_manager()
    task = task_manager.get_task(task_id)

    if not task:
        raise HTTPException(status_code=404, detail=f"Task not found: {task_id}")

    return task.to_dict()


@router.post("/tasks/{task_id}/cancel")
async def cancel_task(task_id: str, request: CancelTaskRequest):
    """取消指定的任务

    取消正在执行的工具调用。如果任务已完成或已取消，返回失败。
    """
    task_manager = get_task_manager()
    task = task_manager.get_task(task_id)

    if not task:
        raise HTTPException(status_code=404, detail=f"Task not found: {task_id}")

    if task.is_finished:
        raise HTTPException(
            status_code=400,
            detail=f"Task already finished with status: {task.status.value}",
        )

    success = task_manager.cancel_task(task_id, request.reason)

    if not success:
        raise HTTPException(status_code=400, detail="Failed to cancel task")

    return {
        "success": True,
        "task_id": task_id,
        "status": "cancelled",
        "reason": request.reason or "User requested",
    }


@router.post("/tasks/cancel-all")
async def cancel_all_tasks(request: CancelTaskRequest):
    """取消所有活跃任务

    用于紧急中断所有执行中的工具调用。
    """
    task_manager = get_task_manager()
    cancelled_count = await task_manager.cancel_all(
        reason=request.reason or "Batch cancel requested"
    )

    return {
        "success": True,
        "cancelled_count": cancelled_count,
        "reason": request.reason or "Batch cancel requested",
    }


# ==================== 工具权限管理 ====================


@router.get("/permissions")
async def get_permissions_config():
    """获取所有工具权限配置"""
    permission_manager = get_permission_manager()
    config = permission_manager.get_permissions_config()
    default_permission = config.get("default_permission", config.get("default"))
    server_permissions = config.get("server_permissions", config.get("servers", {}))
    return {
        "default_permission": default_permission,
        "server_permissions": server_permissions,
        "permissions": server_permissions,
    }


@router.get("/permissions/{server_name}/{tool_name}")
async def get_tool_permission(server_name: str, tool_name: str):
    """获取指定工具的权限"""
    permission_manager = get_permission_manager()
    permission = permission_manager.get_tool_permission(server_name, tool_name)

    return {
        "server": server_name,
        "tool": tool_name,
        "permission": permission.value,
    }


@router.put("/permissions/{server_name}/{tool_name}")
async def set_tool_permission(
    server_name: str,
    tool_name: str,
    request: SetPermissionRequest,
):
    """设置指定工具的权限

    权限级别：
    - auto: 自动执行，无需确认
    - ask: 执行前询问用户
    - deny: 禁止执行
    """
    try:
        permission = ToolPermission(request.permission)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid permission: {request.permission}. Valid values: auto, ask, deny",
        )

    permission_manager = get_permission_manager()
    permission_manager.set_tool_permission(server_name, tool_name, permission)

    return {
        "success": True,
        "server": server_name,
        "tool": tool_name,
        "permission": permission.value,
    }


@router.delete("/permissions/{server_name}/{tool_name}")
async def remove_tool_permission(server_name: str, tool_name: str):
    """移除指定工具的权限配置（恢复为默认）"""
    permission_manager = get_permission_manager()
    success = permission_manager.remove_tool_permission(server_name, tool_name)

    if not success:
        raise HTTPException(
            status_code=404,
            detail=f"No custom permission found for {server_name}/{tool_name}",
        )

    return {
        "success": True,
        "server": server_name,
        "tool": tool_name,
        "status": "reset_to_default",
    }


@router.get("/approvals")
async def list_approval_requests(
    status: Optional[str] = Query(None, description="Filter by status"),
    server: Optional[str] = Query(None, description="Filter by server name"),
    limit: int = Query(50, ge=1, le=200, description="Max number of requests"),
):
    """列出工具调用审批请求"""
    permission_manager = get_permission_manager()

    # 解析状态参数
    approval_status = None
    if status:
        try:
            approval_status = ApprovalStatus(status)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status: {status}. Valid values: {[s.value for s in ApprovalStatus]}",
            )

    requests = permission_manager.list_requests(
        status=approval_status,
        server_name=server,
        limit=limit,
    )

    return {
        "requests": [r.to_dict() for r in requests],
        "count": len(requests),
    }


@router.get("/approvals/pending")
async def list_pending_approvals():
    """列出所有待审批请求"""
    permission_manager = get_permission_manager()
    requests = permission_manager.list_pending_requests()

    return {
        "requests": [r.to_dict() for r in requests],
        "count": len(requests),
    }


@router.get("/approvals/{request_id}")
async def get_approval_request(request_id: str):
    """获取指定审批请求的详细信息"""
    permission_manager = get_permission_manager()
    request = permission_manager.get_request(request_id)

    if not request:
        raise HTTPException(status_code=404, detail=f"Approval request not found: {request_id}")

    return request.to_dict()


@router.post("/approvals/{request_id}/approve")
async def approve_request(request_id: str):
    """批准工具调用请求"""
    permission_manager = get_permission_manager()
    request = permission_manager.get_request(request_id)

    if not request:
        raise HTTPException(status_code=404, detail=f"Approval request not found: {request_id}")

    if request.is_resolved:
        raise HTTPException(
            status_code=400,
            detail=f"Request already resolved with status: {request.status.value}",
        )

    success = permission_manager.approve_request(request_id)

    if not success:
        raise HTTPException(status_code=400, detail="Failed to approve request")

    return {
        "success": True,
        "request_id": request_id,
        "status": "approved",
    }


@router.post("/approvals/{request_id}/reject")
async def reject_request(request_id: str, request: RejectApprovalRequest):
    """拒绝工具调用请求"""
    permission_manager = get_permission_manager()
    approval_request = permission_manager.get_request(request_id)

    if not approval_request:
        raise HTTPException(status_code=404, detail=f"Approval request not found: {request_id}")

    if approval_request.is_resolved:
        raise HTTPException(
            status_code=400,
            detail=f"Request already resolved with status: {approval_request.status.value}",
        )

    success = permission_manager.reject_request(request_id, request.reason)

    if not success:
        raise HTTPException(status_code=400, detail="Failed to reject request")

    return {
        "success": True,
        "request_id": request_id,
        "status": "rejected",
        "reason": request.reason,
    }


@router.post("/approvals/{request_id}/wait")
async def wait_for_approval(
    request_id: str,
    timeout: int = Query(60, ge=1, le=300, description="Timeout in seconds"),
):
    """等待审批结果（长轮询）

    等待指定的审批请求完成。如果在超时前完成，返回结果；
    否则返回超时状态。

    适合客户端在调用工具返回 pending_approval 后轮询审批结果。
    """
    permission_manager = get_permission_manager()
    approval_request = permission_manager.get_request(request_id)

    if not approval_request:
        raise HTTPException(status_code=404, detail=f"Approval request not found: {request_id}")

    if approval_request.is_resolved:
        return {
            "status": approval_request.status.value,
            "approved": approval_request.status == ApprovalStatus.APPROVED,
            "reject_reason": approval_request.reject_reason,
            "wait_time_ms": approval_request.wait_time_ms,
        }

    approved = await permission_manager.wait_for_approval(request_id, timeout=timeout)

    return {
        "status": approval_request.status.value,
        "approved": approved,
        "reject_reason": approval_request.reject_reason,
        "wait_time_ms": approval_request.wait_time_ms,
    }


@router.post("/approvals/{request_id}/execute")
async def execute_approved_request(request_id: str):
    """执行已批准的工具调用

    在审批通过后执行工具调用。如果未批准或已过期，返回错误。
    """
    await _ensure_mcp_initialized()
    permission_manager = get_permission_manager()
    manager = get_mcp_manager()

    approval_request = permission_manager.get_request(request_id)

    if not approval_request:
        raise HTTPException(status_code=404, detail=f"Approval request not found: {request_id}")

    if approval_request.status != ApprovalStatus.APPROVED:
        raise HTTPException(
            status_code=400,
            detail=f"Request not approved. Status: {approval_request.status.value}",
        )

    # 构造完整的工具名
    from src.services.mcp.naming import generate_mcp_tool_name
    tool_name = generate_mcp_tool_name(
        approval_request.server_name,
        approval_request.tool_name
    )

    try:
        result = await manager.call_tool(tool_name, approval_request.arguments)
        return {
            "success": True,
            "request_id": request_id,
            "result": result,
        }
    except Exception as e:
        logger.error(f"Failed to execute approved tool call: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ==================== MCP Server 注册表 ====================


@router.get("/registry")
async def list_registry_entries(
    category: Optional[str] = Query(None, description="Filter by category"),
    verified: Optional[bool] = Query(None, description="Filter by verified status"),
    search: Optional[str] = Query(None, description="Search query"),
):
    """列出 MCP Server 注册表

    提供常用 MCP Server 的预定义配置，支持一键安装。
    """
    registry = get_mcp_registry()

    if search:
        # 搜索模式
        entries = registry.search(search)
    elif category:
        # 按分类过滤
        from src.services.mcp.registry import ServerCategory
        try:
            cat = ServerCategory(category)
            entries = registry.list_by_category(cat)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid category: {category}",
            )
    elif verified is True:
        # 仅已验证
        entries = registry.list_verified()
    else:
        # 全部
        entries = registry.list_all()

    return {
        "entries": [e.to_dict() for e in entries],
        "count": len(entries),
    }


@router.get("/registry/categories")
async def list_registry_categories():
    """列出注册表分类及其条目数量"""
    registry = get_mcp_registry()
    categories = registry.get_categories()

    return {
        "categories": categories,
        "count": len(categories),
    }


@router.get("/registry/{entry_id}")
async def get_registry_entry(entry_id: str):
    """获取指定注册表条目"""
    registry = get_mcp_registry()
    entry = registry.get(entry_id)

    if not entry:
        raise HTTPException(status_code=404, detail=f"Registry entry not found: {entry_id}")

    return entry.to_dict()


@router.post("/registry/{entry_id}/install")
async def install_from_registry(entry_id: str, request: InstallFromRegistryRequest):
    """从注册表安装 MCP Server

    根据注册表配置创建新的 MCP Server。如果服务器需要配置（requires_config=True），
    必须在请求中提供所需的环境变量。

    Args:
        entry_id: 注册表条目 ID
        request: 安装配置，包括环境变量等
    """
    await _ensure_mcp_initialized()
    registry = get_mcp_registry()
    manager = get_mcp_manager()

    # 获取注册表条目
    entry = registry.get(entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail=f"Registry entry not found: {entry_id}")

    # 确定 server 名称
    server_name = request.custom_name or entry.id

    # 检查是否已存在
    existing = manager.get_server_status(server_name)
    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"Server already exists: {server_name}",
        )

    # 检查必需的环境变量
    if entry.requires_config:
        missing_vars = []
        for key in entry.config_hints.keys():
            if key not in request.env or not request.env[key]:
                # 检查是否在模板 env 中有值
                if key not in entry.env or not entry.env[key] or entry.env[key].startswith("${"):
                    missing_vars.append(key)

        if missing_vars:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "Missing required configuration",
                    "missing_vars": missing_vars,
                    "config_hints": {k: entry.config_hints.get(k, "") for k in missing_vars},
                },
            )

    # 合并环境变量
    env = {**entry.env, **request.env}

    # 处理 args 中的环境变量占位符
    args = []
    for arg in entry.args:
        if arg.startswith("${") and arg.endswith("}"):
            var_name = arg[2:-1]
            if var_name in env:
                args.append(env[var_name])
            else:
                args.append(arg)  # 保持原样
        else:
            args.append(arg)

    # 创建配置
    config = MCPServerConfig(
        name=server_name,
        command=entry.command,
        args=args,
        description=entry.description,
        env=env,
        transport="stdio",
        enabled=True,
        auto_start=request.auto_start,
    )

    manager.add_server(config)
    manager.save_config()
    logger.info(f"Installed MCP Server from registry: {entry_id} as {server_name}")

    return {
        "success": True,
        "name": server_name,
        "from_registry": entry_id,
        "status": "installed",
        "requires_start": True,
    }


# ==================== 可观测性 (Telemetry) ====================


@router.get("/telemetry/stats")
async def get_telemetry_stats(
    since: Optional[float] = Query(None, description="Start timestamp (default: last 24h)"),
    until: Optional[float] = Query(None, description="End timestamp (default: now)"),
):
    """获取工具调用统计

    返回指定时间范围内的聚合统计数据，包括：
    - 总调用次数、成功率、错误率
    - 按工具维度的统计
    - 按 Server 维度的统计
    - 按小时的调用分布
    """
    telemetry = get_mcp_telemetry()
    stats = telemetry.get_stats(since=since, until=until)
    return stats.to_dict()


@router.get("/telemetry/top-tools")
async def get_top_tools(
    limit: int = Query(10, ge=1, le=50, description="Number of top tools"),
    sort_by: str = Query("calls", description="Sort by: calls, errors, duration"),
    since: Optional[float] = Query(None, description="Start timestamp"),
):
    """获取 Top 工具"""
    telemetry = get_mcp_telemetry()
    tools = telemetry.get_top_tools(limit=limit, since=since, sort_by=sort_by)
    return {
        "tools": [t.to_dict() for t in tools],
        "count": len(tools),
    }


@router.get("/telemetry/error-tools")
async def get_error_tools(
    threshold: float = Query(0.1, ge=0, le=1, description="Error rate threshold"),
    since: Optional[float] = Query(None, description="Start timestamp"),
    min_calls: int = Query(5, ge=1, description="Minimum call count"),
):
    """获取高错误率工具

    返回错误率超过阈值的工具列表，用于发现问题。
    """
    telemetry = get_mcp_telemetry()
    tools = telemetry.get_error_tools(
        threshold=threshold,
        since=since,
        min_calls=min_calls,
    )
    return {
        "tools": [t.to_dict() for t in tools],
        "count": len(tools),
    }


@router.get("/telemetry/spans")
async def list_telemetry_spans(
    server: Optional[str] = Query(None, description="Filter by server"),
    tool: Optional[str] = Query(None, description="Filter by tool name"),
    status: Optional[str] = Query(None, description="Filter by status"),
    since: Optional[float] = Query(None, description="Start timestamp"),
    limit: int = Query(50, ge=1, le=200, description="Max spans"),
):
    """列出工具调用 Span

    用于查看具体的工具调用记录。
    """
    telemetry = get_mcp_telemetry()

    span_status = None
    if status:
        try:
            span_status = SpanStatus(status)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status: {status}. Valid: {[s.value for s in SpanStatus]}",
            )

    spans = telemetry.list_spans(
        server_name=server,
        tool_name=tool,
        status=span_status,
        since=since,
        limit=limit,
    )

    return {
        "spans": [s.to_dict() for s in spans],
        "count": len(spans),
    }


@router.get("/telemetry/tool/{server_name}/{tool_name}")
async def get_tool_telemetry(
    server_name: str,
    tool_name: str,
    since: Optional[float] = Query(None, description="Start timestamp"),
):
    """获取单个工具的统计数据"""
    telemetry = get_mcp_telemetry()
    stats = telemetry.get_tool_stats(tool_name, server_name, since=since)
    return stats.to_dict()


@router.delete("/telemetry")
async def clear_telemetry():
    """清空所有遥测数据"""
    telemetry = get_mcp_telemetry()
    telemetry.clear()
    return {"success": True, "status": "cleared"}


# ==================== 设置管理 ====================


@router.get("/settings")
async def get_settings():
    """获取 MCP 设置

    返回所有 MCP 相关设置，包括：
    - 连接设置（超时、重试）
    - 信任设置（信任模式、受信服务器）
    - 日志设置
    - 性能设置
    - 自动启动设置
    """
    from src.services.mcp.config import get_mcp_settings

    settings = get_mcp_settings()
    return settings.to_dict()


@router.post("/settings")
async def update_settings(request: UpdateSettingsRequest):
    """更新 MCP 设置

    支持部分更新：只需提供要修改的字段。
    设置会持久化到 data/mcp_settings.json。
    """
    from src.services.mcp.config import get_mcp_settings

    settings = get_mcp_settings()

    # 更新提供的字段
    if request.defaultTimeout is not None:
        settings.default_timeout = request.defaultTimeout
    if request.maxRetries is not None:
        settings.max_retries = request.maxRetries
    if request.retryDelay is not None:
        settings.retry_delay = request.retryDelay
    if request.trustMode is not None:
        if request.trustMode not in ("always", "prompt", "never"):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid trustMode: {request.trustMode}. Valid: always, prompt, never",
            )
        settings.trust_mode = request.trustMode
        # 同步 trustMode 到权限管理器的默认权限
        trust_map = {"always": "auto", "prompt": "ask", "never": "deny"}
        from src.services.mcp.permissions import get_permission_manager, ToolPermission
        perm_manager = get_permission_manager()
        perm_manager.set_default_permission(ToolPermission(trust_map[request.trustMode]))
    if request.trustedServers is not None:
        settings.trusted_servers = request.trustedServers
    if request.logLevel is not None:
        if request.logLevel not in ("debug", "info", "warn", "error"):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid logLevel: {request.logLevel}. Valid: debug, info, warn, error",
            )
        settings.log_level = request.logLevel
    if request.maxLogEntries is not None:
        settings.max_log_entries = request.maxLogEntries
    if request.persistLogs is not None:
        settings.persist_logs = request.persistLogs
    if request.maxConcurrentCalls is not None:
        settings.max_concurrent_calls = request.maxConcurrentCalls
    if request.cacheToolResults is not None:
        settings.cache_tool_results = request.cacheToolResults
    if request.cacheTTL is not None:
        settings.cache_ttl = request.cacheTTL
    if request.autoStartEnabled is not None:
        settings.auto_start_enabled = request.autoStartEnabled
    if request.autoStartServers is not None:
        settings.auto_start_servers = request.autoStartServers

    # 保存到文件
    settings.save()

    return {
        "success": True,
        "settings": settings.to_dict(),
    }


@router.post("/settings/reset")
async def reset_settings():
    """重置 MCP 设置为默认值"""
    from src.services.mcp.config import MCPSettings, reload_mcp_settings
    import os

    # 删除设置文件
    project_root = Path(__file__).parent.parent.parent
    settings_path = project_root / "data" / "mcp_settings.json"
    if settings_path.exists():
        os.remove(settings_path)

    # 重新加载（会使用默认值）
    settings = reload_mcp_settings()

    return {
        "success": True,
        "settings": settings.to_dict(),
    }


# ==================== 实时事件 (SSE) ====================


async def _generate_sse_events():
    """生成 SSE 事件流

    推送服务器状态变化、任务状态更新、审批请求等事件。
    """
    manager = get_mcp_manager()
    permission_manager = get_permission_manager()
    task_manager = get_task_manager()

    # 记录上次的状态快照
    last_server_states = {}
    last_pending_count = 0
    last_active_tasks = 0

    while True:
        try:
            # 获取当前状态
            servers = manager.list_servers()
            pending_approvals = len(permission_manager.list_pending_requests())
            active_tasks = len(task_manager.get_active_tasks())

            events = []

            # 检查服务器状态变化
            for server in servers:
                name = server["name"]
                running = server.get("running", False)
                error = server.get("error")

                last_state = last_server_states.get(name, {})
                if (
                    last_state.get("running") != running
                    or last_state.get("error") != error
                ):
                    events.append({
                        "type": "server_status",
                        "data": {
                            "name": name,
                            "running": running,
                            "error": error,
                            "tools_count": server.get("tools_count", 0),
                        },
                    })

                last_server_states[name] = {"running": running, "error": error}

            # 检查新增/删除的服务器
            current_names = {s["name"] for s in servers}
            last_names = set(last_server_states.keys())

            for name in last_names - current_names:
                events.append({
                    "type": "server_removed",
                    "data": {"name": name},
                })
                del last_server_states[name]

            # 检查审批请求变化
            if pending_approvals != last_pending_count:
                events.append({
                    "type": "approvals_update",
                    "data": {"pending_count": pending_approvals},
                })
                last_pending_count = pending_approvals

            # 检查活跃任务变化
            if active_tasks != last_active_tasks:
                events.append({
                    "type": "tasks_update",
                    "data": {"active_count": active_tasks},
                })
                last_active_tasks = active_tasks

            # 发送事件
            for event in events:
                yield f"event: {event['type']}\n"
                yield f"data: {json.dumps(event['data'])}\n\n"

            # 每 2 秒发送一个心跳
            yield f"event: heartbeat\ndata: {json.dumps({'time': time.time()})}\n\n"

            await asyncio.sleep(2)

        except Exception as e:
            logger.error(f"SSE event generation error: {e}")
            yield f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"
            await asyncio.sleep(5)


@router.get("/events")
async def sse_events():
    """SSE 实时事件流

    提供服务器状态、审批请求、任务状态的实时推送。

    事件类型：
    - server_status: 服务器状态变化
    - server_removed: 服务器被删除
    - approvals_update: 待审批数量变化
    - tasks_update: 活跃任务数量变化
    - heartbeat: 心跳（每 2 秒）
    - error: 错误信息

    使用方式：
    ```javascript
    const eventSource = new EventSource('/api/mcp/events');
    eventSource.addEventListener('server_status', (e) => {
      const data = JSON.parse(e.data);
      console.log('Server status:', data);
    });
    ```
    """
    return StreamingResponse(
        _generate_sse_events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

