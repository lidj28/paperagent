"""The new schema must neither seed retired analysis stages nor mutate archived data."""

import sqlite3

from src.services import paper_service
from src.services.database import DatabaseService


def test_paper_service_never_reconciles_or_deletes_legacy_config(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as conn:
        for table in ARCHIVE_TABLES:
            conn.execute(f"CREATE TABLE {table} (stage_key TEXT, system_prompt TEXT)")
            conn.execute(f"INSERT INTO {table} VALUES ('custom_test', 'keep me')")
    monkeypatch.setattr(paper_service.PaperService, "_init_adapters", lambda self: None)
    for _ in range(2):
        db = DatabaseService(path)
        assert db.get_analysis_stage_logs("unavailable") == []
        monkeypatch.setattr(paper_service, "get_database", lambda: db)
        paper_service.PaperService()
        with sqlite3.connect(path) as conn:
            for table in ARCHIVE_TABLES:
                assert conn.execute(f"SELECT * FROM {table}").fetchall() == [("custom_test", "keep me")]


ARCHIVE_TABLES = {
    "analysis_pipeline_config",
    "analysis_stage_logs",
    "pipeline_runs",
    "pipeline_stage_traces",
    "element_summaries",
    "paper_evaluations",
}


def test_fresh_database_uses_only_active_analysis_tables(tmp_path):
    db = DatabaseService(tmp_path / "fresh.db")
    with db._connect() as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert not ARCHIVE_TABLES.intersection(tables)
    assert {"agent_profiles", "analysis_runs", "analysis_events", "analysis_findings"} <= tables
    assert db.get_analysis_stage_logs("absent") == []


def test_legacy_stage_logs_are_readable_in_order_without_recreating_pipeline(tmp_path):
    path = tmp_path / "archived.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE analysis_stage_logs (paper_id TEXT, created_at TEXT, content TEXT)")
        conn.executemany(
            "INSERT INTO analysis_stage_logs VALUES (?, ?, ?)",
            [("p", "2024-02", "last"), ("q", "2024-01", "unrelated"), ("p", "2024-01", "first")],
        )
    db = DatabaseService(path)
    assert [row["content"] for row in db.get_analysis_stage_logs("p")] == ["first", "last"]
