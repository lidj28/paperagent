"""MCP Server 管理器

管理 MCP Server 的生命周期：启动、停止、工具注册等。
"""

import asyncio
import logging
from pathlib import Path
from typing import Optional

from src.services.mcp.adapter import MCPToolAdapter
from src.services.mcp.client import MCPClient, MCPConnectionError
from src.services.mcp.config import MCPConfig, MCPServerConfig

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

    @property
    def is_initialized(self) -> bool:
        """是否已初始化"""
        return self._initialized

    async def initialize(self) -> None:
        """初始化 - 加载配置并启动 auto_start 的 Server"""
        if self._initialized:
            logger.warning("MCPServerManager already initialized")
            return

        async with self._lock:
            # 加载配置
            self._config = MCPConfig.load(self.config_path)
            logger.info(
                f"Loaded MCP config with {len(self._config.servers)} servers"
            )

            # 启动自动启动的 Server
            for server_config in self._config.list_auto_start_servers():
                try:
                    await self._start_server_internal(server_config.name)
                except Exception as e:
                    logger.error(
                        f"Failed to auto-start MCP Server {server_config.name}: {e}"
                    )

            self._initialized = True
            logger.info("MCPServerManager initialized")

    async def shutdown(self) -> None:
        """关闭所有 Server"""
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

            for mcp_tool in tools:
                adapter = MCPToolAdapter(mcp_tool, client, server_name)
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

            # 找出该 Server 的所有工具
            prefix = f"mcp_{server_name}_"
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
        """保存配置"""
        if not self._config:
            return

        if path is None:
            path = (self.config_path or Path.cwd()) / ".mcp.json"

        self._config.save(path)

    def list_servers(self) -> list[dict]:
        """列出所有配置的 Server 及状态"""
        if not self._config:
            return []

        result = []
        for config in self._config.list_servers():
            # 计算该 Server 的工具数量
            prefix = f"mcp_{config.name}_"
            tools_count = len([t for t in self._tools if t.startswith(prefix)])

            result.append(
                {
                    "name": config.name,
                    "description": config.description,
                    "command": config.command,
                    "args": config.args,
                    "enabled": config.enabled,
                    "auto_start": config.auto_start,
                    "running": config.name in self._clients,
                    "tools_count": tools_count,
                }
            )

        return result

    def get_server_status(self, server_name: str) -> Optional[dict]:
        """获取指定 Server 的状态"""
        if not self._config:
            return None

        config = self._config.get_server(server_name)
        if not config:
            return None

        prefix = f"mcp_{server_name}_"
        tools_count = len([t for t in self._tools if t.startswith(prefix)])

        return {
            "name": config.name,
            "description": config.description,
            "command": config.command,
            "args": config.args,
            "enabled": config.enabled,
            "auto_start": config.auto_start,
            "running": server_name in self._clients,
            "tools_count": tools_count,
        }

    def get_tools(self) -> list[dict]:
        """获取所有 MCP 工具信息"""
        return [tool.to_dict() for tool in self._tools.values()]

    def get_tools_for_server(self, server_name: str) -> list[dict]:
        """获取指定 Server 的工具"""
        prefix = f"mcp_{server_name}_"
        return [
            tool.to_dict()
            for tool in self._tools.values()
            if tool.name.startswith(prefix)
        ]

    def get_claude_tools_schema(self) -> list[dict]:
        """获取所有 MCP 工具的 Claude API 格式"""
        return [tool.to_claude_tool_schema() for tool in self._tools.values()]

    async def call_tool(self, tool_name: str, arguments: dict) -> dict:
        """直接调用 MCP 工具

        Args:
            tool_name: 完整工具名 (mcp_{server}_{tool}) 或简写 ({server}/{tool})
        """
        # 解析工具名
        if tool_name.startswith("mcp_"):
            full_name = tool_name
        elif "/" in tool_name:
            server, tool = tool_name.split("/", 1)
            full_name = f"mcp_{server}_{tool}"
        else:
            raise ValueError(f"Invalid tool name format: {tool_name}")

        # 获取工具适配器
        adapter = self._tools.get(full_name)
        if not adapter:
            raise ValueError(f"MCP tool not found: {tool_name}")

        # 执行工具
        result = await adapter.execute(**arguments)
        return result.to_dict()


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
