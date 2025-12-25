"""
Robust Adapter Base Class (v2.0)

提供带重试、超时、速率限制的适配器基类。
所有数据源适配器应继承此类以获得鲁棒的网络请求能力。
"""
import asyncio
import time
from abc import ABC, abstractmethod
from typing import Any

import aiohttp

from src.config import get_settings
from src.models.paper import Paper


class RobustAdapter(ABC):
    """
    带重试和错误处理的适配器基类

    特性：
    - 自动重试（指数退避）
    - 速率限制
    - 超时控制
    - 连接池复用
    - 详细错误信息
    """

    def __init__(self):
        self.settings = get_settings()
        self._session: aiohttp.ClientSession | None = None
        self._last_request_time: float = 0
        self._request_count: int = 0
        self._error_count: int = 0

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
        带重试的 HTTP 请求

        Args:
            url: 请求 URL
            params: 查询参数
            headers: 额外请求头
            method: HTTP 方法

        Returns:
            (status_code, response_data) 元组

        Raises:
            Exception: 所有重试失败后抛出
        """
        await self._wait_for_rate_limit()

        session = await self._get_session()
        timeout = aiohttp.ClientTimeout(
            total=self.request_timeout,
            connect=10,
            sock_read=self.request_timeout - 10,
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
                        content_type = resp.headers.get("Content-Type", "")
                        if "json" in content_type:
                            return resp.status, await resp.json()
                        elif "xml" in content_type:
                            return resp.status, await resp.text()
                        else:
                            return resp.status, await resp.text()

                    elif resp.status == 429:
                        # Rate limited - 等待后重试
                        retry_after = int(resp.headers.get("Retry-After", 60))
                        last_error = f"Rate limited (429), waiting {retry_after}s"
                        await asyncio.sleep(min(retry_after, 120))
                        continue

                    elif resp.status in (403, 451):
                        # 访问被拒绝 - 不重试
                        self._error_count += 1
                        return resp.status, None

                    elif resp.status >= 500:
                        # 服务器错误 - 重试
                        last_error = f"Server error: HTTP {resp.status}"
                        if attempt < self.max_retries - 1:
                            await asyncio.sleep(2 ** attempt)
                        continue

                    else:
                        # 其他错误
                        last_error = f"HTTP {resp.status}"
                        return resp.status, None

            except asyncio.TimeoutError:
                last_error = "Request timeout"
                self._error_count += 1
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
                continue

            except aiohttp.ClientError as e:
                last_error = f"Network error: {str(e)}"
                self._error_count += 1
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
                continue

            except Exception as e:
                last_error = f"Unexpected error: {str(e)}"
                self._error_count += 1
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
                continue

        raise Exception(f"Request failed after {self.max_retries} retries: {last_error}")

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
        try:
            status, data = await self._request_with_retry(url, params)
            if status == 200 and data is not None:
                return data
        except Exception:
            pass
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
        try:
            status, data = await self._request_with_retry(url, params)
            if status == 200 and data is not None:
                return str(data)
        except Exception:
            pass
        return None

    @abstractmethod
    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """
        获取最新论文

        Args:
            max_results: 最大返回数量

        Returns:
            论文列表
        """
        raise NotImplementedError

    @abstractmethod
    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """
        搜索论文

        Args:
            query: 搜索查询
            max_results: 最大返回数量

        Returns:
            论文列表
        """
        raise NotImplementedError

    async def get_paper(self, paper_id: str) -> Paper | None:
        """
        获取单篇论文详情（可选实现）

        Args:
            paper_id: 论文ID

        Returns:
            论文对象或None
        """
        return None

    def get_stats(self) -> dict[str, Any]:
        """获取适配器统计信息"""
        return {
            "source": self.source_name,
            "request_count": self._request_count,
            "error_count": self._error_count,
            "error_rate": self._error_count / max(self._request_count, 1),
        }

    async def close(self) -> None:
        """关闭 HTTP 会话"""
        if self._session and not self._session.closed:
            await self._session.close()
            self._session = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()
