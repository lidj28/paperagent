"""PyInstaller runtime hook — torch DLL 加载修复

冻结环境里 torch(libiomp5md/Intel OpenMP) 与 sklearn/根目录的
vcomp140(MS OpenMP) 共存，c10.dll 初始化例程会因重复 OpenMP 失败
(WinError 1114)。在任何 torch 导入前：
1. KMP_DUPLICATE_LIB_OK 允许重复 OpenMP 运行时共存
2. 把 torch/lib 加入 DLL 搜索路径（add_dll_directory + PATH 前置）
"""
import os
import sys

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
# 限制 OpenMP 线程数避免 CPU 版 torch 在小核机器上过度并行
os.environ.setdefault("OMP_NUM_THREADS", "4")
# 并发的向量查询已在线程池内执行，避免为每个请求再创建一组数值计算线程。
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

if hasattr(sys, "_MEIPASS"):
    _torch_lib = os.path.join(sys._MEIPASS, "torch", "lib")
    if os.path.isdir(_torch_lib):
        try:
            os.add_dll_directory(_torch_lib)
        except (OSError, AttributeError):
            pass
        os.environ["PATH"] = _torch_lib + os.pathsep + os.environ.get("PATH", "")
