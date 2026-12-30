"""Exercise real lecture storage without contacting a model provider."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.models.lecture import LectureReport
from src.services import database, storage
from src.web.routes import lectures


@pytest.fixture
def lecture_client(tmp_path, monkeypatch):
    db = database.DatabaseService(tmp_path / "lectures.db")
    monkeypatch.setattr(storage, "get_database", lambda: db)
    service = storage.StorageService()
    monkeypatch.setattr(lectures, "get_storage", lambda: service)
    assert service.add_paper(storage.StoredPaper(id="p", title="Test paper", abstract="abstract"))
    app = FastAPI()
    app.include_router(lectures.router)
    with TestClient(app) as client:
        yield client, service


def test_upload_saves_pdf_and_reuses_existing_title(lecture_client, tmp_path, monkeypatch):
    from pathlib import Path
    import fitz

    monkeypatch.chdir(tmp_path)
    client, service = lecture_client
    from src.agents import pdf_specialist

    def unexpected_llm():
        pytest.fail("Local text extraction must not initialize the model service")

    monkeypatch.setattr(pdf_specialist, "get_llm_service", unexpected_llm)
    title = "Paper lecture upload round trip"
    with fitz.open() as doc:
        doc.new_page().insert_text((72, 72), title)
        pdf = doc.tobytes()
    for filename, duplicate in (("original.pdf", False), ("second.pdf", True)):
        response = client.post("/api/lecture/upload", files={"file": (filename, pdf, "application/pdf")})
        data = response.json()
        assert response.status_code == 200 and data["success"]
        assert data["is_duplicate"] is duplicate
        assert data["title"] == title
        assert data["page_count"] == 1
        assert "arxiv_id" not in data and "task_id" not in data
        if not duplicate:
            first_id = data["paper_id"]
        assert data["paper_id"] == first_id
        paper = service.get_paper(first_id)
        assert paper.source == "upload" and paper.pdf_downloaded
        assert paper.pdf_local_path == data["pdf_path"]
        assert Path(paper.pdf_local_path).read_bytes() == pdf
        assert title in paper.full_text


@pytest.mark.parametrize("duplicate", [False, True])
def test_upload_does_not_claim_success_if_the_record_cannot_be_saved(
    lecture_client, tmp_path, monkeypatch, duplicate
):
    import fitz

    monkeypatch.chdir(tmp_path)
    client, service = lecture_client
    title = "Test paper" if duplicate else "Different uploaded manuscript for the lecture service"
    with fitz.open() as doc:
        doc.new_page().insert_text((72, 72), title)
        pdf = doc.tobytes()
    method = "update_paper_pdf" if duplicate else "add_paper"
    monkeypatch.setattr(service, method, lambda *args: False)
    response = client.post(
        "/api/lecture/upload",
        data={"title": title},
        files={"file": ("upload.pdf", pdf, "application/pdf")},
    )
    assert response.status_code == 500
    assert "无法保存论文记录" in response.json()["detail"]


def test_history_requires_an_existing_session_for_this_lecture(lecture_client):
    client, service = lecture_client
    assert service.add_lecture({"id": "a", "paper_id": "p", "paper_title": "Test paper"})
    assert service.add_qa_session({"id": "q", "lecture_id": "a", "messages": [{"content": "answer"}]})
    path = "/api/lecture/a/qa/history"
    assert client.get(path).status_code == 422
    assert client.get(path, params={"session_id": ""}).status_code == 422
    assert client.get(path, params={"session_id": "missing"}).status_code == 404
    assert client.get("/api/lecture/b/qa/history", params={"session_id": "q"}).status_code == 404
    assert client.get(path, params={"session_id": "q"}).json()["session"]["messages"] == [{"content": "answer"}]


def test_generation_saves_the_lecture_without_an_unqueryable_task_id(lecture_client, monkeypatch):
    from src.agents import lecture

    client, service = lecture_client
    calls = []

    class OfflineLecture:
        async def generate_lecture(self, *, paper_id, title, abstract, pdf_content):
            calls.append((paper_id, title, abstract))
            return LectureReport(id="report", paper_id=paper_id, paper_title=title, status="completed")

    monkeypatch.setattr(lecture, "LectureAgent", OfflineLecture)
    assert client.post("/api/lecture/generate/missing").status_code == 404
    result = client.post("/api/lecture/generate/p")
    assert result.json() == {"status": "started", "paper_id": "p"}
    assert calls == [("p", "Test paper", "abstract")]
    assert service.get_lecture("report")["status"] == "completed"
