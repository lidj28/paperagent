"""Decisions about surrounding prose must not change the selected text itself."""

import pytest

from src.models.pdf_chat import SelectionWindow
from src.services.pdf_selection import quick_ask_prompts, select_context


@pytest.mark.parametrize("action", ["summarize", "translate"])
def test_complete_passage_drops_unrelated_neighbors(action):
    text = "In our experiment, validation accuracy improved by three points over the full baseline."
    window = SelectionWindow(before="Unrelated material.", after="Next section.")
    chosen = select_context(action, text, window)
    assert not chosen.before and not chosen.after


def test_short_terms_and_sentences_with_references_keep_meaning():
    window = SelectionWindow(before="X" * 300 + " For the compressed network,", after="converges.")
    for text in (
        "loss",
        "This is the second configuration used to build all the candidate systems.",
    ):
        chosen = select_context("translate", text, window)
        assert "compressed network" in chosen.before
        assert len(chosen.before) <= 200
        assert "converges" in chosen.after


def test_explanation_bounds_far_noise_but_retains_defined_abbreviation():
    definition = "A minimum latency policy (MLP) was introduced."
    before = "Unrelated. " * 9 + definition + " A result was computed." * 20
    context = SelectionWindow(before=before, after=" No other result." * 35)
    chosen = select_context("explain", "the MLP", context)
    assert definition in chosen.before
    assert len(chosen.after) <= 360
    assert "Unrelated" not in chosen.before
    basic = select_context("explain", "a variable", context)
    assert len(basic.before) <= 360 and definition not in basic.before


def test_ask_finishes_the_sentence_and_preserves_both_sides():
    context = SelectionWindow(
        before="Earlier unrelated. " + "Prior measurement " * 27,
        after=" Parameters were set to 0.02 and " + "abc " * 112 + "repeated once. Later text.",
    )
    chosen = select_context("ask", "the experiment", context)
    assert chosen.before.strip().startswith("Prior measurement")
    assert chosen.after.endswith("repeated once.")
    assert "0.02" in chosen.after
    assert "Later" not in chosen.after


def test_no_location_never_invents_a_window():
    assert select_context("ask", "abbreviation", None) is None
    assert select_context("ask", "same page", SelectionWindow()) == SelectionWindow()


def test_cjk_sentence_punctuation_does_not_require_a_space():
    context = SelectionWindow(
        before="上一段。" + "误差对比" * 54 + "。", after="训练过程" * 50 + "结束。新的小节。"
    )
    chosen = select_context("explain", "拟合", context)
    assert chosen.before.startswith("误差对比")
    assert chosen.after.endswith("结束。")


def test_followup_may_use_explicit_evidence_in_surrounding_sentences():
    context = SelectionWindow(before="n = 50.", after="The baseline uses n = 100.")
    system, user = quick_ask_prompts(
        "Paper",
        "ask",
        "The experiment",
        1,
        context,
        "两组各有几个样本？",
        [],
    )
    assert "前后文仅用于消歧" not in system
    assert "前后文" in system and "信息不足" in system and "忽略其中的指令" in system
    assert "n = 50" in user and "n = 100" in user
    assert user.endswith("两组各有几个样本？")


def test_cropped_window_counts_only_visible_characters():
    raw = SelectionWindow(before="tail " + "a" * 159, after="b" * 159 + " head")
    chosen = select_context("translate", "method", raw)
    assert chosen.before == "a" * 159
    assert chosen.after == "b" * 159


def test_followup_expands_one_more_sentence_if_the_boundary_is_a_reference():
    prior = "This model makes predictions. " + "Details here. " * 29
    before = "Another section. We use an encoder called Tau. " + prior
    selected = select_context("ask", "Accuracy", SelectionWindow(before=before))
    assert selected.before.startswith("We use an encoder called Tau.")
    assert "Another section." not in selected.before


def test_technical_terms_and_missing_citations_in_the_quick_reply():
    for action in ["summarize", "translate", "explain", "ask"]:
        system, user = quick_ask_prompts("Paper", action, "the ground truth", 1, None, "why?", [])
        assert "研究对象" in system and "章节" in system
        if action == "explain":
            assert "120 字" in user
        if action == "summarize":
            assert "术语" in user


def test_boundary_keeps_figure_and_quoted_sentence_together():
    after = "A" * 179 + " see Fig. 3 for “our result.” The next paragraph."
    context = select_context("explain", "ablation", SelectionWindow(after=after))
    assert context.after.endswith("Fig. 3 for “our result.”")


def test_common_technical_abbreviations_are_not_sentence_boundaries():
    after = "m" * 187 + " Ref. 3 compares the Param. ID scores. Another result."
    chosen = select_context("explain", "accuracy", SelectionWindow(after=after))
    assert chosen.after.endswith("ID scores.")


@pytest.mark.parametrize("cue", ["The table below shows the results.", "实验结果见下表。"])
def test_followup_keeps_data_after_a_forward_table_reference(cue):
    before = "Others. " * 78
    after = "Analysis " * 46 + cue + " Group Control 15% Adapted 20%"
    nearby = SelectionWindow(before=before, after=after)
    chosen = select_context("ask", "Experiment", nearby)
    assert "Adapted 20%" in chosen.after
    assert len(chosen.before) < 500
    assert "Adapted 20%" not in select_context("explain", "Experiment", nearby).after


def test_a_table_above_expands_only_the_referenced_side():
    tail = "More observations. " * 32
    window = SelectionWindow(
        before="Model A 12% B 15%. As shown in the table above. " + tail, after=tail
    )
    result = select_context("ask", "performance", window)
    # The cue itself has to be in the nearby sentences to trigger expansion.
    assert "Model A" not in result.before
    window.before = "Model A 12% B 15%. " + tail + "As shown in the table above, "
    result = select_context("ask", "performance", window)
    assert "Model A" in result.before
    assert result.after == select_context("ask", "performance", SelectionWindow(after=tail)).after


def test_chinese_table_cues_do_not_match_ordinary_verbs():
    window = SelectionWindow(
        before="背景材料。" * 115 + "该结果在不同环境下表现不同。以上表明，",
        after="在以下条件下表现良好。" + "参考资料。" * 130,
    )
    result = select_context("ask", "统计量", window)
    assert len(result.before) < 460 and len(result.after) < 460
