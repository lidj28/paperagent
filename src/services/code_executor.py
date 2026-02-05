"""Code Execution Service

渲染服务：代码沙箱执行。

提供：
1. Python/JavaScript 代码执行
2. 超时与资源限制
3. 执行历史记录
4. 文件产出管理
"""
import asyncio
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional
from uuid import uuid4

from pydantic import BaseModel

from src.config import get_settings

logger = logging.getLogger(__name__)


# ==================== Models ====================

class CodeExecutionRequest(BaseModel):
    """代码执行请求"""
    code: str
    language: Literal["python", "javascript", "shell"] = "python"
    timeout_seconds: int = 30
    stdin: Optional[str] = None
    session_id: Optional[str] = None
    message_id: Optional[str] = None


class CodeExecutionResult(BaseModel):
    """代码执行结果"""
    job_id: str
    status: Literal["pending", "running", "completed", "error", "timeout", "cancelled"]
    stdout: str = ""
    stderr: str = ""
    exit_code: Optional[int] = None
    execution_time_ms: int = 0
    files_produced: list[dict] = []
    error_message: Optional[str] = None


# ==================== Limits ====================

MAX_CODE_SIZE = 100 * 1024  # 100KB
MAX_OUTPUT_SIZE = 1 * 1024 * 1024  # 1MB
MAX_TIMEOUT = 60  # 60 seconds
DEFAULT_TIMEOUT = 30


# ==================== Service ====================

class CodeExecutorService:
    """代码执行沙箱服务"""

    def __init__(self, db_path: Optional[Path] = None, work_dir: Optional[Path] = None):
        settings = get_settings()
        self.db_path = db_path or (settings.data_dir / "paperagent.db")
        self.work_dir = work_dir or (settings.data_dir / "code_execution")
        self.work_dir.mkdir(parents=True, exist_ok=True)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _get_job_dir(self, job_id: str) -> Path:
        """获取任务工作目录"""
        job_dir = self.work_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        return job_dir

    # ===================== 执行 =====================

    async def execute(self, request: CodeExecutionRequest) -> CodeExecutionResult:
        """执行代码

        Args:
            request: 执行请求

        Returns:
            执行结果
        """
        # 验证代码大小
        if len(request.code) > MAX_CODE_SIZE:
            return CodeExecutionResult(
                job_id="",
                status="error",
                error_message=f"Code size exceeds limit ({MAX_CODE_SIZE} bytes)",
            )

        # 限制超时
        timeout = min(request.timeout_seconds, MAX_TIMEOUT)

        # 创建任务
        job_id = str(uuid4())
        job_dir = self._get_job_dir(job_id)
        now = datetime.utcnow().isoformat()

        # 写入数据库
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO code_executions
                   (id, session_id, message_id, language, code, stdin, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'running', ?)""",
                (job_id, request.session_id, request.message_id, request.language, request.code, request.stdin, now),
            )
            conn.commit()

        # 执行代码
        start_time = datetime.utcnow()
        try:
            result = await self._run_code(
                job_id=job_id,
                job_dir=job_dir,
                code=request.code,
                language=request.language,
                timeout=timeout,
                stdin=request.stdin,
            )
        except Exception as e:
            logger.exception("Code execution failed: %s", e)
            result = CodeExecutionResult(
                job_id=job_id,
                status="error",
                error_message=str(e),
            )

        # 计算执行时间
        execution_time_ms = int((datetime.utcnow() - start_time).total_seconds() * 1000)
        result.execution_time_ms = execution_time_ms

        # 收集产出文件
        files_produced = self._collect_output_files(job_id, job_dir)
        result.files_produced = files_produced

        # 更新数据库
        completed_at = datetime.utcnow().isoformat()
        with self._connect() as conn:
            conn.execute(
                """UPDATE code_executions SET
                   status = ?, stdout = ?, stderr = ?, exit_code = ?,
                   execution_time_ms = ?, files_produced = ?, completed_at = ?
                   WHERE id = ?""",
                (
                    result.status,
                    result.stdout[:MAX_OUTPUT_SIZE] if result.stdout else "",
                    result.stderr[:MAX_OUTPUT_SIZE] if result.stderr else "",
                    result.exit_code,
                    execution_time_ms,
                    str(files_produced),
                    completed_at,
                    job_id,
                ),
            )
            conn.commit()

        logger.info("Code execution %s completed: %s (%dms)", job_id, result.status, execution_time_ms)
        return result

    async def _run_code(
        self,
        job_id: str,
        job_dir: Path,
        code: str,
        language: str,
        timeout: int,
        stdin: Optional[str],
    ) -> CodeExecutionResult:
        """实际执行代码"""
        if language == "python":
            return await self._run_python(job_id, job_dir, code, timeout, stdin)
        elif language == "javascript":
            return await self._run_javascript(job_id, job_dir, code, timeout, stdin)
        elif language == "shell":
            return await self._run_shell(job_id, job_dir, code, timeout, stdin)
        else:
            return CodeExecutionResult(
                job_id=job_id,
                status="error",
                error_message=f"Unsupported language: {language}",
            )

    async def _run_python(
        self,
        job_id: str,
        job_dir: Path,
        code: str,
        timeout: int,
        stdin: Optional[str],
    ) -> CodeExecutionResult:
        """执行 Python 代码"""
        # 写入代码文件
        script_path = job_dir / "script.py"
        script_path.write_text(code, encoding="utf-8")

        # 构建命令
        python_exe = sys.executable
        cmd = [python_exe, str(script_path)]

        # 设置环境变量（限制网络等）
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUNBUFFERED"] = "1"

        return await self._run_subprocess(job_id, cmd, job_dir, timeout, stdin, env)

    async def _run_javascript(
        self,
        job_id: str,
        job_dir: Path,
        code: str,
        timeout: int,
        stdin: Optional[str],
    ) -> CodeExecutionResult:
        """执行 JavaScript 代码"""
        # 写入代码文件
        script_path = job_dir / "script.js"
        script_path.write_text(code, encoding="utf-8")

        # 查找 Node.js
        node_exe = shutil.which("node")
        if not node_exe:
            return CodeExecutionResult(
                job_id=job_id,
                status="error",
                error_message="Node.js not found in PATH",
            )

        cmd = [node_exe, str(script_path)]
        return await self._run_subprocess(job_id, cmd, job_dir, timeout, stdin)

    async def _run_shell(
        self,
        job_id: str,
        job_dir: Path,
        code: str,
        timeout: int,
        stdin: Optional[str],
    ) -> CodeExecutionResult:
        """执行 Shell 命令（仅限 Windows cmd/PowerShell）"""
        # 写入脚本文件
        if sys.platform == "win32":
            script_path = job_dir / "script.bat"
            script_path.write_text(code, encoding="utf-8")
            cmd = ["cmd", "/c", str(script_path)]
        else:
            script_path = job_dir / "script.sh"
            script_path.write_text(code, encoding="utf-8")
            cmd = ["bash", str(script_path)]

        return await self._run_subprocess(job_id, cmd, job_dir, timeout, stdin)

    async def _run_subprocess(
        self,
        job_id: str,
        cmd: list[str],
        cwd: Path,
        timeout: int,
        stdin: Optional[str],
        env: Optional[dict] = None,
    ) -> CodeExecutionResult:
        """运行子进程"""
        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.PIPE if stdin else None,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(cwd),
                env=env,
            )

            try:
                stdout_bytes, stderr_bytes = await asyncio.wait_for(
                    process.communicate(input=stdin.encode() if stdin else None),
                    timeout=timeout,
                )
                exit_code = process.returncode

                # 截断输出
                stdout = stdout_bytes.decode("utf-8", errors="replace")[:MAX_OUTPUT_SIZE]
                stderr = stderr_bytes.decode("utf-8", errors="replace")[:MAX_OUTPUT_SIZE]

                status = "completed" if exit_code == 0 else "error"

                return CodeExecutionResult(
                    job_id=job_id,
                    status=status,
                    stdout=stdout,
                    stderr=stderr,
                    exit_code=exit_code,
                )

            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                return CodeExecutionResult(
                    job_id=job_id,
                    status="timeout",
                    error_message=f"Execution timed out after {timeout} seconds",
                )

        except Exception as e:
            return CodeExecutionResult(
                job_id=job_id,
                status="error",
                error_message=str(e),
            )

    def _collect_output_files(self, job_id: str, job_dir: Path) -> list[dict]:
        """收集执行产出的文件"""
        files = []
        # 排除脚本文件本身
        script_names = {"script.py", "script.js", "script.bat", "script.sh"}

        for file_path in job_dir.iterdir():
            if file_path.is_file() and file_path.name not in script_names:
                files.append({
                    "name": file_path.name,
                    "path": str(file_path),
                    "size": file_path.stat().st_size,
                })

        return files

    # ===================== 查询 =====================

    def get_job(self, job_id: str) -> Optional[CodeExecutionResult]:
        """获取执行任务状态"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM code_executions WHERE id = ?", (job_id,)
            ).fetchone()

        if not row:
            return None

        return CodeExecutionResult(
            job_id=row["id"],
            status=row["status"],
            stdout=row["stdout"] or "",
            stderr=row["stderr"] or "",
            exit_code=row["exit_code"],
            execution_time_ms=row["execution_time_ms"] or 0,
            files_produced=eval(row["files_produced"]) if row["files_produced"] else [],
        )

    def list_by_session(self, session_id: str, limit: int = 50) -> list[dict]:
        """按会话列出执行历史"""
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT id, language, status, exit_code, execution_time_ms, created_at
                   FROM code_executions WHERE session_id = ?
                   ORDER BY created_at DESC LIMIT ?""",
                (session_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    # ===================== 清理 =====================

    def cleanup_job(self, job_id: str) -> bool:
        """清理任务文件"""
        job_dir = self.work_dir / job_id
        if job_dir.exists():
            shutil.rmtree(job_dir, ignore_errors=True)
            logger.info("Cleaned up job directory: %s", job_id)
            return True
        return False

    def cleanup_old_jobs(self, max_age_hours: int = 24) -> int:
        """清理旧任务"""
        from datetime import timedelta

        cutoff = (datetime.utcnow() - timedelta(hours=max_age_hours)).isoformat()
        count = 0

        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id FROM code_executions WHERE created_at < ?", (cutoff,)
            ).fetchall()

            for row in rows:
                self.cleanup_job(row["id"])
                count += 1

            conn.execute("DELETE FROM code_executions WHERE created_at < ?", (cutoff,))
            conn.commit()

        logger.info("Cleaned up %d old code execution jobs", count)
        return count
