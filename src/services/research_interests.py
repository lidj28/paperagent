"""Local, reversible reader interests. No chat transcript is copied into a profile."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import datetime, timedelta

from src.services.database import _normalize_title
from src.services.research_memory import _RECORDS, active_project
from src.services.research_similarity import (
    TERM_CAP,
    AutomaticMatcher,
    Source,
    fingerprint,
    private_terms,
    selection_key,
)


def options(conn):
    row = conn.execute(
        "SELECT enabled,recommend,ignored FROM research_options WHERE id=1"
    ).fetchone()
    return bool(row[0]), bool(row[1]), set(json.loads(row[2]))


def update_options(conn, enabled=None, ignore=None, restore=False):
    on, _, hidden = options(conn)
    if enabled is not None:
        on = enabled
    if restore:
        hidden.clear()
    if ignore:
        hidden.add(ignore)
    conn.execute(
        "UPDATE research_options SET enabled=?,ignored=? WHERE id=1",
        (int(on), json.dumps(sorted(hidden))),
    )


def _cutoff():
    return (datetime.now() - timedelta(days=90)).isoformat()


def remember_selection(db, session_id, page, action, text, question=None):
    """Best effort, called only after successful inference. Never store the model reply."""
    if action == "translate" or not page or page < 1:
        return
    with db._connect() as conn:
        conn.execute("PRAGMA busy_timeout=150")
        if not options(conn)[0]:
            return
        key = selection_key(text)
        terms = private_terms(text)
        if action == "ask" and question:
            # Passage counts never exceed TERM_CAP. A stronger weight marks
            # explicit question terms while retaining the v17 digest format.
            terms.update({k: TERM_CAP + n for k, n in private_terms(question, 32).items()})
        if not terms:
            return
        conn.execute("BEGIN IMMEDIATE")
        # Recheck inside the write transaction if the reader paused during extraction.
        if not options(conn)[0]:
            return
        row = conn.execute(
            "SELECT page_count FROM pdf_chat_sessions WHERE id=?", (session_id,)
        ).fetchone()
        if not row or page > row[0]:
            return
        prev = conn.execute(
            """SELECT terms FROM research_signals
             WHERE session_id=? AND page=? AND selection_key=?""",
            (session_id, page, key),
        ).fetchone()
        if prev:
            terms = dict((Counter(json.loads(prev[0])) | Counter(terms)).most_common(128))
        conn.execute(
            """INSERT INTO research_signals(session_id,page,selection_key,terms,updated_at)
            VALUES(?,?,?,?,?) ON CONFLICT(session_id,page,selection_key)
            DO UPDATE SET terms=excluded.terms,updated_at=excluded.updated_at""",
            (
                session_id,
                page,
                key,
                json.dumps(terms, separators=(",", ":")),
                datetime.now().isoformat(),
            ),
        )
        conn.execute(
            """DELETE FROM research_signals WHERE updated_at<? OR rowid IN (
                      SELECT rowid FROM research_signals ORDER BY updated_at DESC LIMIT -1 OFFSET 300)""",
            (_cutoff(),),
        )


def _read_sources(conn, hidden):
    """Load bounded metadata, selected user turns, and current notes. Never scan PDF bodies."""
    conn.row_factory = sqlite3.Row
    sources = {}
    dismissed = {
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT paper_id FROM paper_interactions WHERE interaction_type='dismiss'"
        )
    }
    sessions = {}
    papers = {}
    links = {}

    def source(pid=None, session=None, when="", page=None):
        info = None
        if session:
            if session not in sessions:
                sessions[session] = conn.execute(
                    "SELECT title,paper_id,page_count FROM pdf_chat_sessions WHERE id=?", (session,)
                ).fetchone()
            info = sessions[session]
            if not info or (page and page > (info["page_count"] or 0)):
                return None
            pid = pid or info["paper_id"]
            if not pid:
                title = _normalize_title(info["title"] or "")
                if len(title) >= 12:
                    if title not in links:
                        links[title] = conn.execute(
                            "SELECT id FROM papers WHERE title_normalized=? LIMIT 1", (title,)
                        ).fetchone()
                    if links[title]:
                        pid = links[title][0]
        if pid in dismissed:
            return None
        key = fingerprint("p:" + pid if pid else "s:" + session)
        if key in hidden:
            return None
        if key not in sources:
            if pid:
                if pid not in papers:
                    papers[pid] = conn.execute(
                        "SELECT title,substr(abstract,1,2400) FROM papers WHERE id=?", (pid,)
                    ).fetchone()
                paper = papers[pid]
                if not paper and not info:
                    return None
            else:
                paper = None
            sources[key] = Source(
                key,
                paper[0] if paper else info["title"] or "PDF",
                (paper[1] or "") if paper else "",
                pid if paper else None,
            )
        s = sources[key]
        if session and (not s.session_id or page and (not s.page or when >= s.updated)):
            s.session_id, s.page = session, page
        s.updated = max(s.updated, when or "")
        return s

    passages = {}
    strongest = {}

    def emphasize(s, key, terms, kind, session, page):
        # Count each distinct passage once, independent of where it was saved.
        # The one-point boost belongs to a focused term, not to each channel.
        prior = passages.setdefault((s.id, key), {})
        for term, count in terms.items():
            old = prior.get(term, 0)
            if count > old:
                s.emphasis[term] = min(TERM_CAP + 1, max(1, s.emphasis[term]) + count - old)
                prior[term] = count
            if count > TERM_CAP:
                s.questions.add(term)
            # Preserve a real page if a note and a selection support a term equally.
            priority = (count, bool(session and page), kind == "选区问答")
            if priority > strongest.get((s.id, term), (0, False, False)):
                strongest[s.id, term] = priority
                s.provenance[term] = (kind, session, page)

    notes_seen = set()

    def add_note(s, body, quote="", session=None, page=None):
        key = (s.id, selection_key(body), selection_key(quote))
        if key in notes_seen:
            return
        notes_seen.add(key)
        s.notes += 1
        for text, digest in ((body, key[1]), (quote, key[2])):
            if text:
                emphasize(s, digest, private_terms(text), "笔记", session, page)

    # Empty string means explicitly cleared. Only NULL can fall back to the
    # last note from old versions that lacked a user-state notes column.
    for r in conn.execute("""WITH legacy AS (
              SELECT paper_id,value,created_at,ROW_NUMBER() OVER (
                  PARTITION BY paper_id ORDER BY created_at DESC,rowid DESC) rownum
              FROM paper_interactions WHERE interaction_type='note'
          ), ids AS (
              SELECT paper_id FROM paper_user_state WHERE reading_status IN ('read','favorite')
                      OR length(notes)>0
              UNION SELECT paper_id FROM legacy WHERE rownum=1
          )
          SELECT ids.paper_id, s.reading_status,substr(COALESCE(s.notes,l.value,''),1,2400) note,
                 COALESCE(s.updated_at,l.created_at,'') updated,
                 (s.reading_status='read' OR (s.reading_status='favorite' AND s.is_read AND EXISTS (
                    SELECT 1 FROM paper_interactions i WHERE i.interaction_type='read' AND i.paper_id=ids.paper_id
                 ))) finished
          FROM ids LEFT JOIN paper_user_state s USING(paper_id)
          LEFT JOIN legacy l ON l.paper_id=ids.paper_id AND l.rownum=1
          ORDER BY updated DESC LIMIT 150"""):
        note = r["note"].strip()
        if not (r["finished"] or note):
            continue
        s = source(r["paper_id"], when=r["updated"])
        if s:
            if r["finished"]:
                s.status = "read"
            if note:
                add_note(s, note)

    for r in conn.execute("""SELECT r.session_id, r.page, r.opened_at, r.finished,d.paper_id,s.reading_status
          FROM research_progress r JOIN pdf_chat_sessions d ON d.id=r.session_id
          LEFT JOIN paper_user_state s ON d.paper_id=s.paper_id
          WHERE (r.page>=2 OR r.finished=1) AND
                (d.paper_id IS NULL OR s.reading_status IN ('read','reading','favorite'))
          ORDER BY r.opened_at DESC LIMIT 150"""):
        if r["paper_id"] and r["reading_status"] == "reading" and r["page"] < 2:
            continue
        s = source(r["paper_id"], r["session_id"], r["opened_at"], r["page"])
        if s:
            if not r["paper_id"] and r["finished"]:
                s.status = "read"
            elif not s.status:
                s.status = "reading"

    for r in conn.execute(
        """SELECT id,paper_id,session_id,page,kind,substr(body,1,1800) body,
                    substr(quote,1,1500) quote,updated_at FROM ("""
        + _RECORDS
        + """ WHERE m.resolved=0)
             WHERE source_status='available' AND kind!='finding' ORDER BY updated_at DESC LIMIT 150"""
    ):
        s = source(r["paper_id"], r["session_id"], r["updated_at"], r["page"])
        if s:
            add_note(s, r["body"], r["quote"], r["session_id"], r["page"])

    unique = set()

    def selection(sid, page, key, terms, when):
        if not terms:
            return
        s = source(session=sid, when=when, page=page)
        if not s:
            return
        distinct = (s.id, page, key)
        if distinct not in unique:
            unique.add(distinct)
            s.selections += 1
        emphasize(s, key, terms, "选区问答", sid, page)

    for r in conn.execute(
        """SELECT session_id,page,selection_key,terms,updated_at
             FROM research_signals WHERE updated_at>=? ORDER BY updated_at DESC LIMIT 300""",
        (_cutoff(),),
    ):
        selection(r[0], r[1], r[2], json.loads(r[3]), r[4])
    # A saved reference can also be the same selection that was transferred
    # from a popup. Deduplicate it by document, page and normalised quote.
    for r in conn.execute("""SELECT session_id,selections_json,substr(content,1,800),timestamp
             FROM pdf_chat_messages WHERE role='user' AND selections_json NOT NULL
             AND length(selections_json) BETWEEN 3 AND 140000
             ORDER BY timestamp DESC LIMIT 200"""):
        try:
            refs = json.loads(r[1])
        except (ValueError, TypeError):
            continue
        if not isinstance(refs, list):
            continue
        question = {k: TERM_CAP + n for k, n in private_terms(r[2] or "", 32).items()}
        for ref in refs[:10]:
            if not isinstance(ref, dict) or not isinstance(ref.get("text"), str):
                continue
            text = ref["text"].strip()
            page = ref.get("page")
            if page is None:
                page = ref.get("page_index")
            # Saved SelectionContext.page and .page_index are zero based.
            # Popup events and research records use one-based page numbers.
            if type(page) is int:
                page += 1
            if not text or (page is not None and (type(page) is not int or page < 1)):
                continue
            terms = private_terms(text)
            terms.update(question)
            selection(r[0], page, selection_key(text), terms, r[3] or "")
    now = datetime.now()
    for s in sources.values():
        try:
            age = (now - datetime.fromisoformat(s.updated).replace(tzinfo=None)).days
            s.recency = 0.6 + 0.4 * 2 ** (-max(0, age) / 60)
        except ValueError:
            pass
    # One document contributes at most one vector, irrespective of how many
    # times the reader reopened it or regenerated an answer on a passage.
    return sorted(sources.values(), key=lambda s: (s.updated, s.id), reverse=True)[:60]


def _corpus(conn):
    return [
        dict(r)
        for r in conn.execute("""SELECT id,title,substr(abstract,1,2400) match_text
            FROM papers ORDER BY created_at DESC,id LIMIT 1500""")
    ]


def automatic_sources(conn, direction=None):
    """A one-off direction uses fresh evidence without changing the saved focus."""
    enabled, recommend, hidden = options(conn)
    if not enabled or (not recommend and not direction):
        return [], set(), None
    sources = _read_sources(conn, hidden)
    seen = {s.paper_id for s in sources if s.paper_id}
    if not direction:
        return sources, seen, None
    if any(s.id == direction for s in sources):
        for group in AutomaticMatcher(sources).describe(_corpus(conn)):
            ids = {s["id"] for s in group["sources"]}
            if direction in ids:
                return [s for s in sources if s.id in ids], seen, group
    # Hidden, removed, or no longer supported. Never silently widen the filter.
    return [], seen, None


def overview(db):
    with db._connect() as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        enabled, recommend, hidden = options(conn)
        automatic = enabled and recommend and not active_project(conn)
        sources = _read_sources(conn, hidden) if enabled else []
        signals = conn.execute("SELECT COUNT(*) FROM research_signals").fetchone()[0]
        corpus = _corpus(conn) if sources else []
    directions = AutomaticMatcher(sources).describe(corpus)
    visible = {s["id"] for group in directions for s in group["sources"]}
    sources = [s for s in sources if s.id in visible]
    return {
        "enabled": enabled,
        "automatic": automatic,
        "ignored": len(hidden),
        "saved_selections": signals,
        "counts": {
            "read": sum(bool(s.status) for s in sources),
            "selections": sum(s.selections for s in sources),
            "notes": sum(s.notes for s in sources),
        },
        "directions": directions,
    }
