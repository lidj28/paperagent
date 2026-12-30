"""Tool Execution Pipeline

Unified tool execution pipeline for both native and XML tool use paths.
Aligned with Cherry Studio's McpToolChunkMiddleware architecture.
"""

import json
import logging
import uuid
from dataclasses import dataclass
from typing import Optional, TYPE_CHECKING

from src.services.mcp.permissions import BUILTIN_SERVER, get_permission_manager
from src.services.mcp.naming import parse_mcp_tool_name, is_mcp_tool_name, to_camel_case

if TYPE_CHECKING:
    from src.services.mcp.manager import MCPServerManager
    from src.services.mcp.hub.server import HubServer

logger = logging.getLogger(__name__)


@dataclass
class ToolCallResult:
    """Tool call execution result"""
    call_id: str
    tool_name: str
    result: str
    is_error: bool = False
    # 审批相关字段
    pending_approval: bool = False
    approval_request_id: Optional[str] = None
    # 审批用的权限键。前端「始终允许」要写回的是这一对，而不是 tool_name ——
    # 内置工具的权限键可能带后缀（execute_code:network），跟实际执行的工具名不同。
    approval_server: Optional[str] = None
    approval_tool: Optional[str] = None

    def to_dict(self) -> dict:
        """Convert to dict for event emission"""
        d = {
            "call_id": self.call_id,
            "tool": self.tool_name,
            "result": self.result,
            "is_error": self.is_error,
        }
        if self.pending_approval:
            d["pending_approval"] = True
            d["approval_request_id"] = self.approval_request_id
        return d


class ToolExecutionPipeline:
    """Unified tool execution pipeline (Cherry Studio aligned)

    Provides:
    - Consistent tool execution across native and XML paths
    - Recursion depth limit (MAX_RECURSION_DEPTH)
    - Tool result history tracking

    Usage:
        pipeline = ToolExecutionPipeline(mcp_manager, hub_server)

        # Execute a single tool
        result = await pipeline.execute_tool("search", {"query": "time"}, call_id)

        # Check depth limit before next round
        if pipeline.check_depth():
            pipeline.increment_depth()
            # Continue tool loop...
    """

    MAX_RECURSION_DEPTH = 20

    def __init__(
        self,
        mcp_manager: "MCPServerManager",
        hub_server: Optional["HubServer"] = None,
        max_depth: int = MAX_RECURSION_DEPTH,
        kb_tool_ids: Optional[list[str]] = None,
        allowed_tools: Optional[set[str]] = None,
    ):
        self._manager = mcp_manager
        self._hub = hub_server
        self._max_depth = max_depth
        self._depth = 0
        self._results_history: list[tuple[str, str, str]] = []  # (call_id, name, result)
        self._kb_tool_ids = kb_tool_ids or []
        # A tool may be registered globally while switched off in this run.
        self._allowed_tools = frozenset(allowed_tools) if allowed_tools is not None else None

    def _disabled_tool(self, name: str, call_id: str) -> Optional[ToolCallResult]:
        if self._allowed_tools is None or name in self._allowed_tools:
            return None
        return ToolCallResult(call_id=call_id, tool_name=name, is_error=True,
                              result=f"本次会话未启用工具 {name}，请使用本轮提供的工具。")

    @property
    def results_history(self) -> list[tuple[str, str]]:
        """Get tool results history as (name, result) tuples for cleanup"""
        return [(name, result) for _, name, result in self._results_history]

    @property
    def current_depth(self) -> int:
        """Get current recursion depth"""
        return self._depth

    @property
    def max_depth(self) -> int:
        """Get maximum recursion depth"""
        return self._max_depth

    def check_depth(self) -> bool:
        """Check if recursion depth limit is reached

        Returns:
            True if can continue, False if limit reached
        """
        return self._depth < self._max_depth

    def increment_depth(self) -> None:
        """Increment recursion depth counter"""
        self._depth += 1
        if self._depth >= self._max_depth:
            logger.warning(
                f"[ToolExecutionPipeline] Reached depth limit: {self._depth}/{self._max_depth}"
            )
        elif self._depth == self._max_depth - 1:
            logger.info(
                f"[ToolExecutionPipeline] Approaching depth limit: {self._depth}/{self._max_depth}"
            )

    def reset(self) -> None:
        """Reset pipeline state for new conversation"""
        self._depth = 0
        self._results_history.clear()

    @staticmethod
    def _is_builtin_tool(name: str) -> bool:
        """名字是否为 GovernedToolExecutor 注册的内置工具（Skill toolIds 注入的执行出口）"""
        try:
            from src.services.tools import get_tool_executor
            return get_tool_executor().get(name) is not None
        except Exception:
            return False

    @staticmethod
    def _builtin_permission_key(name: str, arguments: dict) -> Optional[str]:
        """
        需要审批的内置工具 → 权限键；不需要审批则返回 None。

        判据是工具自己声明的 security_level，而不是硬编码工具名 —— 以后再加
        任何 CODE_EXEC 级别的工具，会自动被这道闸门拦住。

        为什么不是直接用工具名：`execute_code` 开不开网络是两种不同的风险，
        用户点「始终允许跑代码」不该顺带把「跑代码 + 联网」也一起放行，所以
        联网那次用独立的权限键 `execute_code:network` 单独申请。
        """
        from src.services.tools import ToolSecurityLevel, get_tool_executor

        tool = get_tool_executor().get(name)
        if tool is None or tool.security_level != ToolSecurityLevel.CODE_EXEC:
            return None

        if arguments.get("allow_network"):
            return f"{name}:network"
        return name

    async def execute_tool(
        self,
        name: str,
        arguments: dict,
        call_id: Optional[str] = None,
    ) -> ToolCallResult:
        """Execute a single tool call

        Args:
            name: Tool name (e.g., "search", "exec", or MCP tool name)
            arguments: Tool arguments
            call_id: Optional call ID (generated if not provided)

        Returns:
            ToolCallResult with execution result or error
        """
        if call_id is None:
            call_id = f"call_{uuid.uuid4().hex[:16]}"

        if blocked := self._disabled_tool(name, call_id):
            return blocked
        logger.info(f"[ToolExecutionPipeline] Executing tool: {name} (call_id={call_id})")

        # 解析工具名称获取 server_name 和 tool_name（用于权限检查）
        server_name = None
        tool_name = None
        if is_mcp_tool_name(name):
            try:
                server_token, tool_token = parse_mcp_tool_name(name)
                # 尝试还原原始服务器名称
                server_name = self._resolve_server_name(server_token)
                tool_name = tool_token
            except ValueError:
                pass

        # 内置的代码执行类工具走同一道闸门（伪 server 名 "builtin"）。
        # 在此之前，非 mcp__ 前缀的内置工具是**完全绕过审批**的 —— 包括
        # execute_code —— 这既是漏洞也是 XML 工具链路上的实际风险。
        if server_name is None and not is_mcp_tool_name(name):
            try:
                builtin_key = self._builtin_permission_key(name, arguments)
            except Exception:
                logger.exception("无法确认内置工具权限，停止调用 %s", name)
                return ToolCallResult(
                    call_id=call_id, tool_name=name, is_error=True,
                    result="Error: 无法读取工具权限，未执行工具。",
                )
            if builtin_key:
                server_name = BUILTIN_SERVER
                tool_name = builtin_key

        # 权限检查（MCP 工具 + 内置的代码执行类工具）
        if server_name and tool_name:
            permission_manager = get_permission_manager()

            # 检查是否被禁止
            if permission_manager.is_denied(server_name, tool_name):
                error_msg = f"Tool {server_name}/{tool_name} is denied by permission policy"
                logger.warning(f"[ToolExecutionPipeline] {error_msg}")
                return ToolCallResult(
                    call_id=call_id,
                    tool_name=name,
                    result=f"Error: {error_msg}",
                    is_error=True,
                )

            # 检查是否需要审批
            if permission_manager.requires_approval(server_name, tool_name):
                logger.info(f"[ToolExecutionPipeline] Tool requires approval: {server_name}/{tool_name}")
                approval_request = await permission_manager.request_approval(
                    server_name, tool_name, arguments
                )
                return ToolCallResult(
                    call_id=call_id,
                    tool_name=name,
                    result=f"Tool {server_name}/{tool_name} requires approval before execution",
                    is_error=False,
                    pending_approval=True,
                    approval_request_id=approval_request.id,
                    approval_server=server_name,
                    approval_tool=tool_name,
                )

        try:
            result_str, builtin_error = await self._dispatch(name, arguments, call_id)

            # Track result in history
            self._results_history.append((call_id, name, result_str))

            return ToolCallResult(
                call_id=call_id,
                tool_name=name,
                result=result_str,
                is_error=builtin_error,
            )

        except Exception as e:
            error_str = f"Error: {str(e)}"
            logger.error(f"[ToolExecutionPipeline] Tool execution failed: {name}: {e}")

            # Track error in history
            self._results_history.append((call_id, name, error_str))

            return ToolCallResult(
                call_id=call_id,
                tool_name=name,
                result=error_str,
                is_error=True,
            )

    async def _dispatch(self, name: str, arguments: dict, call_id: str) -> tuple[str, bool]:
        """
        把工具调用路由到实际执行方，返回 (结果字符串, 是否失败)。

        execute_tool 与 execute_approved_tool 共用这一份路由。以前两边各写了
        一套，execute_approved_tool 那份漏掉了内置工具/知识库/联网搜索分支 ——
        结果就是「审批通过之后」反而把内置工具发给了 MCP manager 执行失败。
        路由只留一处，就不会再漂移。
        """
        # 内置工具执行失败（如域名被拦截）时标记 is_error，避免前端把失败渲染成成功
        if name in ("search", "exec"):
            # Hub tools
            if self._hub is None:
                raise ValueError("Hub server not available for search/exec tools")
            result = await self._hub.call_tool(name, arguments)
            return (
                json.dumps(result, ensure_ascii=False) if isinstance(result, dict) else str(result),
                False,
            )

        if name == "knowledge_search" and self._kb_tool_ids:
            # Knowledge base search tool
            from src.services.kb_tool import execute_kb_search
            result_str = await execute_kb_search(
                knowledge_base_ids=self._kb_tool_ids,
                query=arguments.get("query", ""),
                top_k=arguments.get("top_k", 5),
            )
            return result_str, False

        if name == "web_search":
            # 内置联网搜索工具（经 GovernedToolExecutor：域名白名单/重复检测/审计；
            # session_tracking=False：chat 无 start_session 生命周期，
            # 不参与管道会话预算，循环防护由 LLM 工具循环轮数上限承担）
            from src.services.tools import get_tool_executor
            ws_result = await get_tool_executor().execute(
                "web_search", agent_role="coordinator", session_tracking=False, **arguments
            )
            return json.dumps(ws_result.to_dict(), ensure_ascii=False), not ws_result.success

        if not name.startswith("mcp__") and self._is_builtin_tool(name):
            # 其他内置工具（Skill 绑定的 toolIds 注入，如 search_papers_s2/query_knowledge，
            # 以及经审批闸门放行的 execute_code / run_skill_script）
            from src.services.tools import get_tool_executor
            bt_result = await get_tool_executor().execute(
                name, agent_role="coordinator", session_tracking=False, **arguments
            )
            return json.dumps(bt_result.to_dict(), ensure_ascii=False), not bt_result.success

        # Regular MCP tools
        result = await self._manager.call_tool(name, arguments, call_id)
        return (
            json.dumps(result, ensure_ascii=False) if isinstance(result, dict) else str(result),
            False,
        )

    def _resolve_server_name(self, server_token: str) -> str:
        """Resolve camelCase server token back to the configured server name."""
        for server in self._manager.list_servers():
            name = server.get("name", "")
            if to_camel_case(name) == server_token:
                return name
        return server_token

    async def execute_approved_tool(
        self,
        name: str,
        arguments: dict,
        call_id: Optional[str] = None,
    ) -> ToolCallResult:
        """Execute a tool that has been approved (skip permission check)

        Args:
            name: Tool name
            arguments: Tool arguments
            call_id: Optional call ID

        Returns:
            ToolCallResult with execution result or error
        """
        if call_id is None:
            call_id = f"call_{uuid.uuid4().hex[:16]}"

        if blocked := self._disabled_tool(name, call_id):
            return blocked
        logger.info(f"[ToolExecutionPipeline] Executing approved tool: {name} (call_id={call_id})")

        try:
            # 与 execute_tool 共用同一份路由，只是跳过权限检查
            result_str, builtin_error = await self._dispatch(name, arguments, call_id)

            self._results_history.append((call_id, name, result_str))

            return ToolCallResult(
                call_id=call_id,
                tool_name=name,
                result=result_str,
                is_error=builtin_error,
            )

        except Exception as e:
            error_str = f"Error: {str(e)}"
            logger.error(f"[ToolExecutionPipeline] Approved tool execution failed: {name}: {e}")
            self._results_history.append((call_id, name, error_str))

            return ToolCallResult(
                call_id=call_id,
                tool_name=name,
                result=error_str,
                is_error=True,
            )

    def truncate_result(self, result: str, max_length: int = 500) -> str:
        """Truncate result for display/event emission

        Args:
            result: Full result string
            max_length: Maximum length

        Returns:
            Truncated result with "..." suffix if needed
        """
        if len(result) <= max_length:
            return result
        return result[:max_length] + "..."


__all__ = [
    "ToolCallResult",
    "ToolExecutionPipeline",
]
