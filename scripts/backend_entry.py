"""PyInstaller 打包入口 — PaperAgent 后端

等价于 `python -m src.main web`，但绕开 CLI 全家（typer/rich 命令树），
只拉起 Web 服务，减小依赖面。stdout 输出 PAPERAGENT_URL= 标记供 Electron 解析。
"""
import argparse
import multiprocessing
import sys


def main() -> None:
    parser = argparse.ArgumentParser(description="PaperAgent backend server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0,
                        help="0 = auto-pick a free port (desktop client mode)")
    args = parser.parse_args()

    from src.web.app import run_server
    run_server(host=args.host, port=args.port)


if __name__ == "__main__":
    # PyInstaller + torch/tokenizers 可能触发子进程，Windows 冻结环境必需
    multiprocessing.freeze_support()
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
