"""MCP Hub Runtime - Node.js subprocess 管理

管理 Node.js 子进程执行 JavaScript 代码，
并通过 IPC 桥接工具调用到 Python。

支持取消机制：通过 CancellationToken 可以中断执行中的任务。
支持进度流：通过回调函数实时报告执行进度。
"""

import asyncio
import json
import logging
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Optional

from .types import HubTool, ExecOutput
from ..cancellation import CancellationToken, CancellationError, get_task_manager

if TYPE_CHECKING:
    from .bridge import HubToolBridge

logger = logging.getLogger(__name__)


@dataclass
class ProgressEvent:
    """进度事件"""

    progress: float               # 进度值 0-1
    message: Optional[str] = None # 进度描述
    stage: Optional[str] = None   # 当前阶段

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "progress": self.progress,
            "message": self.message,
            "stage": self.stage,
        }


# 进度回调类型
ProgressCallback = Callable[[ProgressEvent], None]


class HubRuntime:
    """Node.js 执行运行时

    通过 subprocess 启动 Node.js 进程执行 JavaScript 代码，
    并通过 JSON-line 协议进行 IPC 通信。
    """

    # 执行超时需要大于审批超时（60s），以允许审批流程完成
    EXECUTION_TIMEOUT = 150  # 秒（包含 60s 审批等待 + 工具执行时间）
    MAX_LOGS = 1000

    def __init__(self, bridge: "HubToolBridge"):
        """初始化运行时

        Args:
            bridge: 工具调用桥接器
        """
        self._bridge = bridge
        self._worker_script_path = Path(__file__).parent / "worker.js"
        self._node_path: Optional[str] = None

    def _get_node_path(self) -> str:
        """获取 Node.js 可执行文件路径"""
        if self._node_path is None:
            self._node_path = shutil.which("node")
            if not self._node_path:
                raise RuntimeError(
                    "Node.js not found in PATH. "
                    "Please install Node.js to use MCP Hub exec tool."
                )
        return self._node_path

    async def execute(
        self,
        code: str,
        tools: list[HubTool],
        cancellation_token: Optional[CancellationToken] = None,
        on_progress: Optional[ProgressCallback] = None,
    ) -> ExecOutput:
        """执行 JavaScript 代码

        Args:
            code: 要执行的 JavaScript 代码
            tools: 可用的 HubTool 列表
            cancellation_token: 可选的取消令牌
            on_progress: 可选的进度回调函数

        Returns:
            ExecOutput 包含执行结果或错误
        """
        logs: list[str] = []

        # 检查是否已取消
        if cancellation_token and cancellation_token.is_cancelled:
            return ExecOutput(
                error="Execution cancelled before start",
                is_error=True,
            )

        try:
            node_path = self._get_node_path()
        except RuntimeError as e:
            return ExecOutput(error=str(e), is_error=True)

        # 启动 Node.js 子进程
        process: Optional[asyncio.subprocess.Process] = None
        try:
            process = await asyncio.create_subprocess_exec(
                node_path,
                str(self._worker_script_path),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except Exception as e:
            logger.error(f"[Hub Runtime] Failed to start Node.js process: {e}")
            return ExecOutput(
                error=f"Failed to start Node.js process: {e}",
                is_error=True,
            )

        active_request_ids: set[str] = set()

        # 注册取消回调：取消时 kill 子进程
        if cancellation_token:
            def on_cancel():
                if active_request_ids:
                    asyncio.create_task(
                        self._cancel_active_calls(active_request_ids, "Execution cancelled")
                    )
                if process and process.returncode is None:
                    logger.info("[Hub Runtime] Killing process due to cancellation")
                    process.kill()
            cancellation_token.on_cancel(on_cancel)

        try:
            # 发送执行消息
            exec_msg = {
                "type": "exec",
                "code": code,
                "tools": [{"functionName": t.function_name} for t in tools],
            }
            message_line = json.dumps(exec_msg) + "\n"
            process.stdin.write(message_line.encode("utf-8"))
            await process.stdin.drain()

            # 处理 IPC 消息（带取消检查和进度回调）
            result = await asyncio.wait_for(
                self._handle_messages(
                    process,
                    tools,
                    logs,
                    active_request_ids,
                    cancellation_token,
                    on_progress,
                ),
                timeout=self.EXECUTION_TIMEOUT,
            )
            return result

        except CancellationError as e:
            logger.info(f"[Hub Runtime] Execution cancelled: {e}")
            if active_request_ids:
                await self._cancel_active_calls(active_request_ids, f"Execution cancelled: {e}")
            if process.returncode is None:
                process.kill()
                await process.wait()
            return ExecOutput(
                error=f"Execution cancelled: {e}",
                logs=logs if logs else None,
                is_error=True,
            )

        except asyncio.TimeoutError:
            logger.warning(f"[Hub Runtime] Execution timed out after {self.EXECUTION_TIMEOUT}s")
            if active_request_ids:
                await self._cancel_active_calls(
                    active_request_ids,
                    f"Execution timed out after {self.EXECUTION_TIMEOUT}s",
                )
            process.kill()
            await process.wait()
            return ExecOutput(
                error=f"Execution timed out after {self.EXECUTION_TIMEOUT}s",
                logs=logs if logs else None,
                is_error=True,
            )

        except Exception as e:
            logger.error(f"[Hub Runtime] Execution error: {e}")
            if process.returncode is None:
                process.kill()
                await process.wait()
            return ExecOutput(
                error=str(e),
                logs=logs if logs else None,
                is_error=True,
            )

    async def _handle_messages(
        self,
        process: asyncio.subprocess.Process,
        tools: list[HubTool],
        logs: list[str],
        active_request_ids: set[str],
        cancellation_token: Optional[CancellationToken] = None,
        on_progress: Optional[ProgressCallback] = None,
    ) -> ExecOutput:
        """处理来自 Worker 的消息

        Args:
            process: Node.js 子进程
            tools: 工具列表（用于验证工具调用）
            logs: 日志收集列表
            cancellation_token: 可选的取消令牌
            on_progress: 可选的进度回调

        Returns:
            ExecOutput 包含执行结果

        Raises:
            CancellationError: 如果执行被取消
        """
        while True:
            # 检查取消
            if cancellation_token and cancellation_token.is_cancelled:
                raise CancellationError(cancellation_token.cancel_reason or "Operation cancelled")

            # 读取一行输出
            line = await process.stdout.readline()
            if not line:
                # 进程已退出
                stderr = await process.stderr.read()
                stderr_text = stderr.decode("utf-8", errors="replace").strip()
                error_msg = "Worker exited unexpectedly"
                if stderr_text:
                    error_msg += f": {stderr_text}"
                return ExecOutput(
                    error=error_msg,
                    logs=logs if logs else None,
                    is_error=True,
                )

            # 解析 JSON 消息
            try:
                msg = json.loads(line.decode("utf-8"))
            except json.JSONDecodeError:
                # 非 JSON 输出，记录为日志
                text = line.decode("utf-8", errors="replace").strip()
                if text and len(logs) < self.MAX_LOGS:
                    logs.append(f"[raw] {text}")
                continue

            msg_type = msg.get("type")

            if msg_type == "log":
                # 日志消息
                entry = msg.get("entry", "")
                if len(logs) < self.MAX_LOGS:
                    logs.append(entry)

            elif msg_type == "progress":
                # 进度消息
                if on_progress:
                    try:
                        event = ProgressEvent(
                            progress=msg.get("progress", 0),
                            message=msg.get("message"),
                            stage=msg.get("stage"),
                        )
                        on_progress(event)
                    except Exception as e:
                        logger.warning(f"[Hub Runtime] Progress callback error: {e}")

            elif msg_type == "callTool":
                # 工具调用请求（传入取消令牌）
                await self._handle_tool_call(process, msg, logs, active_request_ids, cancellation_token)

            elif msg_type == "result":
                # 执行成功
                return ExecOutput(
                    result=msg.get("result"),
                    logs=msg.get("logs") or (logs if logs else None),
                )

            elif msg_type == "error":
                # 执行失败
                return ExecOutput(
                    error=msg.get("error"),
                    logs=msg.get("logs") or (logs if logs else None),
                    is_error=True,
                )

    async def _handle_tool_call(
        self,
        process: asyncio.subprocess.Process,
        msg: dict,
        logs: list[str],
        active_request_ids: set[str],
        cancellation_token: Optional[CancellationToken] = None,
    ) -> None:
        """处理工具调用请求

        Args:
            process: Node.js 子进程
            msg: 工具调用消息
            logs: 日志收集列表
            cancellation_token: 可选的取消令牌
        """
        request_id = msg.get("requestId")
        function_name = msg.get("functionName")
        params = msg.get("params", {})

        logger.debug(f"[Hub Runtime] Tool call: {function_name}({params})")
        if request_id:
            active_request_ids.add(request_id)

        # 检查是否已取消
        if cancellation_token and cancellation_token.is_cancelled:
            response = {
                "type": "toolError",
                "requestId": request_id,
                "error": "Operation cancelled",
            }
        else:
            try:
                # 通过 bridge 调用实际的 MCP 工具
                result = await self._bridge.call_tool(function_name, params, call_id=request_id)

                # 发送结果回 Worker
                response = {
                    "type": "toolResult",
                    "requestId": request_id,
                    "result": result,
                }

            except CancellationError as e:
                # 工具执行被取消
                response = {
                    "type": "toolError",
                    "requestId": request_id,
                    "error": f"Cancelled: {e}",
                }

            except Exception as e:
                logger.error(f"[Hub Runtime] Tool call error: {function_name}: {e}")

                # 发送错误回 Worker
                response = {
                    "type": "toolError",
                    "requestId": request_id,
                    "error": str(e),
                }

        # 写入响应
        response_line = json.dumps(response) + "\n"
        process.stdin.write(response_line.encode("utf-8"))
        await process.stdin.drain()
        if request_id:
            active_request_ids.discard(request_id)

    async def _cancel_active_calls(self, active_request_ids: set[str], reason: str) -> None:
        """取消所有活跃的工具调用"""
        task_manager = get_task_manager()
        for request_id in list(active_request_ids):
            task_manager.cancel_task(request_id, reason)


__all__ = ["HubRuntime", "ProgressEvent", "ProgressCallback"]
