"""Local method terminology and the role of a technique in a paper.

Only names supported by a paper, a fixed synonym, or an explicit definition
are linked. These helpers never learn from user messages or relevance labels.
"""

import re

# Keep short, ambiguous names (e.g. RL, MT, KD) out of unconditional expansion.
_NAMES = (
    ("support vector machine", "svm", "支持向量机"),
    ("conditional random field", "crf", "条件随机场"),
    ("hidden markov model", "hmm", "隐马尔可夫模型"),
    ("recurrent neural network", "rnn", "循环神经网络"),
    ("convolutional neural network", "cnn", "卷积神经网络"),
    ("graph convolutional network", "gcn", "图卷积网络"),
    ("graph attention network", "gat", "图注意力网络"),
    ("long short term memory", "lstm", "长短期记忆网络"),
    ("gated recurrent unit", "gru", "门控循环单元"),
    ("generative adversarial network", "gan", "生成对抗网络"),
    ("variational autoencoder", "vae", "变分自编码器"),
    ("multilayer perceptron", "mlp", "多层感知机"),
    ("neural machine translation", "nmt", "神经机器翻译"),
    ("statistical machine translation", "smt", "统计机器翻译"),
    ("sequence to sequence", "seq2seq", "序列到序列"),
    ("principal component analysis", "pca", "主成分分析"),
    ("singular value decomposition", "svd", "奇异值分解"),
    ("stochastic gradient descent", "sgd", "随机梯度下降"),
    ("maximum likelihood estimation", "mle", "极大似然估计"),
    ("byte pair encoding", "bpe", "字节对编码"),
    ("parameter efficient fine tuning", "peft", "参数高效微调"),
    ("proximal policy optimization", "ppo", "近端策略优化"),
    ("direct preference optimization", "dpo", "直接偏好优化"),
    ("reinforcement learning from human feedback", "rlhf", "基于人类反馈的强化学习"),
    ("chain of thought", "cot", "思维链"),
    ("mixture of experts", "moe", "混合专家模型"),
)
SHORT_NAMES = {code: name for name, code, _ in _NAMES}
CHINESE_NAMES = {zh: name for name, _, zh in _NAMES}
CHINESE_NAMES.update(
    {
        "逻辑回归": "logistic regression",
        "随机森林": "random forest",
        "梯度提升": "gradient boosting",
        "序列标注": "sequence labeling",
        "迁移微调": "fine tuning",
        "贝叶斯推断": "bayesian inference",
        "矩阵分解": "matrix factorization",
        "策略梯度": "policy gradient",
        "蒙特卡洛": "monte carlo",
        "自监督学习": "self supervised learning",
        "元学习": "meta learning",
        "课程学习": "curriculum learning",
        "掩码语言建模": "masked language modeling",
        "表征探测": "representation probing",
        "合成数据生成": "synthetic data generation",
        "参数冻结": "parameter freezing",
        "时序建模": "temporal modeling",
        "模式抽取": "pattern extraction",
        "回译": "back translation",
        "主动学习": "active learning",
        "束搜索": "beam search",
        "条件随机场解码": "crf decoding",
        "交叉注意力": "cross attention",
        "数据增强": "data augmentation",
        "决策树": "decision tree",
        "远程监督": "distant supervision",
        "标签平滑": "label smoothing",
        "语言建模": "language modeling",
        "度量学习": "metric learning",
        "多任务学习": "multi task learning",
        "提示微调": "prompt tuning",
        "随机投影": "random projection",
        "自训练": "self training",
        "推测解码": "speculative decoding",
        "变分推断": "variational inference",
        "词嵌入": "word embedding",
    }
)
# Pair an operation with its object in one clause. The cheap substrings
# skip most abstracts. Never infer probing merely from "attention", or
# generation merely from a dataset described as synthetic.
_ACTIONS = (
    (
        "representation probing",
        (
            "probing",
            "probe",
            "diagnostic classif",
            "inspect",
            "encoded in",
            "探测",
            "探针",
            "编码了",
            "蕴含",
        ),
        r"\b(?:prob(?:es?|ing|ed)|diagnostic classifiers?|inspect(?:ing|ed|s)?|(?:information|structure) encoded in)\b|探测|探针|编码了|蕴含",
        r"\b(?:embeddings?|representations?|attention|hidden (?:layers?|states?)|linguistic features?|encoders?)\b|注意力|隐藏(?:层|表示|状态)|向量表示|词嵌入|模型表征",
    ),
    (
        "synthetic data generation",
        ("synthe", "artificial data", "合成"),
        r"\b(?:synthesi[sz](?:e[ds]?|ing)|(?:generat|creat|construct)\w* (?:\w+ ){0,3}(?:synthetic|artificial))\b|生成合成|合成(?:训练|平行|文本|数据|样本|语料)|构造合成",
        r"\b(?:data(?:sets?)?|instances?|samples?|sentences?|corpora|corpus|examples?|languages?|versions?|images?|pairs?|queries)\b|数据|样本|语料|文本|图像",
    ),
    (
        "parameter freezing",
        ("freez", "frozen", " fixed", " unchanged", "冻结", "保持不变"),
        r"\b(?:freez(?:e[sd]?|ing)|frozen|ke(?:ep|pt)\b.{0,45}\b(?:fixed|unchanged)|(?:weights|parameters) (?:are |remain )?fixed)\b|冻结|保持不变",
        r"\b(?:weights?|parameters?|(?:pretrained|encoder|decoder|hidden) layers?|backbone|subnetworks?|encoder|embeddings?)\b|权重|参数|骨干网络|子网络|主干|编码器",
    ),
    (
        "temporal modeling",
        ("temporal ", "time series", "time course", "over time", "随时间", "时间序列", "时序"),
        r"\b(?:time (?:series|course)|temporal (?:dynamics|model\w*|patterns?|attention|evolution)|over time)\b|随时间|时间序列|时序",
        r"\b(?:model\w*|dynamics|trends?|characteristics|attentional|evol\w*|chang\w*|tracking|time series of)\b|变化|趋势|建模|预测|演化",
    ),
    (
        "pattern extraction",
        ("pattern", "模式"),
        r"\b(?:extraction patterns?|pattern (?:induction|mining|extraction)|(?:extract|induc|mining|discover)\w* (?:\w+ ){0,3}patterns?)\b|(?:抽取|提取|挖掘).{0,6}模式",
        r"\b(?:patterns?|templates?)\b|模式",
    ),
    (
        "back translation",
        ("back translat", "反向翻译", "回译"),
        r"\bback translat\w*\b|反向翻译|回译",
        r"\b(?:data|sentences?|parallel|monolingual|corpora|corpus|training|augment\w*)\b|单语|平行|语料|增强",
    ),
)
OPERATIONS = frozenset(name for name, *_ in _ACTIONS)
_ACTION_RULES = tuple(
    (name, markers, re.compile(action), re.compile(target))
    for name, markers, action, target in _ACTIONS
)
_CLAUSE = re.compile(r"[.;!?。；！？\n]+")
_NEGATION = re.compile(
    r"\b(?:without|(?:do|did|does|can|is|are|was|were) not|never|avoid(?:s|ed|ing)?) (?:\w+ ){0,4}$"
    r"|(?:没有|并未|不再|无需|不使用|不用|不能|未采用|不采用).{0,6}$"
)


def _operations(text):
    clauses = None
    for name, markers, action, target in _ACTION_RULES:
        if not any(marker in text for marker in markers):
            continue
        if clauses is None:
            clauses = _CLAUSE.split(text)
        for clause in clauses:
            hit = action.search(clause)
            if not hit or _NEGATION.search(clause[max(0, hit.start() - 55) : hit.start()]):
                continue
            window = clause[max(0, hit.start() - 95) : hit.end() + 95]
            if name == "parameter freezing" and ("low rank" in window or "低秩" in window):
                # The more specific low-rank update already includes this step.
                continue
            if target.search(window):
                yield name
                break


TECHNIQUES = (
    frozenset(CHINESE_NAMES.values())
    | OPERATIONS
    | {
        "graph neural network",
        "low rank adaptation",
        "contrastive learning",
        "knowledge distillation",
        "sparse attention",
        "self attention",
        "transfer learning",
        "retrieval augmented generation",
        "reinforcement learning",
        "domain adaptation",
        "federated learning",
        "diffusion transformer",
        "representation learning",
        "few shot learning",
    }
)

_SPELLINGS = {
    "labelling": "labeling",
    "labelled": "labeled",
    "modelling": "modeling",
    "modelled": "modeled",
    "optimisation": "optimization",
    "optimise": "optimize",
    "regularisation": "regularization",
    "normalisation": "normalization",
    "generalisation": "generalization",
    "personalisation": "personalization",
    "factorisation": "factorization",
    "tokenisation": "tokenization",
    "summarisation": "summarization",
    "personalised": "personalized",
    "parameterisation": "parameterization",
    "behaviour": "behavior",
}


def word_form(token):
    """Conservative technical plurals. Avoid stemming unrelated words together."""
    if token.endswith("ies") and len(token) > 5:
        token = token[:-3] + "y"
    elif token.endswith(("sses", "ches", "shes", "xes", "zzes", "biases")):
        token = token[:-2]
    elif (
        (len(token) > 4 or token[:-1] in SHORT_NAMES or token == "llms")
        and token.endswith("s")
        and not token.endswith(("ss", "is", "us", "ics", "ous"))
    ):
        token = token[:-1]
    return _SPELLINGS.get(token, token)


# A mechanism needs corroborating details in the same clause. A bare mention of
# students, teachers, positive examples, or negatives is not a method signal.
_DISTILL = re.compile(r"\b(?:soft (?:labels?|targets?)|logits?|softened probabilities)\b")
_CONTRAST = re.compile(r"\b(?:infonce|contrastive (?:loss|objective|training))\b")


# Author titles can place a task name inside the method, such as
# "few-shot audio classification". Prompt examples alone describe no training.
_FEW_SHOT_TASK = re.compile(
    r"\bfew shot (?:(?!(?:prompt\w*|examples?|for|in|with|using)\b)[a-z]+ ){0,3}"
    r"(?:learning|classification|detection|recognition|segmentation|prediction|tagging|extraction)\b"
)
_FEW_SHOT = re.compile(
    r"每(?:个|一)?(?:类(?:别)?|任务|关系|意图|标签)(?:都)?(?:只|仅)(?:有|用|提供)?"
    r"(?:少量|极少|少数|[一两二三四五六七八九几1-9]个?)(?:有)?(?:标注|标签)(?:的)?(?:样本|例子|示例|数据)"
)


def mechanisms(normalized):
    yield from _operations(normalized)
    if "few shot" in normalized and _FEW_SHOT_TASK.search(normalized):
        yield "few shot learning"
    if (
        "low rank" in normalized and ("freez" in normalized or "frozen" in normalized)
    ) or "低秩" in normalized:
        for clause in _CLAUSE.split(normalized):
            if (
                ("freeze" in clause or "frozen" in clause)
                and "low rank" in clause
                and any(t in clause for t in ("weights", "parameters", "backbone"))
                and any(t in clause for t in ("factor", "matri", "update"))
            ) or (
                ("冻结" in clause or "保持不变" in clause)
                and "低秩" in clause
                and any(t in clause for t in ("更新", "训练", "微调"))
            ):
                yield "low rank adaptation"
                break
    if not normalized.isascii():
        if "每" in normalized and _FEW_SHOT.search(normalized):
            yield "few shot learning"
        for clause in re.split(r"[.;!?。；！？\n]", normalized):
            if (
                "教师" in clause
                and "学生" in clause
                and any(t in clause for t in ("软标签", "软目标", "输出分布", "logits"))
            ):
                yield "knowledge distillation"
            if "对比损失" in clause or "对比学习目标" in clause:
                yield "contrastive learning"
    if "teacher" in normalized and "student" in normalized:
        for clause in re.split(r"[.;!?\n]", normalized):
            if "teacher" in clause and "student" in clause and _DISTILL.search(clause):
                yield "knowledge distillation"
                break
    if ("contrastive" in normalized or "infonce" in normalized) and _CONTRAST.search(normalized):
        yield "contrastive learning"


_BASELINE = re.compile(
    r"\b(?:compar(?:e[ds]?|ing|ison) (?:\w+ ){0,2}(?:with|to|against)|unlike|instead of|outperform(?:s|ed)?|baseline[s]?)\b"
)
_APPLICATION = re.compile(
    r"\b(?:apply|applies|using|use[sd]?|via|combin(?:e[sd]?|ing)|employ\w*|train(?:ed|ing)?|based on|build|introduc\w*|propose\w*|extend\w*|develop\w*|adapt\w*)\b"
)

_FINDING = re.compile(
    r"\b(?:we (?:also |further )?(?:find|show|observe|report|demonstrate|conclude|discover)|"
    r"(?:results?|findings?|experiments?|analysis|evaluation) (?:\w+ ){0,2}"
    r"(?:show|suggest|indicate|reveal|demonstrate)s?|"
    r"(?:open|research|central|key) (?:problem|question|challenge)|"
    r"(?:remains?|still) (?:an? )?(?:open|challenging|unclear|difficult)|"
    r"little is known|our (?:goal|objective|aim)|we aim to)\b"
    r"|(?:我们发现|结果表明|实验显示|研究目标|尚未解决|关键问题|主要挑战)",
    re.I,
)


def evidence_sentences(abstract):
    """Mark explicit findings and applications using the public source alone."""
    for sentence in re.split(r"(?<=[.!?])\s+|[。！？\n]", abstract):
        claim = bool(_FINDING.search(sentence))
        application = bool(
            _APPLICATION.search(sentence.casefold())
            or re.search(r"\bwe incorporate\b|我们(?:采用|提出|使用|训练|引入)", sentence, re.I)
        )
        if claim or application:
            yield sentence, claim, application


_REVIEW_TITLE = re.compile(
    r"\b(?:survey|tutorial|overview|(?:systematic|literature) review)\b|综述|概述", re.I
)
_REVIEW_TEXT = re.compile(
    r"\b(?:(?:this|our) (?:survey|tutorial|review|overview)|we (?:survey|review))\b|本文(?:综述|回顾)|本综述"
)
_LIST = re.compile(
    r"\b(?:including|like|such as|(?:categori[sz]ed|grouped|classified|divided) into)\b|包括|如|分为"
)


def is_overview(title, abstract):
    return bool(_REVIEW_TITLE.search(title) or _REVIEW_TEXT.search(abstract))


def usage(name, title, abstract, short=None, *, overview=False):
    """Discount explicit comparisons and baselines. Application in the title is strong."""
    if name in title:
        return 1.0
    aliases = [name] + ([short] if short else [])
    value = 0
    for alias in aliases:
        if alias not in abstract:
            continue
        for found in re.finditer(r"(?<![a-z0-9])" + re.escape(alias) + r"s?(?![a-z0-9])", abstract):
            before = abstract[max(0, found.start() - 65) : found.start()]
            after = abstract[found.end() : found.end() + 20]
            before = re.split(r"[.!?;。！？；\n]", before)[-1]
            after = re.split(r"[.!?;。！？；\n]", after)[0]
            if (
                _BASELINE.search(before)
                or _NEGATION.search(before)
                or "baseline" in after
                or "基线" in after
                or "作为对照" in after
                or "不同于" in before
            ):
                value = max(value, 0.1)
            elif (
                _APPLICATION.search(before)
                or "使用" in before
                or "采用" in before
                or "结合" in before
            ):
                return 1.0
            elif overview and _LIST.search(before):
                # A catalogue of techniques in a broad review is weak evidence.
                # A second, independent mention or actual application still wins.
                value = max(value, 0.1)
            else:
                value = max(value, 0.6)
    return value or 0.65


_DEFINITION = re.compile(r"\(([A-Z]{3,6})s?\)")
_CODE = re.compile(r"\b[A-Z]{3,6}s?\b")
_WORDS = re.compile(r"[a-zA-Z]+")


def short_forms(text):
    """Acronym definitions require an exact match of adjacent word initials."""
    codes = frozenset(v.rstrip("s").lower() for v in _CODE.findall(text))
    definitions = []
    if codes and "(" in text:
        for m in _DEFINITION.finditer(text):
            code = m[1].lower()
            prefix = text[max(0, m.start() - 90) : m.start()]
            words = _WORDS.findall(re.split(r"[.!?;:()\n]", prefix)[-1])[-len(code) :]
            if "".join(w[0].lower() for w in words) != code or any(len(w) < 3 for w in words):
                continue
            words = [word_form(w.lower()) for w in words]
            definitions.append((code, " ".join(words)))
    return codes, tuple(definitions)


def definitions(documents, reserved):
    """A collision anywhere in the current paper pool cancels that expansion."""
    names = {}
    for d in documents:
        for code, name in d.definitions:
            if code not in reserved:
                names[code] = name if names.get(code, name) == name else None
    pairs = []
    for code, name in names.items():
        if name:
            words = name.split()
            parts = tuple(a + " " + b for a, b in zip(words, words[1:]))
            pairs.append((code, name, parts))
    return pairs
