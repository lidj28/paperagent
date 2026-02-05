"""Tool Execution Pipeline

Unified tool execution pipeline for both native and XML tool use paths.
Aligned with Cherry Studio's McpToolChunkMiddleware architecture.
"""

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from src.services.mcp.manager import MCPServerManager
    from src.services.mcp.hub.server import HubServer

logger = logging.getLogger(__name__)


@dataclass
class ToolCallRequest:
    """Incoming tool call request"""
    name: str
    arguments: dict
    call_id: str = field(default_factory=lambda: f"call_{uuid.uuid4().hex[:16]}")


@dataclass
class ToolCallResult:
    """Tool call execution result"""
    call_id: str
    tool_name: str
    result: str
    is_error: bool = False

    def to_dict(self) -> dict:
        """Convert to dict for event emission"""
        return {
            "call_id": self.call_id,
            "tool": self.tool_name,
            "result": self.result,
            "is_error": self.is_error,
        }


class ToolExecutionPipeline:
    """Unified tool execution pipeline (Cherry Studio aligned)

    Provides:
    - Consistent tool execution across native and XML paths
    - Recursion depth limit (MAX_RECURSION_DEPTH)
    - Concurrency control (CONCURRENT_LIMIT)
    - Tool result history tracking

    Usage:
        pipeline = ToolExecutionPipeline(mcp_manager, hub_server)

        # Execute a single tool
        result = await pipeline.execute_tool("search", {"query": "time"}, call_id)

        # Execute batch of tools with concurrency control
        results = await pipeline.execute_batch([
            ToolCallRequest("search", {"query": "time"}),
            ToolCallRequest("exec", {"code": "..."}),
        ])

        # Check depth limit before next round
        if pipeline.check_depth():
            pipeline.increment_depth()
            # Continue tool loop...
    """

    MAX_RECURSION_DEPTH = 20
    CONCURRENT_LIMIT = 5

    def __init__(
        self,
        mcp_manager: "MCPServerManager",
        hub_server: Optional["HubServer"] = None,
        max_depth: int = MAX_RECURSION_DEPTH,
        concurrent_limit: int = CONCURRENT_LIMIT,
    ):
        self._manager = mcp_manager
        self._hub = hub_server
        self._max_depth = max_depth
        self._concurrent_limit = concurrent_limit
        self._depth = 0
        self._results_history: list[tuple[str, str, str]] = []  # (call_id, name, result)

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

        logger.info(f"[ToolExecutionPipeline] Executing tool: {name} (call_id={call_id})")

        try:
            # Route to appropriate handler
            if name in ("search", "exec"):
                # Hub tools
                if self._hub is None:
                    raise ValueError("Hub server not available for search/exec tools")
                result = await self._hub.call_tool(name, arguments)
                result_str = json.dumps(result, ensure_ascii=False) if isinstance(result, dict) else str(result)
            else:
                # Regular MCP tools
                result = await self._manager.call_tool(name, arguments, call_id)
                result_str = json.dumps(result, ensure_ascii=False) if isinstance(result, dict) else str(result)

            # Track result in history
            self._results_history.append((call_id, name, result_str))

            return ToolCallResult(
                call_id=call_id,
                tool_name=name,
                result=result_str,
                is_error=False,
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

    async def execute_batch(
        self,
        calls: list[ToolCallRequest],
    ) -> list[ToolCallResult]:
        """Execute batch of tool calls with concurrency control

        Args:
            calls: List of ToolCallRequest objects

        Returns:
            List of ToolCallResult objects (in same order as input)
        """
        if not calls:
            return []

        logger.info(f"[ToolExecutionPipeline] Executing batch of {len(calls)} tools (limit={self._concurrent_limit})")

        semaphore = asyncio.Semaphore(self._concurrent_limit)

        async def execute_with_limit(call: ToolCallRequest) -> ToolCallResult:
            async with semaphore:
                return await self.execute_tool(call.name, call.arguments, call.call_id)

        # Execute all calls with concurrency limit
        results = await asyncio.gather(*[execute_with_limit(c) for c in calls])

        return list(results)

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


# Factory function
def create_pipeline(
    mcp_manager: "MCPServerManager",
    hub_server: Optional["HubServer"] = None,
    max_depth: int = ToolExecutionPipeline.MAX_RECURSION_DEPTH,
    concurrent_limit: int = ToolExecutionPipeline.CONCURRENT_LIMIT,
) -> ToolExecutionPipeline:
    """Create a new ToolExecutionPipeline instance

    Args:
        mcp_manager: MCP server manager
        hub_server: Optional hub server for search/exec tools
        max_depth: Maximum recursion depth (default 20)
        concurrent_limit: Maximum concurrent tool calls (default 5)

    Returns:
        New ToolExecutionPipeline instance
    """
    return ToolExecutionPipeline(
        mcp_manager=mcp_manager,
        hub_server=hub_server,
        max_depth=max_depth,
        concurrent_limit=concurrent_limit,
    )


__all__ = [
    "ToolCallRequest",
    "ToolCallResult",
    "ToolExecutionPipeline",
    "create_pipeline",
]
