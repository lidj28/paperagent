"""Optional substring prefilter. SQLite instr() remains the source of truth."""

import sqlite3


def _trigram_available(cursor: sqlite3.Cursor) -> bool:
    return sqlite3.sqlite_version_info >= (3, 34) and any(
        row[0] == "fts5" for row in cursor.execute("PRAGMA module_list")
    )


def prepare_search_index(cursor: sqlite3.Cursor) -> bool:
    """Keep the external-content index in sync with the paper rows, including old libraries."""
    names = {
        row[0]
        for row in cursor.execute("""
        SELECT name FROM sqlite_master
        WHERE name IN ('papers', 'paper_search', 'paper_search_ai',
                       'paper_search_ad', 'paper_search_au')
    """)
    }
    if "papers" not in names:
        return False
    available = _trigram_available(cursor)
    triggers = {"paper_search_ai", "paper_search_ad", "paper_search_au"}
    if available and triggers <= names and "paper_search" in names:
        return True
    if not available and triggers.isdisjoint(names):
        return False

    if not cursor.connection.in_transaction:
        cursor.execute("BEGIN IMMEDIATE")
    if not available:
        # A library may move to an older SQLite build. Keep normal writes usable;
        # missing triggers tell a capable build to rebuild before its next search.
        for trigger in triggers:
            cursor.execute(f"DROP TRIGGER IF EXISTS {trigger}")
        return False

    cursor.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS paper_search USING fts5(
            title, authors, abstract, content='papers', tokenize='trigram',
            detail='none', columnsize=0
        )
    """)
    cursor.execute("INSERT INTO paper_search(paper_search) VALUES('rebuild')")
    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS paper_search_ai AFTER INSERT ON papers BEGIN
            INSERT INTO paper_search(rowid,title,authors,abstract)
            VALUES (new.rowid,new.title,new.authors,new.abstract);
        END
    """)
    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS paper_search_ad AFTER DELETE ON papers BEGIN
            INSERT INTO paper_search(paper_search,rowid,title,authors,abstract)
            VALUES ('delete',old.rowid,old.title,old.authors,old.abstract);
        END
    """)
    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS paper_search_au
        AFTER UPDATE OF title,authors,abstract,rowid ON papers BEGIN
            INSERT INTO paper_search(paper_search,rowid,title,authors,abstract)
            VALUES ('delete',old.rowid,old.title,old.authors,old.abstract);
            INSERT INTO paper_search(rowid,title,authors,abstract)
            VALUES (new.rowid,new.title,new.authors,new.abstract);
        END
    """)
    return True


def selective_match(conn: sqlite3.Connection, term: str) -> str | None:
    """Narrow sparse matches only. The final instr() still checks the full literal."""
    if len(term) < 3 or "\x00" in term:
        return None
    # With detail=none, MATCH cannot accept phrases longer than three characters.
    starts = (i * (len(term) - 3) // 7 for i in range(8))
    parts = dict.fromkeys(term[i : i + 3] for i in starts)
    match = " AND ".join('"' + part.replace('"', '""') + '"' for part in parts)
    # For common words, sorting thousands of hits is slower than stopping at
    # LIMIT in index order. Probe just the posting list, without fetching papers.
    common = conn.execute(
        """
        SELECT 1 FROM paper_search WHERE paper_search MATCH ?
        LIMIT 1 OFFSET (SELECT count(*) / 5 FROM papers)
    """,
        (match,),
    ).fetchone()
    return None if common else match
