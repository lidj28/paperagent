"""End-to-end analysis with deterministic model responses and real extraction/tools."""

import asyncio
from types import SimpleNamespace

import fitz
import pytest

from src.services import llm, paper_service
from src.services.analysis import grounding, harness, intervention, tools_paper, triage
from src.web.routes import analysis
from tests.discovery_support import isolated_library as isolated_library
from tests.test_discovery_jobs import poll, start


def test_empty_subscriptions_stay_empty_after_restart(library, monkeypatch):
    db, service, _ = library
    sub = service.create_subscription({"name": "Demo", "sources": ["arxiv"]})
    assert service.delete_subscription(sub["id"])
    monkeypatch.setattr(paper_service, "get_database", lambda: db)
    monkeypatch.setattr(paper_service.PaperService, "_init_adapters", lambda self: None)
    assert paper_service.PaperService().list_subscriptions() == []


@pytest.mark.parametrize(
    "bad",
    [
        "{}",
        '{"worth_reading":"unknown","reason":"?"}',
        '{"worth_reading":false}',
        '{"reason":"not a verdict"}',
    ],
)
def test_malformed_triage_is_not_a_negative_verdict(library, monkeypatch, bad):
    db, _, client = library
    db.add_paper({"id": "candidate", "title": "Candidate", "abstract": "Test description"})

    async def generate(**kwargs):
        return bad

    monkeypatch.setattr(triage, "get_llm_service", lambda: SimpleNamespace(generate=generate))
    job = poll(client, start(client, kind="triage", paper_ids=["candidate"]))
    assert job["status"] == "failed"
    assert db.get_paper_triage("candidate") is None


def test_real_tools_commit_grounded_report_from_collection(library, monkeypatch, tmp_path):
    db, service, client = library
    pid = "test:study"
    db.set_active_model("offline", "fixture")
    monkeypatch.setattr(
        db, "get_llm_provider", lambda _: {"type": "openai", "apiHost": "offline", "apiKey": ""}
    )
    for module in (grounding, intervention, analysis):
        monkeypatch.setattr(module, "get_database", lambda: db)
    monkeypatch.setattr(intervention, "_runs", {})

    async def discover(max_results):
        return [
            SimpleNamespace(
                id=pid,
                source="test",
                title="Measured improvement",
                abstract="Evaluation across two datasets",
                pdf_url="https://example.org/fixture.pdf",
            )
        ]

    service._adapters = {"test": SimpleNamespace(fetch_latest=discover)}

    async def generate(**kwargs):
        assert "Measured improvement" in kwargs["prompt"]
        return '{"worth_reading":true,"confidence":91,"reason":"请核对指标差值。"}'

    monkeypatch.setattr(triage, "get_llm_service", lambda: SimpleNamespace(generate=generate))
    collected = poll(
        client, start(client, kind="collect", plan={"sources": ["test"]}, auto_triage=True)
    )
    assert collected["counts"]["worth"] == 1
    assert db.get_paper_triage(pid)["confidence"] == 0.91
    path = tmp_path / "grounded.pdf"
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_textbox(
            fitz.Rect(25, 25, 480, 640),
            "Results. Table 1: baseline 71.0%, model 74.0%.\n"
            + "An evaluation of visual reasoning. " * 20,
        )
        doc.save(path)
    assert db.update_paper_pdf(pid, str(path), "")
    runner = harness.AnalysisHarness.__new__(harness.AnalysisHarness)
    runner.db = db
    monkeypatch.setattr(intervention, "get_harness", lambda: runner)

    async def only_model_response(prompt, provider_id, model_id, *args, control, **kwargs):
        assert (provider_id, model_id) == ("offline", "fixture")
        assert "Measured improvement" in prompt
        assert kwargs["max_tool_rounds"] == 4
        assert control.config.history_search is False
        await control.before_round(0)
        await tools_paper._update_todos([{"id": "t1", "text": "复算提升幅度"}])
        yield {"type": "tool_call", "tool": "update_todos"}
        await control.before_round(1)
        result = await tools_paper._read_pages(pid, 1)
        assert "71.0%" in result["text"] and "74.0%" in result["text"]
        yield {"type": "tool_call", "tool": "read_pages"}
        await control.before_round(2)
        evidence = await tools_paper._record_finding(
            "提升 3 个百分点",
            ["[p.1]"],
            kind="recompute",
            detail="表 1 两行相减，74.0 - 71.0 = 3.0 个百分点。",
            todo_id="t1",
        )
        await tools_paper._update_todos([{"id": "t1", "text": "复算提升幅度", "status": "done"}])
        yield {"type": "tool_call", "tool": "record_finding"}
        last = await control.before_round(3)
        assert last.inject and control.state.rounds_used == 4
        report = await tools_paper._write_report(
            "指标相差 3 个百分点 [p.1]",
            {
                "rigor": {"score": 8, "evidence": [evidence["finding_id"]]},
                "impact": {"score": 10, "evidence": ["missing"]},
            },
            "对比依据见表 1",
        )
        assert report["saved"]
        yield {"type": "tool_call", "tool": "write_report"}

    monkeypatch.setattr(runner, "_generate_response_with_tools", only_model_response)
    deep = poll(client, start(client, kind="deep", paper_ids=[pid], budget=4))
    assert deep["status"] == "done", deep
    full = asyncio.run(analysis.paper_report(pid))
    assert full["report"]["scores"]["impact"]["score"] is None
    assert full["report"]["substance"]["sufficient"]
    assert full["findings"][0]["anchors"] == ["[p.1]"]
    assert db.get_paper(pid)["score"] == 8
    item = client.get("/api/recommendations").json()["papers"][0]
    assert "深读评分" in item["recommendation_reasons"][0]
    assert item["id"] == pid
    stored = db.get_analysis_run(deep["items"][0]["run_id"])
    assert stored["status"] == "done" and stored["rounds_used"] == 4


def test_digest_uses_new_report_text(library, monkeypatch):
    from src.services import scheduler

    db, _, _ = library
    monkeypatch.setattr(scheduler, "get_database", lambda: db)
    db.add_paper({"id": "p", "title": "Measured"})
    db.update_paper_analysis(
        "p",
        {
            "source": "analysis_run",
            "markdown": "Real checked finding [p.3]",
            "substance": {"sufficient": True},
        },
        7.8,
        "Recommended reads",
    )
    prompts = []

    async def generate(**kwargs):
        prompts.append(kwargs["prompt"])
        return "Brief"

    monkeypatch.setattr(llm, "get_llm_service", lambda: SimpleNamespace(generate=generate))
    result = asyncio.run(scheduler.SchedulerService().execute_task("daily_digest"))
    assert result.get("total_analyzed") == 1
    assert "Real checked finding" in prompts[0]


def test_same_feedback_cannot_amplify_personalization_on_repeat_save(library):
    db, _, client = library
    db.add_paper({"id": "p", "title": "Example"})
    path = "/api/paper/p/user-state"
    for patch in [
        {"user_rating": 4, "notes": "Check table"},
        {"user_rating": 4, "notes": "Check table"},
        {"user_rating": 4, "notes": "Check table again"},
    ]:
        assert client.patch(path, json=patch).is_success
    with db._connect() as conn:
        counts = dict(
            conn.execute(
                "select interaction_type,count(*) from paper_interactions group by interaction_type"
            )
        )
    assert counts == {"rate": 1, "note": 2}
    assert client.patch(path, json={"user_rating": 0, "notes": ""}).is_success
    result = client.get(path).json()
    assert not result["user_rating"] and not result["notes"]
