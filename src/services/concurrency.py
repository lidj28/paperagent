"""Concurrency Control Utilities

Phase 3 可靠性增强：提供线程安全的并发控制工具。

包含：
- AsyncLock: 异步锁包装器
- RWLock: 读写锁（支持并发读、排他写）
- RateLimiter: 速率限制器
- ThreadSafeDict: 线程安全的字典
"""
import asyncio
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar, Optional, Callable
import threading
import logging

logger = logging.getLogger(__name__)

K = TypeVar("K")
V = TypeVar("V")


class AsyncLock:
    """异步锁包装器，支持超时和调试"""

    def __init__(self, name: str = "unnamed"):
        self._lock = asyncio.Lock()
        self._name = name
        self._holder: Optional[str] = None
        self._acquire_count = 0

    @asynccontextmanager
    async def acquire(self, timeout: Optional[float] = None, caller: str = ""):
        """获取锁，支持超时"""
        try:
            if timeout:
                acquired = await asyncio.wait_for(
                    self._lock.acquire(),
                    timeout=timeout
                )
                if not acquired:
                    raise asyncio.TimeoutError(f"Lock '{self._name}' acquire timeout")
            else:
                await self._lock.acquire()

            self._holder = caller or "unknown"
            self._acquire_count += 1
            yield
        finally:
            self._holder = None
            self._lock.release()

    @property
    def locked(self) -> bool:
        return self._lock.locked()

    @property
    def stats(self) -> dict:
        return {
            "name": self._name,
            "locked": self.locked,
            "holder": self._holder,
            "acquire_count": self._acquire_count,
        }


class RWLock:
    """读写锁：支持并发读、排他写"""

    def __init__(self, name: str = "unnamed"):
        self._name = name
        self._read_lock = asyncio.Lock()
        self._write_lock = asyncio.Lock()
        self._readers = 0
        self._read_count = 0
        self._write_count = 0

    @asynccontextmanager
    async def read(self):
        """获取读锁"""
        async with self._read_lock:
            self._readers += 1
            if self._readers == 1:
                await self._write_lock.acquire()
        self._read_count += 1
        try:
            yield
        finally:
            async with self._read_lock:
                self._readers -= 1
                if self._readers == 0:
                    self._write_lock.release()

    @asynccontextmanager
    async def write(self):
        """获取写锁"""
        await self._write_lock.acquire()
        self._write_count += 1
        try:
            yield
        finally:
            self._write_lock.release()

    @property
    def stats(self) -> dict:
        return {
            "name": self._name,
            "readers": self._readers,
            "read_count": self._read_count,
            "write_count": self._write_count,
        }


@dataclass
class RateLimitConfig:
    """速率限制配置"""
    requests_per_second: float = 10.0
    burst_size: int = 20
    wait_timeout: float = 30.0


class RateLimiter:
    """令牌桶速率限制器"""

    def __init__(self, config: Optional[RateLimitConfig] = None):
        self._config = config or RateLimitConfig()
        self._tokens = float(self._config.burst_size)
        self._last_update = time.monotonic()
        self._lock = asyncio.Lock()
        self._total_requests = 0
        self._rejected_requests = 0

    async def acquire(self, tokens: int = 1) -> bool:
        """获取令牌，返回是否成功"""
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_update
            self._last_update = now

            # 补充令牌
            self._tokens = min(
                self._config.burst_size,
                self._tokens + elapsed * self._config.requests_per_second
            )

            self._total_requests += 1

            if self._tokens >= tokens:
                self._tokens -= tokens
                return True
            else:
                self._rejected_requests += 1
                return False

    async def wait_and_acquire(self, tokens: int = 1) -> None:
        """等待并获取令牌"""
        start = time.monotonic()
        while True:
            if await self.acquire(tokens):
                return

            elapsed = time.monotonic() - start
            if elapsed > self._config.wait_timeout:
                raise asyncio.TimeoutError(
                    f"Rate limit wait timeout after {elapsed:.1f}s"
                )

            # 计算需要等待的时间
            wait_time = (tokens - self._tokens) / self._config.requests_per_second
            await asyncio.sleep(min(wait_time, 0.1))

    @property
    def stats(self) -> dict:
        return {
            "tokens_available": self._tokens,
            "total_requests": self._total_requests,
            "rejected_requests": self._rejected_requests,
            "rejection_rate": (
                self._rejected_requests / self._total_requests
                if self._total_requests > 0 else 0
            ),
        }


class ThreadSafeDict(Generic[K, V]):
    """线程安全的字典，支持 LRU 淘汰"""

    def __init__(self, max_size: int = 1000):
        self._data: OrderedDict[K, V] = OrderedDict()
        self._lock = threading.RLock()
        self._max_size = max_size
        self._hits = 0
        self._misses = 0

    def get(self, key: K, default: Optional[V] = None) -> Optional[V]:
        with self._lock:
            if key in self._data:
                self._hits += 1
                # LRU: 移到最后
                self._data.move_to_end(key)
                return self._data[key]
            self._misses += 1
            return default

    def set(self, key: K, value: V) -> None:
        with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
            self._data[key] = value

            # LRU 淘汰
            while len(self._data) > self._max_size:
                self._data.popitem(last=False)

    def delete(self, key: K) -> bool:
        with self._lock:
            if key in self._data:
                del self._data[key]
                return True
            return False

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __contains__(self, key: K) -> bool:
        with self._lock:
            return key in self._data

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)

    @property
    def stats(self) -> dict:
        with self._lock:
            total = self._hits + self._misses
            return {
                "size": len(self._data),
                "max_size": self._max_size,
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate": self._hits / total if total > 0 else 0,
            }


class AsyncThreadSafeDict(Generic[K, V]):
    """异步线程安全的字典"""

    def __init__(self, max_size: int = 1000):
        self._data: OrderedDict[K, V] = OrderedDict()
        self._lock = asyncio.Lock()
        self._max_size = max_size
        self._hits = 0
        self._misses = 0

    async def get(self, key: K, default: Optional[V] = None) -> Optional[V]:
        async with self._lock:
            if key in self._data:
                self._hits += 1
                self._data.move_to_end(key)
                return self._data[key]
            self._misses += 1
            return default

    async def set(self, key: K, value: V) -> None:
        async with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
            self._data[key] = value

            while len(self._data) > self._max_size:
                self._data.popitem(last=False)

    async def delete(self, key: K) -> bool:
        async with self._lock:
            if key in self._data:
                del self._data[key]
                return True
            return False

    async def clear(self) -> None:
        async with self._lock:
            self._data.clear()

    async def contains(self, key: K) -> bool:
        async with self._lock:
            return key in self._data

    async def size(self) -> int:
        async with self._lock:
            return len(self._data)

    @property
    def stats(self) -> dict:
        total = self._hits + self._misses
        return {
            "size": len(self._data),
            "max_size": self._max_size,
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": self._hits / total if total > 0 else 0,
        }


# ==================== 全局锁注册表 ====================

_global_locks: dict[str, AsyncLock] = {}
_global_locks_lock = threading.Lock()


def get_lock(name: str) -> AsyncLock:
    """获取或创建命名锁"""
    with _global_locks_lock:
        if name not in _global_locks:
            _global_locks[name] = AsyncLock(name)
        return _global_locks[name]


def get_all_lock_stats() -> dict[str, dict]:
    """获取所有锁的统计信息"""
    with _global_locks_lock:
        return {name: lock.stats for name, lock in _global_locks.items()}


# ==================== 全局速率限制器 ====================

_global_rate_limiters: dict[str, RateLimiter] = {}
_rate_limiters_lock = threading.Lock()


def get_rate_limiter(
    name: str,
    config: Optional[RateLimitConfig] = None
) -> RateLimiter:
    """获取或创建命名速率限制器"""
    with _rate_limiters_lock:
        if name not in _global_rate_limiters:
            _global_rate_limiters[name] = RateLimiter(config)
        return _global_rate_limiters[name]


def get_all_rate_limiter_stats() -> dict[str, dict]:
    """获取所有速率限制器的统计信息"""
    with _rate_limiters_lock:
        return {name: limiter.stats for name, limiter in _global_rate_limiters.items()}
