"""Read-only MIR method citation evaluation. No text or data is downloaded.

Use the author's dev_chronological_df.csv and test_chronological_df.csv from
https://github.com/Anikethh/Methodology-Inspiration-Retrieval. This is an
abstract-to-abstract adaptation, not a reproduction of the MIR leaderboard.
"""

import argparse
import csv
import hashlib
import json
import re
import tempfile
from collections import defaultdict
from pathlib import Path

from scripts.benchmark_research_memory import load_reading, recommend, summarize, tfidf
from scripts.prepare_mir_abstracts import missing_ids
from src.services.database import DatabaseService
from src.services.research_interests import remember_selection
from src.services.research_similarity import selection_key


def abstract_id(text):
    normalized = " ".join(re.findall(r"\w+", text.casefold()))
    return hashlib.sha256(normalized.encode("utf8")).hexdigest()[:24]


def cases(rows, excluded=()):
    """Union positive labels across mentions. Candidate order and IDs carry no citation metadata."""
    excluded = set(excluded)
    queries = {}
    corpus = {}
    gold = defaultdict(set)
    for row in rows:
        src = row["citing_paper_abstracts"].strip()
        target = row["cited_paper_abstracts"].strip()
        if len(target) < 120:
            continue
        cid = abstract_id(target)
        corpus.setdefault(cid, {"id": cid, "title": "", "match_text": target[:2400]})
        if len(src) < 120:
            continue
        qid = abstract_id(src)
        if qid in excluded or cid == qid:
            continue
        queries.setdefault(qid, {"id": qid, "title": "", "match_text": src[:2400]})
        if row["inspirational"] == "1":
            gold[qid].add(cid)
    candidates = sorted(corpus.values(), key=lambda c: c["id"])
    for qid in sorted(gold):
        yield queries[qid], [c for c in candidates if c["id"] != qid], gold[qid]


def augmented_cases(rows, abstracts, excluded):
    """Four label-blind pools sized for the production 1500-paper window.

    The augmented CSV also embeds the original training rows. Use only
    previously missing arXiv sources, including negatives while building pools.
    """
    wanted = set(missing_ids(rows))
    if any(len(abstracts.get(key, "").strip()) < 120 for key in wanted):
        raise ValueError("The arXiv cache is missing source abstracts")
    groups = defaultdict(list)
    for row in rows:
        key = row["citing_paper_id"]
        if key not in wanted or row["citing_paper_abstracts"].strip():
            continue
        src = abstracts[key].strip()
        target = row["cited_paper_abstracts"].strip()
        qid = abstract_id(src)
        if qid in excluded or len(target) < 120 or qid == abstract_id(target):
            continue
        groups[qid].append(
            {
                "citing_paper_abstracts": src,
                "cited_paper_abstracts": target,
                "inspirational": row["inspirational"],
            }
        )
    order = sorted(groups)
    for i in range(4):
        yield from cases(item for qid in order[i::4] for item in groups[qid])


def fusion_summary(results):
    """Separate genuine second passages from the same sentence saved twice."""
    report = {}
    for distinct, name in [(True, "distinct"), (False, "repeated")]:
        group = [row["metrics"] for row in results if row["distinct_passages"] == distinct]
        if not group:
            continue
        methods = ("selection_only", "note_only", "read_both")
        entry = {
            "queries": len(group),
            "recall5": summarize([{k: item[k]["recall5"] for k in methods} for item in group]),
        }
        for k, label in [("selection_only", "vs_selection"), ("note_only", "vs_note")]:
            delta = [item["read_both"]["recall5"] - item[k]["recall5"] for item in group]
            entry[label] = {
                "better": sum(v > 0 for v in delta),
                "same": delta.count(0),
                "worse": sum(v < 0 for v in delta),
            }
        report[name] = entry
    return report


def retrieval_metrics(ranked, positives):
    if not positives or len(ranked) != len(set(ranked)):
        raise ValueError("Expected a non-empty reference set and a ranking without duplicates")
    ranks = [i for i, k in enumerate(ranked[:10], 1) if k in positives]
    top = sum(rank <= 5 for rank in ranks)
    return {
        "recall5": top / len(positives),
        "hit5": int(top > 0),
        "mrr10": 1 / ranks[0] if ranks else 0,
        "recall10": len(ranks) / len(positives),
    }


def passages(text):
    """Fixed source-only sentence selection for paired old/new comparisons."""
    sentences = re.split(r"(?<=[.?!])\s+", text.strip())
    explicit = [
        s
        for s in sentences
        if re.search(
            r"\b(?:we (?:propose|apply|present|introduce|use|develop|design|train|build|learn|construct|employ)|our (?:method|approach|model|system|framework|algorithm))\b",
            s,
            re.I,
        )
    ]
    picked = explicit or sentences
    return picked[0], picked[1] if len(picked) > 1 else picked[0]


def rankings(db, source, candidates, *, controls=False):
    sid = load_reading(db, source, candidates)
    ranks = {"tfidf": tfidf(source, candidates)[:10], "read": recommend(db)}
    quote, note = passages(source["match_text"])
    if controls:
        db.update_paper_user_state(source["id"], {"notes": note})
        ranks["note_only"] = recommend(db)
        db.update_paper_user_state(source["id"], {"notes": ""})
    remember_selection(db, sid, 1, "explain", quote)
    if controls:
        ranks["selection_only"] = recommend(db)
    db.update_paper_user_state(source["id"], {"notes": note})
    ranks["read_both"] = recommend(db)
    return ranks


def read_split(folder, split):
    with (folder / (split + "_chronological_df.csv")).open(
        "r", encoding="utf-8-sig", newline=""
    ) as f:
        return list(csv.DictReader(f))


def evaluate(folder, split, csfcube=None, *, controls=False, abstracts=None):
    excluded = set()
    if split == "test":
        excluded.update(abstract_id(r["citing_paper_abstracts"]) for r in read_split(folder, "dev"))
    if split in ("train", "augmented"):
        # This earlier publication window is an additional evaluation only.
        # No paper that appeared on either side of later tasks can be a seed.
        for later in ("dev", "test", "train") if split == "augmented" else ("dev", "test"):
            excluded.update(
                abstract_id(row[col])
                for row in read_split(folder, later)
                for col in ("citing_paper_abstracts", "cited_paper_abstracts")
            )
    if csfcube:
        with (csfcube / "abstracts-csfcube-preds.jsonl").open(encoding="utf8") as f:
            excluded.update(
                abstract_id(" ".join(json.loads(line)["abstract"])) for line in f if line.strip()
            )
    results = []
    if split == "augmented":
        if not abstracts:
            raise ValueError("The augmented split requires --abstracts")
        with (folder / "augmented_train_chronological.csv").open(
            encoding="utf-8-sig", newline=""
        ) as f:
            rows = list(csv.DictReader(f))
        queries = augmented_cases(rows, json.loads(abstracts.read_text(encoding="utf8")), excluded)
    else:
        rows = read_split(folder, split)
        queries = cases(rows, excluded)
    for i, (source, pool, positives) in enumerate(queries):
        with tempfile.TemporaryDirectory() as tmp:
            if len(pool) > 1500:
                raise ValueError("This corpus exceeds the production candidate window")
            db = DatabaseService(Path(tmp) / f"test-{i}.db")
            ranked = rankings(db, source, pool, controls=controls)
            results.append(
                {
                    "id": source["id"],
                    "positives": len(positives),
                    "pool": len(pool),
                    "metrics": {k: retrieval_metrics(ids, positives) for k, ids in ranked.items()},
                }
            )
            if controls:
                quote, note = passages(source["match_text"])
                results[-1]["distinct_passages"] = selection_key(quote) != selection_key(note)
    if not results:
        raise ValueError("No eligible queries")
    return {
        "split": split,
        "rows": len(rows),
        "queries": len(results),
        "positives": sum(row["positives"] for row in results),
        "pool_range": [min(r["pool"] for r in results), max(r["pool"] for r in results)],
        "summary": {
            m: summarize([r["metrics"][m] for r in results]) for m in results[0]["metrics"]
        },
        "details": results,
        **({"fusion": fusion_summary(results)} if controls else {}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mir", type=Path, required=True)
    parser.add_argument(
        "--split",
        choices=("dev", "test", "train", "augmented"),
        default="dev",
        help="Select an evaluation window. No model is fitted, including on train.",
    )
    parser.add_argument(
        "--csfcube", type=Path, help="Exclude matching CSFCube abstracts from queries"
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--abstracts", type=Path, help="Offline arXiv cache from scripts.prepare_mir_abstracts"
    )
    parser.add_argument(
        "--controls", action="store_true", help="Also rank each of the two passages on its own."
    )
    args = parser.parse_args()
    if args.output and (args.output.suffix.lower() != ".json" or args.output.exists()):
        parser.error("Choose a new .json file")
    if bool(args.abstracts) != (args.split == "augmented"):
        parser.error("--abstracts is required and only supported for the augmented split")
    report = evaluate(
        args.mir, args.split, args.csfcube, controls=args.controls, abstracts=args.abstracts
    )
    if args.output:
        with args.output.open("x", encoding="utf8") as f:
            json.dump(report, f, indent=2)
    print(json.dumps({k: v for k, v in report.items() if k != "details"}, indent=2))


if __name__ == "__main__":
    main()
