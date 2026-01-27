"""批量并行处理器 - 提升论文处理吞吐量

目标：50篇论文处理时间 < 5分钟（从原来的5-10分钟/篇优化为6秒/篇）

Phase 3 可靠性增强：添加并发控制保护共享缓存
"""
import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Generic, Optional, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")
R = TypeVar("R")


class TaskStatus(str, Enum):
    """任务状态"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class BatchTask(Generic[T]):
    """批量任务项"""
    id: str
    data: T
    status: TaskStatus = TaskStatus.PENDING
    result: Any = None
    error: Optional[str] = None
    start_time: Optional[float] = None
    end_time: Optional[float] = None
    retry_count: int = 0

    @property
    def duration(self) -> float:
        if self.start_time and self.end_time:
            return self.end_time - self.start_time
        return 0.0


@dataclass
class BatchResult(Generic[R]):
    """批量处理结果"""
    total: int
    successful: int
    failed: int
    cancelled: int
    results: list[R]
    errors: list[dict]
    duration: float
    tasks_per_second: float

    def __repr__(self) -> str:
        return (
            f"BatchResult(total={self.total}, successful={self.successful}, "
            f"failed={self.failed}, duration={self.duration:.2f}s, "
            f"speed={self.tasks_per_second:.2f}/s)"
        )


class BatchProcessor(Generic[T, R]):
    """批量并行处理器

    特性：
    - 并发控制（Semaphore）
    - 进度回调
    - 失败重试
    - 取消支持
    - 结果缓存
    """

    def __init__(
        self,
        max_concurrency: int = 5,
        batch_size: int = 10,
        max_retries: int = 2,
        retry_delay: float = 1.0,
        timeout: float = 120.0,
    ):
        self.max_concurrency = max_concurrency
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.timeout = timeout

        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._cancelled = False
        self._progress_callback: Optional[Callable[[int, int, str], None]] = None
        self._result_cache: dict[str, R] = {}
        self._cache_lock = asyncio.Lock()  # Phase 3: 并发控制

    def set_progress_callback(
        self,
        callback: Callable[[int, int, str], None]
    ) -> None:
        """设置进度回调 (completed, total, current_task)"""
        self._progress_callback = callback

    def cancel(self) -> None:
        """取消处理"""
        self._cancelled = True
        logger.info("Batch processing cancelled")

    async def process(
        self,
        items: list[T],
        processor: Callable[[T], R],
        item_id_fn: Optional[Callable[[T], str]] = None,
        use_cache: bool = True,
    ) -> BatchResult[R]:
        """处理批量数据

        Args:
            items: 待处理数据列表
            processor: 处理函数 (async or sync)
            item_id_fn: 获取数据ID的函数（用于缓存）
            use_cache: 是否使用缓存

        Returns:
            BatchResult 包含所有处理结果
        """
        self._cancelled = False
        start_time = time.time()

        # 创建任务
        tasks: list[BatchTask[T]] = []
        for i, item in enumerate(items):
            task_id = item_id_fn(item) if item_id_fn else f"task_{i}"
            tasks.append(BatchTask(id=task_id, data=item))

        # 并行处理
        results: list[R] = []
        errors: list[dict] = []
        successful = 0
        failed = 0
        cancelled = 0

        # 使用gather处理所有任务
        async def process_task(task: BatchTask[T]) -> Optional[R]:
            nonlocal successful, failed, cancelled

            if self._cancelled:
                task.status = TaskStatus.CANCELLED
                cancelled += 1
                return None

            # 检查缓存（使用锁保护）
            if use_cache:
                async with self._cache_lock:
                    if task.id in self._result_cache:
                        task.status = TaskStatus.COMPLETED
                        task.result = self._result_cache[task.id]
                        successful += 1
                        return task.result

            async with self._semaphore:
                task.status = TaskStatus.RUNNING
                task.start_time = time.time()

                for attempt in range(self.max_retries + 1):
                    try:
                        if asyncio.iscoroutinefunction(processor):
                            result = await asyncio.wait_for(
                                processor(task.data),
                                timeout=self.timeout
                            )
                        else:
                            result = await asyncio.get_event_loop().run_in_executor(
                                None,
                                processor,
                                task.data
                            )

                        task.status = TaskStatus.COMPLETED
                        task.result = result
                        task.end_time = time.time()

                        # 缓存结果（使用锁保护）
                        if use_cache:
                            async with self._cache_lock:
                                self._result_cache[task.id] = result

                        successful += 1

                        # 进度回调
                        if self._progress_callback:
                            completed = successful + failed + cancelled
                            self._progress_callback(
                                completed,
                                len(tasks),
                                task.id
                            )

                        return result

                    except asyncio.TimeoutError:
                        task.error = f"Timeout after {self.timeout}s"
                        task.retry_count = attempt + 1

                    except Exception as e:
                        task.error = str(e)
                        task.retry_count = attempt + 1

                    # 重试等待
                    if attempt < self.max_retries:
                        await asyncio.sleep(self.retry_delay * (attempt + 1))

                # 所有重试失败
                task.status = TaskStatus.FAILED
                task.end_time = time.time()
                failed += 1
                errors.append({
                    "task_id": task.id,
                    "error": task.error,
                    "retries": task.retry_count,
                })

                return None

        # 并行执行所有任务
        task_results = await asyncio.gather(
            *[process_task(task) for task in tasks],
            return_exceptions=True
        )

        # 过滤有效结果
        results = [r for r in task_results if r is not None]

        duration = time.time() - start_time
        tasks_per_second = len(items) / duration if duration > 0 else 0

        return BatchResult(
            total=len(items),
            successful=successful,
            failed=failed,
            cancelled=cancelled,
            results=results,
            errors=errors,
            duration=duration,
            tasks_per_second=tasks_per_second,
        )

    async def process_in_batches(
        self,
        items: list[T],
        processor: Callable[[T], R],
        batch_callback: Optional[Callable[[int, BatchResult], None]] = None,
    ) -> BatchResult[R]:
        """分批处理（适合大量数据）

        Args:
            items: 待处理数据
            processor: 处理函数
            batch_callback: 每批完成后的回调

        Returns:
            合并后的BatchResult
        """
        all_results: list[R] = []
        all_errors: list[dict] = []
        total_successful = 0
        total_failed = 0
        start_time = time.time()

        batches = self._chunk(items, self.batch_size)

        for i, batch in enumerate(batches):
            if self._cancelled:
                break

            logger.info(f"Processing batch {i + 1}/{len(batches)} ({len(batch)} items)")

            result = await self.process(batch, processor)

            all_results.extend(result.results)
            all_errors.extend(result.errors)
            total_successful += result.successful
            total_failed += result.failed

            if batch_callback:
                batch_callback(i + 1, result)

        duration = time.time() - start_time

        return BatchResult(
            total=len(items),
            successful=total_successful,
            failed=total_failed,
            cancelled=len(items) - total_successful - total_failed,
            results=all_results,
            errors=all_errors,
            duration=duration,
            tasks_per_second=len(items) / duration if duration > 0 else 0,
        )

    def _chunk(self, items: list[T], size: int) -> list[list[T]]:
        """分块"""
        return [items[i:i + size] for i in range(0, len(items), size)]

    async def clear_cache(self) -> None:
        """清除缓存（异步，使用锁保护）"""
        async with self._cache_lock:
            self._result_cache.clear()

    def get_cache_stats(self) -> dict:
        """获取缓存统计（同步，只读操作）"""
        return {
            "size": len(self._result_cache),
            "keys": list(self._result_cache.keys())[:10],
        }


# ============ 论文处理专用 ============

class PaperBatchProcessor:
    """论文批量处理器"""

    def __init__(
        self,
        max_concurrency: int = 5,
        timeout: float = 180.0,
    ):
        self.processor = BatchProcessor[dict, dict](
            max_concurrency=max_concurrency,
            batch_size=10,
            timeout=timeout,
        )

    async def analyze_papers(
        self,
        papers: list[dict],
        reader,
        analyst,
        progress_callback: Optional[Callable] = None,
    ) -> BatchResult[dict]:
        """批量分析论文

        Pipeline: Reader.read() → Analyst.analyze()
        """
        if progress_callback:
            self.processor.set_progress_callback(progress_callback)

        async def analyze_single(paper: dict) -> dict:
            # 1. Reader 阅读
            reader_result = await reader.read(paper)

            # 2. Analyst 分析
            analysis_result = await analyst.analyze(
                paper=paper,
                reader_result=reader_result,
            )

            return {
                "paper_id": paper.get("id", ""),
                "title": paper.get("title", ""),
                "reader_result": reader_result,
                "analysis": analysis_result,
            }

        return await self.processor.process(
            items=papers,
            processor=analyze_single,
            item_id_fn=lambda p: p.get("id", ""),
        )

    async def quick_scan(
        self,
        papers: list[dict],
        reader,
        filter_fn: Optional[Callable[[dict], bool]] = None,
    ) -> list[dict]:
        """快速扫描筛选论文

        只进行Reader阅读，用于快速筛选高相关论文
        """
        result = await self.processor.process(
            items=papers,
            processor=reader.quick_read,
            item_id_fn=lambda p: p.get("id", ""),
        )

        filtered = result.results
        if filter_fn:
            filtered = [r for r in filtered if filter_fn(r)]

        return filtered


# ============ 便捷函数 ============

async def parallel_map(
    items: list[T],
    func: Callable[[T], R],
    max_concurrency: int = 10,
) -> list[R]:
    """简单的并行映射"""
    semaphore = asyncio.Semaphore(max_concurrency)

    async def process(item: T) -> R:
        async with semaphore:
            if asyncio.iscoroutinefunction(func):
                return await func(item)
            return func(item)

    return await asyncio.gather(*[process(item) for item in items])


async def parallel_filter(
    items: list[T],
    predicate: Callable[[T], bool],
    max_concurrency: int = 10,
) -> list[T]:
    """并行过滤"""
    semaphore = asyncio.Semaphore(max_concurrency)

    async def check(item: T) -> tuple[T, bool]:
        async with semaphore:
            if asyncio.iscoroutinefunction(predicate):
                result = await predicate(item)
            else:
                result = predicate(item)
            return item, result

    results = await asyncio.gather(*[check(item) for item in items])
    return [item for item, keep in results if keep]


# ============ 全局实例 ============

_paper_processor: Optional[PaperBatchProcessor] = None


def get_paper_processor() -> PaperBatchProcessor:
    """获取论文批量处理器"""
    global _paper_processor
    if _paper_processor is None:
        _paper_processor = PaperBatchProcessor()
    return _paper_processor
