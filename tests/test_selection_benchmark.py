"""Contract tests for the live benchmark. No network, PDF corpus or provider keys required."""

import json

import httpx
import pytest

from scripts.benchmark_pdf_selection import Measure, run_one, sample, schedule


def test_sample_takes_selected_occurrence_and_raw_pdfjs_budget():
    q = {
        "id": "c",
        "page": "2512.00001v1:7",
        "start": "loss",
        "occurrence": 2,
        "action": "ask",
        "question": "为什么？",
        "evidence": ["later"],
        "rubric": "never send",
    }
    page = {"title": "Title", "text": "loss = A\n    the loss is later."}
    item = sample(q, page, "9")
    assert "前文：the" in item["prompt"] and "loss = A" not in item["prompt"]
    assert "第 7 页" in item["prompt"] and "never send" not in item["prompt"]
    assert item["covered"] is True
    assert sample(q, page, "0")["covered"] is False
    with pytest.raises(ValueError):
        sample({**q, "start": "missing"}, page, "160")


def test_measure_only_counts_visible_output_and_requires_completion():
    measure = Measure()
    measure.feed({"type": "response.reasoning_text.delta", "delta": "internal"}, 25)
    measure.feed({"type": "response.output_text.delta", "delta": "  "}, 100)
    measure.feed({"type": "response.output_text.delta", "delta": "正文"}, 240)
    assert not measure.result(250)["ok"]
    measure.feed(
        {
            "type": "response.completed",
            "response": {
                "usage": {
                    "input_tokens": 80,
                    "output_tokens": 32,
                    "total_tokens": 112,
                    "input_tokens_details": {"cached_tokens": 10},
                    "output_tokens_details": {"reasoning_tokens": 20},
                }
            },
        },
        280,
    )
    row = measure.result(282)
    assert row["ok"] and row["ttft_ms"] == 240
    assert (row["in"], row["out"], row["total"], row["cached"], row["reasoning"]) == (
        80,
        32,
        112,
        10,
        20,
    )
    assert row["answer"] == "正文"


def test_chat_usage_can_arrive_after_the_last_text_chunk():
    measure = Measure()
    measure.feed({"choices": [{"delta": {"reasoning_content": "private"}}]}, 3)
    measure.feed({"choices": [{"delta": {"content": "A"}, "finish_reason": "stop"}]}, 124)
    assert measure.result(130)["in"] is None
    measure.feed(
        {
            "choices": [],
            "usage": {
                "prompt_tokens": 45,
                "completion_tokens": 15,
                "total_tokens": 60,
            },
        },
        138,
    )
    row = measure.result(140)
    assert row["ok"] and row["ttft_ms"] == 124 and row["total"] == 60
    assert row["answer"] == "A"
    assert row["cached"] is None


def test_balanced_order():
    order = schedule(list("abcd"), ["0", "160", "360", "720"], 42)
    assert len(order) == len(set(order)) == 16
    assert {arm for _, arm in order[::4]} == {"0", "160", "360", "720"}


def test_prior_answer_can_help_followup_but_is_not_paper_evidence():
    q = {
        "id": "D",
        "page": "2512.00001v1:1",
        "action": "ask",
        "start": "models",
        "question": "How many?",
        "evidence": ["twenty"],
        "history": [{"role": "assistant", "content": "Maybe twenty."}],
    }
    row = sample(q, {"title": "Paper", "text": "All models."}, "auto")
    assert "历史助手：Maybe twenty." in row["prompt"]
    assert row["covered"] is False


def test_native_cache_accounting():
    state = Measure()
    state.feed({"usage": {"prompt_cache_hit_tokens": 0}}, 0)
    assert state.result(1)["cached"] == 0


def test_uses_browser_offsets_and_drops_incomplete_unicode_pairs():
    question = {"id": "M", "page": "p:1", "action": "ask", "start": "x", "evidence": []}
    page = {"text": "a𝛼bxq𝛼z", "title": "Paper"}
    small = sample(question, page, "2")
    assert small["before"] == small["after"] == 1
    medium = sample(question, page, "3")
    assert "前文：𝛼b" in medium["prompt"] and "后文：q𝛼" in medium["prompt"]


def test_buffered_response_records_one_visible_chunk_and_no_synthetic_usage():
    def respond(request):
        body = json.loads(request.content)
        assert body["input"] == [{"role": "user", "content": "example"}]
        assert body["max_output_tokens"] == 8192
        events = [
            {"type": "response.output_text.delta", "delta": "all at once"},
            {
                "type": "response.completed",
                "response": {
                    "usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
                },
            },
        ]
        body = "".join(f"data: {json.dumps(e)}\n\n" for e in events)
        return httpx.Response(200, text=body)

    with httpx.Client(base_url="http://localhost/", transport=httpx.MockTransport(respond)) as c:
        result = run_one(c, "example", "responses", "model", 2)
    assert result["ok"] and result["chunks"] == 1
    assert result["total"] is None and result["in"] is None


def test_dry_run_can_measure_local_prompt_tokens_without_calling_a_model(
    tmp_path, monkeypatch, capsys
):
    import sys

    from scripts.benchmark_pdf_selection import main

    tokenizer = pytest.importorskip("tokenizers")
    vocab = tokenizer.models.WordLevel({"[UNK]": 0}, unk_token="[UNK]")
    model = tokenizer.Tokenizer(vocab)
    model.save(str(tmp_path / "tokenizer.json"))
    cases = [{"id": "A", "page": "p:1", "action": "explain", "start": "x", "evidence": ["x"]}]
    (tmp_path / "questions.json").write_text(json.dumps(cases), encoding="utf-8")
    pages = {"p:1": {"title": "sample", "text": "x"}}
    (tmp_path / "pages.json").write_text(json.dumps(pages), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "benchmark",
            "--pages",
            "pages.json",
            "--cases",
            "questions.json",
            "--tokenizer",
            "tokenizer.json",
            "--arms",
            "360",
            "auto",
        ],
    )
    main()
    assert capsys.readouterr().out.count("1.0 prompt text tokens") == 2


def test_explicit_fast_mode_preserves_prompt_and_only_sends_chat_thinking_override():
    bodies = []

    def respond(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, text="data: [DONE]\n\n")

    with httpx.Client(base_url="http://localhost/", transport=httpx.MockTransport(respond)) as c:
        run_one(c, "example", "chat", "deepseek-v4.1-flash", 2)
        run_one(c, "example", "chat", "deepseek-v4.1-flash", 2, disable_thinking=True)
    normal, fast = bodies
    assert "thinking" not in normal
    assert fast.pop("thinking") == {"type": "disabled"}
    assert normal == fast


def test_blind_scoring_only_counts_successes_and_does_not_leak_arm():
    from scripts.score_pdf_selection import blind, summarize

    row = {
        "id": "D",
        "arm": "360",
        "answer": "result",
        "digest": "123",
        "action": "ask",
        "ok": True,
        "ttft_ms": 500,
        "in": 42,
        "out": 12,
        "total": 54,
    }
    second = {**row, "id": "E", "ttft_ms": 1500, "in": None, "total": None, "out": None}
    wrong = {**row, "ok": False, "answer": "", "ttft_ms": None}
    qs = {k: {"question": "?", "rubric": "reference"} for k in ("D", "E")}
    rows = [wrong, row, second]
    review = blind(rows, qs)
    assert len(review) == 2 and all("arm" not in r and "ttft_ms" not in r for r in review)
    grades = {r["code"]: ("full" if r["id"] == "D" else "partial") for r in review}
    stats = summarize(rows, grades)["360"]
    assert (stats["ok"], stats["errors"], stats["full"], stats["graded"]) == (2, 1, 1, 2)
    assert stats["p50_ms"] == 1000 and stats["p90_ms"] == 1500
    assert stats["mean_in"] == 42 and stats["usage_n"] == 1
    assert summarize([wrong], {})["360"]["p50_ms"] is None


def test_scorer_rejects_mixed_thinking_settings(tmp_path, monkeypatch, capsys):
    import sys

    from scripts.score_pdf_selection import main

    path = tmp_path / "combined.jsonl"
    base = {"source": "mock", "model": "flash", "api": "chat", "seed": 1, "ok": False}
    rows = [{"arm": "360", **base}, {"arm": "auto", **base, "disable_thinking": True}]
    path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["scorer", str(path)])
    with pytest.raises(SystemExit, match="2"):
        main()
    assert "one non-empty run" in capsys.readouterr().err
