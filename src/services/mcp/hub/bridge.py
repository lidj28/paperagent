"""MCP Hub Tool Bridge - 工具调用桥接

桥接 Hub Runtime 的工具调用到 MCP Manager。
维护函数名 → (server_name, tool_name) 的映射。
支持权限审批流程。
"""

import logging
import uuid
from typing import TYPE_CHECKING, Any, Callable, Optional

from .types import HubTool
from ..naming import generate_mcp_tool_name, to_camel_case
from ..permissions import get_permission_manager

if TYPE_CHECKING:
    from ..manager import MCPServerManager

logger = logging.getLogger(__name__)

# 审批请求回调类型：(request_id, server_name, tool_name, arguments) -> None
ApprovalRequestCallback = Callable[[str, str, str, dict], None]


class HubToolBridge:
    """Hub 工具调用桥接器

    将 Hub Runtime 中的 JavaScript 函数调用
    映射到实际的 MCP 工具调用。
    支持权限审批流程。
    """

    # 默认审批等待超时（秒）
    DEFAULT_APPROVAL_TIMEOUT = 60

    def __init__(self, manager: "MCPServerManager"):
        """初始化桥接器

        Args:
            manager: MCP Server Manager 实例
        """
        self._manager = manager
        # 函数名 → (server_name, tool_name) 映射
        self._tool_map: dict[str, tuple[str, str]] = {}
        # 审批请求回调
        self._approval_callback: Optional[ApprovalRequestCallback] = None
        # 审批超时
        self._approval_timeout: float = self.DEFAULT_APPROVAL_TIMEOUT

    def set_approval_callback(
        self,
        callback: Optional[ApprovalRequestCallback],
        timeout: float = DEFAULT_APPROVAL_TIMEOUT
    ) -> None:
        """设置审批请求回调

        当工具需要审批时，此回调会被调用，允许调用方发送 SSE 事件通知前端。

        Args:
            callback: 回调函数 (request_id, server_name, tool_name, arguments) -> None
            timeout: 审批等待超时时间（秒）
        """
        self._approval_callback = callback
        self._approval_timeout = timeout
        logger.debug(f"[Hub Bridge] Approval callback set, timeout={timeout}s")

    def sync_tool_map(self, tools: list[HubTool]) -> None:
        """同步工具映射

        Args:
            tools: 当前可用的 HubTool 列表
        """
        self._tool_map.clear()
        for tool in tools:
            self._tool_map[tool.function_name] = (tool.server_name, tool.tool_name)

        logger.debug(f"[Hub Bridge] Synced {len(self._tool_map)} tools")

    def clear_tool_map(self) -> None:
        """清空工具映射"""
        self._tool_map.clear()

    async def call_tool(self, function_name: str, params: dict, call_id: Optional[str] = None) -> Any:
        """调用 MCP 工具

        Args:
            function_name: JavaScript 函数名（如 playwright_browserSnapshot）
            params: 调用参数
            call_id: 可选的调用 ID（用于取消）

        Returns:
            工具执行结果

        Raises:
            ValueError: 未知的函数名
            PermissionError: 权限被拒绝
            Exception: 工具执行错误
        """
        # 查找映射
        mapping = self._tool_map.get(function_name)
        if not mapping:
            logger.warning(f"[Hub Bridge] Tool not found, refreshing map: {function_name}")
            await self._refresh_tool_map()
            mapping = self._tool_map.get(function_name)
            if not mapping:
                raise ValueError(f"Unknown tool function: {function_name}")

        server_name, tool_name = mapping

        # 权限检查（使用 camelCase 名称匹配配置）
        permission_manager = get_permission_manager()
        tool_name_camel = to_camel_case(tool_name)

        if permission_manager.is_denied(server_name, tool_name_camel):
            raise PermissionError(
                f"Tool {server_name}/{tool_name} is denied by permission policy"
            )

        if permission_manager.requires_approval(server_name, tool_name_camel):
            # 需要审批 - 创建审批请求并等待
            logger.info(f"[Hub Bridge] Tool requires approval: {server_name}/{tool_name}")

            # 生成调用 ID（如果没有）
            if not call_id:
                call_id = f"hub_{uuid.uuid4().hex[:16]}"

            # 创建审批请求
            approval_request = await permission_manager.request_approval(
                server_name, tool_name_camel, params
            )

            # 通知调用方（发送 SSE 事件）
            if self._approval_callback:
                try:
                    self._approval_callback(
                        approval_request.id,
                        server_name,
                        tool_name_camel,
                        params
                    )
                except Exception as e:
                    logger.error(f"[Hub Bridge] Approval callback error: {e}")

            # 等待审批结果
            logger.info(f"[Hub Bridge] Waiting for approval: {approval_request.id} (timeout={self._approval_timeout}s)")
            approved = await permission_manager.wait_for_approval(
                approval_request.id,
                timeout=self._approval_timeout
            )

            if not approved:
                # 审批被拒绝或超时
                request = permission_manager.get_request(approval_request.id)
                if request and request.reject_reason:
                    raise PermissionError(
                        f"Tool {server_name}/{tool_name} was rejected: {request.reject_reason}"
                    )
                else:
                    raise PermissionError(
                        f"Tool {server_name}/{tool_name} approval timed out or was rejected"
                    )

            logger.info(f"[Hub Bridge] Tool approved, continuing execution: {server_name}/{tool_name}")

        logger.info(
            f"[Hub Bridge] Calling tool: {function_name} -> "
            f"{server_name}/{tool_name} with params: {params}"
        )

        # 构造 MCP 工具名（使用标准命名规范 mcp__{server}__{tool}）
        mcp_tool_name = generate_mcp_tool_name(server_name, tool_name)

        # 调用实际的 MCP 工具
        try:
            result = await self._manager.call_tool(mcp_tool_name, params, call_id=call_id)
            logger.debug(f"[Hub Bridge] Tool result: {str(result)[:200]}...")
            return result
        except Exception as e:
            logger.error(f"[Hub Bridge] Tool call failed: {e}")
            raise

    def get_tool_info(self, function_name: str) -> Optional[tuple[str, str]]:
        """获取工具信息

        Args:
            function_name: JavaScript 函数名

        Returns:
            (server_name, tool_name) 或 None
        """
        return self._tool_map.get(function_name)

    async def _refresh_tool_map(self) -> None:
        """刷新工具映射（用于处理工具变更）"""
        try:
            from .generator import generate_tool_function

            tools = await self._manager.get_all_active_tools()
            existing_names: set[str] = set()
            hub_tools = [generate_tool_function(tool, existing_names) for tool in tools]
            self.sync_tool_map(hub_tools)
            logger.debug(f"[Hub Bridge] Refreshed tool map: {len(hub_tools)} tools")
        except Exception as e:
            logger.error(f"[Hub Bridge] Failed to refresh tool map: {e}")


__all__ = ["HubToolBridge", "ApprovalRequestCallback"]
