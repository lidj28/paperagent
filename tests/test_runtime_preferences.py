"""Legacy library values needed by the remaining runtime features."""

import asyncio
import json
import sys
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.services import database, paper_service, scheduler
from src.services.database import DatabaseService
from src.services.discovery import CollectionPlan, collect_source
from src.web.routes import analysis, subscriptions
from src.web.routes import scheduler as scheduler_routes
from tests.discovery_support import seed


def test_missing_desktop_notifier_does_not_claim_delivery(monkeypatch):
    from src.services import notification

    monkeypatch.setattr(notification.NotificationService, "_init_notifier", lambda self: None)
    desktop = notification.NotificationService()
    assert not desktop.notify("PaperAgent", "offline")


def test_desktop_notifier_sends_a_task_without_obsolete_links(monkeypatch):
    from src.services import notification

    toast = Mock()
    monkeypatch.setattr(notification, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setitem(sys.modules, "winotify", SimpleNamespace(Notification=toast))
    desktop = notification.NotificationService()
    assert desktop.notify("PaperAgent", "done")
    assert toast.call_args.kwargs["msg"] == "done"
    toast.return_value.show.assert_called_once()
    toast.return_value.add_actions.assert_not_called()


@pytest.fixture
def env(tmp_path, monkeypatch):
    db = DatabaseService(tmp_path / "test.db")
    seed(db)
    for module in (database, scheduler, paper_service, analysis, subscriptions):
        monkeypatch.setattr(module, "get_database", lambda: db)
    jobs = scheduler.SchedulerService()
    monkeypatch.setattr(scheduler, "get_scheduler", lambda: jobs)
    papers = paper_service.PaperService()
    monkeypatch.setattr(paper_service, "get_paper_service", lambda: papers)
    monkeypatch.setattr(subscriptions, "get_paper_service", lambda: papers)
    app = FastAPI()
    for router in (
        scheduler_routes.router,
        subscriptions.papers_router,
        analysis.router,
    ):
        app.include_router(router)
    with TestClient(app) as client:
        yield client, db, jobs, papers
        if jobs.is_running:
            client.post("/api/scheduler/stop")


def seed_legacy_preferences(db, **preferences):
    with db._connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO general_settings (id, payload) VALUES (1, ?)",
            (json.dumps(preferences),),
        )


def test_scheduler_controls_change_only_enabled_and_survive_reopen(env):
    client, db, jobs, _ = env
    prefs = {
        "sources": {"arxiv": False},
        "analysis_depth": "deep",
        "auto_analyze": True,
        "api_key": "private-test",
        "notifications": {"desktop": False, "webhook": "https://example.invalid/key"},
        "scheduler": {"enabled": True, "legacy": "preserved"},
    }
    seed_legacy_preferences(db, **prefs)
    jobs.update_task("daily_crawl", {"cron": "0 6 * * 2"})
    for action in ("stop", "start", "stop"):
        enabled = action == "start"
        response = client.post(f"/api/scheduler/{action}")
        assert response.is_success, response.text
        assert jobs.is_running is enabled
        assert client.get("/api/scheduler/status").json()["status"]["running"] is enabled
        assert scheduler.SchedulerService().autostart is enabled
        reopened = DatabaseService(db.db_path)
        prefs["scheduler"]["enabled"] = enabled
        assert reopened.general_settings() == prefs
        assert reopened.get_scheduler_task("daily_crawl")["cron"] == "0 6 * * 2"
    history = client.get("/api/analysis/papers/arxiv:2501.10000v1/runs")
    assert history.json()["default_budget"] == 60
    assert "private-test" not in history.text and "example.invalid" not in history.text


def test_disabled_sources_and_unavailable_adapters_stay_disabled(env):
    client, db, _, papers = env
    papers._adapters = {
        "arxiv": SimpleNamespace(is_available=True),
        "acl_anthology": SimpleNamespace(is_available=False),
    }
    for enabled in (False, True):
        seed_legacy_preferences(db, sources={"arxiv": enabled, "acl_anthology": True})
        sources = client.get("/api/sources").json()["sources"]
        assert {s["name"]: s["isAvailable"] for s in sources} == {"arxiv": enabled, "acl_anthology": False}


def test_source_disabled_before_adapter_and_analysis_depth_precedence(env, monkeypatch):
    client, db, _, papers = env
    source = SimpleNamespace(is_available=True, discover=AsyncMock(return_value=[]))
    papers._adapters = {"arxiv": source}
    seed_legacy_preferences(db, sources={"arxiv": False}, auto_analyze=True, analysis_depth="quick")
    history = client.get("/api/analysis/papers/arxiv:2501.10000v1/runs")
    assert history.json()["default_budget"] == 12
    info = client.get("/api/sources").json()
    assert not info["sources"][0]["isAvailable"] and "arxiv" not in info["defaultSources"]
    assert info["autoTriage"]
    result = asyncio.run(collect_source(papers, "arxiv", CollectionPlan()))
    assert result["error"] and not source.discover.called
    calls = []

    def start(config):
        calls.append(config.budget)
        return SimpleNamespace(run_id="audit", status=lambda: {"event_count": 0})

    monkeypatch.setattr(analysis, "start_run", start)
    for options in [{}, {"budget": 23}]:
        response = client.post(
            "/api/analysis/runs", json=dict(paper_id="arxiv:2501.10000v1", **options)
        )
        assert response.is_success, response.text
    assert calls == [12, 23]


def test_default_key_reaches_sdk_and_never_overrides_a_provider(env, monkeypatch):
    import anthropic

    from src.services import llm

    _, db, _, _ = env
    monkeypatch.setattr(llm, "_init_env", lambda: None)
    monkeypatch.setattr(llm, "get_llm_audit_service", Mock())
    monkeypatch.setattr(llm, "get_provider_manager", Mock())
    sdk = Mock()
    sdk.return_value.messages.create.return_value.content = [SimpleNamespace(text="ok")]
    monkeypatch.setattr(anthropic, "Anthropic", sdk)
    model = llm.LLMService()
    model.use_cli = False
    seed_legacy_preferences(db, api_key="offline", llm_model="claude-test")
    assert asyncio.run(model.generate("test", system_prompt="offline")) == "ok"
    assert sdk.call_args.kwargs == {"api_key": "offline", "base_url": "https://api.anthropic.com"}
    assert sdk.return_value.messages.create.call_args.kwargs["model"] == "claude-test"
    monkeypatch.setattr(
        db, "get_llm_provider", lambda _: dict(enabled=True, type="openai", apiKey="explicit")
    )
    assert model._resolve_provider_config("test", "other")["api_key"] == "explicit"
    seed_legacy_preferences(db)
    assert not (model._resolve_provider_config() or {}).get("api_key")


def test_scheduled_task_uses_only_enabled_channels(env, monkeypatch):
    import smtplib

    import httpx

    from src.services import notification

    _, db, jobs, _ = env
    db.settings = db.settings.model_copy(deep=True)
    db.settings.output.email = dict(
        smtp_server="mail.invalid",
        smtp_port=587,
        username="me@example.invalid",
        password="private-password",
        recipients=["team@example.invalid"],
    )
    desktop = Mock()
    monkeypatch.setattr(notification, "get_notification_service", lambda: desktop)
    mail = Mock()
    smtp = Mock(return_value=nullcontext(mail))
    monkeypatch.setattr(smtplib, "SMTP", smtp)
    calls = []

    async def capture(_, request):
        calls.append((str(request.url), request.content))
        return httpx.Response(503, request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", capture)
    jobs._task_handlers["crawl"] = AsyncMock(return_value={"count": 3})
    for enabled in (False, True, False):
        seed_legacy_preferences(
            db,
            notifications={"desktop": enabled, "email": enabled,
                           "webhook": "https://hook.invalid/key" if enabled else ""},
        )
        assert asyncio.run(jobs.execute_task("daily_crawl")) == {"count": 3}
    desktop.notify.assert_called_once()
    mail.starttls.assert_called_once()
    mail.login.assert_called_once_with("me@example.invalid", "private-password")
    mail.send_message.assert_called_once()
    assert mail.send_message.call_args.args[0]["To"] == "team@example.invalid"
    assert len(calls) == 1 and calls[0][0] == "https://hook.invalid/key"
    assert b"private-password" not in calls[0][1]
    assert jobs.get_task("daily_crawl")["lastStatus"] == "completed"


async def test_real_app_restart_respects_stop_and_preserves_custom_job(env, monkeypatch):
    from src.services.mcp import manager
    from src.web.app import _startup_tasks, shutdown_scheduler, startup_background_init

    monkeypatch.setattr(manager, "initialize_mcp_manager", AsyncMock())
    client, db, jobs, _ = env
    jobs.update_task("daily_crawl", {"cron": "15 5 * * 1"})
    jobs.update_task("daily_digest", {"cron": "14 20 * * *", "enabled": False})
    for enabled in (False, True):
        response = client.post("/api/scheduler/start" if enabled else "/api/scheduler/stop")
        assert response.is_success
        # OS shutdown stops this instance without changing the saved startup preference.
        if jobs.is_running:
            client.portal.call(shutdown_scheduler)
        reopened = DatabaseService(db.db_path)
        monkeypatch.setattr(scheduler, "get_database", lambda: reopened)
        restarted = scheduler.SchedulerService()
        monkeypatch.setattr(scheduler, "get_scheduler", lambda: restarted)
        await startup_background_init()
        await asyncio.gather(*list(_startup_tasks))
        try:
            assert restarted.is_running is enabled
            assert bool(restarted.scheduler.get_job("daily_crawl")) is enabled
            assert restarted.get_task("daily_crawl")["cron"] == "15 5 * * 1"
            assert restarted.get_task("daily_digest")["cron"] == "14 20 * * *"
            assert restarted.scheduler.get_job("daily_digest") is None
        finally:
            await shutdown_scheduler()
            await asyncio.sleep(0)
            monkeypatch.setattr(scheduler, "get_scheduler", lambda: jobs)
        assert restarted.autostart is enabled
