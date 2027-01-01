"""Batch discovery writes should scale without changing which paper wins a conflict."""

import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from tests.discovery_support import isolated_library as isolated_library
from tests.test_mixed_reads import record_connections


def discovery(i):
    return SimpleNamespace(
        id=f"paper-{i}",
        title=f"Discovery on graph retrieval {i}",
        source_id=f"2401.{i:05d}v2",
        abstract=f"unique-abstract-{i:05d}",
    )


def test_replaying_a_subscription_does_not_dirty_the_library(library, monkeypatch):
    db, service, _ = library
    assert db.add_subscription({"id": "sub", "name": "Research"})
    papers = [discovery(i) for i in range(100)]
    assert service._store_papers(papers, "sub") == (100, 0, [p.id for p in papers])
    with closing(sqlite3.connect(db.db_path)) as observer:
        version = observer.execute("PRAGMA data_version").fetchone()
        _, queries = record_connections(monkeypatch, db)
        assert service._store_papers(papers, "sub") == (0, 100, [])
        assert observer.execute("PRAGMA data_version").fetchone() == version
        assert not any("UPDATE papers" in sql for _, sql in queries)
        assert observer.execute("SELECT count(*) FROM subscription_papers").fetchone() == (100,)


def test_only_missing_metadata_is_filled_across_aliases(library):
    db, service, _ = library
    original = SimpleNamespace(id="saved", title="Original title with no preprint")
    assert service._store_papers([original]) == (1, 0, ["saved"])
    assert db.add_subscription({"id": "sub", "name": "Research"})
    incoming = [
        SimpleNamespace(id="alias", title=original.title, source_id="2401.12345v1"),
        SimpleNamespace(id="second", title="Other", source_id="2401.12345v2", pdf_url="first"),
        SimpleNamespace(id="saved", title="Other", pdf_url="second", source_id="2401.54321"),
        SimpleNamespace(id="distinct", title=original.title, source_id="2401.54321v3"),
    ]
    assert service._store_papers(incoming, "sub") == (1, 3, ["distinct"])
    with db._connect() as conn:
        assert conn.execute(
            "SELECT id, pdf_url, arxiv_key FROM papers ORDER BY rowid"
        ).fetchall() == [("saved", "first", "2401.12345"), ("distinct", "", "2401.54321")]
        assert conn.execute(
            "SELECT paper_id FROM subscription_papers ORDER BY rowid"
        ).fetchall() == [("saved",), ("distinct",)]


@pytest.mark.parametrize("replay", [False, True])
def test_lookup_cost_is_per_batch_for_unambiguous_papers(library, monkeypatch, replay):
    db, service, _ = library
    papers = [discovery(i) for i in range(100)]
    if replay:
        service._store_papers(papers)
    _, queries = record_connections(monkeypatch, db)
    result = service._store_papers(papers)
    expected = (0, 100, []) if replay else (100, 0, [p.id for p in papers])
    assert result == expected
    lookups = [sql for _, sql in queries if "FROM papers" in sql and "SELECT" in sql]
    # The default SQLite build can check 100 IDs, arXiv keys and titles in three probes.
    assert 1 <= len(lookups) <= 3


@pytest.mark.parametrize("via", ["id", "arxiv", "title"])
def test_unambiguous_aliases_do_not_split_index_writes(library, monkeypatch, via):
    db, service, _ = library
    papers = []
    for i in range(40):
        first = discovery(i)
        other = SimpleNamespace(id=f"other-{i}", title="Short", pdf_url=f"link-{i}")
        if via == "id":
            other.id = first.id
        elif via == "arxiv":
            other.source_id = first.source_id[:-1] + "3"
        else:
            other.title = first.title.replace(" ", "-")
        papers.extend((first, other))
    _, queries = record_connections(monkeypatch, db)
    assert service._store_papers(papers) == (40, 40, [p.id for p in papers[::2]])
    inserts = {q for _, q in queries if q.strip().startswith("INSERT INTO papers ")}
    assert len(inserts) == 1
    assert not any("UPDATE papers" in q for _, q in queries)
    with db._connect() as conn:
        assert conn.execute("SELECT id, pdf_url FROM papers ORDER BY rowid").fetchall() == [
            (f"paper-{i}", f"link-{i}") for i in range(40)
        ]


def test_competing_keys_fall_back_to_the_earliest_analyzed_match(library):
    db, service, _ = library
    common = "Concurrent embeddings for multilingual datasets"
    assert db.add_paper({"id": "saved", "title": common, "created_at": "2020"})
    with db._connect() as c:
        c.execute("UPDATE papers SET is_analyzed = 1, analysis = '{}' WHERE id = 'saved'")
    incoming = [
        SimpleNamespace(id="new", title="Independent discovery", source_id="2401.11111"),
        SimpleNamespace(id="saved", title="Ignored", source_id="2401.11111v2"),
        SimpleNamespace(id="alias", title="Skip", source_id="2401.11111v3", pdf_url="old-link"),
        SimpleNamespace(id="another", title=common, source_id="2401.22222"),
        SimpleNamespace(id="also", title=common, pdf_url="must not overwrite"),
    ]
    assert service._store_papers(incoming) == (2, 3, ["new", "another"])
    with db._connect() as c:
        assert c.execute("SELECT id, pdf_url, arxiv_key FROM papers ORDER BY rowid").fetchall() == [
            ("saved", "old-link", "2401.11111"),
            ("new", "", "2401.11111"),
            ("another", "", "2401.22222"),
        ]


def test_large_independent_imports_keep_one_fts_insert_when_supported(library, monkeypatch):
    db, service, _ = library
    connect = sqlite3.connect
    calls = []

    class TrackingConnection(sqlite3.Connection):
        def execute(self, sql, *args):
            if sql.lstrip().startswith("INSERT INTO papers "):
                calls.append(len(args[0]))
            return super().execute(sql, *args)

    def tracking(*args, **kwargs):
        return connect(*args, **kwargs, factory=TrackingConnection)

    with closing(connect(db.db_path)) as conn:
        if conn.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER) < 19000:
            pytest.skip("SQLite variable limit below 1,000 paper rows")
    monkeypatch.setattr(sqlite3, "connect", tracking)
    rows = [discovery(i) for i in range(1000)]
    assert service._store_papers(rows) == (1000, 0, [p.id for p in rows])
    assert len(calls) == 1
    for i in [0, 249, 250, 998, 999]:
        assert db.get_paper_count(search=rows[i].abstract) == 1


def test_enriching_pdf_links_does_not_rewrite_the_arxiv_index(library):
    db, service, _ = library
    paper = discovery(37)
    service._store_papers([paper])
    with db._connect() as conn:
        conn.execute("""
            CREATE TRIGGER check_key_write BEFORE UPDATE OF arxiv_key ON papers
            WHEN OLD.arxiv_key IS NEW.arxiv_key BEGIN
                SELECT RAISE(ABORT, 'no change to arxiv key');
            END
        """)
    paper.pdf_url = "https://example.org/paper.pdf"
    assert service._store_papers([paper]) == (0, 1, [])
    assert db.get_paper(paper.id)["pdf_url"] == paper.pdf_url


def test_late_link_failure_rolls_back_enrichment_and_every_batch(library):
    db, service, _ = library
    saved = discovery(0)
    service._store_papers([saved])
    saved.pdf_url = "https://example.org/new.pdf"
    incoming = [saved, *(discovery(i) for i in range(1, 1004))]
    with pytest.raises(sqlite3.IntegrityError):
        service._store_papers(incoming, "missing")
    assert db.get_paper_count() == 1
    assert not db.get_paper(saved.id)["pdf_url"]
    assert db.get_paper_count(search="unique-abstract-01003") == 0
    if db._has_search_index:
        with db._connect() as conn:
            conn.execute("INSERT INTO paper_search(paper_search,rank) VALUES('integrity-check',1)")


def test_unfiltered_collection_skips_abstract_normalization():
    from src.services.discovery import CollectionPlan

    class Candidate:
        id = "arxiv-test"
        title = "A study"
        categories = ["cs.AI"]
        published_date = "2026-01-20"
        reads = 0

        @property
        def abstract(self):
            self.reads += 1
            return "Graph    learning with real data"

    paper = Candidate()
    assert CollectionPlan(arxiv_categories=["cs.AI"]).accepts(paper, "arxiv")
    assert not CollectionPlan(pdf_only=True).accepts(paper, "arxiv")
    assert not CollectionPlan(published_from="2026-01-21").accepts(paper, "arxiv")
    assert paper.reads == 0
    assert CollectionPlan(keywords=["graph learning"]).accepts(paper, "arxiv")
    assert not CollectionPlan(exclude=["REAL DATA"]).accepts(paper, "arxiv")
    assert paper.reads == 2


def test_collection_reads_live_source_preferences_off_the_event_loop(library, monkeypatch):
    import asyncio
    import threading
    from unittest.mock import AsyncMock

    from src.services.discovery import CollectionPlan, collect_source

    db, service, _ = library
    source = SimpleNamespace(fetch_latest=AsyncMock(return_value=[]))
    service._adapters = {"test": source}
    owner = threading.get_ident()
    opened, queries = record_connections(monkeypatch, db)

    async def collect_twice():
        plan = CollectionPlan(sources=["test"])
        assert not (await collect_source(service, "test", plan))["error"]
        with db._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO general_settings (id,payload) VALUES (1,?)",
                ('{"sources":{"test":false}}',),
            )
        assert (await collect_source(service, "test", plan))["error"]

    try:
        asyncio.run(collect_twice())
    finally:
        db.close_readers()
    source.fetch_latest.assert_awaited_once()
    checks = [thread for thread, sql in queries if "SELECT payload FROM general_settings" in sql]
    assert len(checks) == 2
    assert owner not in checks
    assert opened.count(owner) == 1  # Only the simulated settings edit opened a writer.
