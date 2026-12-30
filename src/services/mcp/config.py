"""MCP 配置和偏好默认保存在应用数据目录。"""

import json
import logging
import os
from tempfile import NamedTemporaryFile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from src.config import get_settings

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
        """读取应用数据目录中的 mcp.json 或指定文件。"""
        config = cls()

        if config_path is None:
            config_path = get_settings().data_dir / "mcp.json"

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
            path = self._config_path or get_settings().data_dir / "mcp.json"
            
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

    def list_auto_start_servers(self) -> list[MCPServerConfig]:
        """列出所有自动启动的 Server 配置"""
        return [s for s in self.servers.values() if s.enabled and s.auto_start]


@dataclass
class MCPSettings:
    """MCP 全局设置

    与前端 McpSettings.vue 对应的设置项
    """

    trust_mode: str = "prompt"
    auto_start_enabled: bool = True

    _settings_path: Optional[Path] = field(default=None, repr=False)

    @classmethod
    def load(cls, settings_path: Optional[Path] = None) -> "MCPSettings":
        """读取应用数据目录中的 mcp_settings.json 或指定文件。"""
        settings = cls()

        if settings_path is None:
            settings_path = get_settings().data_dir / "mcp_settings.json"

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
            trust_mode=data.get("trustMode", "prompt"),
            auto_start_enabled=data.get("autoStartEnabled", True),
        )

    def to_dict(self) -> dict:
        return {
            "trustMode": self.trust_mode,
            "autoStartEnabled": self.auto_start_enabled,
        }

    def save(self, path: Optional[Path] = None) -> None:
        """保存设置到文件"""
        if path is None:
            path = self._settings_path or get_settings().data_dir / "mcp_settings.json"

        path.parent.mkdir(parents=True, exist_ok=True)

        # 先写同一目录下的临时文件，写入失败时保留上一份有效设置。
        tmp = NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
        tmp_path = Path(tmp.name)
        try:
            with tmp:
                json.dump(self.to_dict(), tmp, indent=2, ensure_ascii=False)
            tmp_path.replace(path)
        finally:
            tmp_path.unlink(missing_ok=True)

        logger.info(f"Saved MCP settings to {path}")


# 全局设置实例（延迟初始化）
_mcp_settings: Optional[MCPSettings] = None


def get_mcp_settings() -> MCPSettings:
    """获取 MCP 设置单例"""
    global _mcp_settings
    if _mcp_settings is None:
        _mcp_settings = MCPSettings.load()
    return _mcp_settings
