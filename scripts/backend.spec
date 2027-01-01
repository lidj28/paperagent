# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — PaperAgent 后端 onedir 打包

构建（在 .build-venv 中）:
    .build-venv/Scripts/pyinstaller.exe scripts/backend.spec --distpath build-out/dist --workpath build-out/work

产物: build-out/dist/paperagent-backend/
    paperagent-backend.exe + _internal/（python 运行时、依赖、以下 datas）

datas 目标路径设计与源码 __file__ 解析对齐（onedir 下 __file__ 位于 _internal/src/...，
parents[2] == _internal，故 models/frontend/.claude 平铺 _internal 根）:
    _internal/models/bge-small-zh-v1.5   <- src/services/rag.py parents[2]/models
    _internal/frontend/dist              <- src/web/app.py parents[2]/frontend/dist
    _internal/.claude/skills             <- src/services/skills_registry.py 项目根/.claude/skills

数据目录（data/）为 cwd 相对路径，由 Electron 以 cwd=%APPDATA%/PaperAgent 启动解决。
"""
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

block_cipher = None

hiddenimports = (
    # uvicorn 动态装配
    [
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.loops.asyncio",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.http.h11_impl",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
    ]
    # apscheduler 经 entry points 解析 trigger/executor/jobstore 别名
    + [
        "apscheduler.triggers.cron",
        "apscheduler.triggers.interval",
        "apscheduler.triggers.date",
        "apscheduler.executors.asyncio",
        "apscheduler.jobstores.memory",
    ]
    # 懒导入的重型服务依赖（源码内 import 在函数体里，Analysis 静态扫描不到的兜底）
    + [
        "sentence_transformers",
        "onnxruntime",
        "rank_bm25",
        "jieba",
        "pdfplumber",
        "pdf2image",
        "fitz",
        "pymupdf4llm",
        "ebooklib",
        "qdrant_client",
        "winotify",
        "aiosqlite",
    ]
    + collect_submodules("sentence_transformers")
    # The reranker factory resolves provider classes with importlib at runtime.
    + collect_submodules("src.services.reranker.strategies", on_error="raise")
)

datas = (
    [
        ("../frontend/dist", "frontend/dist"),
        ("../models/bge-small-zh-v1.5", "models/bge-small-zh-v1.5"),
        ("../.claude/skills", ".claude/skills"),
        ("../src/services/mcp/hub/worker.js", "src/services/mcp/hub"),
    ]
    + collect_data_files("jieba")          # 词典
    + collect_data_files("sentence_transformers")
    + copy_metadata("apscheduler")          # entry points 元数据
    + copy_metadata("tqdm")
    + copy_metadata("transformers")
    + copy_metadata("tokenizers")
    + copy_metadata("safetensors")
    + copy_metadata("huggingface-hub")
    + copy_metadata("sentence-transformers")
)

a = Analysis(
    ["backend_entry.py"],
    pathex=[str(Path(SPECPATH).parent)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(Path(SPECPATH) / "rthook_torch.py")],
    excludes=[
        # 减体积：打包环境里可能被连带装上但运行不需要的
        "matplotlib",
        "IPython",
        "jupyter",
        "notebook",
        "pytest",
        "tkinter",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="paperagent-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    # console=True 必需：stdout 的 PAPERAGENT_URL= 标记要被 Electron 管道捕获，
    # 窗口隐藏由 Electron spawn 的 windowsHide 控制
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="paperagent-backend",
)
