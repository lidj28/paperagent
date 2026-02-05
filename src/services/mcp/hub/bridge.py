"""MCP Hub Tool Bridge - 工具调用桥接

桥接 Hub Runtime 的工具调用到 MCP Manager。
维护函数名 → (server_name, tool_name) 的映射。
"""

import logging
from typing import TYPE_CHECKING, Any, Optional

from .types import HubTool
from ..naming import generate_mcp_tool_name
from ..permissions import get_permission_manager

if TYPE_CHECKING:
    from ..manager import MCPServerManager

logger = logging.getLogger(__name__)


class HubToolBridge:
    """Hub 工具调用桥接器

    将 Hub Runtime 中的 JavaScript 函数调用
    映射到实际的 MCP 工具调用。
    """

    def __init__(self, manager: "MCPServerManager"):
        """初始化桥接器

        Args:
            manager: MCP Server Manager 实例
        """
        self._manager = manager
        # 函数名 → (server_name, tool_name) 映射
        self._tool_map: dict[str, tuple[str, str]] = {}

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
            PermissionError: 权限被拒绝或需要审批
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

        # 权限检查
        permission_manager = get_permission_manager()
        if permission_manager.is_denied(server_name, tool_name):
            raise PermissionError(
                f"Tool {server_name}/{tool_name} is denied by permission policy"
            )

        if permission_manager.requires_approval(server_name, tool_name):
            # Hub 模式下需要审批的工具无法自动执行
            raise PermissionError(
                f"Tool {server_name}/{tool_name} requires user approval. "
                "Please use the API directly or change permission to 'auto'."
            )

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


__all__ = ["HubToolBridge"]
