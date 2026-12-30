#!/usr/bin/env python
"""
构建沙箱用的独立 Python 运行时（Windows）。

产物：build-out/pyruntime/，内含 python.exe + 标准库 + 数据分析依赖。
这个解释器与开发用的 conda 环境**完全无关**，随安装包分发到用户机器上，
是 execute_code / run_skill_script 唯一允许调用的解释器。

用法：
    python scripts/build_pyruntime.py
    # 重新构建（先删旧的）
    ... scripts/build_pyruntime.py --clean

为什么用 embeddable 而不是 venv：venv 会把 base 解释器的路径写死在
pyvenv.cfg 里，拷到用户机器上就废了；embeddable 是自包含目录，可以整个搬走。
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

PY_VERSION = "3.12.7"
PY_TAG = "python312"  # 影响 ._pth 文件名
ARCH = "amd64"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TARGET_DIR = PROJECT_ROOT / "build-out" / "pyruntime"
REQUIREMENTS = PROJECT_ROOT / "scripts" / "pyruntime-requirements.txt"

EMBED_URLS = [
    # 直连 python.org 在国内经常 SSL 握手失败，镜像放前面
    f"https://mirrors.huaweicloud.com/python/{PY_VERSION}/"
    f"python-{PY_VERSION}-embed-{ARCH}.zip",
    f"https://registry.npmmirror.com/-/binary/python/{PY_VERSION}/"
    f"python-{PY_VERSION}-embed-{ARCH}.zip",
    f"https://www.python.org/ftp/python/{PY_VERSION}/"
    f"python-{PY_VERSION}-embed-{ARCH}.zip",
]
GET_PIP_URLS = ["https://bootstrap.pypa.io/get-pip.py"]

# 装完后可以安全删掉的东西（只是省体积，不影响功能）
PRUNE_DIR_NAMES = {"__pycache__", "tests", "test", ".dist-info-tests"}


def log(msg: str) -> None:
    print(f"[build_pyruntime] {msg}", flush=True)


def download(urls: list[str], dest: Path) -> None:
    """
    依次尝试各个源。urllib 在部分网络环境下会 SSL 握手失败，因此把 curl
    作为兜底（Windows 10+ 自带 curl.exe）。
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []

    for url in urls:
        log(f"下载 {url}")
        try:
            with urllib.request.urlopen(url, timeout=60) as resp, open(dest, "wb") as f:
                shutil.copyfileobj(resp, f)
        except Exception as e:
            errors.append(f"urllib {url}: {e}")
            log(f"  urllib 失败（{type(e).__name__}），改用 curl 重试")
            try:
                subprocess.run(
                    ["curl", "-fsSL", "--retry", "2", "-o", str(dest), url],
                    check=True,
                )
            except Exception as ce:
                errors.append(f"curl {url}: {ce}")
                log("  curl 也失败，换下一个源")
                continue

        if dest.exists() and dest.stat().st_size > 0:
            log(f"  -> {dest} ({dest.stat().st_size / 1024 / 1024:.1f} MB)")
            return

    raise RuntimeError("全部下载源均失败：\n" + "\n".join(f"  - {e}" for e in errors))


def enable_site_packages(runtime_dir: Path) -> None:
    """
    embeddable 版默认关掉了 site 机制，pip 装的包不会被 import 到。
    需要在 ._pth 里放开 `import site` 并显式加上 Lib\\site-packages。
    """
    pth = runtime_dir / f"{PY_TAG}._pth"
    if not pth.exists():
        raise RuntimeError(f"找不到 {pth}，embeddable 包结构可能变了")

    lines = pth.read_text(encoding="utf-8").splitlines()
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped in ("#import site", "# import site"):
            out.append("import site")
        else:
            out.append(line)
    if "import site" not in [l.strip() for l in out]:
        out.append("import site")
    if "Lib\\site-packages" not in [l.strip() for l in out]:
        out.append("Lib\\site-packages")

    pth.write_text("\n".join(out) + "\n", encoding="utf-8")
    log(f"已启用 site 机制：{pth.name}")


def prune(runtime_dir: Path) -> None:
    removed = 0
    for path in sorted(runtime_dir.rglob("*"), key=lambda p: -len(p.parts)):
        if path.is_dir() and path.name in PRUNE_DIR_NAMES:
            shutil.rmtree(path, ignore_errors=True)
            removed += 1
    log(f"清理了 {removed} 个缓存/测试目录")


def dir_size_mb(path: Path) -> float:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1024 / 1024


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clean", action="store_true", help="先删除已有运行时")
    args = parser.parse_args()

    if TARGET_DIR.exists():
        if not args.clean:
            log(f"{TARGET_DIR} 已存在，加 --clean 可重建。跳过。")
            return 0
        log(f"删除旧运行时 {TARGET_DIR}")
        shutil.rmtree(TARGET_DIR)

    work = PROJECT_ROOT / "build-out" / "_pyruntime_tmp"
    work.mkdir(parents=True, exist_ok=True)
    embed_zip = work / f"python-{PY_VERSION}-embed-{ARCH}.zip"
    get_pip = work / "get-pip.py"

    try:
        if not embed_zip.exists():
            download(EMBED_URLS, embed_zip)
        if not get_pip.exists():
            download(GET_PIP_URLS, get_pip)

        TARGET_DIR.mkdir(parents=True, exist_ok=True)
        log(f"解包到 {TARGET_DIR}")
        with zipfile.ZipFile(embed_zip) as z:
            z.extractall(TARGET_DIR)

        python_exe = TARGET_DIR / "python.exe"
        if not python_exe.exists():
            raise RuntimeError("解包后没有 python.exe")

        enable_site_packages(TARGET_DIR)

        log("安装 pip")
        subprocess.run(
            [str(python_exe), str(get_pip), "--no-warn-script-location"],
            check=True,
        )

        log(f"安装依赖：{REQUIREMENTS.name}")
        subprocess.run(
            [
                str(python_exe), "-m", "pip", "install",
                "--no-warn-script-location",
                "-r", str(REQUIREMENTS),
            ],
            check=True,
        )

        prune(TARGET_DIR)

        log("自检 import")
        subprocess.run(
            [
                str(python_exe), "-c",
                "import numpy, scipy, pandas, matplotlib, seaborn; "
                "matplotlib.use('Agg'); "
                "print('numpy', numpy.__version__, '| pandas', pandas.__version__)",
            ],
            check=True,
        )

        log(f"完成：{TARGET_DIR} ({dir_size_mb(TARGET_DIR):.0f} MB)")
        return 0
    except subprocess.CalledProcessError as e:
        log(f"子命令失败（退出码 {e.returncode}）：{e.cmd}")
        return 1
    finally:
        # 下载缓存留着，重建时省一次下载；要彻底清就手动删 build-out/_pyruntime_tmp
        pass


if __name__ == "__main__":
    sys.exit(main())
