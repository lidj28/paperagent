"""Temporary libraries shared by discovery tests."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.services.database import DatabaseService
from src.services.paper_service import PaperService
from src.web.routes import research, subscriptions


@pytest.fixture(name="library")
def isolated_library(tmp_path, monkeypatch):
    db = DatabaseService(tmp_path / "papers.db")
    service = PaperService.__new__(PaperService)
    service.db = db
    service._adapters = {}
    monkeypatch.setattr(subscriptions, "get_paper_service", lambda: service)
    monkeypatch.setattr(subscriptions, "get_database", lambda: db)
    monkeypatch.setattr(research, "get_database", lambda: db)
    app = FastAPI()
    app.include_router(research.router)
    app.include_router(subscriptions.papers_router)
    app.include_router(subscriptions.router)
    with TestClient(app) as client:
        yield db, service, client


def seed(db):
    for index in range(6):
        pid = f"arxiv:2501.1000{index}v1"
        db.add_paper(
            {
                "id": pid,
                "title": f"Paper {index}",
                "abstract": f"Graph learning with {index}% labels",
                "source": "arxiv" if index != 5 else "openreview",
                "topics": ["cs.AI"],
                "pdf_url": "https://example.org/paper.pdf" if index != 3 else "",
                "published_date": f"2025-01-0{index + 1} 20:00:00" if index != 0 else "",
                "created_at": f"2025-02-0{index + 1}",
            }
        )
        if index >= 2:
            db.upsert_paper_triage(pid, {"worth_reading": index != 3, "reason": "data"})
        if index == 5:
            db.update_paper_analysis(pid, {"dimension_scores": {"rigor": 8}}, 8, "recommended")
        if index == 2:
            db.update_paper_user_state(pid, {"reading_status": "read-later"})
