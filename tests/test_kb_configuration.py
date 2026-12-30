"""Temporary SQLite plus real embedded Qdrant. No remote provider calls."""

import sqlite3
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.services import knowledge_base as kb
from src.services import qdrant_index
from src.services.database import DatabaseService
from src.web.routes import knowledge_base as routes


@pytest.mark.parametrize("suffix", [".yaml", ".YML", ".ts", ".TS"])
async def test_plain_text_uploads_are_read_without_pdf_parsing(tmp_path, suffix):
    path = tmp_path / ("example" + suffix)
    content = "知识库 test 101"
    path.write_text(content, encoding="utf-8")
    service = kb.KnowledgeBaseService.__new__(kb.KnowledgeBaseService)
    item = {"type": "file", "filename": path.name, "file_path": str(path)}
    assert suffix.lower() in kb._IMPORT_EXTENSIONS
    assert await service._extract_text(item) == content


@pytest.fixture
def library(tmp_path, monkeypatch):
    db = DatabaseService(tmp_path / "library.db")
    embedding = SimpleNamespace(
        dimension=2, embed_text=lambda _: np.array([1, 0], dtype=np.float32)
    )
    monkeypatch.setattr(kb, "get_embedding_service", lambda: embedding)
    monkeypatch.setattr(kb, "get_database", lambda: db)
    monkeypatch.setattr(qdrant_index, "get_settings", lambda: SimpleNamespace(data_dir=tmp_path))
    service = kb.KnowledgeBaseService()
    monkeypatch.setattr(routes, "get_knowledge_base_service", lambda: service)
    app = FastAPI()
    app.include_router(routes.router)
    return db, service, TestClient(app)


BASE = "/api/kb/bases"


def test_create_patch_and_reopen_with_secrets(library):
    db, _, client = library
    config = dict(
        name="demo",
        embedding_model_id="emb",
        embedding_provider_id="local",
        embedding_base_url="https://embed.invalid",
        dimensions=2,
        chunk_method="sliding_window",
        query_rewrite_enabled=False,
        keyword_weight=0.15,
        semantic_weight=0.85,
        index_type="hnsw",
        enable_graph_rag=True,
        rerank_strategy="reranker",
        reranker_model_id="rerank",
        reranker_provider_id="jina",
        reranker_base_url="https://rank.invalid",
        vector_backend="qdrant",
        qdrant_url="https://vectors.invalid",
    )
    keys = {f"{name}_api_key": f"secret-{name}" for name in ("embedding", "qdrant", "reranker")}
    res = client.post(BASE, json={**config, **keys})
    assert res.status_code == 200, res.text
    base_id = res.json()["base"]["id"]
    path = f"{BASE}/{base_id}"
    saved = DatabaseService(db.db_path).get_knowledge_base(base_id)
    assert {k: saved.get(k) for k in config} == config
    assert {k: saved.get(k) for k in keys} == keys
    for response in (res, client.get(path), client.get(BASE)):
        assert "secret-" not in response.text
        assert '"qdrant_api_key_configured":true' in response.text
    assert client.patch(path, json={"vector_backend": "wrong"}).status_code == 422
    assert client.patch(path, json={"qdrant_url": "https://new.invalid"}).is_success
    assert db.get_knowledge_base(base_id)["qdrant_api_key"] == ""
    assert client.patch(path, json={"qdrant_api_key": "second-key", "top_k": 12}).is_success
    assert db.get_knowledge_base(base_id)["qdrant_api_key"] == "second-key"
    assert client.get(path).json()["base"]["top_k"] == 12
    assert client.patch(BASE + "/missing", json={"top_k": 3}).status_code == 404


@pytest.mark.parametrize("version", [0, 15, 16, 17])
def test_existing_db_migration_is_repeatable(tmp_path, version):
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE knowledge_bases(id TEXT PRIMARY KEY,name TEXT,created_at TEXT)")
        conn.execute("INSERT INTO knowledge_bases VALUES ('old','book','2026-01-01')")
        conn.execute(f"PRAGMA user_version={version}")
    for _ in range(2):
        db = DatabaseService(path)
        record = db.get_knowledge_base("old")
        assert record["name"] == "book"
        assert record.get("vector_backend") == "faiss"
        assert record.get("qdrant_url") == record.get("embedding_api_key") == ""


def test_failed_update_is_not_missing_record(library):
    db, _, client = library
    base_id = client.post(BASE, json={"name": "test"}).json()["base"]["id"]
    with db._connect() as conn:
        conn.execute(
            "CREATE TRIGGER reject_update BEFORE UPDATE ON knowledge_bases "
            "BEGIN SELECT RAISE(FAIL, 'write failed'); END"
        )
    res = client.patch(f"{BASE}/{base_id}", json={"top_k": 11})
    assert res.status_code == 500
    assert db.get_knowledge_base(base_id)["top_k"] == 5


async def test_switch_existing_data_reopen_and_remove_chunks(library):
    pytest.importorskip("qdrant_client")
    db, service, client = library
    for name in ("first", "second"):
        base_id = client.post(
            BASE, json=dict(name=name, semantic_weight=1, keyword_weight=0)
        ).json()["base"]["id"]
        db.add_knowledge_item(dict(id=name, base_id=base_id, type="note", content="reference"))
        chunk = dict(
            id=name + "_c0",
            item_id=name,
            base_id=base_id,
            chunk_index=0,
            content="target",
            embedding=np.array([1, 0], dtype=np.float32).tobytes(),
        )
        db.add_knowledge_chunks([chunk])
        path = f"{BASE}/{base_id}"
        assert client.patch(path, json={"vector_backend": "qdrant"}).is_success
        index = service._get_or_build_index(base_id)
        assert index.current_index_type == "qdrant"
        assert len(index) == 1
        assert index.search(np.array([1.0, 0.0]))[0][0] == chunk["id"]
        assert index.get_item(chunk["id"])["item_id"] == name
        results = await service.search(base_id, "unrelated")
        assert (results[0]["content"], results[0]["item_id"]) == ("target", name)
        query = dict(query="unrelated", base_ids=[base_id])
        response = client.post("/api/kb/search", json=query)
        assert response.json()["retrieval"][base_id] == "qdrant"
        assert client.patch(path, json={"vector_backend": "faiss"}).is_success
        local = service._get_or_build_index(base_id)
        assert isinstance(local, kb.VectorIndex)
        assert client.post("/api/kb/search", json=query).json()["retrieval"][base_id] == (
            "faiss" if local.use_faiss else "numpy"
        )
        db.delete_knowledge_chunks_by_item(name)
        assert client.patch(path, json={"vector_backend": "qdrant"}).is_success
        assert len(kb.KnowledgeBaseService()._get_or_build_index(base_id)) == 0


def test_shutdown_releases_shared_store_and_allows_immediate_reopen(library, monkeypatch):
    pytest.importorskip("qdrant_client")
    db, service, client = library
    monkeypatch.setattr(kb, "_service", service)
    with client:
        indexes = []
        for name in ("a", "b"):
            base = client.post(BASE, json={"name": name, "vector_backend": "qdrant"}).json()["base"]
            indexes.append(service._get_or_build_index(base["id"]))
        assert indexes[0]._client is indexes[1]._client
    assert not service._index_cache
    assert kb._service is None
    # Keep old wrappers alive so GC cannot hide a missing explicit close.
    reopened = kb.get_knowledge_base_service()
    with TestClient(client.app):
        fresh = reopened._get_or_build_index(base["id"])
        assert fresh._client is not indexes[0]._client
        assert fresh._client.collection_exists(base["id"])


def test_failed_vector_search_is_visible_even_when_keywords_match(library, monkeypatch):
    db, service, client = library
    base_id = client.post(BASE, json={"name": "demo", "vector_backend": "qdrant"}).json()["base"][
        "id"
    ]
    db.add_knowledge_item(dict(id="d", base_id=base_id, type="note", content="text"))
    db.add_knowledge_chunks(
        [
            dict(
                id="c",
                item_id="d",
                base_id=base_id,
                chunk_index=0,
                content="text",
                embedding=np.array([1, 0], dtype=np.float32).tobytes(),
            )
        ]
    )

    def unavailable(_):
        raise ConnectionError("private-test-address")

    monkeypatch.setattr(service, "_get_or_build_index", unavailable)
    monkeypatch.setattr(service, "_bm25_search", lambda *args: {"c": 1.0})
    response = client.post("/api/kb/search", json={"query": "text", "base_ids": [base_id]})
    assert response.json()["results"][0]["content"] == "text"
    assert response.json()["retrieval"][base_id] == "keyword"
    assert "private-test-address" not in response.text


def test_embedding_endpoint_and_credentials_reach_transport_after_change(
    library, tmp_path, monkeypatch
):
    import httpx

    from src.services import rag

    db, service, client = library
    monkeypatch.setattr(rag, "get_settings", lambda: SimpleNamespace(data_dir=tmp_path))
    observed = []

    def remote(url, headers, json, **kwargs):
        observed.append((url, headers.get("Authorization"), json["model"], json["dimensions"]))
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"data": [{"index": 0, "embedding": [1, 0]}]},
        )

    monkeypatch.setattr(httpx, "post", remote)
    base = client.post(
        BASE,
        json=dict(
            name="demo",
            dimensions=2,
            embedding_provider_id="openai",
            embedding_base_url="https://embed.invalid/v1/",
            embedding_model_id="model-a",
            embedding_api_key="test",
        ),
    ).json()["base"]
    assert base["embedding_api_key_configured"] and "embedding_api_key" not in base
    bid = base["id"]
    service._get_embedding_for_kb(bid).embed_text("a", use_cache=False)
    assert client.patch(
        f"{BASE}/{bid}",
        json=dict(embedding_model_id="model-b", embedding_base_url="https://new.invalid"),
    ).is_success
    service._get_embedding_for_kb(bid).embed_text("b", use_cache=False)
    assert observed == [
        ("https://embed.invalid/v1/embeddings", "Bearer test", "model-a", 2),
        ("https://new.invalid/v1/embeddings", None, "model-b", 2),
    ]
