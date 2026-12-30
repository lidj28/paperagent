"""Local retrieval over saved deep reports, including pre-harness archives."""

import heapq
import json

from src.services.analysis.archives import archived_report
from src.services.research_match import _normal, _terms


def report_text(analysis) -> str:
    if isinstance(analysis, str):
        try:
            analysis = json.loads(analysis)
        except ValueError:
            return analysis
    if not isinstance(analysis, dict):
        return ""
    if isinstance(analysis.get("markdown"), str) and analysis["markdown"].strip():
        return analysis["markdown"].strip()
    report = archived_report({"is_analyzed": True, "analysis": analysis})
    return (report or {}).get("markdown") or ""


def search_reports(db, query: str, limit: int, exclude_id=None, *, threshold: float = 0.6) -> list[dict]:
    """Rank by matched title and evidence terms without indexing or sending user data."""
    phrase = _normal(query)
    wanted = _terms(phrase)
    if not phrase or limit < 1:
        return []

    def overlap(matches: set[str], terms: set[str]) -> float:
        # Compare the shorter text with the longer one. A title can match a full abstract.
        return len(matches) / max(1, min(len(wanted), len(terms)))

    def candidates(rows):
        for pid, title, abstract, score, raw in rows:
            body = report_text(raw)
            if not body:
                continue
            headline = _normal(title or "")
            evidence = _normal(f"{(abstract or '')[:900]} {body[:2400]}")
            title_terms, evidence_terms = _terms(headline), _terms(evidence)
            in_title = wanted & title_terms
            shared = wanted & evidence_terms
            similarity = max(overlap(in_title, title_terms), overlap(shared, evidence_terms))
            weight = 3 * len(in_title) + len(shared)
            if phrase in headline or phrase in evidence:
                weight += 4
                similarity = 1.0
            if weight and similarity >= threshold:
                yield weight, {
                    "paper_id": pid, "title": title, "score": score,
                    "similarity": round(similarity, 3),
                    "content_preview": body[:400], "source": "local_report",
                    "matched_terms": sorted(in_title | shared)[:8],
                }

    with db._connect() as conn:
        rows = conn.execute("""
            SELECT id, title, abstract, score, analysis
              FROM papers WHERE is_analyzed=1 AND id IS NOT ?
              ORDER BY analyzed_at DESC, id
        """, (exclude_id,))
        matches = heapq.nlargest(limit, candidates(rows), key=lambda pair: (pair[1]["similarity"], pair[0]))
        cap = 2000 // max(1, len(matches))
        return [{**row, "content_preview": row["content_preview"][:cap]} for _, row in matches]


def read_reports(db, paper_ids: list[str], aspects: list[str]) -> dict:
    rows, missing = [], []
    for pid in dict.fromkeys(paper_ids):
        paper = db.get_paper(pid)
        content = report_text(paper.get("analysis")) if paper and paper.get("is_analyzed") else ""
        if not content:
            missing.append(pid)
            continue
        rows.append({"paper_id": pid, "title": paper["title"], "content": content[:2000],
                     "score": paper.get("score"), "aspects": aspects})
    return {"papers": rows, "missing": missing, "comparison_aspects": aspects}
