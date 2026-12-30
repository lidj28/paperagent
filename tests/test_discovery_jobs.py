"""Exercise actual queue, HTTP, persistence and report writeback without remote inference."""

import asyncio
import time
from types import SimpleNamespace

import pytest

from src.services.analysis import intervention, triage
from src.services.analysis.state import AnalysisRunState
from tests.discovery_support import isolated_library as isolated_library
from tests.discovery_support import seed

JOBS = "/api/discovery/jobs"


def poll(client, job_id, test=lambda job: job["status"] not in ("running", "stopping")):
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        job = client.get(f"{JOBS}/{job_id}").json()
        if test(job):
            return job
        time.sleep(0.015)
    pytest.fail(f"Job did not reach expected state: {job}")


def start(client, **data):
    response = client.post(JOBS, json=data)
    assert response.status_code == 202, response.text
    return response.json()["id"]


def test_reject_unbounded_batches_and_missing_papers(library):
    _, _, client = library
    for invalid in [
        {"kind": "deep", "paper_ids": []},
        {"kind": "deep", "paper_ids": ["x"], "budget": 0},
        {"kind": "collect", "plan": {"sources": []}},
        {
            "kind": "collect",
            "plan": {"sources": ["x", "y"], "max_results": 100},
            "auto_triage": True,
        },
        {"kind": "triage", "paper_ids": ["x"] * 201},
        {"kind": "triage", "paper_ids": ["x"], "surprise": True},
    ]:
        assert client.post(JOBS, json=invalid).status_code == 422
    assert client.post(JOBS, json={"kind": "deep", "paper_ids": ["missing"]}).status_code == 404


def test_collection_snapshot_scopes_results_and_triages_only_new_ids(library, monkeypatch):
    db, service, client = library
    seed(db)

    async def fetch_latest(max_results):
        return [
            SimpleNamespace(id="arxiv:2501.10000v1", source="arxiv", title="Duplicate"),
            SimpleNamespace(id="other:1", source="other", title="An interesting paper"),
        ]

    service._adapters = {
        "other": SimpleNamespace(fetch_latest=fetch_latest),
        "down": SimpleNamespace(is_available=False),
    }

    async def verdict(self, paper, *args, **kwargs):
        return triage.TriageVerdict(paper["id"], True, 0.91, "Identifies a baseline error")

    monkeypatch.setattr(triage.TriageService, "triage_paper", verdict)
    jid = start(client, kind="collect", plan={"sources": ["other", "down"]}, auto_triage=True)
    job = poll(client, jid)
    assert job["status"] == "partial"
    assert job["sources"][0]["duplicated"] == 1
    assert job["sources"][1]["error"]
    assert job["counts"]["worth"] == 1
    assert db.get_paper_triage("other:1")["worth_reading"]
    assert not db.get_paper_triage("arxiv:2501.10000v1")
    result = client.get("/api/papers", params={"job_id": jid, "triage": "worth"}).json()
    assert result["total"] == 1
    assert result["papers"][0]["id"] == "other:1"
    assert "items" not in client.get(JOBS).json()["jobs"][0]
    assert client.get("/api/papers?job_id=missing").json()["total"] == 0
    # The API can reconstruct this finished job from a fresh service instance.
    fresh = type(service).__new__(type(service))
    fresh.db = db
    assert fresh.jobs.get(jid)["items"] == job["items"]


def test_rate_limited_batch_stops_before_requesting_next_chunk(library, monkeypatch):
    from src.services.llm_adapters import RateLimitError

    db, _, client = library
    ids = [f"rate-{i}" for i in range(9)]
    for pid in ids:
        db.add_paper({"id": pid, "title": pid})
    calls = []

    async def rate_limited(**kwargs):
        calls.append(kwargs["paper_id"])
        raise RateLimitError("limited", status_code=429)

    monkeypatch.setattr(triage, "get_llm_service", lambda: SimpleNamespace(generate=rate_limited))
    job = poll(client, start(client, kind="triage", paper_ids=ids))
    assert len(calls) == 1
    assert job["status"] == "failed"
    assert all(i["status"] == "failed" and "限流" in i["reason"] for i in job["items"])
    assert not db.get_paper_triage_batch(ids)


def test_triage_handles_skips_failures_and_retry_without_touching_successes(library, monkeypatch):
    db, _, client = library
    seed(db)
    ids = [f"arxiv:2501.1000{i}v1" for i in range(3)]
    failed = {ids[1]}

    async def verdict(self, paper, *args, **kwargs):
        return triage.TriageVerdict(paper["id"], False, 0.6, "Reason", failed=paper["id"] in failed)

    monkeypatch.setattr(triage.TriageService, "triage_paper", verdict)
    jid = start(client, kind="triage", paper_ids=[*ids, ids[0]])
    job = poll(client, jid)
    assert [item["status"] for item in job["items"]] == ["done", "failed", "skipped"]
    assert job["status"] == "partial"
    assert db.get_paper_triage(ids[1]) is None
    assert db.get_paper_triage(ids[2])["worth_reading"]
    failed.clear()
    result = client.post(f"{JOBS}/{jid}/retry")
    assert result.status_code == 202
    retried = poll(client, result.json()["id"])
    assert [i["paper_id"] for i in retried["items"]] == [ids[1]]
    assert retried["status"] == "done"
    assert client.post(f"{JOBS}/{retried['id']}/retry").status_code == 409


@pytest.fixture
def runs(library, monkeypatch):
    db, _, _ = library
    seed(db)
    ids = [f"arxiv:2501.1000{i}v1" for i in range(6)]
    monkeypatch.setattr(intervention, "get_database", lambda: db)
    monkeypatch.setattr(intervention, "_runs", {})

    class Harness:
        hold = False

        async def run(self, config, control_ref, on_budget_exhausted, emit_sink):
            if config.paper_id == ids[0]:
                yield {"type": "error", "content": "无法取得 PDF"}
                return
            while self.hold:
                await asyncio.sleep(0.01)
            state = AnalysisRunState(config.paper_id, run_id=config.run_id)
            control_ref["state"] = state
            assert await on_budget_exhausted(config.budget) is None
            state.report = {
                "markdown": f"Budget {config.budget}",
                "recommendation": "recommended",
                "scores": {"rigor": {"score": 8}},
            }
            yield {"type": "report", **state.report}

    harness = Harness()
    monkeypatch.setattr(intervention, "get_harness", lambda: harness)
    return harness, ids


def test_deep_runs_are_linked_report_backed_and_bounded(library, runs):
    db, _, client = library
    _, ids = runs
    jid = start(client, kind="deep", paper_ids=[ids[0], ids[1], ids[5]], budget=12)
    job = poll(client, jid)
    assert job["status"] == "partial"
    bad, good, skip = job["items"]
    assert bad["status"] == "failed" and "PDF" in bad["reason"]
    assert db.get_analysis_run(bad["run_id"])["status"] == "failed"
    assert good["status"] == "done"
    assert db.get_paper(ids[1])["score"] == 8
    assert db.get_analysis_run(good["run_id"])["report"]["markdown"] == "Budget 12"
    assert skip["status"] == "skipped"
    assert db.get_paper(ids[5])["analysis"]["dimension_scores"] == {"rigor": 8}


def test_stop_leaves_inflight_paper_intact_and_prevents_duplicate_batches(library, runs):
    db, _, client = library
    harness, ids = runs
    harness.hold = True
    jid = start(client, kind="deep", paper_ids=ids[1:4])
    try:
        poll(client, jid, lambda j: bool(j["items"][0].get("run_id")))
        assert client.post(JOBS, json={"kind": "deep", "paper_ids": [ids[2]]}).status_code == 409
        assert client.post(f"{JOBS}/{jid}/stop").json()["status"] == "stopping"
    finally:
        harness.hold = False
    job = poll(client, jid)
    assert job["status"] == "stopped"
    assert [i["status"] for i in job["items"]] == ["done", "cancelled", "cancelled"]
    assert db.get_paper(ids[1])["is_analyzed"] and not db.get_paper(ids[2])["is_analyzed"]


def test_pending_stage_and_batch_skip_already_analyzed_without_a_triage_row(library, monkeypatch):
    db, _, client = library
    db.add_paper({"id": "done", "title": "Completed", "is_analyzed": True, "score": 8})
    db.add_paper({"id": "pending", "title": "Pending"})
    assert client.get("/api/stats").json()["triage_pending"] == 1
    listed = client.get("/api/papers?triage=pending").json()
    assert [p["id"] for p in listed["papers"]] == ["pending"]
    calls = []

    async def verdict(self, paper, *args, **kwargs):
        calls.append(paper["id"])
        return triage.TriageVerdict(paper["id"], True, 0.9, "Read.")

    monkeypatch.setattr(triage.TriageService, "triage_paper", verdict)
    res = poll(client, start(client, kind="triage", paper_ids=["done", "pending"]))
    assert res["counts"]["skipped"] == 1 and calls == ["pending"]
    poll(client, start(client, kind="triage", paper_ids=["done"], force=True))
    assert calls == ["pending", "done"]


def test_triage_persistence_failure_is_retryable(library, monkeypatch):
    db, _, client = library
    db.add_paper({"id": "p", "title": "Example"})

    async def verdict(*args, **kwargs):
        return triage.TriageVerdict("p", True, 0.9, "Check experiments.")

    monkeypatch.setattr(triage.TriageService, "triage_paper", verdict)
    monkeypatch.setattr(db, "upsert_paper_triage", lambda *args: False)
    job = poll(client, start(client, kind="triage", paper_ids=["p"]))
    assert job["status"] == "failed"
    assert "保存" in job["items"][0]["reason"]
    assert not db.get_paper_triage("p")


def test_model_and_preference_snapshot_stays_fixed_between_chunks(library, monkeypatch):
    db, _, client = library
    ids = [str(i) for i in range(6)]
    for pid in ids:
        db.add_paper({"id": pid, "title": "Title " + pid})
    db.set_active_model("p1", "first")
    calls = []

    async def preference(*args):
        calls.append("read")
        return "vision"

    async def verdict(self, paper, preference_text, provider_id=None, model_id=None):
        calls.append((model_id, provider_id, preference_text))
        db.set_active_model("p2", "second")
        return triage.TriageVerdict(paper["id"], False, 0.5, "Ok.")

    monkeypatch.setattr(triage.TriageService, "triage_paper", verdict)
    monkeypatch.setattr(triage.TriageService, "_preference_text", preference)
    job = poll(client, start(client, kind="triage", paper_ids=ids))
    assert job["counts"]["done"] == 6
    assert calls == ["read"] + [("first", "p1", "vision")] * 6
    assert job["model_id"] == "first"


def test_mixed_failures_offer_separate_retry_for_unfinished_papers(library, monkeypatch):
    db, service, client = library

    async def latest(max_results):
        return [SimpleNamespace(id="p", title="A paper", source="src")]

    service._adapters = {"src": SimpleNamespace(fetch_latest=latest)}
    calls = []

    async def verdict(*args, **kwargs):
        calls.append("p")
        return triage.TriageVerdict("p", False, 0.5, "Try again", failed=len(calls) == 1)

    monkeypatch.setattr(triage.TriageService, "triage_paper", verdict)
    jid = start(client, kind="collect", plan={"sources": ["src", "unavailable"]}, auto_triage=True)
    failed = poll(client, jid)
    assert failed["counts"]["failed"] == 1 and failed["sources"][1]["status"] == "failed"
    retry = client.post(f"{JOBS}/{jid}/retry?part=items").json()
    result = poll(client, retry["id"])
    assert result["kind"] == "triage" and result["status"] == "done"
    assert db.get_paper_triage("p") and calls == ["p", "p"]


def test_restart_does_not_replay_report_after_force_run(library, runs):
    db, service, client = library
    _, ids = runs
    job = poll(client, start(client, kind="deep", paper_ids=[ids[1]], force=True))
    assert job["status"] == "done"
    job["status"] = "running"
    job["items"][0]["status"] = "running"
    service.jobs._save(job)
    fresh = type(service).__new__(type(service))
    fresh.db = db
    restored = fresh.jobs.get(job["id"])
    assert restored["items"][0]["status"] == "done"
    assert restored["status"] == "done"
    assert client.post(f"{JOBS}/{job['id']}/retry").status_code == 409
    assert len(db.list_analysis_runs(ids[1])) == 1
