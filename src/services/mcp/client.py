"""MCP 客户端实现

使用官方 MCP Python SDK 与 MCP Server 通信。
支持三种传输协议: stdio, SSE, Streamable HTTP。
参考 cherry-studio 实现。
"""

import asyncio
import logging
import os
import sys
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Optional

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.sse import sse_client
from mcp.client.streamable_http import streamablehttp_client

from src.services.mcp.config import MCPServerConfig

logger = logging.getLogger(__name__)


@dataclass
class MCPLogEntry:
    """MCP 日志条目"""

    timestamp: str
    level: str  # 'info' | 'warn' | 'error' | 'debug'
    message: str
    source: str = ""  # 'stdout' | 'stderr' | 'client'

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "level": self.level,
            "message": self.message,
            "source": self.source,
        }


class MCPError(Exception):
    """MCP 相关错误"""

    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


class MCPConnectionError(MCPError):
    """MCP 连接错误"""

    def __init__(self, message: str):
        super().__init__(-1, message)


class MCPTimeoutError(MCPError):
    """MCP 超时错误"""

    def __init__(self, message: str):
        super().__init__(-2, message)


@dataclass
class MCPToolDefinition:
    """MCP 工具定义"""

    name: str
    description: str
    input_schema: dict

    @classmethod
    def from_dict(cls, data: dict) -> "MCPToolDefinition":
        return cls(
            name=data.get("name", ""),
            description=data.get("description", ""),
            input_schema=data.get("inputSchema", {}),
        )

    @classmethod
    def from_sdk_tool(cls, tool) -> "MCPToolDefinition":
        """从 SDK 工具对象创建"""
        return cls(
            name=tool.name,
            description=tool.description or "",
            input_schema=tool.inputSchema if hasattr(tool, 'inputSchema') else {},
        )


@dataclass
class MCPResourceDefinition:
    """MCP 资源定义"""

    uri: str
    name: str
    description: str
    mime_type: str

    @classmethod
    def from_dict(cls, data: dict) -> "MCPResourceDefinition":
        return cls(
            uri=data.get("uri", ""),
            name=data.get("name", ""),
            description=data.get("description", ""),
            mime_type=data.get("mimeType", ""),
        )

    @classmethod
    def from_sdk_resource(cls, resource) -> "MCPResourceDefinition":
        """从 SDK 资源对象创建"""
        return cls(
            uri=str(resource.uri) if hasattr(resource, 'uri') else "",
            name=resource.name if hasattr(resource, 'name') else "",
            description=resource.description if hasattr(resource, 'description') else "",
            mime_type=resource.mimeType if hasattr(resource, 'mimeType') else "",
        )


class MCPClient:
    """MCP 客户端 - 使用官方 MCP SDK 与 MCP Server 通信

    实现 MCP 协议的客户端，支持:
    - 工具调用 (tools/call)
    - 资源读取 (resources/read)
    - 工具列表 (tools/list)
    - 资源列表 (resources/list)
    - 日志收集和流式传输
    """

    PROTOCOL_VERSION = "2024-11-05"
    MAX_LOG_ENTRIES = 1000

    def __init__(self, config: MCPServerConfig):
        self.config = config
        self._session: Optional[ClientSession] = None
        self._read_stream = None
        self._write_stream = None
        self._context_manager = None
        self._session_context = None
        self._initialized = False
        self._lock = asyncio.Lock()

        # Server 能力
        self.server_info: Optional[dict] = None
        self.capabilities: dict = {}

        # 日志存储
        self._logs: deque[MCPLogEntry] = deque(maxlen=self.MAX_LOG_ENTRIES)
        self._log_callbacks: list[Callable[[MCPLogEntry], None]] = []

    def add_log(self, level: str, message: str, source: str = "client") -> None:
        """添加日志条目"""
        entry = MCPLogEntry(
            timestamp=datetime.utcnow().isoformat() + "Z",
            level=level,
            message=message,
            source=source,
        )
        self._logs.append(entry)
        # 通知所有监听器
        for callback in self._log_callbacks:
            try:
                callback(entry)
            except Exception as e:
                logger.warning(f"Log callback error: {e}")

    def subscribe_logs(self, callback: Callable[[MCPLogEntry], None]) -> Callable[[], None]:
        """订阅日志更新，返回取消订阅函数"""
        self._log_callbacks.append(callback)

        def unsubscribe():
            if callback in self._log_callbacks:
                self._log_callbacks.remove(callback)

        return unsubscribe

    def get_logs(
        self,
        level: Optional[str] = None,
        limit: int = 100,
        since: Optional[str] = None,
    ) -> list[dict]:
        """获取日志列表"""
        logs = list(self._logs)

        # 按时间过滤
        if since:
            logs = [log for log in logs if log.timestamp > since]

        # 按级别过滤
        if level and level != "all":
            logs = [log for log in logs if log.level == level]

        # 返回最新的 limit 条
        return [log.to_dict() for log in logs[-limit:]]

    def clear_logs(self) -> None:
        """清空日志"""
        self._logs.clear()

    @property
    def is_connected(self) -> bool:
        """是否已连接"""
        return self._session is not None and self._initialized

    async def connect(self) -> None:
        """启动 MCP Server 进程并初始化连接

        根据配置的 transport 类型选择连接方式:
        - stdio: 启动子进程通过 stdin/stdout 通信
        - sse: 连接到 SSE 端点
        - streamable-http: 连接到 Streamable HTTP 端点
        """
        if self.is_connected:
            logger.warning(f"MCP Server {self.config.name} is already connected")
            return

        transport = self.config.transport.lower()

        try:
            if transport == "stdio":
                await self._connect_stdio()
            elif transport == "sse":
                await self._connect_sse()
            elif transport in ("streamable-http", "streamable_http", "http"):
                await self._connect_streamable_http()
            else:
                raise MCPConnectionError(f"Unsupported transport type: {transport}")

            # 创建 ClientSession
            self._session_context = ClientSession(self._read_stream, self._write_stream)
            self._session = await self._session_context.__aenter__()

            # 初始化连接
            await self._initialize()

            self.add_log("info", f"Server connected successfully via {transport}", "client")
            logger.info(f"MCP Server {self.config.name} connected successfully via {transport}")

        except Exception as e:
            self.add_log("error", f"Failed to connect: {e}", "client")
            logger.error(f"Failed to connect to MCP Server {self.config.name}: {e}")
            await self.disconnect()
            raise MCPConnectionError(f"Failed to connect: {e}")

    async def _connect_stdio(self) -> None:
        """使用 stdio 传输连接"""
        # 准备环境变量
        env = os.environ.copy()
        env.update(self.config.resolve_env())

        # 构建 StdioServerParameters
        server_params = StdioServerParameters(
            command=self.config.command,
            args=self.config.args,
            env=env,
        )

        cmd_str = f"{self.config.command} {' '.join(self.config.args)}"
        self.add_log("info", f"Starting server: {cmd_str}", "client")
        logger.info(f"Starting MCP Server {self.config.name}: {cmd_str}")

        # 使用官方 SDK 的 stdio_client
        self._context_manager = stdio_client(server_params)
        self._read_stream, self._write_stream = await self._context_manager.__aenter__()

    async def _connect_sse(self) -> None:
        """使用 SSE 传输连接"""
        if not self.config.url:
            raise MCPConnectionError("SSE transport requires a URL")

        self.add_log("info", f"Connecting to SSE endpoint: {self.config.url}", "client")
        logger.info(f"Connecting MCP Server {self.config.name} to SSE: {self.config.url}")

        # 转换超时从 ms 到 s
        timeout_seconds = self.config.timeout / 1000

        # 使用官方 SDK 的 sse_client
        self._context_manager = sse_client(
            url=self.config.url,
            headers=self.config.headers if self.config.headers else None,
            timeout=timeout_seconds,
            sse_read_timeout=timeout_seconds * 10,  # SSE 读取超时更长
        )
        self._read_stream, self._write_stream = await self._context_manager.__aenter__()

    async def _connect_streamable_http(self) -> None:
        """使用 Streamable HTTP 传输连接"""
        if not self.config.url:
            raise MCPConnectionError("Streamable HTTP transport requires a URL")

        self.add_log("info", f"Connecting to HTTP endpoint: {self.config.url}", "client")
        logger.info(f"Connecting MCP Server {self.config.name} to HTTP: {self.config.url}")

        # 转换超时从 ms 到 s
        timeout_seconds = self.config.timeout / 1000

        # 使用官方 SDK 的 streamablehttp_client
        self._context_manager = streamablehttp_client(
            url=self.config.url,
            headers=self.config.headers if self.config.headers else None,
            timeout=timeout_seconds,
            sse_read_timeout=timeout_seconds * 10,
        )
        self._read_stream, self._write_stream = await self._context_manager.__aenter__()

    async def disconnect(self) -> None:
        """关闭连接和进程"""
        self._initialized = False

        # 关闭 session
        if self._session_context:
            try:
                await self._session_context.__aexit__(None, None, None)
            except Exception as e:
                logger.warning(f"Error closing session: {e}")
            self._session_context = None
            self._session = None

        # 关闭 transport
        if self._context_manager:
            try:
                await self._context_manager.__aexit__(None, None, None)
            except Exception as e:
                logger.warning(f"Error closing transport: {e}")
            self._context_manager = None
            self._read_stream = None
            self._write_stream = None

        self.add_log("info", "Server disconnected", "client")
        logger.info(f"MCP Server {self.config.name} disconnected")

    async def _initialize(self) -> None:
        """初始化 MCP 连接"""
        self.add_log("debug", "Sending initialize request", "client")

        # 使用 SDK 的 initialize 方法
        result = await self._session.initialize()

        # 提取服务器信息
        if hasattr(result, 'serverInfo') and result.serverInfo:
            self.server_info = {
                "name": result.serverInfo.name if hasattr(result.serverInfo, 'name') else "unknown",
                "version": result.serverInfo.version if hasattr(result.serverInfo, 'version') else "unknown",
            }
        else:
            self.server_info = {"name": "unknown", "version": "unknown"}

        # 提取能力
        if hasattr(result, 'capabilities') and result.capabilities:
            self.capabilities = {}
            if hasattr(result.capabilities, 'tools') and result.capabilities.tools:
                self.capabilities['tools'] = True
            if hasattr(result.capabilities, 'resources') and result.capabilities.resources:
                self.capabilities['resources'] = True
            if hasattr(result.capabilities, 'prompts') and result.capabilities.prompts:
                self.capabilities['prompts'] = True
        else:
            self.capabilities = {}

        self._initialized = True
        server_name = self.server_info.get("name", "unknown")
        self.add_log("info", f"Initialized: {server_name}", "client")
        logger.info(
            f"MCP Server {self.config.name} initialized: {server_name}"
        )

    def _check_connection_error(self, e: Exception) -> bool:
        """检查异常是否为连接错误，如果是则标记连接已断开"""
        error_str = str(e).lower()
        if any(kw in error_str for kw in ['closed', 'broken', 'eof', 'pipe', 'reset']):
            self._initialized = False
            self.add_log("error", f"Connection lost: {e}", "client")
            logger.warning(f"MCP Server {self.config.name} connection lost: {e}")
            return True
        # Also check common exception types that indicate broken connections
        if isinstance(e, (BrokenPipeError, ConnectionResetError, ConnectionError, EOFError)):
            self._initialized = False
            self.add_log("error", f"Connection lost: {e}", "client")
            logger.warning(f"MCP Server {self.config.name} connection lost: {e}")
            return True
        return False

    async def list_tools(self) -> list[MCPToolDefinition]:
        """获取 Server 提供的工具列表"""
        if not self._initialized:
            raise MCPConnectionError("Not initialized")

        try:
            result = await self._session.list_tools()
        except Exception as e:
            if self._check_connection_error(e):
                raise MCPConnectionError(f"Connection lost: {e}")
            raise
        tools = result.tools if hasattr(result, 'tools') else []

        return [MCPToolDefinition.from_sdk_tool(t) for t in tools]

    async def call_tool(self, name: str, arguments: dict) -> Any:
        """调用工具"""
        if not self._initialized:
            raise MCPConnectionError("Not initialized")

        try:
            result = await self._session.call_tool(name, arguments)
        except asyncio.TimeoutError:
            raise MCPTimeoutError(f"Tool call {name} timed out")
        except Exception as e:
            if self._check_connection_error(e):
                raise MCPConnectionError(f"Connection lost: {e}")
            raise

        # 检查是否有错误
        if hasattr(result, 'isError') and result.isError:
            error_text = ""
            content = result.content if hasattr(result, 'content') else []
            for item in content:
                if hasattr(item, 'type') and item.type == "text":
                    error_text += item.text if hasattr(item, 'text') else ""
            raise MCPError(-3, f"Tool error: {error_text}")

        # 提取结果
        content = result.content if hasattr(result, 'content') else []
        results = []
        for item in content:
            item_type = item.type if hasattr(item, 'type') else None
            if item_type == "text":
                results.append(item.text if hasattr(item, 'text') else "")
            elif item_type == "image":
                results.append({
                    "type": "image",
                    "data": item.data if hasattr(item, 'data') else None,
                    "mimeType": item.mimeType if hasattr(item, 'mimeType') else None
                })
            elif item_type == "resource":
                results.append({
                    "type": "resource",
                    "resource": item.resource if hasattr(item, 'resource') else None
                })

        return results[0] if len(results) == 1 else results

    async def list_resources(self) -> list[MCPResourceDefinition]:
        """获取资源列表"""
        if not self._initialized:
            raise MCPConnectionError("Not initialized")

        result = await self._session.list_resources()
        resources = result.resources if hasattr(result, 'resources') else []

        return [MCPResourceDefinition.from_sdk_resource(r) for r in resources]

    async def read_resource(self, uri: str) -> dict:
        """读取资源"""
        if not self._initialized:
            raise MCPConnectionError("Not initialized")

        result = await self._session.read_resource(uri)

        contents = result.contents if hasattr(result, 'contents') else []
        if contents:
            first = contents[0]
            return {
                "uri": first.uri if hasattr(first, 'uri') else uri,
                "mimeType": first.mimeType if hasattr(first, 'mimeType') else None,
                "text": first.text if hasattr(first, 'text') else None,
                "blob": first.blob if hasattr(first, 'blob') else None,
            }
        return {}
