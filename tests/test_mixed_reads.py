"""Mixed library reads must keep the event loop free and use a consistent snapshot."""

import asyncio
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime

import httpx
import pytest
from starlette.responses import JSONResponse

from src.services import database, paper_service, scheduler
from src.services.database import SCHEMA_VERSION, DatabaseService
from src.web.routes import scheduler as scheduler_api
from src.web.routes import subscriptions
from tests.discovery_support import isolated_library as isolated_library
from tests.discovery_support import seed


def record_connections(monkeypatch, db, trace=None):
    """Observe actual SQL, including work done by a worker thread."""
    opened = []
    executed = []
    connect = sqlite3.connect

    def observe(*args, **kwargs):
        conn = connect(*args, **kwargs)
        if str(args[0]) == str(db.db_path):
            opened.append(threading.get_ident())

            def watch(sql):
                executed.append((threading.get_ident(), sql))
                if trace:
                    trace(sql)

            conn.set_trace_callback(watch)
        return conn

    monkeypatch.setattr(sqlite3, "connect", observe)
    return opened, executed


@pytest.mark.parametrize("operation", ["detail", "state", "tasks"])
def test_sql_does_not_run_on_the_event_loop(library, monkeypatch, operation):
    db, _, _ = library
    seed(db)
    paper_id = "arxiv:2501.10002v1"
    monkeypatch.setattr(scheduler, "get_database", lambda: db)
    jobs = scheduler.SchedulerService()
    monkeypatch.setattr(scheduler, "get_scheduler", lambda: jobs)
    _, sql = record_connections(monkeypatch, db)
    owner = threading.get_ident()
    if operation == "detail":
        detail = asyncio.run(subscriptions.get_paper(paper_id))
        assert detail["triage"]["worth_reading"] and "full_text" not in detail
    elif operation == "state":
        assert (
            asyncio.run(subscriptions.api_get_user_state(paper_id))["reading_status"]
            == "read-later"
        )
    else:
        assert asyncio.run(scheduler_api.list_tasks())["tasks"]
    assert any(query.startswith("SELECT") for _, query in sql)
    assert all(thread != owner for thread, _ in sql)


@pytest.mark.parametrize("url", ["/api/papers?limit=3", "/api/paper/arxiv:2501.10002v1"])
def test_library_response_uses_one_snapshot(library, monkeypatch, url):
    db, _, client = library
    seed(db)
    opened, sql = record_connections(monkeypatch, db)
    response = client.get(url)
    assert response.status_code == 200
    assert any("paper_triage" in query for _, query in sql)
    assert len(opened) == 1


def test_page_count_and_triage_are_from_the_same_snapshot(library, monkeypatch):
    db, _, client = library
    seed(db)
    committed = []
    original = sqlite3.connect

    def between_queries(sql):
        if committed or not sql.lstrip().upper().startswith("SELECT"):
            return
        if "COUNT(*) FROM papers" not in sql:
            return
        committed.append(True)
        with closing(original(db.db_path)) as conn, conn:
            conn.execute(
                "INSERT INTO papers (id,title,created_at) VALUES ('new','new','2030-01-01')"
            )
            conn.execute("DELETE FROM paper_triage")
        committed.append(True)

    record_connections(monkeypatch, db, between_queries)
    before = client.get("/api/papers?limit=20").json()
    assert committed == [True, True]
    assert len(before["papers"]) == before["total"] == 6
    assert sum(p["triage"] is not None for p in before["papers"]) == 4
    after = client.get("/api/papers?limit=20").json()
    assert after["total"] == 7 and after["papers"][0]["id"] == "new"
    assert all(p["triage"] is None for p in after["papers"])


@pytest.mark.parametrize("upgrade", [False, True])
def test_citation_index_preserves_coalesced_order_and_ties(tmp_path, monkeypatch, upgrade):
    db = DatabaseService(tmp_path / "citations.db")
    with db._connect() as conn:
        conn.executemany(
            "INSERT INTO papers(id,title,citation_count,created_at) VALUES(?,?,?,?)",
            [
                (key, key, count, date)
                for key, count, date in [
                    ("a", None, "3"),
                    ("b", 0, "2"),
                    ("c", 1, "4"),
                    ("e", 1, "4"),
                    ("d", 1, "4"),
                    ("f", 2, "1"),
                ]
            ],
        )
        if upgrade:
            conn.execute("DROP INDEX IF EXISTS idx_papers_citations")
            conn.execute("PRAGMA user_version=20")
    if upgrade:
        db = DatabaseService(db.db_path)
    _, queries = record_connections(monkeypatch, db)
    rows = [
        r["id"]
        for i in (0, 2, 4)
        for r in db.get_papers(
            sort="citations",
            offset=i,
            limit=2,
            columns="papers.id, citation_count",
            include_status=True,
        )
    ]
    assert rows == ["f", "c", "d", "e", "a", "b"]
    sql = next(q for _, q in queries if "ORDER BY" in q)
    with db._connect() as conn:
        plan = [r[-1] for r in conn.execute("EXPLAIN QUERY PLAN " + sql)]
        assert not any("TEMP B-TREE" in step for step in plan), plan
        assert any("idx_papers_citations" in step for step in plan), plan
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


def test_stats_coalesce_concurrent_scans_and_refresh_after_external_commit(library, monkeypatch):
    db, _, _ = library
    seed(db)
    _, statements = record_connections(monkeypatch, db)
    with ThreadPoolExecutor(max_workers=8) as pool:
        snapshots = list(pool.map(lambda _: db.get_stats(), range(24)))
    assert all(stats == snapshots[0] for stats in snapshots)
    snapshots[0]["sources"]["arxiv"] = -1
    snapshots[0]["trending_topics"][0]["name"] = "overwritten"
    assert db.get_stats()["sources"]["arxiv"] == 5
    assert db.get_stats()["trending_topics"] == [{"name": "cs.AI", "count": 6}]

    def scans():
        return sum(
            "FROM papers" in statement and "topics" in statement for _, statement in statements
        )

    assert scans() == 1
    with closing(sqlite3.connect(db.db_path)) as other, other:
        other.execute(
            "UPDATE papers SET topics='[\"one\",\"two\",\"two\"]',source='new' WHERE source='arxiv'"
        )
        other.execute("UPDATE paper_user_state SET is_favorited=1")
        other.execute("DELETE FROM paper_triage")
    latest = db.get_stats()
    assert latest["sources"] == {"new": 5, "openreview": 1}
    assert latest["trending_topics"] == [
        {"name": "two", "count": 10},
        {"name": "one", "count": 5},
        {"name": "cs.AI", "count": 1},
    ]
    assert latest["read_later"] == 0
    assert latest["triage_pending"] == 5
    assert latest["worth_pending"] == 0
    assert scans() == 2


def test_stats_roll_over_at_midnight_and_preserve_first_seen_ties(library, monkeypatch):
    db, _, _ = library

    class Clock(datetime):
        day_number = 3

        @classmethod
        def now(cls):
            return cls(2026, 9, cls.day_number, 22)

    monkeypatch.setattr(database, "datetime", Clock)
    with db._connect() as conn:
        conn.executemany(
            "INSERT INTO papers(id,title,created_at,topics) VALUES(?,?,?,?)",
            [
                ("x", "X", "2026-09-03", '["z","a"]'),
                ("y", "Y", "2026-09-04", '["a","z"]'),
                ("z", "Z", "2026-09-04T06:00:00", "[]"),
            ],
        )
    assert db.get_stats()["today_papers"] == 1
    Clock.day_number = 4
    stats = db.get_stats()
    assert stats["today_papers"] == 2
    assert stats["trending_topics"] == [{"name": "z", "count": 2}, {"name": "a", "count": 2}]


def test_burst_reuses_readers_without_pinning_a_wal_snapshot(library, monkeypatch):
    db, _, client = library
    seed(db)
    opened, _ = record_connections(monkeypatch, db)

    def fetch(_):
        response = client.get("/api/papers?limit=4&sort=citations")
        assert response.status_code == 200
        return response.json()["total"]

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert list(pool.map(fetch, range(32))) == [6] * 32
    assert 1 <= len(opened) <= 4
    with closing(sqlite3.connect(db.db_path)) as c:
        c.execute("INSERT INTO papers(id,title,created_at) VALUES('another','more','now')")
        c.commit()
        assert c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
    assert fetch(0) == 7
    db.close_readers()
    before = len(opened)
    assert fetch(0) == 7
    assert len(opened) == before + 1
    db.close_readers()


def test_list_serializes_the_finished_page_off_the_event_loop(library, monkeypatch):
    db, _, client = library
    seed(db)
    rendered = []
    original = JSONResponse.render

    def record_render(self, value):
        if isinstance(value, dict) and "papers" in value:
            rendered.append(threading.get_ident())
        return original(self, value)

    monkeypatch.setattr(JSONResponse, "render", record_render)
    owner = threading.get_ident()

    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=client.app), base_url="http://test"
        ) as c:
            response = await c.get("/api/papers", params={"limit": 6, "sort": "newest"})
            assert response.headers["content-type"] == "application/json"
            page = response.json()
            assert page["sort"] == "newest" and page["total"] == len(page["papers"]) == 6
            assert all(
                "analysis" not in item and "full_text" not in item for item in page["papers"]
            )
            assert page["papers"][0]["dimension_scores"] == {"rigor": 8}

    asyncio.run(request())
    assert len(rendered) == 1 and rendered[0] != owner


def test_stats_waiters_share_a_snapshot_started_after_they_arrive(library, monkeypatch):
    """Interleave a real WAL commit with an aggregate requested by six readers."""
    db, _, _ = library
    seed(db)
    original_connect = sqlite3.connect
    writes = []

    def write_during_scan(sql):
        if "SELECT topics" in sql and not writes:
            with closing(original_connect(db.db_path)) as conn, conn:
                conn.execute("UPDATE papers SET source=?", (f"revision-{len(writes)}",))
            writes.append(sql)

    real_lock = db._stats_lock
    ready = threading.Barrier(6, timeout=10)

    class Simultaneous:
        def __enter__(self):
            ready.wait()
            real_lock.acquire()

        def __exit__(self, *_):
            real_lock.release()

    with monkeypatch.context() as patch:
        record_connections(patch, db, write_during_scan)
        patch.setattr(db, "_stats_lock", Simultaneous())
        with ThreadPoolExecutor(max_workers=6) as pool:
            batch = list(pool.map(lambda _: db.get_stats(), range(6)))
    assert len(writes) == 1
    assert all(record["sources"] == {"arxiv": 5, "openreview": 1} for record in batch)
    assert db.get_stats()["sources"] == {"revision-0": 6}


def test_first_concurrent_reads_construct_only_one_database(tmp_path, monkeypatch):
    settings = database.get_settings().model_copy(update={"data_dir": tmp_path})
    path = tmp_path / "paperagent.db"
    existing = DatabaseService(path)
    with existing._connect() as conn:
        conn.execute("PRAGMA user_version=20")
    monkeypatch.setattr(database, "get_settings", lambda: settings)
    monkeypatch.setattr(database, "_database", None)
    ready = threading.Barrier(6, timeout=10)

    def start(_):
        ready.wait()
        return database.get_database()

    with ThreadPoolExecutor(max_workers=6) as pool:
        instances = list(pool.map(start, range(6)))
    assert all(db is instances[0] for db in instances)
    assert instances[0].db_path == path


def test_cold_library_constructs_only_one_paper_service(tmp_path, monkeypatch):
    settings = database.get_settings().model_copy(update={"data_dir": tmp_path})
    monkeypatch.setattr(database, "get_settings", lambda: settings)
    monkeypatch.setattr(database, "_database", None)
    monkeypatch.setattr(paper_service, "_paper_service", None)
    ready = threading.Barrier(6, timeout=10)

    def load_service(_):
        ready.wait()
        return paper_service.get_paper_service()

    with ThreadPoolExecutor(max_workers=6) as pool:
        services = list(pool.map(load_service, range(6)))
    assert all(s is services[0] for s in services)


async def test_reader_transactions_are_read_only_and_recover_from_exceptions(library):
    db, _, _ = library
    seed(db)

    def bad_write():
        with db._read() as conn:
            conn.execute("DELETE FROM papers")

    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        await db.readers.run(bad_write)
    assert await db.readers.run(db.get_paper_count) == 6
    db.close_readers()
    assert db.get_paper_count() == 6


async def test_cancelled_read_does_not_block_feedback_or_keep_a_snapshot(library):
    db, _, client = library
    seed(db)
    started, release = threading.Event(), threading.Event()

    def blocked():
        assert db.get_paper_count() == 6
        started.set()
        assert release.wait(timeout=8)

    task = asyncio.create_task(db.readers.run(blocked))
    try:
        assert await asyncio.to_thread(started.wait, 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=client.app), base_url="http://test"
        ) as c:
            path = "/api/paper/arxiv:2501.10000v1/user-state"
            assert (await c.patch(path, json={"notes": "allowed"})).is_success
            assert (await c.get(path)).json()["notes"] == "allowed"
    finally:
        release.set()
        await asyncio.to_thread(db.close_readers)
    with db._connect() as conn:
        assert conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0


@pytest.mark.parametrize("sort", ["date", "citations"])
def test_deep_library_pages_only_resolve_visible_reading_states(library, sort):
    db, _, _ = library
    with db._connect() as conn:
        conn.executemany(
            "INSERT INTO papers(id,title,created_at,citation_count) VALUES(?,?,?,?)",
            [(f"p{i}", f"paper {i}", f"{i:04}", i) for i in range(1000)],
        )
        conn.executemany(
            "INSERT INTO paper_user_state(paper_id,is_favorited,reading_status,updated_at) "
            "VALUES (?,?,?,?)",
            [(f"p{i}", int(i == 97), "read", "today") for i in range(0, 1000) if i % 2],
        )

    def page(include_status):
        steps = 0

        def count_steps():
            nonlocal steps
            steps += 1

        conn = db.readers.current
        conn.set_progress_handler(count_steps, 1)
        try:
            rows = db.get_papers(
                limit=4, offset=900, sort=sort, columns=database.PAPER_LIST_COLUMNS,
                include_status=include_status,
            )
            return rows, steps
        finally:
            conn.set_progress_handler(None, 0)

    async def fetch():
        return await db.readers.run(page, False), await db.readers.run(page, True)

    try:
        (plain, bare_steps), (cards, card_steps) = asyncio.run(fetch())
    finally:
        db.close_readers()
    assert [r["id"] for r in plain] == [r["id"] for r in cards] == ["p99", "p98", "p97", "p96"]
    assert [r["reading_status"] for r in cards] == ["read", "unread", "favorite", "unread"]
    # Even one extra SQLite VM instruction per skipped row would exceed this budget.
    assert card_steps - bare_steps < 900
    assert db.get_papers(
        columns=database.PAPER_LIST_COLUMNS, include_status=True, reading_status="favorite"
    )[0]["id"] == "p97"


@pytest.mark.parametrize("order", ["newest", "citations"])
def test_selective_search_checks_each_candidate_once_for_page_and_total(library, monkeypatch, order):
    db, _, client = library
    if not db._has_search_index:
        pytest.skip("SQLite trigram index unavailable")
    with db._connect() as conn:
        conn.executemany(
            "INSERT INTO papers(id,title,abstract,created_at,citation_count) VALUES(?,?,?,?,?)",
            [
                (f"q{i}", f"record {i}", "abcdef" if i < 4 else "", f"{i:03d}", 90 - i)
                for i in range(100)
            ],
        )
        # Matches every indexed trigram, but not the full literal.
        conn.execute("UPDATE papers SET abstract='abc bcd cde def' WHERE id='q4'")
        conn.executemany(
            "INSERT INTO paper_user_state(paper_id,reading_status,updated_at) VALUES(?,'read','today')",
            [(f"q{i}",) for i in (0, 1, 3, 4)],
        )
    _, statements = record_connections(monkeypatch, db)
    url = f"/api/papers?search=AbCdEf&reading_status=read&sort={order}&limit=1"
    result = client.get(url + "&offset=1").json()
    assert result["total"] == 3
    assert [row["id"] for row in result["papers"]] == ["q1"]
    assert result["papers"][0]["reading_status"] == "read"
    assert any("paper_search MATCH" in sql for _, sql in statements)
    checks = sum(sql.count("instr(lower(title)") for _, sql in statements if not sql.startswith("--"))
    assert checks == 1
    assert client.get(url + "&offset=20").json()["total"] == 3
    first = client.get(url).json()
    assert [p["id"] for p in first["papers"]] == ["q3" if order == "newest" else "q0"]
    db._has_search_index = False
    assert client.get(url + "&offset=1").json() == result
