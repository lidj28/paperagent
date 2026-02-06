"""MCP Hub Server - 聚合所有活跃 MCP 服务器的元服务

Hub Server 提供两个元工具：
- search: 通过关键词搜索可用工具，返回 JS 函数签名
- exec: 执行 JavaScript 代码调用发现的工具

这是 Auto 模式的核心组件，LLM 只需要与 Hub 交互，
而不需要知道具体有哪些 MCP 服务器。

支持取消机制：通过 CancellationToken 可以中断执行中的任务。
"""

import logging
import time
from typing import TYPE_CHECKING, Optional

from .types import HubTool, SearchResult, ExecOutput
from .generator import generate_tool_function
from .search import search_tools
from .runtime import HubRuntime, ProgressCallback, ProgressEvent
from .bridge import HubToolBridge, ApprovalRequestCallback
from ..cancellation import CancellationToken

if TYPE_CHECKING:
    from ..manager import MCPServerManager

logger = logging.getLogger(__name__)


class HubServer:
    """Hub MCP Server - 聚合所有活跃 MCP 服务器的元服务

    提供两个工具：
    - search: 搜索可用工具
    - exec: 执行 JavaScript 代码

    使用示例：
        hub = manager.get_hub_server()

        # 搜索工具
        result = await hub.search("browser,screenshot")
        print(result.tools)  # JS 函数代码

        # 执行代码
        output = await hub.exec("return await playwright_browserSnapshot({})")
        print(output.result)
    """

    TOOLS_CACHE_TTL = 60  # 缓存 TTL（秒）

    def __init__(self, manager: "MCPServerManager"):
        """初始化 Hub Server

        Args:
            manager: MCP Server Manager 实例
        """
        self._manager = manager
        self._bridge = HubToolBridge(manager)
        self._runtime = HubRuntime(self._bridge)

        # 工具缓存
        self._tools_cache: Optional[list[HubTool]] = None
        self._cache_time: float = 0

    def set_approval_callback(
        self,
        callback: Optional["ApprovalRequestCallback"],
        timeout: float = 60
    ) -> None:
        """设置审批请求回调

        当 Hub 工具调用需要审批时，此回调会被调用。

        Args:
            callback: 回调函数 (request_id, server_name, tool_name, arguments) -> None
            timeout: 审批等待超时时间（秒）
        """
        self._bridge.set_approval_callback(callback, timeout)

    def get_hub_tools_schema(self) -> list[dict]:
        """返回 Hub 的两个工具定义（Claude API 格式）

        用于在 Auto 模式下注入到 LLM。

        Returns:
            包含 search 和 exec 工具定义的列表
        """
        return [
            {
                "name": "search",
                "description": (
                    "Search for available MCP tools by keywords. Use this FIRST to discover tools. "
                    "Returns JavaScript async function declarations with JSDoc showing exact function names, "
                    "parameters, and return types for use in `exec`."
                ),
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": (
                                "Comma-separated search keywords. A tool matches if ANY keyword appears in its "
                                "name, description, or server name. Example: \"chrome,browser,tab\" matches tools "
                                "related to Chrome OR browser OR tabs."
                            ),
                        },
                        "limit": {
                            "type": "number",
                            "description": "Maximum number of tools to return (default: 10, max: 50)",
                        },
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "exec",
                "description": (
                    "Execute JavaScript that calls MCP tools discovered via `search`. IMPORTANT: You MUST "
                    "explicitly `return` the final value, or the result will be `undefined`."
                ),
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "code": {
                            "type": "string",
                            "description": (
                                "JavaScript code to execute. The code runs inside an async context, so use `await` "
                                "directly. Do NOT wrap your code in `(async () => { ... })()` - this causes "
                                "double-wrapping and returns undefined. All discovered tools are async functions "
                                "(call as `await ToolName(params)`). Helpers: `parallel(...promises)`, "
                                "`settle(...promises)`, `console.*`. You MUST `return` the final value. Examples: "
                                "`const r = await Tool({ id: \"1\" }); return r` or `return await Tool({ x: 1 })`"
                            ),
                        },
                    },
                    "required": ["code"],
                },
            },
        ]

    async def search(self, query: str, limit: int = 10) -> SearchResult:
        """搜索可用工具

        Args:
            query: 搜索查询（逗号分隔的关键词）
            limit: 返回结果数量限制

        Returns:
            SearchResult 包含匹配的工具代码和总数
        """
        logger.info(f"[Hub] Searching tools: query='{query}', limit={limit}")

        tools = await self._fetch_tools()
        result = search_tools(tools, query, limit)

        logger.info(f"[Hub] Search result: {result.total} tools matched")
        return result

    async def exec(
        self,
        code: str,
        cancellation_token: Optional[CancellationToken] = None,
        on_progress: Optional[ProgressCallback] = None,
    ) -> ExecOutput:
        """执行 JavaScript 代码

        Args:
            code: 要执行的 JavaScript 代码
            cancellation_token: 可选的取消令牌
            on_progress: 可选的进度回调函数

        Returns:
            ExecOutput 包含执行结果或错误
        """
        logger.info(f"[Hub] Executing code: {code[:100]}...")

        tools = await self._fetch_tools()

        # 同步工具映射到 bridge
        self._bridge.sync_tool_map(tools)

        result = await self._runtime.execute(code, tools, cancellation_token, on_progress)

        if result.is_error:
            logger.warning(f"[Hub] Execution error: {result.error}")
        else:
            logger.info(f"[Hub] Execution success: {str(result.result)[:100]}...")

        return result

    async def _fetch_tools(self) -> list[HubTool]:
        """获取所有可用工具（带缓存）

        Returns:
            HubTool 对象列表
        """
        now = time.time()

        # 检查缓存
        if self._tools_cache is not None and (now - self._cache_time) < self.TOOLS_CACHE_TTL:
            logger.debug("[Hub] Returning cached tools")
            return self._tools_cache

        logger.debug("[Hub] Fetching fresh tools")

        # 从 manager 获取所有运行中 server 的工具
        all_tools = await self._manager.get_all_active_tools()

        # 生成 HubTool 对象
        existing_names: set[str] = set()
        hub_tools = [
            generate_tool_function(tool, existing_names)
            for tool in all_tools
        ]

        # 更新缓存
        self._tools_cache = hub_tools
        self._cache_time = now

        logger.info(f"[Hub] Fetched {len(hub_tools)} tools from {len(set(t.server_name for t in hub_tools))} servers")

        return hub_tools

    async def get_tools_for_prompt(self) -> list[HubTool]:
        """获取用于构建 Hub 提示词的工具列表（带缓存）"""
        return await self._fetch_tools()

    def invalidate_cache(self) -> None:
        """使缓存失效

        当 MCP server 启动/停止时应调用此方法。
        """
        self._tools_cache = None
        self._bridge.clear_tool_map()
        logger.debug("[Hub] Cache invalidated")

    async def call_tool(
        self,
        name: str,
        arguments: dict,
        cancellation_token: Optional[CancellationToken] = None,
        on_progress: Optional[ProgressCallback] = None,
    ) -> dict:
        """直接调用 Hub 工具（用于 MCP 协议兼容）

        Args:
            name: 工具名称（search 或 exec）
            arguments: 调用参数
            cancellation_token: 可选的取消令牌
            on_progress: 可选的进度回调

        Returns:
            工具执行结果

        Raises:
            ValueError: 未知的工具名
        """
        if name == "search":
            query = arguments.get("query")
            if not query or not isinstance(query, str):
                raise ValueError("query parameter is required and must be a string")
            limit = arguments.get("limit", 10)
            result = await self.search(query, limit)
            # Return raw tool declarations (Cherry Studio behavior)
            return result.tools

        elif name == "exec":
            code = arguments.get("code")
            if not code or not isinstance(code, str):
                raise ValueError("code parameter is required and must be a string")
            result = await self.exec(code, cancellation_token, on_progress)
            return result.to_dict()

        else:
            raise ValueError(f"Unknown Hub tool: {name}")


__all__ = ["HubServer", "ProgressCallback", "ProgressEvent"]
