"""健康检查服务 - 系统组件健康状态监控

提供：
- 各组件健康检查
- 整体系统状态
- 依赖可用性检测
"""
import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


class HealthStatus(str, Enum):
    """健康状态"""
    HEALTHY = "healthy"       # 正常
    DEGRADED = "degraded"     # 降级（部分功能受限）
    UNHEALTHY = "unhealthy"   # 不健康
    UNKNOWN = "unknown"       # 未知


@dataclass
class ComponentHealth:
    """组件健康状态"""
    name: str
    status: HealthStatus
    message: str = ""
    latency_ms: float = 0.0
    last_check: Optional[datetime] = None
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "status": self.status.value,
            "message": self.message,
            "latency_ms": self.latency_ms,
            "last_check": self.last_check.isoformat() if self.last_check else None,
            "details": self.details,
        }


@dataclass
class SystemHealth:
    """系统整体健康状态"""
    status: HealthStatus
    components: list[ComponentHealth]
    timestamp: datetime
    uptime_seconds: float

    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "timestamp": self.timestamp.isoformat(),
            "uptime_seconds": self.uptime_seconds,
            "components": {c.name: c.to_dict() for c in self.components},
            "healthy_count": sum(1 for c in self.components if c.status == HealthStatus.HEALTHY),
            "total_count": len(self.components),
        }


class HealthChecker:
    """健康检查器"""

    def __init__(self):
        self._checks: dict[str, Callable] = {}
        self._start_time = time.time()
        self._last_results: dict[str, ComponentHealth] = {}

        # 注册默认检查
        self._register_default_checks()

    @property
    def uptime_seconds(self) -> float:
        return time.time() - self._start_time

    def _register_default_checks(self) -> None:
        """注册默认健康检查"""
        self.register("llm", self._check_llm)
        self.register("database", self._check_database)
        self.register("crawler", self._check_crawler)
        self.register("memory", self._check_memory)
        self.register("tools", self._check_tools)

    def register(
        self,
        name: str,
        check_fn: Callable[[], ComponentHealth],
    ) -> None:
        """注册健康检查"""
        self._checks[name] = check_fn

    async def check_component(self, name: str) -> ComponentHealth:
        """检查单个组件"""
        if name not in self._checks:
            return ComponentHealth(
                name=name,
                status=HealthStatus.UNKNOWN,
                message=f"No health check registered for {name}",
            )

        start = time.time()
        try:
            check_fn = self._checks[name]
            if asyncio.iscoroutinefunction(check_fn):
                result = await check_fn()
            else:
                result = check_fn()

            result.latency_ms = (time.time() - start) * 1000
            result.last_check = datetime.now()
            self._last_results[name] = result
            return result

        except Exception as e:
            return ComponentHealth(
                name=name,
                status=HealthStatus.UNHEALTHY,
                message=str(e),
                latency_ms=(time.time() - start) * 1000,
                last_check=datetime.now(),
            )

    async def check_all(self) -> SystemHealth:
        """检查所有组件"""
        tasks = [self.check_component(name) for name in self._checks]
        components = await asyncio.gather(*tasks)

        # 计算整体状态
        unhealthy = sum(1 for c in components if c.status == HealthStatus.UNHEALTHY)
        degraded = sum(1 for c in components if c.status == HealthStatus.DEGRADED)

        if unhealthy > 0:
            overall_status = HealthStatus.UNHEALTHY
        elif degraded > 0:
            overall_status = HealthStatus.DEGRADED
        else:
            overall_status = HealthStatus.HEALTHY

        return SystemHealth(
            status=overall_status,
            components=list(components),
            timestamp=datetime.now(),
            uptime_seconds=self.uptime_seconds,
        )

    def get_last_result(self, name: str) -> Optional[ComponentHealth]:
        """获取最近的检查结果"""
        return self._last_results.get(name)

    # ============ 默认检查实现 ============

    async def _check_llm(self) -> ComponentHealth:
        """检查LLM服务"""
        try:
            from src.services.llm import get_llm_service

            llm = get_llm_service()

            # 简单测试
            if llm.use_cli:
                # CLI模式，检查claude命令是否可用
                import subprocess
                result = subprocess.run(
                    ["claude", "--version"],
                    capture_output=True,
                    timeout=5,
                )
                if result.returncode == 0:
                    return ComponentHealth(
                        name="llm",
                        status=HealthStatus.HEALTHY,
                        message="Claude CLI available",
                        details={"mode": "cli"},
                    )
            else:
                # SDK模式，检查API key
                import os
                if os.environ.get("ANTHROPIC_API_KEY"):
                    return ComponentHealth(
                        name="llm",
                        status=HealthStatus.HEALTHY,
                        message="Anthropic API key configured",
                        details={"mode": "sdk"},
                    )

            return ComponentHealth(
                name="llm",
                status=HealthStatus.DEGRADED,
                message="LLM service not fully configured",
            )

        except Exception as e:
            return ComponentHealth(
                name="llm",
                status=HealthStatus.UNHEALTHY,
                message=str(e),
            )

    async def _check_database(self) -> ComponentHealth:
        """检查数据库"""
        try:
            from src.services.database import get_database
            from pathlib import Path

            db = get_database()

            # 检查数据库文件
            if hasattr(db, 'db_path'):
                db_path = Path(db.db_path)
                if db_path.exists():
                    return ComponentHealth(
                        name="database",
                        status=HealthStatus.HEALTHY,
                        message="Database accessible",
                        details={"path": str(db_path)},
                    )

            return ComponentHealth(
                name="database",
                status=HealthStatus.HEALTHY,
                message="Database service available",
            )

        except Exception as e:
            return ComponentHealth(
                name="database",
                status=HealthStatus.UNHEALTHY,
                message=str(e),
            )

    async def _check_crawler(self) -> ComponentHealth:
        """检查爬虫服务"""
        try:
            from src.services.paper_service import get_paper_service

            service = get_paper_service()
            available = [
                name for name, adapter in service._adapters.items()
                if getattr(adapter, 'is_available', True)
            ]

            if available:
                return ComponentHealth(
                    name="crawler",
                    status=HealthStatus.HEALTHY,
                    message=f"{len(available)} sources available",
                    details={"sources": available},
                )

            return ComponentHealth(
                name="crawler",
                status=HealthStatus.DEGRADED,
                message="No data sources available",
            )

        except Exception as e:
            return ComponentHealth(
                name="crawler",
                status=HealthStatus.UNHEALTHY,
                message=str(e),
            )

    async def _check_memory(self) -> ComponentHealth:
        """检查记忆系统"""
        try:
            from src.services.memory_v2 import get_memory_system

            memory = get_memory_system("health_check")
            summary = memory.get_experience_summary()

            return ComponentHealth(
                name="memory",
                status=HealthStatus.HEALTHY,
                message="Memory system operational",
                details=summary,
            )

        except Exception as e:
            return ComponentHealth(
                name="memory",
                status=HealthStatus.DEGRADED,
                message=f"Memory system error: {e}",
            )

    async def _check_tools(self) -> ComponentHealth:
        """检查工具系统"""
        try:
            from src.services.tools import get_tool_executor

            executor = get_tool_executor()
            tools = executor.list_tools()

            return ComponentHealth(
                name="tools",
                status=HealthStatus.HEALTHY,
                message=f"{len(tools)} tools available",
                details={"tools": tools},
            )

        except Exception as e:
            return ComponentHealth(
                name="tools",
                status=HealthStatus.DEGRADED,
                message=f"Tools error: {e}",
            )


# ============ 健康检查端点 ============

class HealthEndpoint:
    """健康检查HTTP端点"""

    def __init__(self, checker: HealthChecker):
        self.checker = checker

    async def liveness(self) -> dict:
        """存活检查（K8s liveness probe）"""
        return {
            "status": "alive",
            "timestamp": datetime.now().isoformat(),
        }

    async def readiness(self) -> dict:
        """就绪检查（K8s readiness probe）"""
        health = await self.checker.check_all()
        is_ready = health.status != HealthStatus.UNHEALTHY

        return {
            "status": "ready" if is_ready else "not_ready",
            "health": health.status.value,
            "timestamp": datetime.now().isoformat(),
        }

    async def full_health(self) -> dict:
        """完整健康报告"""
        health = await self.checker.check_all()
        return health.to_dict()


# ============ 全局实例 ============

_health_checker: Optional[HealthChecker] = None


def get_health_checker() -> HealthChecker:
    """获取健康检查器"""
    global _health_checker
    if _health_checker is None:
        _health_checker = HealthChecker()
    return _health_checker


def get_health_endpoint() -> HealthEndpoint:
    """获取健康检查端点"""
    return HealthEndpoint(get_health_checker())
