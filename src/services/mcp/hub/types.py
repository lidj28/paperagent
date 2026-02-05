"""MCP Hub 类型定义"""

from dataclasses import dataclass, field
from typing import Any, Optional
from enum import Enum


class MCPMode(Enum):
    """MCP 工具模式"""
    AUTO = "auto"      # 仅注入 Hub 工具 + 专用系统提示
    MANUAL = "manual"  # 注入用户选择的 server 工具
    OFF = "off"        # 不注入任何工具


@dataclass
class HubTool:
    """Hub 生成的工具对象

    包含原始 MCP 工具信息和生成的 JavaScript 代码。
    """
    server_id: str           # MCP server 的唯一标识
    server_name: str         # MCP server 名称
    tool_name: str           # 原始工具名称
    function_name: str       # 生成的 JS 函数名 (serverName_toolName, camelCase)
    js_code: str             # JSDoc + async function 声明
    signature: str           # TypeScript 风格参数签名
    returns: str             # TypeScript 风格返回类型
    description: str         # 工具描述
    input_schema: dict       # 输入参数的 JSON Schema
    output_schema: Optional[dict] = None  # 输出参数的 JSON Schema


@dataclass
class SearchResult:
    """搜索结果"""
    tools: str               # 生成的 JS 代码（包含所有匹配工具）
    total: int               # 匹配工具总数


@dataclass
class ExecOutput:
    """执行输出"""
    result: Any = None                           # 执行结果
    logs: Optional[list[str]] = None             # 执行日志
    error: Optional[str] = None                  # 错误信息
    is_error: bool = False                       # 是否出错

    def to_dict(self) -> dict:
        """转换为字典（用于 JSON 序列化）"""
        d = {"result": self.result, "isError": self.is_error}
        if self.logs:
            d["logs"] = self.logs
        if self.error:
            d["error"] = self.error
        return d


# Worker IPC 消息类型

@dataclass
class WorkerExecMessage:
    """发送给 Worker 的执行消息"""
    type: str = "exec"
    code: str = ""
    tools: list[dict] = field(default_factory=list)  # [{functionName: str}]


@dataclass
class WorkerLogMessage:
    """Worker 发来的日志消息"""
    type: str = "log"
    entry: str = ""


@dataclass
class WorkerCallToolMessage:
    """Worker 发来的工具调用消息"""
    type: str = "callTool"
    request_id: str = ""
    function_name: str = ""
    params: dict = field(default_factory=dict)


@dataclass
class WorkerToolResultMessage:
    """发送给 Worker 的工具结果消息"""
    type: str = "toolResult"
    request_id: str = ""
    result: Any = None


@dataclass
class WorkerToolErrorMessage:
    """发送给 Worker 的工具错误消息"""
    type: str = "toolError"
    request_id: str = ""
    error: str = ""


@dataclass
class WorkerResultMessage:
    """Worker 发来的执行结果消息"""
    type: str = "result"
    result: Any = None
    logs: Optional[list[str]] = None


@dataclass
class WorkerErrorMessage:
    """Worker 发来的执行错误消息"""
    type: str = "error"
    error: str = ""
    logs: Optional[list[str]] = None


__all__ = [
    "MCPMode",
    "HubTool",
    "SearchResult",
    "ExecOutput",
    "WorkerExecMessage",
    "WorkerLogMessage",
    "WorkerCallToolMessage",
    "WorkerToolResultMessage",
    "WorkerToolErrorMessage",
    "WorkerResultMessage",
    "WorkerErrorMessage",
]
