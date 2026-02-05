"""MCP Server 注册表

提供常用 MCP Server 的预定义配置，支持一键安装。

参考 Cherry Studio 和 Anthropic 官方 MCP Servers。
"""

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


class ServerCategory(Enum):
    """Server 分类"""
    BROWSER = "browser"           # 浏览器自动化
    FILESYSTEM = "filesystem"     # 文件系统
    DATABASE = "database"         # 数据库
    SEARCH = "search"             # 搜索引擎
    PRODUCTIVITY = "productivity" # 生产力工具
    DEVELOPMENT = "development"   # 开发工具
    AI = "ai"                     # AI 服务
    UTILITY = "utility"           # 通用工具
    CUSTOM = "custom"             # 自定义


@dataclass
class RegistryEntry:
    """注册表条目"""

    id: str                                    # 唯一标识
    name: str                                  # 显示名称
    description: str                           # 描述
    command: str                               # 启动命令
    args: list[str] = field(default_factory=list)  # 命令参数
    env: dict[str, str] = field(default_factory=dict)  # 环境变量（模板）
    category: ServerCategory = ServerCategory.UTILITY
    verified: bool = False                     # 是否官方验证
    homepage: Optional[str] = None             # 主页链接
    repository: Optional[str] = None           # 代码仓库
    requires_config: bool = False              # 是否需要额外配置
    config_hints: dict[str, str] = field(default_factory=dict)  # 配置提示
    tags: list[str] = field(default_factory=list)  # 标签
    icon: Optional[str] = None                 # 图标 URL 或 emoji

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "command": self.command,
            "args": self.args,
            "env": self.env,
            "category": self.category.value,
            "verified": self.verified,
            "homepage": self.homepage,
            "repository": self.repository,
            "requires_config": self.requires_config,
            "config_hints": self.config_hints,
            "tags": self.tags,
            "icon": self.icon,
        }


# ============ 预定义 MCP Server 注册表 ============

MCP_REGISTRY: list[RegistryEntry] = [
    # ========== Browser ==========
    RegistryEntry(
        id="playwright",
        name="Playwright MCP",
        description="Browser automation with Playwright. Supports screenshots, navigation, clicks, form filling, and more.",
        command="npx",
        args=["-y", "@playwright/mcp"],
        category=ServerCategory.BROWSER,
        verified=True,
        homepage="https://github.com/microsoft/playwright-mcp",
        repository="https://github.com/microsoft/playwright-mcp",
        tags=["browser", "automation", "testing", "screenshot"],
        icon="🎭",
    ),

    # ========== Filesystem ==========
    RegistryEntry(
        id="filesystem",
        name="Filesystem MCP",
        description="File system operations: read, write, list, search files and directories.",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-filesystem", "${ALLOWED_PATHS}"],
        env={"ALLOWED_PATHS": ""},
        category=ServerCategory.FILESYSTEM,
        verified=True,
        homepage="https://github.com/modelcontextprotocol/servers",
        requires_config=True,
        config_hints={
            "ALLOWED_PATHS": "Comma-separated list of allowed directory paths (e.g., /home/user/projects,/tmp)"
        },
        tags=["files", "filesystem", "read", "write"],
        icon="📁",
    ),

    # ========== Database ==========
    RegistryEntry(
        id="sqlite",
        name="SQLite MCP",
        description="SQLite database operations: query, insert, update, delete. (Requires Python/uvx)",
        command="uvx",
        args=["mcp-server-sqlite", "--db-path", "${DB_PATH}"],
        env={"DB_PATH": ""},
        category=ServerCategory.DATABASE,
        verified=True,
        homepage="https://github.com/modelcontextprotocol/servers",
        requires_config=True,
        config_hints={
            "DB_PATH": "Path to SQLite database file (e.g., /path/to/database.db)"
        },
        tags=["database", "sqlite", "sql", "query"],
        icon="🗄️",
    ),
    RegistryEntry(
        id="postgres",
        name="PostgreSQL MCP",
        description="PostgreSQL database operations with full SQL support.",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-postgres", "${POSTGRES_URL}"],
        env={"POSTGRES_URL": ""},
        category=ServerCategory.DATABASE,
        verified=True,
        homepage="https://github.com/modelcontextprotocol/servers",
        requires_config=True,
        config_hints={
            "POSTGRES_URL": "PostgreSQL connection URL (e.g., postgresql://user:pass@localhost:5432/dbname)"
        },
        tags=["database", "postgres", "postgresql", "sql"],
        icon="🐘",
    ),

    # ========== Search ==========
    RegistryEntry(
        id="brave-search",
        name="Brave Search MCP",
        description="Web search using Brave Search API. Privacy-focused search engine.",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-brave-search"],
        env={"BRAVE_API_KEY": ""},
        category=ServerCategory.SEARCH,
        verified=True,
        homepage="https://github.com/modelcontextprotocol/servers",
        requires_config=True,
        config_hints={
            "BRAVE_API_KEY": "Brave Search API key (get from https://brave.com/search/api/)"
        },
        tags=["search", "web", "brave", "privacy"],
        icon="🦁",
    ),
    RegistryEntry(
        id="tavily",
        name="Tavily Search MCP",
        description="AI-optimized search API with structured results.",
        command="npx",
        args=["-y", "tavily-mcp"],
        env={"TAVILY_API_KEY": ""},
        category=ServerCategory.SEARCH,
        requires_config=True,
        config_hints={
            "TAVILY_API_KEY": "Tavily API key (get from https://tavily.com/)"
        },
        tags=["search", "web", "ai", "tavily"],
        icon="🔍",
    ),

    # ========== Productivity ==========
    RegistryEntry(
        id="slack",
        name="Slack MCP",
        description="Slack integration: send messages, read channels, manage workspace.",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-slack"],
        env={"SLACK_BOT_TOKEN": "", "SLACK_TEAM_ID": ""},
        category=ServerCategory.PRODUCTIVITY,
        verified=True,
        homepage="https://github.com/modelcontextprotocol/servers",
        requires_config=True,
        config_hints={
            "SLACK_BOT_TOKEN": "Slack Bot OAuth token (xoxb-...)",
            "SLACK_TEAM_ID": "Slack Team/Workspace ID"
        },
        tags=["slack", "messaging", "chat", "team"],
        icon="💬",
    ),
    RegistryEntry(
        id="google-drive",
        name="Google Drive MCP",
        description="Google Drive integration: list, read, search files.",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-gdrive"],
        env={"GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": ""},
        category=ServerCategory.PRODUCTIVITY,
        verified=True,
        homepage="https://github.com/modelcontextprotocol/servers",
        requires_config=True,
        config_hints={
            "GOOGLE_CLIENT_ID": "Google OAuth Client ID",
            "GOOGLE_CLIENT_SECRET": "Google OAuth Client Secret"
        },
        tags=["google", "drive", "files", "cloud"],
        icon="📂",
    ),

    # ========== Development ==========
    RegistryEntry(
        id="github",
        name="GitHub MCP",
        description="GitHub integration: repos, issues, PRs, code search.",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-github"],
        env={"GITHUB_TOKEN": ""},
        category=ServerCategory.DEVELOPMENT,
        verified=True,
        homepage="https://github.com/modelcontextprotocol/servers",
        requires_config=True,
        config_hints={
            "GITHUB_TOKEN": "GitHub Personal Access Token with repo scope"
        },
        tags=["github", "git", "code", "repository"],
        icon="🐙",
    ),
    RegistryEntry(
        id="gitlab",
        name="GitLab MCP",
        description="GitLab integration: projects, issues, merge requests.",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-gitlab"],
        env={"GITLAB_TOKEN": "", "GITLAB_URL": "https://gitlab.com"},
        category=ServerCategory.DEVELOPMENT,
        verified=True,
        homepage="https://github.com/modelcontextprotocol/servers",
        requires_config=True,
        config_hints={
            "GITLAB_TOKEN": "GitLab Personal Access Token",
            "GITLAB_URL": "GitLab instance URL (default: https://gitlab.com)"
        },
        tags=["gitlab", "git", "code", "repository"],
        icon="🦊",
    ),

    # ========== AI Services ==========
    RegistryEntry(
        id="exa",
        name="Exa Search MCP",
        description="Exa AI-powered semantic search for finding relevant content.",
        command="npx",
        args=["-y", "exa-mcp-server"],
        env={"EXA_API_KEY": ""},
        category=ServerCategory.AI,
        requires_config=True,
        config_hints={
            "EXA_API_KEY": "Exa API key (get from https://exa.ai/)"
        },
        tags=["search", "ai", "semantic", "exa"],
        icon="🔬",
    ),
    RegistryEntry(
        id="sequential-thinking",
        name="Sequential Thinking MCP",
        description="Structured thinking and reasoning tool for complex problem solving.",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-sequential-thinking"],
        category=ServerCategory.AI,
        verified=True,
        homepage="https://github.com/modelcontextprotocol/servers",
        tags=["thinking", "reasoning", "ai", "analysis"],
        icon="🤔",
    ),

    # ========== Utility ==========
    RegistryEntry(
        id="fetch",
        name="Fetch MCP",
        description="HTTP fetch tool for making web requests. (Requires Python/uvx)",
        command="uvx",
        args=["mcp-server-fetch"],
        category=ServerCategory.UTILITY,
        verified=True,
        homepage="https://github.com/modelcontextprotocol/servers",
        tags=["http", "fetch", "web", "api"],
        icon="🌐",
    ),
    RegistryEntry(
        id="memory",
        name="Memory MCP",
        description="Persistent memory/knowledge graph for storing and retrieving information.",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-memory"],
        category=ServerCategory.UTILITY,
        verified=True,
        homepage="https://github.com/modelcontextprotocol/servers",
        tags=["memory", "knowledge", "storage", "graph"],
        icon="🧠",
    ),
    RegistryEntry(
        id="time",
        name="Time MCP",
        description="Time and timezone utilities. (Requires Python/uvx)",
        command="uvx",
        args=["mcp-server-time"],
        category=ServerCategory.UTILITY,
        verified=True,
        homepage="https://github.com/modelcontextprotocol/servers",
        tags=["time", "timezone", "date", "utility"],
        icon="⏰",
    ),
]


class MCPRegistry:
    """MCP Server 注册表管理器"""

    def __init__(self):
        self._entries: dict[str, RegistryEntry] = {
            entry.id: entry for entry in MCP_REGISTRY
        }

    def list_all(self) -> list[RegistryEntry]:
        """列出所有注册表条目"""
        return list(self._entries.values())

    def list_by_category(self, category: ServerCategory) -> list[RegistryEntry]:
        """按分类列出"""
        return [e for e in self._entries.values() if e.category == category]

    def list_verified(self) -> list[RegistryEntry]:
        """列出已验证的条目"""
        return [e for e in self._entries.values() if e.verified]

    def get(self, entry_id: str) -> Optional[RegistryEntry]:
        """获取指定条目"""
        return self._entries.get(entry_id)

    def search(self, query: str) -> list[RegistryEntry]:
        """搜索注册表

        在 name, description, tags 中搜索关键词。
        """
        query = query.lower()
        results = []

        for entry in self._entries.values():
            # 检查名称
            if query in entry.name.lower():
                results.append(entry)
                continue

            # 检查描述
            if query in entry.description.lower():
                results.append(entry)
                continue

            # 检查标签
            if any(query in tag.lower() for tag in entry.tags):
                results.append(entry)
                continue

        return results

    def get_categories(self) -> list[dict]:
        """获取所有分类及其条目数量"""
        category_counts: dict[ServerCategory, int] = {}

        for entry in self._entries.values():
            category_counts[entry.category] = category_counts.get(entry.category, 0) + 1

        return [
            {
                "id": cat.value,
                "name": cat.name.replace("_", " ").title(),
                "count": count,
            }
            for cat, count in sorted(category_counts.items(), key=lambda x: -x[1])
        ]

    def add_custom(self, entry: RegistryEntry) -> bool:
        """添加自定义条目

        Returns:
            True 如果成功添加，False 如果 ID 已存在
        """
        if entry.id in self._entries:
            return False

        self._entries[entry.id] = entry
        logger.info(f"Added custom registry entry: {entry.id}")
        return True

    def remove_custom(self, entry_id: str) -> bool:
        """移除自定义条目（仅能移除非预定义的）

        Returns:
            True 如果成功移除
        """
        # 检查是否是预定义的
        predefined_ids = {e.id for e in MCP_REGISTRY}
        if entry_id in predefined_ids:
            logger.warning(f"Cannot remove predefined entry: {entry_id}")
            return False

        if entry_id in self._entries:
            del self._entries[entry_id]
            logger.info(f"Removed custom registry entry: {entry_id}")
            return True

        return False


# ============ 全局单例 ============

_registry: Optional[MCPRegistry] = None


def get_mcp_registry() -> MCPRegistry:
    """获取全局注册表"""
    global _registry
    if _registry is None:
        _registry = MCPRegistry()
    return _registry


__all__ = [
    "ServerCategory",
    "RegistryEntry",
    "MCPRegistry",
    "MCP_REGISTRY",
    "get_mcp_registry",
]
