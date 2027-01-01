"""Exercise the production KB router's startup, shutdown and recovery on a real SQLite file."""

import time
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.services import knowledge_base as kb
from src.services.database import DatabaseService
from src.web.routes import knowledge_base as routes


@pytest.fixture
def library(tmp_path, monkeypatch):
    db = DatabaseService(tmp_path / "restart.db")
    monkeypatch.setattr(kb, "_service", None)
    monkeypatch.setattr(kb, "get_settings", lambda: SimpleNamespace(data_dir=tmp_path))
    monkeypatch.setattr(kb, "get_database", lambda: db)
    vectors = SimpleNamespace(
        dimension=2,
        embed_batch=lambda texts: [np.array([1, 2], dtype=np.float32) for _ in texts],
    )
    monkeypatch.setattr(kb, "get_embedding_service", lambda: vectors)
    service = kb.get_knowledge_base_service()
    bid = service.create_knowledge_base({"name": "local docs", "query_rewrite_enabled": False})["id"]
    app = FastAPI()
    app.include_router(routes.router)
    return db, bid, app, vectors


def wait_for_terminal(client, bid, names):
    end = time.monotonic() + 3
    while True:
        rows = client.get(f"/api/kb/bases/{bid}/items").json()["items"]
        items = {i["id"]: i for i in rows}
        unfinished = {n: items[n]["status"] for n in names if items[n]["status"] in ("pending", "processing")}
        if not unfinished:
            return items
        assert time.monotonic() < end, f"stuck after restart: {unfinished}"
        time.sleep(0.03)


def test_startup_resumes_incomplete_items_and_replaces_partial_index(library):
    db, bid, app, _ = library
    for name, state in [("new", "pending"), ("partial", "processing"), ("done", "completed"),
                        ("failed", "error"), ("url", "processing")]:
        db.add_knowledge_item({
            "id": name, "base_id": bid, "status": state,
            "type": "url" if name == "url" else "note", "content": "Stored text for " + name,
        })
    db.add_knowledge_chunks([{
        "id": "partial_c0", "item_id": "partial", "chunk_index": 0,
        "base_id": bid, "content": "interrupted write",
    }])
    for _ in range(2):
        with TestClient(app) as http:
            items = wait_for_terminal(http, bid, ["new", "partial", "url"])
            for name in ("new", "partial", "url"):
                assert items[name]["status"] == "completed"
                assert items[name]["chunk_count"] == 1
                chunks = db.get_knowledge_chunks_by_item(name)
                assert [c["content"] for c in chunks] == ["Stored text for " + name]
                assert len(chunks[0]["embedding"]) == 8
            assert items["done"]["chunk_count"] == 0
            assert items["failed"]["status"] in {"failed", "error"}
            assert db.count_knowledge_chunks(bid) == 3
            assert db.get_knowledge_base(bid)["total_chunks"] == 3


def test_restart_preserves_last_good_chunks_if_commit_fails(library):
    db, bid, app, _ = library
    db.add_knowledge_item({"id": "a", "base_id": bid, "status": "processing", "type": "note",
                           "content": "new text"})
    db.add_knowledge_chunks([{"id": "a_c0", "base_id": bid, "item_id": "a", "chunk_index": 0,
                              "content": "old version"}])
    with db._connect() as conn:
        conn.execute("""CREATE TRIGGER fail_chunks BEFORE INSERT ON knowledge_chunks
                        WHEN NEW.item_id='a' BEGIN SELECT RAISE(ABORT,'failed insert'); END""")
    with TestClient(app) as http:
        status = wait_for_terminal(http, bid, ["a"])["a"]
        assert status["status"] in ("error", "failed") and status["error"]
        assert [c["content"] for c in db.get_knowledge_chunks_by_item("a")] == ["old version"]
        with db._connect() as conn:
            conn.execute("DROP TRIGGER fail_chunks")
        assert http.post(f"/api/kb/bases/{bid}/items/a/retry").is_success
        assert wait_for_terminal(http, bid, ["a"])["a"]["status"] == "completed"
        assert [c["content"] for c in db.get_knowledge_chunks_by_item("a")] == ["new text"]


def test_missing_source_gets_visible_failure_and_can_be_retried(library, tmp_path):
    db, bid, app, _ = library
    path = tmp_path / "missing.txt"
    db.add_knowledge_item({"id": "absent", "base_id": bid, "file_path": str(path),
                           "filename": path.name, "status": "processing"})
    with TestClient(app) as http:
        bad = wait_for_terminal(http, bid, ["absent"])["absent"]
        assert bad["status"] == "failed" and bad["error"]
        path.write_text("Recovered from disk", encoding="utf-8")
        assert http.post(f"/api/kb/bases/{bid}/items/absent/retry").is_success
        ok = wait_for_terminal(http, bid, ["absent"])["absent"]
        assert ok["status"] == "completed" and not ok["error"] and ok["chunk_count"] == 1


def test_active_reprocess_is_idempotent_and_orphans_can_resume(library):
    from threading import Event

    db, bid, app, vectors = library
    arrived, unblock = Event(), Event()
    calls = []

    def delayed(texts):
        calls.append(list(texts))
        arrived.set()
        assert unblock.wait(5)
        return [np.ones(2) for _ in texts]

    vectors.embed_batch = delayed
    with TestClient(app) as http:
        db.add_knowledge_item({"id": "a", "base_id": bid, "status": "pending",
                               "type": "note", "content": "local evidence"})
        path = f"/api/kb/bases/{bid}"
        assert http.get(path).json()["items"][0].get("can_resume") is True
        try:
            for _ in range(3):
                assert http.post(path + "/items/a/reprocess").is_success
                assert arrived.wait(2)
                assert not http.get(path).json()["items"][0]["can_resume"]
        finally:
            unblock.set()
        assert wait_for_terminal(http, bid, ["a"])["a"]["status"] == "completed"
        assert calls == [["local evidence"]]
        assert db.count_knowledge_chunks(bid) == 1


def test_incremental_failure_keeps_old_chunks_and_retry_reuses_intact_embeddings(library, monkeypatch):
    db, bid, app, vectors = library
    db.add_knowledge_item({"id": "a", "base_id": bid, "status": "completed", "type": "note",
                           "content": "source", "chunk_count": 2})
    for i, text in enumerate(["A", "B"]):
        db.add_knowledge_chunks([{"id": f"a_c{i}", "base_id": bid, "item_id": "a", "chunk_index": i,
                                  "content": text, "embedding": np.ones(2, dtype=np.float32).tobytes()}])
    monkeypatch.setattr(kb, "chunk_text", lambda *a, **kw: [{"text": t} for t in ["B", "B", "C"]])
    path = f"/api/kb/bases/{bid}/items/a/reprocess"
    with TestClient(app) as http:
        vectors.embed_batch = lambda texts: []
        assert http.post(path).is_success
        row = wait_for_terminal(http, bid, ["a"])["a"]
        assert row["status"] == "failed" and row["error"]
        assert [c["content"] for c in db.get_knowledge_chunks_by_item("a")] == ["A", "B"]
        calls = []

        def encode(texts):
            calls.extend(texts)
            return [np.ones(2, dtype=np.float32) for _ in texts]

        vectors.embed_batch = encode
        assert http.post(path).is_success
        assert wait_for_terminal(http, bid, ["a"])["a"]["status"] == "completed"
        assert calls == ["C"]
        chunks = db.get_knowledge_chunks_by_item("a")
        assert [c["content"] for c in chunks] == ["B", "B", "C"]
        assert [c["chunk_index"] for c in chunks] == [0, 1, 2]
        assert db.get_knowledge_base(bid)["total_chunks"] == 3
