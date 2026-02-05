"""MCP Hub Server - 聚合所有活跃 MCP 服务器的元服务

Hub Server 提供两个元工具：
- search: 通过关键词搜索可用工具，返回 JS 函数签名
- exec: 执行 JavaScript 代码调用发现的工具

这是 Cherry Studio MCP Hub 模式的 Python 实现。
"""

from .types import (
    MCPMode,
    HubTool,
    SearchResult,
    ExecOutput,
)
from .server import HubServer
from .runtime import ProgressEvent, ProgressCallback
from .generator import generate_tool_function, generate_tools_code
from .search import search_tools
from .prompts import HUB_SYSTEM_PROMPT_BASE, get_hub_system_prompt

__all__ = [
    # 类型
    "MCPMode",
    "HubTool",
    "SearchResult",
    "ExecOutput",
    "ProgressEvent",
    "ProgressCallback",
    # 核心类
    "HubServer",
    # 函数
    "generate_tool_function",
    "generate_tools_code",
    "search_tools",
    # 常量
    "HUB_SYSTEM_PROMPT_BASE",
    "get_hub_system_prompt",
]
