"""Keep the offline reader benchmark independent of paper downloads."""

import json
from types import SimpleNamespace

from scripts.benchmark_pdf_regions import CASES, score


def test_region_labels_are_unique_and_in_bounds():
    cases = json.loads(CASES.read_text(encoding="utf8"))
    assert len({(c["id"], c["page"]) for c in cases}) == len(cases)
    for c in cases:
        assert c["page"] >= 1
        for x, y in c["control"]:
            assert 0 <= x <= c["width"] and 0 <= y <= c["height"]
        for left, top, right, bottom in [*c["targets"].values(), *c["paragraphs"]]:
            assert 0 <= left < right <= c["width"]
            assert 0 <= top < bottom <= c["height"]


def test_all_three_clicks_need_correct_type_and_overlap():
    case = {
        "width": 600,
        "height": 800,
        "targets": {"table 1": [60, 80, 540, 240]},
        "control": [],
        "paragraphs": [],
    }
    table = SimpleNamespace(type="table", bbox={"x": 0.1, "y": 0.1, "w": 0.8, "h": 0.2})
    assert next(score(case, [table]))["iou"] == 1
    # Only the leftmost click is obstructed. A best-box metric would miss this.
    figure = SimpleNamespace(type="figure", bbox={"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2})
    assert next(score(case, [table, figure]))["iou"] == 0
    table.bbox["h"] = 0.4
    assert next(score(case, [table]))["iou"] == 0.5
