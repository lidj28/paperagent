"""Compatibility checks for the shipped Chinese BGE encoder and concurrent first use."""

from concurrent.futures import ThreadPoolExecutor
import sys
from threading import Barrier
import time
from types import SimpleNamespace

import numpy as np
import pytest

from src.services.rag import EmbeddingService


def test_packaged_encoder_matches_existing_vectors_without_importing_torch(tmp_path, monkeypatch):
    pytest.importorskip("onnxruntime")
    pytest.importorskip("tokenizers")
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    monkeypatch.setitem(sys.modules, "torch", None)
    encoder = EmbeddingService(cache_dir=tmp_path)

    # First coordinates of a 512-dimensional sentence-transformers embedding
    # from the v1.0.0 offline library. Re-indexing existing documents is unnecessary.
    text = (
        "termbchtogpqi study of lynx behavior at the forest under summer conditions. "
        "In trial 0 we measured movement, temperature and timing. The experiment record "
        "termbchtogpqi contains observations of the lynx population on the forest. "
        "Reference labels for replicate 0 are 6 and 6."
    )
    one = encoder.embed_text(text, use_cache=False)
    assert one.shape == (512,) and encoder.dimension == 512 and one.dtype == np.float32
    np.testing.assert_allclose(one[:8], [
        -0.017420655, 0.047840174, 0.006032151, -0.043104388,
        -0.017075032, -0.057503793, -0.036179964, 0.025455328,
    ], atol=2e-5)
    batch = np.stack(encoder.embed_batch([text, "知识库检索", "论文 " * 600, ""], use_cache=False))
    assert batch.shape == (4, 512)
    np.testing.assert_allclose(batch[0], one, atol=2e-5)
    np.testing.assert_allclose(np.linalg.norm(batch, axis=1), 1, atol=1e-5)
    assert np.dot(batch[0], batch[1]) < 0.95


def test_concurrent_model_initialization_is_single_flight(tmp_path, monkeypatch):
    calls = []
    ready = Barrier(8)

    class Model:
        def __init__(self, path, **kwargs):
            calls.append(kwargs)
            time.sleep(0.05)

        def get_sentence_embedding_dimension(self):
            return 512

    # Selecting GPU must still use SentenceTransformer, never the CPU-only session.
    monkeypatch.setitem(sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=Model))
    encoder = EmbeddingService(use_gpu=True, cache_dir=tmp_path)

    def dimension(_):
        ready.wait(timeout=5)
        return encoder.dimension

    with ThreadPoolExecutor(max_workers=8) as workers:
        assert list(workers.map(dimension, range(8))) == [512] * 8
    assert len(calls) == 1 and calls[0]["device"] == "cuda"
    assert calls[0]["local_files_only"] is True


def test_simultaneous_numpy_search_uses_one_matrix_without_blas_workspace(monkeypatch):
    from src.services.rag import VectorIndex

    vectors = VectorIndex(2, use_faiss=False)
    vectors.add_batch([("first", np.array([1.0, 0.0]), {}), ("next", np.array([0.5, 0.5]), {})])
    q = np.array([1.0, 0.0])
    ready = Barrier(8)
    arrays = []
    stack = np.stack

    def counted(*args, **kwargs):
        arrays.append(True)
        time.sleep(0.02)
        return stack(*args, **kwargs)

    def no_workspace(*args, **kwargs):
        raise MemoryError("no per-thread BLAS workspace")

    monkeypatch.setattr(np, "dot", no_workspace)
    monkeypatch.setattr(np, "stack", counted)

    def find(_):
        ready.wait(timeout=5)
        return vectors.search(q, 2)

    with ThreadPoolExecutor(max_workers=8) as workers:
        assert list(workers.map(find, range(8))) == [[("first", 1.0), ("next", 0.5)]] * 8
    assert len(arrays) == 1
    vectors.add("first", np.array([-1.0, 0.0]), {})
    assert vectors.search(q, 1) == [("next", 0.5)]
    vectors.add_batch([("last", np.array([0.75, 0.25]), {})])
    assert vectors.search(q, 1) == [("last", 0.75)]
