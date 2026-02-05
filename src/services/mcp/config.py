"""MCP 配置模型和加载

支持项目级配置 (.mcp.json) 和用户级配置 (~/.paperagent/mcp.json)
"""

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class MCPServerConfig:
    """MCP Server 配置

    支持三种传输类型:
    - stdio: 通过 stdin/stdout 通信 (需要 command + args)
    - sse: 通过 Server-Sent Events 通信 (需要 url)
    - streamable-http: 通过 Streamable HTTP 通信 (需要 url)
    """

    name: str  # 唯一标识
    command: str = ""  # 启动命令 (stdio 模式, 如 "npx", "python", "cmd")
    args: list[str] = field(default_factory=list)  # 命令参数 (stdio 模式)
    description: str = ""  # 描述
    env: dict[str, str] = field(default_factory=dict)  # 环境变量
    transport: str = "stdio"  # 传输类型: stdio | sse | streamable-http
    url: str = ""  # 服务器 URL (sse/streamable-http 模式)
    headers: dict[str, str] = field(default_factory=dict)  # 自定义 HTTP 头 (sse/streamable-http)
    enabled: bool = True  # 是否启用
    timeout: int = 30000  # 超时(ms)
    auto_start: bool = False  # 是否自动启动
    disabled_tools: list[str] = field(default_factory=list)  # 禁用的工具名列表

    @classmethod
    def from_dict(cls, name: str, data: dict) -> "MCPServerConfig":
        """从字典创建配置"""
        return cls(
            name=name,
            command=data.get("command", ""),
            args=data.get("args", []),
            description=data.get("description", ""),
            env=data.get("env", {}),
            transport=data.get("transport", "stdio"),
            url=data.get("url", ""),
            headers=data.get("headers", {}),
            enabled=data.get("enabled", True),
            timeout=data.get("timeout", 30000),
            auto_start=data.get("autoStart", False),
            disabled_tools=data.get("disabledTools", []),
        )

    def to_dict(self) -> dict:
        """转换为字典"""
        result = {
            "transport": self.transport,
            "description": self.description,
            "env": self.env,
            "enabled": self.enabled,
            "timeout": self.timeout,
            "autoStart": self.auto_start,
            "disabledTools": self.disabled_tools,
        }
        if self.transport == "stdio":
            result["command"] = self.command
            result["args"] = self.args
        else:
            result["url"] = self.url
            if self.headers:
                result["headers"] = self.headers
        return result

    def is_tool_disabled(self, tool_name: str) -> bool:
        """检查工具是否被禁用"""
        return tool_name in self.disabled_tools

    def disable_tool(self, tool_name: str) -> bool:
        """禁用指定工具

        Returns:
            True 如果成功禁用，False 如果已经禁用
        """
        if tool_name not in self.disabled_tools:
            self.disabled_tools.append(tool_name)
            return True
        return False

    def enable_tool(self, tool_name: str) -> bool:
        """启用指定工具（从禁用列表移除）

        Returns:
            True 如果成功启用，False 如果本来就没禁用
        """
        if tool_name in self.disabled_tools:
            self.disabled_tools.remove(tool_name)
            return True
        return False

    def resolve_env(self) -> dict[str, str]:
        """解析环境变量 - 支持 ${VAR} 语法引用系统环境变量"""
        resolved = {}
        for key, value in self.env.items():
            if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
                env_var = value[2:-1]
                resolved[key] = os.environ.get(env_var, "")
            else:
                resolved[key] = value
        return resolved


@dataclass
class MCPConfig:
    """MCP 配置集合"""

    servers: dict[str, MCPServerConfig] = field(default_factory=dict)
    _config_path: Optional[Path] = field(default=None, repr=False)

    @classmethod
    def load(cls, config_path: Optional[Path] = None) -> "MCPConfig":
        """加载配置
        
        配置存储位置: {project}/data/mcp.json
        注意: 项目根目录的 .mcp.json 是给 Claude Code 用的，不是给 PaperAgent 用的
        """
        config = cls()

        # 配置文件位置 - 使用项目 data 目录
        if config_path is None:
            # 从代码位置推断项目根目录
            project_root = Path(__file__).parent.parent.parent.parent  # src/services/mcp -> project root
            config_path = project_root / "data" / "mcp.json"

        if config_path.exists():
            try:
                config._load_from_file(config_path)
                logger.info(f"Loaded MCP config from {config_path}")
            except Exception as e:
                logger.warning(f"Failed to load MCP config: {e}")
        else:
            logger.info(f"No MCP config found at {config_path}, starting with empty config")
            # 确保配置目录存在
            config_path.parent.mkdir(parents=True, exist_ok=True)

        # 保存配置文件路径以便后续保存
        config._config_path = config_path

        return config



    def _load_from_file(self, path: Path) -> None:
        """从文件加载配置并合并"""
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        servers_data = data.get("mcpServers", {})
        for name, server_data in servers_data.items():
            # 项目级配置会覆盖用户级配置
            self.servers[name] = MCPServerConfig.from_dict(name, server_data)

    def save(self, path: Optional[Path] = None) -> None:
        """保存配置到文件"""
        if path is None:
            if self._config_path:
                path = self._config_path
            else:
                # 默认保存到项目 data 目录
                project_root = Path(__file__).parent.parent.parent.parent
                path = project_root / "data" / "mcp.json"
            
        data = {
            "mcpServers": {
                name: config.to_dict() for name, config in self.servers.items()
            }
        }

        # 确保目录存在
        path.parent.mkdir(parents=True, exist_ok=True)

        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        logger.info(f"Saved MCP config to {path}")

    def get_server(self, name: str) -> Optional[MCPServerConfig]:
        """获取指定 Server 配置"""
        return self.servers.get(name)

    def add_server(self, config: MCPServerConfig) -> None:
        """添加 Server 配置"""
        self.servers[config.name] = config

    def remove_server(self, name: str) -> bool:
        """移除 Server 配置"""
        if name in self.servers:
            del self.servers[name]
            return True
        return False

    def list_servers(self) -> list[MCPServerConfig]:
        """列出所有 Server 配置"""
        return list(self.servers.values())

    def list_enabled_servers(self) -> list[MCPServerConfig]:
        """列出所有启用的 Server 配置"""
        return [s for s in self.servers.values() if s.enabled]

    def list_auto_start_servers(self) -> list[MCPServerConfig]:
        """列出所有自动启动的 Server 配置"""
        return [s for s in self.servers.values() if s.enabled and s.auto_start]


@dataclass
class MCPSettings:
    """MCP 全局设置

    与前端 McpSettings.vue 对应的设置项
    """

    # Connection settings
    default_timeout: int = 30  # 秒
    max_retries: int = 3
    retry_delay: int = 1000  # 毫秒

    # Trust settings
    trust_mode: str = "prompt"  # "always" | "prompt" | "never"
    trusted_servers: list[str] = field(default_factory=list)

    # Logging settings
    log_level: str = "info"  # "debug" | "info" | "warn" | "error"
    max_log_entries: int = 1000
    persist_logs: bool = False

    # Performance settings
    max_concurrent_calls: int = 5
    cache_tool_results: bool = True
    cache_ttl: int = 300  # 秒

    # Auto-start settings
    auto_start_enabled: bool = True
    auto_start_servers: list[str] = field(default_factory=list)

    _settings_path: Optional[Path] = field(default=None, repr=False)

    @classmethod
    def load(cls, settings_path: Optional[Path] = None) -> "MCPSettings":
        """加载设置

        设置存储位置: {project}/data/mcp_settings.json
        """
        settings = cls()

        if settings_path is None:
            project_root = Path(__file__).parent.parent.parent.parent
            settings_path = project_root / "data" / "mcp_settings.json"

        if settings_path.exists():
            try:
                with open(settings_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                settings = cls.from_dict(data)
                logger.info(f"Loaded MCP settings from {settings_path}")
            except Exception as e:
                logger.warning(f"Failed to load MCP settings: {e}")
        else:
            logger.info(f"No MCP settings found at {settings_path}, using defaults")
            settings_path.parent.mkdir(parents=True, exist_ok=True)

        settings._settings_path = settings_path
        return settings

    @classmethod
    def from_dict(cls, data: dict) -> "MCPSettings":
        """从字典创建设置"""
        return cls(
            default_timeout=data.get("defaultTimeout", 30),
            max_retries=data.get("maxRetries", 3),
            retry_delay=data.get("retryDelay", 1000),
            trust_mode=data.get("trustMode", "prompt"),
            trusted_servers=data.get("trustedServers", []),
            log_level=data.get("logLevel", "info"),
            max_log_entries=data.get("maxLogEntries", 1000),
            persist_logs=data.get("persistLogs", False),
            max_concurrent_calls=data.get("maxConcurrentCalls", 5),
            cache_tool_results=data.get("cacheToolResults", True),
            cache_ttl=data.get("cacheTTL", 300),
            auto_start_enabled=data.get("autoStartEnabled", True),
            auto_start_servers=data.get("autoStartServers", []),
        )

    def to_dict(self) -> dict:
        """转换为字典（前端格式）"""
        return {
            "defaultTimeout": self.default_timeout,
            "maxRetries": self.max_retries,
            "retryDelay": self.retry_delay,
            "trustMode": self.trust_mode,
            "trustedServers": self.trusted_servers,
            "logLevel": self.log_level,
            "maxLogEntries": self.max_log_entries,
            "persistLogs": self.persist_logs,
            "maxConcurrentCalls": self.max_concurrent_calls,
            "cacheToolResults": self.cache_tool_results,
            "cacheTTL": self.cache_ttl,
            "autoStartEnabled": self.auto_start_enabled,
            "autoStartServers": self.auto_start_servers,
        }

    def save(self, path: Optional[Path] = None) -> None:
        """保存设置到文件"""
        if path is None:
            if self._settings_path:
                path = self._settings_path
            else:
                project_root = Path(__file__).parent.parent.parent.parent
                path = project_root / "data" / "mcp_settings.json"

        path.parent.mkdir(parents=True, exist_ok=True)

        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)

        logger.info(f"Saved MCP settings to {path}")


# 全局设置实例（延迟初始化）
_mcp_settings: Optional[MCPSettings] = None


def get_mcp_settings() -> MCPSettings:
    """获取 MCP 设置单例"""
    global _mcp_settings
    if _mcp_settings is None:
        _mcp_settings = MCPSettings.load()
    return _mcp_settings


def reload_mcp_settings() -> MCPSettings:
    """重新加载设置"""
    global _mcp_settings
    _mcp_settings = MCPSettings.load()
    return _mcp_settings


# =============================================================================
# Tool Call Configuration (Cherry Studio Alignment)
# =============================================================================


@dataclass
class ToolCallConfig:
    """Unified tool call configuration

    Centralizes all tool-related settings into a single config object,
    aligned with Cherry Studio's plugin-style configuration.

    Usage:
        config = ToolCallConfig(mode='auto', debug_show_raw_output=True)
        pipeline = create_pipeline(
            mcp_manager,
            max_depth=config.max_recursion_depth,
            concurrent_limit=config.concurrent_limit,
        )
    """

    # MCP mode: off, auto, manual
    mode: str = "off"  # "off" | "auto" | "manual"

    # Selected servers for manual mode
    selected_servers: list[str] = field(default_factory=list)

    # Tool execution limits
    max_recursion_depth: int = 20
    concurrent_limit: int = 5

    # Debug settings
    debug_show_raw_output: bool = False

    # Stream parsing settings (Cherry alignment)
    suppress_post_tool_text: bool = True

    # Custom system prompt override (optional)
    custom_system_prompt: Optional[str] = None

    # Whether to include tool usage examples in system prompt
    include_tool_examples: bool = True

    @classmethod
    def from_request(cls, **kwargs) -> "ToolCallConfig":
        """Create config from API request parameters

        Args:
            **kwargs: Configuration parameters from API request

        Returns:
            New ToolCallConfig instance with provided overrides
        """
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in kwargs.items() if k in valid_fields and v is not None}
        return cls(**filtered)

    @classmethod
    def default(cls) -> "ToolCallConfig":
        """Create default configuration"""
        return cls()

    @classmethod
    def auto_mode(cls, **overrides) -> "ToolCallConfig":
        """Create configuration for auto mode"""
        return cls(mode="auto", **overrides)

    @classmethod
    def manual_mode(cls, servers: list[str], **overrides) -> "ToolCallConfig":
        """Create configuration for manual mode"""
        return cls(mode="manual", selected_servers=servers, **overrides)

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization"""
        return {
            "mode": self.mode,
            "selectedServers": self.selected_servers,
            "maxRecursionDepth": self.max_recursion_depth,
            "concurrentLimit": self.concurrent_limit,
            "debugShowRawOutput": self.debug_show_raw_output,
            "suppressPostToolText": self.suppress_post_tool_text,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ToolCallConfig":
        """Create from dictionary"""
        return cls(
            mode=data.get("mode", "off"),
            selected_servers=data.get("selectedServers", []),
            max_recursion_depth=data.get("maxRecursionDepth", 20),
            concurrent_limit=data.get("concurrentLimit", 5),
            debug_show_raw_output=data.get("debugShowRawOutput", False),
            suppress_post_tool_text=data.get("suppressPostToolText", True),
        )
