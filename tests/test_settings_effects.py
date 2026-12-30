"""Settings must change the intended consumers without leaking into other scopes."""
from types import SimpleNamespace

import pytest

from src.services import llm, user_memory
from src.web.routes import memory
from tests.discovery_support import isolated_library as isolated_library


@pytest.fixture
def facts(library, monkeypatch):
    db, _, client = library
    monkeypatch.setattr(user_memory, "get_database", lambda: db)
    service = user_memory.UserMemoryService()
    monkeypatch.setattr(memory, "get_user_memory_service", lambda: service)
    client.app.include_router(memory.router)
    return db, service, client


def test_global_memory_list_clear_and_assistant_prompt_are_separately_scoped(facts):
    db, service, client = facts
    url = "/api/memory/facts"
    for payload in ({"content": "global"}, {"assistantId": "a", "content": "private-a"},
                    {"assistant_id": "b", "content": "private-b"}):
        reply = client.post(url, json=payload)
        assert reply.status_code == 200, reply.text
        assert reply.json()["fact"]["assistantId"] == payload.get("assistantId", payload.get("assistant_id"))
    assert [f["content"] for f in client.get(url).json()["facts"]] == ["global"]
    assert [f["content"] for f in client.get(url + "?assistant_id=a").json()["facts"]] == ["private-a"]
    prompt = service.get_memory_context("a")
    assert "global" in prompt and "private-a" in prompt and "private-b" not in prompt
    assert client.delete(url).json()["deleted"] == 1
    assert not db.get_memory_facts()
    assert "private-a" in service.get_memory_context("a") and "global" not in service.get_memory_context("a")
    assert client.delete(url + "?assistant_id=b").json()["deleted"] == 1
    assert not db.get_memory_facts("b") and db.get_memory_facts("a")


def test_auto_memory_update_only_edits_current_assistant_facts(facts, monkeypatch):
    import asyncio
    import json
    db, service, _ = facts
    shared = service.add_fact({"content": "shared"})
    own = service.add_fact({"content": "private", "assistantId": "a"})

    async def generate(**kwargs):
        assert "shared" not in kwargs["prompt"]
        return json.dumps({"actions": [
            {"action": "UPDATE", "existing_id": shared["id"], "content": "unwanted"},
            {"action": "UPDATE", "existing_id": own["id"], "content": "corrected"},
        ]})

    monkeypatch.setattr(llm, "get_llm_service", lambda: SimpleNamespace(generate=generate))
    stats = asyncio.run(service.update_memory("a", [{"content": "corrected"}]))
    assert stats["updated"] == 1
    assert db.get_memory_fact(shared["id"])["content"] == "shared"
    assert db.get_memory_fact(own["id"])["content"] == "corrected"


def test_clear_failure_is_reported_and_facts_remain(facts):
    db, service, client = facts
    service.add_fact({"content": "remain"})
    with db._connect() as conn:
        conn.execute("""CREATE TRIGGER deny_clear BEFORE DELETE ON memory_facts
                        BEGIN SELECT RAISE(FAIL, 'disk error'); END""")
    assert client.delete("/api/memory/facts").status_code == 500
    assert db.get_memory_facts()[0]["content"] == "remain"


@pytest.fixture
def search_config(library, monkeypatch):
    from src.services import database, tools, web_search
    from src.web.routes import web_search as routes

    db, _, client = library
    monkeypatch.setattr(database, "get_database", lambda: db)
    service = web_search.WebSearchService()
    monkeypatch.setattr(web_search, "_service", service)
    calls = []

    async def lookup(self, query, max_results, api_key=""):
        calls.append((self.id, query, max_results, api_key))
        return [web_search.SearchResult(str(i), f"https://example.org/{i}", "ok") for i in range(max_results)]

    for provider in web_search.PROVIDERS.values():
        monkeypatch.setattr(type(provider), "search", lookup)
    client.app.include_router(routes.router)
    tools.invalidate_whitelist_cache()
    yield db, client, service, calls
    tools.invalidate_whitelist_cache()


def test_search_settings_drive_both_actual_tool_and_test_button(search_config):
    import asyncio
    from src.services import tools

    db, client, service, calls = search_config
    url = "/api/web-search/config"
    cfg = {"max_results": 7, "provider": "brave", "api_keys": {"brave": "demo-secret"},
           "fetch_url_enabled": False, "domain_policy": "whitelist", "custom_whitelist": ["allowed.test"],
           "domain_blacklist": ["blocked.test"]}
    saved = client.put(url, json=cfg)
    assert saved.status_code == 200, saved.text
    assert service.get_config()["max_results"] == 7
    result = asyncio.run(tools.WebSearchTool().execute(query="actual"))
    assert result.success and len(result.data["results"]) == 7
    assert len(client.post("/api/web-search/test", json={"query": "preview"}).json()["results"]) == 7
    assert calls == [("brave", "actual", 7, "demo-secret"), ("brave", "preview", 7, "demo-secret")]
    assert len(asyncio.run(service.search("cap", 10))["results"]) == 7
    assert len(asyncio.run(service.search("small", 2))["results"]) == 2
    assert "demo-secret" not in saved.text and "demo-secret" not in client.get(url).text
    assert next(p for p in saved.json()["providers"] if p["id"] == "brave")["hasKey"]
    assert not service.is_fetch_url_enabled()
    assert "allowed.test" in tools.get_domain_whitelist()
    assert service.get_domain_blacklist() == ["blocked.test"]
    assert client.put(url, json={"max_results": 0}).status_code == 422
    assert client.put(url, json={"api_keys": {"brave": ""}}).is_success
    assert service.active_provider() == ("duckduckgo", False)
    assert asyncio.run(service.search("no key"))["fallback"] is True


def test_search_write_error_is_not_lost(search_config):
    db, client, service, _ = search_config
    url = "/api/web-search/config"
    assert client.put(url, json={"max_results": 4}).is_success
    with db._connect() as conn:
        conn.execute("""CREATE TRIGGER reject_pref BEFORE INSERT ON user_preference_profile
                        BEGIN SELECT RAISE(FAIL, 'disk full'); END""")
    rejected = client.put(url, json={"max_results": 8})
    assert rejected.status_code == 500 and "保存" in rejected.text
    assert service.get_config()["max_results"] == 4


@pytest.fixture
def provider_api(library, monkeypatch):
    from src.web.routes import llm_providers

    db, _, client = library
    client.app.include_router(llm_providers.router)
    monkeypatch.setattr(llm_providers, "get_database", lambda: db)
    for name in ("one", "two"):
        assert db.add_llm_provider(dict(id=name, type="openai", name=name, enabled=name == "one",
                                        models=[{"id": "alpha"}, {"id": "beta"}]))
    assert db.set_active_model("one", "alpha")
    return db, client, "/api/llm-providers"


@pytest.mark.parametrize("invalid", [
    {"maxOutputTokens": -1}, {"contextLength": 0.5}, {"endpointType": "typo"},
    {"capabilities": {"functionCall": "false"}},
])
def test_reject_invalid_model_overrides_before_persisting(provider_api, invalid):
    db, client, root = provider_api
    original = db.get_llm_provider("one")
    row = {**original, "models": [{"id": "alpha", **invalid}]}
    assert client.post(root + "/sync", json={"providers": [row]}).status_code == 422
    assert db.get_llm_provider("one") == original


def test_provider_inactive_or_missing_model_not_usable_and_scope_kept(provider_api):
    db, client, root = provider_api
    def activate(p, m):
        return client.put(root + "/active-model", json={"providerId": p, "modelId": m})

    assert activate("two", "alpha").status_code == 422
    assert activate("one", "absent").status_code == 422
    assert db.get_active_model()["modelId"] == "alpha"
    assert activate("one", "beta").is_success
    row = db.get_llm_provider("one")
    row["models"] = [{"id": "alpha"}]
    saved = client.post(root + "/sync", json={"providers": [row], "removedIds": []})
    assert saved.is_success and saved.json()["activeModel"] is None
    assert db.get_active_model() is None and db.get_llm_provider("two")
    assert activate("one", "alpha").is_success
    assert client.put(root + "/one", json={**row, "enabled": False}).is_success
    assert db.get_active_model() is None


def test_sync_rollback_includes_active_provider_and_deletions(provider_api):
    db, client, root = provider_api
    first, second = [db.get_llm_provider(name) for name in ("one", "two")]
    first["apiKey"] = "not-saved"
    invalid = {"providers": [first, second], "activeModel": {"providerId": "one", "modelId": "gone"}}
    assert client.post(root + "/sync", json=invalid).status_code == 422
    assert db.get_llm_provider("one")["apiKey"] != "not-saved"
    with db._connect() as conn:
        conn.execute("""CREATE TRIGGER deny_remove BEFORE DELETE ON llm_providers WHEN OLD.id='two'
                        BEGIN SELECT RAISE(FAIL, 'disk full'); END""")
    failed = client.post(root + "/sync", json={"providers": [first], "removedIds": ["two"],
                                              "activeModel": {"providerId": "one", "modelId": "beta"}})
    assert failed.status_code == 500 and "保存" in failed.text
    assert db.get_llm_provider("one")["apiKey"] != "not-saved"
    assert db.get_active_model()["modelId"] == "alpha" and db.get_llm_provider("two")
    assert client.post(root + "/sync", json={"providers": [first], "removedIds": [], "activeModel": None}).is_success
    assert db.get_active_model() is None and db.get_llm_provider("two")


def test_browser_provider_edits_drive_harness_and_no_stale_replay(provider_api):
    from src.services.analysis.harness import AnalysisConfig, AnalysisHarness
    db, client, root = provider_api
    row = db.get_llm_provider("one")
    row["apiHost"] = "https://local.invalid/v1"
    row["apiKey"] = "local-new-key"
    activation = {"providerId": "one", "modelId": "beta"}
    assert client.post(root + "/sync", json={"providers": [row], "removedIds": [], "activeModel": activation}).is_success
    h = AnalysisHarness.__new__(AnalysisHarness)
    h.db = db
    model = h._resolve_model(AnalysisConfig("paper"))
    assert (model["modelId"], model["apiHost"], model["apiKey"]) == ("beta", row["apiHost"], row["apiKey"])
    assert client.post(root + "/sync", json={"providers": [], "removedIds": ["one"]}).is_success
    assert db.get_active_model() is None and h._resolve_model(AnalysisConfig("paper")) is None
    assert db.get_llm_provider("two")
