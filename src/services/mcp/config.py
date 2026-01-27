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
    """MCP Server 配置"""

    name: str  # 唯一标识
    command: str  # 启动命令 (如 "npx", "python", "cmd")
    args: list[str] = field(default_factory=list)  # 命令参数
    description: str = ""  # 描述
    env: dict[str, str] = field(default_factory=dict)  # 环境变量
    transport: str = "stdio"  # 传输类型: stdio | http
    enabled: bool = True  # 是否启用
    timeout: int = 30000  # 超时(ms)
    auto_start: bool = False  # 是否自动启动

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
            enabled=data.get("enabled", True),
            timeout=data.get("timeout", 30000),
            auto_start=data.get("autoStart", False),
        )

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "command": self.command,
            "args": self.args,
            "description": self.description,
            "env": self.env,
            "transport": self.transport,
            "enabled": self.enabled,
            "timeout": self.timeout,
            "autoStart": self.auto_start,
        }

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

    @classmethod
    def load(cls, project_path: Optional[Path] = None) -> "MCPConfig":
        """加载配置 - 合并项目级和用户级

        优先级: 项目级 > 用户级
        """
        config = cls()

        # 1. 加载用户级配置 (~/.paperagent/mcp.json)
        user_config_path = Path.home() / ".paperagent" / "mcp.json"
        if user_config_path.exists():
            try:
                config._load_from_file(user_config_path)
                logger.info(f"Loaded user MCP config from {user_config_path}")
            except Exception as e:
                logger.warning(f"Failed to load user MCP config: {e}")

        # 2. 加载项目级配置 (.mcp.json)
        if project_path is None:
            project_path = Path.cwd()

        project_config_path = project_path / ".mcp.json"
        if project_config_path.exists():
            try:
                config._load_from_file(project_config_path)
                logger.info(f"Loaded project MCP config from {project_config_path}")
            except Exception as e:
                logger.warning(f"Failed to load project MCP config: {e}")

        return config

    def _load_from_file(self, path: Path) -> None:
        """从文件加载配置并合并"""
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        servers_data = data.get("mcpServers", {})
        for name, server_data in servers_data.items():
            # 项目级配置会覆盖用户级配置
            self.servers[name] = MCPServerConfig.from_dict(name, server_data)

    def save(self, path: Path) -> None:
        """保存配置到文件"""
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
