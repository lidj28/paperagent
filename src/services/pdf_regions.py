"""Native PDF region selection using text, vector geometry and local ink density.

Detect display objects before grouping the remaining lines into paragraphs.
Raw lines are retained for content extraction and precise selection.
All rectangles are in unrotated page coordinates (points). For a viewer apply
page.rotation_matrix before converting to display coordinates.
"""

import re
from dataclasses import dataclass
from statistics import median

import fitz

CAPTION = re.compile(
    r"^(?P<kind>fig(?:ure)?\.?|table|algorithm|图|表|算法)\s*"
    r"(?:[A-Z]\.?)?(?:\d+(?:\.\d+)*[a-z]?|[IVX]+)(?:\s*[.:：](?=\s|[^\d]|$)|\s*$|(?=\s))",
    re.I,
)
EQ_END = re.compile(r"[\(（](?:[A-Z]\.?)?\d+(?:\.\d+)*[a-z]?[\)）]\s*[.,]?$")
EQ_START = re.compile(r"^[\(（](?:[A-Z]\.?)?\d+(?:\.\d+)*[a-z]?[\)）]")
SYMBOL = re.compile(r"[=+≤≥≔∈←→∑∏∫≈≠∇√−⋅∥⊗∼∞±×∣∂⊙⊕∧∨∃∀∝⊂]")
MATH_FONT = re.compile(r"CM(?:MI|SY|EX)|Math|Symbol|MSAM|MSBM|CMM|STIX", re.I)
NUMERIC = re.compile(r"(?<!\w)[+−-]?(?:\d+[.,]?\d*|\.\d+)%?(?!\w)")
OBJECTS = {"figure", "table", "algorithm", "formula"}


def mid(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def within(b, x, y):
    return b[0] <= x <= b[2] and b[1] <= y <= b[3]


def union(boxes):
    boxes = list(boxes)
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def w(b):
    return b[2] - b[0]


def h(b):
    return b[3] - b[1]


def in_lane(b, lane):
    return b[0] >= lane[0] - 3 and b[2] <= lane[1] + 3


def same_edges(a, b, tolerance=3):
    return abs(a[0] - b[0]) < tolerance and abs(a[2] - b[2]) < tolerance


def make(kind, box, text="", **extra):
    return {"type": kind, "box": tuple(round(v, 2) for v in box), "text": text, **extra}


def caption_kind(text, bold=False):
    m = CAPTION.match(text)
    if not m:
        return ""
    prefix = m.group("kind").lower()
    if prefix.startswith(("alg", "算法")):
        return "algorithm"
    # Reject inline references, for example "Table 4 shows ...".
    if (
        m.end() != len(text)
        and m[0][-1] not in ".:："
        and prefix not in ("图", "表")
        and not (bold and re.match(r"\s+[A-Z]", text[m.end() :]))
        and not re.match(r"\s*[|丨—]", text[m.end() :])
    ):
        return ""
    return "figure" if prefix.startswith(("fig", "图")) else "table"


@dataclass
class Line:
    b: tuple
    text: str
    block: int
    size: float
    math: bool
    bold: bool
    role: str
    prose: bool

    def __post_init__(self):
        self.x, self.y = mid(self.b)


def page_lines(page):
    blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]
    result = []
    for i, block in enumerate(blocks):
        for raw in block.get("lines", []):
            spans = raw["spans"]
            text = re.sub(r"[\ud800-\udfff]", "\ufffd", "".join(s["text"] for s in spans)).strip()
            if not text or not spans:
                continue
            span = max(spans, key=lambda s: len(s["text"].strip()))
            prose = (
                len(re.findall(r"[A-Za-z]{3,}", text)) >= 5
                or len(re.findall(r"[\u4e00-\u9fff]", text)) >= 12
            )
            result.append(
                Line(
                    tuple(raw["bbox"]),
                    text,
                    i,
                    span["size"],
                    any(MATH_FONT.search(s["font"]) for s in spans) or bool(SYMBOL.search(text)),
                    bool(span["flags"] & 16),
                    caption_kind(text, bool(spans[0]["flags"] & 16)),
                    prose,
                )
            )
    return result


def graphics(page, width, height):
    ink, rules = [], []

    def put(b, is_rule=True):
        if not b or h(b) > 0.89 * height or w(b) > 0.96 * width or b[3] < 0 or b[1] > height:
            return
        if is_rule and w(b) > 0.13 * width and h(b) < 2.1:
            rules.append(b)
        if w(b) + h(b) >= 1.5:
            ink.append(b)

    for kind, rect in page.get_bboxlog():
        if kind == "fill-image":
            put(rect, False)
    for path in page.get_cdrawings():
        r = path.get("rect")
        if not r or (path["type"] == "f" and min(path.get("fill") or (0,)) > 0.975):
            continue
        put(r)
        # A single compound path may contain every row rule of a table.
        if h(r) > 2.1 and w(r) > 0.13 * width:
            for item in path["items"]:
                if (
                    item[0] == "l"
                    and abs(item[1][1] - item[2][1]) < 1
                    and abs(item[1][0] - item[2][0]) > 0.13 * width
                ):
                    y = item[1][1]
                    rules.append((min(item[1][0], item[2][0]), y, max(item[1][0], item[2][0]), y))
    return ink, sorted(set(rules), key=lambda b: b[1])


class Page:
    def __init__(self, page, visual=True):
        self.page = page
        self.visual = visual and not page.rotation
        self.W, self.H = page.cropbox.width, page.cropbox.height
        self.lines = page_lines(page)
        self.ink, self.rules = graphics(page, self.W, self.H) if self.lines else ([], [])
        body = [
            line
            for line in self.lines
            if line.prose and not line.role and w(line.b) > 0.24 * self.W
        ]
        self.em = median([line.size for line in body] or [line.size for line in self.lines] or [10])
        self.em = max(3, min(self.em, self.W / 22))
        self.c = self.W / 2
        left = sum(line.b[2] <= self.c + 1 for line in body)
        right = sum(line.b[0] >= self.c - 1 for line in body)
        across = sum(line.b[0] < self.c - 12 and line.b[2] > self.c + 12 for line in body)
        self.dual = min(left, right) >= 3 and left + right > 0.8 * across
        self.caps = [line for line in self.lines if line.role]
        self.objects = []

    def lane(self, b, prefer_half=False):
        if self.dual or prefer_half:
            if b[2] < self.c + 1:
                return (0, self.c)
            if b[0] > self.c - 1:
                return (self.c, self.W)
        return (0, self.W)

    def pad(self, b, d=1.0):
        return (max(0, b[0] - d), max(0, b[1] - d), min(self.W, b[2] + d), min(self.H, b[3] + d))

    def covered(self, b):
        return any(within(obj["box"], *mid(b)) for obj in self.objects)

    def add(self, kind, b, evidence, cap=None, pad=1.0):
        if w(b) < self.em or h(b) < 0.45 * self.em or self.covered(b):
            return
        obj = make(kind, self.pad(b, pad), evidence=evidence)
        if cap is not None:
            obj["caption"] = cap.text
            obj["anchor"] = cap.b
        self.objects.append(obj)

    def algorithms(self):
        for cap in self.caps:
            if cap.role != "algorithm":
                continue
            top = [
                r
                for r in self.rules
                if r[0] - 2 <= cap.b[0] <= r[2] and -self.em * 0.5 <= cap.b[1] - r[1] <= self.em
            ]
            if not top:
                continue
            a = top[-1]
            bottom = [r for r in self.rules if r[1] > a[1] + 3 * self.em and same_edges(a, r)]
            if bottom:
                self.add("algorithm", union([a, bottom[0]]), "title + rules", cap)

    def visual_rows(self, b):
        """Optional native rendering, no OCR. Cap the longest side to contain work."""
        scale = min(1.0, 1050 / max(self.W, self.H))
        pix = self.page.get_pixmap(
            matrix=fitz.Matrix(scale, scale),
            clip=fitz.Rect(b),
            colorspace=fitz.csGRAY,
            alpha=False,
            annots=False,
        )
        rows = pix.samples
        for y in range(pix.height):
            offset = y * pix.stride
            yield rows[offset : offset + pix.width], pix.x, (pix.y + y) / scale, scale

    def supplement_rules(self):
        # Some PDFs use font glyphs instead of vector rules. Look at pixels only
        # if a caption has no nearby matching pair of native horizontal lines.
        if not self.visual:
            return
        for cap in self.caps:
            if cap.role != "table":
                continue
            lane = self.lane(cap.b)
            close = [r for r in self.rules if in_lane(r, lane) and abs(r[1] - cap.y) < 9 * self.em]
            if any(same_edges(a, b) for i, a in enumerate(close) for b in close[i + 1 :]):
                continue
            pattern = re.compile(
                rb"[\x00-\xd7]{%d,}" % max(20, int(0.15 * min(self.W, 1050 * self.W / self.H)))
            )
            for line, x, y, scale in self.visual_rows((0, 0, self.W, self.H)):
                for m in pattern.finditer(line):
                    rule = ((x + m.start()) / scale, y, (x + m.end()) / scale, y + 1 / scale)
                    if not any(same_edges(rule, r) and abs(y - r[1]) < 2 for r in self.rules):
                        self.rules.append(rule)
            self.rules.sort(key=lambda b: b[1])
            break

    def figure_lane(self, cap):
        # The number can be split off from its caption; a single-column document
        # may also contain a floating half-column figure wrapped in prose.
        neighbors = [
            line.b
            for line in self.lines
            if line.block == cap.block and abs(line.y - cap.y) < 0.5 * self.em
        ]
        anchor = union(neighbors or [cap.b])
        # Wrap-around figures need a local gutter, which may be off-centre.
        if any(
            b[0] < self.c - 0.1 * self.W
            and b[2] > self.c + 0.1 * self.W
            and w(b) > 0.56 * self.W
            and h(b) > 2 * self.em
            and 0 < cap.y - b[3] < 3 * self.em
            for b in self.ink
        ):
            return (0, self.W)
        if w(anchor) < 0.52 * self.W and abs(mid(anchor)[0] - self.c) > 0.12 * self.W:
            margin = 0.012 * self.W
            if mid(anchor)[0] > self.c:
                return (max(0, anchor[0] - margin), self.W)
            return (0, min(self.W, anchor[2] + margin))
        half = self.lane(anchor, prefer_half=True)
        if half != (0, self.W) and any(
            in_lane(b, half) and w(b) > 0.18 * self.W and 0 < cap.y - b[3] < 4 * self.em
            for b in self.ink
        ):
            return half
        return self.lane(anchor)

    def visible_bounds(self, box):
        # Restrict an ambiguous group of clipped vector paths to visible ink.
        if not self.visual or w(box) < 1 or h(box) < 1:
            return box
        runs = re.compile(rb"[\x00-\xe0]+")
        marks = []
        for line, x, y, scale in self.visual_rows(box):
            matches = list(runs.finditer(line))
            if matches:
                marks.append(
                    (
                        (x + matches[0].start()) / scale,
                        y,
                        (x + matches[-1].end()) / scale,
                        y + 1 / scale,
                    )
                )
        return union(marks) if marks else box

    def figures(self):
        for cap in self.caps:
            if cap.role != "figure":
                continue
            lane = self.figure_lane(cap)
            end = cap.b[1]
            stop = max(
                [
                    line.b[3]
                    for line in self.lines
                    if line.b[3] < end
                    and in_lane(line.b, lane)
                    and (
                        line.role
                        or (line.prose and line.size > 0.88 * self.em and w(line.b) > 0.20 * self.W)
                        or (
                            re.match(r"^\d+\.\d+\.?(?:\s+\D|$)", line.text)
                            and line.size > 0.88 * self.em
                            and (line.b[0] < lane[0] + 0.25 * self.W or line.bold)
                        )
                        or (line.y < 0.085 * self.H and line.prose)
                    )
                ]
                + [
                    o["box"][3]
                    for o in self.objects
                    if o["box"][3] < end and in_lane(o["box"], lane)
                ]
                + [0]
            )
            if stop < 0.10 * self.H:
                stop = max(
                    [stop]
                    + [
                        r[3] + 2.1
                        for r in self.rules
                        if stop - 2 <= r[1] < 0.09 * self.H
                        and w(r) > 0.6 * self.W
                        and any(line.prose and 0 < r[1] - line.y < self.em for line in self.lines)
                    ]
                )
            marks = [
                b for b in self.ink if b[1] >= stop - 2 and b[3] <= end + 1 and in_lane(b, lane)
            ]
            if not marks:
                continue
            # Ignore running heads and thin dividers. Join only connected bands.
            candidates = [(b, True) for b in marks]
            candidates += [
                (line.b, False)
                for line in self.lines
                if stop <= line.y < end
                and line.b[3] <= end + 1
                and in_lane(line.b, lane)
                and not line.role
                and not (line.y < 0.07 * self.H and line.prose)
            ]
            start = end
            cluster, paths = [], []
            for b, is_ink in sorted(candidates, key=lambda a: -a[0][3]):
                if start - b[3] > self.em * (3.6 if not cluster else 2.5):
                    break
                start = min(start, b[1])
                cluster.append(b)
                if is_ink:
                    paths.append(b)
            if not paths:
                continue
            box = union(cluster)
            # Isolated outlying paths can extend beyond their clipping mask.
            if box[1] < 0.06 * self.H or any(
                h(b) > 3 * self.em and b[1] < box[1] + 0.5 * self.em and w(b) < w(box) * 0.55
                for b in paths
            ):
                box = self.visible_bounds(box)
            if (
                h(box) >= self.em * 2
                and w(box) > self.W * 0.10
                and (h(union(paths)) >= 1.6 * self.em or len(paths) >= 8)
            ):
                self.add("figure", box, "caption + ink + whitespace", cap)

    def figures_below_title(self):
        # Some publishers position titles above the chart. A header separated
        # by a full-width line is not competing evidence for that figure.
        for cap in self.caps:
            if cap.role != "figure":
                continue
            older = next((obj for obj in self.objects if obj.get("anchor") == cap.b), None)
            if older:
                b = older["box"]
                if b[3] > 0.105 * self.H or not any(
                    b[3] - 3 < r[1] < cap.y and w(r) > 0.6 * self.W for r in self.rules
                ):
                    continue
                self.objects.remove(older)
            lane = self.figure_lane(cap)
            if w(cap.b) < 0.4 * self.W and (cap.x < self.W * 0.36 or cap.x > self.W * 0.64):
                lane = self.lane(cap.b, prefer_half=True)
            start = cap.b[3]
            # A figure may be a typeset dialog or a listing with repeated rules.
            # A table or figure caption breaks the sequence, even at equal widths.
            limit = min(
                [line.y for line in self.caps if line.y > start and lane[0] < line.x < lane[1]]
                + [self.H]
            )
            lines = [r for r in self.rules if in_lane(r, lane) and start <= r[1] < limit]
            if lines and lines[0][1] - start < 2 * self.em:
                series = [lines[0]]
                for r in lines[1:]:
                    if r[1] - series[-1][1] > 5 * self.em:
                        break
                    if same_edges(lines[0], r):
                        series.append(r)
                if len(series) >= 4 and h(union(series)) > 4 * self.em:
                    self.add("figure", union(series), "title above + rules", cap)
                    continue
            blockers = [
                line.b[1]
                for line in self.lines
                if line.y > start
                and (
                    line.role
                    or (line.prose and line.size > 0.86 * self.em and w(line.b) > 0.18 * self.W)
                    or line.bold
                    and line.size > 1.1 * self.em
                )
                and min(line.b[2], lane[1]) - max(line.b[0], lane[0])
                > 0.5 * min(w(line.b), lane[1] - lane[0])
            ]
            end = min(blockers + [self.H])
            ink = sorted(
                [
                    b
                    for b in self.ink
                    if in_lane(b, lane)
                    and start - 1 <= b[1]
                    and b[3] <= end + 1
                    and not self.covered(b)
                ],
                key=lambda b: b[1],
            )
            edge = start
            connected = []
            for b in ink:
                if b[1] - edge > 2.6 * self.em:
                    break
                connected.append(b)
                edge = max(edge, b[3])
            if not connected:
                continue
            frame = union(connected)
            if w(frame) < 0.13 * self.W or h(frame) < 2.55 * self.em:
                continue
            labels = [
                line.b
                for line in self.lines
                if in_lane(line.b, lane)
                and not line.role
                and not line.prose
                and start < line.y < min(edge + 1.55 * self.em, end)
                and frame[0] - 6 * self.em < line.x < frame[2] + 6 * self.em
            ]
            self.add("figure", union(connected + labels), "title above + ink", cap)

    def nearby_table_caption(self, box):
        lane = self.lane(box)
        possible = []
        for line in self.caps:
            if line.role != "table" or not in_lane(line.b, lane):
                continue
            if line.b[3] <= box[1] + 1:
                gap = box[1] - line.b[3]
            elif line.b[1] >= box[3] - 1:
                gap = line.b[1] - box[3]
            else:
                continue
            if gap <= 7 * self.em:
                possible.append((gap, line))
        return min(possible, key=lambda x: x[0])[1] if possible else None

    def ruled_tables(self, require_caption=False):
        groups = []
        for r in self.rules:
            if self.covered(r):
                continue
            group = next((g for g in groups if same_edges(r, g[0], max(3, 0.62 * self.em))), None)
            if group is None:
                groups.append([r])
            elif r[1] - group[-1][1] > 1:
                group.append(r)
        for group in groups:
            # Captions and paragraphs physically between rules terminate the table.
            parts = [[group[0]]]
            for r in group[1:]:
                prev = parts[-1][-1]
                between = [
                    line
                    for line in self.lines
                    if r[0] - 3 <= line.x <= r[2] + 3 and prev[1] < line.y < r[1]
                ]
                if (
                    any(line.role for line in between)
                    or sum(
                        line.prose and len(line.text) > 35 and w(line.b) > 0.78 * w(r)
                        for line in between
                    )
                    >= 2
                ):
                    parts.append([])
                parts[-1].append(r)
            for part in parts:
                if len(part) < 2:
                    continue
                box = union(part)
                if h(box) < self.em * 2 or self.covered(box):
                    continue
                inside = [line for line in self.lines if within(box, line.x, line.y)]
                count = sum(len(NUMERIC.findall(line.text)) for line in inside)
                cap = self.nearby_table_caption(box)
                if (cap and len(inside) >= 4) or (
                    not require_caption and len(inside) >= 8 and count >= 6 and len(part) >= 3
                ):
                    self.add("table", box, "aligned rules + rows", cap)

    def group_panels(self):
        """Consecutive panel headings support one parent with selectable children."""
        pairs = []
        for obj in self.objects:
            if obj["type"] != "table":
                continue
            b = obj["box"]
            heading = next(
                (
                    line
                    for line in self.lines
                    if 0 <= b[1] - line.y < 1.75 * self.em
                    and b[0] < line.x < b[2]
                    and re.match(r"^\([a-z]\)\s+", line.text, re.I)
                ),
                None,
            )
            if heading:
                pairs.append((obj, heading))
        previous, parent = None, None
        for obj, heading in sorted(pairs, key=lambda pair: pair[0]["box"][1]):
            b = obj["box"]
            letter = heading.text[1].lower()
            if (
                previous
                and ord(letter) == ord(previous) + 1
                and same_edges(b, parent["box"], 2 * self.em)
                and 0 < b[1] - parent["box"][3] < 4 * self.em
                and not any(parent["box"][3] < c.y < b[1] and b[0] < c.x < b[2] for c in self.caps)
            ):
                parent["children"].append(make("part", union([heading.b, b]), heading.text))
                parent["box"] = union(c["box"] for c in parent["children"])
                parent["evidence"] = "consecutive panel titles + rules"
                self.objects.remove(obj)
            elif letter == "a":
                parent = obj
                parent["children"] = [make("part", union([heading.b, b]), heading.text)]
            else:
                parent = None
            previous = letter if parent else None
        for obj in self.objects:
            if len(obj.get("children", [])) == 1:
                del obj["children"]

    def sparse_tables(self):
        # Repeated cell alignments. Right edges matter for numeric columns.
        lanes = [(0, self.c), (self.c, self.W)] if self.dual else [(0, self.W)]

        def valid(row):
            return (
                len(row) >= 3
                and sum(bool(NUMERIC.search(line.text)) for line in row) >= 2
                and not any(line.prose or line.role for line in row)
            )

        def align(a, b):
            return sum(
                any(
                    min(abs(x.b[0] - y.b[0]), abs(x.x - y.x), abs(x.b[2] - y.b[2])) < 0.5 * self.em
                    for y in b
                )
                for x in a
            )

        for lane in lanes:
            rows = []
            for line in sorted(
                (line for line in self.lines if in_lane(line.b, lane) and not self.covered(line.b)),
                key=lambda line: line.y,
            ):
                if not rows or line.y - rows[-1][0].y > 0.36 * self.em:
                    rows.append([])
                rows[-1].append(line)
            for row in rows:
                row.sort(key=lambda line: line.x)
            i = 0
            while i < len(rows):
                if not valid(rows[i]):
                    i += 1
                    continue
                j = i + 1
                while (
                    j < len(rows)
                    and valid(rows[j])
                    and rows[j][0].y - rows[j - 1][0].y < 1.95 * self.em
                    and align(rows[j], rows[i]) >= 3
                ):
                    j += 1
                if j - i >= 3:
                    start = i
                    if (
                        i
                        and len(rows[i - 1]) >= 2
                        and rows[i][0].y - rows[i - 1][0].y <= self.em * 2.3
                        and not any(line.prose or line.role for line in rows[i - 1])
                    ):
                        start -= 1
                    b = union(line.b for row in rows[start:j] for line in row)
                    rules = [
                        r for r in self.rules if b[1] - 2 < r[1] < b[3] + 3 and same_edges(r, b, 12)
                    ]
                    if w(b) > 0.22 * self.W:
                        self.add(
                            "table",
                            union([b] + rules),
                            "repeated numeric columns",
                            self.nearby_table_caption(b),
                        )
                i = j

    def equations(self):
        def body_line(line):
            # A standalone relation can contain many multi-letter identifiers.
            if (
                line.prose
                and line.math
                and re.match(r"^\s*[\w{}^∥.]+\s*(?:[=≈≔≡≤≥∝]|:=)", line.text)
            ):
                return False
            return line.prose

        tags = []
        for line in self.lines:
            if line.role or line.prose or self.covered(line.b):
                continue
            lane = self.lane(line.b)
            extent = lane[1] - lane[0]
            if (EQ_END.search(line.text) and line.b[2] > lane[0] + 0.70 * extent) or (
                EQ_START.search(line.text) and line.b[0] < lane[0] + 0.3 * extent
            ):
                tags.append((line, lane))
        for tag, lane in tags:
            if self.covered(tag.b):
                continue
            y = tag.y
            em = self.em
            lower = max(
                [y - 1.38 * em]
                + [(y + line.y) / 2 for line, g in tags if g == lane and line.y < y - 0.4 * em]
            )
            upper = min(
                [y + 1.38 * em]
                + [(y + line.y) / 2 for line, g in tags if g == lane and line.y > y + 0.4 * em]
            )
            parts = [
                line
                for line in self.lines
                if lower < line.y < upper
                and in_lane(line.b, lane)
                and not body_line(line)
                and not line.role
                and (
                    abs(line.y - y) < 0.58 * em
                    or line.math
                    or (len(line.text.strip()) <= 6 and not re.search(r"[A-Za-z]{4,}", line.text))
                )
            ]
            if not any(line.math for line in parts) or any(
                body_line(line) and abs(line.y - y) < em * 0.53 and in_lane(line.b, lane)
                for line in self.lines
            ):
                continue
            eq = union(line.b for line in parts)
            # For a multi-line derivation, extend across close aligned math rows,
            # stopping at prose, another number, or a column boundary.
            neighbors = [
                line for line in self.lines if in_lane(line.b, lane) and abs(line.y - y) < 7.5 * em
            ]
            above = max(
                [
                    line.b[3]
                    for line in neighbors
                    if line.y < lower
                    and (
                        body_line(line) or line.role or (line, lane) in tags or self.covered(line.b)
                    )
                ]
                + [0]
            )
            below = min(
                [
                    line.b[1]
                    for line in neighbors
                    if line.y > upper
                    and (
                        body_line(line) or line.role or (line, lane) in tags or self.covered(line.b)
                    )
                ]
                + [self.H]
            )
            fragments = {}
            blocked = set()
            for line in neighbors:
                if (
                    body_line(line)
                    or line.role
                    or (
                        re.search(r"\b[A-Za-z]{4,}\b", line.text)
                        and not re.search(r"[=∈∥]|(?:arg|log|lim|exp)\b", line.text)
                    )
                ):
                    blocked.add(line.block)
                elif above < line.y < below:
                    fragments.setdefault(line.block, []).append(line)
            candidates = [
                union(v.b for v in group)
                for k, group in fragments.items()
                if k not in blocked and any(v.math for v in group)
            ]
            for _ in range(6):
                linked = [
                    b
                    for b in candidates
                    if b[0] < eq[2] + em
                    and b[2] > eq[0] - em
                    and b[1] < eq[3] + 0.64 * em
                    and b[3] > eq[1] - 0.64 * em
                ]
                extended = union([eq] + linked)
                if extended == eq:
                    break
                eq = extended
            if w(eq) < 0.14 * (lane[1] - lane[0]):
                continue
            edges = [
                r
                for r in self.rules
                if lower - 0.1 * em <= r[1] <= upper + 0.1 * em
                and eq[0] - em <= r[0]
                and r[2] <= eq[2] + em
            ]
            self.add("formula", union([eq] + edges), "equation tag + same column", pad=em * 0.12)

    def displays(self):
        # A weak display proposal requires alignment, math and no surrounding
        # sentence on this baseline. It never overwrites a numbered object.
        relation = re.compile(r"[=≔≈≡≤≥∝∼∈→∑∫]")
        for line in self.lines:
            if (
                line.role
                or line.prose
                or not line.math
                or self.covered(line.b)
                or (not relation.search(line.text) and len(SYMBOL.findall(line.text)) < 2)
            ):
                continue
            lane = self.lane(line.b)
            extent = lane[1] - lane[0]
            on_line = [
                v for v in self.lines if abs(v.y - line.y) <= 0.53 * self.em and in_lane(v.b, lane)
            ]
            if any(v.prose or v.role or self.covered(v.b) for v in on_line):
                continue
            math_run = (
                sum(v.math for v in on_line) >= 2
                and sum(len(SYMBOL.findall(v.text)) for v in on_line) >= 3
            )
            if not math_run and any(
                re.search(r"\b[A-Za-z]{5,}\b(?!\s*(?:[:=≔]|[(){}]))", v.text) for v in on_line
            ):
                continue
            if not math_run and any(
                len(re.findall(r"[A-Za-z]{3,}", v.text)) >= 3
                and not re.search(r"\b(?:arg|log|exp|sin|cos)\b", v.text)
                for v in on_line
            ):
                continue
            base = union(v.b for v in on_line)
            if (
                abs(mid(base)[0] - sum(lane) / 2) > 0.10 * extent
                or w(base) > 0.8 * extent
                or w(base) < self.em
            ):
                continue
            if w(base) < 0.085 * extent and not re.search(r"[=≈≡∝]", line.text):
                continue
            other = [
                v
                for v in self.lines
                if in_lane(v.b, lane)
                and abs(v.y - line.y) < 1.60 * self.em
                and not v.prose
                and not v.role
                and (v.math or len(v.text) <= 3)
                and v.b[0] > base[0] - 3 * self.em
                and v.b[2] < base[2] + 3 * self.em
                and not self.covered(v.b)
            ]
            box = union([base] + [v.b for v in other])
            if abs(mid(box)[0] - sum(lane) / 2) > 0.072 * extent:
                continue
            if any(v.prose and in_lane(v.b, lane) and box[1] < v.y < box[3] for v in self.lines):
                continue
            if (
                any(re.search(r"\b[A-Za-z]{5,}\b", v.text) for v in on_line)
                and sum(v.prose and same_edges(v.b, box, 0.9 * self.em) for v in self.lines) >= 2
            ):
                continue
            # Keep a continuation starting with a binary operator or a short
            # underbrace annotation; two independent displays stay separate.
            below = [
                v
                for v in self.lines
                if box[3] < v.y < box[3] + 3.45 * self.em
                and in_lane(v.b, lane)
                and box[0] - self.em < v.x < box[2] + self.em
            ]
            edge = min([v.b[1] for v in below if v.prose or v.role or self.covered(v.b)] + [self.H])
            linked = [v for v in below if v.y < edge and v.math]
            if linked and any(
                re.match(r"^(?:[+−×]|:=)", v.text) and v.y < box[3] + 2.25 * self.em for v in linked
            ):
                box = union([box] + [v.b for v in linked])
            self.add("formula", box, "centered display + relation", pad=0.14 * self.em)

    def prose(self):
        # Unmodified lines stay available through the detail gesture.
        detail = [make("line", line.b, line.text) for line in self.lines]
        groups = []
        for line in self.lines:
            if self.covered(line.b):
                continue
            if groups:
                prev = groups[-1][-1]
                lane = self.lane(line.b)
                delta = line.b[1] - prev.b[3]
                breaks = (
                    line.block != prev.block
                    or line.role
                    or delta > 0.43 * self.em
                    or line.y < prev.y - self.em
                    or not in_lane(prev.b, lane)
                    or (
                        delta > -0.28 * self.em
                        and prev.text.endswith((".", "。"))
                        and (
                            line.b[2] - prev.b[2] > 2 * self.em
                            or line.b[0] - prev.b[0] > 0.81 * self.em
                        )
                        and len(prev.text) > 3
                    )
                )
            if not groups or breaks:
                groups.append([])
            groups[-1].append(line)
        # Wide leading can cause the PDF extractor to return one block per
        # line. Learn it from long lines before joining matching neighbors.
        long_rows = [
            union(line.b for line in group)
            for group in groups
            if not group[0].role and h(union(line.b for line in group)) < 1.6 * self.em
        ]
        steps = [
            mid(b)[1] - mid(a)[1]
            for a, b in zip(long_rows, long_rows[1:], strict=False)
            if w(a) > 0.55 * self.W and 1.15 * self.em < mid(b)[1] - mid(a)[1] < 2.4 * self.em
        ]
        if len(steps) >= 4 and median(steps) > 1.38 * self.em and not self.dual:
            leading = median(steps)
            merged = []
            for group in groups:
                if merged:
                    prev = union(
                        line.b
                        for line in merged[-1]
                        if abs(line.y - merged[-1][-1].y) < 0.5 * self.em
                    )
                    curr = union(line.b for line in group)
                    if (
                        abs(group[0].y - merged[-1][-1].y - leading) < 0.25 * self.em
                        and w(prev) > 0.55 * self.W
                        and abs(prev[0] - curr[0]) < 2.5 * self.em
                        and not group[0].role
                        and not group[0].text.startswith(("•", "▪"))
                        and not merged[-1][0].role
                    ):
                        merged[-1].extend(group)
                        continue
                merged.append(group)
            groups = merged
        texts = []
        for group in groups:
            b = union(line.b for line in group)
            s = " ".join(line.text for line in group)
            texts.append(make("caption" if group[0].role else "text", b, s))
            if group[0].role:
                for obj in self.objects:
                    if obj.get("anchor") == group[0].b:
                        obj["caption"] = s
                        obj["anchor"] = b
        return detail + texts

    def extract(self):
        if not self.lines:
            # A full-page scan has no usable anchors. Leave OCR to an opt-in model.
            return []
        self.algorithms()
        self.supplement_rules()
        self.ruled_tables(require_caption=True)
        self.figures()
        self.figures_below_title()
        self.ruled_tables()
        self.sparse_tables()
        self.group_panels()
        self.equations()
        self.displays()
        return self.prose() + self.objects


def detect(page, visual=True):
    return Page(page, visual=visual).extract()


def pick(regions, x, y, detail=False, granularity="object"):
    """Use the full object by default and preserve an explicit text-line mode."""
    if granularity == "part" and not detail:
        part = next(
            (v for r in reversed(regions) for v in r.get("children", []) if within(v["box"], x, y)),
            None,
        )
        if part:
            return part
    return next(
        (
            r
            for r in reversed(regions)
            if (r["type"] == "line") == detail and within(r["box"], x, y)
        ),
        None,
    )


def region_content(region, lines):
    """Return original selectable text, keeping cells of one table row together."""
    if region["type"] == "figure" and region.get("caption"):
        return region["caption"]
    if region["text"] and region["type"] != "part":
        return region["text"]

    inside = [line for line in lines if within(region["box"], *mid(line["box"]))]
    rows = []
    for line in sorted(inside, key=lambda item: mid(item["box"])[1]):
        box = line["box"]
        if rows:
            prev = rows[-1][0]["box"]
            if mid(box)[1] - mid(prev)[1] <= 0.35 * max(h(box), h(prev)):
                rows[-1].append(line)
                continue
        rows.append([line])

    joiner = "\t" if region["type"] in ("table", "part") else " "
    text = "\n".join(
        joiner.join(cell["text"] for cell in sorted(row, key=lambda v: v["box"][0])) for row in rows
    )
    return text or region.get("caption", "")


def viewer_regions(page):
    """Yield clickable regions in the rotated, cropped coordinate space of PDF.js."""
    regions = detect(page)
    lines = [r for r in regions if r["type"] == "line"]
    matrix, bounds = page.rotation_matrix, page.rect

    def normalize(box):
        rect = (fitz.Rect(box) * matrix) & bounds
        if rect.is_empty or not rect.is_valid or rect.is_infinite:
            return None
        # Round endpoints before subtracting, so the right/bottom edges stay in bounds.
        left, top = round(rect.x0 / bounds.width, 5), round(rect.y0 / bounds.height, 5)
        right, bottom = round(rect.x1 / bounds.width, 5), round(rect.y1 / bounds.height, 5)
        if right > left and bottom > top:
            return {"x": left, "y": top, "w": round(right - left, 5), "h": round(bottom - top, 5)}
        return None

    for region in regions:
        if region["type"] == "line":
            continue
        bbox = normalize(region["box"])
        if not bbox:
            continue
        meta = {k: region[k] for k in ("caption", "evidence") if region.get(k)}
        if region.get("children"):
            meta["parts"] = [
                {"bbox": part_box, "content": region_content(part, lines)}
                for part in region["children"]
                if (part_box := normalize(part["box"]))
            ]
        yield region["type"], bbox, region_content(region, lines), meta
