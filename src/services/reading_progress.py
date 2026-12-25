"""Local reader bookmarks. Reaching the last page never implies completion."""

import sqlite3
import uuid
from datetime import datetime


def status_without_favorite(db, state):
    status = state.get("reading_status")
    if status and status != "favorite":
        return status
    # The old favorite shortcut always wrote is_read=1, including for unopened papers.
    with db._connect() as conn:
        params = (state["paper_id"],)
        if (
            state.get("is_read")
            and conn.execute(
                "SELECT 1 FROM paper_interactions WHERE paper_id=? AND interaction_type='read' LIMIT 1",
                params,
            ).fetchone()
        ):
            return "read"
        opened = conn.execute(
            """SELECT 1 FROM research_progress r JOIN pdf_chat_sessions d ON d.id=r.session_id
               WHERE d.paper_id=? LIMIT 1""",
            params,
        ).fetchone()
        return "reading" if opened else "unread"


def _reader(conn, session_id):
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        """SELECT d.id AS session_id, p.id AS paper_id, d.page_count, r.page,
                  s.reading_status,
                  CASE WHEN p.id IS NULL THEN r.finished
                       WHEN s.reading_status='read' THEN 1
                       WHEN s.reading_status='favorite' AND s.is_read=1 AND EXISTS (
                           SELECT 1 FROM paper_interactions i
                           WHERE i.paper_id=p.id AND i.interaction_type='read'
                       ) THEN 1 ELSE 0 END AS finished
           FROM pdf_chat_sessions d LEFT JOIN papers p ON p.id=d.paper_id
           LEFT JOIN research_progress r ON r.session_id=d.id
           LEFT JOIN paper_user_state s ON s.paper_id=p.id
           WHERE d.id=?""",
        (session_id,),
    ).fetchone()
    if not row:
        return None
    return {
        "session_id": row["session_id"],
        "paper_id": row["paper_id"],
        "page_count": row["page_count"],
        "page": row["page"],
        "finished": bool(row["finished"]),
        "reading_status": row["reading_status"],
    }


def progress(db, session_id, page=None, finished=None):
    with db._connect() as conn:
        if page is not None:
            conn.execute("BEGIN IMMEDIATE")
        current = _reader(conn, session_id)
        if not current or page is None:
            return current
        if not 1 <= page <= (current["page_count"] or 0):
            raise ValueError("页码超出这份 PDF 的范围")
        complete = current["finished"] if finished is None else finished
        now = datetime.now().isoformat()
        conn.execute(
            """INSERT INTO research_progress(session_id, page, finished, opened_at)
               VALUES (?, ?, ?, ?) ON CONFLICT(session_id) DO UPDATE SET
               page=excluded.page, finished=excluded.finished, opened_at=excluded.opened_at""",
            (session_id, page, complete, now),
        )
        pid = current["paper_id"]
        if pid:
            status = "read" if complete else "reading"
            if current["reading_status"] == "favorite":
                status = "favorite"
            conn.execute(
                """INSERT INTO paper_user_state(paper_id,reading_status,is_read,last_opened_at,updated_at)
                   VALUES(?,?,?,?,?) ON CONFLICT(paper_id) DO UPDATE SET
                   reading_status=excluded.reading_status, is_read=excluded.is_read,
                   last_opened_at=excluded.last_opened_at, updated_at=excluded.updated_at""",
                (pid, status, complete, now, now),
            )
            if complete and not current["finished"]:
                conn.execute(
                    """INSERT INTO paper_interactions(id,paper_id,interaction_type,created_at)
                       VALUES(?,?,'read',?)""",
                    (str(uuid.uuid4()), pid, now),
                )
            current["reading_status"] = status
        return {**current, "page": page, "finished": complete}


def history(db, state, limit, offset):
    # The same paper may have multiple old PDF sessions. Resume the most recently
    # opened one, while still showing explicitly read papers that have no PDF yet.
    with db._connect() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """WITH recent AS (
                   SELECT d.id AS session_id, d.title, p.id AS paper_id, d.page_count,
                          r.page, r.opened_at, r.finished,
                          ROW_NUMBER() OVER (PARTITION BY p.id, CASE WHEN p.id IS NULL THEN d.id END
                                             ORDER BY r.opened_at DESC, d.id) AS rn
                   FROM research_progress r JOIN pdf_chat_sessions d ON d.id=r.session_id
                   LEFT JOIN papers p ON p.id=d.paper_id
               )
               SELECT p.id AS paper_id, p.title, r.session_id, r.page, r.page_count,
                      COALESCE(r.opened_at, s.last_opened_at, s.updated_at) AS opened_at,
                      (s.reading_status='read' OR (
                          s.reading_status='favorite' AND s.is_read=1 AND EXISTS (
                              SELECT 1 FROM paper_interactions i
                              WHERE i.paper_id=p.id AND i.interaction_type='read'
                          )
                      )) AS finished
               FROM paper_user_state s JOIN papers p ON p.id=s.paper_id
               LEFT JOIN recent r ON r.paper_id=s.paper_id AND r.rn=1
               WHERE s.reading_status IN ('reading','read') OR
                     (s.reading_status='favorite' AND (r.session_id IS NOT NULL OR
                      (s.is_read=1 AND EXISTS (SELECT 1 FROM paper_interactions i
                        WHERE i.paper_id=p.id AND i.interaction_type='read'))))
               UNION ALL
               SELECT NULL,title,session_id,page,page_count,opened_at,finished
               FROM recent WHERE paper_id IS NULL
               ORDER BY opened_at DESC, title"""
        ).fetchall()
    read = sum(row["finished"] for row in rows)
    matches = [row for row in rows if state == "all" or bool(row["finished"]) == (state == "read")]
    return {
        "reading_count": len(rows) - read,
        "read_count": read,
        "total": len(matches),
        "items": [
            {**row, "finished": bool(row["finished"])} for row in matches[offset : offset + limit]
        ],
    }
