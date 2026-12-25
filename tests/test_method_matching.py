"""Evidence fusion, method aliases, and evidence for method-level retrieval."""

from src.services.research_interests import automatic_sources, remember_selection
from src.services.research_similarity import fingerprint
from tests.discovery_support import isolated_library as isolated_library
from tests.test_research_interests import add, results
from tests.test_research_memory import document


def focused_source(db):
    with db._connect() as conn:
        sources, _, _ = automatic_sources(conn)
    assert len(sources) == 1
    return sources[0]


def test_equal_passages_do_not_depend_on_the_input_channel_or_sentence_boundary(library):
    db, _, client = library
    add(db, "seed", "Efficient processing of signals")
    document(db, "paper", "seed")
    first = "Sparse attention compresses long sequences."
    second = "Sparse attention reduces activation memory."
    add(db, "a", "Sparse attention with bounded memory")
    add(db, "b", "Long sequences and token compression")
    add(db, "c", "Studying activation memory for training")
    db.update_paper_user_state(
        "seed", {"reading_status": "read", "is_read": 1, "notes": first + " " + second}
    )
    expected = focused_source(db).emphasis
    assert expected[fingerprint("sparse attention")] > expected[fingerprint("activation memory")]
    original = [(p["id"], p["recommendation_score"]) for p in results(client)]
    assert original
    db.update_paper_user_state("seed", {"notes": second})
    remember_selection(db, "paper", 3, "explain", first)
    combined = focused_source(db)
    assert combined.emphasis == expected
    assert [(p["id"], p["recommendation_score"]) for p in results(client)] == original
    assert combined.provenance[fingerprint("sparse attention")][1:] == ("paper", 3)
    with db._connect() as conn:
        conn.execute("DELETE FROM research_signals")
    db.update_paper_user_state("seed", {"notes": first})
    remember_selection(db, "paper", 1, "explain", second)
    assert focused_source(db).emphasis == expected


def test_identical_note_and_selection_keep_one_vote_and_prefer_the_real_page(library):
    db, _, _ = library
    add(db, "seed", "Several ways to generate documents")
    document(db, "paper", "seed")
    quote = "Incorporate sparse attention with a sliding window."
    remember_selection(db, "paper", 3, "explain", quote)
    original = focused_source(db)
    db.update_paper_user_state("seed", {"notes": quote.upper()})
    remember_selection(db, "paper", 3, "summarize", "  " + quote + "  ")
    duplicate = focused_source(db)
    assert duplicate.emphasis == original.emphasis
    assert duplicate.weight == original.weight
    assert duplicate.provenance[fingerprint("sparse attention")] == ("选区问答", "paper", 3)
    assert duplicate.notes == duplicate.selections == 1


def test_repeated_theme_has_bounded_strength_and_keeps_the_most_specific_page(library):
    db, _, _ = library
    add(db, "seed", "Several ways to generate documents")
    document(db, "paper", "seed")
    for i in range(12):
        remember_selection(db, "paper", 2, "explain", "Sparse attention (" + str(i) + ").")
    remember_selection(
        db, "paper", 4, "ask", "Sparse attention in a second design", "Sparse attention?"
    )
    value = focused_source(db)
    term = fingerprint("sparse attention")
    assert value.emphasis[term] == 5
    assert value.provenance[term][1:] == ("paper", 4)


def test_english_acronym_plural_and_chinese_mention_find_the_full_method(library):
    from tests.test_research_interests import directions, profile

    db, _, client = library
    add(db, "seed", "Surface analysis")
    document(db, "book", "seed")
    add(db, "rnn", "Recurrent neural networks for forecasting")
    add(db, "crf", "Fast inference for CRFs")
    add(db, "cn", "基于条件随机场的实体抽取")
    add(db, "other", "Convolutional networks for weather prediction")
    remember_selection(db, "book", 3, "explain", "RNNs")
    remember_selection(db, "book", 1, "ask", "A sequence predictor", "条件随机场适用吗")
    matches = {p["id"]: p["research_match"] for p in results(client)}
    assert set(matches) == {"rnn", "crf", "cn"}
    assert matches["rnn"]["page"] == 3 and matches["crf"]["page"] == matches["cn"]["page"] == 1
    assert "conditional random field" in matches["crf"]["terms"]
    assert "recurrent neural network" in directions(profile(client))


def test_method_mechanism_bridges_different_words_without_triggering_on_classrooms(library):
    db, _, client = library
    add(db, "seed", "Smaller architectures for production")
    document(db, "book", "seed")
    add(db, "target", "Improving compact estimators via knowledge distillation")
    add(db, "school", "An educational survey of computer science in primary schools")
    add(db, "teacher", "Reductions in class size by a school district")
    remember_selection(db, "book", 3, "explain", "Train a student on the teacher's soft targets.")
    found = results(client)
    assert [p["id"] for p in found] == ["target"]
    match = found[0]["research_match"]
    assert "knowledge distillation" in match["terms"] and match["page"] == 3
    assert "方法" in " ".join(found[0]["recommendation_reasons"])
    with db._connect() as conn:
        conn.execute("DELETE FROM research_signals")
    remember_selection(
        db, "book", 3, "explain", "The teacher and the student chose their classroom."
    )
    assert not results(client)


def test_focused_technique_outranks_topic_and_an_incidental_baseline(library):
    db, _, client = library
    add(
        db,
        "seed",
        "Radar satellite imagery for estimating soil moisture",
        "We use a support vector machine to estimate soil moisture in radar satellite imagery.",
    )
    document(db, "study", "seed")
    db.update_paper_user_state("seed", {"reading_status": "read", "is_read": 1})
    add(
        db,
        "topic",
        "Radar satellite imagery for soil moisture monitoring",
        "We compare with a support vector machine baseline. We use regression trees on satellite imagery.",
    )
    add(
        db,
        "real",
        "A fast support-vector machine for voice recognition",
        "We train a support vector machine on pairs of audio recordings.",
    )
    remember_selection(
        db, "study", 2, "ask", "The training procedure.", "How is the SVM kernel chosen?"
    )
    found = results(client)
    assert found[0]["id"] == "real"
    assert found[0]["research_match"]["page"] == 2
    assert "support vector machine" in found[0]["research_match"]["terms"]


def test_local_definitions_connect_unseen_acronyms_but_ambiguous_ones_do_not_spread(library):
    db, _, client = library
    add(db, "seed", "Investigating adaptive routing")
    document(db, "study", "seed")
    add(db, "definition", "Piecewise quadratic regression (PQR) for smoothing measurements")
    add(db, "abbr", "PQR for sensor calibration")
    remember_selection(db, "study", 2, "explain", "Piecewise quadratic regression")
    assert {p["id"] for p in results(client)} == {"abbr", "definition"}
    add(db, "collision", "Parallel queue rebuilding (PQR) for data transfer")
    assert [p["id"] for p in results(client)] == ["definition"]


def test_technical_word_forms_and_uk_spellings_can_match(library):
    db, _, client = library
    add(db, "seed", "Sparse predictions")
    document(db, "study", "seed")
    add(db, "named", "Regularization for sequence labeling")
    remember_selection(db, "study", 4, "explain", "Regularisation for sequence labelling")
    found = results(client)
    assert [p["id"] for p in found] == ["named"]
    assert "sequence labeling" in found[0]["research_match"]["terms"]


def test_long_procedural_passage_does_not_replace_the_research_problem(library):
    db, _, client = library
    procedure = "We repeat the experiment under five random seeds and estimate variance with bootstrap samples."
    extra = "We report confidence intervals across all runs."
    subject = "Overlapping speaker diarization in acoustic mixtures"
    add(
        db,
        "seed",
        subject,
        "We study overlapping speaker diarization. We segment and cluster utterances in acoustic mixtures. "
        + procedure
        + " "
        + extra,
    )
    db.update_paper_user_state("seed", {"reading_status": "read", "is_read": 1, "notes": extra})
    document(db, "paper", "seed")
    add(
        db,
        "true",
        "Speaker diarization for overlapping acoustic mixtures",
        "We segment overlapping utterances and cluster speakers.",
    )
    add(
        db,
        "noise",
        "Random samples of company profits",
        "We estimate variance under five random seeds. We report confidence intervals for business forecasts.",
    )
    remember_selection(db, "paper", 3, "explain", procedure)
    assert results(client)[0]["id"] == "true"


def test_cache_follows_replaced_abstracts_and_forgotten_evidence(library):
    db, _, client = library
    add(db, "seed", "Among several families of models")
    document(db, "paper", "seed")
    add(db, "target", "Audio processing", "We use graph convolutional networks.")
    remember_selection(db, "paper", 1, "explain", "GCN")
    assert [p["id"] for p in results(client)] == ["target"]
    with db._connect() as conn:
        conn.execute(
            "UPDATE papers SET abstract='We model environmental signals.' WHERE id='target'"
        )
    assert not results(client)
    with db._connect() as conn:
        conn.execute(
            "UPDATE papers SET abstract='We use graph convolutional networks.' WHERE id='target'"
        )
    assert results(client)
    with db._connect() as conn:
        conn.execute("DELETE FROM research_signals")
    assert not results(client)


def test_method_use_is_distinguished_from_a_baseline_in_a_previous_sentence():
    from src.services.research_methods import usage

    compare = "we compare with random forests. we train a support vector machine."
    assert usage("support vector machine", {}, compare) == 1.0
    assert usage("support vector machine", {}, "we compare against a support vector machine.") < 0.3


def test_long_passage_does_not_turn_an_incidental_method_into_a_hard_preference(library):
    db, _, client = library
    add(
        db,
        "seed",
        "Cross-lingual alignment of idiomatic phrases",
        "Our method identifies idiomatic phrases from parallel bilingual dictionaries. We first evaluate word embeddings. We then align idiomatic phrases using parallel dictionaries.",
    )
    document(db, "source", "seed")
    add(
        db,
        "relevant",
        "Cross-lingual alignment of phrases in bilingual dictionaries",
        "We align idiomatic phrases across parallel dictionaries.",
    )
    add(
        db,
        "other",
        "Word embeddings and bilingual dictionaries",
        "We first evaluate word embeddings on small bilingual dictionaries.",
    )
    remember_selection(
        db,
        "source",
        1,
        "explain",
        "We first evaluate word embeddings. As part of this experiment our team uses an optional external evaluation toolkit with open parameters and random initialisation. We then align idiomatic phrases using parallel dictionaries.",
    )
    assert results(client)[0]["id"] == "relevant"


def test_technique_mention_only_as_an_alternative_does_not_count_as_a_method_recommendation(
    library,
):
    db, _, client = library
    add(db, "seed", "Photometric signals")
    document(db, "study", "seed")
    add(
        db,
        "compared",
        "Classifying regional audio feeds",
        "We compare against an SVM baseline. Our method uses a deep classifier.",
    )
    add(
        db,
        "actual",
        "Bounded memory solvers",
        "We train support vector machines to classify new points.",
    )
    remember_selection(db, "study", 2, "explain", "SVMs")
    assert [p["id"] for p in results(client)] == ["actual"]


def test_explicit_question_keeps_its_method_when_selection_and_note_cover_another_topic(library):
    db, _, client = library
    add(
        db,
        "seed",
        "Deep networks for image retrieval",
        "Large batch sizes improve visual image retrieval. Image retrieval benefits from learning with hard negatives.",
    )
    document(db, "paper", "seed")
    quote = "Image retrieval benefits from learning with hard negatives. A simple convolutional neural network improves visual image retrieval under large batch sizes."
    db.update_paper_user_state(
        "seed",
        {
            "reading_status": "read",
            "is_read": 1,
            "notes": "Image retrieval with hard negatives and large batch sizes",
        },
    )
    add(db, "topic", "Visual image retrieval with hard negatives", quote)
    add(
        db,
        "method",
        "Knowledge distillation for efficient translation",
        "A compact student learns from a teacher.",
    )
    remember_selection(db, "paper", 5, "ask", quote, "Could knowledge distillation help?")
    remember_selection(db, "paper", 5, "explain", quote)
    first = results(client)[0]
    assert first["id"] == "method"
    assert first["research_match"]["page"] == 5
    assert first["research_match"]["terms"][0] == "knowledge distillation"
    assert focused_source(db).selections == 1


def test_explicit_question_in_an_attached_thread_is_not_outvoted_by_a_long_quote(library):
    from tests.test_research_interests import selected

    db, _, client = library
    add(
        db,
        "seed",
        "Human pose forecasting with recurrent neural networks",
        "A recurrent neural network predicts human pose from videos.",
    )
    document(db, "reading", "seed")
    quote = "Human pose forecasting from videos with a recurrent neural network can leverage past movements and multiple camera angles."
    add(db, "background", "Human pose forecasting from camera angles", quote)
    add(db, "method", "Hidden Markov models of rainfall")
    selected(db, "reading", quote, "能用隐马尔可夫模型吗？", page=3)
    first = results(client)[0]
    assert first["id"] == "method" and first["research_match"]["page"] == 4


def test_an_existing_plural_acronym_signal_is_supported_without_rewriting_it(library):
    import json
    from datetime import datetime

    db, _, client = library
    add(db, "seed", "An introduction")
    document(db, "paper", "seed")
    add(db, "match", "Conditional random fields for entity linking")
    # Version 17 did not expand CRFs and kept the plural in the token digest.
    old = json.dumps({fingerprint("crfs"): 1})
    with db._connect() as conn:
        conn.execute(
            "INSERT INTO research_signals(session_id,page,selection_key,terms,updated_at) VALUES(?,?,?,?,?)",
            ("paper", 4, fingerprint("legacy"), old, datetime.now().isoformat()),
        )
    hits = results(client)
    assert [p["id"] for p in hits] == ["match"]
    assert hits[0]["research_match"]["page"] == 4
    with db._connect() as conn:
        assert conn.execute("SELECT terms FROM research_signals").fetchone()[0] == old


def test_chinese_mechanism_descriptions_retrieve_english_methods_without_disclosing_the_note(
    library,
):
    db, _, client = library
    add(db, "seed", "Several research problems")
    add(db, "kd", "Knowledge distillation for facial expression models")
    add(db, "lora", "Efficient LoRA for long sequences")
    add(db, "contrastive", "Contrastive learning for video classification")
    add(db, "none", "An analysis of supervised training")
    for text, target in (
        ("实验甲，让学生模型拟合教师模型的软标签", "kd"),
        ("实验乙，冻结主干权重，用低秩矩阵更新", "lora"),
        ("实验丙，用对比损失把正样本拉近", "contrastive"),
    ):
        db.update_paper_user_state("seed", {"notes": text})
        hits = results(client)
        assert [p["id"] for p in hits] == [target]
        assert "实验" not in str(hits[0]["research_match"])
    db.update_paper_user_state("seed", {"notes": "学生和教师讨论低秩矩阵的数学性质"})
    assert not results(client)


def test_chinese_baseline_context_is_not_explained_as_a_shared_method(library):
    db, _, client = library
    add(db, "seed", "A new topic")
    document(db, "book", "seed")
    add(db, "baseline", "图像滤波", "我们将支持向量机作为对比基线，重点关注其他方案。")
    add(db, "method", "环境预测", "本文使用支持向量机拟合降雨时间序列。")
    remember_selection(db, "book", 2, "explain", "Support vector machines")
    assert [p["id"] for p in results(client)] == ["method"]


def test_technical_concept_survives_chinese_fragments_within_existing_budgets(library):
    from src.services.research_similarity import private_terms

    db, _, client = library
    add(db, "seed", "Paper")
    document(db, "book", "seed")
    add(db, "kd", "Model merging via multi-teacher knowledge distillation")
    question = "让学生模型拟合教师模型给出的软标签怎么实现？"
    requested = fingerprint("knowledge distillation")
    terms = private_terms(question, 32)
    assert len(terms) <= 32 and requested in terms
    passage = "请解释这篇工作中各个实验设置对于跨语言迁移和资源有限场景的影响。" * 2
    long_note = private_terms(passage + "训练期间还要控制不同训练样本的质量及模型规模。" + question)
    assert len(long_note) <= 96 and requested in long_note
    remember_selection(db, "book", 2, "ask", "This method.", question)
    assert requested in focused_source(db).questions
    assert [p["id"] for p in results(client)] == ["kd"]
    assert results(client)[0]["research_match"]["page"] == 2


def test_reading_a_paper_that_only_rejects_a_baseline_is_not_positive_method_evidence(library):
    db, _, client = library
    add(
        db,
        "seed",
        "Superpixels in paintings",
        "Unlike a support vector machine, we use connected components.",
    )
    db.update_paper_user_state("seed", {"reading_status": "read", "is_read": 1})
    add(db, "wrong", "Support vector machines for gene ranking")
    assert results(client) == []
    document(db, "paper", "seed")
    remember_selection(
        db, "paper", 2, "ask", "Unlike a support vector machine", "Why compare against an SVM?"
    )
    assert [r["id"] for r in results(client)] == ["wrong"]


def test_an_explicit_result_is_not_drowned_out_by_the_source_method(library):
    db, _, client = library
    claim = "Our results show that annotation costs decline sharply across hospitals with consistent review policies."
    method = (
        "We propose a convolutional neural network for identifying lung lesions in radiographs."
    )
    add(db, "seed", "Identifying lung lesions in radiographs", method + " " + method + " " + claim)
    db.update_paper_user_state("seed", {"reading_status": "read", "is_read": 1, "notes": claim})
    add(db, "topic", "Identifying lung lesions in hospital radiographs", method)
    add(
        db,
        "finding",
        "Hospital review policies",
        "Annotation costs decline sharply across hospitals with consistent review policies.",
    )
    assert results(client)[0]["id"] == "finding"


def test_method_in_overview_list_is_weak_but_a_focused_review_or_experiment_still_counts(library):
    db, _, client = library
    add(db, "source", "Paper")
    document(db, "book", "source")
    add(
        db,
        "overview",
        "A survey of sequence labeling",
        "We cover approaches including HMMs, CRFs and structured perceptrons.",
    )
    add(db, "cn", "序列标注概述", "本文综述了多种技术，例如隐马尔可夫模型、条件随机场等。")
    add(
        db,
        "tutorial",
        "An introduction to sequence tagging",
        "This tutorial covers several methods such as CRFs and neural networks.",
    )
    add(
        db,
        "focused",
        "A survey of conditional random fields",
        "This tutorial covers several models.",
    )
    add(
        db,
        "actual",
        "A survey of a speech corpus",
        "We use a CRF to annotate several kinds of data.",
    )
    add(
        db,
        "list",
        "Tagging phrases",
        "Our experiments involve three architectures, including a CRF.",
    )
    remember_selection(db, "book", 1, "ask", "This approach.", "条件随机场怎么用？")
    assert {p["id"] for p in results(client)} == {"focused", "actual", "list"}


def test_paper_background_selected_for_its_research_question_remains_searchable(library):
    db, _, client = library
    issue = "An open question is how to control annotation bias from different review policies across hospitals."
    method = (
        "We detect lung lesions with deep convolutional neural networks trained on radiographs."
    )
    add(db, "seed", "Lung lesion detection in radiographs", issue + " " + method + " " + method)
    document(db, "paper", "seed")
    add(db, "task", "Detection of lung lesions in radiographs", method)
    add(
        db,
        "issue",
        "How to control annotation bias from different review policies",
        "We compare review policies across hospitals.",
    )
    remember_selection(db, "paper", 2, "explain", issue)
    assert results(client)[0]["id"] == "issue"
