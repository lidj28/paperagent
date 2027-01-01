"""Resolve a bounded batch of paper identities inside the caller's write transaction."""

import json
import re
import sqlite3
from datetime import datetime

_ARXIV = re.compile(
    r"(?:arxiv:|https?://(?:www\.|export\.)?arxiv\.org/(?:abs|pdf)/)?"
    r"(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?(?:[?#].*)?",
    re.I,
)
_PUNCTUATION = re.compile(r"[^\w\s]")
_WHITESPACE = re.compile(r"\s+")
_encode_json = json.JSONEncoder(ensure_ascii=False).encode


def arxiv_key(paper_id, source_id, pdf_url, url) -> str:
    """Canonicalize only explicit arXiv identifiers and arXiv URLs, never a DOI substring."""
    for raw in (paper_id, source_id, pdf_url, url):
        if raw and (match := _ARXIV.fullmatch(str(raw).strip())):
            return match[1]
    return ""


def normalize_title(title: str) -> str:
    """标题归一化：小写 + 标点替换为空格 + 合并空格

    标点替换为空格（而非删除）使连字符/空格变体归一化结果一致：
    "Self-Attention" 与 "Self Attention" 均 → "self attention"，
    跨源爬取（arXiv/DBLP）与 camera-ready 版本的连字符差异可被去重命中。
    改动此函数必须 bump SCHEMA_VERSION 触发 title_normalized 全列重算。
    """
    if not title:
        return ""
    return _WHITESPACE.sub(" ", _PUNCTUATION.sub(" ", title.lower())).strip()


# Each row binds 19 values, including two uses of created_at.
_INSERT = """INSERT INTO papers (id, title, authors, abstract, source, url, pdf_url,
                 published_date, topics, has_code, code_url, citation_count, created_at,
                 updated_at, venue, source_id, status, title_normalized, arxiv_key)
             VALUES """
_VALUES = "(" + ",".join("?" * 19) + ")"


def insert_discoveries(
    conn: sqlite3.Connection, rows: list[dict], subscription_id: str | None
) -> tuple[int, int, list[str]]:
    """Use bounded groups inside one BEGIN IMMEDIATE, including subscription links."""
    added: list[str] = []
    links: dict[str, None] | None = {} if subscription_id else None
    now = datetime.now().isoformat()
    variables = conn.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER)
    # Keep both the SQL and the in-memory match tables bounded on large imports.
    limit = min(1000, max(1, variables // _VALUES.count("?")))
    for start in range(0, len(rows), limit):
        _DiscoveryBatch(conn, rows[start : start + limit]).store(added, links)
    if links:
        conn.executemany(
            "INSERT OR IGNORE INTO subscription_papers"
            "(subscription_id,paper_id,crawled_at) VALUES (?,?,?)",
            ((subscription_id, pid, now) for pid in links),
        )
    return len(added), len(rows) - len(added), added


class _DiscoveryBatch:
    """Resolve IDs before arXiv keys before titles, in input order.

    An alias points to its only paper or to None if several papers compete.
    Only those ambiguous cases need SQLite's original ordering rules.
    """

    def __init__(self, conn: sqlite3.Connection, rows: list[dict]):
        self.conn = conn
        self.pending: dict[str, tuple[dict, str]] = {}
        ids = [p["id"] for p in rows]
        params = ",".join("?" * len(ids))
        self.metadata = {
            pid: (pdf, key)
            for pid, pdf, key in conn.execute(
                f"SELECT id, pdf_url, arxiv_key FROM papers WHERE id IN ({params})", ids
            )
        }
        # An exact ID or known preprint is conclusive. Skip normalization of its title.
        keyed = []
        keys = set()
        for p in rows:
            pid = p["id"]
            prior = self.metadata.get(pid)
            key = (prior and prior[1]) or arxiv_key(pid, p["source_id"], p["pdf_url"], p["url"])
            if not prior and key:
                keys.add(key)
            keyed.append((p, key))
        self.by_key = self._aliases("arxiv_key", keys)

        self.items = []
        titles = set()
        for p, key in keyed:
            title = ""
            if p["id"] not in self.metadata and key not in self.by_key:
                title = normalize_title(p["title"])
                if len(title) >= 16:
                    titles.add(title)
            self.items.append((p, key, title))
        self.by_title = self._aliases("title_normalized", titles)

    def _aliases(self, column: str, values: set[str]) -> dict[str, str | None]:
        if not values:
            return {}
        params = ",".join("?" * len(values))
        matches = {}
        # Only use the projected metadata for singleton groups. Aliases are not unique.
        for value, count, pid, pdf, key in self.conn.execute(
            f"SELECT {column}, count(*), id, pdf_url, arxiv_key FROM papers "
            f"WHERE {column} IN ({params}) GROUP BY {column}",
            tuple(values),
        ):
            if count == 1:
                self.metadata[pid] = (pdf, key)
                matches[value] = pid
            else:
                matches[value] = None
        return matches

    def _match(self, pid: str, key: str, title: str) -> str | None:
        if pid in self.metadata:
            return pid
        if key in self.by_key:
            match = self.by_key[key]
            if match is not None:
                return match
            where, args = "arxiv_key = ?", (key,)
        elif title in self.by_title:
            match = self.by_title[title]
            if match is not None:
                return match if not key or self.metadata[match][1] == "" else None
            where = "title_normalized = ? AND (? = '' OR arxiv_key = '')"
            args = (title, key)
        else:
            return None
        row = self.conn.execute(
            f"SELECT id, pdf_url, arxiv_key FROM papers WHERE {where} "
            "ORDER BY is_analyzed DESC, created_at LIMIT 1",
            args,
        ).fetchone()
        if row:
            self.metadata[row[0]] = (row[1], row[2])
            return row[0]
        return None

    def _register(self, aliases: dict[str, str | None], value: str, pid: str) -> None:
        if value in aliases:
            # A second candidate appeared. Make both visible to the SQL tie breaker.
            self._flush()
            aliases[value] = None
        else:
            aliases[value] = pid

    def _fill(self, pid: str, pdf_url: str, key: str) -> None:
        old_pdf, old_key = self.metadata[pid]
        updated = (old_pdf or pdf_url, old_key or key)
        # A no-op UPDATE still rewrites the arXiv index and invalidates reader caches.
        if updated == self.metadata[pid]:
            return
        self.metadata[pid] = updated
        if pid not in self.pending:
            if updated[1] == old_key:
                self.conn.execute("UPDATE papers SET pdf_url = ? WHERE id = ?", (updated[0], pid))
            else:
                self.conn.execute(
                    "UPDATE papers SET pdf_url = ?, arxiv_key = ? WHERE id = ?", (*updated, pid)
                )
        if updated[1] and not old_key:
            self._register(self.by_key, key, pid)

    def _flush(self) -> None:
        if not self.pending:
            return
        # FTS5 flushes index data at statement boundaries inside triggers.
        values = []
        for pid, (p, title) in self.pending.items():
            pdf_url, key = self.metadata[pid]
            values.extend(
                (
                    pid,
                    p["title"],
                    _encode_json(p["authors"]),
                    p["abstract"],
                    p["source"],
                    p["url"],
                    pdf_url,
                    p["published_date"],
                    _encode_json(p["topics"]),
                    p["has_code"],
                    p["code_url"],
                    p["citation_count"],
                    p["created_at"],
                    p["created_at"],
                    p["venue"],
                    p["source_id"],
                    p["status"],
                    title,
                    key,
                )
            )
        self.conn.execute(_INSERT + ",".join([_VALUES] * len(self.pending)), values)
        self.pending.clear()

    def store(self, added: list[str], links: dict[str, None] | None) -> None:
        for p, key, title in self.items:
            pid = self._match(p["id"], key, title)
            if pid is None:
                pid = p["id"]
                self.metadata[pid] = (p["pdf_url"], key)
                self.pending[pid] = (p, title)
                if key:
                    self._register(self.by_key, key, pid)
                if len(title) >= 16:
                    self._register(self.by_title, title, pid)
                added.append(pid)
            else:
                self._fill(pid, p["pdf_url"], key)
            if links is not None:
                links[pid] = None
        self._flush()
