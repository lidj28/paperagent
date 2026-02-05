"""MCP 可观测性 - 工具调用追踪和统计

提供工具调用的完整追踪和分析能力：
- Span 记录：每次工具调用的详细信息
- 统计聚合：调用频率、成功率、耗时分布等
- 异常监控：错误追踪和分析

主要组件：
- ToolCallSpan: 单次工具调用的追踪数据
- MCPTelemetry: 可观测性管理器
"""

import asyncio
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Optional

logger = logging.getLogger(__name__)


class SpanStatus(Enum):
    """Span 状态"""
    RUNNING = "running"       # 执行中
    SUCCESS = "success"       # 成功
    ERROR = "error"           # 错误
    CANCELLED = "cancelled"   # 被取消
    TIMEOUT = "timeout"       # 超时


@dataclass
class ToolCallSpan:
    """工具调用 Span

    记录单次工具调用的完整信息。
    """

    id: str                                # Span 唯一标识
    trace_id: str                          # 追踪 ID（同一会话的多次调用）
    tool_name: str                         # 工具名称
    server_name: str                       # MCP Server 名称
    arguments: dict                        # 调用参数
    start_time: float                      # 开始时间戳
    end_time: Optional[float] = None       # 结束时间戳
    status: SpanStatus = SpanStatus.RUNNING
    result_summary: Optional[str] = None   # 结果摘要（不存储完整结果）
    error_message: Optional[str] = None    # 错误信息
    input_size: int = 0                    # 输入大小（bytes）
    output_size: int = 0                   # 输出大小（bytes）
    metadata: dict = field(default_factory=dict)  # 额外元数据

    @property
    def duration_ms(self) -> Optional[int]:
        """执行耗时（毫秒）"""
        if self.end_time is None:
            return int((time.time() - self.start_time) * 1000)
        return int((self.end_time - self.start_time) * 1000)

    @property
    def is_finished(self) -> bool:
        """是否已完成"""
        return self.status != SpanStatus.RUNNING

    def finish(
        self,
        status: SpanStatus,
        result: Any = None,
        error: Optional[str] = None,
    ) -> None:
        """完成 Span 记录"""
        self.end_time = time.time()
        self.status = status
        self.error_message = error

        if result is not None:
            # 只存储摘要，避免存储大量数据
            try:
                result_str = json.dumps(result)
                self.output_size = len(result_str.encode("utf-8"))
                # 截断过长的结果
                if len(result_str) > 200:
                    self.result_summary = result_str[:200] + "..."
                else:
                    self.result_summary = result_str
            except (TypeError, ValueError):
                self.result_summary = str(result)[:200]
                self.output_size = len(self.result_summary.encode("utf-8"))

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "id": self.id,
            "trace_id": self.trace_id,
            "tool_name": self.tool_name,
            "server_name": self.server_name,
            "status": self.status.value,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_ms": self.duration_ms,
            "input_size": self.input_size,
            "output_size": self.output_size,
            "result_summary": self.result_summary,
            "error_message": self.error_message,
            "metadata": self.metadata,
        }


@dataclass
class ToolStats:
    """工具统计数据"""

    tool_name: str
    server_name: str
    total_calls: int = 0
    success_count: int = 0
    error_count: int = 0
    cancelled_count: int = 0
    timeout_count: int = 0
    total_duration_ms: int = 0
    min_duration_ms: Optional[int] = None
    max_duration_ms: Optional[int] = None
    last_called: Optional[float] = None
    last_error: Optional[str] = None

    @property
    def avg_duration_ms(self) -> Optional[float]:
        """平均耗时"""
        if self.total_calls == 0:
            return None
        return self.total_duration_ms / self.total_calls

    @property
    def success_rate(self) -> float:
        """成功率"""
        if self.total_calls == 0:
            return 0.0
        return self.success_count / self.total_calls

    @property
    def error_rate(self) -> float:
        """错误率"""
        if self.total_calls == 0:
            return 0.0
        return self.error_count / self.total_calls

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "tool_name": self.tool_name,
            "server_name": self.server_name,
            "total_calls": self.total_calls,
            "success_count": self.success_count,
            "error_count": self.error_count,
            "cancelled_count": self.cancelled_count,
            "timeout_count": self.timeout_count,
            "success_rate": round(self.success_rate, 4),
            "error_rate": round(self.error_rate, 4),
            "avg_duration_ms": round(self.avg_duration_ms, 2) if self.avg_duration_ms else None,
            "min_duration_ms": self.min_duration_ms,
            "max_duration_ms": self.max_duration_ms,
            "last_called": self.last_called,
            "last_error": self.last_error,
        }


@dataclass
class AggregatedStats:
    """聚合统计数据"""

    period_start: float             # 统计周期开始
    period_end: float               # 统计周期结束
    total_calls: int = 0
    total_success: int = 0
    total_errors: int = 0
    total_cancelled: int = 0
    total_timeout: int = 0
    unique_tools: int = 0
    unique_servers: int = 0
    tool_stats: dict[str, ToolStats] = field(default_factory=dict)
    server_stats: dict[str, int] = field(default_factory=dict)  # server -> call count
    hourly_distribution: dict[int, int] = field(default_factory=dict)  # hour -> count

    @property
    def overall_success_rate(self) -> float:
        """总体成功率"""
        if self.total_calls == 0:
            return 0.0
        return self.total_success / self.total_calls

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "period": {
                "start": self.period_start,
                "end": self.period_end,
                "start_iso": datetime.fromtimestamp(self.period_start).isoformat(),
                "end_iso": datetime.fromtimestamp(self.period_end).isoformat(),
            },
            "summary": {
                "total_calls": self.total_calls,
                "total_success": self.total_success,
                "total_errors": self.total_errors,
                "total_cancelled": self.total_cancelled,
                "total_timeout": self.total_timeout,
                "success_rate": round(self.overall_success_rate, 4),
                "unique_tools": self.unique_tools,
                "unique_servers": self.unique_servers,
            },
            "by_tool": {
                name: stats.to_dict()
                for name, stats in sorted(
                    self.tool_stats.items(),
                    key=lambda x: -x[1].total_calls
                )
            },
            "by_server": self.server_stats,
            "hourly_distribution": self.hourly_distribution,
        }


class MCPTelemetry:
    """MCP 可观测性管理器

    管理工具调用的追踪和统计。

    使用示例：
        telemetry = MCPTelemetry()

        # 开始 span
        span = telemetry.start_span("browser_click", "playwright", {"selector": "..."})

        try:
            result = await execute_tool(...)
            span.finish(SpanStatus.SUCCESS, result)
        except Exception as e:
            span.finish(SpanStatus.ERROR, error=str(e))

        # 获取统计
        stats = telemetry.get_stats(since=time.time() - 3600)
    """

    # Span 保留时间（秒）- 默认保留 24 小时
    SPAN_RETENTION = 86400
    # 最大 Span 数量
    MAX_SPANS = 10000
    # 清理间隔（秒）
    CLEANUP_INTERVAL = 300

    def __init__(self):
        self._spans: dict[str, ToolCallSpan] = {}  # span_id -> span
        self._trace_spans: dict[str, list[str]] = {}  # trace_id -> [span_ids]
        self._lock = asyncio.Lock()
        self._last_cleanup = time.time()

    def start_span(
        self,
        tool_name: str,
        server_name: str,
        arguments: dict,
        trace_id: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> ToolCallSpan:
        """开始新的 Span

        Args:
            tool_name: 工具名称
            server_name: MCP Server 名称
            arguments: 调用参数
            trace_id: 追踪 ID（可选，用于关联多次调用）
            metadata: 额外元数据

        Returns:
            ToolCallSpan 对象
        """
        span_id = str(uuid.uuid4())
        trace_id = trace_id or str(uuid.uuid4())

        # 计算输入大小
        try:
            args_str = json.dumps(arguments)
            input_size = len(args_str.encode("utf-8"))
        except (TypeError, ValueError):
            input_size = 0

        span = ToolCallSpan(
            id=span_id,
            trace_id=trace_id,
            tool_name=tool_name,
            server_name=server_name,
            arguments=arguments,
            start_time=time.time(),
            input_size=input_size,
            metadata=metadata or {},
        )

        # 存储 span
        self._spans[span_id] = span

        # 关联到 trace
        if trace_id not in self._trace_spans:
            self._trace_spans[trace_id] = []
        self._trace_spans[trace_id].append(span_id)

        logger.debug(f"Started span {span_id} for {server_name}/{tool_name}")

        return span

    def finish_span(
        self,
        span_id: str,
        status: SpanStatus,
        result: Any = None,
        error: Optional[str] = None,
    ) -> bool:
        """完成 Span

        Args:
            span_id: Span ID
            status: 最终状态
            result: 执行结果
            error: 错误信息

        Returns:
            True 如果成功完成
        """
        span = self._spans.get(span_id)
        if not span:
            logger.warning(f"Span not found: {span_id}")
            return False

        if span.is_finished:
            logger.warning(f"Span already finished: {span_id}")
            return False

        span.finish(status, result, error)

        logger.debug(
            f"Finished span {span_id}: {status.value} "
            f"({span.duration_ms}ms)"
        )

        return True

    def get_span(self, span_id: str) -> Optional[ToolCallSpan]:
        """获取 Span"""
        return self._spans.get(span_id)

    def get_trace_spans(self, trace_id: str) -> list[ToolCallSpan]:
        """获取同一 Trace 的所有 Span"""
        span_ids = self._trace_spans.get(trace_id, [])
        return [self._spans[sid] for sid in span_ids if sid in self._spans]

    def list_spans(
        self,
        server_name: Optional[str] = None,
        tool_name: Optional[str] = None,
        status: Optional[SpanStatus] = None,
        since: Optional[float] = None,
        limit: int = 100,
    ) -> list[ToolCallSpan]:
        """列出 Span

        Args:
            server_name: 按 Server 过滤
            tool_name: 按工具过滤
            status: 按状态过滤
            since: 起始时间戳
            limit: 返回数量限制

        Returns:
            ToolCallSpan 列表
        """
        spans = list(self._spans.values())

        if server_name:
            spans = [s for s in spans if s.server_name == server_name]

        if tool_name:
            spans = [s for s in spans if s.tool_name == tool_name]

        if status:
            spans = [s for s in spans if s.status == status]

        if since:
            spans = [s for s in spans if s.start_time >= since]

        # 按开始时间倒序
        spans.sort(key=lambda s: s.start_time, reverse=True)

        return spans[:limit]

    def get_stats(
        self,
        since: Optional[float] = None,
        until: Optional[float] = None,
    ) -> AggregatedStats:
        """获取聚合统计

        Args:
            since: 统计开始时间
            until: 统计结束时间

        Returns:
            AggregatedStats 对象
        """
        now = time.time()
        since = since or (now - 86400)  # 默认最近 24 小时
        until = until or now

        stats = AggregatedStats(
            period_start=since,
            period_end=until,
        )

        # 用于统计唯一项
        unique_tools: set[str] = set()
        unique_servers: set[str] = set()

        for span in self._spans.values():
            # 时间范围过滤
            if span.start_time < since or span.start_time > until:
                continue

            # 只统计已完成的
            if not span.is_finished:
                continue

            stats.total_calls += 1
            unique_tools.add(span.tool_name)
            unique_servers.add(span.server_name)

            # 按状态统计
            if span.status == SpanStatus.SUCCESS:
                stats.total_success += 1
            elif span.status == SpanStatus.ERROR:
                stats.total_errors += 1
            elif span.status == SpanStatus.CANCELLED:
                stats.total_cancelled += 1
            elif span.status == SpanStatus.TIMEOUT:
                stats.total_timeout += 1

            # 按工具统计
            tool_key = f"{span.server_name}/{span.tool_name}"
            if tool_key not in stats.tool_stats:
                stats.tool_stats[tool_key] = ToolStats(
                    tool_name=span.tool_name,
                    server_name=span.server_name,
                )

            tool_stat = stats.tool_stats[tool_key]
            tool_stat.total_calls += 1
            tool_stat.last_called = max(
                tool_stat.last_called or 0,
                span.start_time
            )

            if span.status == SpanStatus.SUCCESS:
                tool_stat.success_count += 1
            elif span.status == SpanStatus.ERROR:
                tool_stat.error_count += 1
                tool_stat.last_error = span.error_message
            elif span.status == SpanStatus.CANCELLED:
                tool_stat.cancelled_count += 1
            elif span.status == SpanStatus.TIMEOUT:
                tool_stat.timeout_count += 1

            # 耗时统计
            if span.duration_ms:
                tool_stat.total_duration_ms += span.duration_ms
                if tool_stat.min_duration_ms is None:
                    tool_stat.min_duration_ms = span.duration_ms
                else:
                    tool_stat.min_duration_ms = min(
                        tool_stat.min_duration_ms,
                        span.duration_ms
                    )
                if tool_stat.max_duration_ms is None:
                    tool_stat.max_duration_ms = span.duration_ms
                else:
                    tool_stat.max_duration_ms = max(
                        tool_stat.max_duration_ms,
                        span.duration_ms
                    )

            # 按 Server 统计
            stats.server_stats[span.server_name] = (
                stats.server_stats.get(span.server_name, 0) + 1
            )

            # 按小时统计
            hour = datetime.fromtimestamp(span.start_time).hour
            stats.hourly_distribution[hour] = (
                stats.hourly_distribution.get(hour, 0) + 1
            )

        stats.unique_tools = len(unique_tools)
        stats.unique_servers = len(unique_servers)

        return stats

    def get_tool_stats(
        self,
        tool_name: str,
        server_name: str,
        since: Optional[float] = None,
    ) -> ToolStats:
        """获取单个工具的统计

        Args:
            tool_name: 工具名称
            server_name: Server 名称
            since: 统计开始时间

        Returns:
            ToolStats 对象
        """
        since = since or (time.time() - 86400)

        stats = ToolStats(
            tool_name=tool_name,
            server_name=server_name,
        )

        for span in self._spans.values():
            if span.tool_name != tool_name or span.server_name != server_name:
                continue
            if span.start_time < since:
                continue
            if not span.is_finished:
                continue

            stats.total_calls += 1
            stats.last_called = max(
                stats.last_called or 0,
                span.start_time
            )

            if span.status == SpanStatus.SUCCESS:
                stats.success_count += 1
            elif span.status == SpanStatus.ERROR:
                stats.error_count += 1
                stats.last_error = span.error_message
            elif span.status == SpanStatus.CANCELLED:
                stats.cancelled_count += 1
            elif span.status == SpanStatus.TIMEOUT:
                stats.timeout_count += 1

            if span.duration_ms:
                stats.total_duration_ms += span.duration_ms
                if stats.min_duration_ms is None:
                    stats.min_duration_ms = span.duration_ms
                else:
                    stats.min_duration_ms = min(
                        stats.min_duration_ms,
                        span.duration_ms
                    )
                if stats.max_duration_ms is None:
                    stats.max_duration_ms = span.duration_ms
                else:
                    stats.max_duration_ms = max(
                        stats.max_duration_ms,
                        span.duration_ms
                    )

        return stats

    def get_top_tools(
        self,
        limit: int = 10,
        since: Optional[float] = None,
        sort_by: str = "calls",  # "calls", "errors", "duration"
    ) -> list[ToolStats]:
        """获取 Top 工具

        Args:
            limit: 返回数量
            since: 统计开始时间
            sort_by: 排序方式

        Returns:
            ToolStats 列表
        """
        stats = self.get_stats(since=since)

        tools = list(stats.tool_stats.values())

        if sort_by == "calls":
            tools.sort(key=lambda t: -t.total_calls)
        elif sort_by == "errors":
            tools.sort(key=lambda t: -t.error_count)
        elif sort_by == "duration":
            tools.sort(key=lambda t: -(t.avg_duration_ms or 0))

        return tools[:limit]

    def get_error_tools(
        self,
        threshold: float = 0.1,  # 10% 错误率
        since: Optional[float] = None,
        min_calls: int = 5,
    ) -> list[ToolStats]:
        """获取高错误率工具

        Args:
            threshold: 错误率阈值
            since: 统计开始时间
            min_calls: 最小调用次数

        Returns:
            ToolStats 列表（错误率超过阈值的工具）
        """
        stats = self.get_stats(since=since)

        problem_tools = [
            t for t in stats.tool_stats.values()
            if t.total_calls >= min_calls and t.error_rate >= threshold
        ]

        # 按错误率倒序
        problem_tools.sort(key=lambda t: -t.error_rate)

        return problem_tools

    async def cleanup(self) -> int:
        """清理过期的 Span

        Returns:
            清理的数量
        """
        async with self._lock:
            now = time.time()
            cutoff = now - self.SPAN_RETENTION

            # 找出过期的 span
            expired = [
                span_id for span_id, span in self._spans.items()
                if span.is_finished and span.end_time and span.end_time < cutoff
            ]

            # 删除过期 span
            for span_id in expired:
                span = self._spans.pop(span_id, None)
                if span:
                    # 从 trace 中移除
                    if span.trace_id in self._trace_spans:
                        try:
                            self._trace_spans[span.trace_id].remove(span_id)
                        except ValueError:
                            pass
                        # 如果 trace 为空，删除 trace
                        if not self._trace_spans[span.trace_id]:
                            del self._trace_spans[span.trace_id]

            # 如果超过最大数量，删除最老的
            if len(self._spans) > self.MAX_SPANS:
                sorted_spans = sorted(
                    self._spans.values(),
                    key=lambda s: s.start_time
                )
                excess = len(self._spans) - self.MAX_SPANS
                for span in sorted_spans[:excess]:
                    if span.id in self._spans:
                        del self._spans[span.id]
                        expired.append(span.id)

            if expired:
                logger.debug(f"Cleaned up {len(expired)} expired spans")

            self._last_cleanup = now
            return len(expired)

    async def cleanup_if_needed(self) -> None:
        """如果需要则执行清理"""
        if time.time() - self._last_cleanup > self.CLEANUP_INTERVAL:
            await self.cleanup()

    def clear(self) -> None:
        """清空所有数据"""
        self._spans.clear()
        self._trace_spans.clear()
        logger.info("Telemetry data cleared")


# ============ 全局单例 ============

_telemetry: Optional[MCPTelemetry] = None


def get_mcp_telemetry() -> MCPTelemetry:
    """获取全局可观测性管理器"""
    global _telemetry
    if _telemetry is None:
        _telemetry = MCPTelemetry()
    return _telemetry


__all__ = [
    "SpanStatus",
    "ToolCallSpan",
    "ToolStats",
    "AggregatedStats",
    "MCPTelemetry",
    "get_mcp_telemetry",
]
