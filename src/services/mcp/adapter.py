"""MCP 工具适配器

将 MCP 工具适配为系统 Tool 基类，使 MCP 工具能够
与现有工具系统无缝集成。

工具命名格式: mcp__{server}__{tool} (对齐 Cherry Studio)
"""

import logging
import time
from typing import TYPE_CHECKING, Any, Optional, Set

from src.services.mcp.naming import (
    generate_mcp_tool_name,
    MCP_PREFIX,
    MCP_DELIMITER,
)
from src.services.mcp.telemetry import get_mcp_telemetry, SpanStatus
from src.services.mcp.cancellation import (
    get_task_manager,
    CancellationError,
)
from src.services.tools import (
    Tool,
    ToolCategory,
    ToolParameter,
    ToolResult,
    ToolSecurityLevel,
)

if TYPE_CHECKING:
    from src.services.mcp.client import MCPClient, MCPToolDefinition

logger = logging.getLogger(__name__)


# MCP 工具类别映射
MCP_CATEGORY_MAPPING: dict[str, ToolCategory] = {
    "browser": ToolCategory.WEB,
    "web": ToolCategory.WEB,
    "search": ToolCategory.SEARCH,
    "filesystem": ToolCategory.DATA,
    "code": ToolCategory.CODE,
    "database": ToolCategory.DATA,
    "knowledge": ToolCategory.KNOWLEDGE,
}


class MCPToolAdapter(Tool):
    """将 MCP 工具适配为系统 Tool 基类

    特点:
    - 自动从 MCP 工具定义生成 ToolParameter
    - 命名格式: mcp__{server}__{tool} (对齐 Cherry Studio)
    - 默认为 NETWORK 安全级别
    - 支持异步执行
    """

    def __init__(
        self,
        mcp_tool: "MCPToolDefinition",
        client: "MCPClient",
        server_name: str,
        category: Optional[ToolCategory] = None,
        security_level: Optional[ToolSecurityLevel] = None,
        existing_names: Optional[Set[str]] = None,
    ):
        """初始化 MCP 工具适配器

        Args:
            mcp_tool: MCP 工具定义
            client: MCP 客户端引用
            server_name: 所属 Server 名称
            category: 工具类别 (默认自动推断)
            security_level: 安全级别 (默认 NETWORK)
            existing_names: 已存在的工具名集合 (用于碰撞检测)
        """
        # 保存原始信息
        self._mcp_tool = mcp_tool
        self._client = client
        self._server_name = server_name
        self._original_name = mcp_tool.name
        self._raw_input_schema = mcp_tool.input_schema or {}

        # 从 MCP 工具定义构造 Tool 参数
        parameters = self._convert_schema(mcp_tool.input_schema)

        # 推断类别
        if category is None:
            category = self._infer_category(mcp_tool.name, server_name)

        # 默认安全级别为 NETWORK
        if security_level is None:
            security_level = ToolSecurityLevel.NETWORK

        # 生成工具名称 (mcp__{server}__{tool} 格式)
        tool_name = generate_mcp_tool_name(
            server_name, mcp_tool.name, existing_names
        )

        # 调用父类初始化
        super().__init__(
            name=tool_name,
            description=mcp_tool.description or f"MCP tool from {server_name}",
            category=category,
            parameters=parameters,
            security_level=security_level,
        )

    @property
    def server_name(self) -> str:
        """所属 Server 名称"""
        return self._server_name

    @property
    def original_name(self) -> str:
        """原始工具名称"""
        return self._original_name

    async def execute(self, *, _task_id: Optional[str] = None, **kwargs) -> ToolResult:
        """执行 MCP 工具调用

        支持取消和遥测追踪。
        """
        start_time = time.time()

        # 创建任务（可取消）
        task_manager = get_task_manager()
        task = await task_manager.create_task(
            tool_name=self._original_name,
            server_name=self._server_name,
            arguments=kwargs,
            task_id=_task_id,
        )
        task.start()

        # 创建遥测 Span
        telemetry = get_mcp_telemetry()
        span = telemetry.start_span(
            tool_name=self._original_name,
            server_name=self._server_name,
            arguments=kwargs,
            metadata={"task_id": task.id},
        )

        try:
            logger.info(
                f"Calling MCP tool {self._server_name}/{self._original_name} "
                f"with args: {kwargs} [task={task.id}]"
            )

            # 使用可取消的执行方式
            result = await task_manager.run_with_cancellation(
                self._client.call_tool(self._original_name, kwargs),
                task.token,
            )

            execution_time = time.time() - start_time
            self._call_count += 1
            self._total_time += execution_time

            # 标记任务完成
            task.complete(result)

            # 完成 Span - 成功
            span.finish(SpanStatus.SUCCESS, result)

            logger.info(
                f"MCP tool {self._server_name}/{self._original_name} "
                f"completed in {execution_time:.2f}s"
            )

            return ToolResult(
                success=True,
                data=result,
                execution_time=execution_time,
                metadata={
                    "server": self._server_name,
                    "tool": self._original_name,
                    "span_id": span.id,
                    "task_id": task.id,
                },
            )

        except CancellationError as e:
            execution_time = time.time() - start_time

            # 完成 Span - 取消
            span.finish(SpanStatus.CANCELLED, error=str(e))

            logger.warning(
                f"MCP tool {self._server_name}/{self._original_name} "
                f"cancelled: {e}"
            )

            return ToolResult(
                success=False,
                data=None,
                error=f"Cancelled: {e}",
                execution_time=execution_time,
                metadata={
                    "server": self._server_name,
                    "tool": self._original_name,
                    "span_id": span.id,
                    "task_id": task.id,
                    "cancelled": True,
                },
            )

        except Exception as e:
            execution_time = time.time() - start_time

            # Check if this is a connection error - try auto-reconnect
            from src.services.mcp.client import MCPConnectionError
            if isinstance(e, MCPConnectionError) or not self._client.is_connected:
                logger.warning(
                    f"MCP tool {self._server_name}/{self._original_name} "
                    f"connection lost, attempting auto-reconnect..."
                )
                try:
                    from src.services.mcp.manager import get_mcp_manager
                    manager = get_mcp_manager()
                    reconnected = await manager._try_auto_reconnect(self._server_name)
                    if reconnected:
                        # Update client reference to the new one
                        new_client = manager._clients.get(self._server_name)
                        if new_client:
                            self._client = new_client
                            # Retry the tool call
                            logger.info(f"Retrying tool call after reconnect: {self._original_name}")
                            retry_result = await task_manager.run_with_cancellation(
                                self._client.call_tool(self._original_name, kwargs),
                                task.token,
                            )
                            task.complete(retry_result)
                            span.finish(SpanStatus.SUCCESS, retry_result)
                            return ToolResult(
                                success=True,
                                data=retry_result,
                                execution_time=time.time() - start_time,
                                metadata={
                                    "server": self._server_name,
                                    "tool": self._original_name,
                                    "span_id": span.id,
                                    "task_id": task.id,
                                    "reconnected": True,
                                },
                            )
                except Exception as retry_err:
                    logger.error(f"Auto-reconnect retry failed: {retry_err}")

            # 标记任务失败
            task.fail(str(e))

            # 完成 Span - 错误
            span.finish(SpanStatus.ERROR, error=str(e))

            logger.error(
                f"MCP tool {self._server_name}/{self._original_name} "
                f"failed: {e}"
            )

            return ToolResult(
                success=False,
                data=None,
                error=str(e),
                execution_time=execution_time,
                metadata={
                    "server": self._server_name,
                    "tool": self._original_name,
                    "span_id": span.id,
                    "task_id": task.id,
                },
            )

    def _convert_schema(self, json_schema: dict) -> list[ToolParameter]:
        """将 JSON Schema 转换为 ToolParameter 列表

        支持的 JSON Schema 类型:
        - string, number, integer, boolean, array, object
        """
        parameters = []

        if not json_schema:
            return parameters

        properties = json_schema.get("properties", {})
        required_fields = set(json_schema.get("required", []))

        for prop_name, prop_schema in properties.items():
            # 获取类型
            prop_type = prop_schema.get("type", "string")

            # 处理 integer -> number
            if prop_type == "integer":
                prop_type = "number"

            param = ToolParameter(
                name=prop_name,
                type=prop_type,
                description=prop_schema.get("description", ""),
                required=prop_name in required_fields,
                enum=prop_schema.get("enum"),
                default=prop_schema.get("default"),
            )
            parameters.append(param)

        return parameters

    def _infer_category(self, tool_name: str, server_name: str) -> ToolCategory:
        """从工具名称和 Server 名称推断类别"""
        # 先尝试从 Server 名称推断
        server_lower = server_name.lower()
        for keyword, category in MCP_CATEGORY_MAPPING.items():
            if keyword in server_lower:
                return category

        # 再尝试从工具名称推断
        tool_lower = tool_name.lower()
        for keyword, category in MCP_CATEGORY_MAPPING.items():
            if keyword in tool_lower:
                return category

        # 默认为 WEB 类别 (因为 MCP 通常涉及外部服务)
        return ToolCategory.WEB

    def to_dict(self) -> dict:
        """转换为字典表示"""
        return {
            "name": self.name,
            "original_name": self._original_name,
            "server": self._server_name,
            "description": self.description,
            "category": self.category.value,
            "security_level": self.security_level.value,
            "inputSchema": self._raw_input_schema,
            "parameters": [
                {
                    "name": p.name,
                    "type": p.type,
                    "description": p.description,
                    "required": p.required,
                }
                for p in self.parameters
            ],
            "stats": self.get_stats(),
        }

    def to_claude_tool_schema(self) -> dict:
        """转换为 Claude API 工具定义格式

        返回符合 Anthropic Claude API 工具定义的字典:
        {
            "name": "tool_name",
            "description": "Tool description",
            "input_schema": {
                "type": "object",
                "properties": {...},
                "required": [...]
            }
        }
        """
        return {
            "name": self.name,
            "description": self.description or f"MCP tool from {self._server_name}",
            "input_schema": self._raw_input_schema,
        }
