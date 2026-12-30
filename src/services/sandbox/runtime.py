"""
沙箱解释器定位。

规则只有一条，但很重要：**找不到独立运行时就报错，绝不退回 sys.executable**。

旧的 code_executor.py 正是用 `python_exe = sys.executable` 才把用户代码放进了
开发者的 conda 环境（打包后则是后端 exe 本身）。那不是「兜底」，那是把隔离
彻底取消掉，还让人以为功能正常。宁可明确失败。
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

EXE_NAME = "python.exe" if os.name == "nt" else "python3"

#: 构建产物目录名，与 scripts/build_pyruntime.py 和 electron 的 extraResources 一致
RUNTIME_DIR_NAME = "pyruntime"

#: 调试用：直接指向某个解释器，跳过全部探测
ENV_OVERRIDE = "PAPERAGENT_SANDBOX_PYTHON"

_cached: Optional[Path] = None
_cached_source: str = ""


class SandboxUnavailableError(RuntimeError):
    """独立 Python 运行时不存在或不可用。"""


def _project_root() -> Path:
    # src/services/sandbox -> src/services -> src -> 项目根
    return Path(__file__).resolve().parent.parent.parent.parent


def _candidates() -> list[tuple[str, Path]]:
    """按优先级列出候选解释器，返回 (来源说明, 路径)。"""
    out: list[tuple[str, Path]] = []

    override = os.environ.get(ENV_OVERRIDE)
    if override:
        out.append((f"环境变量 {ENV_OVERRIDE}", Path(override)))

    # 打包态：backend exe 在 resources/backend/，运行时在 resources/pyruntime/
    exe_dir = Path(sys.executable).resolve().parent
    out.append(("安装包 resources 同级", exe_dir.parent / RUNTIME_DIR_NAME / EXE_NAME))
    out.append(("安装包 backend 同级", exe_dir / RUNTIME_DIR_NAME / EXE_NAME))

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        out.append(("PyInstaller _MEIPASS", Path(meipass) / RUNTIME_DIR_NAME / EXE_NAME))
        out.append(
            ("PyInstaller _MEIPASS 上级", Path(meipass).parent / RUNTIME_DIR_NAME / EXE_NAME)
        )

    # 开发态
    out.append(("开发态 build-out", _project_root() / "build-out" / RUNTIME_DIR_NAME / EXE_NAME))

    return out


def resolve_sandbox_python(refresh: bool = False) -> Path:
    """定位沙箱解释器。找不到时抛 SandboxUnavailableError。"""
    global _cached, _cached_source

    if _cached is not None and not refresh:
        return _cached

    tried: list[str] = []
    for source, path in _candidates():
        try:
            resolved = path.resolve()
        except OSError:
            tried.append(f"{source}: {path}（路径无效）")
            continue
        if resolved.is_file():
            _cached = resolved
            _cached_source = source
            logger.info(f"[sandbox] 使用独立 Python 运行时：{resolved}（{source}）")
            return resolved
        tried.append(f"{source}: {resolved}")

    detail = "\n".join(f"  - {t}" for t in tried)
    raise SandboxUnavailableError(
        "未找到内嵌 Python 运行时，代码执行功能不可用。\n"
        "开发环境请先执行：python scripts/build_pyruntime.py\n"
        f"已尝试以下位置：\n{detail}"
    )


def sandbox_runtime_info() -> dict:
    """给诊断接口/日志用的运行时状态，不抛异常。"""
    try:
        path = resolve_sandbox_python()
        return {
            "available": True,
            "python": str(path),
            "source": _cached_source,
            "root": str(path.parent),
        }
    except SandboxUnavailableError as e:
        return {"available": False, "python": None, "source": None, "error": str(e)}
