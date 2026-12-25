"""Offline CSFCube evaluation. Run python -m scripts.benchmark_research_memory --help.

The dataset belongs to its authors and is not bundled. No model or network access.
All paper and simulated reading writes go to a disposable SQLite database.
"""

import argparse
import csv
import json
import math
import re
import sqlite3
import statistics
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path

from src.services.database import DatabaseService, _normalize_title
from src.services.paper_recommendations import reading_shortlist
from src.services.reading_progress import progress
from src.services.research_interests import overview, remember_selection
from src.services.research_match import ResearchMatcher


def partition(splits, split):
    groups = splits["all"]
    if split == "test":
        return groups["fold1_test"]
    held = {q.split("_")[0] for q in groups["fold1_test"]}
    return [q for q in groups["fold1_dev"] if q.split("_")[0] not in held]


def candidate_ids(corpus, pid, candidates):
    if len(set(candidates)) != len(candidates):
        raise ValueError("Duplicate candidate in a judged pool")
    title = _normalize_title(corpus[pid]["title"])
    return sorted(
        k for k in candidates if k != pid and _normalize_title(corpus[k]["title"]) != title
    )


def facet_sentences(source, facet):
    labels = {facet + "_label"}
    if facet == "background":
        labels.add("objective_label")
    return [
        sentence.strip()
        for sentence, label in zip(source["abstract"], source["pred_labels"])
        if label in labels and sentence.strip()
    ]


def facet_text(source, facet):
    return " ".join(facet_sentences(source, facet))


def joint_inputs(source, facet):
    """Use no additional text for the combined trial. With one sentence,
    simulate a reader who both asks about and saves the same passage.
    """
    sentences = facet_sentences(source, facet)
    if not sentences:
        return "", ""
    return sentences[0], " ".join(sentences[1:]) or sentences[0]


def metrics(ranked, grades):
    if len(set(ranked)) != len(ranked) or set(ranked) - set(grades):
        raise ValueError("Duplicate or unjudged result")
    actual = [grades[k] for k in ranked]
    best = sorted(grades.values(), reverse=True)

    def dcg(values):
        return sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(values[:10]))

    relevant = sum(i >= 2 for i in actual[:5])
    return {
        "p5": relevant / 5,
        "hit5": int(relevant > 0),
        "ndcg10": dcg(actual) / dcg(best) if dcg(best) > 0 else 0,
        "returned5": min(5, len(actual)),
    }


def summarize(rows):
    return {k: round(statistics.mean(item[k] for item in rows), 6) for k in rows[0]} if rows else {}


def _row(d):
    return {"id": d["paper_id"], "title": d["title"], "match_text": " ".join(d["abstract"])[:2400]}


def tfidf(source, candidates):
    """Reproducible title+abstract cosine reference, fitted without relevance labels."""

    def tokens(d):
        return Counter(
            re.findall("[a-z][a-z0-9]{2,}", (d["title"] + " " + d["match_text"]).lower())
        )

    docs = {c["id"]: tokens(c) for c in candidates}
    df = Counter(word for doc in docs.values() for word in doc)

    def vector(counts):
        weights = {
            word: (1 + math.log(value)) * math.log((len(docs) + 1) / (1 + df[word]))
            for word, value in counts.items()
            if word in df
        }
        norm = math.sqrt(math.fsum(v * v for v in weights.values())) or 1
        return {k: v / norm for k, v in weights.items()}

    query = vector(tokens(source))

    def similarity(doc):
        return math.fsum(query.get(k, 0) * v for k, v in vector(doc).items())

    return sorted(docs, key=lambda k: (-similarity(docs[k]), k))


def saved_excerpt(seed, pool, quote):
    matcher = ResearchMatcher(
        {"name": "Research", "id": "manual", "question": "", "keywords": []},
        [
            {
                "id": "m",
                "kind": "excerpt",
                "title": seed["title"],
                "quote": quote[:1000],
                "body": "",
                "page": 1,
            }
        ],
    )
    hits = matcher.match_all(pool)
    return sorted(
        (k for k, v in hits.items() if v.score >= 0.59), key=lambda k: (-hits[k].score, k)
    )


def recommend(db, direction=None):
    result = reading_shortlist(db, 10, project_only=True, direction=direction)
    return [p["id"] for p in result["papers"]]


def load_case(db, papers, timestamp):
    # Each run uses a fresh temporary file per query. Never clear a supplied library.
    with db._connect() as c:
        if c.execute("SELECT 1 FROM papers LIMIT 1").fetchone():
            raise ValueError("Evaluation requires an empty database")
        c.executemany(
            "INSERT INTO papers(id,title,abstract,created_at) VALUES(?,?,?,?)",
            [(p["id"], p["title"], p["match_text"], timestamp) for p in papers],
        )


def load_reading(db, source, candidates):
    timestamp = datetime.now().isoformat()
    sid = "seed"
    pid = source["id"]
    # Candidate order from the annotators and all candidate facets, tags and author
    # fields are withheld. Every candidate is treated as a new, unscreened paper.
    load_case(db, [source, *candidates], timestamp)
    if not db.add_pdf_chat_session(
        {
            "id": sid,
            "paper_id": pid,
            "page_count": 5,
            "title": source["title"],
            "pdf_path": "offline",
            "filename": "offline.pdf",
        }
    ):
        raise RuntimeError("Could not load evaluation paper")
    progress(db, sid, 1, finished=True)
    return sid


def read_method_questions(path, queries):
    prompts = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            key = row["query"].strip()
            pair = (row["question"].strip(), row["note"].strip())
            if not key.endswith("_method") or key in prompts or not all(pair):
                raise ValueError(f"Invalid or duplicate method prompt for {key}")
            prompts[key] = pair
    missing = set(queries) - prompts.keys()
    if missing:
        raise ValueError(f"Missing method prompts for {sorted(missing)}")
    return prompts


def _question_trials(db, sid, pid, selected, question, note):
    """Keep the English excerpt fixed while changing the reader's input.
    Trials only touch the disposable database populated by load_reading.
    """
    if not selected:
        raise ValueError("A method question requires a source excerpt")
    ranked = {"read": recommend(db)}
    for key, action, written in (
        ("selection_only", "explain", ""),
        ("ask", "ask", ""),
        ("note_only", "", note),
        ("ask_note", "ask", note),
    ):
        with db._connect() as c:
            c.execute("DELETE FROM research_signals WHERE session_id=?", (sid,))
        db.update_paper_user_state(pid, {"notes": written})
        if action:
            remember_selection(db, sid, 1, action, selected, question if action == "ask" else None)
        ranked[key] = recommend(db)
    return ranked


def paper_case(db, source, candidates, original, facet, *, controls=False, question_pair=None):
    quote = facet_text(original, facet)
    pid = source["id"]
    sid = load_reading(db, source, candidates)
    if question_pair:
        selected, _ = joint_inputs(original, facet)
        return _question_trials(db, sid, pid, selected, *question_pair)
    rankings = {
        "tfidf": tfidf(source, candidates)[:10],
        "manual_excerpt": saved_excerpt(source, candidates, quote)[:10],
        "read": recommend(db),
    }
    if quote:
        remember_selection(db, sid, 1, "explain", quote)
    rankings["read_selection"] = recommend(db)
    with db._connect() as c:
        c.execute("DELETE FROM research_signals WHERE session_id=?", (sid,))
        if quote:
            c.execute("UPDATE paper_user_state SET notes=? WHERE paper_id=?", (quote, pid))
    rankings["read_note"] = recommend(db)
    selection, note = joint_inputs(original, facet)
    if selection:
        remember_selection(db, sid, 1, "explain", selection)
        with db._connect() as c:
            c.execute("UPDATE paper_user_state SET notes=? WHERE paper_id=?", (note, pid))
    rankings["read_both"] = recommend(db)
    directions = overview(db)["directions"]
    rankings["one_direction"] = (
        recommend(db, directions[0]["sources"][0]["id"]) if directions else []
    )
    if controls:
        # Do not conflate "added a second signal" with "moved different
        # sentences across two channels". Only touch this case's temporary DB.
        for name, selected, written in (
            ("selection_only", selection, ""),
            ("note_only", "", note),
            ("duplicate", quote, quote),
            ("swapped", note, selection),
        ):
            with db._connect() as c:
                c.execute("DELETE FROM research_signals WHERE session_id=?", (sid,))
                c.execute("UPDATE paper_user_state SET notes=? WHERE paper_id=?", (written, pid))
            if selected:
                remember_selection(db, sid, 1, "explain", selected)
            rankings[name] = recommend(db)
    return rankings


def evaluate(dataset, split, *, controls=False, method_questions=None):
    with (dataset / "abstracts-csfcube-preds.jsonl").open(encoding="utf8") as f:
        corpus = {p["paper_id"]: p for line in f if line.strip() for p in [json.loads(line)]}
    splits = json.loads((dataset / "evaluation_splits.json").read_text(encoding="utf8"))
    queries = partition(splits, split)
    prompts = {}
    if method_questions is not None:
        queries = [key for key in queries if key.endswith("_method")]
        if not queries:
            raise ValueError("No method queries in this split")
        prompts = read_method_questions(method_questions, queries)
    annotations = {
        kind: json.loads(
            (dataset / ("test-pid2anns-csfcube-" + kind + ".json")).read_text(encoding="utf8")
        )
        for kind in ("background", "method", "result")
    }
    reports = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, key in enumerate(queries):
            db = DatabaseService(Path(tmp) / f"case-{i}.db")
            pid, facet = key.split("_")
            group = annotations[facet][pid]
            ids = candidate_ids(corpus, pid, group["cands"])
            text = facet_text(corpus[pid], facet)
            ranked = paper_case(
                db,
                _row(corpus[pid]),
                [_row(corpus[k]) for k in ids],
                corpus[pid],
                facet,
                controls=controls,
                question_pair=prompts.get(key),
            )
            ratings = dict(zip(group["cands"], group["relevance_adju"], strict=True))
            grades = {k: ratings[k] for k in ids}
            detail = {mode: metrics(result, grades) for mode, result in ranked.items()}
            reports.append(
                {
                    "query": key,
                    "facet": facet,
                    "candidates": len(ids),
                    "selected": bool(text),
                    "facet_sentences": len(facet_sentences(corpus[pid], facet)),
                    "excluded": len(ratings) - len(grades),
                    "relevant": sum(g >= 2 for g in grades.values()),
                    "metrics": detail,
                    "ranked": ranked,
                }
            )
    overall = {}
    for facet in ("all", "background", "method", "result"):
        group = [r for r in reports if facet == "all" or r["facet"] == facet]
        if not group:
            continue
        overall[facet] = {
            "queries": len(group),
            "candidates": sum(r["candidates"] for r in group),
            "mean_prevalence": round(
                statistics.mean(r["relevant"] / r["candidates"] for r in group), 6
            ),
            **{m: summarize([r["metrics"][m] for r in group]) for m in group[0]["metrics"]},
        }
    return {
        "corpus": len(corpus),
        "split": split,
        "unique_seeds": len({i.split("_")[0] for i in queries}),
        "excluded": sum(r["excluded"] for r in reports),
        "with_selection": sum(r["selected"] for r in reports),
        "summary": overall,
        "queries": reports,
    }


def time_cases(rows, cutoff):
    """Primary category is only a proxy label. Remove it before scoring."""

    def mask(row):
        return {key: row[key] for key in ("id", "title", "match_text")}

    earlier = defaultdict(list)
    later = []
    for row in sorted(rows, key=lambda d: (d["date"], d["id"])):
        if row["date"] < cutoff:
            earlier[row["topic"]].append(row)
        else:
            later.append(row)
    for category, group in sorted(earlier.items()):
        if sum(p["topic"] == category for p in later) < 3:
            continue
        for idx in range(0, len(group) - 2, 3):
            seeds = group[idx : idx + 3]
            seen = {_normalize_title(s["title"]) for s in seeds}
            candidates = [c for c in later if _normalize_title(c["title"]) not in seen]
            grades = {r["id"]: 2 if r["topic"] == category else 0 for r in candidates}
            yield category, list(map(mask, seeds)), list(map(mask, candidates)), grades


def evaluate_library(path, cutoff):
    # No settings, notes, saved selections or interactions are read from this file.
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        rows = [
            {
                "id": pid,
                "title": title,
                "match_text": abstract,
                "date": date,
                "topic": json.loads(topics)[0],
            }
            for pid, title, abstract, date, topics in source.execute("""
              SELECT id,title,substr(abstract,1,2400),substr(published_date,1,10),topics FROM papers
              WHERE source='arxiv' AND length(abstract)>200 AND length(published_date)>=10
              AND json_valid(topics) AND json_array_length(topics)>0""")
        ]
    groups = defaultdict(list)
    with tempfile.TemporaryDirectory() as tmp:
        for i, (topic, seeds, candidates, grades) in enumerate(time_cases(rows, cutoff)):
            db = DatabaseService(Path(tmp) / f"case-{i}.db")
            timestamp = datetime.now().isoformat()
            load_case(db, [*seeds, *candidates], timestamp)
            with db._connect() as conn:
                conn.executemany(
                    """INSERT INTO paper_user_state(paper_id,reading_status,is_read,updated_at)
                       VALUES(?,'read',1,?)""",
                    [(s["id"], timestamp) for s in seeds],
                )
            combined = {k: " ".join(s[k] for s in seeds) for k in ("title", "match_text")}
            references = tfidf(combined, candidates)
            actual = recommend(db)
            groups[topic].append(
                {
                    "prevalence": sum(g == 2 for g in grades.values()) / len(candidates),
                    "p5": metrics(actual, grades)["p5"],
                    "hit5": metrics(actual, grades)["hit5"],
                    "tfidf_p5": metrics(references[:10], grades)["p5"],
                    "returned5": min(len(actual), 5),
                }
            )
    summary = {
        topic: {"cases": len(rows_), "metrics": summarize(rows_)} for topic, rows_ in groups.items()
    }
    return {
        "corpus": len(rows),
        "cutoff": cutoff,
        "later": sum(r["date"] >= cutoff for r in rows),
        "summary": {
            "all": {
                "categories": summary,
                "macro": summarize([g["metrics"] for g in summary.values()]),
                "pooled": summarize([item for group in groups.values() for item in group]),
            }
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--dataset", type=Path, help="Local root of https://github.com/iesl/CSFCube"
    )
    source.add_argument(
        "--library", type=Path, help="Read-only local arXiv metadata, primary category proxy"
    )
    parser.add_argument(
        "--cutoff", default="2026-01-01", help="Publication date for the library split"
    )
    parser.add_argument("--split", default="dev", choices=("dev", "test"))
    parser.add_argument(
        "--controls",
        action="store_true",
        help="Measure individual fragments, channel swaps and duplicate evidence on CSFCube",
    )
    parser.add_argument(
        "--method-questions",
        type=Path,
        help="Use a source-only CSV (query,question,note) to evaluate method questions",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.method_questions and (args.library or args.controls):
        parser.error("--method-questions requires --dataset and runs its own controls")
    results = (
        evaluate_library(args.library, args.cutoff)
        if args.library
        else evaluate(
            args.dataset, args.split, controls=args.controls, method_questions=args.method_questions
        )
    )
    if args.output:
        if args.output.suffix.lower() != ".json":
            parser.error("Use a separate .json output path")
        args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")
    print(json.dumps({k: v for k, v in results.items() if k not in {"summary", "queries"}}))
    print(json.dumps(results["summary"]["all"], indent=2))


if __name__ == "__main__":
    main()
