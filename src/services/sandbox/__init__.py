"""
沙箱子系统 —— 代码执行统一收口。

对外只暴露两样东西：
- resolve_sandbox_python(): 定位随包分发的独立 Python 解释器
- SandboxExecutor: 受控地跑一段代码或一个技能脚本

历史包袱说明：本模块取代了旧的 src/services/code_executor.py（用 sys.executable
直接跑 conda 环境、把全部环境变量含 API key 传给用户代码）与 tools.py 里那套
关键字黑名单。隔离靠进程与操作系统，不靠字符串匹配。
"""

from .runtime import (
    SandboxUnavailableError,
    resolve_sandbox_python,
    sandbox_runtime_info,
)
from .executor import SandboxExecutor, SandboxResult, get_sandbox_executor

__all__ = [
    "SandboxUnavailableError",
    "resolve_sandbox_python",
    "sandbox_runtime_info",
    "SandboxExecutor",
    "SandboxResult",
    "get_sandbox_executor",
]