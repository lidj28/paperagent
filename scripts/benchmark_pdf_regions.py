"""Offline PDF reader benchmark. Run with python -m scripts.benchmark_pdf_regions.

Only local, upright PDFs are used. --baseline executes the viewer_regions
function from a trusted local copy of pdf_regions.py in the same interpreter.
No OCR models, server, database, or downloaded documents are needed by CI.
"""

import argparse
import hashlib
import json
import math
import random
import runpy
import statistics
import time
from pathlib import Path
from unittest.mock import patch

import fitz

from src.services import pdf_regions
from src.services.pdf_structure import PDFStructureService

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests" / "fixtures" / "pdf_region_cases.json"


def overlap(a, b):
    left, right = fitz.Rect(a), fitz.Rect(b)
    area = (left & right).get_area()
    return area / max(1e-8, left.get_area() + right.get_area() - area)


def score(case, elements):
    """Map the production coordinates back to the annotation image first."""
    width, height = case["width"], case["height"]
    regions = []
    for item in elements:
        b = item.bbox
        box = (
            b["x"] * width,
            b["y"] * height,
            (b["x"] + b["w"]) * width,
            (b["y"] + b["h"]) * height,
        )
        regions.append({"type": item.type, "box": tuple(round(v, 2) for v in box)})

    def evaluate(kind, label, points, expected=None):
        wanted = "text" if kind in {"control", "paragraph"} else kind
        values, hits = [], []
        for x, y in points:
            region = pdf_regions.pick(regions, x, y)
            hits.append(region["type"] if region else None)
            if not region or region["type"] != wanted:
                values.append(0)
            else:
                values.append(overlap(region["box"], expected) if expected else 1)
        minimum = min(values)
        return {
            "kind": kind,
            "label": label,
            "hits": hits,
            "iou": round(minimum, 4) if expected else None,
            "pass70": minimum >= 0.7,
            "pass85": minimum >= 0.85,
        }

    for label, box in case["targets"].items():
        kind = label.split()[0]
        if kind == "display":
            kind = "formula"
        x0, y0, x1, y1 = box
        points = [(x0 + (x1 - x0) * fraction, (y0 + y1) / 2) for fraction in (0.2, 0.5, 0.8)]
        yield evaluate(kind, label, points, box)
    for i, pt in enumerate(case["control"], 1):
        yield evaluate("control", f"body {i}", [pt])
    for i, box in enumerate(case["paragraphs"], 1):
        yield evaluate("paragraph", f"paragraph {i}", [pdf_regions.mid(box)], box)


def summarize(pages, key):
    times = sorted(statistics.median(p[key]["ms"]) for p in pages)
    rows = [row for page in pages for row in page[key]["scores"]]
    counts = {}
    for kind in ("objects", "formula", "table", "figure", "algorithm", "paragraph", "control"):
        targets = pdf_regions.OBJECTS if kind == "objects" else {kind}
        selected = [r for r in rows if r["kind"] in targets]
        if selected:
            counts[kind] = {
                "total": len(selected),
                "pass70": sum(r["pass70"] for r in selected),
                "pass85": sum(r["pass85"] for r in selected),
            }
    return {
        "pages": len(times),
        "p50_ms": round(statistics.median(times), 3),
        "p90_ms": round(times[math.ceil(len(times) * 0.90) - 1], 3),
        "p95_ms": round(times[math.ceil(len(times) * 0.95) - 1], 3),
        "mean_ms": round(statistics.mean(times), 3),
        "counts": counts,
    }


def run(cases, directory, repeat, baseline):
    service = PDFStructureService()
    methods = {}
    if baseline:
        methods["before"] = runpy.run_path(str(baseline))["viewer_regions"]
    methods["after"] = pdf_regions.viewer_regions
    random.Random(20261224).shuffle(cases)
    results = []
    for index, case in enumerate(cases):
        path = directory / f"arxiv_{case['id']}.pdf"
        item = {k: case[k] for k in ("id", "page", "group")}
        for key in methods:
            item[key] = {"ms": []}
        for iteration in range(repeat):
            order = list(methods)
            if (index + iteration) % 2:
                order.reverse()
            for key in order:
                with patch.object(pdf_regions, "viewer_regions", methods[key]):
                    start = time.perf_counter_ns()
                    result = service.extract_pages(
                        path, "offline-regions", [case["page"]], method="native"
                    )
                    elapsed = (time.perf_counter_ns() - start) / 1_000_000
                if result.parse_method != "native" or case["page"] > result.page_count:
                    raise RuntimeError(
                        f"Could not parse {path.name} page {case['page']} with native"
                    )
                item[key]["ms"].append(elapsed)
                if not iteration:
                    item[key]["scores"] = list(score(case, result.elements))
        results.append(item)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path, default=ROOT / "data" / "pdfs" / "arxiv")
    parser.add_argument(
        "--group", action="append", help="Repeat this option to select multiple groups"
    )
    parser.add_argument("--baseline", type=Path, help="Trusted local pdf_regions.py to execute")
    parser.add_argument("--repeat", type=int, default=4)
    parser.add_argument(
        "--output", type=Path, help="Write scores and timing samples, without paper text"
    )
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    cases = json.loads(CASES.read_text(encoding="utf8"))
    groups = {c["group"] for c in cases}
    if args.group:
        if set(args.group) - groups:
            parser.error(f"Unknown group. Choose from {sorted(groups)}")
        cases = [c for c in cases if c["group"] in args.group]
    missing = {c["id"] for c in cases if not (args.pdf_dir / f"arxiv_{c['id']}.pdf").is_file()}
    if missing:
        parser.error(
            f"Missing {len(missing)} local PDFs in {args.pdf_dir} including {min(missing)}"
        )
    files = {"after": Path(pdf_regions.__file__)}
    if args.baseline:
        files["before"] = args.baseline
    pages = run(cases, args.pdf_dir, args.repeat, args.baseline)
    summaries = {}
    for group in ["all", *sorted({p["group"] for p in pages})]:
        subset = [p for p in pages if group == "all" or p["group"] == group]
        summaries[group] = {k: summarize(subset, k) for k in files}
    print(json.dumps(summaries["all"], indent=2))
    if args.output:
        data = {
            "pymupdf": fitz.VersionBind,
            "repeat": args.repeat,
            "sha256": {k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in files.items()},
            "summary": summaries,
            "pages": pages,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(data, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
