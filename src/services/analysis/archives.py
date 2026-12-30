"""Read old analysis payloads without manufacturing findings or run IDs."""

from math import isfinite

DIMENSIONS = ("innovation", "rigor", "clarity", "impact", "practicality")


def _mapping(value):
    return value if isinstance(value, dict) else {}


def dimension_scores(analysis):
    record = _mapping(analysis)
    evaluation = _mapping(record.get("evaluation")) or _mapping(
        _mapping(record.get("evaluator")).get("evaluation")
    )
    direct = _mapping(record.get("dimension_scores")) or _mapping(
        evaluation.get("dimension_scores")
    )
    aggregates = _mapping(evaluation.get("aggregated_scores"))
    scores = {}
    for key in DIMENSIONS:
        value = direct.get(key)
        if isinstance(value, dict):
            value = value.get("score")
        if value is None and not direct:
            value = _mapping(aggregates.get(key)).get("final_score")
            if value is None:
                value = evaluation.get(key + "_score", record.get(key + "_score"))
        if value is None or isinstance(value, bool):
            continue
        try:
            score = float(value)
        except (TypeError, ValueError):
            continue
        if isfinite(score) and 0 <= score <= 10:
            scores[key] = score
    return scores


def _section(value) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return "\n".join("- " + v.strip() for v in value if isinstance(v, str) and v.strip())
    if isinstance(value, dict):
        return _section(value.get("summary") or value.get("core_method"))
    return ""


def archived_report(paper):
    if not paper or not paper.get("is_analyzed"):
        return None
    record = dict(_mapping(paper.get("analysis")))
    analyst = _mapping(record.get("analyst"))
    details = _mapping(record.get("detailed_analysis"))
    critique = _mapping(record.get("critical_analysis")) or _mapping(
        _mapping(record.get("critic")).get("review")
    )
    record["reader_summary"] = _mapping(record.get("reader")).get("summary")
    record["analyst_text"] = analyst.get("analysis")
    for section in (_mapping(analyst.get("structured")), details, critique):
        for name, value in section.items():
            if not record.get(name) and name in {
                "problem_background",
                "core_contribution",
                "technical_approach",
                "key_insights",
                "strengths",
                "weaknesses",
                "methodology",
                "limitations",
                "key_takeaways",
            }:
                record[name] = value
    parts = []
    for label, keys in (
        ("摘要", ["summary", "one_sentence_summary", "reader_summary"]),
        ("研究背景", ["problem_background"]),
        ("分析", ["markdown", "detailed_analysis", "analyst_text"]),
        ("贡献", ["core_contributions", "core_contribution"]),
        ("方法", ["methodology", "technical_approach"]),
        ("主要结果", ["key_findings", "key_takeaways", "key_insights"]),
        ("优势", ["strengths"]),
        ("局限", ["weaknesses", "limitations"]),
    ):
        for key in keys:
            content = _section(record.get(key))
            if content:
                parts.append(f"### {label}\n\n{content}")
                break
    recommendation = _section(_mapping(record.get("recommendation_detail")).get("reasoning"))
    return {
        "legacy": True,
        "markdown": "\n\n".join(parts),
        "scores": {k: {"score": v} for k, v in dimension_scores(record).items()},
        "recommendation": recommendation,
    }
