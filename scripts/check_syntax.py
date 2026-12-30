"""语法检查脚本：编译所有本次改动的 Python 文件"""
import py_compile
import sys

FILES = [
    "src/web/app.py",
    "src/main.py",
    "src/services/database.py",
    "src/services/knowledge_base.py",
    "src/services/pdf_chat.py",
    "src/web/pdf_chat_routes.py",
    "src/web/routes/analysis.py",
    "src/web/routes/agent_profiles.py",
]

failed = False
for f in FILES:
    try:
        py_compile.compile(f, doraise=True)
        print(f"OK   {f}")
    except py_compile.PyCompileError as e:
        print(f"FAIL {f}: {e}")
        failed = True

sys.exit(1 if failed else 0)
