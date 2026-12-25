"""Semantic roles, distinct passages, and method evidence that crosses languages."""

import pytest

from src.services.research_interests import remember_selection
from src.services.research_similarity import fingerprint, private_terms
from tests.discovery_support import isolated_library as isolated_library
from tests.test_research_interests import add, profile, results
from tests.test_research_memory import document


@pytest.mark.parametrize(
    "question, candidate, distractor, method",
    [
        (
            "怎样探测隐藏表示中编码的句法信息？",
            "We train diagnostic classifiers to test linguistic information in contextual embeddings.",
            "We use contextual embeddings to train a syntactic parser.",
            "representation probing",
        ),
        (
            "模型权重保持不变，只训练小型更新矩阵，如何实现低秩更新？",
            "We freeze pretrained weights and fit low-rank factors for adaptation.",
            "We approximate the rank of fixed size kernels.",
            "low rank adaptation",
        ),
        (
            "怎么生成合成训练语料？",
            "We synthesize new parallel sentences for training a translator.",
            "We test the model on existing synthetic data.",
            "synthetic data generation",
        ),
        (
            "怎么跟踪信号随时间的变化？",
            "We model temporal dynamics across consecutive observations.",
            "We reduce inference time by reducing the number of layers.",
            "temporal modeling",
        ),
        (
            "怎么自动抽取语言模式？",
            "We learn extraction patterns for subjective expressions.",
            "We extract features from images for pattern recognition.",
            "pattern extraction",
        ),
        (
            "保持骨干网络参数冻结有什么用？",
            "We keep the encoder weights fixed while adapting the classifier.",
            "We use the model with a fixed number of parameters.",
            "parameter freezing",
        ),
        (
            "怎么把单语数据反向翻译成平行语料？",
            "We use back-translation to augment training examples.",
            "We compare human annotators across languages.",
            "back translation",
        ),
    ],
)
def test_method_descriptions_bridge_languages_without_sharing_keywords(
    library, question, candidate, distractor, method
):
    db, _, client = library
    add(db, "seed", "One experiment")
    document(db, "paper", "seed")
    add(db, "actual", "A different application", candidate)
    add(db, "topic", "A related topic", distractor)
    remember_selection(db, "paper", 2, "ask", "This procedure.", question)
    found = results(client)
    assert [p["id"] for p in found] == ["actual"]
    assert found[0]["research_match"]["terms"][0] == method
    assert found[0]["research_match"]["page"] == 2
    assert method == profile(client)["directions"][0]["terms"][0]


@pytest.mark.parametrize(
    "text,method",
    [
        (
            "We use attention to predict syntactic relations in dependency parsing.",
            "representation probing",
        ),
        (
            "Probing the earth's surface. Embeddings are available for all words.",
            "representation probing",
        ),
        (
            "We probe distant galaxies using a telescope. We train neural networks.",
            "representation probing",
        ),
        ("Students discuss grading. Teachers produce soft labels.", "knowledge distillation"),
        ("We use a synthetic dataset. We generate a summary.", "synthetic data generation"),
        ("We do not generate synthetic training examples.", "synthetic data generation"),
        ("The run time of the series of experiments was reduced.", "temporal modeling"),
        ("We fix the number of parameters in the model.", "parameter freezing"),
        ("Weight decay is useful. We freeze samples for storage.", "parameter freezing"),
        ("The network runs at a fixed rate. Its parameters are learned.", "parameter freezing"),
        ("模型参数要更新，不能冻结。", "parameter freezing"),
    ],
)
def test_action_requires_the_right_object_in_the_same_clause(text, method):
    assert fingerprint(method) not in private_terms(text)


def test_testing_what_attention_encodes_outranks_using_it_on_the_same_task(library):
    db, _, client = library
    quote = "We inspect the syntactic information encoded in self-attention heads."
    title = "Transformers for multilingual machine translation with self-attention"
    add(db, "seed", title, quote + " We translate text between languages using self-attention.")
    document(db, "paper", "seed")
    add(
        db,
        "topic",
        "Self-attention for multilingual machine translation",
        "We use self-attention in our multilingual machine translation system.",
    )
    add(
        db,
        "method",
        "Structural probes for sentence representations",
        "We probe whether contextual embeddings encode grammatical structure.",
    )
    db.update_paper_user_state(
        "seed",
        {
            "notes": "Our translation system has strong performance on multilingual translation with attention."
        },
    )
    remember_selection(db, "paper", 3, "explain", quote)
    first = results(client)[0]
    assert first["id"] == "method"
    assert first["research_match"]["terms"][0] == "representation probing"
    assert first["research_match"]["page"] == 3


def test_a_negative_mention_is_not_a_positive_recommendation(library):
    db, _, client = library
    add(db, "seed", "A research direction")
    document(db, "reading", "seed")
    add(db, "negative", "Text tagging", "We do not use a conditional random field.")
    add(db, "without", "Another approach", "Our approach works without CRFs.")
    add(db, "negative_zh", "中文标注", "我们没有采用条件随机场。")
    add(db, "actual", "Feature combinations", "We use a CRF to build our tagger.")
    remember_selection(db, "reading", 1, "ask", "The architecture.", "条件随机场怎么用？")
    assert [p["id"] for p in results(client)] == ["actual"]


def test_a_note_cannot_dilute_a_short_supported_method_with_unrelated_private_words(library):
    db, _, client = library
    add(
        db,
        "seed",
        "Sparse event detection under noisy labels",
        "We study sparse event detection under noisy labels.",
    )
    document(db, "paper", "seed")
    add(db, "topic", "Sparse event detection with noisy labels", "We study sparse event detection.")
    add(db, "method", "Text mining", "We train a conditional random field to identify names.")
    remember_selection(db, "paper", 3, "explain", "CRFs")
    first = results(client)
    assert first[0]["id"] == "method"
    db.update_paper_user_state(
        "seed",
        {
            "notes": "私人备忘 周四下午和同学约在咖啡厅讨论下次读书会的日程安排，记得提前订好会议室，把资料放在背包里。"
        },
    )
    second = results(client)
    assert [(p["id"], p["recommendation_score"]) for p in first] == [
        (p["id"], p["recommendation_score"]) for p in second
    ]
    assert "私人" not in str(profile(client)) and "会议室" not in str(second)


def test_news_corpus_is_not_a_convolutional_network(library):
    db, _, client = library
    add(db, "seed", "Summarization")
    document(db, "paper", "seed")
    add(db, "news", "Summarization on CNN/DailyMail")
    add(db, "network", "Convolutional neural networks for vehicle tracking")
    remember_selection(db, "paper", 1, "explain", "We evaluated on the CNN / Daily Mail dataset.")
    assert [p["id"] for p in results(client)] == ["news"]
    assert fingerprint("convolutional neural network") not in private_terms(
        "CNN/DailyMail benchmark"
    )
    assert fingerprint("convolutional neural network") in private_terms(
        "We trained a CNN on CNN/DailyMail."
    )


def test_probing_is_the_direction_when_the_tool_is_only_the_object(library):
    db, _, client = library
    add(db, "seed", "Transformers in translation with self-attention")
    document(db, "book", "seed")
    add(db, "match", "Structural probes of contextual representations")
    add(db, "tool", "Efficient self-attention for translation with transformers")
    remember_selection(
        db, "book", 4, "explain", "We probe how self-attention in Transformers encodes syntax."
    )
    d = profile(client)["directions"][0]
    assert d["label"] == "表征探测"
    assert d["terms"][0] == "representation probing"
    data = client.get(
        "/api/recommendations", params={"project_only": True, "direction": d["sources"][0]["id"]}
    ).json()
    assert [p["id"] for p in data["papers"]] == ["match"]


def test_compact_method_sentence_keeps_its_focus_when_a_result_is_added(library):
    from src.services.research_similarity import AutomaticMatcher
    from tests.test_method_matching import focused_source

    db, _, _ = library
    method = "We train a conditional random field for paragraph tagging."
    outcome = "Our results show lower latency and better transfer to noisy scientific documents in six languages."
    add(db, "seed", "Paragraph tagging", method + " " + outcome)
    document(db, "book", "seed")
    pool = [
        {
            "id": "technique",
            "title": "Conditional random fields for segmentation",
            "match_text": "",
        },
        {
            "id": "outcome",
            "title": "Latency and transfer to noisy scientific documents",
            "match_text": outcome,
        },
    ]
    remember_selection(db, "book", 2, "explain", method)

    def focused():
        source = focused_source(db)
        _, (q,) = AutomaticMatcher([source])._prepare(pool)
        return q.methods["conditional random field"]

    initial = focused()
    db.update_paper_user_state("seed", {"notes": outcome})
    assert focused() == initial
    # The same sentence, without the following result, still carries the
    # same evidence when the two inputs were saved in one note.
    with db._connect() as conn:
        conn.execute("DELETE FROM research_signals")
    db.update_paper_user_state("seed", {"notes": method + " " + outcome})
    assert focused() == initial


def test_concrete_operation_and_its_direction_name_round_trip():
    for zh, canonical in [
        ("表征探测", "representation probing"),
        ("回译", "back translation"),
        ("冻结子网络", "parameter freezing"),
        ("模式抽取", "pattern extraction"),
        ("时序建模", "temporal modeling"),
        ("合成数据生成", "synthetic data generation"),
    ]:
        assert fingerprint(canonical) in private_terms(zh)
    assert fingerprint("parameter freezing") in private_terms(
        "Freezing subnetworks for efficient adaptation"
    )


def test_one_application_clause_cannot_give_its_strength_to_another_method(library):
    from src.services.research_similarity import AutomaticMatcher
    from tests.test_method_matching import focused_source

    db, _, _ = library
    technique = "We use a conditional random field to recognize place names."
    other = "Classical benchmarks for detecting boundaries in news reports include hidden Markov models."
    add(db, "seed", "Boundary detection", technique + " " + other)
    document(db, "book", "seed")
    remember_selection(db, "book", 1, "explain", technique)
    pool = [
        {"id": "a", "title": "Conditional random fields", "match_text": ""},
        {"id": "b", "title": "Hidden Markov models", "match_text": ""},
    ]

    def strength():
        _, (q,) = AutomaticMatcher([focused_source(db)])._prepare(pool)
        return q.methods

    first = strength()["conditional random field"]
    db.update_paper_user_state("seed", {"notes": other})
    joint = strength()
    assert joint["hidden markov model"] < first
    assert joint["conditional random field"] >= joint["hidden markov model"]


def test_direct_method_match_in_similar_context_beats_an_incidental_one(library):
    db, _, client = library
    text = "We generate synthetic speech samples by mixing reverberant signals across independent microphones."
    add(db, "seed", "Synthetic speech for far field recognition", text)
    document(db, "book", "seed")
    remember_selection(db, "book", 2, "explain", text)
    add(
        db,
        "near",
        "Far field speech recognition with reverberant microphones",
        "We collect synthetic speech samples by mixing reverberant signals for far field speech recognition.",
    )
    add(
        db,
        "far",
        "Synthetic data generation for flower images",
        "We synthesize natural images for visual retrieval.",
    )
    assert results(client)[0]["id"] == "near"


def test_generic_question_keeps_the_same_topic_support_as_an_explanation(library):
    db, _, client = library
    text = "We generate synthetic speech samples by mixing reverberant signals across independent microphones."
    add(db, "seed", "Synthetic speech for recognition", text)
    add(
        db,
        "related",
        "Recognition in adverse environments",
        "We generate synthetic speech samples using microphones.",
    )
    document(db, "book", "seed")
    remember_selection(db, "book", 2, "explain", text)
    expected = results(client)[0]["recommendation_score"]
    remember_selection(db, "book", 2, "ask", text, "这里的说法有道理吗？")
    assert results(client)[0]["recommendation_score"] == expected


def test_an_explicit_question_selects_the_requested_method_even_when_the_title_names_another(
    library,
):
    db, _, client = library
    add(db, "seed", "Speech classification")
    document(db, "book", "seed")
    add(
        db,
        "actual",
        "Convolutional neural networks in vision",
        "A graph neural network predicts outputs from a scene graph.",
    )
    remember_selection(db, "book", 2, "ask", "CNNs", "图神经网络怎么用？")
    assert results(client)[0]["research_match"]["terms"][0] == "graph neural network"


def test_a_predominantly_selected_claim_keeps_its_weight_at_three_quarters():
    from src.services.research_similarity import _claim_focus

    assert _claim_focus(15, 20) == 0.75
    assert _claim_focus(20, 20) == 1
    assert _claim_focus(2, 2) == 0
    assert _claim_focus(48, 100) == 0
    # A single extra word near 50% must not switch half the weight at once.
    assert abs(_claim_focus(50, 100) - _claim_focus(51, 100)) < 0.05
    assert 0 < _claim_focus(12, 20) < _claim_focus(15, 20)


def test_short_mechanism_note_names_its_method_instead_of_a_title_fragment(library):
    db, _, client = library
    add(
        db,
        "seed",
        "Learning from a Teacher with Soft Labels",
        "A student learns from teacher logits and soft labels as an efficient alternative to larger models.",
    )
    add(
        db,
        "applied",
        "Knowledge Distillation for Compact Translators",
        "The teacher transfers soft labels to multilingual student models for efficient machine translation.",
    )
    add(db, "other", "Soft label statistics in human annotation")
    db.update_paper_user_state(
        "seed", {"notes": "怎样让学生拟合教师的软标签？", "reading_status": "read", "is_read": 1}
    )
    direction = profile(client)["directions"][0]
    assert direction["label"] == "知识蒸馏"
    item = next(p for p in results(client) if p["id"] == "applied")
    reason = " ".join(item["recommendation_reasons"])
    assert "笔记" in reason and "方法「知识蒸馏」" in reason
    assert "拟合教师" not in reason
    assert item["research_match"]["terms"][0] == "knowledge distillation"
    assert direction["terms"][0] == "knowledge distillation"
    filtered = client.get(
        "/api/recommendations",
        params={"direction": direction["sources"][0]["id"], "project_only": True},
    )
    assert [p["id"] for p in filtered.json()["papers"]] == ["applied"]


def test_named_methods_have_searchable_chinese_aliases():
    from src.services.research_methods import TECHNIQUES
    from src.services.research_similarity import _DISPLAY

    missing = {t for t in TECHNIQUES if t not in _DISPLAY or _DISPLAY[t].isascii()}
    assert not missing
    broken = {t for t in TECHNIQUES if fingerprint(t) not in private_terms(_DISPLAY[t])}
    assert not broken
    assert fingerprint("diffusion transformer") in private_terms("扩散Transformer")


@pytest.mark.parametrize(
    "question,expected",
    [
        ("如何用远程监督减少标注？", "distant supervision"),
        ("多任务学习的参数怎么共享？", "multi task learning"),
        ("交叉注意力查询的对象是什么？", "cross attention"),
        ("推测解码在哪些场景更快？", "speculative decoding"),
        ("词嵌入怎么训练？", "word embedding"),
    ],
)
def test_named_method_in_a_chinese_question_matches_english_papers(library, question, expected):
    db, _, client = library
    add(db, "seed", "Methods")
    document(db, "reading", "seed")
    add(db, "actual", "A new algorithm", "We use " + expected + " in the model.")
    add(db, "other", "Training", "The model is trained using a novel learning technique.")
    remember_selection(db, "reading", 1, "ask", "This step.", question)
    assert results(client)[0]["research_match"]["terms"][0] == expected
    assert profile(client)["directions"][0]["label"] in question


def test_asking_about_an_operation_preserves_its_application(library):
    db, _, client = library
    text = "We generate synthetic speech samples by mixing reverberant signals across independent microphones."
    add(db, "seed", "Synthetic speech for far field recognition", text)
    document(db, "book", "seed")
    add(
        db,
        "near",
        "Far field speech recognition with reverberant microphones",
        "We collect synthetic speech samples by mixing reverberant signals for far field speech recognition.",
    )
    add(
        db,
        "far",
        "Synthetic data generation for flower images",
        "We synthesize natural images for visual retrieval.",
    )
    remember_selection(db, "book", 2, "ask", text, "这里怎么合成训练样本？")
    assert results(client)[0]["id"] == "near"


def test_explicit_method_keeps_the_source_application_among_matching_papers(library):
    db, _, client = library
    excerpt = "We use a conditional random field."
    add(
        db,
        "seed",
        "Boundaries in spoken utterances",
        excerpt + " The goal is to identify utterance boundaries in spontaneous speech.",
    )
    document(db, "reading", "seed")
    add(
        db,
        "on_topic",
        "Recovering utterance boundaries",
        "A conditional random field identifies utterance boundaries in spontaneous speech.",
    )
    add(
        db,
        "other_field",
        "Conditional random fields for image segmentation",
        "We use a conditional random field to label pixels in an image.",
    )
    add(
        db,
        "topic_only",
        "Segmenting spoken utterances",
        "We predict utterance boundaries in spontaneous speech with an acoustic classifier.",
    )
    remember_selection(db, "reading", 2, "ask", excerpt, "这里的条件随机场如何建模？")
    db.update_paper_user_state("seed", {"notes": "关注口语的边界识别。"})
    papers = results(client)
    assert papers[0]["id"] == "on_topic"
    assert papers[0]["research_match"]["terms"][0] == "conditional random field"
    assert papers[0]["research_match"]["page"] == 2
    assert "other_field" in {p["id"] for p in papers}


@pytest.mark.parametrize(
    "sentence",
    [
        "每个类别只有少量标注样本怎么分类？",
        "每类只有三个有标签的例子，应该如何训练分类器？",
        "在每个任务仅有几个标注样本时如何学习？",
    ],
)
def test_few_shot_description_requires_a_small_labeled_set_per_class_or_task(sentence):
    assert fingerprint("few shot learning") in private_terms(sentence)


@pytest.mark.parametrize(
    "sentence",
    ["少量数据用了很久。", "我们给每个类别标注了数千个样本。", "只有少量用户在审核标注。"],
)
def test_low_volume_alone_does_not_mean_few_shot_learning(sentence):
    assert fingerprint("few shot learning") not in private_terms(sentence)


def test_two_methods_in_a_paper_can_be_supported_by_a_question_and_an_independent_note(library):
    from src.services.research_similarity import AutomaticMatcher
    from tests.test_method_matching import focused_source

    db, _, client = library
    quote = "We use knowledge distillation to train the student."
    add(
        db,
        "seed",
        "Learning from limited examples",
        quote + " We also use contrastive learning for the student on a small training set.",
    )
    document(db, "reading", "seed")
    add(
        db,
        "same",
        "Knowledge distillation for students",
        "We use knowledge distillation to train the student on a small training set.",
    )
    add(
        db,
        "joint",
        "Generalization across domains",
        "Our method combines knowledge distillation and contrastive learning.",
    )
    add(
        db,
        "contrast",
        "Contrastive learning",
        "We use contrastive learning to learn representations.",
    )
    add(db, "other", "Random forests", "We use random forests to classify images.")
    remember_selection(db, "reading", 4, "ask", quote, "知识蒸馏的损失怎么设计？")
    assert results(client)[0]["id"] == "same"
    db.update_paper_user_state("seed", {"notes": "还想看对比学习的作用。另一个课题要搜随机森林。"})
    rec = results(client)
    assert rec[0]["id"] == "joint"
    assert rec[0]["research_match"]["terms"][:2] == [
        "knowledge distillation",
        "contrastive learning",
    ]
    assert rec[0]["research_match"]["page"] == 4
    assert "笔记中的「对比学习」" in " ".join(rec[0]["recommendation_reasons"])
    assert next(i for i, p in enumerate(rec) if p["id"] == "contrast") < next(
        i for i, p in enumerate(rec) if p["id"] == "other"
    )
    pool = [
        {"id": "one", "title": "Knowledge distillation and contrastive learning", "match_text": ""},
        {"id": "two", "title": "Random forests", "match_text": ""},
    ]
    _, (q,) = AutomaticMatcher([focused_source(db)])._prepare(pool)
    assert q.complements == {"contrastive learning"}


def test_copying_the_question_excerpt_into_a_note_creates_no_second_method(library):
    from src.services.research_similarity import AutomaticMatcher
    from tests.test_method_matching import focused_source

    db, _, _ = library
    quote = "We use contrastive learning with knowledge distillation."
    add(db, "seed", "Training a student", quote)
    document(db, "reading", "seed")
    remember_selection(db, "reading", 1, "ask", quote, "知识蒸馏怎么做？")
    db.update_paper_user_state("seed", {"notes": quote})
    pool = [
        {"id": "a", "title": "Contrastive learning and knowledge distillation", "match_text": ""}
    ]
    _, (q,) = AutomaticMatcher([focused_source(db)])._prepare(pool)
    assert not q.complements


def test_a_combination_is_an_application_unless_it_is_only_a_baseline():
    from src.services.research_methods import usage

    for name in ("knowledge distillation", "contrastive learning"):
        assert (
            usage(name, {}, "our network combines knowledge distillation and contrastive learning.")
            == 1
        )
        assert (
            usage(
                name,
                {},
                "we compare against a baseline combining knowledge distillation and contrastive learning.",
            )
            < 0.2
        )


@pytest.mark.parametrize(
    "title",
    ["Few-shot audio classification", "Few-shot relation learning", "Few shot object detection"],
)
def test_method_can_contain_an_intervening_task_name(title):
    assert fingerprint("few shot learning") in private_terms(title)


@pytest.mark.parametrize(
    "text",
    [
        "Few-shot prompts for classification.",
        "Few examples. Shot detection.",
        "A few-shot prompt is given before learning.",
    ],
)
def test_few_shot_prompt_is_not_a_training_method(text):
    assert fingerprint("few shot learning") not in private_terms(text)


def test_short_method_note_also_keeps_its_application(library):
    db, _, client = library
    add(
        db,
        "seed",
        "Machine faults in industrial machines",
        "We use few-shot learning for acoustic fault detection with little labeled data.",
    )
    add(
        db,
        "near",
        "Few-shot acoustic fault detection",
        "We recognize industrial machine faults with very few training examples.",
    )
    add(
        db,
        "far",
        "Few-shot learning for facial recognition",
        "Few-shot learning classifies images from a camera.",
    )
    db.update_paper_user_state("seed", {"notes": "每个类别只有少量标注样本怎么分类？"})
    items = results(client)
    assert items[0]["id"] == "near"
    assert items[0]["research_match"]["terms"][0] == "few shot learning"
    assert any(p["id"] == "far" for p in items)


def test_short_note_uses_the_paper_when_other_candidates_also_advertise_the_method(library):
    db, _, client = library
    add(
        db,
        "seed",
        "Automatic event segmentation in sports clips",
        "We use conditional random fields to segment soccer events in sports clips.",
    )
    add(
        db,
        "near",
        "Event segmentation in soccer",
        "A conditional random field segments soccer events in sports clips.",
    )
    add(
        db, "far", "Conditional random fields for images", "We segment pixels in images with a CRF."
    )
    db.update_paper_user_state("seed", {"notes": "条件随机场"})
    assert results(client)[0]["id"] == "near"


def test_source_confirmed_note_can_surface_a_relevant_alternative_in_a_crowded_list(library):
    db, _, client = library
    quote = "We use a support vector machine."
    add(
        db,
        "seed",
        "Crack detection in concrete bridges",
        quote + " We also use a decision tree to detect cracks in concrete bridges.",
    )
    document(db, "reading", "seed")
    for i, task in enumerate(("films", "sports", "videos", "tourism", "meals", "handwriting")):
        add(
            db,
            "b" + str(i),
            "Support vector machines for " + task,
            "We use a support vector machine for " + task + ".",
        )
    add(
        db,
        "target",
        "Decision trees in structural engineering",
        "We use a decision tree to detect cracks in bridges.",
    )
    remember_selection(db, "reading", 3, "ask", quote, "支持向量机如何使用？")
    db.update_paper_user_state("seed", {"notes": "也需要看决策树。"})
    ranked = results(client)[:5]
    assert any(p["id"].startswith("b") for p in ranked)
    target = next(p for p in ranked if p["id"] == "target")
    assert target["research_match"]["terms"][0] == "decision tree"
    assert "笔记" in " ".join(target["recommendation_reasons"])
