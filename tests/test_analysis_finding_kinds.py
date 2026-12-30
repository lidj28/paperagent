"""finding 的「实质性」校验层

锚点闸门管形式（有没有出处），这一层管内容（做的是哪一类核查）。
实测基线：58 条 findings 里约 78% 是自证一致性复述，锚点全合规。
"""
from src.services.analysis.state import (
    AnalysisRunState,
    FINDING_KINDS,
    SUBSTANTIVE_KINDS,
    claim_signature,
    min_substantive,
)


def _state(pages: int = 20, budget: int = 30) -> AnalysisRunState:
    return AnalysisRunState(paper_id="p1", page_count=pages, budget=budget)


# ---------------------------------------------------------------- kind 本身
def test_missing_kind_is_rejected_with_the_full_menu():
    _, err = _state().validate_finding("", ["[p.3]"])
    assert err
    for name in FINDING_KINDS:
        assert name in err, f"拒收信息里应列出 {name}，否则模型只能猜"
    assert "自证一致性" in err


def test_unknown_kind_is_rejected():
    _, err = _state().validate_finding("consistency", ["[p.3]"], detail="x" * 50)
    assert err and "consistency" in err


def test_anchor_gate_still_runs_first():
    _, err = _state().validate_finding("context", ["随便写的一句话"])
    assert err and "锚点" in err


# ---------------------------------------------------------------- contradiction
def test_contradiction_needs_two_distinct_pages():
    s = _state()
    _, err = s.validate_finding("contradiction", ["[p.4]"], detail="x" * 50)
    assert err and "两处" in err
    # 同一页写两次不算两处
    _, err = s.validate_finding("contradiction", ["[p.4]", "[p.4]"], detail="x" * 50)
    assert err


def test_contradiction_needs_a_real_explanation():
    _, err = _state().validate_finding("contradiction", ["[p.4]", "[p.11]"], detail="对不上")
    assert err and "detail" in err


def test_contradiction_accepted():
    ok, err = _state().validate_finding(
        "contradiction", ["[p.4]", "[p.11]"],
        detail="p.4 的 Table 1 写 GRPO 在 AIME24 得 32.1，p.11 的正文却说同一设置下是 35.0，两处对不上。",
        confidence="high",
    )
    assert err is None
    assert ok["kind"] == "contradiction" and ok["confidence"] == "high"


# ---------------------------------------------------------------- recompute
def test_recompute_without_arithmetic_is_rejected():
    _, err = _state().validate_finding(
        "recompute", ["[p.1]"], detail="我复算了一遍，发现摘要的说法不成立"
    )
    assert err and "算式" in err


def test_recompute_accepted():
    ok, err = _state().validate_finding(
        "recompute", ["[p.1]", "[p.6]"],
        detail="Table 1: 13.9→54.2，54.2-13.9=40.3pp；摘要写成 54.5% 是把百分点当了百分比。",
    )
    assert err is None and ok["kind"] == "recompute"


def test_recompute_needs_a_page_anchor():
    _, err = _state().validate_finding(
        "recompute", ["https://arxiv.org/abs/2401.12345"], detail="1+1=2 且 3-1=2"
    )
    assert err and "[p.N]" in err


# ---------------------------------------------------------------- external
def test_external_without_outside_source_is_rejected():
    _, err = _state().validate_finding("external", ["[p.7]"], detail="跟原文核对过了")
    assert err and ("URL" in err or "paper_id" in err)


def test_external_accepted_even_when_the_numbers_agree():
    """跨源一致也算实质 —— 它本来可能不一致，与论文自证一致性不同"""
    ok, err = _state().validate_finding(
        "external", ["[p.7]", "https://arxiv.org/abs/2401.12345"],
        detail="Table 2 里 GRPO 的 32.1 与被引原文 Table 3 一致。",
    )
    assert err is None and ok["kind"] == "external"


# ---------------------------------------------------------------- gap
def test_gap_confidence_is_capped_at_medium():
    """存在性否定要穷尽全文才成立，只读了几页不能填 high"""
    ok, err = _state().validate_finding(
        "gap", ["[p.9]"],
        detail="在已读的 p.8-12 范围内，消融表没有单独去掉 dynamics loss 这一项。",
        confidence="high",
    )
    assert err is None
    assert ok["confidence"] == "medium"


def test_gap_needs_scope_in_detail():
    _, err = _state().validate_finding("gap", ["[p.9]"], detail="没有消融", confidence="low")
    assert err and "范围" in err


# ---------------------------------------------------------------- context
def test_context_is_accepted_but_not_substantive():
    s = _state()
    ok, err = s.validate_finding("context", ["[p.2]"])
    assert err is None
    s.add_finding(claim="本文在 ALFWorld 上做实验", anchors=ok["anchors"], kind="context")
    assert len(s.findings) == 1
    assert s.substantive_findings == []
    assert "context" not in SUBSTANTIVE_KINDS


def test_substance_status_counts_only_substantive():
    s = _state(budget=30)
    s.add_finding(claim="背景一", anchors=["[p.1]"], kind="context")
    s.add_finding(claim="背景二", anchors=["[p.2]"], kind="context")
    assert s.substance_status() == (0, 2, False)
    s.add_finding(claim="复算不符", anchors=["[p.3]"], kind="recompute")
    s.add_finding(claim="缺了消融", anchors=["[p.4]"], kind="gap")
    assert s.substance_status() == (2, 2, True)


# ---------------------------------------------------------------- 门槛与判重
def test_min_substantive_scales_with_budget():
    assert min_substantive(12) == 1      # quick
    assert min_substantive(30) == 2      # standard
    assert min_substantive(60) == 3      # deep
    assert min_substantive(100) == 3     # research


def test_near_duplicate_is_flagged_not_rejected():
    s = _state()
    first = s.add_finding(claim="Table 2 的 GRPO 分数与被引原文对不上", anchors=["[p.5]"], kind="context")
    second = s.add_finding(claim="Table 2 的 GRPO 分数与被引原文对不上。", anchors=["[p.5]"], kind="context")
    assert second.near_duplicate_of == first.id
    assert len(s.findings) == 2, "判重只标记，不拒收 —— 可能是修正版"


def test_different_claims_are_not_flagged():
    s = _state()
    s.add_finding(claim="消融实验缺了 dynamics loss 这一项", anchors=["[p.5]"], kind="context")
    second = s.add_finding(claim="摘要的 54.5% 复算后是 40.3 个百分点", anchors=["[p.1]"], kind="context")
    assert second.near_duplicate_of == ""


def test_claim_signature_handles_chinese_and_english():
    assert claim_signature("ab") == {"ab"}
    assert claim_signature("") == set()
    assert "复算" in claim_signature("复算不符")


# ---------------------------------------------------------------- todo.expect
def test_todo_expect_roundtrips_and_rejects_garbage():
    s = _state()
    s.apply_todos([
        {"text": "复算摘要里的 54.5%", "expect": "recompute"},
        {"text": "随便看看", "expect": "不是个类型"},
    ])
    assert s.todos[0].expect == "recompute"
    assert s.todos[1].expect == ""
    assert s.todos[0].to_dict()["expect"] == "recompute"
