"""统一错误处理机制 (v2.0)

提供Agent系统的统一错误处理：
1. 错误分类和严重程度
2. 自动恢复策略
3. 错误上下文收集
4. 错误传播控制
"""

from datetime import datetime
from enum import Enum
from typing import Any, Optional, Callable, TypeVar, Generic
from dataclasses import dataclass, field
from functools import wraps
import asyncio
import traceback
import logging

logger = logging.getLogger(__name__)


# =============================================================================
# 错误类型定义
# =============================================================================

class ErrorSeverity(str, Enum):
    """错误严重程度"""
    CRITICAL = "critical"   # 致命错误，需要立即处理
    ERROR = "error"         # 错误，影响当前任务
    WARNING = "warning"     # 警告，可能影响结果质量
    INFO = "info"           # 信息，记录但不处理


class ErrorCategory(str, Enum):
    """错误分类"""
    # 外部服务错误
    LLM_ERROR = "llm_error"             # LLM调用失败
    API_ERROR = "api_error"             # 外部API失败
    NETWORK_ERROR = "network_error"     # 网络问题

    # 数据错误
    VALIDATION_ERROR = "validation_error"   # 数据验证失败
    PARSE_ERROR = "parse_error"             # 解析失败
    MISSING_DATA = "missing_data"           # 缺少必要数据

    # 系统错误
    AGENT_ERROR = "agent_error"         # Agent内部错误
    WORKFLOW_ERROR = "workflow_error"   # 工作流执行错误
    TIMEOUT_ERROR = "timeout_error"     # 超时

    # 质量问题
    QUALITY_ERROR = "quality_error"     # 质量不达标
    CONFIDENCE_LOW = "confidence_low"   # 置信度过低

    # 未知
    UNKNOWN = "unknown"


class RecoveryAction(str, Enum):
    """恢复动作"""
    RETRY = "retry"                     # 重试
    FALLBACK = "fallback"               # 使用备选方案
    SKIP = "skip"                       # 跳过当前步骤
    ABORT = "abort"                     # 终止执行
    ESCALATE = "escalate"               # 上报处理
    CONTINUE = "continue"               # 继续执行（忽略错误）


# =============================================================================
# 错误模型
# =============================================================================

@dataclass
class AgentError:
    """Agent错误详情"""
    error_id: str
    category: ErrorCategory
    severity: ErrorSeverity
    message: str
    agent_id: str = ""
    task_id: str = ""
    timestamp: datetime = field(default_factory=datetime.now)

    # 上下文
    context: dict[str, Any] = field(default_factory=dict)
    stack_trace: str = ""

    # 恢复信息
    recovery_attempted: bool = False
    recovery_action: Optional[RecoveryAction] = None
    recovery_result: Optional[str] = None

    # 传播控制
    propagate: bool = True  # 是否向上传播
    handled: bool = False   # 是否已处理

    def __str__(self) -> str:
        return self.message

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_id": self.error_id,
            "category": self.category.value,
            "severity": self.severity.value,
            "message": self.message,
            "agent_id": self.agent_id,
            "task_id": self.task_id,
            "timestamp": self.timestamp.isoformat(),
            "context": self.context,
            "recovery_attempted": self.recovery_attempted,
            "recovery_action": self.recovery_action.value if self.recovery_action else None,
            "handled": self.handled,
        }


T = TypeVar('T')


@dataclass
class Result(Generic[T]):
    """操作结果包装器（类似Rust的Result）"""
    success: bool
    value: Optional[T] = None
    error: Optional[AgentError] = None

    @classmethod
    def ok(cls, value: T) -> "Result[T]":
        return cls(success=True, value=value)

    @classmethod
    def err(cls, error: AgentError) -> "Result[T]":
        return cls(success=False, error=error)

    def unwrap(self) -> T:
        """获取值，如果是错误则抛出异常"""
        if self.success and self.value is not None:
            return self.value
        raise ValueError(f"Cannot unwrap error result: {self.error}")

    def unwrap_or(self, default: T) -> T:
        """获取值，如果是错误则返回默认值"""
        return self.value if self.success and self.value is not None else default

    def map(self, func: Callable[[T], Any]) -> "Result":
        """如果成功则应用函数"""
        if self.success and self.value is not None:
            return Result.ok(func(self.value))
        return self


# =============================================================================
# 错误处理策略
# =============================================================================

@dataclass
class RecoveryStrategy:
    """恢复策略配置"""
    max_retries: int = 3
    retry_delay: float = 1.0           # 秒
    retry_backoff: float = 2.0         # 指数退避
    fallback_enabled: bool = True
    timeout: float = 60.0              # 秒

    # 按错误类型的策略
    category_strategies: dict[ErrorCategory, RecoveryAction] = field(default_factory=lambda: {
        ErrorCategory.LLM_ERROR: RecoveryAction.RETRY,
        ErrorCategory.API_ERROR: RecoveryAction.RETRY,
        ErrorCategory.NETWORK_ERROR: RecoveryAction.RETRY,
        ErrorCategory.VALIDATION_ERROR: RecoveryAction.FALLBACK,
        ErrorCategory.PARSE_ERROR: RecoveryAction.FALLBACK,
        ErrorCategory.MISSING_DATA: RecoveryAction.SKIP,
        ErrorCategory.AGENT_ERROR: RecoveryAction.ESCALATE,
        ErrorCategory.WORKFLOW_ERROR: RecoveryAction.ABORT,
        ErrorCategory.TIMEOUT_ERROR: RecoveryAction.RETRY,
        ErrorCategory.QUALITY_ERROR: RecoveryAction.ESCALATE,
        ErrorCategory.CONFIDENCE_LOW: RecoveryAction.CONTINUE,
        ErrorCategory.UNKNOWN: RecoveryAction.ABORT,
    })


# =============================================================================
# 错误处理器
# =============================================================================

class ErrorHandler:
    """统一错误处理器"""

    def __init__(self, strategy: Optional[RecoveryStrategy] = None):
        self.strategy = strategy or RecoveryStrategy()
        self._error_history: list[AgentError] = []
        self._error_count: dict[ErrorCategory, int] = {}
        self._handlers: dict[ErrorCategory, Callable] = {}

    def register_handler(
        self,
        category: ErrorCategory,
        handler: Callable[[AgentError], Optional[Any]]
    ) -> None:
        """注册特定错误类型的处理器"""
        self._handlers[category] = handler

    def create_error(
        self,
        category: ErrorCategory,
        message: str,
        severity: ErrorSeverity = ErrorSeverity.ERROR,
        agent_id: str = "",
        task_id: str = "",
        context: Optional[dict] = None,
        exception: Optional[Exception] = None,
    ) -> AgentError:
        """创建错误对象"""
        import uuid
        error = AgentError(
            error_id=f"err_{uuid.uuid4().hex[:8]}",
            category=category,
            severity=severity,
            message=message,
            agent_id=agent_id,
            task_id=task_id,
            context=context or {},
            stack_trace=traceback.format_exc() if exception else "",
        )

        self._error_history.append(error)
        self._error_count[category] = self._error_count.get(category, 0) + 1

        return error

    def handle_error(self, error: AgentError) -> RecoveryAction:
        """处理错误并返回恢复动作"""
        # 记录错误
        log_level = {
            ErrorSeverity.CRITICAL: logging.CRITICAL,
            ErrorSeverity.ERROR: logging.ERROR,
            ErrorSeverity.WARNING: logging.WARNING,
            ErrorSeverity.INFO: logging.INFO,
        }.get(error.severity, logging.ERROR)

        logger.log(
            log_level,
            f"[{error.category.value}] {error.message}",
            extra={"error_id": error.error_id, "agent_id": error.agent_id}
        )

        # 检查自定义处理器
        if error.category in self._handlers:
            try:
                self._handlers[error.category](error)
            except Exception as e:
                logger.error(f"Error handler failed: {e}")

        # 确定恢复动作
        action = self.strategy.category_strategies.get(
            error.category,
            RecoveryAction.ABORT
        )

        # 严重错误强制终止
        if error.severity == ErrorSeverity.CRITICAL:
            action = RecoveryAction.ABORT

        error.recovery_action = action
        error.handled = True

        return action

    async def execute_with_retry(
        self,
        func: Callable,
        *args,
        error_category: ErrorCategory = ErrorCategory.UNKNOWN,
        agent_id: str = "",
        task_id: str = "",
        fallback: Optional[Callable] = None,
        **kwargs
    ) -> Result:
        """带重试的执行包装"""
        last_error = None
        retry_count = 0
        delay = self.strategy.retry_delay

        while retry_count <= self.strategy.max_retries:
            try:
                if asyncio.iscoroutinefunction(func):
                    result = await asyncio.wait_for(
                        func(*args, **kwargs),
                        timeout=self.strategy.timeout
                    )
                else:
                    result = func(*args, **kwargs)

                return Result.ok(result)

            except asyncio.TimeoutError:
                last_error = self.create_error(
                    category=ErrorCategory.TIMEOUT_ERROR,
                    message=f"Operation timed out after {self.strategy.timeout}s",
                    agent_id=agent_id,
                    task_id=task_id,
                )

            except Exception as e:
                last_error = self.create_error(
                    category=error_category,
                    message=str(e),
                    agent_id=agent_id,
                    task_id=task_id,
                    exception=e,
                )

            # 处理错误获取恢复动作
            action = self.handle_error(last_error)

            if action == RecoveryAction.ABORT:
                break
            elif action == RecoveryAction.SKIP:
                return Result.ok(None)
            elif action == RecoveryAction.CONTINUE:
                return Result.ok(None)
            elif action == RecoveryAction.FALLBACK and fallback:
                try:
                    if asyncio.iscoroutinefunction(fallback):
                        result = await fallback(*args, **kwargs)
                    else:
                        result = fallback(*args, **kwargs)
                    return Result.ok(result)
                except Exception:
                    pass
            elif action == RecoveryAction.RETRY:
                retry_count += 1
                if retry_count <= self.strategy.max_retries:
                    await asyncio.sleep(delay)
                    delay *= self.strategy.retry_backoff
                continue
            else:
                break

        return Result.err(last_error)

    def get_error_stats(self) -> dict[str, Any]:
        """获取错误统计"""
        return {
            "total_errors": len(self._error_history),
            "by_category": dict(self._error_count),
            "by_severity": {
                sev.value: sum(1 for e in self._error_history if e.severity == sev)
                for sev in ErrorSeverity
            },
            "handled_count": sum(1 for e in self._error_history if e.handled),
            "unhandled_count": sum(1 for e in self._error_history if not e.handled),
        }

    def get_recent_errors(self, limit: int = 10) -> list[dict]:
        """获取最近的错误"""
        return [e.to_dict() for e in self._error_history[-limit:]]

    def clear_history(self) -> None:
        """清除错误历史"""
        self._error_history.clear()
        self._error_count.clear()


# =============================================================================
# 装饰器
# =============================================================================

def handle_errors(
    category: ErrorCategory = ErrorCategory.UNKNOWN,
    severity: ErrorSeverity = ErrorSeverity.ERROR,
    fallback_value: Any = None,
    propagate: bool = True,
):
    """错误处理装饰器"""
    def decorator(func):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            try:
                return await func(*args, **kwargs)
            except Exception as e:
                handler = get_error_handler()
                error = handler.create_error(
                    category=category,
                    message=str(e),
                    severity=severity,
                    exception=e,
                )
                error.propagate = propagate

                action = handler.handle_error(error)

                if action == RecoveryAction.ABORT and propagate:
                    raise

                return fallback_value

        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception as e:
                handler = get_error_handler()
                error = handler.create_error(
                    category=category,
                    message=str(e),
                    severity=severity,
                    exception=e,
                )
                error.propagate = propagate

                action = handler.handle_error(error)

                if action == RecoveryAction.ABORT and propagate:
                    raise

                return fallback_value

        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    return decorator


# =============================================================================
# 全局实例
# =============================================================================

_error_handler: Optional[ErrorHandler] = None


def get_error_handler() -> ErrorHandler:
    """获取全局错误处理器"""
    global _error_handler
    if _error_handler is None:
        _error_handler = ErrorHandler()
    return _error_handler


def configure_error_handler(strategy: RecoveryStrategy) -> ErrorHandler:
    """配置全局错误处理器"""
    global _error_handler
    _error_handler = ErrorHandler(strategy)
    return _error_handler


# =============================================================================
# 便捷函数
# =============================================================================

def create_validation_error(message: str, **context) -> AgentError:
    """创建验证错误"""
    return get_error_handler().create_error(
        category=ErrorCategory.VALIDATION_ERROR,
        message=message,
        severity=ErrorSeverity.ERROR,
        context=context,
    )


def create_llm_error(message: str, **context) -> AgentError:
    """创建LLM错误"""
    return get_error_handler().create_error(
        category=ErrorCategory.LLM_ERROR,
        message=message,
        severity=ErrorSeverity.ERROR,
        context=context,
    )


def create_quality_error(message: str, **context) -> AgentError:
    """创建质量错误"""
    return get_error_handler().create_error(
        category=ErrorCategory.QUALITY_ERROR,
        message=message,
        severity=ErrorSeverity.WARNING,
        context=context,
    )
