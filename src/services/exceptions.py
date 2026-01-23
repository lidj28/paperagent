"""Unified Exception Definitions

Phase 3 可靠性增强：统一的异常类型定义。

所有自定义异常都应该从这里导入，便于：
1. 统一的异常层次结构
2. 一致的错误消息格式
3. 便于监控和日志分析
"""
from typing import Any, Optional


# =============================================================================
# 基础异常类
# =============================================================================

class PaperAgentError(Exception):
    """PaperAgent 基础异常类

    所有自定义异常都应该继承此类。
    """

    def __init__(
        self,
        message: str,
        code: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
    ):
        super().__init__(message)
        self.message = message
        self.code = code or self.__class__.__name__
        self.details = details or {}

    def to_dict(self) -> dict:
        return {
            "error": self.code,
            "message": self.message,
            "details": self.details,
        }


# =============================================================================
# LLM 相关异常
# =============================================================================

class LLMError(PaperAgentError):
    """LLM 服务异常基类"""
    pass


class BudgetExceededError(LLMError):
    """预算超限异常"""

    def __init__(
        self,
        message: str = "LLM budget exceeded",
        current_usage: float = 0,
        limit: float = 0,
    ):
        super().__init__(
            message,
            code="BUDGET_EXCEEDED",
            details={"current_usage": current_usage, "limit": limit},
        )
        self.current_usage = current_usage
        self.limit = limit


class LLMRateLimitError(LLMError):
    """LLM 速率限制异常"""

    def __init__(
        self,
        message: str = "LLM rate limit exceeded",
        retry_after: Optional[float] = None,
    ):
        super().__init__(
            message,
            code="LLM_RATE_LIMIT",
            details={"retry_after": retry_after},
        )
        self.retry_after = retry_after


class LLMResponseError(LLMError):
    """LLM 响应错误"""

    def __init__(
        self,
        message: str = "Invalid LLM response",
        response: Optional[str] = None,
    ):
        super().__init__(
            message,
            code="LLM_RESPONSE_ERROR",
            details={"response_preview": response[:200] if response else None},
        )


# =============================================================================
# 可靠性相关异常
# =============================================================================

class ResilienceError(PaperAgentError):
    """可靠性机制异常基类"""
    pass


class CircuitBreakerError(ResilienceError):
    """熔断器打开异常"""

    def __init__(
        self,
        message: str = "Circuit breaker is open",
        breaker_name: str = "",
        reset_timeout: Optional[float] = None,
    ):
        super().__init__(
            message,
            code="CIRCUIT_BREAKER_OPEN",
            details={"breaker_name": breaker_name, "reset_timeout": reset_timeout},
        )
        self.breaker_name = breaker_name
        self.reset_timeout = reset_timeout


class RetryExhaustedError(ResilienceError):
    """重试次数耗尽异常"""

    def __init__(
        self,
        message: str = "Retry attempts exhausted",
        attempts: int = 0,
        last_error: Optional[Exception] = None,
    ):
        super().__init__(
            message,
            code="RETRY_EXHAUSTED",
            details={"attempts": attempts, "last_error": str(last_error) if last_error else None},
        )
        self.attempts = attempts
        self.last_error = last_error


class TimeoutError(ResilienceError):
    """超时异常"""

    def __init__(
        self,
        message: str = "Operation timed out",
        timeout: Optional[float] = None,
        operation: Optional[str] = None,
    ):
        super().__init__(
            message,
            code="TIMEOUT",
            details={"timeout": timeout, "operation": operation},
        )
        self.timeout = timeout
        self.operation = operation


# =============================================================================
# Agent 相关异常
# =============================================================================

class AgentError(PaperAgentError):
    """Agent 异常基类"""
    pass


class AgentNotFoundError(AgentError):
    """Agent 未找到"""

    def __init__(self, agent_id: str):
        super().__init__(
            f"Agent not found: {agent_id}",
            code="AGENT_NOT_FOUND",
            details={"agent_id": agent_id},
        )


class AgentBusyError(AgentError):
    """Agent 忙碌"""

    def __init__(self, agent_id: str, current_task: Optional[str] = None):
        super().__init__(
            f"Agent is busy: {agent_id}",
            code="AGENT_BUSY",
            details={"agent_id": agent_id, "current_task": current_task},
        )


class TaskExecutionError(AgentError):
    """任务执行失败"""

    def __init__(
        self,
        message: str,
        task_id: Optional[str] = None,
        agent_id: Optional[str] = None,
    ):
        super().__init__(
            message,
            code="TASK_EXECUTION_ERROR",
            details={"task_id": task_id, "agent_id": agent_id},
        )


# =============================================================================
# 数据相关异常
# =============================================================================

class DataError(PaperAgentError):
    """数据异常基类"""
    pass


class ValidationError(DataError):
    """数据验证失败"""

    def __init__(
        self,
        message: str,
        field: Optional[str] = None,
        value: Optional[Any] = None,
    ):
        super().__init__(
            message,
            code="VALIDATION_ERROR",
            details={"field": field, "value": str(value)[:100] if value else None},
        )


class ParseError(DataError):
    """解析失败"""

    def __init__(
        self,
        message: str,
        source: Optional[str] = None,
        position: Optional[int] = None,
    ):
        super().__init__(
            message,
            code="PARSE_ERROR",
            details={"source": source, "position": position},
        )


class ResourceNotFoundError(DataError):
    """资源未找到"""

    def __init__(
        self,
        resource_type: str,
        resource_id: str,
    ):
        super().__init__(
            f"{resource_type} not found: {resource_id}",
            code="RESOURCE_NOT_FOUND",
            details={"resource_type": resource_type, "resource_id": resource_id},
        )


# =============================================================================
# 外部服务异常
# =============================================================================

class ExternalServiceError(PaperAgentError):
    """外部服务异常基类"""
    pass


class APIError(ExternalServiceError):
    """API 调用失败"""

    def __init__(
        self,
        message: str,
        service: Optional[str] = None,
        status_code: Optional[int] = None,
    ):
        super().__init__(
            message,
            code="API_ERROR",
            details={"service": service, "status_code": status_code},
        )


class NetworkError(ExternalServiceError):
    """网络错误"""

    def __init__(
        self,
        message: str = "Network error",
        url: Optional[str] = None,
    ):
        super().__init__(
            message,
            code="NETWORK_ERROR",
            details={"url": url},
        )


# =============================================================================
# 质量相关异常
# =============================================================================

class QualityError(PaperAgentError):
    """质量异常基类"""
    pass


class QualityGateFailedError(QualityError):
    """质量门控未通过"""

    def __init__(
        self,
        message: str,
        gate_name: Optional[str] = None,
        score: Optional[float] = None,
        threshold: Optional[float] = None,
    ):
        super().__init__(
            message,
            code="QUALITY_GATE_FAILED",
            details={"gate_name": gate_name, "score": score, "threshold": threshold},
        )


class LowConfidenceError(QualityError):
    """置信度过低"""

    def __init__(
        self,
        message: str = "Confidence too low",
        confidence: Optional[float] = None,
        threshold: Optional[float] = None,
    ):
        super().__init__(
            message,
            code="LOW_CONFIDENCE",
            details={"confidence": confidence, "threshold": threshold},
        )


# =============================================================================
# 便捷导出
# =============================================================================

__all__ = [
    # 基础
    "PaperAgentError",
    # LLM
    "LLMError",
    "BudgetExceededError",
    "LLMRateLimitError",
    "LLMResponseError",
    # 可靠性
    "ResilienceError",
    "CircuitBreakerError",
    "RetryExhaustedError",
    "TimeoutError",
    # Agent
    "AgentError",
    "AgentNotFoundError",
    "AgentBusyError",
    "TaskExecutionError",
    # 数据
    "DataError",
    "ValidationError",
    "ParseError",
    "ResourceNotFoundError",
    # 外部服务
    "ExternalServiceError",
    "APIError",
    "NetworkError",
    # 质量
    "QualityError",
    "QualityGateFailedError",
    "LowConfidenceError",
]
