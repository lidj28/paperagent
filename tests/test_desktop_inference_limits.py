"""Offline desktop defaults under concurrent use on Windows."""
from pathlib import Path
import os
import runpy

from src.services.sandbox.executor import _build_env


def test_desktop_runtime_does_not_multiply_blas_threads(monkeypatch):
    hook = Path(__file__).resolve().parents[1] / "scripts" / "rthook_torch.py"
    for key in ("KMP_DUPLICATE_LIB_OK", "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "TOKENIZERS_PARALLELISM"):
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key)
    runpy.run_path(str(hook))
    assert os.environ["OPENBLAS_NUM_THREADS"] == "1"
    assert os.environ["TOKENIZERS_PARALLELISM"] == "false"
    monkeypatch.setenv("OPENBLAS_NUM_THREADS", "2")
    runpy.run_path(str(hook))
    assert os.environ["OPENBLAS_NUM_THREADS"] == "2"


def test_embedded_numerical_jobs_use_a_single_blas_worker(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENBLAS_NUM_THREADS", "32")
    env = _build_env(tmp_path, tmp_path)
    assert env.get("OPENBLAS_NUM_THREADS") == "1"
    assert env.get("OMP_NUM_THREADS") == "1"
