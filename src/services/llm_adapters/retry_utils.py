"""适配器级别的错误分类和重试工具

提供：
- 错误类型分类（可重试 vs 不可重试）
- 带退避的自动重试
- SSE 流式事件解析（支持 Anthropic event: 前缀）
"""

import asyncio
import json
import logging
import random
from typing import AsyncIterator, Optional

from .base import (
    AdapterError,
    AuthenticationError,
    RateLimitError,
    InvalidRequestError,
    ConnectionError,
)

logger = logging.getLogger(__name__)


# =============================================================================
# 错误分类
# =============================================================================

def is_retryable_error(error: Exception) -> bool:
    """判断是否是可重试的错误

    可重试错误：
    - 网络连接失败 (ConnectionError)
    - 限流 (RateLimitError / HTTP 429)
    - 服务端错误 (HTTP 500/502/503/504)
    - 超时 (TimeoutError)

    不可重试错误：
    - 认证失败 (AuthenticationError / HTTP 401)
    - 请求参数错误 (InvalidRequestError / HTTP 400)
    - 权限不足 (HTTP 403)
    """
    # 连接错误 - 可重试
    if isinstance(error, ConnectionError):
        return True

    # 限流 - 可重试
    if isinstance(error, RateLimitError):
        return True

    # 认证错误 - 不可重试
    if isinstance(error, AuthenticationError):
        return False

    # 请求参数错误 - 不可重试
    if isinstance(error, InvalidRequestError):
        return False

    # 适配器错误 - 根据状态码判断
    if isinstance(error, AdapterError):
        if error.status_code:
            return error.status_code in (429, 500, 502, 503, 504)
        return False

    # 超时 - 可重试
    if isinstance(error, (asyncio.TimeoutError, TimeoutError)):
        return True

    # httpx 相关错误
    try:
        import httpx
        if isinstance(error, (httpx.ConnectError, httpx.ReadTimeout, httpx.WriteTimeout)):
            return True
    except ImportError:
        pass

    # 未知错误默认不重试
    return False


def get_retry_delay(
    error: Exception,
    attempt: int,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
) -> float:
    """计算重试延迟

    - RateLimitError 优先使用 retry-after header
    - 其他使用指数退避 + 抖动
    """
    # Rate limit 优先使用 retry-after
    if isinstance(error, RateLimitError) and error.retry_after:
        return min(error.retry_after, max_delay)

    # 指数退避 + 抖动
    delay = base_delay * (2 ** attempt)
    jitter = random.uniform(0, delay * 0.3)
    return min(delay + jitter, max_delay)


# =============================================================================
# 重试装饰器
# =============================================================================

async def retry_adapter_call(
    coro_func,
    *args,
    max_retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    **kwargs,
):
    """对适配器调用进行自动重试

    Args:
        coro_func: 异步函数
        *args: 函数参数
        max_retries: 最大重试次数
        base_delay: 基础延迟（秒）
        max_delay: 最大延迟（秒）
        **kwargs: 函数关键字参数

    Returns:
        函数返回值

    Raises:
        最后一次失败的异常
    """
    last_error = None

    for attempt in range(max_retries + 1):
        try:
            return await coro_func(*args, **kwargs)
        except Exception as e:
            last_error = e

            if attempt == max_retries:
                break

            if not is_retryable_error(e):
                raise

            delay = get_retry_delay(e, attempt, base_delay, max_delay)
            logger.warning(
                f"Adapter call failed (attempt {attempt + 1}/{max_retries + 1}), "
                f"retrying in {delay:.1f}s: {e}"
            )
            await asyncio.sleep(delay)

    raise last_error


# =============================================================================
# SSE 事件解析
# =============================================================================

def parse_sse_line(line: str) -> tuple[Optional[str], Optional[str]]:
    """解析 SSE 行

    支持格式：
    - "data: {...}"           -> (None, "{...}")
    - "event: message_delta"  -> ("message_delta", None)
    - "data: [DONE]"          -> (None, "[DONE]")

    Anthropic 使用 "event:" + "data:" 组合，
    OpenAI 只使用 "data:"。

    Returns:
        (event_type, data_str) - 其中一个或两个可能为 None
    """
    if not line:
        return None, None

    if line.startswith("event: "):
        return line[7:].strip(), None

    if line.startswith("data: "):
        return None, line[6:]

    return None, None


async def parse_sse_stream(
    lines: AsyncIterator[str],
) -> AsyncIterator[dict]:
    """解析 SSE 事件流为 JSON 对象

    正确处理 Anthropic 的 event: + data: 组合格式。

    Yields:
        解析后的 JSON 对象，附带 "_event" 字段
    """
    current_event = None

    async for line in lines:
        if not line:
            continue

        event_type, data_str = parse_sse_line(line)

        if event_type is not None:
            current_event = event_type
            continue

        if data_str is not None:
            if data_str == "[DONE]":
                break

            try:
                data = json.loads(data_str)
                if current_event:
                    data["_event"] = current_event
                yield data
            except json.JSONDecodeError:
                continue

            current_event = None


__all__ = [
    "is_retryable_error",
    "get_retry_delay",
    "retry_adapter_call",
    "parse_sse_line",
    "parse_sse_stream",
]
