"""Paper matching for local discovery. Only return terms also found in the candidate."""

import math
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass

# Do not form phrases by joining words on opposite sides of a connector.
_SKIP = set(
    """
about across after against also among and another approach approaches are as at based be
been before being between both but by can compared could current demonstrate despite do does
each effective empirical existing experiments experimental first for from further has have
here how however if improve improved improving in including into introduce is it its may
method methods more moreover most new not of on only or other our out over paper performance
previous propose proposed recent research result results show shows significant still study
such than that the their these they this through thus to under use used using various
via we well when which while will with without work works yet you
""".split()
)
# A broad term can participate in a distinctive phrase, e.g. reinforcement learning.
_BROAD = set(
    """
abstract accuracy analysis applications aware beyond case existing general long short approach benchmark benchmarks challenges complex
data datasets deep different efficient evaluation evidence example figure framework general
generation high information large language learning level local low many multiple model models
multi novel number order problem quality real same several state system systems table tables task tasks
training two understanding using
""".split()
)
_HAN_STOP = set(
    "研究 如何 方法 提出 结果 分析 我们 实验 是否 问题 可以 论文 一种 模型 数据".split()
)
_TOKEN = re.compile(r"[a-z][a-z0-9]*|[\u3400-\u9fff]+|[.]")
_SPLIT = re.compile(r"[^\w+#.]+|_")
_LABELS = {
    "project": "课题",
    "question": "待验证问题",
    "note": "笔记",
    "excerpt": "摘录",
    "finding": "分析结论",
}


def _normal(text):
    return _SPLIT.sub(" ", unicodedata.normalize("NFKC", text).casefold()).strip()


def _terms(text):
    tokens = set()
    prev = ""
    for word in _TOKEN.findall(text):
        if not word.isascii():
            prev = ""
            # Chinese does not require spaces. Do not match a pair of arbitrary
            # overlapping characters in a long sentence as independent concepts.
            if len(word) == 2 and word not in _HAN_STOP:
                tokens.add(word)
            for n in (3, 4):
                tokens.update(word[i : i + n] for i in range(len(word) - n + 1))
        elif len(word) < 3 or word in _SKIP:
            prev = ""
        else:
            if prev:
                tokens.add(prev + " " + word)
            if word not in _BROAD:
                tokens.add(word)
            prev = word
    return tokens


def _keyword(text):
    normalized = _normal(text)
    if not normalized:
        return None
    left = r"(?<![a-z0-9])" if normalized[0].isascii() else ""
    plural = "s?" if re.search(r"[a-z]{2}[a-rt-z]$", normalized) else ""
    right = r"(?![a-z0-9])" if normalized[-1].isascii() else ""
    return re.compile(left + re.escape(normalized) + plural + right)


@dataclass
class Match:
    score: float
    details: dict
    reason: str


def _strength(term, frequency, count, focus, in_paper_title):
    # Document frequency is computed on this shortlist, so no persistent index or
    # external embedding call is needed. Tiny libraries lack stable frequency estimates.
    phrase = " " in term or not term.isascii()
    if count >= 20 and frequency / count > (0.2 if phrase else 0.13):
        return 0
    rarity = min(1, math.log((count + 1) / (frequency + 1)) / 4) if count >= 20 else 0.65
    if phrase:
        return (
            0.34 + 0.13 * rarity + 0.17 * (focus > 0) + 0.12 * (focus > 1) + 0.15 * in_paper_title
        )
    if not focus and not in_paper_title:
        return 0
    if len(term) < 4 and not (focus and in_paper_title):
        return 0
    return 0.12 + 0.18 * rarity + 0.14 * (focus > 0) + 0.08 * (focus > 1) + 0.12 * in_paper_title


class ResearchMatcher:
    """Use one source per match. Weak terms from unrelated notes cannot add up."""

    def __init__(self, project, records):
        self.project = project
        self.keywords = [
            (word, pattern) for word in project["keywords"] if (pattern := _keyword(word))
        ]
        self.sources = [
            *records,
            {
                "kind": "project",
                "id": None,
                "page": None,
                "title": project["name"],
                "body": project["question"],
                "quote": "",
            },
        ]
        self.index = defaultdict(list)
        self.keyword_sources = {}
        for i, source in enumerate(self.sources):
            title = _terms(_normal(source["title"]))
            personal = _terms(_normal(source["body"]))
            quote = _terms(_normal(source["quote"]))
            if source["id"]:
                # Explicit matches remain traceable in a specialized library where
                # every paper may mention the same term. Prefer the latest excerpt.
                text = _normal(source["quote"] + " . " + source["body"])
                for word, pattern in self.keywords:
                    if word not in self.keyword_sources and pattern.search(text):
                        self.keyword_sources[word] = i
            for term in title | personal | quote:
                # Reader-authored questions and repeated title terms carry more
                # information than a phrase appearing once in a long excerpt.
                focus = (
                    2
                    if term in personal or (term in title and term in quote)
                    else int(term in title)
                )
                self.index[term].append((i, focus))

    def match_all(self, papers):
        frequency = Counter()
        features = []
        for paper in papers:
            title = _normal(paper["title"])
            summary = _normal(paper.get("match_text") or "")
            topics = _normal(" ".join(str(t) for t in paper.get("topics") or []))
            text = title + " . " + summary + " . " + topics
            explicit = [word for word, pattern in self.keywords if pattern.search(text)]
            headline = _terms(title)
            shared = self.index.keys() & (headline | _terms(summary))
            if shared or explicit:
                features.append((paper["id"], explicit, headline, shared))
                frequency.update(shared)
        matches = {}
        for pid, explicit, headline, shared in features:
            by_source = defaultdict(list)
            for term in shared:
                for i, direct in self.index[term]:
                    weight = _strength(term, frequency[term], len(papers), direct, term in headline)
                    if weight:
                        by_source[i].append((weight, term))
            hit = self._best(explicit, by_source)
            if hit:
                matches[pid] = hit
        return matches

    def _best(self, explicit, by_source):
        chosen = None
        best = 0
        words = []
        for i, signals in by_source.items():
            signals.sort(reverse=True)
            strength = signals[0][0]
            # Supporting terms break ties without saturating every multi-word match.
            strength += 0.10 * sum(w for w, _ in signals[1:4])
            if len(signals) == 1 and " " not in signals[0][1] and signals[0][1].isascii():
                strength = min(0.54, strength)
            if strength < 0.50:
                continue
            if strength > best or (strength == best and (chosen is None or i < chosen)):
                chosen, best = i, strength
                words = [t for _, t in signals[:3]]
        if not explicit and chosen is None:
            return None
        if chosen is None or self.sources[chosen]["id"] is None:
            for word in explicit:
                if word in self.keyword_sources:
                    chosen = self.keyword_sources[word]
                    words = [word]
                    break
        source = self.sources[chosen if chosen is not None else -1]
        score = (
            (0.78 + 0.04 * min(3, len(explicit) - 1) + min(0.10, best / 10))
            if explicit
            else round(0.89 + 0.1 * math.tanh(best - 0.89), 4)
            if best > 0.89
            else best
        )
        label = _LABELS[source["kind"]]
        why = f"课题「{self.project['name']}」"
        if explicit:
            why += "匹配关键词 " + "、".join(explicit[:3])
        if source["id"]:
            why += (" · " if explicit else "的") + label
            if source["page"]:
                why += f"（第 {source['page']} 页）"
            why += "关联 " + words[0]
        elif not explicit:
            why += "涉及 " + words[0]
        return Match(
            round(score, 3),
            {
                "project_id": self.project["id"],
                "memory_id": source["id"],
                "kind": source["kind"],
                "terms": list(dict.fromkeys(explicit + words))[:4],
                "page": source["page"],
            },
            why,
        )
