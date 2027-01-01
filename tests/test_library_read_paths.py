"""Read-path regression guards for v1.0.0 upgrades, pagination and subscription APIs."""

import asyncio
from contextlib import contextmanager

import pytest

from src.services.database import DatabaseService, SCHEMA_VERSION
from src.services.paper_service import PaperService
from src.web.routes import subscriptions


def trace_sql(db, monkeypatch):
    queries = []
    connect = db._connect

    @contextmanager
    def traced():
        with connect() as conn:
            conn.set_trace_callback(queries.append)
            yield conn

    monkeypatch.setattr(db, "_connect", traced)
    return queries


@pytest.mark.parametrize("upgrade", [False, True], ids=["new-install", "upgrade-from-v19"])
def test_paging_keeps_ties_stable_without_sorting_the_whole_library(tmp_path, monkeypatch, upgrade):
    db = DatabaseService(tmp_path / "papers.db")
    with db._connect() as conn:
        conn.executemany(
            "INSERT INTO papers(id, title, created_at) VALUES(?, ?, ?)",
            [(f"p{i:03}", f"unique {i}", f"2026-11-{i // 30 + 1:02}") for i in reversed(range(90))],
        )
        if upgrade:
            conn.execute("DROP INDEX IF EXISTS idx_papers_newest")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_papers_created_at ON papers(created_at DESC)")
            conn.execute("PRAGMA user_version=19")
    if upgrade:
        db = DatabaseService(db.db_path)

    queries = trace_sql(db, monkeypatch)
    ids = [
        paper["id"]
        for offset in range(0, 90, 20)
        for paper in db.get_papers(limit=20, offset=offset, sort="newest",
                                   columns="papers.id, title, created_at", include_status=True)
    ]
    assert ids == [f"p{i:03}" for start in (60, 30, 0) for i in range(start, start + 30)]
    actual_sql = next(sql for sql in queries if "ORDER BY" in sql)
    with db._connect() as conn:
        plan = [row[-1] for row in conn.execute("EXPLAIN QUERY PLAN " + actual_sql)]
        assert not any("TEMP B-TREE" in line for line in plan), plan
        assert any("idx_papers_newest" in line for line in plan), plan
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_subscription_list_gets_all_link_counts_in_one_query(tmp_path, monkeypatch):
    db = DatabaseService(tmp_path / "subscriptions.db")
    for i, name in enumerate(["A", "B", "C"]):
        assert db.add_subscription({
            "id": name, "name": name, "enabled": name != "B", "created_at": f"2026-01-0{i + 1}",
        })
    with db._connect() as conn:
        conn.executemany("INSERT INTO papers(id,title,created_at) VALUES(?,?,'now')",
                         [("p1", "first"), ("p2", "second")])
        conn.executemany(
            "INSERT INTO subscription_papers(subscription_id,paper_id,crawled_at) VALUES(?,?,'now')",
            [("A", "p1"), ("A", "p2"), ("B", "p2")],
        )
        conn.execute("UPDATE subscriptions SET total_papers_found=80 WHERE id='A'")
    service = PaperService.__new__(PaperService)
    service.db = db
    monkeypatch.setattr(subscriptions, "get_paper_service", lambda: service)
    monkeypatch.setattr(subscriptions, "get_database", lambda: db)
    sql = trace_sql(db, monkeypatch)
    rows = asyncio.run(subscriptions.list_subscriptions())["subscriptions"]
    assert [(r["id"], r["paperCount"]) for r in rows] == [("C", 0), ("B", 1), ("A", 2)]
    assert rows[-1]["totalPapersFound"] == 80
    assert len([q for q in sql if q.lstrip().upper().startswith("SELECT")]) == 1, sql
    assert [s["id"] for s in db.get_subscriptions(enabled_only=True)] == ["C", "A"]
