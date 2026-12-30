"""MCP Server 管理器

管理 MCP Server 的生命周期：启动、停止、工具注册等。
"""

import asyncio
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Optional, Set

from src.services.mcp.adapter import MCPToolAdapter
from src.services.mcp.client import MCPClient, MCPConnectionError
from src.services.mcp.config import MCPConfig, MCPServerConfig
from src.services.mcp.naming import (
    MCP_PREFIX,
    MCP_DELIMITER,
    generate_mcp_tool_name,
    parse_mcp_tool_name,
    is_mcp_tool_name,
    to_camel_case,
)

if TYPE_CHECKING:
    from src.services.mcp.hub.server import HubServer

logger = logging.getLogger(__name__)


class MCPServerManager:
    """MCP Server 生命周期管理

    功能:
    - 加载配置 (项目级 + 用户级)
    - 启动/停止 MCP Server
    - 自动注册工具到全局执行器
    - 列出 Server 状态和工具
    """

    def __init__(self, config_path: Optional[Path] = None):
        """初始化管理器

        Args:
            config_path: 项目配置路径 (默认为当前目录)
        """
        self.config_path = config_path
        self._config: Optional[MCPConfig] = None
        self._clients: dict[str, MCPClient] = {}  # name -> client
        self._tools: dict[str, MCPToolAdapter] = {}  # tool_name -> adapter
        self._initialized = False
        self._lock = asyncio.Lock()
        self._hub_server: Optional["HubServer"] = None
        self._auto_start_task: Optional[asyncio.Task] = None  # 持强引用防 GC

    @property
    def is_initialized(self) -> bool:
        """是否已初始化"""
        return self._initialized

    async def initialize(self) -> None:
        """初始化 - 加载配置，auto_start 的 Server 在后台启动

        配置加载后立即置 _initialized，使 list_servers 等只读接口
        无需等待 npx/uvx 子进程逐个启动（每个可达数十秒）。
        Server 启动进度通过 SSE server_status 事件推送给前端。
        """
        if self._initialized:
            logger.warning("MCPServerManager already initialized")
            return

        async with self._lock:
            # double-check：并发调用方可能在等锁期间已被前一个调用初始化
            if self._initialized:
                return

            # 加载配置
            self._config = MCPConfig.load(self.config_path)
            logger.info(
                f"Loaded MCP config with {len(self._config.servers)} servers"
            )
            self._initialized = True
            logger.info("MCPServerManager initialized (auto-start servers launching in background)")

        # 检查全局自动启动开关（锁外：启动过程不应阻塞初始化完成）
        from src.services.mcp.config import get_mcp_settings
        settings = get_mcp_settings()
        if not settings.auto_start_enabled:
            logger.info("Auto-start is disabled in MCP settings, skipping auto-start servers")
            return

        auto_start_names = [c.name for c in self._config.list_auto_start_servers()]
        if auto_start_names:
            task = asyncio.create_task(self._auto_start_servers(auto_start_names))
            self._auto_start_task = task

    async def _auto_start_servers(self, server_names: list[str]) -> None:
        """后台逐个启动 auto_start 的 Server（start_server 内部自行加锁）"""
        for name in server_names:
            try:
                await self.start_server(name)
                logger.info(f"Auto-started MCP Server: {name}")
            except Exception as e:
                logger.error(f"Failed to auto-start MCP Server {name}: {e}")

    async def shutdown(self) -> None:
        """关闭所有 Server"""
        # 先取消后台自动启动任务，避免关闭期间还在拉起新 Server
        if self._auto_start_task and not self._auto_start_task.done():
            self._auto_start_task.cancel()
        self._auto_start_task = None

        async with self._lock:
            for server_name in list(self._clients.keys()):
                try:
                    await self._stop_server_internal(server_name)
                except Exception as e:
                    logger.error(f"Error stopping server {server_name}: {e}")

            self._initialized = False
            logger.info("MCPServerManager shutdown")

    async def start_server(self, server_name: str) -> None:
        """启动指定 Server"""
        async with self._lock:
            await self._start_server_internal(server_name)

    async def _start_server_internal(self, server_name: str) -> None:
        """启动 Server (内部方法，需要持有锁)"""
        # 检查是否已经运行
        if server_name in self._clients:
            logger.warning(f"MCP Server {server_name} is already running")
            return

        # 获取配置
        if not self._config:
            raise ValueError("MCPServerManager not initialized")

        config = self._config.get_server(server_name)
        if not config:
            raise ValueError(f"MCP Server not found: {server_name}")

        if not config.enabled:
            raise ValueError(f"MCP Server {server_name} is disabled")

        # 创建客户端并连接
        client = MCPClient(config)
        await client.connect()
        self._clients[server_name] = client

        # 注册工具
        await self._register_server_tools(server_name, client)

        # 使 Hub 缓存失效
        if self._hub_server:
            self._hub_server.invalidate_cache()

        logger.info(f"MCP Server {server_name} started")

    async def stop_server(self, server_name: str) -> None:
        """停止指定 Server"""
        async with self._lock:
            await self._stop_server_internal(server_name)

    async def _stop_server_internal(self, server_name: str) -> None:
        """停止 Server (内部方法，需要持有锁)"""
        if server_name not in self._clients:
            logger.warning(f"MCP Server {server_name} is not running")
            return

        # 断开连接
        client = self._clients[server_name]
        await client.disconnect()
        del self._clients[server_name]

        # 注销工具
        self._unregister_server_tools(server_name)

        # 使 Hub 缓存失效
        if self._hub_server:
            self._hub_server.invalidate_cache()

        logger.info(f"MCP Server {server_name} stopped")

    async def restart_server(self, server_name: str) -> None:
        """重启指定 Server"""
        async with self._lock:
            if server_name in self._clients:
                await self._stop_server_internal(server_name)
            await self._start_server_internal(server_name)

    async def _register_server_tools(
        self, server_name: str, client: MCPClient
    ) -> None:
        """注册 Server 的工具到全局执行器"""
        try:
            from src.services.tools import get_tool_executor

            # 获取工具列表
            tools = await client.list_tools()
            executor = get_tool_executor()

            # 收集已存在的工具名，用于碰撞检测
            existing_names: Set[str] = set(self._tools.keys())

            for mcp_tool in tools:
                adapter = MCPToolAdapter(
                    mcp_tool, client, server_name,
                    existing_names=existing_names
                )
                self._tools[adapter.name] = adapter
                executor.register(adapter)
                logger.info(f"Registered MCP tool: {adapter.name}")

            logger.info(
                f"Registered {len(tools)} tools from MCP Server {server_name}"
            )

        except Exception as e:
            logger.error(f"Failed to register tools from {server_name}: {e}")
            raise

    def _unregister_server_tools(self, server_name: str) -> None:
        """从全局执行器移除 Server 的工具"""
        try:
            from src.services.tools import get_tool_executor

            # 使用新命名格式匹配: mcp__{serverCamelCase}__
            server_camel = to_camel_case(server_name)
            prefix = f"{MCP_PREFIX}{server_camel}{MCP_DELIMITER}"
            to_remove = [name for name in self._tools if name.startswith(prefix)]

            executor = get_tool_executor()

            for name in to_remove:
                del self._tools[name]
                # 调用 unregister 方法
                if hasattr(executor, "unregister"):
                    executor.unregister(name)
                logger.info(f"Unregistered MCP tool: {name}")

            logger.info(
                f"Unregistered {len(to_remove)} tools from MCP Server {server_name}"
            )

        except Exception as e:
            logger.error(f"Failed to unregister tools from {server_name}: {e}")

    def add_server(self, config: MCPServerConfig) -> None:
        """添加 Server 配置"""
        if not self._config:
            self._config = MCPConfig()
        self._config.add_server(config)

    async def remove_server(self, server_name: str) -> None:
        """删除 Server 配置"""
        # 先停止运行中的 Server
        if server_name in self._clients:
            await self.stop_server(server_name)

        # 删除配置
        if self._config:
            self._config.remove_server(server_name)

    def save_config(self, path: Optional[Path] = None) -> None:
        """保存配置到 ~/.paperagent/mcp.json"""
        if not self._config:
            return

        self._config.save(path)

    def list_servers(self) -> list[dict]:
        """列出所有配置的 Server 及状态"""
        if not self._config:
            return []

        result = []
        for config in self._config.list_servers():
            # 计算该 Server 的工具数量 (使用新命名格式)
            server_camel = to_camel_case(config.name)
            prefix = f"{MCP_PREFIX}{server_camel}{MCP_DELIMITER}"
            tools_count = len([t for t in self._tools if t.startswith(prefix)])

            # 获取客户端信息
            client = self._clients.get(config.name)
            server_info = {}
            if client:
                server_info = {
                    "server_info": client.server_info,
                    "capabilities": client.capabilities,
                }

            server_data = {
                "name": config.name,
                "description": config.description,
                "env": config.env,
                "transport": config.transport,
                "enabled": config.enabled,
                "auto_start": config.auto_start,
                "timeout": config.timeout,
                "running": client is not None and client.is_connected,
                "tools_count": tools_count,
            }
            if config.transport == "stdio":
                server_data["command"] = config.command
                server_data["args"] = config.args
            else:
                server_data["url"] = config.url
                server_data["headers"] = config.headers

            result.append({**server_data, **server_info})

        return result

    def get_server_status(self, server_name: str) -> Optional[dict]:
        """获取指定 Server 的状态"""
        if not self._config:
            return None

        config = self._config.get_server(server_name)
        if not config:
            return None

        # 使用新命名格式计算工具数量
        server_camel = to_camel_case(server_name)
        prefix = f"{MCP_PREFIX}{server_camel}{MCP_DELIMITER}"
        tools_count = len([t for t in self._tools if t.startswith(prefix)])

        # Check actual connection state, not just presence in _clients
        client = self._clients.get(server_name)
        is_running = client is not None and client.is_connected

        status = {
            "name": config.name,
            "description": config.description,
            "env": config.env,
            "transport": config.transport,
            "enabled": config.enabled,
            "auto_start": config.auto_start,
            "timeout": config.timeout,
            "running": is_running,
            "tools_count": tools_count,
        }

        if config.transport == "stdio":
            status["command"] = config.command
            status["args"] = config.args
        else:
            status["url"] = config.url
            status["headers"] = config.headers

        return status

    def get_tools(self) -> list[dict]:
        """获取所有 MCP 工具信息（不包括禁用的工具）"""
        return [
            tool.to_dict()
            for tool in self._tools.values()
            if not self._is_tool_disabled(tool.name)
        ]

    def get_tools_for_server(self, server_name: str) -> list[dict]:
        """获取指定 Server 的工具（不包括禁用的工具）"""
        # 使用新命名格式
        server_camel = to_camel_case(server_name)
        prefix = f"{MCP_PREFIX}{server_camel}{MCP_DELIMITER}"
        return [
            tool.to_dict()
            for tool in self._tools.values()
            if tool.name.startswith(prefix) and not self._is_tool_disabled(tool.name)
        ]

    def get_claude_tools_schema(self) -> list[dict]:
        """获取所有 MCP 工具的 Claude API 格式（不包括禁用的工具）"""
        return [
            tool.to_claude_tool_schema()
            for tool in self._tools.values()
            if not self._is_tool_disabled(tool.name)
        ]

    def _is_tool_disabled(self, full_tool_name: str) -> bool:
        """检查工具是否被禁用

        Args:
            full_tool_name: 完整工具名，格式为 mcp__{server}__{tool}
        """
        # 使用新的命名解析
        if not is_mcp_tool_name(full_tool_name):
            return False

        try:
            server_camel, tool_camel = parse_mcp_tool_name(full_tool_name)
        except ValueError:
            return False

        # 从已知的 clients 中匹配 server 名 (需要对比 camelCase 版本)
        for server_name in self._clients.keys():
            if to_camel_case(server_name) == server_camel:
                config = self._config.get_server(server_name) if self._config else None
                if config:
                    # 获取该 server 的工具适配器，提取原始工具名
                    adapter = self._tools.get(full_tool_name)
                    if adapter:
                        original_name = adapter.original_name
                        if config.is_tool_disabled(original_name):
                            return True
                break

        return False

    def disable_tool(self, server_name: str, tool_name: str) -> bool:
        """禁用指定 Server 的工具

        Args:
            server_name: Server 名称
            tool_name: 工具名称（不含 mcp_ 前缀）

        Returns:
            True 如果成功禁用
        """
        if not self._config:
            return False

        config = self._config.get_server(server_name)
        if not config:
            return False

        result = config.disable_tool(tool_name)
        if result:
            # 使 Hub 缓存失效
            if self._hub_server:
                self._hub_server.invalidate_cache()
            logger.info(f"Disabled tool: {server_name}/{tool_name}")

        return result

    def enable_tool(self, server_name: str, tool_name: str) -> bool:
        """启用指定 Server 的工具

        Args:
            server_name: Server 名称
            tool_name: 工具名称

        Returns:
            True 如果成功启用
        """
        if not self._config:
            return False

        config = self._config.get_server(server_name)
        if not config:
            return False

        result = config.enable_tool(tool_name)
        if result:
            # 使 Hub 缓存失效
            if self._hub_server:
                self._hub_server.invalidate_cache()
            logger.info(f"Enabled tool: {server_name}/{tool_name}")

        return result

    def get_disabled_tools(self, server_name: str) -> list[str]:
        """获取指定 Server 的禁用工具列表"""
        if not self._config:
            return []

        config = self._config.get_server(server_name)
        if not config:
            return []

        return config.disabled_tools.copy()

    async def call_tool(self, tool_name: str, arguments: dict, call_id: Optional[str] = None) -> dict:
        """直接调用 MCP 工具

        Args:
            tool_name: 完整工具名 (mcp__{server}__{tool}) 或简写 ({server}/{tool})
        """
        # 解析工具名
        if is_mcp_tool_name(tool_name):
            full_name = tool_name
        elif "/" in tool_name:
            server, tool = tool_name.split("/", 1)
            full_name = generate_mcp_tool_name(server, tool)
        else:
            raise ValueError(f"Invalid tool name format: {tool_name}")

        # 获取工具适配器
        adapter = self._tools.get(full_name)
        if not adapter:
            raise ValueError(f"MCP tool not found: {tool_name}")

        # 执行工具
        result = await adapter.execute(_task_id=call_id, **arguments)
        return result.to_dict()

    def get_server_logs(
        self,
        server_name: str,
        level: str | None = None,
        limit: int = 100,
        since: str | None = None,
    ) -> list[dict]:
        """获取指定 Server 的日志"""
        client = self._clients.get(server_name)
        if not client:
            return []
        return client.get_logs(level=level, limit=limit, since=since)

    def clear_server_logs(self, server_name: str) -> bool:
        """清空指定 Server 的日志"""
        client = self._clients.get(server_name)
        if client:
            client.clear_logs()
            return True
        return False

    async def list_server_resources(self, server_name: str) -> list[dict]:
        """获取指定 Server 的资源列表"""
        client = self._clients.get(server_name)
        if not client:
            raise ValueError(f"Server not running: {server_name}")

        resources = await client.list_resources()
        return [
            {
                "uri": r.uri,
                "name": r.name,
                "description": r.description,
                "mime_type": r.mime_type,
            }
            for r in resources
        ]

    async def read_server_resource(self, server_name: str, uri: str) -> dict:
        """读取指定 Server 的资源"""
        client = self._clients.get(server_name)
        if not client:
            raise ValueError(f"Server not running: {server_name}")

        return await client.read_resource(uri)

    async def check_server_health(self, server_name: str) -> dict:
        """检查 Server 健康状态"""
        client = self._clients.get(server_name)
        if not client:
            return {"status": "stopped", "healthy": False}

        if not client.is_connected:
            return {"status": "disconnected", "healthy": False}

        try:
            # 尝试列出工具作为健康检查
            await asyncio.wait_for(client.list_tools(), timeout=5)
            return {"status": "running", "healthy": True}
        except asyncio.TimeoutError:
            return {"status": "timeout", "healthy": False}
        except Exception as e:
            return {"status": "error", "healthy": False, "error": str(e)}

    def get_hub_server(self) -> "HubServer":
        """获取 Hub Server（懒加载）

        Hub Server 聚合所有活跃的 MCP 服务器，提供 search/exec 两个元工具。
        用于 Auto 模式下的 MCP 工具发现和调用。

        Returns:
            HubServer 实例
        """
        if self._hub_server is None:
            from src.services.mcp.hub.server import HubServer
            self._hub_server = HubServer(self)
            logger.info("Hub Server created")
        return self._hub_server

    async def get_all_active_tools(self) -> list[dict]:
        """获取所有运行中 Server 的工具（供 Hub 使用）

        遍历所有运行中的 MCP Server，收集其工具定义。
        不包括被禁用的工具。
        如果检测到连接断开，会自动尝试重连。

        Returns:
            工具定义列表，每个元素包含:
            - server_id: server 唯一标识
            - server_name: server 名称
            - name: 工具名称
            - description: 工具描述
            - input_schema: 输入参数 JSON Schema
        """
        tools = []

        # Copy the list to avoid modification during iteration
        server_names = list(self._clients.keys())

        for server_name in server_names:
            client = self._clients.get(server_name)
            if not client:
                continue

            # 获取该 server 的禁用工具列表
            disabled = set(self.get_disabled_tools(server_name))

            try:
                # 获取该 server 的工具
                mcp_tools = await client.list_tools()
                for t in mcp_tools:
                    # 跳过禁用的工具
                    if t.name in disabled:
                        logger.debug(f"Skipping disabled tool: {server_name}/{t.name}")
                        continue

                    tools.append({
                        "server_id": server_name,
                        "server_name": server_name,
                        "name": t.name,
                        "description": t.description or "",
                        "input_schema": t.input_schema if hasattr(t, 'input_schema') else {},
                        "output_schema": t.output_schema if hasattr(t, 'output_schema') else None,
                    })
            except MCPConnectionError as e:
                # Connection lost - try to auto-reconnect
                logger.warning(f"Connection lost to {server_name}, attempting auto-reconnect: {e}")
                if await self._try_auto_reconnect(server_name):
                    # Retry after reconnect
                    client = self._clients.get(server_name)
                    if client:
                        try:
                            mcp_tools = await client.list_tools()
                            for t in mcp_tools:
                                if t.name in disabled:
                                    continue
                                tools.append({
                                    "server_id": server_name,
                                    "server_name": server_name,
                                    "name": t.name,
                                    "description": t.description or "",
                                    "input_schema": t.input_schema if hasattr(t, 'input_schema') else {},
                                    "output_schema": t.output_schema if hasattr(t, 'output_schema') else None,
                                })
                        except Exception as retry_err:
                            logger.error(f"Failed to get tools from {server_name} after reconnect: {retry_err}")
            except Exception as e:
                logger.warning(f"Failed to get tools from {server_name}: {e}")
                # Check if connection is now invalid
                if not client.is_connected:
                    logger.info(f"Client {server_name} marked as disconnected, will try reconnect on next access")
                continue

        logger.debug(f"Collected {len(tools)} tools from {len(self._clients)} active servers")
        return tools

    async def _try_auto_reconnect(self, server_name: str) -> bool:
        """尝试自动重连 MCP Server

        Args:
            server_name: Server 名称

        Returns:
            True 如果重连成功，False 如果失败
        """
        try:
            logger.info(f"Auto-reconnecting MCP Server: {server_name}")
            await self.restart_server(server_name)
            logger.info(f"Auto-reconnect successful: {server_name}")
            return True
        except Exception as e:
            logger.error(f"Auto-reconnect failed for {server_name}: {e}")
            # Remove from clients since it's dead
            if server_name in self._clients:
                try:
                    await self._stop_server_internal(server_name)
                except Exception:
                    pass
            return False


# ============ 全局单例 ============

_mcp_manager: Optional[MCPServerManager] = None


def get_mcp_manager() -> MCPServerManager:
    """获取全局 MCP 管理器"""
    global _mcp_manager
    if _mcp_manager is None:
        _mcp_manager = MCPServerManager()
    return _mcp_manager


async def initialize_mcp_manager(config_path: Optional[Path] = None) -> MCPServerManager:
    """初始化全局 MCP 管理器

    应该在应用启动时调用一次。
    """
    global _mcp_manager
    if _mcp_manager is None:
        _mcp_manager = MCPServerManager(config_path)
    await _mcp_manager.initialize()
    return _mcp_manager


async def shutdown_mcp_manager() -> None:
    """关闭全局 MCP 管理器

    应该在应用关闭时调用。
    """
    global _mcp_manager
    if _mcp_manager is not None:
        await _mcp_manager.shutdown()
        _mcp_manager = None
