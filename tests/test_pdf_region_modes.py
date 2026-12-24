"""Exercise the reader API with temporary PDFs and SQLite, without model downloads."""

import builtins
import json
from types import SimpleNamespace
from unittest.mock import Mock

import fitz
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.services import pdf_structure
from src.services.database import DatabaseService
from src.services.pdf_structure import PDFStructureService, StructureResult
from src.web import pdf_chat_routes as routes


@pytest.fixture
def reader(tmp_path, monkeypatch):
    pdf = tmp_path / "paper.pdf"
    with fitz.open() as doc:
        for number in range(1, 8):
            doc.new_page().insert_text((35, 105), f"Text in the paper on page {number}.")
        doc.save(pdf)
    monkeypatch.setattr(
        "src.services.database.get_settings", lambda: SimpleNamespace(data_dir=tmp_path)
    )
    db = DatabaseService(tmp_path / "reader.db")
    assert db.add_pdf_chat_session(
        {
            "id": "s",
            "title": "Test",
            "filename": pdf.name,
            "pdf_path": str(pdf),
            "page_count": 7,
            "structure_status": "disabled",
        }
    )
    chat = SimpleNamespace(
        db=db, get_session=lambda sid: SimpleNamespace(**db.get_pdf_chat_session(sid))
    )
    service = PDFStructureService()
    service.ensure_p2t_model = Mock(side_effect=AssertionError("unexpected Pix2Text load"))
    service._extract_with_mineru = Mock(side_effect=AssertionError("unexpected MinerU load"))
    monkeypatch.setattr(routes, "get_database", lambda: db)
    monkeypatch.setattr(routes, "get_pdf_chat_service", lambda: chat)
    monkeypatch.setattr(routes, "_reparse_manager", routes.ReparseTaskManager())
    monkeypatch.setattr(pdf_structure, "get_pdf_structure_service", lambda: service)
    app = FastAPI()
    app.include_router(routes.router)
    with TestClient(app) as client:
        yield client, db, service, pdf


def stream(client, method="auto"):
    response = client.post(
        "/sessions/s/reparse",
        json={
            "method": method,
            "currentPage": 6,
            "stream": True,
        },
    )
    assert response.status_code == 200, response.text
    assert "text/event-stream" in response.headers["content-type"]
    return [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
    ]


def test_capability_probe_and_auto_are_model_free(reader, monkeypatch):
    client, db, service, _ = reader
    original = builtins.__import__

    def guard(module, *args, **kwargs):
        assert module.split(".")[0] not in {"pix2text", "mineru", "torch"}
        return original(module, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guard)
    methods = client.get("/parse-methods").json()
    assert methods["auto_target"] == "native"
    assert {m["id"] for m in methods["methods"]} >= {"native", "pix2text", "mineru"}
    service._pix2text_available = service._mineru_available = True
    events = stream(client)
    assert events[0]["type"] == "start"
    pages = [e for e in events if e["type"] == "pages_done"]
    assert pages[0]["pages"] == [6]
    assert sorted(p for e in pages for p in e["pages"]) == list(range(1, 8))
    assert events[-1]["type"] == "done" and events[-1]["done"] == 7
    assert client.get("/sessions/s/structure").json()["current_parse_method"] == "native"
    assert db.get_parsed_pages("s", "native") == list(range(1, 8))
    assert client.post("/sessions/s/reparse", json={"stream": True}).json()["cached"]
    service.ensure_p2t_model.assert_not_called()
    service._extract_with_mineru.assert_not_called()


def test_partial_cache_and_legacy_mode_are_isolated(reader):
    client, db, _, _ = reader
    item = {"id": "same", "type": "text", "page": 1, "bbox": {}, "content": "cached"}
    assert db.save_structure_elements_page("s", 1, [item], "native")
    assert db.save_structure_elements_page("s", 1, [dict(item, content="old")], "pymupdf")
    events = stream(client)
    assert events[0]["parsedPages"] == [1]
    assert [e["content"] for e in events[0]["elements"]] == ["cached"]
    assert all(1 not in e["pages"] for e in events if e["type"] == "pages_done")
    assert len(client.get("/sessions/s/structure").json()["regions"]) == 7
    assert db.get_structure_elements("s", parse_method="pymupdf")[0]["content"] == "old"


@pytest.mark.parametrize("method", ["mineru", "pix2text", "unknown"])
def test_unavailable_or_unknown_engine_cannot_switch_method(reader, method):
    client, db, service, _ = reader
    service._pix2text_available = service._mineru_available = False
    response = client.post("/sessions/s/reparse", json={"method": method, "stream": True})
    assert response.status_code == 400
    assert not db.get_pdf_chat_session("s")["current_parse_method"]
    service.ensure_p2t_model.assert_not_called()
    service._extract_with_mineru.assert_not_called()


def test_model_failure_keeps_existing_selection(reader):
    client, db, service, _ = reader
    assert stream(client)[-1]["type"] == "done"
    service._pix2text_available = service._mineru_available = True
    service.ensure_p2t_model.side_effect = RuntimeError("missing model weights")
    assert stream(client, "pix2text")[-1]["type"] == "error"
    service.ensure_p2t_model.assert_called_once()
    service._extract_with_mineru.side_effect = None
    service._extract_with_mineru.return_value = StructureResult(parse_method="pymupdf")
    assert stream(client, "mineru")[-1]["type"] == "error"
    assert db.get_pdf_chat_session("s")["current_parse_method"] == "native"
    assert not db.get_parsed_pages("s", "mineru")
    assert len(client.get("/sessions/s/structure").json()["regions"]) == 7


def test_explicit_mineru_runs_once_and_cache_survives_uninstall(reader):
    client, db, service, pdf = reader
    service._mineru_available = True
    fixture = service.extract_structure(pdf, "s", "native")
    fixture.parse_method = "mineru"
    service._extract_with_mineru.side_effect = None
    service._extract_with_mineru.return_value = fixture
    assert stream(client, "mineru")[-1]["type"] == "done"
    assert db.get_pdf_chat_session("s")["current_parse_method"] == "mineru"
    service._mineru_available = False
    response = client.post("/sessions/s/reparse", json={"method": "mineru", "stream": True})
    assert response.json()["cached"]
    service._extract_with_mineru.assert_called_once()
    assert stream(client)[-1]["type"] == "done"
    assert db.get_parsed_pages("s", "native") == db.get_parsed_pages("s", "mineru")


def test_scan_does_not_implicitly_launch_ocr(reader):
    client, db, service, pdf = reader
    with fitz.open() as doc:
        for _ in range(7):
            doc.new_page()
        doc.save(pdf)
    events = stream(client)
    assert events[-1]["type"] == "done" and events[-1]["done"] == 7
    assert not client.get("/sessions/s/structure").json()["regions"]
    service.ensure_p2t_model.assert_not_called()
    service._extract_with_mineru.assert_not_called()


@pytest.mark.parametrize(
    "provider,device,expected",
    [
        (True, False, "cpu"),
        (False, True, "cpu"),
        (True, True, "cuda"),
    ],
)
def test_pix2text_needs_both_provider_and_visible_device(monkeypatch, provider, device, expected):
    import sys

    ort = SimpleNamespace(
        get_available_providers=lambda: ["CUDAExecutionProvider"] if provider else []
    )
    torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: device))
    monkeypatch.setitem(sys.modules, "onnxruntime", ort)
    monkeypatch.setitem(sys.modules, "torch", torch)
    assert PDFStructureService._detect_p2t_device() == expected


def test_mineru_uses_v2_table_body_and_figure_caption():
    service = PDFStructureService()
    html = "<table><tr><th>Method</th><th>Acc</th></tr><tr><td>A</td><td>98.1</td></tr></table>"
    text, markup, latex = service._mineru_content(
        {"type": "table", "table_body": html, "table_caption": ["Table 2"]}, "table"
    )
    assert "98.1" in text and markup == html and latex is None
    text, markup, latex = service._mineru_content(
        {"type": "image", "image_caption": ["Figure 1.", "Network\ud800 overview"]}, "figure"
    )
    assert text == "Figure 1.\nNetwork overview" and markup is None and latex is None
    assert service._mineru_content({"html": [html]}, "table")[1] == html
    assert service._mineru_content({"text": "x + y"}, "formula") == ("x + y", None, "x + y")


def test_partial_pix2text_cancellation_can_resume_without_reprocessing(reader):
    client, db, service, pdf = reader
    service._pix2text_available = True
    service.ensure_p2t_model.side_effect = None
    seen = []

    def model_page(path, sid, page):
        seen.append(page)
        out = service.extract_pages(path, sid, [page], "native")
        out.parse_method = "pix2text"
        if len(seen) == 2:
            routes._reparse_manager.cancel(sid)
        return out

    service.extract_p2t_single_page = model_page
    assert stream(client, "pix2text")[-1]["cancelled"]
    assert db.get_parsed_pages("s", "pix2text") == [6]
    assert db.get_pdf_chat_session("s")["structure_status"] == "partial"
    assert not routes._reparse_manager.is_busy("s")
    events = stream(client, "pix2text")
    assert events[0]["parsedPages"] == [6]
    assert seen.count(6) == 1 and events[-1]["done"] == 7
    assert db.get_pdf_chat_session("s")["structure_status"] == "completed"


def test_busy_model_does_not_block_lightweight_reader(reader, monkeypatch):
    import threading

    client, _, service, _ = reader
    lock = threading.Lock()
    monkeypatch.setattr(routes, "_pdf_model_lock", lock)
    service._mineru_available = True
    with lock:
        denied = client.post("/sessions/s/reparse", json={"method": "mineru", "stream": True})
        assert denied.status_code == 409
        assert stream(client)[-1]["type"] == "done"
    service._extract_with_mineru.assert_not_called()


def test_load_failure_releases_model_and_session(reader):
    client, _, service, _ = reader
    service._pix2text_available = True
    service.ensure_p2t_model.side_effect = RuntimeError("weights unavailable")
    service._unload_models = Mock()
    assert stream(client, "pix2text")[-1]["type"] == "error"
    service._unload_models.assert_called_once()
    assert not routes._pdf_model_lock.locked()
    assert not routes._reparse_manager.is_busy("s")
