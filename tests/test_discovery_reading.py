"""Use local document bytes and an isolated library, including existing analysis records."""

import asyncio
from concurrent.futures import ThreadPoolExecutor

import fitz
import httpx
import pytest

from src.services.analysis import grounding
from src.services.analysis.harness import AnalysisConfig, AnalysisHarness
from src.services.preference_manager import PreferenceManager
from tests.discovery_support import isolated_library as isolated_library
from tests.discovery_support import seed


def test_recommendations_explain_evidence_and_respect_feedback_immediately(library):
    db, _, client = library
    seed(db)
    response = client.get("/api/recommendations").json()
    assert [p["title"] for p in response["papers"]] == ["Paper 5", "Paper 4", "Paper 2"]
    report, candidate, _ = response["papers"]
    assert report["recommendation_basis"] == "report"
    assert "8" in report["recommendation_reasons"][0]
    assert "analysis" not in report and "full_text" not in report
    assert candidate["recommendation_basis"] == "triage"
    assert candidate["triage"]["reason"] in candidate["recommendation_reasons"][0]
    assert candidate["recommendation_signals"]["analysis"] is None
    asyncio.run(PreferenceManager(db).record_interaction(candidate["id"], "dismiss"))
    assert client.patch(
        f"/api/paper/{report['id']}/status", json={"reading_status": "read"}
    ).is_success
    remaining = client.get("/api/recommendations").json()["papers"]
    assert [p["title"] for p in remaining] == ["Paper 2"]


def test_recommendations_exclude_negative_reports_and_disclose_historical_ratings(library):
    db, _, client = library
    for pid, score, label in [
        ("negative", 8.1, "skip"),
        ("low", 3.9, "optional"),
        ("positive", 7.2, "recommended"),
    ]:
        db.add_paper(
            {
                "id": pid,
                "title": pid,
                "score": score,
                "is_analyzed": True,
                "recommendation": label,
                "analysis": {"evaluation": {"impact_score": score}},
            }
        )
    items = client.get("/api/recommendations").json()["papers"]
    assert [p["id"] for p in items] == ["positive"]
    assert "历史评分" in items[0]["recommendation_reasons"][0]


def test_preference_uses_topic_ids_and_does_not_require_remote_embeddings(library, monkeypatch):
    from src.services.specter_service import SpecterService

    db, _, client = library
    calls = []

    async def disallow(*args):
        calls.append(args)
        return {}

    monkeypatch.setattr(SpecterService, "batch_embeddings", disallow)
    for name, topics in [("c", ["cs.CV"]), ("b", ["cs.AI"]), ("a", ["cs.CV"])]:
        db.add_paper(
            {
                "id": name,
                "title": f"Study {name}",
                "topics": topics,
                "is_analyzed": True,
                "score": 8,
                "analysis": {"dimension_scores": {"rigor": 8}},
            }
        )
    assert client.patch("/api/paper/c/status", json={"reading_status": "favorite"}).is_success
    papers = client.get("/api/recommendations?limit=9").json()["papers"]
    assert not calls, "refreshing local recommendations must not fetch embeddings"
    assert [p["id"] for p in papers] == ["a", "b"]
    assert any("cs.CV" in r for r in papers[0]["recommendation_reasons"])
    assert papers[0]["recommendation_score"] > papers[1]["recommendation_score"]
    assert papers[0]["recommendation_signals"]["specter"] is None


def test_reading_status_transitions_reset_flags_and_are_idempotent(library):
    db, _, client = library
    db.add_paper({"id": "one", "title": "Mutable state"})
    for status in ("favorite", "favorite", "reading", "read-later", "unread"):
        assert client.patch("/api/paper/one/status", json={"reading_status": status}).is_success
    state = client.get("/api/paper/one/user-state").json()
    assert not state["is_favorited"] and not state["is_read"]
    with db._connect() as conn:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM paper_interactions WHERE interaction_type='favorite'"
            ).fetchone()[0]
            == 1
        )


def document_bytes():
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_textbox(
            fitz.Rect(20, 20, 540, 700), "PaperAgent evidence. Anchor on page 1. " * 20
        )
        return doc.tobytes()


def test_reader_import_reuses_local_pdf_and_one_session_under_double_click(
    library, monkeypatch, tmp_path
):
    from src.services import pdf_chat

    db, _, client = library
    path = tmp_path / "library.pdf"
    path.write_bytes(document_bytes())
    db.add_paper({"id": "arxiv:local", "title": "Local manuscript", "pdf_local_path": str(path)})
    chat = pdf_chat.PDFChatService.__new__(pdf_chat.PDFChatService)
    chat.db = db
    chat.pdf_dir = tmp_path
    monkeypatch.setattr(pdf_chat, "get_pdf_chat_service", lambda: chat)
    monkeypatch.setattr(grounding, "get_database", lambda: db)
    with ThreadPoolExecutor(2) as pool:
        responses = list(
            pool.map(lambda _: client.post("/api/paper/arxiv:local/import-to-pdf"), range(2))
        )
    assert [r.status_code for r in responses] == [200, 200]
    assert len({r.json()["session_id"] for r in responses}) == 1
    assert db.get_pdf_chat_session_by_paper("arxiv:local")["page_count"] == 1
    assert client.get("/api/paper/arxiv:local/user-state").json()["reading_status"] == "reading"


def test_pdf_download_validates_each_redirect_before_sending(library, monkeypatch, tmp_path):
    import socket

    from src.services import paper_pdf

    original = httpx.AsyncClient
    calls = []

    def serve(request):
        calls.append(request.url.host)
        return httpx.Response(302, headers={"Location": "https://internal.invalid/file"})

    def lookup(host, *args, **kwargs):
        address = "10.0.0.9" if host == "internal.invalid" else "93.184.216.34"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(serve), **kw)
    )
    target = tmp_path / "file.pdf"
    with pytest.raises(grounding.GroundingError):
        asyncio.run(paper_pdf._download("https://journals.example.org/source", target))
    assert calls == ["journals.example.org"]
    assert not target.exists()


def test_local_proxy_synthetic_addresses_only_for_known_publisher_hosts(monkeypatch):
    import socket

    from src.services.paper_pdf import _check_url

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("198.18.1.5", 443))],
    )

    async def run():
        await _check_url(httpx.Request("GET", "https://arxiv.org/pdf/2410.13125v1"))
        for address in ["198.18.1.5", "arxiv.org.example", "127.0.0.1", "[::1]"]:
            with pytest.raises(grounding.GroundingError):
                await _check_url(httpx.Request("GET", "https://" + address + "/file"))

    asyncio.run(run())


def test_analysis_loads_missing_pdf_once_and_rejects_html(library, monkeypatch):
    import socket

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ],
    )
    db, _, _ = library
    monkeypatch.setattr(grounding, "get_database", lambda: db)
    calls = []
    raw = document_bytes()

    def serve(request):
        calls.append(request.url.path)
        return httpx.Response(
            200, content=raw if request.url.path == "/valid" else b"<html>not a paper</html>"
        )

    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(serve), **kw)
    )
    for key in ["valid", "bad"]:
        db.add_paper(
            {
                "id": key,
                "title": key,
                "pdf_url": f"https://example.org/{key}",
                "full_text": "preserve me",
            }
        )
    harness = AnalysisHarness.__new__(AnalysisHarness)
    harness.db = db

    async def none(*args):
        return ""

    monkeypatch.setattr(harness, "_history_context", none)
    monkeypatch.setattr(harness, "_preference_context", none)

    async def run():
        for _ in range(2):
            _, _, pages = await harness.build_briefing(AnalysisConfig(paper_id="valid"))
            assert pages == 1
        with pytest.raises(grounding.GroundingError, match="PDF"):
            await harness.build_briefing(AnalysisConfig(paper_id="bad"))

    asyncio.run(run())
    assert calls == ["/valid", "/bad"]
    assert db.get_paper("valid")["full_text"] == "preserve me"
    assert not db.get_paper("bad")["pdf_downloaded"]


def test_archived_analysis_visible_without_fabricating_a_run(library, monkeypatch):
    from src.web.routes import analysis

    db, _, client = library
    monkeypatch.setattr(analysis, "get_database", lambda: db)
    db.add_paper(
        {
            "id": "old",
            "title": "Earlier study",
            "is_analyzed": True,
            "score": 7.9,
            "analysis": {
                "one_sentence_summary": "Key result from archive",
                "limitations": ["Small validation set"],
                "evaluation": {"rigor_score": 7.8, "innovation_score": "8.0"},
            },
        }
    )
    db.add_paper(
        {
            "id": "old2",
            "title": "Later study",
            "is_analyzed": True,
            "score": 7.5,
            "analysis": {
                "summary": "Pipeline finding",
                "key_findings": ["Evaluation under shift"],
                "recommendation_detail": {"reasoning": "A useful comparison"},
                "evaluation": {"aggregated_scores": {"impact": {"final_score": 7.5}}},
            },
        }
    )
    for pid, dim, score, expected in [
        ("old", "rigor", 7.8, "Small validation set"),
        ("old2", "impact", 7.5, "Pipeline finding"),
    ]:
        response = asyncio.run(analysis.paper_report(pid))
        assert not response["run_id"] and response["findings"] == []
        assert response["report"]["legacy"] is True
        assert response["report"]["scores"][dim]["score"] == score
        assert expected in response["report"]["markdown"]
        p = client.get("/api/paper/" + pid).json()
        assert p["dimension_scores"][dim] == score
        assert "full_text" not in p
    assert db.list_analysis_runs("old") == []


def test_archive_unpacks_nested_reports_and_does_not_invent_missing_summaries():
    from src.services.analysis.archives import archived_report

    def report(data):
        return archived_report({"is_analyzed": True, "analysis": data})

    run = report(
        {
            "reader": {"summary": "Input images differ."},
            "analyst": {"analysis": "Test on three sets."},
            "critic": {"review": {"weaknesses": ["Missing baseline."]}, "raw_response": "HIDDEN"},
            "evaluator": {"evaluation": {"dimension_scores": {"impact": 8}}},
        }
    )
    assert "Input images" in run["markdown"] and "three sets" in run["markdown"]
    assert "Missing baseline" in run["markdown"] and "HIDDEN" not in run["markdown"]
    assert run["scores"]["impact"]["score"] == 8
    nested = report(
        {
            "detailed_analysis": {"core_contribution": "New dataset."},
            "critical_analysis": {"strengths": ["Open code."]},
        }
    )
    assert "New dataset" in nested["markdown"] and "Open code" in nested["markdown"]
    assert not report({"detailed_analysis": {"core_contribution": ""}})["markdown"]
    assert not report({"reader": None, "evaluation": {"impact_score": "nan"}})["scores"]


def test_recommendations_do_not_imply_high_quality_for_insufficient_evidence(library):
    db, _, client = library
    db.add_paper(
        {
            "id": "weak",
            "title": "No evidence",
            "score": 9.9,
            "is_analyzed": True,
            "analysis": {"substance": {"sufficient": False, "count": 0, "required": 3}},
        }
    )
    db.add_paper(
        {
            "id": "solid",
            "title": "Detailed analysis",
            "score": 7.6,
            "is_analyzed": True,
            "analysis": {"substance": {"sufficient": True, "count": 3, "required": 3}},
        }
    )
    assert [p["id"] for p in client.get("/api/recommendations").json()["papers"]] == ["solid"]
    result = client.get("/api/papers").json()
    assert next(p for p in result["papers"] if p["id"] == "weak")["evidence_short"] is True
