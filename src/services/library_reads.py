"""Bounded, per-database workers for the desktop library's read-only routes."""

import asyncio
import sqlite3
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from functools import partial
from pathlib import Path
from queue import SimpleQueue
from typing import TypeVar

_Result = TypeVar("_Result")


class LibraryReads:
    # SQLite row decoding contends for the GIL. More workers also duplicate its page cache.
    WORKERS = 3

    def __init__(self, path: Path):
        self._path = path
        self._worker = threading.local()
        self._connections: SimpleQueue[sqlite3.Connection] = SimpleQueue()
        self._lock = threading.Lock()
        self._executor: ThreadPoolExecutor | None = None

    @property
    def current(self) -> sqlite3.Connection | None:
        return getattr(self._worker, "connection", None)

    async def run(self, fn: Callable[..., _Result], /, *args, **kwargs) -> _Result:
        loop = asyncio.get_running_loop()
        with self._lock:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=self.WORKERS,
                    thread_name_prefix="library-read",
                )
            future = loop.run_in_executor(
                self._executor,
                copy_context().run,
                self._snapshot,
                partial(fn, *args, **kwargs),
            )
        return await future

    def _snapshot(self, operation: Callable[[], _Result]) -> _Result:
        conn = self.current
        if conn is None:
            # Only this worker executes SQL. Shutdown closes it after all workers have exited.
            conn = sqlite3.connect(str(self._path), check_same_thread=False)
            conn.execute("PRAGMA query_only=ON")
            self._worker.connection = conn
            self._connections.put(conn)
        with conn:
            conn.execute("BEGIN")
            return operation()

    def close(self) -> None:
        with self._lock:
            if self._executor is not None:
                self._executor.shutdown(wait=True)
                self._executor = None
            while not self._connections.empty():
                self._connections.get_nowait().close()
