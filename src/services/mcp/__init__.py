"""MCP (Model Context Protocol) 自定义系统

支持用户配置和管理自定义 MCP Server，
自动发现并注册 MCP 工具到现有工具系统。
"""

from src.services.mcp.config import MCPServerConfig, MCPConfig
from src.services.mcp.client import MCPClient
from src.services.mcp.adapter import MCPToolAdapter
from src.services.mcp.manager import MCPServerManager, get_mcp_manager

__all__ = [
    "MCPServerConfig",
    "MCPConfig",
    "MCPClient",
    "MCPToolAdapter",
    "MCPServerManager",
    "get_mcp_manager",
]
