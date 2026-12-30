"""Follow profile settings through the live API, scheduler, harness and report history."""

import asyncio
import json
from types import SimpleNamespace

import fitz
import httpx
import pytest

from src.services import agent_profile, database, knowledge_base, tools
from src.services.analysis import harness, intervention
from src.services.analysis.state import AnalysisRunState
from src.web.routes import agent_profiles, analysis
from tests.discovery_support import isolated_library as isolated_library
from tests.profile_fixtures import seed_profile
from tests.test_discovery_jobs import JOBS, poll, start


@pytest.fixture
def profiles(library, monkeypatch):
    db, _, client = library
    for module in (database, analysis, intervention, harness):
        monkeypatch.setattr(module, "get_database", lambda: db)
    monkeypatch.setattr(agent_profile, "_service", agent_profile.AgentProfileService(db))
    monkeypatch.setattr(intervention, "_runs", {})
    client.app.include_router(agent_profiles.router)
    client.app.include_router(analysis.router)
    for pid in ("one", "two", "three"):
        db.add_paper({"id": pid, "title": f"Example {pid}"})
    db.add_llm_provider({"id": "local", "type": "openai", "name": "test", "enabled": True,
                         "models": [{"id": "small"}, {"id": "large"}]})
    db.set_active_model("local", "small")
    calls = []

    async def generate(config, control_ref, **kwargs):
        calls.append(config)
        state = AnalysisRunState(config.paper_id, run_id=config.run_id)
        control_ref["state"] = state
        state.report = {"markdown": f"Read in {config.budget} rounds", "recommendation": "ok"}
        yield {"type": "report", **state.report}

    monkeypatch.setattr(intervention, "get_harness", lambda: SimpleNamespace(run=generate))
    return db, client, calls


def test_harness_offers_only_selected_tools(profiles, monkeypatch):
    from src.services import sandbox, skill_tool, web_search

    monkeypatch.setattr(harness, "get_llm_service", lambda: None)
    monkeypatch.setattr(sandbox, "sandbox_runtime_info", lambda: {"available": True})
    monkeypatch.setattr(skill_tool, "build_catalog_text", lambda names=None: "Local skill")
    monkeypatch.setattr(web_search, "get_web_search_service", lambda: SimpleNamespace(
        is_fetch_url_enabled=lambda: True, active_provider=lambda: ("offline", True),
    ))
    monkeypatch.setattr(knowledge_base, "get_knowledge_base_service",
                        lambda: SimpleNamespace(get_knowledge_base=lambda _: {"name": "Chosen"}))
    engine = harness.AnalysisHarness()
    selections = []

    async def mcp(mode, servers):
        selections.append((mode, servers))
        return [{"name": "mcp__chosen__read"}], None

    monkeypatch.setattr(engine, "_get_mcp_tools", mcp)

    def offered(**kwargs):
        config = harness.AnalysisConfig(paper_id="one", **kwargs)
        offered_tools, _, _ = asyncio.run(engine._build_tools(config))
        return {tool["name"] for tool in offered_tools}

    base = set(harness.PAPER_TOOL_NAMES)
    off = dict(skills=False, web_search=False, history_search=False)
    assert offered(**off, code_exec=False) == base
    assert offered(**off, code_exec=True) == base | {"execute_code"}
    assert not selections
    all_tools = offered(knowledge_base_ids=["kb"], mcp_mode="manual", mcp_servers=["chosen"])
    assert selections == [("manual", ["chosen"])]
    assert all_tools == base | set(harness.HISTORY_TOOL_NAMES) | set(harness.LOOKUP_TOOL_NAMES) | {
        "execute_code", "run_skill_script", "load_skill", "read_skill_file",
        "web_search", "fetch_url", "knowledge_search", "mcp__chosen__read",
    }


def test_profile_defaults_actually_start_single_and_batch_runs(profiles):
    db, client, calls = profiles
    profile = seed_profile(db, {
        "name": "实验组", "complexity_level": "deep",
        "model_config": {"analysis": {"provider_id": "local", "model_id": "large"}},
        "knowledge_base_ids": ["kb-1"], "mcp_server_ids": ["chosen"],
        "pipeline_params": {"history_search": True, "history_top_k": 13,
                            "web_search": False, "skills": False, "code_exec": False,
                            "reasoning_effort": "high", "self_refute": False},
    })
    pid = profile["id"]
    single = client.post("/api/analysis/runs", json={"paper_id": "one", "profile_id": pid, "budget": 17})
    assert single.is_success, single.text
    job = poll(client, start(client, kind="deep", paper_ids=["two"], profile_id=pid))
    assert job["status"] == "done"
    assert [c.budget for c in calls] == [17, 60]
    assert job["options"]["budget"] == 60
    for c in calls:
        assert c.model_id == "large" and c.provider_id == "local"
        assert not c.web_search and not c.code_exec and not c.skills and not c.self_refute
        assert c.history_search and c.history_top_k == 13
        assert c.reasoning_effort == "high"
        assert c.knowledge_base_ids == ["kb-1"]
        assert c.mcp_servers == ["chosen"] and c.mcp_mode == "manual"
        row = db.get_analysis_run(c.run_id)
        assert row["profile_id"] == pid and row["budget"] == c.budget
        assert row["config"]["mcp_servers"] == ["chosen"]
        assert row["config"]["history_top_k"] == 13
        assert row["config"]["reasoning_effort"] == "high"
    override = start(client, kind="deep", paper_ids=["three"], profile_id=pid, budget=7)
    assert poll(client, override)["status"] == "done"
    assert calls[-1].budget == 7


def test_profile_drives_streamed_tool_rounds_and_saved_report(profiles, tmp_path, monkeypatch):
    """Only the model transport is simulated. All four analysis rounds use real tools."""
    from src.services import llm
    from src.services.analysis import grounding
    from src.services.mcp import manager

    db, client, _ = profiles
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(grounding, "get_database", lambda: db)
    monkeypatch.setattr(manager, "get_mcp_manager", lambda: SimpleNamespace())
    monkeypatch.setattr(llm, "_init_env", lambda: None)
    monkeypatch.setattr(harness, "get_llm_service", llm.LLMService)
    engine = harness.AnalysisHarness()
    monkeypatch.setattr(intervention, "get_harness", lambda: engine)
    assert db.add_llm_provider({
        "id": "fixture", "type": "openai", "name": "offline", "enabled": True,
        "apiHost": "https://api.openai.com/v1", "apiKey": "fixture",
        "models": [{"id": "gpt-5-fixture", "contextLength": 65536, "maxOutputTokens": 512,
                    "capabilities": {"functionCall": True, "reasoning": True}}],
    })
    profile = seed_profile(db, {
        "name": "全程验收",
        "model_config": {"analysis": {"provider_id": "fixture", "model_id": "gpt-5-fixture"}},
        "pipeline_params": {"budget": 4, "history_search": True, "history_top_k": 1,
                            "web_search": False, "skills": False, "code_exec": False,
                            "reasoning_effort": "high", "self_refute": False},
    })
    pid = "test:graph"
    assert db.add_paper({"id": pid, "title": "Graph pooling method"})
    for n in range(3):
        identity = f"baseline-{n}"
        db.add_paper({"id": identity, "title": f"Graph pooling method {n}"})
        db.update_paper_analysis(identity, {"markdown": f"Previous ablation {n} [p.3]"}, 8, "strong")
    path = tmp_path / "graph.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_textbox(fitz.Rect(25, 25, 480, 640),
            "Table 1: baseline 71.0%, model 74.0%. " + "Evaluation of graph pooling. " * 20)
        doc.save(path)
    assert db.update_paper_pdf(pid, str(path), "")

    rounds = [
        [("update_todos", {"todos": [{"id": "t1", "text": "复算差值"}]})],
        [("read_pages", {"paper_id": pid, "start": 1}),
         ("search_analyzed_papers", {"query": "Graph pooling", "top_k": 10})],
        [("record_finding", {"claim": "提升 3 个百分点", "anchors": ["[p.1]"], "kind": "recompute",
                             "detail": "表 1 两行相减，74.0 - 71.0 = 3.0 个百分点。", "todo_id": "t1"}),
         ("update_todos", {"todos": [{"id": "t1", "text": "复算差值", "status": "done"}]})],
        [("write_report", {"markdown": "指标相差 3 个百分点 [p.1]",
                           "scores": {"rigor": {"score": 8, "evidence": []}},
                           "recommendation": "对比依据见表 1"})],
    ]
    requests = []

    async def streamed_model(self, request, **kwargs):
        index = len(requests)
        requests.append(json.loads(request.content))
        if index == 3:
            finding = next(m["content"] for m in requests[-1]["messages"] if m.get("tool_call_id") == "call_2_0")
            evidence_id = json.loads(finding)["data"]["finding_id"]
            rounds[3][0][1]["scores"]["rigor"]["evidence"].append(evidence_id)
        calls = [{"index": n, "id": f"call_{index}_{n}", "type": "function",
                  "function": {"name": name, "arguments": json.dumps(args)}}
                 for n, (name, args) in enumerate(rounds[index])]
        choice = {"delta": {"tool_calls": calls}, "finish_reason": "tool_calls"}
        event = json.dumps({"choices": [choice]})
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              content=f"data: {event}\n\ndata: [DONE]\n\n".encode())

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", streamed_model)
    job = poll(client, start(client, kind="deep", paper_ids=[pid], profile_id=profile["id"]))
    assert job["status"] == "done", job["items"]
    assert len(requests) == 4
    for body in requests:
        assert body["model"] == "gpt-5-fixture" and body["max_tokens"] == 512
        assert body["reasoning_effort"] == "high"
        names = {tool["function"]["name"] for tool in body["tools"]}
        assert names == set(harness.PAPER_TOOL_NAMES) | set(harness.HISTORY_TOOL_NAMES)
    assert json.dumps(requests[0]["messages"]).count("Previous ablation") == 1
    evidence = {m["tool_call_id"]: m["content"] for m in requests[2]["messages"] if m["role"] == "tool"}
    assert "71.0%" in evidence["call_1_0"] and "74.0%" in evidence["call_1_0"]
    matches = json.loads(evidence["call_1_1"])["data"]["results"]
    assert len(matches) == 1 and matches[0]["paper_id"].startswith("baseline-")
    assert evidence["call_1_1"].count("Previous ablation") == 1
    run = db.get_analysis_run(job["items"][0]["run_id"])
    assert run["profile_id"] == profile["id"]
    assert run["report"]["markdown"] == "指标相差 3 个百分点 [p.1]"
    assert run["report"]["scores"]["rigor"]["evidence"] == rounds[3][0][1]["scores"]["rigor"]["evidence"]
    assert db.get_paper(pid)["score"] == 8


def test_missing_and_invalid_profiles_never_trigger_default_run(profiles):
    db, client, calls = profiles
    for params in ({"budget": 201}, {"budget": 0}, {"web_search": "false"}, {"history_top_k": 21},
                   {"reasoning_effort": "random"}, {"mcp_mode": "unknown"}):
        invalid = seed_profile(db, {"pipeline_params": params})
        pid = invalid["id"]
        assert client.get(f"/api/agent-profiles/{pid}/analysis-defaults").status_code == 422
        response = client.post("/api/analysis/runs", json={"paper_id": "one", "profile_id": pid})
        assert response.status_code == 422, params
    assert client.get("/api/agent-profiles/missing/analysis-defaults").status_code == 404
    assert client.post("/api/analysis/runs", json={"paper_id": "one", "profile_id": "missing"}).status_code == 404
    assert client.post("/api/analysis/runs", json={"paper_id": "one", "budget": 0}).status_code == 422
    assert client.post(JOBS, json={"kind": "deep", "paper_ids": ["two"], "profile_id": "gone"}).status_code == 404
    assert not calls


def test_legacy_and_cleared_models_still_resolve_without_the_editor(profiles):
    db, client, calls = profiles
    legacy = {"read": {"provider_id": "local", "model_id": "large"}}
    p = seed_profile(db, {"name": "old", "model_config": legacy})
    cleared = seed_profile(db, {"model_config": {**legacy, "analysis": {}}})
    path = "/api/agent-profiles/{}/analysis-defaults"
    assert client.get(path.format(p["id"])).json()["defaults"]["model_id"] == "large"
    assert "model_id" not in client.get(path.format(cleared["id"])).json()["defaults"]
    db.update_llm_provider("local", {"enabled": False})
    for endpoint, payload in (("/api/analysis/runs", {"paper_id": "one"}),
                              (JOBS, {"kind": "triage", "paper_ids": ["two"]})):
        response = client.post(endpoint, json={**payload, "profile_id": p["id"]})
        assert response.status_code in {409, 422}, response.text
    assert not calls


def test_history_limits_apply_to_comparison_and_local_similarity(profiles, monkeypatch):
    from src.services.analysis.state import reset_state, use_state

    db, _, _ = profiles
    monkeypatch.setattr(knowledge_base, "get_knowledge_base_service",
                        lambda: SimpleNamespace(list_knowledge_bases=lambda: []))
    for pid, title in [("match", "Graph pooling"), ("partial", "Graph sampling"),
                       ("current", "Graph pooling")]:
        db.add_paper({"id": pid, "title": title})
        db.update_paper_analysis(pid, {"markdown": "Baseline results [p.1]"}, 7, "strong")
    lookup = tools.SearchAnalyzedPapersTool()
    token = use_state(AnalysisRunState("current", history_top_k=3))
    try:
        strict = asyncio.run(lookup.execute(query="graph pooling", threshold=1.0))
        assert [r["paper_id"] for r in strict.data["results"]] == ["match"]
        relaxed = asyncio.run(lookup.execute(query="graph pooling", threshold=0.1))
        assert [r["paper_id"] for r in relaxed.data["results"]] == ["match", "partial"]
    finally:
        reset_state(token)
    token = use_state(AnalysisRunState("current", history_top_k=1))
    try:
        compare = tools.ComparePapersTool()
        result = asyncio.run(compare.execute(paper_ids=["current", "match", "partial"]))
        assert [p["paper_id"] for p in result.data["papers"]] == ["match"]
        assert result.data["truncated"] is True
    finally:
        reset_state(token)


def test_local_history_read_and_compare_work_without_vector_index(profiles, monkeypatch):
    db, _, _ = profiles
    monkeypatch.setattr(knowledge_base, "get_knowledge_base_service",
                        lambda: SimpleNamespace(list_knowledge_bases=lambda: []))
    for num in range(15):
        pid = f"history-{num}"
        db.add_paper({"id": pid, "title": f"Graph pooling method {num}"})
        db.update_paper_analysis(pid, {"markdown": f"Checked ablation {num} [p.3]"}, 8, "strong")
    db.update_paper_analysis("three", {"markdown": "An unrelated tropical fruit"}, 9, "strong")
    lookup = tools.SearchAnalyzedPapersTool()
    result = asyncio.run(lookup.execute(query="graph pooling", top_k=12))
    assert result.success and len(result.data["results"]) == 12
    assert all(item["paper_id"].startswith("history-") for item in result.data["results"])
    comparison = asyncio.run(tools.ComparePapersTool().execute(paper_ids=["history-2", "history-9", "one"]))
    assert [item["paper_id"] for item in comparison.data["papers"]] == ["history-2", "history-9"]
    assert "ablation 9" in comparison.data["papers"][1]["content"]
    assert comparison.data["missing"] == ["one"]
    h = harness.AnalysisHarness.__new__(harness.AnalysisHarness)
    h.db = db
    cfg = harness.AnalysisConfig(paper_id="history-0", history_top_k=3)
    context = asyncio.run(h._history_context(db.get_paper("history-0"), cfg))
    assert context.count("Checked ablation") == 3
    assert "ablation 0 " not in context
    cfg.history_search = False
    assert "ablation" not in asyncio.run(h._history_context(db.get_paper("history-0"), cfg))
