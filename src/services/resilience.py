"""可靠性基础设施 - 熔断器、重试策略、超时控制

提供工业级容错能力，防止级联故障。
"""
import asyncio
import functools
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Optional, TypeVar, ParamSpec

logger = logging.getLogger(__name__)

P = ParamSpec("P")
T = TypeVar("T")


# ============ 熔断器 ============

class CircuitState(str, Enum):
    """熔断器状态"""
    CLOSED = "closed"        # 正常，请求通过
    OPEN = "open"            # 熔断，请求被拒绝
    HALF_OPEN = "half_open"  # 半开，允许少量请求测试


@dataclass
class CircuitBreakerConfig:
    """熔断器配置"""
    failure_threshold: int = 5          # 失败阈值
    success_threshold: int = 3          # 半开状态成功阈值
    recovery_timeout: float = 60.0      # 熔断恢复超时（秒）
    half_open_max_calls: int = 3        # 半开状态最大测试调用
    window_size: int = 10               # 滑动窗口大小


@dataclass
class CircuitStats:
    """熔断器统计"""
    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    rejected_calls: int = 0
    last_failure_time: Optional[datetime] = None
    state_changes: list = field(default_factory=list)


class CircuitBreakerError(Exception):
    """熔断器拒绝请求"""
    def __init__(self, name: str, state: CircuitState):
        super().__init__(f"Circuit breaker '{name}' is {state.value}")
        self.name = name
        self.state = state


class CircuitBreaker:
    """熔断器实现

    状态转换:
    - CLOSED → OPEN: 失败次数达到阈值
    - OPEN → HALF_OPEN: 恢复超时后
    - HALF_OPEN → CLOSED: 连续成功达到阈值
    - HALF_OPEN → OPEN: 任意失败
    """

    def __init__(
        self,
        name: str,
        config: Optional[CircuitBreakerConfig] = None,
        on_state_change: Optional[Callable[[CircuitState, CircuitState], None]] = None,
    ):
        self.name = name
        self.config = config or CircuitBreakerConfig()
        self.on_state_change = on_state_change

        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._success_count = 0
        self._last_failure_time: Optional[float] = None
        self._half_open_calls = 0
        self._call_results: deque[bool] = deque(maxlen=self.config.window_size)

        self.stats = CircuitStats()
        self._lock = asyncio.Lock()

    @property
    def state(self) -> CircuitState:
        """获取当前状态（可能触发转换）"""
        if self._state == CircuitState.OPEN and self._last_failure_time:
            elapsed = time.time() - self._last_failure_time
            if elapsed >= self.config.recovery_timeout:
                self._transition_to(CircuitState.HALF_OPEN)
        return self._state

    def _transition_to(self, new_state: CircuitState) -> None:
        """状态转换"""
        old_state = self._state
        if old_state == new_state:
            return

        self._state = new_state
        self.stats.state_changes.append({
            "from": old_state.value,
            "to": new_state.value,
            "timestamp": datetime.now().isoformat(),
        })

        if new_state == CircuitState.CLOSED:
            self._failure_count = 0
            self._success_count = 0
        elif new_state == CircuitState.HALF_OPEN:
            self._half_open_calls = 0
            self._success_count = 0
        elif new_state == CircuitState.OPEN:
            self._last_failure_time = time.time()

        logger.info(f"CircuitBreaker[{self.name}]: {old_state.value} → {new_state.value}")

        if self.on_state_change:
            try:
                self.on_state_change(old_state, new_state)
            except Exception as e:
                logger.warning(f"State change callback error: {e}")

    def _record_success(self) -> None:
        """记录成功"""
        self._call_results.append(True)
        self.stats.successful_calls += 1

        if self._state == CircuitState.HALF_OPEN:
            self._success_count += 1
            if self._success_count >= self.config.success_threshold:
                self._transition_to(CircuitState.CLOSED)

    def _record_failure(self) -> None:
        """记录失败"""
        self._call_results.append(False)
        self.stats.failed_calls += 1
        self.stats.last_failure_time = datetime.now()
        self._last_failure_time = time.time()

        if self._state == CircuitState.HALF_OPEN:
            self._transition_to(CircuitState.OPEN)
        elif self._state == CircuitState.CLOSED:
            recent_failures = sum(1 for r in self._call_results if not r)
            if recent_failures >= self.config.failure_threshold:
                self._transition_to(CircuitState.OPEN)

    def _can_execute(self) -> bool:
        """检查是否允许执行"""
        current_state = self.state

        if current_state == CircuitState.CLOSED:
            return True
        elif current_state == CircuitState.OPEN:
            return False
        else:  # HALF_OPEN
            if self._half_open_calls < self.config.half_open_max_calls:
                self._half_open_calls += 1
                return True
            return False

    async def execute(self, func: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
        """执行被保护的函数"""
        async with self._lock:
            if not self._can_execute():
                self.stats.rejected_calls += 1
                raise CircuitBreakerError(self.name, self._state)

        self.stats.total_calls += 1

        try:
            if asyncio.iscoroutinefunction(func):
                result = await func(*args, **kwargs)
            else:
                result = func(*args, **kwargs)

            async with self._lock:
                self._record_success()
            return result

        except Exception:
            async with self._lock:
                self._record_failure()
            raise

    def get_stats(self) -> dict[str, Any]:
        """获取统计信息"""
        return {
            "name": self.name,
            "state": self._state.value,
            "total_calls": self.stats.total_calls,
            "successful_calls": self.stats.successful_calls,
            "failed_calls": self.stats.failed_calls,
            "rejected_calls": self.stats.rejected_calls,
            "failure_rate": (
                self.stats.failed_calls / self.stats.total_calls
                if self.stats.total_calls > 0 else 0
            ),
            "recent_state_changes": self.stats.state_changes[-5:],
        }

    def reset(self) -> None:
        """重置熔断器"""
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._success_count = 0
        self._last_failure_time = None
        self._call_results.clear()
        logger.info(f"CircuitBreaker[{self.name}] reset")


def circuit_breaker(
    name: str,
    failure_threshold: int = 5,
    recovery_timeout: float = 60.0,
) -> Callable:
    """熔断器装饰器"""
    config = CircuitBreakerConfig(
        failure_threshold=failure_threshold,
        recovery_timeout=recovery_timeout,
    )
    cb = CircuitBreaker(name, config)

    def decorator(func: Callable[P, T]) -> Callable[P, T]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            return await cb.execute(func, *args, **kwargs)
        wrapper._circuit_breaker = cb
        return wrapper
    return decorator


# ============ 重试策略 ============

@dataclass
class RetryConfig:
    """重试配置"""
    max_attempts: int = 3
    initial_delay: float = 1.0
    max_delay: float = 60.0
    exponential_base: float = 2.0
    jitter: bool = True
    retry_on: tuple[type[Exception], ...] = (Exception,)


class RetryExhaustedError(Exception):
    """重试次数耗尽"""
    def __init__(self, attempts: int, last_error: Exception):
        super().__init__(f"All {attempts} retry attempts failed")
        self.attempts = attempts
        self.last_error = last_error


async def retry_async(
    func: Callable[P, T],
    config: Optional[RetryConfig] = None,
    *args: P.args,
    **kwargs: P.kwargs,
) -> T:
    """带重试的异步执行"""
    import random
    import inspect

    config = config or RetryConfig()
    last_error: Optional[Exception] = None

    for attempt in range(1, config.max_attempts + 1):
        try:
            # 调用函数
            result = func(*args, **kwargs)

            # 如果返回的是 coroutine，await 它
            if inspect.iscoroutine(result):
                return await result
            else:
                return result

        except config.retry_on as e:
            last_error = e

            if attempt >= config.max_attempts:
                break

            delay = min(
                config.initial_delay * (config.exponential_base ** (attempt - 1)),
                config.max_delay,
            )

            if config.jitter:
                delay += random.uniform(-delay * 0.25, delay * 0.25)

            logger.warning(
                f"Retry {attempt}/{config.max_attempts} for {func.__name__}, "
                f"waiting {delay:.2f}s. Error: {e}"
            )
            await asyncio.sleep(delay)

    raise RetryExhaustedError(config.max_attempts, last_error)


def with_retry(
    max_attempts: int = 3,
    initial_delay: float = 1.0,
    retry_on: tuple[type[Exception], ...] = (Exception,),
) -> Callable:
    """重试装饰器"""
    config = RetryConfig(
        max_attempts=max_attempts,
        initial_delay=initial_delay,
        retry_on=retry_on,
    )

    def decorator(func: Callable[P, T]) -> Callable[P, T]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            return await retry_async(func, config, *args, **kwargs)
        return wrapper
    return decorator


# ============ 超时控制 ============

class TimeoutError(Exception):
    """操作超时"""
    def __init__(self, operation: str, timeout: float):
        super().__init__(f"{operation} timed out after {timeout}s")
        self.operation = operation
        self.timeout = timeout


async def with_timeout(coro, timeout: float, operation: str = "Operation") -> Any:
    """超时包装"""
    try:
        return await asyncio.wait_for(coro, timeout=timeout)
    except asyncio.TimeoutError:
        raise TimeoutError(operation, timeout)


def timeout(seconds: float, operation: str = "Operation") -> Callable:
    """超时装饰器"""
    def decorator(func: Callable[P, T]) -> Callable[P, T]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            return await with_timeout(func(*args, **kwargs), seconds, operation)
        return wrapper
    return decorator


# ============ 组合装饰器 ============

def resilient(
    circuit_name: str,
    timeout_seconds: float = 120.0,
    max_retries: int = 3,
    failure_threshold: int = 5,
) -> Callable:
    """组合装饰器：熔断器 + 重试 + 超时"""
    cb_config = CircuitBreakerConfig(failure_threshold=failure_threshold)
    cb = CircuitBreaker(circuit_name, cb_config)
    retry_config = RetryConfig(max_attempts=max_retries)

    def decorator(func: Callable[P, T]) -> Callable[P, T]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            async def execute():
                return await with_timeout(
                    func(*args, **kwargs),
                    timeout_seconds,
                    func.__name__
                )

            async def with_cb():
                return await cb.execute(execute)

            return await retry_async(with_cb, retry_config)

        wrapper._circuit_breaker = cb
        return wrapper
    return decorator


# ============ 全局注册表 ============

class CircuitBreakerRegistry:
    """熔断器注册表"""
    _instance: Optional["CircuitBreakerRegistry"] = None

    def __new__(cls) -> "CircuitBreakerRegistry":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._breakers: dict[str, CircuitBreaker] = {}
        return cls._instance

    def register(self, breaker: CircuitBreaker) -> None:
        self._breakers[breaker.name] = breaker

    def get(self, name: str) -> Optional[CircuitBreaker]:
        return self._breakers.get(name)

    def get_all_stats(self) -> dict[str, dict]:
        return {name: cb.get_stats() for name, cb in self._breakers.items()}

    def reset_all(self) -> None:
        for cb in self._breakers.values():
            cb.reset()


def get_circuit_registry() -> CircuitBreakerRegistry:
    return CircuitBreakerRegistry()


# ============ 预定义熔断器 ============

llm_circuit = CircuitBreaker(
    "llm_service",
    CircuitBreakerConfig(failure_threshold=5, recovery_timeout=60.0)
)

crawler_circuit = CircuitBreaker(
    "crawler_service",
    CircuitBreakerConfig(failure_threshold=10, recovery_timeout=120.0)
)

# 注册
get_circuit_registry().register(llm_circuit)
get_circuit_registry().register(crawler_circuit)
