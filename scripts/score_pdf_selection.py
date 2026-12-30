"""Create a blinded JSONL review sheet or summarize an already reviewed run.

The sheet contains visible answers and prewritten rubrics. Review each answer
without looking up its context arm, fill in "grade", then run the same command.
"""

import argparse
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

from scripts.benchmark_pdf_selection import FIXTURES

GRADES = {"full", "partial", "wrong"}


def code(row):
    key = [row[k] for k in ("id", "arm", "digest", "answer")]
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()[:12]


def blind(rows, questions):
    items = []
    for row in rows:
        if not row["ok"]:
            continue
        q = questions[row["id"]]
        items.append(
            {
                "code": code(row),
                "id": row["id"],
                "question": q.get("question") or row["action"],
                "rubric": q["rubric"],
                "answer": row["answer"],
                "grade": "",
            }
        )
    return sorted(items, key=lambda item: (item["id"], item["code"]))


def summarize(rows, grades):
    """Report attempted failures separately from answer quality and missing usage."""
    groups = defaultdict(list)
    for row in rows:
        groups[row["arm"]].append(row)
    report = {}
    for arm, attempts in sorted(groups.items(), key=lambda g: (g[0] == "auto", len(g[0]), g[0])):
        answered = [r for r in attempts if r["ok"]]
        scores = [grades.get(code(r)) for r in answered]
        latency = sorted(r["ttft_ms"] for r in answered)
        metered = [r for r in answered if all(r.get(k) is not None for k in ("in", "out", "total"))]
        report[arm] = {
            "ok": len(answered),
            "errors": len(attempts) - len(answered),
            "graded": sum(s in GRADES for s in scores),
            "full": scores.count("full"),
            "partial": scores.count("partial"),
            "wrong": scores.count("wrong"),
            "p50_ms": median(latency) if latency else None,
            "p90_ms": latency[math.ceil(len(latency) * 0.9) - 1] if latency else None,
            "usage_n": len(metered),
            **{
                f"mean_{k}": round(mean(r[k] for r in metered), 1) if metered else None
                for k in ("in", "out", "total")
            },
        }
    return report


def read_rows(path):
    return [json.loads(s) for s in path.read_text(encoding="utf-8-sig").splitlines() if s.strip()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, help="Benchmark JSONL file")
    parser.add_argument("--review", type=Path, help="Blinded review sheet (created when absent)")
    parser.add_argument("--cases", type=Path, default=FIXTURES)
    args = parser.parse_args()
    rows = read_rows(args.results)
    conditions = {
        (r["source"], r["model"], r["api"], r["seed"], bool(r.get("disable_thinking")))
        for r in rows
    }
    if len(conditions) != 1:
        parser.error("Use one non-empty run at a time.")
    successes = [(r["id"], r["arm"]) for r in rows if r["ok"]]
    if len(successes) != len(set(successes)):
        parser.error("Multiple completed versions for the same case and arm. Split the runs.")
    grades = {}
    if args.review:
        questions = {q["id"]: q for q in json.loads(args.cases.read_text(encoding="utf-8"))}
        items = blind(rows, questions)
        if not items:
            parser.error("No completed answers to grade.")
        if not args.review.exists():
            with args.review.open("x", encoding="utf-8") as out:
                for item in items:
                    out.write(json.dumps(item, ensure_ascii=False) + "\n")
            print(f"Review {len(items)} answers: use full, partial or wrong, then rerun.")
            return
        reviews = read_rows(args.review)
        grades = {r["code"]: r["grade"] for r in reviews}
        if len(reviews) != len(items) or set(grades) != {r["code"] for r in items}:
            parser.error("Review sheet does not match this run.")
        if not all(g in GRADES for g in grades.values()):
            parser.error("Finish grading the review sheet before unblinding.")
    print(json.dumps(summarize(rows, grades), indent=2))


if __name__ == "__main__":
    main()
