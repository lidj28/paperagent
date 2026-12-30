"""
Robust Adapter Base Class (v2.1)

提供带重试、超时、速率限制、熔断器的适配器基类。
所有数据源适配器应继承此类以获得鲁棒的网络请求能力。
"""
import asyncio
import json
import logging
import math
import time
from abc import ABC, abstractmethod
from contextlib import contextmanager
from contextvars import ContextVar
from email.utils import parsedate_to_datetime
from enum import Enum
from typing import Any

import aiohttp

from src.config import get_settings
from src.models.paper import Paper

logger = logging.getLogger(__name__)

# Preserve the adapters' existing empty-list contract while allowing a collection
# to distinguish "no matches" from a failed request. Isolated per async task.
_issues: ContextVar[list[str] | None] = ContextVar("crawler_issues", default=None)


@contextmanager
def capture_source_issues():
    issues: list[str] = []
    token = _issues.set(issues)
    try:
        yield issues
    finally:
        _issues.reset(token)


def source_issue(message: str) -> None:
    issues = _issues.get()
    if issues is not None and message not in issues:
        issues.append(message)


def _retry_seconds(raw: str | None) -> int:
    """Accept both forms of Retry-After and fall back to a one-minute pause."""
    if raw:
        try:
            return max(1, int(raw))
        except ValueError:
            try:
                return max(1, math.ceil(parsedate_to_datetime(raw).timestamp() - time.time()))
            except (ValueError, TypeError, OverflowError):
                pass
    return 60


class CircuitState(str, Enum):
    """熔断器状态"""
    CLOSED = "closed"       # 正常运行
    OPEN = "open"           # 连续失败，拒绝请求
    HALF_OPEN = "half_open" # 恢复测试中


class CircuitOpenError(Exception):
    """熔断器开启时抛出"""
    pass


class RobustAdapter(ABC):
    """
    带重试和错误处理的适配器基类

    特性：
    - 自动重试（指数退避）
    - 速率限制
    - 超时控制
    - 连接池复用
    - 熔断器保护
    - 健康状态监控
    """

    def __init__(self):
        self.settings = get_settings()
        self._session: aiohttp.ClientSession | None = None
        self._last_request_time: float = 0
        self._request_count: int = 0
        self._error_count: int = 0
        self._retry_until = 0.0

        # 熔断器状态
        self._circuit_state: CircuitState = CircuitState.CLOSED
        self._consecutive_failures: int = 0
        self._failure_threshold: int = 5        # 连续失败 N 次后开启熔断
        self._recovery_timeout: float = 300.0   # 5 分钟后尝试恢复
        self._last_failure_time: float = 0
        self._last_success_time: float = 0

    @property
    @abstractmethod
    def source_name(self) -> str:
        """数据源名称（唯一标识）"""
        raise NotImplementedError

    @property
    def display_name(self) -> str:
        """数据源显示名称"""
        return self.source_name

    @property
    def is_available(self) -> bool:
        """数据源是否可用"""
        return True

    @property
    def default_headers(self) -> dict[str, str]:
        """默认请求头"""
        return {
            "User-Agent": "PaperAgent/2.0 (Academic Research Bot; +https://github.com/paperagent)",
            "Accept": "application/json,application/xml,text/html,*/*",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        }

    @property
    def rate_limit_delay(self) -> float:
        """请求间隔（秒）"""
        return self.settings.crawler.request_delay

    @property
    def max_retries(self) -> int:
        """最大重试次数"""
        return self.settings.crawler.max_retries

    @property
    def request_timeout(self) -> int:
        """请求超时（秒）"""
        return self.settings.crawler.request_timeout

    # ==================== 熔断器 ====================

    def _check_circuit(self) -> None:
        """检查熔断器状态，若 OPEN 则判断是否可恢复"""
        if self._circuit_state == CircuitState.CLOSED:
            return

        if self._circuit_state == CircuitState.OPEN:
            elapsed = time.time() - self._last_failure_time
            if elapsed >= self._recovery_timeout:
                self._circuit_state = CircuitState.HALF_OPEN
                logger.info(f"[{self.source_name}] Circuit breaker → HALF_OPEN (testing recovery)")
            else:
                remaining = int(self._recovery_timeout - elapsed)
                raise CircuitOpenError(
                    f"{self.source_name}: circuit breaker OPEN, retry in {remaining}s"
                )

        # HALF_OPEN: 允许请求通过（测试恢复）

    def _record_success(self) -> None:
        """记录请求成功"""
        self._last_success_time = time.time()
        if self._circuit_state == CircuitState.HALF_OPEN:
            self._circuit_state = CircuitState.CLOSED
            logger.info(f"[{self.source_name}] Circuit breaker → CLOSED (recovered)")
        self._consecutive_failures = 0

    def _record_failure(self) -> None:
        """记录请求失败"""
        self._consecutive_failures += 1
        self._last_failure_time = time.time()
        self._error_count += 1

        if self._consecutive_failures >= self._failure_threshold:
            if self._circuit_state != CircuitState.OPEN:
                self._circuit_state = CircuitState.OPEN
                logger.warning(
                    f"[{self.source_name}] Circuit breaker → OPEN "
                    f"({self._consecutive_failures} consecutive failures)"
                )

    # ==================== HTTP 请求 ====================

    async def _get_session(self) -> aiohttp.ClientSession:
        """获取或创建 HTTP 会话"""
        if self._session is None or self._session.closed:
            connector = aiohttp.TCPConnector(
                limit=10,  # 连接池大小
                limit_per_host=5,
                ttl_dns_cache=300,  # DNS 缓存 5 分钟
                ssl=False,  # 部分学术网站 SSL 证书有问题
            )
            self._session = aiohttp.ClientSession(
                headers=self.default_headers,
                connector=connector,
                trust_env=True,  # 使用系统代理
            )
        return self._session

    async def _wait_for_rate_limit(self) -> None:
        """等待速率限制"""
        elapsed = time.time() - self._last_request_time
        if elapsed < self.rate_limit_delay:
            await asyncio.sleep(self.rate_limit_delay - elapsed)

    async def _request_with_retry(
        self,
        url: str,
        params: dict | None = None,
        headers: dict | None = None,
        method: str = "GET",
    ) -> tuple[int, Any]:
        """
        带重试的 HTTP 请求（含熔断器检查）

        Args:
            url: 请求 URL
            params: 查询参数
            headers: 额外请求头
            method: HTTP 方法

        Returns:
            (status_code, response_data) 元组

        Raises:
            CircuitOpenError: 熔断器开启时
            Exception: 所有重试失败后抛出
        """
        if time.monotonic() < self._retry_until:
            return 429, None
        self._check_circuit()
        await self._wait_for_rate_limit()

        session = await self._get_session()
        timeout = aiohttp.ClientTimeout(
            total=self.request_timeout,
            connect=10,
            sock_read=max(self.request_timeout - 10, 5),
        )

        merged_headers = {**self.default_headers, **(headers or {})}
        last_error: str | None = None

        for attempt in range(self.max_retries):
            try:
                self._request_count += 1

                async with session.request(
                    method,
                    url,
                    params=params,
                    headers=merged_headers,
                    timeout=timeout,
                    allow_redirects=True,
                    max_redirects=5,
                ) as resp:
                    self._last_request_time = time.time()

                    if resp.status == 200:
                        self._record_success()
                        content_type = resp.headers.get("Content-Type", "")
                        if "json" in content_type:
                            return resp.status, await resp.json()
                        elif "xml" in content_type:
                            return resp.status, await resp.text()
                        else:
                            return resp.status, await resp.text()

                    elif resp.status == 429:
                        retry_after = _retry_seconds(resp.headers.get("Retry-After"))
                        last_error = f"Rate limited (429), waiting {retry_after}s"
                        self._record_failure()
                        # Let a discovery batch continue with the other sources.
                        if _issues.get() is not None or attempt + 1 == self.max_retries or retry_after > 120:
                            self._retry_until = time.monotonic() + retry_after
                            return resp.status, None
                        await asyncio.sleep(retry_after)
                        continue

                    elif resp.status in (403, 451):
                        # 访问被拒绝 - 不重试
                        self._record_failure()
                        return resp.status, None

                    elif resp.status >= 500:
                        # 服务器错误 - 重试
                        last_error = f"Server error: HTTP {resp.status}"
                        self._record_failure()
                        if attempt < self.max_retries - 1:
                            await asyncio.sleep(2 ** attempt)
                        continue

                    else:
                        # 其他错误
                        last_error = f"HTTP {resp.status}"
                        self._record_failure()
                        return resp.status, None

            except asyncio.TimeoutError:
                last_error = "Request timeout"
                self._record_failure()
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
                continue

            except aiohttp.ClientError as e:
                last_error = f"Network error: {str(e)}"
                self._record_failure()
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
                continue

            except Exception as e:
                last_error = f"Unexpected error: {str(e)}"
                self._record_failure()
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
                continue

        raise Exception(f"Request failed after {self.max_retries} retries: {last_error}")

    async def _read_response(self, url: str, params: dict | None):
        try:
            status, data = await self._request_with_retry(url, params)
            if status == 200 and data is not None:
                return data
            if status == 429:
                seconds = max(1, math.ceil(self._retry_until - time.monotonic()))
                source_issue(f"HTTP 429 · 来源限流，约 {seconds} 秒后可重试")
            elif status == 202 and self.source_name == "dblp":
                source_issue("HTTP 202 · DBLP 暂未返回论文，可能需要浏览器验证")
            elif status == 403:
                source_issue("HTTP 403 · 来源拒绝访问或要求验证")
            else:
                source_issue(f"HTTP {status}" if status != 200 else "来源返回空响应")
        except CircuitOpenError:
            source_issue("来源暂时熔断，请稍后重试")
        except Exception as exc:
            # Do not pass raw URLs or headers to logs shown in the workspace.
            message = str(exc)
            if "429" in message:
                source_issue("HTTP 429，请求受到限流")
            elif "timeout" in message.lower():
                source_issue("访问来源超时")
            else:
                source_issue(f"来源请求失败（{type(exc).__name__}）")
        return None

    async def _request_json(
        self,
        url: str,
        params: dict | None = None,
    ) -> dict | list | None:
        """
        请求 JSON 数据的便捷方法

        Returns:
            解析后的 JSON 数据，失败返回 None
        """
        data = await self._read_response(url, params)
        if data is None or isinstance(data, (dict, list)):
            return data
        if isinstance(data, str):
            try:
                parsed = json.loads(data)
                if isinstance(parsed, (dict, list)):
                    return parsed
            except json.JSONDecodeError:
                pass
        source_issue("来源未返回有效 JSON 数据")
        return None

    async def _request_text(
        self,
        url: str,
        params: dict | None = None,
    ) -> str | None:
        """
        请求文本数据的便捷方法

        Returns:
            响应文本，失败返回 None
        """
        data = await self._read_response(url, params)
        return str(data) if data is not None else None

    # ==================== 抽象方法 ====================

    @abstractmethod
    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """获取最新论文"""
        raise NotImplementedError

    @abstractmethod
    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """搜索论文"""
        raise NotImplementedError

    async def get_paper(self, paper_id: str) -> Paper | None:
        """获取单篇论文详情（可选实现）"""
        return None

    # ==================== 状态查询 ====================

    def get_stats(self) -> dict[str, Any]:
        """获取适配器统计信息"""
        return {
            "source": self.source_name,
            "display_name": self.display_name,
            "request_count": self._request_count,
            "error_count": self._error_count,
            "error_rate": round(self._error_count / max(self._request_count, 1), 3),
        }

    def get_health(self) -> dict[str, Any]:
        """获取适配器健康状态（含熔断器信息）"""
        return {
            "source": self.source_name,
            "display_name": self.display_name,
            "is_available": self.is_available,
            "circuit_state": self._circuit_state.value,
            "retry_after_seconds": max(0, math.ceil(self._retry_until - time.monotonic())),
            "consecutive_failures": self._consecutive_failures,
            "request_count": self._request_count,
            "error_count": self._error_count,
            "error_rate": round(self._error_count / max(self._request_count, 1), 3),
            "last_success": self._last_success_time if self._last_success_time else None,
            "last_failure": self._last_failure_time if self._last_failure_time else None,
        }

    # ==================== 生命周期 ====================

    async def close(self) -> None:
        """关闭 HTTP 会话"""
        if self._session and not self._session.closed:
            await self._session.close()
            self._session = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()
