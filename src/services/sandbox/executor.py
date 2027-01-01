"""
沙箱执行器 —— 全系统唯一的代码执行入口。

隔离手段与其层级（**如实标注，不粉饰**）：

  独立解释器进程        OS 层。与后端进程完全分离，崩溃/OOM 不波及主程序。
  工作目录限定          OS 层。cwd = data/code_execution/<job_id>/，产物只从这里收。
  环境变量白名单        OS 层。API key / DB 路径 / OPENAI_* 一律不进子进程。
  Job Object 资源上限   OS 层。内存 512MB、活动进程数 1（禁止再 fork）、句柄关闭即杀树。
  超时                  OS 层。到点杀整棵进程树。
  输出上限              应用层。边读边截断，防日志把内存撑爆。
  禁网                  **语言层，不是 OS 层**。见下方 _BOOT_TEMPLATE 的说明。

明确不提供的保证：
  - 不做文件系统 ACL。用户代码理论上仍能读到当前用户可读的文件。挡住的是
    「凭据泄漏」与「资源失控」，不是「运行完全不可信的代码」。
  - 禁网只挡得住模型误用，挡不住蓄意绕过。真正的硬禁网要走 WFP/防火墙层。
  这个边界对「本地单机、代码由用户自己配置的模型生成」是合适的，但不能
  对外宣称是通用沙箱。
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence
from uuid import uuid4

from src.config import get_settings

from .runtime import SandboxUnavailableError, resolve_sandbox_python

logger = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"

# ==================== 限额 ====================

MAX_CODE_SIZE = 100 * 1024          # 100KB 源码
MAX_OUTPUT_SIZE = 1 * 1024 * 1024   # 1MB stdout/stderr（各自独立计）
MAX_TIMEOUT = 60
DEFAULT_TIMEOUT = 30
# Job Object 的 ProcessMemoryLimit 卡的是**已提交内存**，不是常驻内存。
# numpy + matplotlib 光是 import 就要提交好几百 MB，512MB 会让正常的画图脚本
# 直接 MemoryError（实测如此），所以放到 1.5GB —— 够跑数据分析，又拦得住
# 「不小心分配 8GB」这类失控。
MEMORY_LIMIT_BYTES = 1536 * 1024 * 1024
MAX_OUTPUT_FILES = 20

BOOT_NAME = "_sandbox_boot.py"
SCRIPT_NAME = "script.py"

# 收集产物时忽略的文件
_INTERNAL_FILES = {BOOT_NAME, SCRIPT_NAME}


# ==================== 引导脚本 ====================
#
# 为什么用引导脚本而不是 sitecustomize.py：embeddable 版 Python 一旦存在
# `._pth` 文件就**完全忽略 PYTHONPATH**，sitecustomize 根本注入不进去。
# 引导脚本则是显式的第一个参数，无论跑内联代码还是技能包脚本都一致生效。
_BOOT_TEMPLATE = '''\
# -*- coding: utf-8 -*-
"""沙箱引导（自动生成，勿手改）。装好防护后用 runpy 执行真正的目标脚本。"""
import runpy
import sys

BLOCK_NETWORK = {block_network!r}
TARGET = {target!r}
ARGV = {argv!r}

if BLOCK_NETWORK:
    # 语言层禁网：把出站入口换成抛异常。
    # 这**挡的是模型误用**（比如随手 requests.get 一个 URL），不挡蓄意绕过 ——
    # 用户代码完全可以自己 import 一份干净的 socket 或走 ctypes。要硬禁网得上
    # WFP/防火墙层，本项目暂不做。这一点在计划与文档里都写明了，不假装是硬边界。
    import socket

    class NetworkBlocked(PermissionError):
        pass

    _MSG = (
        "沙箱默认禁止网络访问。如果这段代码确实需要联网，"
        "请以 allow_network=true 重新调用 execute_code（会单独向用户申请授权）。"
    )

    def _blocked(*args, **kwargs):
        raise NetworkBlocked(_MSG)

    socket.socket.connect = _blocked
    socket.socket.connect_ex = _blocked
    socket.create_connection = _blocked
    try:
        socket.socket.sendto = _blocked
    except AttributeError:
        pass

sys.argv = [TARGET] + list(ARGV)
runpy.run_path(TARGET, run_name="__main__")
'''


# ==================== 结果 ====================

@dataclass
class SandboxResult:
    job_id: str
    status: str                      # success | error | timeout | unavailable
    stdout: str = ""
    stderr: str = ""
    exit_code: Optional[int] = None
    duration_ms: int = 0
    files_produced: list[dict] = field(default_factory=list)
    error_message: Optional[str] = None
    stdout_truncated: bool = False
    stderr_truncated: bool = False

    def to_dict(self) -> dict:
        return {
            "job_id": self.job_id,
            "status": self.status,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "exit_code": self.exit_code,
            "duration_ms": self.duration_ms,
            "files_produced": self.files_produced,
            "error_message": self.error_message,
            "stdout_truncated": self.stdout_truncated,
            "stderr_truncated": self.stderr_truncated,
        }


# ==================== 环境变量白名单 ====================

def _build_env(runtime_dir: Path, job_dir: Path) -> dict[str, str]:
    """
    只放行子进程跑得起来所必需的变量。

    旧的 code_executor.py 用 `os.environ.copy()`，等于把 OPENAI_API_KEY、
    数据库路径、代理地址原封不动交给用户代码。这里反过来：默认什么都不给。
    """
    env: dict[str, str] = {
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
        "PYTHONNOUSERSITE": "1",
        # 每个隔离任务都应在自己的内存限额内运行。
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        # 按需导入 matplotlib 时使用无界面后端，纯文本脚本无需预加载绘图库。
        "MPLBACKEND": "Agg",
        "MPLCONFIGDIR": str(job_dir / ".mplconfig"),
        "HOME": str(job_dir),
        "USERPROFILE": str(job_dir),
        "TEMP": str(job_dir),
        "TMP": str(job_dir),
        # PATH 只含运行时自身 —— 既不给 conda，也不给用户 PATH 上的任何工具
        "PATH": str(runtime_dir),
    }
    if IS_WINDOWS:
        # 这几个不给的话 Windows 上连 CreateProcess / DLL 加载都会出问题
        for key in ("SystemRoot", "SystemDrive", "windir", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE"):
            val = os.environ.get(key)
            if val:
                env[key] = val
        env["PATH"] = os.pathsep.join(
            [str(runtime_dir), str(Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32")]
        )
    return env


# ==================== Job Object（Windows 资源上限） ====================

class _JobObject:
    """
    Windows Job Object 包装。拿不到 pywin32 时降级为「无资源上限」并明确记日志，
    绝不静默假装限制生效。
    """

    def __init__(self) -> None:
        self._handle = None
        self._win32job = None
        if not IS_WINDOWS:
            return
        try:
            import win32job  # type: ignore
        except ImportError:
            logger.warning("[sandbox] 未安装 pywin32，本次执行没有内存/子进程上限（超时仍然生效）")
            return

        self._win32job = win32job
        try:
            handle = win32job.CreateJobObject(None, "")
            info = win32job.QueryInformationJobObject(
                handle, win32job.JobObjectExtendedLimitInformation
            )
            basic = info["BasicLimitInformation"]
            basic["LimitFlags"] = (
                win32job.JOB_OBJECT_LIMIT_PROCESS_MEMORY
                | win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
                | win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            )
            basic["ActiveProcessLimit"] = 1  # 用户代码不许再拉起子进程
            info["ProcessMemoryLimit"] = MEMORY_LIMIT_BYTES
            win32job.SetInformationJobObject(
                handle, win32job.JobObjectExtendedLimitInformation, info
            )
            self._handle = handle
        except Exception as e:  # pragma: no cover - 取决于系统策略
            logger.warning(f"[sandbox] Job Object 创建失败，本次执行无资源上限：{e}")
            self._handle = None

    @property
    def active(self) -> bool:
        return self._handle is not None

    def assign(self, pid: int) -> None:
        """
        把子进程收进 Job。

        竞态说明：进程是先创建后加入的，中间有微秒级窗口。窗口内跑的是解释器
        自身的启动流程（还没读到用户代码），因此实际风险可忽略；换成
        CREATE_SUSPENDED + ResumeThread 需要绕开 subprocess 直接调
        win32process.CreateProcess，收益不抵复杂度。
        """
        if not self._handle or not self._win32job:
            return
        try:
            import win32api  # type: ignore
            import win32con  # type: ignore

            perm = win32con.PROCESS_TERMINATE | win32con.PROCESS_SET_QUOTA
            proc_handle = win32api.OpenProcess(perm, False, pid)
            try:
                self._win32job.AssignProcessToJobObject(self._handle, proc_handle)
            finally:
                win32api.CloseHandle(proc_handle)
        except Exception as e:  # pragma: no cover
            logger.warning(f"[sandbox] 进程 {pid} 加入 Job Object 失败，资源上限未生效：{e}")

    def close(self) -> None:
        """关闭句柄。因为设了 KILL_ON_JOB_CLOSE，这一步会杀掉整棵进程树。"""
        if not self._handle:
            return
        try:
            import win32api  # type: ignore

            win32api.CloseHandle(self._handle)
        except Exception:
            pass
        finally:
            self._handle = None


def _kill_tree(proc: subprocess.Popen) -> None:
    """兜底杀进程树（Job Object 不可用时）。"""
    if proc.poll() is not None:
        return
    if IS_WINDOWS:
        try:
            killed = subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                timeout=10,
            )
            if killed.returncode == 0 or proc.poll() is not None:
                return
        except Exception:
            pass
    try:
        proc.kill()
    except Exception:
        pass


def _read_capped(stream, cap: int) -> tuple[str, bool]:
    """把流读到上限为止，超出部分丢弃（但仍读完，避免子进程写管道阻塞）。"""
    chunks: list[bytes] = []
    total = 0
    truncated = False
    try:
        for line in iter(stream.readline, b""):
            if total < cap:
                room = cap - total
                chunks.append(line[:room])
                total += min(len(line), room)
                if len(line) > room:
                    truncated = True
            else:
                truncated = True
    except Exception:
        pass
    finally:
        try:
            stream.close()
        except Exception:
            pass
    return b"".join(chunks).decode("utf-8", errors="replace"), truncated


# ==================== 执行器 ====================

class SandboxExecutor:
    """受控的 Python 代码执行器。"""

    def __init__(self, db_path: Optional[Path] = None, work_dir: Optional[Path] = None):
        settings = get_settings()
        # 必须取绝对路径：子进程的 cwd 就是作业目录，settings.data_dir 若是相对
        # 路径（默认就是 "data"），传给子进程的脚本路径会被二次拼接成
        # <job_dir>/data/code_execution/<job_id>/... 而找不到文件。
        self.db_path = Path(db_path or (settings.data_dir / "paperagent.db")).resolve()
        self.work_dir = Path(work_dir or (settings.data_dir / "code_execution")).resolve()
        self.work_dir.mkdir(parents=True, exist_ok=True)

    # ---------- 对外 ----------

    async def run_code(
        self,
        code: str,
        *,
        timeout: int = DEFAULT_TIMEOUT,
        allow_network: bool = False,
        session_id: str = "",
        message_id: str = "",
    ) -> SandboxResult:
        """执行一段内联 Python 代码。"""
        if len(code) > MAX_CODE_SIZE:
            return SandboxResult(
                job_id="",
                status="error",
                error_message=f"代码超过 {MAX_CODE_SIZE // 1024}KB 上限",
            )

        job_id = str(uuid4())
        job_dir = self._prepare_job_dir(job_id)
        target = job_dir / SCRIPT_NAME
        target.write_text(code, encoding="utf-8")

        return await self._execute(
            job_id=job_id,
            job_dir=job_dir,
            target=target,
            argv=[],
            timeout=timeout,
            allow_network=allow_network,
            record_code=code,
            session_id=session_id,
            message_id=message_id,
        )

    async def run_script(
        self,
        script_path: Path,
        *,
        argv: Sequence[str] = (),
        timeout: int = DEFAULT_TIMEOUT,
        allow_network: bool = False,
        session_id: str = "",
        message_id: str = "",
    ) -> SandboxResult:
        """
        执行一个已存在的 .py 文件（技能包脚本）。

        脚本**原地**执行（cwd 仍是作业目录，脚本本身留在技能包里），这样它
        `import` 同目录的模块、读同目录的数据文件都能正常工作。调用方负责
        保证 script_path 已通过路径校验 —— 见 skills_registry.read_resource
        的同一套 resolve + is_relative_to 检查。
        """
        script_path = Path(script_path).resolve()
        if not script_path.is_file():
            return SandboxResult(job_id="", status="error", error_message=f"脚本不存在：{script_path}")

        job_id = str(uuid4())
        job_dir = self._prepare_job_dir(job_id)
        try:
            record_code = script_path.read_text(encoding="utf-8")[:MAX_CODE_SIZE]
        except Exception:
            record_code = f"<script: {script_path}>"

        return await self._execute(
            job_id=job_id,
            job_dir=job_dir,
            target=script_path,
            argv=list(argv),
            timeout=timeout,
            allow_network=allow_network,
            record_code=record_code,
            session_id=session_id,
            message_id=message_id,
        )

    def cleanup_job(self, job_id: str) -> None:
        """删除作业目录（产物已入库/已读取后调用）。"""
        job_dir = self.work_dir / job_id
        if job_dir.exists():
            shutil.rmtree(job_dir, ignore_errors=True)

    # ---------- 内部 ----------

    def _prepare_job_dir(self, job_id: str) -> Path:
        job_dir = self.work_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        (job_dir / ".mplconfig").mkdir(exist_ok=True)
        return job_dir

    async def _execute(
        self,
        *,
        job_id: str,
        job_dir: Path,
        target: Path,
        argv: list[str],
        timeout: int,
        allow_network: bool,
        record_code: str,
        session_id: str,
        message_id: str,
    ) -> SandboxResult:
        timeout = max(1, min(int(timeout or DEFAULT_TIMEOUT), MAX_TIMEOUT))

        try:
            python_exe = resolve_sandbox_python()
        except SandboxUnavailableError as e:
            logger.error(f"[sandbox] 运行时不可用：{e}")
            return SandboxResult(job_id=job_id, status="unavailable", error_message=str(e))

        boot = job_dir / BOOT_NAME
        boot.write_text(
            _BOOT_TEMPLATE.format(
                block_network=not allow_network,
                target=str(target),
                argv=argv,
            ),
            encoding="utf-8",
        )

        env = _build_env(python_exe.parent, job_dir)
        # -s 不加载用户 site-packages，-B 不写 .pyc。
        # 刻意**不用** -I / -E：那会连 PYTHONIOENCODING 一起忽略，Windows 下中文
        # 输出会变成 cp936 乱码。PYTHONPATH 本来就被 embeddable 的 ._pth 屏蔽了。
        cmd = [str(python_exe), "-s", "-B", str(boot)]

        self._record_start(job_id, session_id, message_id, record_code)

        started = time.monotonic()
        result = await asyncio.to_thread(
            self._run_blocking, job_id, cmd, job_dir, env, timeout
        )
        result.duration_ms = int((time.monotonic() - started) * 1000)
        result.files_produced = self._collect_output_files(job_dir)

        self._record_finish(job_id, result)
        logger.info(
            f"[sandbox] job {job_id[:8]} {result.status} "
            f"exit={result.exit_code} {result.duration_ms}ms 网络={'开' if allow_network else '关'}"
        )
        return result

    def _run_blocking(
        self, job_id: str, cmd: list[str], job_dir: Path, env: dict, timeout: int
    ) -> SandboxResult:
        job = _JobObject()
        creationflags = 0
        if IS_WINDOWS:
            creationflags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(job_dir),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=creationflags,
            )
        except Exception as e:
            job.close()
            return SandboxResult(job_id=job_id, status="error", error_message=f"进程启动失败：{e}")

        job.assign(proc.pid)

        out_box: dict[str, tuple[str, bool]] = {}
        threads = []
        for key, stream in (("out", proc.stdout), ("err", proc.stderr)):
            t = threading.Thread(
                target=lambda k=key, s=stream: out_box.__setitem__(k, _read_capped(s, MAX_OUTPUT_SIZE)),
                daemon=True,
            )
            t.start()
            threads.append(t)

        timed_out = False
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            # 先关闭当前作业，不等待外部 taskkill 启动。未加入作业时仍走兜底。
            if job.active:
                job.close()
                try:
                    proc.wait(timeout=0.1)
                except subprocess.TimeoutExpired:
                    pass
            _kill_tree(proc)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        finally:
            for t in threads:
                t.join(timeout=5)
            # KILL_ON_JOB_CLOSE：关句柄即收掉可能残留的孙进程
            job.close()

        stdout, out_trunc = out_box.get("out", ("", False))
        stderr, err_trunc = out_box.get("err", ("", False))
        exit_code = proc.returncode

        if timed_out:
            status = "timeout"
            error_message = f"执行超过 {timeout} 秒，已终止"
        elif exit_code == 0:
            status = "success"
            error_message = None
        else:
            status = "error"
            error_message = f"进程退出码 {exit_code}"

        return SandboxResult(
            job_id=job_id,
            status=status,
            stdout=stdout,
            stderr=stderr,
            exit_code=exit_code,
            error_message=error_message,
            stdout_truncated=out_trunc,
            stderr_truncated=err_trunc,
        )

    def _collect_output_files(self, job_dir: Path) -> list[dict]:
        """收集用户代码在作业目录里生成的文件（引导脚本与内部目录除外）。"""
        files: list[dict] = []
        try:
            for path in sorted(job_dir.iterdir()):
                if path.name in _INTERNAL_FILES or path.name.startswith("."):
                    continue
                if not path.is_file():
                    continue
                files.append(
                    {
                        "name": path.name,
                        "path": str(path),
                        "size": path.stat().st_size,
                    }
                )
                if len(files) >= MAX_OUTPUT_FILES:
                    break
        except OSError as e:
            logger.warning(f"[sandbox] 收集产物失败：{e}")
        return files

    # ---------- 审计记录 ----------

    def _record_start(self, job_id: str, session_id: str, message_id: str, code: str) -> None:
        """写入执行记录。表结构见 database.py 的 code_executions（未改动）。"""
        try:
            with closing(sqlite3.connect(self.db_path, timeout=10)) as conn:
                conn.execute(
                    """INSERT INTO code_executions
                       (id, session_id, message_id, language, code, status, created_at)
                       VALUES (?, ?, ?, 'python', ?, 'running', ?)""",
                    (job_id, session_id or "", message_id or "", code, datetime.utcnow().isoformat()),
                )
                conn.commit()
        except sqlite3.Error as e:
            # 审计写失败不该阻断执行，但必须留痕
            logger.warning(f"[sandbox] 写执行记录失败：{e}")

    def _record_finish(self, job_id: str, result: SandboxResult) -> None:
        try:
            with closing(sqlite3.connect(self.db_path, timeout=10)) as conn:
                conn.execute(
                    """UPDATE code_executions SET
                       status = ?, stdout = ?, stderr = ?, exit_code = ?,
                       runtime_ms = ?, output_files = ?
                       WHERE id = ?""",
                    (
                        result.status,
                        result.stdout,
                        result.stderr,
                        result.exit_code,
                        result.duration_ms,
                        json.dumps([f["name"] for f in result.files_produced], ensure_ascii=False),
                        job_id,
                    ),
                )
                conn.commit()
        except sqlite3.Error as e:
            logger.warning(f"[sandbox] 更新执行记录失败：{e}")


_executor: Optional[SandboxExecutor] = None


def get_sandbox_executor() -> SandboxExecutor:
    global _executor
    if _executor is None:
        _executor = SandboxExecutor()
    return _executor
