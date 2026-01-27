"""MCP 客户端实现

通过 stdio 与 MCP Server 进行 JSON-RPC 通信。
"""

import asyncio
import json
import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from typing import Any, Optional

from src.services.mcp.config import MCPServerConfig

logger = logging.getLogger(__name__)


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


class MCPClient:
    """MCP 客户端 - 通过 stdio 与 MCP Server 通信

    实现 MCP 协议的客户端，支持:
    - 工具调用 (tools/call)
    - 资源读取 (resources/read)
    - 工具列表 (tools/list)
    - 资源列表 (resources/list)
    """

    PROTOCOL_VERSION = "2024-11-05"

    def __init__(self, config: MCPServerConfig):
        self.config = config
        self._process: Optional[subprocess.Popen] = None
        self._initialized = False
        self._request_id = 0
        self._pending_requests: dict[int, asyncio.Future] = {}
        self._reader_task: Optional[asyncio.Task] = None
        self._lock = asyncio.Lock()

        # Server 能力
        self.server_info: Optional[dict] = None
        self.capabilities: dict = {}

    @property
    def is_connected(self) -> bool:
        """是否已连接"""
        return self._process is not None and self._process.poll() is None

    async def connect(self) -> None:
        """启动 MCP Server 进程并初始化连接"""
        if self.is_connected:
            logger.warning(f"MCP Server {self.config.name} is already connected")
            return

        try:
            # 准备环境变量
            env = os.environ.copy()
            env.update(self.config.resolve_env())

            # 构建完整命令
            cmd = [self.config.command] + self.config.args

            logger.info(f"Starting MCP Server {self.config.name}: {' '.join(cmd)}")

            # 启动进程
            # Windows 需要特殊处理
            if sys.platform == "win32":
                self._process = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            else:
                self._process = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                )

            # 启动读取器任务
            self._reader_task = asyncio.create_task(self._reader_loop())

            # 初始化连接
            await self._initialize()

            logger.info(f"MCP Server {self.config.name} connected successfully")

        except Exception as e:
            logger.error(f"Failed to connect to MCP Server {self.config.name}: {e}")
            await self.disconnect()
            raise MCPConnectionError(f"Failed to connect: {e}")

    async def disconnect(self) -> None:
        """关闭连接和进程"""
        self._initialized = False

        # 取消读取器任务
        if self._reader_task:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass
            self._reader_task = None

        # 取消所有待处理请求
        for future in self._pending_requests.values():
            if not future.done():
                future.cancel()
        self._pending_requests.clear()

        # 终止进程
        if self._process:
            try:
                self._process.terminate()
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()
            except Exception as e:
                logger.warning(f"Error terminating MCP Server process: {e}")
            self._process = None

        logger.info(f"MCP Server {self.config.name} disconnected")

    async def _initialize(self) -> None:
        """初始化 MCP 连接"""
        # 发送 initialize 请求
        result = await self._send_request(
            "initialize",
            {
                "protocolVersion": self.PROTOCOL_VERSION,
                "capabilities": {
                    "roots": {"listChanged": True},
                    "sampling": {},
                },
                "clientInfo": {
                    "name": "paperagent",
                    "version": "1.0.0",
                },
            },
        )

        self.server_info = result.get("serverInfo", {})
        self.capabilities = result.get("capabilities", {})

        # 发送 initialized 通知
        await self._send_notification("notifications/initialized", {})

        self._initialized = True
        logger.info(
            f"MCP Server {self.config.name} initialized: {self.server_info.get('name', 'unknown')}"
        )

    async def list_tools(self) -> list[MCPToolDefinition]:
        """获取 Server 提供的工具列表"""
        if not self._initialized:
            raise MCPConnectionError("Not initialized")

        result = await self._send_request("tools/list", {})
        tools = result.get("tools", [])

        return [MCPToolDefinition.from_dict(t) for t in tools]

    async def call_tool(self, name: str, arguments: dict) -> Any:
        """调用工具"""
        if not self._initialized:
            raise MCPConnectionError("Not initialized")

        result = await self._send_request(
            "tools/call",
            {
                "name": name,
                "arguments": arguments,
            },
        )

        # 处理工具调用结果
        content = result.get("content", [])
        if result.get("isError"):
            error_text = ""
            for item in content:
                if item.get("type") == "text":
                    error_text += item.get("text", "")
            raise MCPError(-3, f"Tool error: {error_text}")

        # 提取结果
        results = []
        for item in content:
            if item.get("type") == "text":
                results.append(item.get("text", ""))
            elif item.get("type") == "image":
                results.append(
                    {"type": "image", "data": item.get("data"), "mimeType": item.get("mimeType")}
                )
            elif item.get("type") == "resource":
                results.append({"type": "resource", "resource": item.get("resource")})

        return results[0] if len(results) == 1 else results

    async def list_resources(self) -> list[MCPResourceDefinition]:
        """获取资源列表"""
        if not self._initialized:
            raise MCPConnectionError("Not initialized")

        result = await self._send_request("resources/list", {})
        resources = result.get("resources", [])

        return [MCPResourceDefinition.from_dict(r) for r in resources]

    async def read_resource(self, uri: str) -> dict:
        """读取资源"""
        if not self._initialized:
            raise MCPConnectionError("Not initialized")

        result = await self._send_request(
            "resources/read",
            {"uri": uri},
        )

        contents = result.get("contents", [])
        return contents[0] if contents else {}

    async def _send_request(self, method: str, params: dict) -> dict:
        """发送 JSON-RPC 请求并等待响应"""
        async with self._lock:
            self._request_id += 1
            request_id = self._request_id

        request = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
            "params": params,
        }

        # 创建 Future 等待响应
        future: asyncio.Future = asyncio.get_event_loop().create_future()
        self._pending_requests[request_id] = future

        try:
            # 发送请求
            await self._write_message(request)

            # 等待响应
            timeout = self.config.timeout / 1000  # 转换为秒
            result = await asyncio.wait_for(future, timeout=timeout)

            return result

        except asyncio.TimeoutError:
            self._pending_requests.pop(request_id, None)
            raise MCPTimeoutError(f"Request {method} timed out after {timeout}s")
        except Exception as e:
            self._pending_requests.pop(request_id, None)
            raise

    async def _send_notification(self, method: str, params: dict) -> None:
        """发送 JSON-RPC 通知 (无需响应)"""
        notification = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params,
        }
        await self._write_message(notification)

    async def _write_message(self, message: dict) -> None:
        """写入消息到进程 stdin"""
        if not self._process or not self._process.stdin:
            raise MCPConnectionError("Process not running")

        data = json.dumps(message) + "\n"
        self._process.stdin.write(data.encode("utf-8"))
        self._process.stdin.flush()

        logger.debug(f"Sent to {self.config.name}: {data.strip()}")

    async def _reader_loop(self) -> None:
        """读取进程 stdout 的循环"""
        if not self._process or not self._process.stdout:
            return

        try:
            while self.is_connected:
                # 使用线程池执行阻塞读取
                line = await asyncio.get_event_loop().run_in_executor(
                    None, self._process.stdout.readline
                )

                if not line:
                    break

                try:
                    message = json.loads(line.decode("utf-8"))
                    await self._handle_message(message)
                except json.JSONDecodeError as e:
                    logger.warning(f"Invalid JSON from {self.config.name}: {e}")

        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Reader loop error for {self.config.name}: {e}")

    async def _handle_message(self, message: dict) -> None:
        """处理收到的消息"""
        logger.debug(f"Received from {self.config.name}: {message}")

        if "id" in message:
            # 这是响应
            request_id = message["id"]
            future = self._pending_requests.pop(request_id, None)

            if future and not future.done():
                if "error" in message:
                    error = message["error"]
                    future.set_exception(
                        MCPError(
                            error.get("code", -1),
                            error.get("message", "Unknown error"),
                            error.get("data"),
                        )
                    )
                else:
                    future.set_result(message.get("result", {}))
        else:
            # 这是通知
            method = message.get("method", "")
            params = message.get("params", {})
            await self._handle_notification(method, params)

    async def _handle_notification(self, method: str, params: dict) -> None:
        """处理服务端通知"""
        logger.debug(f"Notification from {self.config.name}: {method}")

        # 目前只记录日志，后续可以添加事件处理
        if method == "notifications/tools/list_changed":
            logger.info(f"Tools changed for {self.config.name}")
        elif method == "notifications/resources/list_changed":
            logger.info(f"Resources changed for {self.config.name}")
