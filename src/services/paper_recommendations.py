"""Local reading shortlist. Report scores and abstract triage are distinct evidence."""

import logging
import sqlite3

from src.services.preference_manager import PreferenceManager
from src.services.research_interests import automatic_sources
from src.services.research_match import ResearchMatcher
from src.services.research_memory import active_project, recommendation_sources
from src.services.research_similarity import AutomaticMatcher

logger = logging.getLogger(__name__)


def _similarities(db, candidates, favorites):
    if not favorites:
        return {}
    try:
        from src.services.specter_service import SpecterService

        specter = SpecterService(db)
        vectors = list(specter.cached_embeddings(favorites).values())
        if not vectors:
            return {}
        center = [sum(axis) / len(vectors) for axis in zip(*vectors)]
        cache = specter.cached_embeddings([p["id"] for p in candidates])
        return {
            pid: max(0.0, min(1.0, specter._cosine_similarity(vector, center)))
            for pid, vector in cache.items()
            if len(vector) == len(center)
        }
    except Exception:
        logger.warning("Could not use local similarity cache", exc_info=True)
        return {}


def reading_shortlist(db, limit, project_only=False, direction=None):
    # Never read full text, fetch remote embeddings, or wait on model inference for a list refresh.
    with db._connect() as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        project = None if direction else active_project(conn)
        project_id = project["id"] if project else None
        sources, seen, group = ([], set(), None) if project else automatic_sources(conn, direction)
        project_only = project_only or bool(direction)
        scope = {"direction_label": group["label"] if group else None} if direction else {}
        if project_only and not (project or sources):
            return {"papers": [], "total": 0, "method": "empty", **scope}
        matcher = None
        if project:
            matcher = ResearchMatcher(project, recommendation_sources(conn, project_id))
        elif sources:
            matcher = AutomaticMatcher(sources, required_term=group["terms"][0] if group else None)
        rows = conn.execute(
            """SELECT p.id, p.title, p.authors, p.source, p.url, p.pdf_url, p.published_date,
                      p.score, p.recommendation, p.topics, p.has_code, p.code_url, p.citation_count,
                      p.is_analyzed, p.analyzed_at, p.created_at, p.pdf_downloaded, p.venue,
                      COALESCE(s.reading_status, 'unread') AS reading_status, t.confidence,
                      (p.is_analyzed=0 AND t.paper_id IS NULL) AS unscreened,
                      CASE WHEN :matching THEN substr(p.abstract,1,2400) END AS match_text,
                      CASE WHEN json_valid(p.analysis)
                           THEN json_extract(p.analysis, '$.source') END AS report_source
               FROM papers p
               LEFT JOIN paper_triage t ON t.paper_id=p.id
               LEFT JOIN paper_user_state s ON s.paper_id=p.id
               WHERE ((p.is_analyzed=1 AND p.score>=6
                       AND lower(trim(COALESCE(p.recommendation,''))) NOT IN ('skip','reject'))
                      OR (p.is_analyzed=0 AND t.worth_reading=1)
                      OR (:matching AND p.is_analyzed=0 AND t.paper_id IS NULL))
                 AND COALESCE(s.reading_status,'unread') IN ('unread','read-later')
                 AND COALESCE(s.is_favorited,0)=0
                 AND (:project IS NULL OR p.id NOT IN (
                        SELECT paper_id FROM research_memories
                        WHERE project_id=:project AND paper_id IS NOT NULL))
                 AND COALESCE(CASE WHEN json_valid(p.analysis)
                              THEN json_extract(p.analysis, '$.substance.sufficient') END, 1) != 0
                 AND NOT EXISTS (SELECT 1 FROM paper_interactions pi
                                 WHERE pi.paper_id=p.id AND pi.interaction_type='dismiss')
               ORDER BY unscreened, p.created_at DESC, p.id LIMIT 1500""",
            {"project": project_id, "matching": matcher is not None},
        ).fetchall()
        if not rows:
            return {"papers": [], "total": 0, "method": "empty", **scope}
        pool = [db._row_to_dict(row) for row in rows if row["id"] not in seen]
        interactions = conn.execute(
            """SELECT pi.interaction_type, pi.value, pi.created_at, p.topics
               FROM paper_interactions pi JOIN papers p ON p.id=pi.paper_id
               ORDER BY pi.created_at DESC LIMIT 2000"""
        ).fetchall()
        favorites = [
            row[0]
            for row in conn.execute(
                "SELECT paper_id FROM paper_user_state WHERE is_favorited=1 "
                "ORDER BY updated_at DESC LIMIT 50"
            )
        ]

    candidates = []
    matches = matcher.match_all(pool) if matcher else {}
    for paper in pool:
        hit = matches.get(paper["id"])
        paper.pop("match_text", None)
        if project_only and not hit:
            continue
        if paper["unscreened"] and (not hit or hit.score < (0.52 if sources else 0.59)):
            matches.pop(paper["id"], None)
            continue
        candidates.append(paper)
    weights = PreferenceManager(db)._compute_topic_weights([dict(row) for row in interactions])
    similarities = _similarities(db, candidates, favorites)
    for paper in candidates:
        pid = paper["id"]
        hit = matches.get(pid)
        unscreened = paper.pop("unscreened")
        scored = paper["is_analyzed"]
        analysis = min(paper["score"] / 10, 1) if scored else None
        confidence = max(0.0, min(1.0, paper.pop("confidence") or 0))
        topics = paper.get("topics") or []
        matched = sorted(
            [t for t in topics if weights.get(t, 0) > 0], key=weights.get, reverse=True
        )
        affinity = max((weights.get(tag, 0) for tag in topics), default=0) if weights else None
        similarity = similarities.get(pid)
        # Confidence affects order within the abstract-only candidates. It is never
        # presented as a paper quality score. Missing optional signals carry no weight.
        signals = [(0.65, analysis if scored else confidence), (0.22, affinity), (0.13, similarity)]
        usable = [(w, v) for w, v in signals if v is not None]
        rank = sum(w * max(0, v) for w, v in usable) / sum(w for w, _ in usable)
        if sources and project_only:
            rank = hit.score
        elif unscreened:
            rank = hit.score
        elif sources and matches:
            rank = 0.45 * rank + 0.55 * (hit.score if hit else 0)
        elif matches:
            rank = 0.75 * rank + 0.25 * (hit.score if hit else 0)
        paper["recommendation_score"] = round(rank, 4)
        paper["recommendation_basis"] = (
            "report" if scored else ("research" if unscreened else "triage")
        )
        paper["recommendation_signals"] = {
            "analysis": analysis,
            "preference": affinity,
            "specter": similarity,
            "research": hit.score if hit else None,
        }
        reasons = []
        if hit:
            paper["research_match"] = hit.details
            reasons.append(hit.reason)
        if matched:
            reasons.append("与你关注的 " + "、".join(matched[:2]) + " 相关")
        if similarity is not None and similarity >= 0.7:
            reasons.append("与收藏论文的内容相近")
        paper["recommendation_reasons"] = reasons

    candidates.sort(key=lambda p: p["recommendation_score"], reverse=True)
    result = candidates[:limit] if sources and project_only else _mix(candidates, limit)

    verdicts = db.get_paper_triage_batch([p["id"] for p in result])
    for paper in result:
        verdict = verdicts.get(paper["id"])
        paper["triage"] = verdict
        report_source = paper.pop("report_source", None)
        if paper["is_analyzed"]:
            label = "深读评分" if report_source == "analysis_run" else "历史评分"
            why = f"{label} {paper['score']:g} / 10"
            recommendation = paper.get("recommendation") or ""
            if recommendation and not recommendation.isascii():
                why += " · " + recommendation[:140]
        elif paper["recommendation_basis"] == "research":
            why = (
                "方向线索 · 尚未分析，仅根据题名和摘要匹配"
                if sources
                else "课题线索 · 尚未分析，仅根据题名、摘要和主题匹配"
            )
        else:
            why = "摘要快筛 · " + ((verdict or {}).get("reason") or "建议进一步核查")
        paper["recommendation_reasons"].insert(0, why)
    return {"papers": result, "total": len(candidates), "method": "local", **scope}


def _mix(candidates, limit):
    # Reserve room for new, promising work even when the library contains many old reports.
    reports = [p for p in candidates if p["is_analyzed"]]
    screened = [p for p in candidates if p["recommendation_basis"] == "triage"]
    leads = [p for p in candidates if p["recommendation_basis"] == "research"]
    result = []
    for i in range(limit):
        if leads and (not (reports or screened) or i % 4 == 1):
            pool = leads
        else:
            pool = screened if screened and (not reports or i % 3 == 2) else reports
        if not pool:
            break
        result.append(pool.pop(0))
    return result
