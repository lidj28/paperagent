"""可靠性服务测试"""
import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock

from src.services.resilience import (
    CircuitBreaker,
    CircuitBreakerConfig,
    CircuitBreakerError,
    CircuitState,
    RetryConfig,
    RetryExhaustedError,
    TimeoutError,
    circuit_breaker,
    retry_async,
    with_retry,
    with_timeout,
    timeout,
    resilient,
    get_circuit_registry,
)


class TestCircuitBreaker:
    """熔断器测试"""

    def test_initial_state(self):
        cb = CircuitBreaker("test")
        assert cb.state == CircuitState.CLOSED

    @pytest.mark.asyncio
    async def test_success_keeps_closed(self):
        cb = CircuitBreaker("test")

        async def success_fn():
            return "ok"

        for _ in range(10):
            result = await cb.execute(success_fn)
            assert result == "ok"

        assert cb.state == CircuitState.CLOSED
        assert cb.stats.successful_calls == 10

    @pytest.mark.asyncio
    async def test_failures_open_circuit(self):
        config = CircuitBreakerConfig(failure_threshold=3)
        cb = CircuitBreaker("test", config)

        async def fail_fn():
            raise ValueError("error")

        # 触发足够多的失败
        for _ in range(5):
            try:
                await cb.execute(fail_fn)
            except (ValueError, CircuitBreakerError):
                # 熔断后会抛出CircuitBreakerError
                pass

        assert cb.state == CircuitState.OPEN

    @pytest.mark.asyncio
    async def test_open_rejects_requests(self):
        config = CircuitBreakerConfig(failure_threshold=2)
        cb = CircuitBreaker("test", config)

        async def fail_fn():
            raise ValueError("error")

        # 触发熔断
        for _ in range(3):
            try:
                await cb.execute(fail_fn)
            except (ValueError, CircuitBreakerError):
                pass

        # 熔断后应该拒绝请求
        with pytest.raises(CircuitBreakerError) as exc_info:
            await cb.execute(fail_fn)

        assert exc_info.value.state == CircuitState.OPEN

    @pytest.mark.asyncio
    async def test_half_open_after_timeout(self):
        config = CircuitBreakerConfig(
            failure_threshold=2,
            recovery_timeout=0.1,  # 100ms
        )
        cb = CircuitBreaker("test", config)

        async def fail_fn():
            raise ValueError("error")

        # 触发熔断
        for _ in range(3):
            try:
                await cb.execute(fail_fn)
            except (ValueError, CircuitBreakerError):
                pass

        assert cb._state == CircuitState.OPEN

        # 等待恢复超时
        await asyncio.sleep(0.15)

        # 应该转为半开状态
        assert cb.state == CircuitState.HALF_OPEN

    @pytest.mark.asyncio
    async def test_half_open_to_closed_on_success(self):
        config = CircuitBreakerConfig(
            failure_threshold=2,
            recovery_timeout=0.1,
            success_threshold=2,
            half_open_max_calls=5,
        )
        cb = CircuitBreaker("test", config)

        call_count = 0

        async def sometimes_fail():
            nonlocal call_count
            call_count += 1
            if call_count <= 2:  # 前两次失败触发熔断
                raise ValueError("error")
            return "ok"

        # 触发熔断
        for _ in range(3):
            try:
                await cb.execute(sometimes_fail)
            except (ValueError, CircuitBreakerError):
                pass

        assert cb._state == CircuitState.OPEN

        # 等待恢复
        await asyncio.sleep(0.15)

        # 现在应该成功（半开状态）
        for _ in range(2):
            result = await cb.execute(sometimes_fail)
            assert result == "ok"

        assert cb.state == CircuitState.CLOSED

    def test_stats(self):
        cb = CircuitBreaker("test")
        stats = cb.get_stats()

        assert stats["name"] == "test"
        assert stats["state"] == "closed"
        assert stats["total_calls"] == 0

    def test_reset(self):
        config = CircuitBreakerConfig(failure_threshold=2)
        cb = CircuitBreaker("test", config)
        cb._state = CircuitState.OPEN

        cb.reset()
        assert cb.state == CircuitState.CLOSED


class TestRetry:
    """重试测试"""

    @pytest.mark.asyncio
    async def test_success_no_retry(self):
        call_count = 0

        async def success_fn():
            nonlocal call_count
            call_count += 1
            return "ok"

        result = await retry_async(success_fn)
        assert result == "ok"
        assert call_count == 1

    @pytest.mark.asyncio
    async def test_retry_on_failure(self):
        call_count = 0

        async def fail_then_succeed():
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ValueError("retry")
            return "ok"

        config = RetryConfig(max_attempts=5, initial_delay=0.01)
        result = await retry_async(fail_then_succeed, config)

        assert result == "ok"
        assert call_count == 3

    @pytest.mark.asyncio
    async def test_retry_exhausted(self):
        async def always_fail():
            raise ValueError("error")

        config = RetryConfig(max_attempts=3, initial_delay=0.01)

        with pytest.raises(RetryExhaustedError) as exc_info:
            await retry_async(always_fail, config)

        assert exc_info.value.attempts == 3

    @pytest.mark.asyncio
    async def test_with_retry_decorator(self):
        call_count = 0

        @with_retry(max_attempts=3, initial_delay=0.01)
        async def fail_twice():
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ValueError("retry")
            return "ok"

        result = await fail_twice()
        assert result == "ok"
        assert call_count == 3


class TestTimeout:
    """超时测试"""

    @pytest.mark.asyncio
    async def test_within_timeout(self):
        async def quick_fn():
            await asyncio.sleep(0.01)
            return "ok"

        result = await with_timeout(quick_fn(), 1.0)
        assert result == "ok"

    @pytest.mark.asyncio
    async def test_timeout_exceeded(self):
        async def slow_fn():
            await asyncio.sleep(10)
            return "ok"

        with pytest.raises(TimeoutError) as exc_info:
            await with_timeout(slow_fn(), 0.1, "slow_operation")

        assert exc_info.value.timeout == 0.1
        assert "slow_operation" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_timeout_decorator(self):
        @timeout(0.1, "test_op")
        async def slow_fn():
            await asyncio.sleep(10)
            return "ok"

        with pytest.raises(TimeoutError):
            await slow_fn()


class TestResilient:
    """组合装饰器测试"""

    @pytest.mark.asyncio
    async def test_resilient_success(self):
        @resilient("test_service", timeout_seconds=1.0, max_retries=3)
        async def success_fn():
            return "ok"

        result = await success_fn()
        assert result == "ok"

    @pytest.mark.asyncio
    async def test_resilient_retry(self):
        call_count = 0

        @resilient("test_service", timeout_seconds=1.0, max_retries=3)
        async def fail_once():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise ValueError("retry")
            return "ok"

        result = await fail_once()
        assert result == "ok"
        assert call_count == 2


class TestCircuitRegistry:
    """熔断器注册表测试"""

    def test_singleton(self):
        r1 = get_circuit_registry()
        r2 = get_circuit_registry()
        assert r1 is r2

    def test_has_default_breakers(self):
        registry = get_circuit_registry()

        llm = registry.get("llm_service")
        crawler = registry.get("crawler_service")

        assert llm is not None
        assert crawler is not None

    def test_get_all_stats(self):
        registry = get_circuit_registry()
        stats = registry.get_all_stats()

        assert "llm_service" in stats
        assert "crawler_service" in stats


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
