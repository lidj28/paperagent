"""Scheduling must respect explicit source and model-spending choices."""

import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.services import paper_service, scheduler
from src.services.analysis import triage
from src.web.routes import scheduler as scheduler_api
from tests.discovery_support import isolated_library as isolated_library
from tests.profile_fixtures import seed_profile


@pytest.fixture
def schedule(library, monkeypatch):
    db, service, _ = library
    monkeypatch.setattr(paper_service, "get_paper_service", lambda: service)
    monkeypatch.setattr(scheduler, "get_database", lambda: db)
    monkeypatch.setattr(triage, "get_triage_service", lambda: triage.TriageService(db))
    return scheduler.SchedulerService()


def test_new_schedules_only_use_models_after_opt_in(schedule):
    assert not schedule.get_task("daily_crawl_analyze")["enabled"]
    assert not schedule.get_task("daily_digest")["enabled"]
    assert schedule.get_task("daily_crawl")["enabled"]


def test_default_weekly_cleanup_runs_on_sunday(schedule):
    trigger = scheduler.CronTrigger.from_crontab(schedule.get_task("cleanup")["cron"])
    occurrence = trigger.get_next_fire_time(None, datetime(2026, 1, 1, tzinfo=trigger.timezone))
    assert occurrence.weekday() == 6 and occurrence.hour == 3


@pytest.fixture
def jobs_api(schedule, monkeypatch):
    monkeypatch.setattr(scheduler, "get_scheduler", lambda: schedule)
    app = FastAPI()
    app.include_router(scheduler_api.router)
    with TestClient(app) as client:
        yield client


def offer_papers(service, count=1):
    async def search(query, max_results):
        return [SimpleNamespace(id=f"test:{query}{i}", source="test", title=f"{query} {i}")
                for i in range(count)]

    service._adapters = {"test": SimpleNamespace(search=search)}
    return service.create_subscription({"name": "selected", "keywords": ["scope"], "sources": ["test"]})


def record_screenings(monkeypatch):
    calls = []

    async def verdict(self, paper, *args, **kwargs):
        calls.append((paper["id"], kwargs.get("provider_id"), kwargs.get("model_id")))
        return triage.TriageVerdict(paper["id"], True, 0.91, "qualified")

    async def preferences(self):
        return ""

    monkeypatch.setattr(triage.TriageService, "triage_paper", verdict)
    monkeypatch.setattr(triage.TriageService, "_preference_text", preferences)
    return calls


def test_timer_profile_survives_reload_reaches_screening_and_can_be_cleared(
    library, schedule, jobs_api, monkeypatch
):
    db, service, _ = library
    sub = offer_papers(service)
    service.create_subscription({"name": "other", "keywords": ["other"], "sources": ["test"]})
    calls = record_screenings(monkeypatch)
    db.add_llm_provider({"id": "local", "name": "Local", "type": "openai", "enabled": True,
                         "models": [{"id": "small"}]})
    profile = seed_profile(db, {"model_config": {"analysis": {"provider_id": "local", "model_id": "small"}}})
    data = {"subscriptionId": sub["id"], "profileId": profile["id"], "cron": "3 4 * * *"}
    path = "/api/scheduler/tasks/daily_crawl_analyze"
    updated = jobs_api.put(path, json=data).json()["task"]
    assert updated["profile_id"] == profile["id"]
    reboot = scheduler.SchedulerService()
    assert asyncio.run(reboot.execute_task("daily_crawl_analyze"))["triaged"] == 1
    assert calls == [("test:scope0", "local", "small")]
    cleared = jobs_api.put(path, json={"subscriptionId": None, "profileId": None}).json()["task"]
    assert cleared["profile_id"] is None and cleared["subscription_id"] is None
    made = jobs_api.post("/api/scheduler/tasks", json={**data, "taskType": "crawl_and_analyze", "name": "new"})
    assert made.json()["task"]["profile_id"] == profile["id"]
    with db._connect() as conn:
        conn.execute("DELETE FROM agent_profiles WHERE id = ?", (profile["id"],))
    assert "不存在" in asyncio.run(reboot.execute_task(made.json()["task"]["id"]))["error"]
    assert len(calls) == 1
    orphan = "/api/scheduler/tasks/" + made.json()["task"]["id"]
    assert jobs_api.put(orphan, json={"enabled": False}).is_success
    assert not reboot.get_task(made.json()["task"]["id"])["enabled"]
    assert jobs_api.post(orphan + "/enable").status_code == 422
    assert jobs_api.put(orphan, json={"profileId": None, "enabled": True}).is_success


def test_switch_trigger_and_reject_ignored_task_options(schedule, jobs_api):
    root = "/api/scheduler/tasks"
    path = f"{root}/daily_crawl"
    try:
        jobs_api.post("/api/scheduler/start").raise_for_status()
        task = jobs_api.put(path, json={"intervalHours": 3}).json()["task"]
        assert task["schedule"] == "" and task["interval_hours"] == 3
        assert schedule.scheduler.get_job("daily_crawl").trigger.interval == timedelta(hours=3)
        cron = "5 8 * * *"
        task = jobs_api.put(path, json={"cron": cron}).json()["task"]
        assert task["schedule"] == cron and task["interval_hours"] is None
        for bad in ({"cron": None}, {"intervalHours": -1}, {"intervalHours": 1, "cron": cron},
                    {"profileId": "missing"}, {"subscriptionId": "gone"}, {"taskType": "unknown"}):
            assert jobs_api.put(path, json=bad).status_code == 422, bad
        assert schedule.get_task("daily_crawl")["cron"] == cron
        assert jobs_api.post(root, json={"name": "no trigger"}).status_code == 422
        for action in ("enable", "disable", "run"):
            assert jobs_api.post(f"{root}/absent/{action}").status_code == 404
    finally:
        jobs_api.post("/api/scheduler/stop")


def test_interval_keeps_its_anchor_when_app_restarts_and_resets_on_change(schedule, library):
    db, _, _ = library
    key = "daily_crawl"
    schedule.update_task(key, {"intervalHours": 3})
    anchor = datetime.now().astimezone() - timedelta(hours=1)
    assert db.update_scheduler_task(key, {"next_run_at": anchor.isoformat()})

    async def check():
        for index in range(2):
            restarted = scheduler.SchedulerService()
            restarted.start()
            try:
                expected = anchor + timedelta(hours=3)
                assert restarted.scheduler.get_job(key).next_run_time == expected
                assert datetime.fromisoformat(restarted.get_task(key)["nextRunAt"]) == expected
                restarted.update_task(key, {"name": "Edit name only", "intervalHours": 3})
                assert restarted.scheduler.get_job(key).next_run_time == expected
                if index:
                    now = datetime.now().astimezone()
                    restarted.update_task(key, {"intervalHours": 6})
                    assert restarted.scheduler.get_job(key).next_run_time >= now + timedelta(hours=6)
            finally:
                restarted.stop()
                await asyncio.sleep(0)

    asyncio.run(check())


def test_opted_in_timer_receives_only_pending_scheduled_papers_across_restart(
    schedule, library, monkeypatch
):
    db, service, _ = library
    sub = offer_papers(service, 3)
    service.create_subscription({"name": "other", "keywords": ["other"], "sources": ["test"]})
    db.add_paper({"id": "outside", "title": "Not in a scheduled collection"})
    calls = record_screenings(monkeypatch)
    task = "daily_crawl_analyze"
    schedule.update_task(task, {"enabled": True, "subscriptionId": sub["id"], "params": {"max_papers": 2}})
    assert asyncio.run(schedule.execute_task("daily_crawl"))["total_stored"] == 6
    reboot = scheduler.SchedulerService()
    def backlog():
        return next(t["pending_count"] for t in reboot.get_status()["tasks"] if t["id"] == task)

    assert backlog() == 3
    first = asyncio.run(reboot.execute_task(task))
    assert first["triaged"] == 2 and first["pending"] == 1
    assert backlog() == 1
    assert asyncio.run(reboot.execute_task(task))["triaged"] == 1
    assert backlog() == 0
    assert asyncio.run(reboot.execute_task(task))["triaged"] == 0
    assert {pid for pid, *_ in calls} == {"test:scope0", "test:scope1", "test:scope2"}
    assert len(calls) == 3


@pytest.mark.parametrize("change", ["late_opt_in", "disable", "scope", "manual", "subscriber_off"])
def test_pending_queue_does_not_expand_consent(schedule, library, monkeypatch, change):
    db, service, _ = library
    sub = offer_papers(service)
    calls = record_screenings(monkeypatch)
    task = "daily_crawl_analyze"
    if change != "late_opt_in":
        schedule.enable_task(task)
    assert asyncio.run(schedule.execute_task("daily_crawl"))["total_stored"] == 1
    if change == "disable":
        schedule.disable_task(task)
    elif change == "scope":
        schedule.update_task(task, {"subscriptionId": sub["id"]})
    elif change == "manual":
        db.update_subscription(sub["id"], {"crawl_frequency": "manual"})
    elif change == "subscriber_off":
        db.update_subscription(sub["id"], {"enabled": False})
    schedule.enable_task(task)
    assert asyncio.run(schedule.execute_task(task))["triaged"] == 0
    assert not calls


def test_timer_rate_limit_defers_only_unscreened_papers_and_reports_reason(
    schedule, library, monkeypatch, tmp_path, jobs_api
):
    from src.services import database, llm

    db, service, _ = library
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(database, "get_database", lambda: db)
    monkeypatch.setattr(llm, "_init_env", lambda: None)
    monkeypatch.setattr(triage, "get_llm_service", lambda: model)
    model = llm.LLMService()
    db.add_llm_provider({
        "id": "p", "name": "local", "type": "newapi", "enabled": True,
        "apiHost": "https://offline.invalid/v1", "apiKey": "offline",
        "models": [{"id": "test-mini", "maxOutputTokens": 400}],
    })
    assert db.set_active_model("p", "test-mini")
    offer_papers(service, count=5)
    key = "daily_crawl_analyze"
    assert schedule.enable_task(key)
    calls = []

    async def generate(self, request, **kwargs):
        body = json.loads(request.content)
        calls.append(body)
        if len(calls) == 2:
            return httpx.Response(429, headers={"Retry-After": "30"},
                                  json={"error": {"message": "private-provider-error"}})
        verdict = json.dumps({"worth_reading": True, "reason": "baseline", "confidence": 0.9})
        data = json.dumps({"choices": [{"delta": {"content": verdict}, "finish_reason": "stop"}]})
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              content=f"data: {data}\n\ndata: [DONE]\n\n".encode())

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", generate)
    first = asyncio.run(schedule.execute_task(key))
    assert len(calls) == 2
    assert "限流" in first["error"] and "30" in first["error"]
    assert first["triaged"] == 1 and first["pending"] == 4
    assert db.pending_screenings(key, 20)[1] == 4
    log = schedule.get_logs(task_id=key)[0]
    assert log["status"] == "failed" and log["result"]["pending"] == 4
    assert "private-provider-error" not in str(log)
    assert all(c["model"] == "test-mini" and c["max_tokens"] == 400 for c in calls)
    rebooted = scheduler.SchedulerService()
    second = asyncio.run(rebooted.execute_task(key))
    assert second["triaged"] == 4 and second["pending"] == 0
    assert len(calls) == 6 and db.pending_screenings(key, 20)[1] == 0
    assert len({c["messages"][-1]["content"] for c in calls}) == 5
    path = "/api/scheduler/tasks/" + key
    assert jobs_api.put(path, json={"params": {"concurrency": 5}}).status_code == 422
    assert jobs_api.put(path, json={"params": {"concurrency": 2}}).is_success


@pytest.mark.parametrize("parallel", [1, 2, 4])
def test_scheduled_screening_uses_saved_concurrency(schedule, library, jobs_api, monkeypatch, parallel):
    _, service, _ = library
    offer_papers(service, count=6)
    key = "daily_crawl_analyze"
    path = "/api/scheduler/tasks/" + key
    assert jobs_api.put(path, json={"enabled": True, "params": {"concurrency": parallel}}).is_success
    running = peak = 0

    async def verdict(self, paper, *args, **kwargs):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0)
        running -= 1
        return triage.TriageVerdict(paper["id"], True, 0.9, "eligible")

    monkeypatch.setattr(triage.TriageService, "triage_paper", verdict)
    rebooted = scheduler.SchedulerService()
    assert asyncio.run(rebooted.execute_task(key))["triaged"] == 6
    assert peak == parallel


def test_queued_timer_rechecks_enabled_state_after_waiting_for_collector(schedule):
    calls = []

    async def record(params):
        calls.append(params)
        return {}

    async def run():
        key = "daily_crawl_analyze"
        schedule._task_handlers["crawl_and_analyze"] = record
        schedule.enable_task(key)
        schedule.start()
        try:
            job = schedule.scheduler.get_job(key)
            async with schedule._collection_lock:
                queued = asyncio.create_task(job.func(*job.args, **job.kwargs))
                await asyncio.sleep(0)
                assert key in schedule._running_tasks
                assert schedule.disable_task(key)
            await queued
            assert not calls
            assert schedule.get_log_count(key) == 0
            # "Run now" remains available on a disabled timer.
            await schedule.execute_task(key)
            assert len(calls) == 1
        finally:
            schedule.stop()
            await asyncio.sleep(0)

    asyncio.run(run())


def test_abandoned_and_cancelled_runs_do_not_block_next_start(schedule, library):
    db, _, _ = library
    key = "daily_crawl"
    assert db.update_scheduler_task(key, {"last_status": "running"})
    assert db.add_scheduler_log({"id": "orphan", "task_id": key, "status": "running",
                                 "started_at": datetime.now().isoformat()})
    restarted = scheduler.SchedulerService()
    assert restarted.get_status()["status"]["tasks_running"] == 0
    assert restarted.get_task(key)["lastStatus"] == "failed"
    assert restarted.get_logs(task_id=key)[0]["status"] == "failed"
    assert scheduler.SchedulerService().get_task(key)["errorCount"] == 1

    async def run():
        started = asyncio.Event()

        async def wait(params):
            started.set()
            await asyncio.Event().wait()

        restarted._task_handlers["crawl"] = wait
        task = asyncio.create_task(restarted.execute_task(key))
        await started.wait()
        assert restarted.get_status()["status"]["tasks_running"] == 1
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert restarted.get_status()["status"]["tasks_running"] == 0
        assert restarted.get_log_count(key, "failed") == 2
        assert restarted.get_task(key)["lastStatus"] == "failed"

    asyncio.run(run())


@pytest.mark.parametrize(("frequency", "hours"), [("hourly", 1), ("twice_daily", 12)])
def test_subscription_due_at_next_trigger_minute_despite_seconds_of_drift(frequency, hours):
    now = datetime(2026, 1, 2, 13, 0, 0)
    last = now - timedelta(hours=hours) + timedelta(seconds=9)
    sub = {"last_crawl_at": last.isoformat(), "crawl_frequency": frequency}
    assert not paper_service.PaperService._is_due(sub, now - timedelta(minutes=1))
    assert paper_service.PaperService._is_due(sub, now)


def test_subscription_invalid_frequency_and_total_source_failure(library):
    _, service, client = library
    service._adapters = {}
    params = {"name": "broken", "sources": ["down"], "crawlFrequency": "fornightly"}
    assert client.post("/api/subscriptions", json=params).status_code == 422
    sub = service.create_subscription({"name": "broken", "sources": ["down"]})
    path = "/api/subscriptions/" + sub["id"]
    assert client.put(path, json={"crawlFrequency": "always"}).status_code == 422
    body = client.post(path + "/crawl").json()
    assert not body["success"] and body["result"]["errors"]
    assert not service.get_subscription(sub["id"])["last_crawl_at"]


def test_running_task_rejects_duplicate_manual_run_and_recovers(schedule):
    async def exercise():
        started = asyncio.Event()
        finish = asyncio.Event()

        async def handler(params):
            if started.is_set():
                raise AssertionError("duplicate crawl")
            started.set()
            await finish.wait()
            return {"total_stored": 2}

        schedule._task_handlers["crawl"] = handler
        task = asyncio.create_task(schedule.execute_task("daily_crawl"))
        await started.wait()
        duplicate = await schedule.execute_task("daily_crawl")
        finish.set()
        assert (await task)["total_stored"] == 2
        assert "正在运行" in duplicate["error"]
        assert schedule.get_log_count("daily_crawl") == 1
        assert schedule.get_status()["status"]["tasks_running"] == 0

    asyncio.run(exercise())


def test_schedule_exposes_bound_subscription_and_interval(schedule, library):
    _, service, _ = library
    sub = service.create_subscription({"name": "scope", "sources": ["arxiv"]})
    task = schedule.create_task({"subscriptionId": sub["id"], "intervalHours": 6, "name": "scope"})
    view = schedule._format_task_for_frontend(task)
    assert view["subscription_id"] == sub["id"]
    assert view["interval_hours"] == 6


def test_restart_retains_metadata_only_choice(schedule, library):
    db, _, _ = library
    schedule.disable_task("daily_crawl_analyze")
    schedule.enable_task("daily_crawl")
    scheduler.SchedulerService()
    assert db.get_scheduler_task("daily_crawl")["enabled"]
    assert not db.get_scheduler_task("daily_crawl_analyze")["enabled"]


def test_empty_collection_never_screens_unrelated_library_entries(library, schedule, monkeypatch):
    db, _, _ = library
    db.add_paper({"id": "outside", "title": "This paper is not part of any subscription"})

    async def verdict(self, paper, *args, **kwargs):
        return triage.TriageVerdict(paper["id"], True, 0.91, "Should never be called")

    monkeypatch.setattr(triage.TriageService, "triage_paper", verdict)
    result = asyncio.run(schedule.execute_task("daily_crawl_analyze"))
    assert result["triaged"] == 0
    assert db.get_paper_triage("outside") is None


def test_timed_collection_respects_manual_weekly_and_disabled_subscriptions(library, schedule):
    db, service, _ = library
    now = datetime.now()

    async def search(query, max_results):
        return [SimpleNamespace(id="test:" + query, source="test", title=query)]

    service._adapters = {"test": SimpleNamespace(search=search)}
    for name, freq, days in [
        ("manual", "manual", 50),
        ("disabled", "daily", 3),
        ("week", "weekly", 3),
        ("due", "weekly", 8),
        ("daily", "daily", 1),
    ]:
        sub = service.create_subscription(
            {
                "name": name,
                "keywords": [name],
                "sources": ["test"],
                "crawl_frequency": freq,
                "enabled": name != "disabled",
            }
        )
        db.update_subscription(
            sub["id"], {"last_crawl_at": (now - timedelta(days=days)).isoformat()}
        )
    result = asyncio.run(schedule.execute_task("daily_crawl"))
    assert result["total_stored"] == 2
    assert {p["title"] for p in db.get_papers()} == {"due", "daily"}
    assert asyncio.run(schedule.execute_task("daily_crawl"))["total_stored"] == 0


def test_invalid_schedule_cannot_be_saved_or_replace_previous_trigger(schedule, monkeypatch):
    monkeypatch.setattr(scheduler, "get_scheduler", lambda: schedule)
    app = FastAPI()
    app.include_router(scheduler_api.router)
    with TestClient(app) as client:
        route = "/api/scheduler/tasks/daily_crawl_analyze"
        assert (
            client.put(route, json={"cron": "16 9 * * *", "params": {"max_papers": 7}}).status_code
            == 200
        )
        assert client.put(route, json={"cron": "70 25 * * *"}).status_code == 422
        assert client.put(route, json={"params": {"max_papers": -4}}).status_code == 422
        data = client.get("/api/scheduler/status").json()
        task = next(t for t in data["tasks"] if t["id"] == "daily_crawl_analyze")
        assert task["schedule"] == "16 9 * * *" and task["params"]["max_papers"] == 7


def test_async_scheduler_executes_crawl_on_event_loop_and_logs_real_result(library, schedule):
    db, service, _ = library

    async def fetch_latest(max_results):
        return [SimpleNamespace(id="a", title="First paper", source="test")]

    service._adapters = {"test": SimpleNamespace(fetch_latest=fetch_latest)}
    service.create_subscription({"name": "one", "sources": ["test"]})

    async def run():
        schedule.disable_task("daily_crawl_analyze")
        schedule.enable_task("daily_crawl")
        schedule.start()
        try:
            schedule.scheduler.modify_job(
                "daily_crawl",
                next_run_time=datetime.now().astimezone() + timedelta(milliseconds=50),
            )
            for _ in range(60):
                await asyncio.sleep(0.03)
                if db.get_scheduler_task("daily_crawl")["lastStatus"] == "completed":
                    break
            assert db.get_paper_count() == 1
            assert db.get_scheduler_task("daily_crawl")["lastStatus"] == "completed"
        finally:
            schedule.stop()
            await asyncio.sleep(0.05)

    asyncio.run(run())


def test_failed_sources_do_not_log_success(library, schedule):
    db, service, _ = library
    service.create_subscription({"name": "broken", "sources": ["down"]})
    result = asyncio.run(schedule.execute_task("daily_crawl"))
    assert "error" in result
    assert db.get_scheduler_task("daily_crawl")["lastStatus"] == "failed"


def test_digest_visible_and_save_failure_not_reported_as_success(library, schedule, jobs_api, monkeypatch):
    from src.services import llm

    db, _, _ = library
    db.add_paper({"id": "digest-input", "title": "Useful finding"})
    db.update_paper_analysis("digest-input", {"markdown": "Verified result"}, 8, "recommended")

    async def generate(**kwargs):
        return "Local digest from " + ("analysis" if "Verified result" in kwargs["prompt"] else "nothing")

    monkeypatch.setattr(llm, "get_llm_service", lambda: SimpleNamespace(generate=generate))
    path = "/api/scheduler/tasks/daily_digest/run"
    result = jobs_api.post(path).json()["result"]
    report = jobs_api.get("/api/scheduler/digests/" + result["report_id"])
    assert report.status_code == 200
    assert "Local digest from analysis" in report.json()["content"]
    assert result["generation"] == "model"
    db.add_report({"id": "unrelated", "title": "Other report", "report_type": "other"})
    assert jobs_api.get("/api/scheduler/digests/unrelated").status_code == 404
    monkeypatch.setattr(llm, "get_llm_service", lambda: None)
    fallback = jobs_api.post(path).json()["result"]
    assert fallback["generation"] == "template" and "模板" in fallback["message"]
    with db._connect() as conn:
        conn.execute("""CREATE TRIGGER fail_report BEFORE INSERT ON reports
                        BEGIN SELECT RAISE(FAIL, 'disk full'); END""")
    failed = jobs_api.post(path).json()["result"]
    assert "保存" in failed["error"]
    assert schedule.get_task("daily_digest")["lastStatus"] == "failed"


def test_log_status_filter_matches_total(library, schedule, monkeypatch):
    db, service, _ = library
    asyncio.run(schedule.execute_task("daily_crawl"))
    service.create_subscription({"name": "down", "sources": ["down"]})
    asyncio.run(schedule.execute_task("daily_crawl"))
    monkeypatch.setattr(scheduler, "get_scheduler", lambda: schedule)
    logs = asyncio.run(scheduler_api.get_logs(status="success"))
    assert len(logs["logs"]) == logs["total"] == 1
    assert logs["logs"][0]["status"] == "completed"


def test_saved_subscription_filters_and_subscription_scope(library):
    db, service, client = library
    db.add_paper({"id": "outside", "title": "Unrelated"})

    async def search(query, max_results):
        return [
            SimpleNamespace(id="t:" + str(i), title=title, source="test", pdf_url=pdf)
            for i, (title, pdf) in enumerate(
                [
                    ("Graph survey", "https://example.org/a"),
                    ("Graph model", "https://example.org/b"),
                    ("Graph idea", ""),
                ]
            )
        ]

    service._adapters = {"test": SimpleNamespace(search=search)}
    sub = client.post(
        "/api/subscriptions",
        json={
            "name": "papers",
            "sources": ["test"],
            "keywords": ["Graph"],
            "exclude": ["survey"],
            "pdfOnly": True,
            "crawlFrequency": "manual",
        },
    ).json()["subscription"]
    assert sub["exclude"] == ["survey"] and sub["pdfOnly"]
    result = client.post(f"/api/subscriptions/{sub['id']}/crawl").json()["result"]
    assert result["papers_stored"] == 1
    matches = client.get("/api/papers", params={"subscription_id": sub["id"]}).json()
    assert matches["total"] == 1 and matches["papers"][0]["title"] == "Graph model"
    assert (
        client.put(f"/api/subscriptions/{sub['id']}", json={"pdfOnly": False}).json()[
            "subscription"
        ]["pdfOnly"]
        is False
    )
    assert (
        client.post("/api/subscriptions", json={"name": "no sources", "sources": []}).status_code
        == 422
    )
