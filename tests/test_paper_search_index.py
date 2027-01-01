"""Regression checks for substring search across SQLite builds and upgrades."""

import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from src.services.database import SCHEMA_VERSION, DatabaseService
from tests.discovery_support import isolated_library as isolated_library
from tests.test_mixed_reads import record_connections


def literal_reference(db, term):
    with db._connect() as conn:
        return [
            r[0]
            for r in conn.execute(
                """
            SELECT id FROM papers WHERE instr(lower(title), ?) OR instr(lower(authors), ?)
            OR instr(lower(abstract), ?) ORDER BY created_at DESC, id
        """,
                [term.lower().strip()] * 3,
            )
        ]


def check_search(db, term):
    expected = literal_reference(db, term)
    assert [row["id"] for row in db.get_papers(search=term, limit=100)] == expected
    assert db.get_paper_count(search=term) == len(expected)


def require_trigram():
    with closing(sqlite3.connect(":memory:")) as conn:
        try:
            conn.execute("CREATE VIRTUAL TABLE tri USING fts5(x, tokenize='trigram')")
        except sqlite3.OperationalError:
            pytest.skip("SQLite trigram tokenizer unavailable")


def test_existing_library_can_narrow_literal_matches_without_a_full_scan(tmp_path, monkeypatch):
    require_trigram()
    path = tmp_path / "prior.db"
    with closing(sqlite3.connect(path)) as c, c:
        c.execute("""CREATE TABLE papers(
            id TEXT PRIMARY KEY, title TEXT, authors TEXT, abstract TEXT,
            created_at TEXT, citation_count INTEGER
        )""")
        c.executemany(
            "INSERT INTO papers VALUES(?, ?, '[]', ?, 'now', 0)",
            [
                (str(i), f"paper {i}", "Target_key%30" if i == 42 else f"Topic_{i}")
                for i in range(300)
            ],
        )
        c.execute("PRAGMA user_version=20")
    db = DatabaseService(path)
    _, statements = record_connections(monkeypatch, db)
    assert db.get_paper_count(search="TARGET_key%30") == 1
    sql = next(q for _, q in statements if "SELECT COUNT(*) FROM papers" in q)
    with db._connect() as conn:
        plan = [row[-1] for row in conn.execute("EXPLAIN QUERY PLAN " + sql)]
        assert not any("SCAN papers" in line for line in plan), plan
        assert any("VIRTUAL TABLE INDEX" in line for line in plan), plan
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    check_search(DatabaseService(path), "target_key%30")


def test_literal_search_keeps_exact_filter_and_unicode_semantics(library):
    db, _, client = library
    abstracts = [
        '100%_ok, exact "words". MIXED case. naÏve résumé. symbols []* / \u2014',
        "100xxok, exact+words. miXEd case. 中文检索和多语言。",
        "mixED. OR NOT NEAR. 100%-ok. X:Y foo* & bar! 🐈‍⬛abc",
        'abcefg def, "a"b"c" ***    ** a%z',
        'aaa "',
        't"est',
        "t''est",
        "100%_ok",
        "x\\yz",
        "中文学习",
        "👁️‍🗨️🙌✨",
    ]
    for i, abstract in enumerate(abstracts):
        assert db.add_paper(
            {
                "id": str(i),
                "title": f"Paper {i}",
                "authors": ["赵医生", "José"],
                "abstract": abstract,
                "created_at": f"2026-01-{i + 1:02d}",
            }
        )
    for keyword in (
        "100%_ok",
        'exact "words"',
        " mixed CASE ",
        "中文",
        "中文检索",
        "赵医生",
        "josé",
        "Résumé",
        "OR NOT NEAR",
        "X:Y",
        "* &",
        "abcefg",
        "abcdefg",
        "abc",
        "zzz",
        'a"b"c',
        't"est',
        "t''est",
        "***",
        "x\\yz",
        "ZZ",
        "1",
        '"',
        "_",
        "🐈‍⬛abc",
        "👁️‍🗨️🙌✨",
        "before\x00after",
        "z" * 3000,
    ):
        check_search(db, keyword)
    response = client.get("/api/papers", params={"search": "100%_ok", "offset": 3, "limit": 2})
    assert response.status_code == 200
    assert response.json()["total"] == 2 and response.json()["papers"] == []


def test_search_follows_committed_writes_replacements_deletes_and_rollbacks(library):
    db, _, _ = library
    for term in ("firstwork", "secondwork", "thirdwork"):
        assert db.add_paper(
            {"id": "p", "title": term, "authors": ["tenletters"], "abstract": "oldbody"}
        )
        check_search(db, "firstwork")
        check_search(db, term)
    with db._connect() as conn:
        conn.execute(
            "UPDATE papers SET title='newtitle',abstract='newbody',authors=? WHERE id='p'",
            (json.dumps(["newname"]),),
        )
    for term in ("newname", "newtitle", "newbody", "tenletters", "oldbody", "thirdwork"):
        check_search(db, term)
    with db._connect() as conn:
        conn.execute("UPDATE papers SET title='uncommitted'")
        conn.rollback()
    check_search(db, "uncommitted")
    check_search(db, "newtitle")
    with db._connect() as conn:
        conn.execute("DELETE FROM papers")
    assert db.add_paper({"id": "q", "title": "laterwork", "abstract": "otherbody"})
    check_search(db, "laterwork")
    check_search(db, "newbody")
    with db._connect() as conn:
        conn.execute("VACUUM")
    check_search(db, "otherbody")
    if db._has_search_index:
        with db._connect() as conn:
            conn.execute(
                "INSERT INTO paper_search(paper_search, rank) VALUES('integrity-check', 1)"
            )


def test_nonselective_match_keeps_the_existing_date_order(library, monkeypatch):
    db, _, _ = library
    with db._connect() as conn:
        conn.executemany(
            "INSERT INTO papers(id,title,created_at) VALUES(?,?,?)",
            [(f"p{i:03}", f"ordinary term with unique {i}", f"{i:03}") for i in range(300)],
        )
    _, statements = record_connections(monkeypatch, db)
    rows = db.get_papers(
        limit=3,
        offset=10,
        search="ordinary term",
        include_status=True,
        columns="papers.id,created_at",
    )
    assert [row["id"] for row in rows] == ["p289", "p288", "p287"]
    assert db.get_paper_count(search="ordinary term") == 300
    page = next(q for _, q in statements if "FROM papers" in q and "ORDER BY" in q)
    with db._connect() as conn:
        plan = [r[-1] for r in conn.execute("EXPLAIN QUERY PLAN " + page)]
        assert not any("TEMP B-TREE" in line for line in plan), plan
        assert any("idx_papers_newest" in line for line in plan), plan


def test_open_across_fts_availability_changes(tmp_path, monkeypatch):
    require_trigram()
    path = tmp_path / "portable.db"
    assert DatabaseService(path).add_paper({"id": "a", "title": "previous"})
    with monkeypatch.context() as patch:
        patch.setattr("src.services.paper_search._trigram_available", lambda _: False)
        fallback = DatabaseService(path)
        assert fallback.add_paper({"id": "b", "title": "written without trigram"})
        check_search(fallback, "previous")
        check_search(fallback, "without")
    restored = DatabaseService(path)
    check_search(restored, "without")
    assert restored.get_paper_count(search="without") == 1


@pytest.mark.parametrize(("variable_limit", "expected"), [(999, 3), (5000, 1)])
def test_index_maintenance_batches_independent_discoveries(
    library, monkeypatch, variable_limit, expected
):
    db, service, _ = library
    papers = [
        SimpleNamespace(id=f"id-{i}", title=f"Grouped discoveries study {i}", abstract=f"p{i:04d}")
        for i in range(125)
    ]
    connect = sqlite3.connect

    def limited_connect(*args, **kwargs):
        conn = connect(*args, **kwargs)
        conn.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, variable_limit)
        if conn.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER) < variable_limit:
            conn.close()
            pytest.skip("SQLite build caps bound variables below the requested test limit")
        return conn

    monkeypatch.setattr(sqlite3, "connect", limited_connect)
    _, statements = record_connections(monkeypatch, db)
    assert service._store_papers(papers) == (125, 0, [p.id for p in papers])
    # A single INSERT is traced repeatedly by SQLite when a trigger fires.
    inserts = {s for _, s in statements if s.strip().startswith("INSERT INTO papers ")}
    assert len(inserts) == expected
    for term in ("p0000", "p0049", "p0050", "p0124"):
        assert db.get_paper_count(search=term) == 1


def test_batch_flushes_before_duplicates_and_rolls_back_with_links(library):
    db, service, _ = library
    assert db.add_subscription({"id": "sub", "name": "Research"})
    group = [
        SimpleNamespace(id="a", title="A long title for early-release work"),
        SimpleNamespace(
            id="a", title="Ignore this rename", pdf_url="https://arxiv.org/pdf/2401.12345"
        ),
        SimpleNamespace(id="b", title="Another result", source_id="2401.12345v2"),
        SimpleNamespace(id="c", title="A long title for early release work"),
        SimpleNamespace(
            id="d", title="A long title for early release work", source_id="2401.44444"
        ),
        SimpleNamespace(id="e", title="Completely different research"),
        SimpleNamespace(id="f", title="Completely-different research", pdf_url="link"),
    ]
    assert service._store_papers(group, "sub") == (3, 4, ["a", "d", "e"])
    assert db.get_paper("a")["pdf_url"] == "https://arxiv.org/pdf/2401.12345"
    assert db.get_paper("e")["pdf_url"] == "link"
    assert db.get_paper_count(search="Ignore this") == 0
    assert db.get_paper_count(search="early") == 2
    with db._connect() as c:
        assert c.execute("SELECT paper_id FROM subscription_papers ORDER BY 1").fetchall() == [
            ("a",),
            ("d",),
            ("e",),
        ]
    bad = [SimpleNamespace(id=str(i), title=f"Rolled back discovery {i}") for i in range(55)]
    with pytest.raises(sqlite3.IntegrityError):
        service._store_papers(bad, "missing")
    assert db.get_paper_count(search="Rolled back") == 0
    assert db.get_paper_count() == 3
    if db._has_search_index:
        with db._connect() as c:
            c.execute("INSERT INTO paper_search(paper_search,rank) VALUES('integrity-check',1)")
