"""MCP Tool 权限管理

提供工具调用的权限控制，支持敏感工具执行前需要用户审批。

主要组件：
- ToolPermission: 权限级别枚举
- ToolApprovalRequest: 待审批请求
- MCPPermissionManager: 权限管理器
"""

import asyncio
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

from src.config import get_settings

logger = logging.getLogger(__name__)

#: 内置工具的伪服务器名。
#: 内置工具（execute_code 等）不属于任何 MCP server，但审批链路整套都是围绕
#: (server_name, tool_name) 建的 —— 给它们一个固定的伪 server 名，就能复用
#: 现成的 request_approval / wait_for_approval / /mcp/approvals 路由 / 前端弹窗，
#: 不必再造一套平行的审批设施。
BUILTIN_SERVER = "builtin"

#: 内置工具的默认权限：**必须先问**。
#: 刻意不跟随 MCP 的 trustMode —— 用户把 MCP 设成「总是信任」，指的是那些
#: 自己装的 MCP server，不该顺带把「在本机跑任意 Python」也一起放行。
BUILTIN_DEFAULT_PERMISSION_NAME = "ask"


class ToolPermission(Enum):
    """工具权限级别"""
    AUTO = "auto"        # 自动执行，无需确认
    ASK_FIRST = "ask"    # 执行前询问用户
    DENY = "deny"        # 禁止执行


class ApprovalStatus(Enum):
    """审批状态"""
    PENDING = "pending"      # 等待审批
    APPROVED = "approved"    # 已批准
    REJECTED = "rejected"    # 已拒绝
    EXPIRED = "expired"      # 已过期


@dataclass
class ToolApprovalRequest:
    """待审批的工具调用请求"""

    id: str
    tool_name: str
    server_name: str
    arguments: dict
    created_at: float = field(default_factory=time.time)
    status: ApprovalStatus = ApprovalStatus.PENDING
    resolved_at: Optional[float] = None
    resolved_by: Optional[str] = None  # "user" or "timeout"
    reject_reason: Optional[str] = None

    # 内部使用的 Future，用于等待审批结果
    _future: Optional[asyncio.Future] = field(default=None, repr=False)

    def approve(self, by: str = "user") -> bool:
        """批准请求"""
        if self.status != ApprovalStatus.PENDING:
            return False

        self.status = ApprovalStatus.APPROVED
        self.resolved_at = time.time()
        self.resolved_by = by

        if self._future and not self._future.done():
            self._future.set_result(True)

        logger.info(f"Tool call approved: {self.server_name}/{self.tool_name} by {by}")
        return True

    def reject(self, reason: Optional[str] = None, by: str = "user") -> bool:
        """拒绝请求"""
        if self.status != ApprovalStatus.PENDING:
            return False

        self.status = ApprovalStatus.REJECTED
        self.resolved_at = time.time()
        self.resolved_by = by
        self.reject_reason = reason

        if self._future and not self._future.done():
            self._future.set_result(False)

        logger.info(f"Tool call rejected: {self.server_name}/{self.tool_name} by {by}: {reason}")
        return True

    def expire(self) -> bool:
        """标记为过期"""
        if self.status != ApprovalStatus.PENDING:
            return False

        self.status = ApprovalStatus.EXPIRED
        self.resolved_at = time.time()
        self.resolved_by = "timeout"

        if self._future and not self._future.done():
            self._future.set_result(False)

        logger.info(f"Tool call expired: {self.server_name}/{self.tool_name}")
        return True

    @property
    def is_resolved(self) -> bool:
        """是否已处理"""
        return self.status != ApprovalStatus.PENDING

    @property
    def wait_time_ms(self) -> Optional[int]:
        """等待时间（毫秒）"""
        if self.resolved_at:
            return int((self.resolved_at - self.created_at) * 1000)
        return int((time.time() - self.created_at) * 1000)

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "id": self.id,
            "tool_name": self.tool_name,
            "server_name": self.server_name,
            "arguments": self.arguments,
            "created_at": self.created_at,
            "status": self.status.value,
            "resolved_at": self.resolved_at,
            "resolved_by": self.resolved_by,
            "reject_reason": self.reject_reason,
            "wait_time_ms": self.wait_time_ms,
        }


class MCPPermissionManager:
    """MCP 工具权限管理器

    管理工具的权限配置和审批流程。

    使用示例：
        manager = MCPPermissionManager()

        # 配置工具权限
        manager.set_tool_permission("playwright", "browser_click", ToolPermission.ASK_FIRST)

        # 检查是否需要审批
        if manager.requires_approval("playwright", "browser_click"):
            request = await manager.request_approval("playwright", "browser_click", {})
            approved = await manager.wait_for_approval(request.id, timeout=30)
            if not approved:
                raise PermissionError("Tool call rejected")

        # 执行工具...
    """

    # 默认审批超时（秒）
    DEFAULT_TIMEOUT = 60
    # 清理间隔（秒）
    CLEANUP_INTERVAL = 300
    # 已处理请求保留时间（秒）
    RESOLVED_REQUEST_TTL = 600

    # trustMode → ToolPermission 映射
    _TRUST_MODE_MAP = {
        "always": ToolPermission.AUTO,
        "prompt": ToolPermission.ASK_FIRST,
        "never": ToolPermission.DENY,
    }

    def __init__(self, config_path: Optional[Path] = None):
        # 权限配置: {server_name: {tool_name: ToolPermission}}
        self._permissions: dict[str, dict[str, ToolPermission]] = {}
        # 全局默认权限
        self._default_permission: ToolPermission = ToolPermission.AUTO
        # 待审批请求: {request_id: ToolApprovalRequest}
        self._requests: dict[str, ToolApprovalRequest] = {}
        self._lock = asyncio.Lock()
        self._last_cleanup = time.time()
        # 审批回调（用于通知前端）
        self._on_approval_request: Optional[Callable[[ToolApprovalRequest], None]] = None
        # 配置文件路径
        self._config_path = config_path or get_settings().data_dir / "mcp_permissions.json"
        # 自动加载配置
        self._load_from_file()
        # 从 MCPSettings 同步 trustMode 作为默认权限
        self._sync_trust_mode()

    def set_default_permission(self, permission: ToolPermission) -> None:
        """设置全局默认权限"""
        self._default_permission = permission
        logger.info(f"Default permission set to: {permission.value}")
        # 同步保存到权限配置文件
        self._save_to_file()
        # 同步到 MCPSettings 的 trustMode
        self._sync_trust_mode_to_settings(permission)

    def _sync_trust_mode(self) -> None:
        """从 MCPSettings 读取 trustMode，同步到默认权限

        如果权限配置文件中已有 default_permission，则权限文件优先。
        否则使用 MCPSettings 中的 trustMode。
        """
        try:
            from src.services.mcp.config import get_mcp_settings
            settings = get_mcp_settings()
            trust_mode = settings.trust_mode
            if trust_mode in self._TRUST_MODE_MAP:
                self._default_permission = self._TRUST_MODE_MAP[trust_mode]
                logger.info(f"Synced trustMode '{trust_mode}' → default_permission '{self._default_permission.value}'")
        except Exception as e:
            logger.debug(f"Could not sync trust mode from settings: {e}")

    def _sync_trust_mode_to_settings(self, permission: ToolPermission) -> None:
        """将默认权限同步回 MCPSettings 的 trustMode"""
        reverse_map = {v: k for k, v in self._TRUST_MODE_MAP.items()}
        trust_mode = reverse_map.get(permission)
        if not trust_mode:
            return
        try:
            from src.services.mcp.config import get_mcp_settings
            settings = get_mcp_settings()
            if settings.trust_mode != trust_mode:
                settings.trust_mode = trust_mode
                settings.save()
                logger.info(f"Synced default_permission '{permission.value}' → trustMode '{trust_mode}'")
        except Exception as e:
            logger.debug(f"Could not sync trust mode to settings: {e}")

    def set_tool_permission(
        self,
        server_name: str,
        tool_name: str,
        permission: ToolPermission,
    ) -> None:
        """设置特定工具的权限"""
        if server_name not in self._permissions:
            self._permissions[server_name] = {}

        self._permissions[server_name][tool_name] = permission
        logger.info(f"Permission for {server_name}/{tool_name} set to: {permission.value}")
        # 自动保存配置
        self._save_to_file()

    def get_tool_permission(self, server_name: str, tool_name: str) -> ToolPermission:
        """获取工具的权限"""
        if server_name in self._permissions:
            if tool_name in self._permissions[server_name]:
                return self._permissions[server_name][tool_name]

        # 内置工具没有显式配置时走自己的默认值（ASK_FIRST），不跟随 MCP trustMode。
        # 见 BUILTIN_DEFAULT_PERMISSION_NAME 处的说明。
        if server_name == BUILTIN_SERVER:
            return ToolPermission(BUILTIN_DEFAULT_PERMISSION_NAME)

        return self._default_permission

    def remove_tool_permission(self, server_name: str, tool_name: str) -> bool:
        """移除特定工具的权限配置（恢复为默认）"""
        if server_name in self._permissions and tool_name in self._permissions[server_name]:
            del self._permissions[server_name][tool_name]
            if not self._permissions[server_name]:
                del self._permissions[server_name]
            # 自动保存配置
            self._save_to_file()
            return True
        return False

    def requires_approval(self, server_name: str, tool_name: str) -> bool:
        """检查工具是否需要审批"""
        permission = self.get_tool_permission(server_name, tool_name)
        return permission == ToolPermission.ASK_FIRST

    def is_denied(self, server_name: str, tool_name: str) -> bool:
        """检查工具是否被禁止"""
        permission = self.get_tool_permission(server_name, tool_name)
        return permission == ToolPermission.DENY

    async def request_approval(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict,
    ) -> ToolApprovalRequest:
        """创建审批请求

        Args:
            server_name: Server 名称
            tool_name: 工具名称
            arguments: 调用参数

        Returns:
            ToolApprovalRequest 对象
        """
        async with self._lock:
            await self._cleanup_if_needed()

            request_id = str(uuid.uuid4())
            future = asyncio.get_event_loop().create_future()

            request = ToolApprovalRequest(
                id=request_id,
                tool_name=tool_name,
                server_name=server_name,
                arguments=arguments,
                _future=future,
            )

            self._requests[request_id] = request
            logger.info(f"Approval request created: {request_id} for {server_name}/{tool_name}")

            # 触发回调通知前端
            if self._on_approval_request:
                try:
                    self._on_approval_request(request)
                except Exception as e:
                    logger.warning(f"Approval request callback error: {e}")

            return request

    def get_request(self, request_id: str) -> Optional[ToolApprovalRequest]:
        """获取审批请求"""
        return self._requests.get(request_id)

    def approve_request(self, request_id: str, by: str = "user") -> bool:
        """批准审批请求"""
        request = self._requests.get(request_id)
        if not request:
            logger.warning(f"Approval request not found: {request_id}")
            return False
        return request.approve(by)

    def reject_request(
        self,
        request_id: str,
        reason: Optional[str] = None,
        by: str = "user",
    ) -> bool:
        """拒绝审批请求"""
        request = self._requests.get(request_id)
        if not request:
            logger.warning(f"Approval request not found: {request_id}")
            return False
        return request.reject(reason, by)

    async def wait_for_approval(
        self,
        request_id: str,
        timeout: Optional[float] = None,
    ) -> bool:
        """等待审批结果

        Args:
            request_id: 请求 ID
            timeout: 超时时间（秒），None 使用默认值

        Returns:
            True 如果批准，False 如果拒绝或超时
        """
        request = self._requests.get(request_id)
        if not request:
            return False

        if request.is_resolved:
            return request.status == ApprovalStatus.APPROVED

        timeout = timeout or self.DEFAULT_TIMEOUT

        try:
            result = await asyncio.wait_for(request._future, timeout=timeout)
            return result
        except asyncio.TimeoutError:
            request.expire()
            return False

    def list_pending_requests(self) -> list[ToolApprovalRequest]:
        """列出所有待审批请求"""
        return [r for r in self._requests.values() if r.status == ApprovalStatus.PENDING]

    def list_requests(
        self,
        status: Optional[ApprovalStatus] = None,
        server_name: Optional[str] = None,
        limit: int = 50,
    ) -> list[ToolApprovalRequest]:
        """列出审批请求"""
        requests = list(self._requests.values())

        if status:
            requests = [r for r in requests if r.status == status]

        if server_name:
            requests = [r for r in requests if r.server_name == server_name]

        # 按创建时间倒序
        requests.sort(key=lambda r: r.created_at, reverse=True)

        return requests[:limit]

    def on_approval_request(self, callback: Callable[[ToolApprovalRequest], None]) -> None:
        """注册审批请求回调

        当有新的审批请求时会调用此回调。
        """
        self._on_approval_request = callback

    def get_permissions_config(self) -> dict:
        """获取所有权限配置"""
        server_permissions = {
            server: {tool: perm.value for tool, perm in tools.items()}
            for server, tools in self._permissions.items()
        }
        default_permission = self._default_permission.value
        return {
            "default_permission": default_permission,
            "server_permissions": server_permissions,
            # Backwards compatibility
            "default": default_permission,
            "servers": server_permissions,
        }

    def load_permissions_config(self, config: dict) -> None:
        """加载权限配置"""
        default_value = config.get("default_permission", config.get("default"))
        if default_value is not None:
            try:
                self._default_permission = ToolPermission(default_value)
            except ValueError:
                pass

        servers_value = config.get("server_permissions", config.get("servers"))
        if servers_value:
            for server, tools in servers_value.items():
                for tool, perm_str in tools.items():
                    try:
                        perm = ToolPermission(perm_str)
                        # 直接设置，不触发自动保存
                        if server not in self._permissions:
                            self._permissions[server] = {}
                        self._permissions[server][tool] = perm
                    except ValueError:
                        pass

    def _load_from_file(self) -> None:
        """从文件加载权限配置"""
        if not self._config_path.exists():
            logger.debug(f"Permissions config file not found: {self._config_path}")
            return

        try:
            with open(self._config_path, "r", encoding="utf-8") as f:
                config = json.load(f)
            self.load_permissions_config(config)
            logger.info(f"Loaded permissions config from {self._config_path}")
        except Exception as e:
            logger.warning(f"Failed to load permissions config: {e}")

    def _save_to_file(self) -> None:
        """保存权限配置到文件"""
        try:
            # 确保目录存在
            self._config_path.parent.mkdir(parents=True, exist_ok=True)

            config = {
                "default_permission": self._default_permission.value,
                "server_permissions": {
                    server: {tool: perm.value for tool, perm in tools.items()}
                    for server, tools in self._permissions.items()
                },
            }

            with open(self._config_path, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=2, ensure_ascii=False)

            logger.debug(f"Saved permissions config to {self._config_path}")
        except Exception as e:
            logger.warning(f"Failed to save permissions config: {e}")

    async def _cleanup_if_needed(self) -> None:
        """清理已处理的旧请求（如果需要）"""
        now = time.time()
        if now - self._last_cleanup < self.CLEANUP_INTERVAL:
            return

        self._last_cleanup = now
        cutoff = now - self.RESOLVED_REQUEST_TTL

        to_remove = [
            request_id
            for request_id, request in self._requests.items()
            if request.is_resolved and request.resolved_at and request.resolved_at < cutoff
        ]

        for request_id in to_remove:
            del self._requests[request_id]

        if to_remove:
            logger.debug(f"Cleaned up {len(to_remove)} old approval requests")


# ============ 全局单例 ============

_permission_manager: Optional[MCPPermissionManager] = None


def get_permission_manager() -> MCPPermissionManager:
    """获取全局权限管理器"""
    global _permission_manager
    if _permission_manager is None:
        _permission_manager = MCPPermissionManager()
    return _permission_manager


__all__ = [
    "ToolPermission",
    "ApprovalStatus",
    "ToolApprovalRequest",
    "MCPPermissionManager",
    "get_permission_manager",
]
