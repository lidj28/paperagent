"""Curated research records. A source snapshot and a reader's words are different fields."""

import json
import re
import sqlite3
from datetime import datetime
from uuid import uuid4


class Conflict(Exception):
    """A duplicate or a source the user must review before saving."""


def _project(row):
    if not row:
        return None
    result = dict(row)
    result["keywords"] = json.loads(result.pop("keywords_json"))
    result["active"] = bool(result["active"])
    return result


def projects(conn):
    rows = conn.execute(
        """SELECT p.*, COUNT(m.id) AS memory_count FROM research_projects p
           LEFT JOIN research_memories m ON p.id=m.project_id
           GROUP BY p.id ORDER BY p.active DESC, p.updated_at DESC, p.id"""
    )
    return [_project(row) for row in rows]


def active_project(conn):
    return _project(conn.execute("SELECT * FROM research_projects WHERE active=1").fetchone())


def require_project(conn, project_id):
    if not conn.execute("SELECT 1 FROM research_projects WHERE id=?", (project_id,)).fetchone():
        raise KeyError("课题不存在")


def focus(conn, project_id):
    if project_id:
        require_project(conn, project_id)
    conn.execute("UPDATE research_projects SET active=0 WHERE active=1")
    if project_id:
        conn.execute("UPDATE research_projects SET active=1 WHERE id=?", (project_id,))


def save_project(conn, project_id, name, question, keywords, active=None):
    now = datetime.now().isoformat()
    terms = json.dumps(keywords, ensure_ascii=False)
    try:
        if project_id:
            require_project(conn, project_id)
            conn.execute(
                """UPDATE research_projects SET name=?, question=?, keywords_json=?, updated_at=?
                   WHERE id=?""",
                (name, question, terms, now, project_id),
            )
        else:
            project_id = uuid4().hex
            conn.execute(
                """INSERT INTO research_projects(id,name,question,keywords_json,updated_at)
                   VALUES(?,?,?,?,?)""",
                (project_id, name, question, terms, now),
            )
    except sqlite3.IntegrityError as exc:
        raise Conflict("已有同名课题，请换个名称") from exc
    if active is True:
        focus(conn, project_id)
    elif active is False:
        conn.execute("UPDATE research_projects SET active=0 WHERE id=?", (project_id,))
    return next(p for p in projects(conn) if p["id"] == project_id)


# Only the source's live state, never the full chat, PDF or report, is loaded here.
_RECORDS = """
    SELECT m.*,
        CASE WHEN m.run_id IS NOT NULL AND f.id IS NULL THEN 'missing'
             WHEN f.revoked=1 THEN 'revoked'
             WHEN f.claim!=m.quote OR f.anchors_json!=m.anchors_json THEN 'changed'
             WHEN m.session_id IS NOT NULL AND d.id IS NULL THEN 'missing'
             WHEN m.session_id IS NOT NULL AND m.page>d.page_count THEN 'changed'
             WHEN m.session_id IS NULL AND p.id IS NULL THEN 'missing'
             ELSE 'available' END AS source_status
    FROM research_memories m
    LEFT JOIN papers p ON p.id=m.paper_id
    LEFT JOIN pdf_chat_sessions d ON d.id=m.session_id
    LEFT JOIN analysis_findings f ON f.run_id=m.run_id AND f.id=m.finding_id
"""


def _record(row):
    result = dict(row)
    result["resolved"] = bool(row["resolved"])
    result["anchors"] = json.loads(result.pop("anchors_json"))
    result["rects"] = json.loads(result.pop("rects_json"))
    return result


def get_memory(conn, memory_id):
    row = conn.execute(_RECORDS + " WHERE m.id=?", (memory_id,)).fetchone()
    if not row:
        raise KeyError("这条研究记录已不存在")
    return _record(row)


def memories(conn, project_id, kind=None, search="", limit=30, offset=0):
    require_project(conn, project_id)
    where = " WHERE m.project_id=?"
    params = [project_id]
    if kind:
        where += " AND m.kind=?"
        params.append(kind)
    if search:
        where += " AND instr(lower(m.title || ' ' || m.body || ' ' || m.quote), lower(?)) > 0"
        params.append(search)
    total = conn.execute("SELECT count(*) FROM research_memories m" + where, params).fetchone()[0]
    rows = conn.execute(
        _RECORDS + where + " ORDER BY m.updated_at DESC, m.id LIMIT ? OFFSET ?",
        [*params, limit, offset],
    )
    return {"total": total, "items": [_record(row) for row in rows]}


def _source(conn, *, kind, paper_id, session_id, page, quote, run_id, finding_id):
    """IDs determine provenance. A finding's original statement may not be posted by the UI."""
    anchors = "[]"
    if kind == "finding":
        if not run_id or not finding_id or any((paper_id, session_id, page, quote)):
            raise ValueError("分析结论需要原始分析和结论编号")
        row = conn.execute(
            """SELECT f.claim,f.anchors_json,f.revoked,p.id AS paper_id,p.title
               FROM analysis_findings f JOIN analysis_runs r ON r.id=f.run_id
               JOIN papers p ON r.paper_id=p.id WHERE f.run_id=? AND f.id=?""",
            (run_id, finding_id),
        ).fetchone()
        if not row:
            raise KeyError("原分析结论不存在")
        if row["revoked"] or not row["claim"].strip():
            raise Conflict("该结论已撤销或没有内容")
        title, paper_id, quote, anchors = (
            row["title"],
            row["paper_id"],
            row["claim"],
            row["anchors_json"],
        )
        match = re.search(r"\[p\.(\d+)\]", anchors)
        page = int(match.group(1)) if match and int(match.group(1)) > 0 else None
    elif run_id or finding_id:
        raise ValueError("请使用分析结论类型")
    elif session_id:
        if paper_id or not page:
            raise ValueError("请只指定 PDF 会话和所在页码")
        row = conn.execute(
            """SELECT COALESCE(p.title,d.title) AS title,p.id AS paper_id,d.page_count
               FROM pdf_chat_sessions d LEFT JOIN papers p ON p.id=d.paper_id WHERE d.id=?""",
            (session_id,),
        ).fetchone()
        if not row:
            raise KeyError("原 PDF 已不存在")
        if not 1 <= page <= (row["page_count"] or 0):
            raise ValueError("页码超出这份 PDF 的范围")
        if kind == "excerpt" and not quote:
            raise ValueError("请先选择摘录内容")
        title, paper_id = row["title"], row["paper_id"]
    else:
        if not paper_id or page or quote or kind == "excerpt":
            raise ValueError("摘录请从 PDF 选区保存，笔记需关联论文")
        row = conn.execute("SELECT title FROM papers WHERE id=?", (paper_id,)).fetchone()
        if not row:
            raise KeyError("论文不存在")
        title = row["title"]
    return dict(
        title=title,
        paper_id=paper_id,
        session_id=session_id,
        page=page,
        run_id=run_id,
        finding_id=finding_id,
        quote=quote,
        anchors_json=anchors,
    )


def _check_record(conn, row):
    if row["kind"] in ("note", "question") and not row["body"]:
        raise ValueError("请输入笔记或研究问题")
    duplicate = conn.execute(
        """SELECT 1 FROM research_memories
           WHERE project_id=:project_id AND kind=:kind AND body=:body
           AND paper_id IS :paper_id AND session_id IS :session_id AND page IS :page
           AND quote=:quote AND anchors_json=:anchors_json AND run_id IS :run_id
           AND finding_id IS :finding_id AND id!=:id LIMIT 1""",
        row,
    ).fetchone()
    if duplicate:
        raise Conflict("这条内容已在课题中")


def create_memory(conn, *, project_id, kind, body, rects=None, **source):
    require_project(conn, project_id)
    if rects and not source.get("session_id"):
        raise ValueError("只有 PDF 记录可以保存选区")
    row = _source(conn, kind=kind, **source)
    row.update(
        id=uuid4().hex,
        project_id=project_id,
        kind=kind,
        body=body,
        rects_json=json.dumps(rects or []),
        now=datetime.now().isoformat(),
    )
    _check_record(conn, row)
    conn.execute(
        """INSERT INTO research_memories
           (id,project_id,kind,body,title,paper_id,session_id,page,run_id,finding_id,quote,
            anchors_json,rects_json,created_at,updated_at) VALUES
           (:id,:project_id,:kind,:body,:title,:paper_id,:session_id,:page,:run_id,:finding_id,
            :quote,:anchors_json,:rects_json,:now,:now)""",
        row,
    )
    return get_memory(conn, row["id"])


def update_memory(conn, memory_id, body=None, resolved=None):
    item = get_memory(conn, memory_id)
    if body is None and resolved is None:
        raise ValueError("请填写要更新的内容")
    if resolved is not None and item["kind"] != "question":
        raise ValueError("只有研究问题可以标为已解决")
    if body is not None:
        item["body"] = body
    item["anchors_json"] = json.dumps(item["anchors"], ensure_ascii=False)
    _check_record(conn, item)
    conn.execute(
        "UPDATE research_memories SET body=?, resolved=?, updated_at=? WHERE id=?",
        (
            item["body"],
            item["resolved"] if resolved is None else resolved,
            datetime.now().isoformat(),
            memory_id,
        ),
    )
    return get_memory(conn, memory_id)


def recommendation_sources(conn, project_id):
    """Bound matching work independently of the size of the PDF library."""
    rows = conn.execute(
        """SELECT id,kind,page,title,substr(body,1,800) AS body,substr(quote,1,1000) AS quote
           FROM ("""
        + _RECORDS
        + """ WHERE m.project_id=? AND m.resolved=0)
           WHERE source_status='available'
           ORDER BY updated_at DESC, id LIMIT 300""",
        (project_id,),
    )
    return [dict(row) for row in rows]
