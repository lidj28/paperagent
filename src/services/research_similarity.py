"""On-device term matching for implicit paper interests. No model, external index or prompts."""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache
from heapq import nlargest

from src.services.database import _normalize_title
from src.services.research_match import _BROAD, _HAN_STOP, _SKIP, Match
from src.services.research_methods import (
    CHINESE_NAMES,
    OPERATIONS,
    SHORT_NAMES,
    TECHNIQUES,
    definitions,
    evidence_sentences,
    is_overview,
    mechanisms,
    short_forms,
    usage,
    word_form,
)

# These are aliases, never prompts or evaluation labels. Unknown terms are matched
# as-is, including adjacent Han characters when no word boundaries are available.
_ALIASES = {
    **CHINESE_NAMES,
    "对比学习": "contrastive learning",
    "机器翻译": "machine translation",
    "强化学习": "reinforcement learning",
    "检索增强生成": "retrieval augmented generation",
    "大语言模型": "large language model",
    "语言模型": "language model",
    "图神经网络": "graph neural network",
    "目标检测": "object detection",
    "图像分割": "image segmentation",
    "生成模型": "generative model",
    "稀疏注意力": "sparse attention",
    "自注意力": "self attention",
    "注意力机制": "attention",
    "低秩适配": "low rank adaptation",
    "视觉语言": "vision language",
    "知识蒸馏": "knowledge distillation",
    "多智能体": "multi agent",
    "时间序列": "time series",
    "多模态": "multimodal",
    "扩散模型": "diffusion model",
    "扩散transformer": "diffusion transformer",
    "扩散 transformer": "diffusion transformer",
    "推荐系统": "recommender system",
    "自然语言处理": "natural language processing",
    "语音识别": "speech recognition",
    "信息检索": "information retrieval",
    "联邦学习": "federated learning",
    "神经网络": "neural network",
    "领域适应": "domain adaptation",
    "图像生成": "image generation",
    "视频生成": "video generation",
    "数据结构": "data structure",
    "文本分类": "text classification",
    "命名实体识别": "named entity recognition",
    "少样本学习": "few shot learning",
    "迁移学习": "transfer learning",
    "因果推断": "causal inference",
    "深度学习": "deep learning",
    "表征学习": "representation learning",
    "图像分类": "image classification",
    "异常检测": "anomaly detection",
    "知识图谱": "knowledge graph",
    "半监督学习": "semi supervised learning",
    "机器学习": "machine learning",
}
_DISPLAY = {v: k for k, v in _ALIASES.items()}
_DISPLAY.update(
    {
        "large language model": "大语言模型",
        "llm agent": "大模型智能体",
        "diffusion transformer": "扩散 Transformer",
        "visual reasoning": "视觉推理",
        "cnndailymail": "CNN/DailyMail",
    }
)
_SHORT = {
    **SHORT_NAMES,
    "llm": "large language model",
    "rag": "retrieval augmented generation",
    "gnn": "graph neural network",
    "lora": "low rank adaptation",
    "nlp": "natural language processing",
}
_CANONICAL = {v: k for k, v in _SHORT.items()}
_COMPOUNDS = re.compile(
    r"\b("
    + "|".join(
        map(
            re.escape,
            sorted(
                _CANONICAL.keys() | {t for t in TECHNIQUES if t.count(" ") >= 2},
                key=lambda t: (-len(t), t),
            ),
        )
    )
    + r")s?\b"
)
_NEWS = re.compile(r"\bcnn\s*(?:/|and| )\s*daily\s*mail\b")
_HYPHEN = re.compile(r"[-\u2010-\u2014]+")
_ALIAS = re.compile("|".join(sorted(_ALIASES, key=len, reverse=True)))
_WORD = re.compile(r"[a-z][a-z0-9]*|[\u3400-\u9fff]+|[.!?,:;()\[\]/。！？、，；：]")
_SKIP_WORD = _SKIP | set(
    """
then their them good find against understand given end used using including way case one
both achieve use towards describe proposed present using several whether key result evaluation
tasks without provide overall shown known recent benchmark significantly possible across
many other studies two novel well arxiv doi org http https www introduction abstract like
can would should into work example preprint copyright pdf document local unknown overview
explain please does did approach state art review survey via focusing focus compare
great rather much off lets like really about well another whole gets better especially
able advantage lack despite often widely test examples public common different newly
existing existing due provide provides extensively particular strong wide significant
apply applied demonstrate improve improvements mean understood now highlights demonstrate
recently remains beyond aim need brings excellent effective significant our methodology
findings advance level potential useful ability capability capabilities comparable report
previously established superior superiority directly several similar introduce introducing
section chapter appendix comprehensive overall together feature overview instead discuss
available current various diverse presents employ field important jointly enables evaluate
""".split()
)
_GENERIC = _BROAD | {
    "network",
    "learn",
    "method",
    "dataset",
    "paper",
    "approach",
    "task",
    "baseline",
    "simple",
    "application",
    "training",
    "problem",
    "framework",
    "system",
    "challenge",
    "neural",
    "performance",
    "architecture",
    "training",
    "study",
    "algorithm",
    "learning",
}
_COMMON_PHRASES = {
    "new approach",
    "novel approach",
    "test set",
    "training set",
    "training data",
    "experimental results",
    "real world",
    "existing methods",
    "different dataset",
    "neural network",
    "deep learning",
    "machine learning",
    "large scale",
    "art performance",
    "deep neural",
    "neural model",
    "large model",
}


def fingerprint(value: str) -> str:
    return hashlib.blake2b(value.encode("utf-8"), digest_size=12).hexdigest()


def selection_key(text: str) -> str:
    return fingerprint(" ".join(text.casefold().split()))


# Limit memoization to paper metadata. Reader text uses the uncached normalizer.
_public_word_form = lru_cache(maxsize=12000)(word_form)


def _words(text: str, normalize=word_form) -> Counter:
    result = Counter()
    normalized = _HYPHEN.sub(" ", unicodedata.normalize("NFKC", text).casefold())
    if "cnn" in normalized and "daily" in normalized:
        # A summarization dataset, not the convolutional architecture.
        normalized = _NEWS.sub("cnndailymail", normalized)
    original = normalized
    if not normalized.isascii():
        normalized = _ALIAS.sub(lambda m: " . " + _ALIASES[m.group()] + " . ", normalized)
    prev = ""
    for token in _WORD.findall(normalized):
        if not token.isascii():
            prev = ""
            if 2 <= len(token) <= 8 and token not in _HAN_STOP:
                result[token] += 1
            for n in (3, 4):
                result.update(token[i : i + n] for i in range(len(token) - n + 1))
            continue
        if len(token) < 3 or len(token) > 30 or token in _SKIP_WORD:
            prev = ""
            continue
        token = normalize(token)
        if token in _SHORT:
            result[_SHORT[token]] += 1
        if prev:
            phrase = prev + " " + token
            if phrase not in _COMMON_PHRASES and not (token in _GENERIC and prev in _GENERIC):
                result[phrase] += 1
        result[token] += 1
        prev = token
    for phrase in _COMPOUNDS.findall(normalized):
        result[phrase] += 1
        if phrase in _CANONICAL:
            result[_CANONICAL[phrase]] += 1
    for method in mechanisms(original):
        result[method] = max(1, result[method])
    return result


TERM_CAP = 4


def private_terms(text: str, limit=96) -> dict[str, int]:
    """Only digests leave text processing. A match can be named only from paper metadata."""
    tokens = _words(text[:3600])
    # Character fragments can fill a short question's entire budget before
    # the method inferred from the complete sentence is emitted.
    if len(tokens) > limit:
        terms = nlargest(limit, tokens.items(), key=lambda pair: (pair[0] in TECHNIQUES, pair[1]))
    else:
        terms = tokens.most_common()
    return {fingerprint(word): min(n, TERM_CAP) for word, n in terms if word not in _GENERIC}


@dataclass
class Source:
    id: str
    title: str
    abstract: str = ""
    paper_id: str | None = None
    session_id: str | None = None
    page: int | None = None
    updated: str = ""
    status: str = ""
    notes: int = 0
    selections: int = 0
    emphasis: Counter = field(default_factory=Counter)
    questions: set = field(default_factory=set)
    provenance: dict = field(default_factory=dict)
    recency: float = 1

    @property
    def weight(self):
        # Sending a highlight to chat or copying it into a note is not a new vote.
        evidence = (1 if self.status == "read" else 0.50) + 0.5 * bool(
            self.notes or self.selections
        )
        return min(1.45, evidence) * self.recency

    def public(self):
        return {
            "id": self.id,
            "title": self.title,
            "paper_id": self.paper_id,
            "session_id": self.session_id,
            "page": self.page,
            "status": self.status,
            "notes": self.notes,
            "selections": self.selections,
        }


@dataclass(eq=False)
class Document:
    title: Counter
    counts: Counter
    size: int
    frequencies: dict
    methods: dict
    codes: frozenset
    definitions: tuple


@lru_cache(maxsize=1750)
def _document(title, abstract):
    head = _words(title, _public_word_form)
    counts = _words(abstract, _public_word_form)
    size = sum(counts.values())
    counts.update(head)
    tf = {t: 1 + math.log(n) for t, n in counts.items() if " " not in t and t not in _GENERIC}
    counts.update(head)
    methods = counts.keys() & TECHNIQUES
    normalized = _HYPHEN.sub(" ", abstract.casefold()) if methods else ""
    if not normalized.isascii():
        normalized = _ALIAS.sub(lambda m: " " + _ALIASES[m.group()] + " ", normalized)
    overview = bool(methods) and is_overview(title, normalized)
    roles = {t: usage(t, head, normalized, _CANONICAL.get(t), overview=overview) for t in methods}
    return Document(head, counts, max(1, size), tf, roles, *short_forms(title + "\n" + abstract))


def _with_definitions(doc, forms):
    """Overlay pool-specific method names without changing a cached document."""
    result = doc
    for code, name, parts in forms:
        if code not in doc.codes and parts[0] not in doc.counts:
            continue
        exact = all(part in doc.counts for part in parts)
        if code not in doc.codes and not exact:
            continue
        if result is doc:
            result = replace(
                doc, title=doc.title.copy(), counts=doc.counts.copy(), methods=doc.methods.copy()
            )
        in_title = (code in doc.codes and code in doc.title) or all(t in doc.title for t in parts)
        if in_title:
            result.title[name] = 1
        result.counts[name] = max(result.counts[code], 2 if in_title else 1)
        result.methods[name] = 1.0 if in_title else 0.6
    return result


@lru_cache(maxsize=8192)
def _public_key(term):
    # Only the library vocabulary is cached, never the reader's questions or notes.
    return fingerprint(term)


def _importance(term):
    if term in _GENERIC:
        return 0.18
    if " " in term:
        return 1.12
    if not term.isascii():
        return 0.82
    return 1


def _salient(items, limit=4):
    labels = []
    compounds = [t for t in _CANONICAL if t in items]
    for term, _ in sorted(items.items(), key=lambda entry: (-entry[1], entry[0])):
        if any(term != full and term in full for full in compounds):
            continue
        if term in _GENERIC or term in _COMMON_PHRASES or term in _SHORT and _SHORT[term] in items:
            continue
        if any(term in other or other in term for other in labels):
            continue
        labels.append(term)
        if len(labels) >= limit:
            break
    return labels


def _useful_tag(term):
    if term in _DISPLAY:
        return True
    words = term.split()
    if len(words) == 1:
        return not term.endswith(("ed", "ing"))
    return words[-1] not in _GENERIC and not words[0].endswith("ing")


def _label_scores(d, direct, vocabulary, headline_terms, size, loose):
    """Prefer whole noun phrases from the title over isolated parts of a query."""
    labels = {}
    for term in d.counts.keys() | direct.keys():
        if term in _GENERIC:
            continue
        title = term in d.title
        special = direct.get(term, 0)
        if not title and not special and d.counts[term] < 2:
            continue
        if loose and term not in headline_terms and not (" " in term and term in vocabulary):
            continue
        count = vocabulary[term]
        support = 1 + min(0.65, math.log1p(count) / 3)
        if size >= 16 and count / size > 0.25:
            support *= 0.46
        emphasis = 1.5 * title + 0.42 * math.log1p(d.counts[term]) + 1.65 * math.log1p(special)
        if " " in term:
            first, last = term.split(" ")[0], term.split(" ")[-1]
            modifier = first.endswith("ing") or last.endswith("ed") or last in _GENERIC
            support *= 1.15 if modifier else 2.35
            # In a longer phrase prefer the final concept to a pair of modifiers.
            if title and not any(t.startswith(last + " ") for t in d.title):
                support *= 1.38
        elif not term.isascii():
            support *= min(2.5, len(term) * 0.45)
        if term in _DISPLAY:
            support *= 1.23
        if term in _CANONICAL and any(
            t.startswith((_CANONICAL[term] + " ", term.split()[-1] + " ")) for t in d.title
        ):
            support *= 0.63
        labels[term] = emphasis * support
    return _salient(labels)


def _count(d, t):
    # Undo the extra title vote in the whole-document channel.
    n = d.counts[t] - d.title.get(t, 0)
    return 1 + math.log(n) if n > 1 else 1.0


@dataclass
class _Corpus:
    """Only candidate metadata is reusable; the reader's signals are never cached."""

    docs: tuple
    df: Counter
    headlines: set
    avg: float

    @cached_property
    def vocabulary(self):
        words = {fingerprint(t): t for t in self.df if t not in _GENERIC}
        # Existing popup digests cannot be re-tokenized. Recognize old plurals
        # and Chinese spellings only if supported by this corpus.
        for code, name in _SHORT.items():
            if len(code) == 3 and name in self.df:
                words.setdefault(fingerprint(code + "s"), name)
        for zh, name in CHINESE_NAMES.items():
            if name in self.df:
                words.setdefault(fingerprint(zh), name)
        return words

    @cached_property
    def weights(self):
        # Store one multiplier per document frequency, not one per word/phrase.
        n = len(self.docs)
        return [
            max(0.9 if n < 16 else 0, math.log((n + 1) / (freq + 0.5))) for freq in range(n + 1)
        ]

    @cached_property
    def idf2(self):
        w = self.weights
        return {
            t: (w[f] * _importance(t)) ** 2
            for t, f in self.df.items()
            if " " not in t and t not in _GENERIC
        }

    @cached_property
    def norms(self):
        w = self.idf2
        return [
            math.sqrt(math.fsum(v * v * w.get(t, 0) for t, v in d.frequencies.items())) or 1
            for d in self.docs
        ]

    @cached_property
    def context_weights(self):
        n = len(self.docs)
        return [math.log((n + 1) / (freq + 1)) ** 2 for freq in range(n + 1)]

    def context_norm(self, d):
        w, df = self.context_weights, self.df
        return (
            math.sqrt(
                math.fsum(
                    _count(d, t) ** 2 * w[df[t]] for t in d.counts if t not in _GENERIC and t in df
                )
            )
            or 1
        )

    @cached_property
    def context_norms(self):
        return [self.context_norm(d) for d in self.docs]


@lru_cache(maxsize=2)
def _corpus(documents, forms):
    # The overview and the candidate list usually have different scopes. A
    # content change yields a new Document identity even for the same paper id.
    docs = tuple(_with_definitions(d, forms) for d in documents) if forms else documents
    df = Counter()
    titles = set()
    for d in docs:
        df.update(d.counts.keys())
        titles.update(d.title)
    return _Corpus(docs, df, titles, max(1, sum(d.size for d in docs) / max(1, len(docs))))


@dataclass
class _Query:
    source: Source
    terms: dict
    focus: set
    direct: set
    methods: dict
    specificity: float
    comparisons: set
    priority: set
    complements: set
    explicit: bool
    vector: dict
    context: dict
    breadth: float
    provenance: dict

    def score(self, d, terms, corpus, pos):
        """Rank a single paper against this source. Defer text formatting until a source wins."""
        single = False
        if len(terms) == 1:
            term = next(iter(terms))
            single = " " not in term and term.isascii()
            if single and (term not in d.title or len(term) < 4):
                return None
        if self.source.emphasis and not any(
            " " in t or not t.isascii() or t in self.direct for t in terms
        ):
            origin = _document(self.source.title, self.source.abstract)
            if len(terms.keys() & origin.title.keys() & d.title.keys()) < 2:
                return None

        affinity, technique = 0, None
        complement, extra = 0, ""
        if self.methods and d.methods:
            preferred = False
            for t in self.methods.keys() & d.methods.keys():
                if t in terms:
                    value = self.methods[t] * d.methods[t]
                    if t in self.complements and d.methods[t] >= 0.5:
                        complement, extra = max((complement, extra), (value, t))
                    # The technique the reader asked about can be in the
                    # abstract even when the title names another architecture.
                    primary = t in self.priority and d.methods[t] >= 0.5
                    if (primary, value, t) > (preferred, affinity, technique or ""):
                        preferred, affinity, technique = primary, value, t
            if (
                technique
                and (d.methods[technique] < 0.2 or technique in self.comparisons)
                and all(t in technique or t == _CANONICAL.get(technique) for t in terms)
            ):
                return None

        cosine = (
            math.fsum(self.vector[t] * d.frequencies[t] for t in terms if t in self.vector)
            / corpus.norms[pos]
        )
        agreement = 0
        same_method = (
            (self.explicit or self.specificity == 1)
            and technique in self.priority
            and affinity >= 0.5
        )
        if self.breadth or ((same_method or complement) and self.context):
            agreement = (
                math.fsum(self.context[t] * _count(d, t) for t in terms if t in self.context)
                / corpus.context_norms[pos]
            )
        # Require focused evidence when the overall documents are far apart.
        n = len(corpus.docs)
        if (
            n >= 16
            and cosine < 0.16
            and affinity < 0.6
            and not (agreement >= 0.065 and len(terms) >= 4)
        ):
            if cosine < 0.09:
                supported = any(
                    t in self.focus
                    and (" " in t or not t.isascii())
                    and (corpus.df[t] <= n * 0.13 or t in d.title)
                    for t in terms
                )
            else:
                supported = any(
                    t in self.focus and (corpus.df[t] <= n * 0.20 or t in d.title) for t in terms
                )
            if not supported:
                return None

        weight = math.sqrt(self.source.weight)
        score = (0.70 * math.fsum(terms.values()) + 3.0 * cosine) * weight
        score *= 1 - 0.55 * max(0, self.specificity - affinity)
        score += 1.2 * affinity
        if self.breadth:
            # Bound the influence of correlated phrases in long passages.
            balanced = 12 * agreement * weight + 1.5 * score / (score + 0.78)
            score += self.breadth * (balanced - score)
        if self.priority:
            # A named technique may cross domains. A question about an
            # operation still needs its object (e.g. synthesize speech vs images).
            application = 0
            if (
                (not self.explicit or self.priority <= OPERATIONS)
                and self.specificity < 1
                and (not technique or technique in self.priority)
            ):
                # Matching a tool alone does not imply matching the operation
                # being investigated. Retain credit for shared specific details.
                support = len(self.direct.intersection(terms)) / len(self.direct)
                application = math.log1p(score) * support
            if same_method or complement:
                # For a focused technique, prefer work on
                # the same problem over a title match in an unrelated field.
                application += 2.2 * agreement
            if complement:
                # Support at most one additional method. A paper using both
                # earns more than one matching the note alone.
                application += (2.2 if same_method else 1.2) * complement
            score = (
                2.5 * score / (score + 1.65)
                + application
                + (2.2 * affinity if technique in self.priority else 0)
            )
        if single:
            score *= 0.65
        return score, technique if affinity >= 0.5 else None, extra if same_method else ""


def _attention(s, known, df, forms):
    # Project private digests onto public terms. Give each projected term
    # its own evidence, without ever changing the stored source.
    provenance = s.provenance.copy()
    direct = {}
    asked = set()
    for key, n in s.emphasis.items():
        term = known.get(key)
        if not term:
            continue
        for word in (term, _SHORT.get(term)):
            if not word or word not in df:
                continue
            if n > direct.get(word, 0):
                direct[word] = n
                if key in s.provenance:
                    provenance[_public_key(word)] = s.provenance[key]
            if key in s.questions and word in TECHNIQUES:
                asked.add(word)
    for code, name, parts in forms:
        components = (code,) if code in direct else parts
        if (
            all(t in direct for t in components)
            and len({s.provenance.get(_public_key(t)) for t in components}) <= 1
        ):
            direct[name] = min(direct[t] for t in components)
            if all(_public_key(t) in s.questions for t in components):
                asked.add(name)
            evidence = s.provenance.get(_public_key(components[0]))
            if evidence:
                provenance[_public_key(name)] = evidence
    return direct, asked, provenance


@lru_cache(maxsize=128)
def _sentence_terms(abstract):
    """Cache metadata only. Never cache the reader's passages or their overlap."""
    claims = set()
    applications = []
    for sentence, claim, application in evidence_sentences(abstract):
        words = _words(sentence, _public_word_form)
        terms = frozenset(_public_key(t) for t in words if t not in _GENERIC)
        if claim:
            claims.update(terms)
        if application:
            applications.append((TECHNIQUES.intersection(words), terms))
    return frozenset(claims), tuple(applications)


def _focus_size(s, d, corpus):
    """A private aside cannot make a focused query appear broad. Keep the
    source's rare terms even when no candidate contains them."""
    if not s.abstract or not s.emphasis:
        return len(s.emphasis)
    vocabulary = corpus.vocabulary
    supported = sum(key in vocabulary for key in s.emphasis)
    if supported == len(s.emphasis):
        return supported
    return supported + sum(
        _public_key(t) in s.emphasis for t in d.counts if t not in corpus.df and t not in _GENERIC
    )


def _method_size(requested, applications, emphasis, size):
    # Measure a supported, short method in its own sentence. Adding results
    # to a note should not cause the same method to disappear. The query sees
    # the same content regardless of which UI channel stored the sentences.
    if len(requested) != 1 or size <= 8:
        return size
    active = set()
    matched = False
    for methods, terms in applications:
        selected = terms.intersection(emphasis)
        if len(selected) >= 4 and len(selected) >= 0.8 * len(terms):
            active.update(selected)
            matched |= not requested.isdisjoint(methods)
    return min(size, len(active)) if matched else size


def _claim_focus(matched, size):
    if matched < 4 or not size:
        return 0
    # Increase continuously from a mixed passage (half) to a passage
    # primarily about a finding (three quarters or more).
    share = min(1, matched / size)
    return share * min(1, max(0, 4 * share - 2))


def _make_query(s, d, corpus, forms, direct, asked, provenance, labels):
    df = corpus.df
    weights, idf2 = corpus.weights, corpus.idf2
    query = {}
    if labels:
        for t in d.counts.keys() | direct.keys():
            if t in df:
                q = (
                    0.45 * math.log1p(d.counts[t])
                    + 1.1 * (t in d.title)
                    + 2.2 * math.log1p(direct.get(t, 0))
                )
                query[t] = q * (weights[df[t]] * _importance(t))
    focus = {t for t in query if (t in direct or t in d.title or d.counts[t] >= 2)}
    # A short explicit question is stronger than a method mentioned
    # inside a long excerpt. Never suppress a second source's interests.
    technique = {t: 0.3 * role for t, role in d.methods.items() if t in query}
    requested = {t for t in direct if t in TECHNIQUES or t in d.methods}
    requested.update(name for _, name, _ in forms if name in direct)
    evidence = _focus_size(s, d, corpus)
    claims, applications = (
        _sentence_terms(s.abstract) if s.abstract and s.emphasis else (frozenset(), ())
    )
    method_size = _method_size(requested, applications, s.emphasis, evidence)
    specificity = min(1, 8 / max(1, method_size)) ** 2 if requested else 0
    technique.update({t: specificity for t in requested})
    priority = asked or (requested & OPERATIONS) or (requested if evidence <= 5 else set())
    complements = set()
    if asked and s.notes:
        # A second technique needs both independent note evidence and a
        # positive mention in the source. A copied excerpt retains its page
        # provenance, so it cannot manufacture a second vote.
        complements = {
            t
            for t in requested - asked
            if d.methods.get(t, 0) >= 0.5
            and (provenance.get(_public_key(t)) or (None,))[0] == "笔记"
        }
    if priority:
        technique.update({t: 1.0 for t in priority | complements})

    # Cosine normalization keeps a long, incidental passage from outweighing
    # a candidate with a concise description of the same problem.
    vector = {t: v for t, v in d.frequencies.items() if t in idf2}
    for t, n in direct.items():
        if t in idf2:
            vector[t] = vector.get(t, 0) + 1.4 * math.log1p(n)
    norm = math.sqrt(math.fsum(v * v * idf2[t] for t, v in vector.items())) or 1
    vector = {t: v * idf2[t] / norm for t, v in vector.items()}
    # Broad passages must agree with the surrounding paper. A short
    # question, or a new concept from a note, can stand on its own.
    breadth = min(1, len(d.counts) / 18) if s.abstract else 0
    if s.emphasis:
        overlap = len(direct.keys() & d.counts.keys())
        breadth *= min(1, evidence / 14, overlap / max(1, len(direct) * 0.75))
        breadth *= 1 - specificity
        # When the reader specifically highlighted a result or research goal,
        # preserve that focus instead of reverting to the paper's main technique.
        if breadth and not priority:
            matched = len(claims.intersection(s.emphasis))
            breadth *= 1 - _claim_focus(matched, evidence)
    context = {}
    if breadth or asked or (priority and not priority.isdisjoint(d.methods)):
        norm = corpus.context_norm(d)
        w = corpus.context_weights
        context = {
            t: _count(d, t) * w[df[t]] / norm for t in d.counts if t in df and t not in _GENERIC
        }
        if not any(context.values()):
            breadth = 0
    return _Query(
        source=s,
        terms=query,
        focus=focus,
        direct=set(direct),
        methods=technique,
        specificity=specificity,
        priority=priority,
        complements=complements,
        explicit=bool(asked),
        vector=vector,
        context=context,
        breadth=breadth,
        provenance=provenance,
        comparisons={t for t, role in d.methods.items() if role < 0.2 and t not in requested},
    )


class AutomaticMatcher:
    """A source may express more than one interest. Rank per source before aggregating.

    Terms from different papers cannot combine into a fictional explanation. Reader
    highlights and notes adjust the query vector, but never the candidate features.
    """

    def __init__(self, sources: list[Source], required_term: str | None = None):
        self.sources = sources
        self.required_term = required_term
        self.directions = []

    def describe(self, papers):
        self._prepare(papers, describe_only=True)
        return self.directions

    def _prepare(self, papers, describe_only=False):
        docs = [_document(p["title"], p.get("match_text") or "") for p in papers]
        origins = [_document(s.title, s.abstract) for s in self.sources]
        forms = definitions(docs + origins, _GENERIC | _SKIP_WORD | _SHORT.keys())
        corpus = _corpus(tuple(docs), tuple(sorted(forms)))
        df, headline_terms, size = corpus.df, corpus.headlines, len(docs)
        if forms:
            origins = [_with_definitions(d, forms) for d in origins]
        known = corpus.vocabulary if any(s.emphasis for s in self.sources) else {}
        queries = []
        titles = []
        for s, d in zip(self.sources, origins):
            direct, asked, provenance = _attention(s, known, df, forms)
            # A single interaction in a document outside the paper library can
            # be a language exercise or a personal file. Require corroboration.
            loose = not s.paper_id and not s.notes and not s.status
            relevant_reference = not loose or any(
                " " in t or t in headline_terms for t in direct if t not in _GENERIC
            )
            labels = (
                _label_scores(d, direct, df, headline_terms, size, loose)
                if relevant_reference
                else []
            )
            if describe_only:
                primary = asked or OPERATIONS.intersection(direct)
                if not primary and direct:
                    # The direction should name the specific method behind a
                    # short note, not a fragment of the source title.
                    methods = TECHNIQUES.intersection(direct)
                    if len(methods) == 1 and _focus_size(s, d, corpus) <= 5:
                        primary = methods
                if primary and labels:
                    labels = list(
                        dict.fromkeys(sorted(primary, key=lambda t: (-direct[t], t)) + labels)
                    )[:4]
                titles.append(labels)
                continue
            queries.append(_make_query(s, d, corpus, forms, direct, asked, provenance, labels))
        if describe_only:
            self._group(titles)
        return corpus, queries

    def _group(self, labels):
        groups = []
        ordered = sorted(
            zip(self.sources, labels),
            key=lambda pair: (pair[0].weight, pair[0].updated),
            reverse=True,
        )
        for s, terms in ordered:
            if not terms:
                continue
            for g in groups:
                shared = set(terms) & set(g["terms"])
                if len(shared) >= 2 or any(
                    (t == terms[0] or t == g["terms"][0])
                    and (" " in t or len(t) >= 4 and not t.isascii())
                    for t in shared
                ):
                    g["sources"].append(s.public())
                    g["terms"] = list(dict.fromkeys(g["terms"] + terms))[:6]
                    g["weight"] += s.weight
                    break
            else:
                groups.append(
                    {
                        "label": _DISPLAY.get(terms[0], terms[0].capitalize()),
                        "terms": terms,
                        "sources": [s.public()],
                        "weight": s.weight,
                    }
                )
        groups.sort(key=lambda g: -g["weight"])
        for group in groups:
            del group["weight"]
            # Keep the matched words for ranking, but omit isolated modifiers
            # and unfinished phrases from the list pinned to a manual project.
            primary, *other = group["terms"]
            group["terms"] = [primary] + [t for t in other if _useful_tag(t)]
        self.directions = groups

    def match_all(self, papers):
        corpus, queries = self._prepare(papers)
        index = defaultdict(list)
        for i, q in enumerate(queries):
            norm = math.sqrt(8 + math.fsum(q.terms.values()))
            for t, w in q.terms.items():
                index[t].append((i, w / norm))
        hits = {}
        keys = index.keys()
        read_titles = {_normalize_title(s.title) for s in self.sources if len(s.title) > 10}
        for pos, (p, d) in enumerate(zip(papers, corpus.docs)):
            if _normalize_title(p["title"]) in read_titles:
                continue
            # A paper may discuss several topics. The single-direction view
            # must contain the selected concept, including aliases or inflections.
            if (
                self.required_term
                and self.required_term not in d.counts
                and not all(word in d.counts for word in self.required_term.split())
            ):
                continue
            shared = keys & d.counts.keys()
            if not shared:
                continue
            terms_by_source = defaultdict(dict)
            length = 1.2 * (0.48 + 0.52 * d.size / corpus.avg)
            for t in shared:
                if t in _GENERIC:
                    continue
                f = d.counts[t]
                tf = 2.2 * f / (length + f)
                for idx, weight in index[t]:
                    terms_by_source[idx][t] = weight * tf
            scores = []
            for idx, terms in terms_by_source.items():
                hit = queries[idx].score(d, terms, corpus, pos)
                if hit:
                    score, method, extra = hit
                    scores.append((score, idx, method, extra))
            if not scores:
                continue
            scores.sort(key=lambda x: (-x[0], x[1]))
            score, i, method, extra = scores[0]
            words = _salient(terms_by_source[i], 3)
            if method:
                methods = [method, extra] if extra else [method]
                related = [w for w in words if all(w not in t and t not in w for t in methods)]
                words = (methods + related)[:3]
            if not words:
                continue
            source = self.sources[i]
            score += 0.25 * sum(x[0] for x in scores[1:4])
            confidence = score / (score + 0.78)
            evidence = next(
                (
                    queries[i].provenance[_public_key(t)]
                    for t in words
                    if _public_key(t) in queries[i].provenance
                ),
                None,
            )
            kind, sid, page = evidence or (
                "阅读" if source.status else "关注的论文",
                source.session_id,
                None,
            )
            origin = "你关注的论文" if kind == "关注的论文" else "你的" + kind
            if method:
                name = _DISPLAY.get(method, method)
                reason = f"根据{origin}，匹配到研究方法「{name}」"
                if method != name:
                    reason += f"（{method}）"
                if extra:
                    reason += f"，也匹配笔记中的「{_DISPLAY.get(extra, extra)}」"
            else:
                reason = f"根据{origin}，匹配 " + "、".join(words[:2])
            hits[p["id"]] = Match(
                confidence,
                {
                    "kind": "automatic",
                    "source_id": source.id,
                    "project_id": None,
                    "memory_id": None,
                    "session_id": sid,
                    "page": page,
                    "terms": words,
                },
                reason,
            )
        return hits
