import pytest

from scripts.benchmark_research_memory import facet_text, metrics, partition, summarize


def test_missing_results_count_as_misses_and_weak_related_is_not_a_hit():
    grades = {"strong": 3, "weak": 1, "other": 2, "zero": 0}
    m = metrics(["weak", "strong"], grades)
    assert m["p5"] == 0.2 and m["hit5"] == 1
    assert 0 < m["ndcg10"] < 1 and m["returned5"] == 2
    assert metrics([], grades)["p5"] == 0
    assert metrics(["weak"], grades)["hit5"] == 0
    assert metrics(["strong", "other", "weak"], grades)["ndcg10"] == pytest.approx(1)
    with pytest.raises(ValueError):
        metrics(["other", "other"], grades)
    with pytest.raises(ValueError):
        metrics(["different"], grades)
    assert summarize([m, metrics([], grades)])["p5"] == pytest.approx(0.1)


def test_queries_sharing_a_source_paper_cannot_leak_between_splits():
    data = {
        "all": {
            "fold1_dev": ["a_method", "b_result", "c_result"],
            "fold1_test": ["a_background", "d_result"],
        }
    }
    assert partition(data, "dev") == ["b_result", "c_result"]
    assert partition(data, "test") == data["all"]["fold1_test"]


def test_simulated_selection_only_consumes_source_sentences():
    source = {
        "abstract": ["intro", "objective", "method 1", "method 2", "ending"],
        "pred_labels": [
            "background_label",
            "background_label",
            "method_label",
            "method_label",
            "result_label",
        ],
    }
    assert facet_text(source, "method") == "method 1 method 2"
    assert facet_text(source, "other") == ""


def test_joint_evaluation_uses_the_same_information_budget_for_all_arms():
    from scripts.benchmark_research_memory import joint_inputs

    source = {
        "abstract": ["Do not use this result", "First detail.", "Second detail.", "Last detail."],
        "pred_labels": ["result_label", "method_label", "method_label", "method_label"],
    }
    selection, note = joint_inputs(source, "method")
    assert selection == "First detail."
    assert note == "Second detail. Last detail."
    assert selection + " " + note == facet_text(source, "method")
    assert joint_inputs(source, "result") == ("Do not use this result", "Do not use this result")
    assert joint_inputs(source, "background") == ("", "")


def test_joint_and_scoped_trials_exercise_both_real_memory_inputs(tmp_path):
    from scripts.benchmark_research_memory import paper_case
    from src.services.database import DatabaseService
    from src.services.research_interests import overview

    db = DatabaseService(tmp_path / "joint-test.sqlite")
    seed = {"id": "x", "title": "Machine translation", "match_text": ""}
    pool = [
        {"id": "y", "title": "Machine translation corpora", "match_text": ""},
        {"id": "z", "title": "Planning efficient truck routes", "match_text": ""},
    ]
    source = {
        "abstract": ["Machine translation", "Bilingual corpora"],
        "pred_labels": ["method_label"] * 2,
    }
    trial = paper_case(db, seed, pool, source, "method")
    assert trial["read_both"] == trial["one_direction"] == ["y"]
    assert overview(db)["counts"] == {"read": 1, "selections": 1, "notes": 1}


def test_same_paper_under_its_own_id_or_a_second_supplier_is_never_an_answer():
    from scripts.benchmark_research_memory import candidate_ids

    corpus = {
        "q": {"title": "Strong generalization through self-training"},
        "copy": {"title": "strong generalization through self training"},
        "different": {"title": "Robust self-training for recognition"},
    }
    assert candidate_ids(corpus, "q", ["copy", "q", "different"]) == ["different"]
    with pytest.raises(ValueError):
        candidate_ids(corpus, "q", ["different", "different"])


def test_local_rolling_evaluation_only_uses_earlier_papers_and_masks_tags():
    from scripts.benchmark_research_memory import time_cases

    rows = [
        {
            "id": "p" + str(i),
            "title": "Article " + str(i),
            "match_text": "text",
            "topic": "cs.AI",
            "date": "2025-02-01" if i < 3 else "2026-03-01",
        }
        for i in range(7)
    ]
    rows.append(
        {
            "id": "unrelated",
            "title": "Other",
            "match_text": "text",
            "topic": "cs.CV",
            "date": "2026-01-01",
        }
    )
    topic, seeds, pool, grades = next(time_cases(rows, "2026-01-01"))
    assert topic == "cs.AI"
    assert {p["id"] for p in seeds} == {"p0", "p1", "p2"}
    assert set(grades) == {p["id"] for p in pool} == {"p3", "p4", "p5", "p6", "unrelated"}
    assert all(set(p) == {"id", "title", "match_text"} for p in seeds + pool)
    assert grades["unrelated"] == 0 and grades["p6"] == 2


def test_control_trials_change_one_input_at_a_time_in_the_disposable_library(tmp_path):
    from scripts.benchmark_research_memory import paper_case
    from src.services.database import DatabaseService

    seed = {"id": "seed", "title": "A systematic survey", "match_text": ""}
    pool = [
        {"id": "a", "title": "Instruction tuning via knowledge distillation", "match_text": ""},
        {"id": "b", "title": "Robust support vector machines", "match_text": ""},
    ]
    example = {
        "abstract": ["A support vector machine.", "Knowledge distillation."],
        "pred_labels": ["method_label"] * 2,
    }
    result = paper_case(
        DatabaseService(tmp_path / "controls.db"), seed, pool, example, "method", controls=True
    )
    assert result["selection_only"] == ["b"] and result["note_only"] == ["a"]
    assert result["duplicate"] == result["read_note"] == result["read_selection"]
    assert result["swapped"] == result["read_both"] == result["read_note"]
    assert len(result["read_both"]) == 2


def test_chinese_questions_compare_the_same_excerpt_and_a_separate_note(tmp_path):
    from scripts.benchmark_research_memory import paper_case
    from src.services.database import DatabaseService
    from src.services.research_interests import overview

    db = DatabaseService(tmp_path / "question.db")
    paper = {"id": "seed", "title": "A systematic survey", "match_text": ""}
    pool = [
        {"id": "teacher", "title": "Knowledge distillation", "match_text": ""},
        {"id": "svm", "title": "Training a support vector machine", "match_text": ""},
        {"id": "leak", "title": "Random forests", "match_text": ""},
    ]
    rows = paper_case(
        db,
        paper,
        pool,
        {"abstract": ["This model.", "Random forests."], "pred_labels": ["method_label"] * 2},
        "method",
        question_pair=("支持向量机怎么用？", "教师用软标签训练学生。"),
    )
    assert rows["read"] == rows["selection_only"] == []
    assert rows["ask"] == ["svm"]
    assert rows["note_only"] == ["teacher"]
    assert rows["ask_note"][0] == "svm"
    assert "leak" not in rows["ask_note"]
    assert overview(db)["counts"] == {"read": 1, "selections": 1, "notes": 1}


def test_question_sheet_requires_unique_complete_cases(tmp_path):
    import pytest

    from scripts.benchmark_research_memory import read_method_questions

    path = tmp_path / "questions.csv"
    header = "query,question,note\n"
    row = "123_method,如何调整？,检查精度\n"
    path.write_text(header + row, encoding="utf8")
    assert read_method_questions(path, ["123_method"]) == {"123_method": ("如何调整？", "检查精度")}
    with pytest.raises(ValueError, match="Missing"):
        read_method_questions(path, ["456_method"])
    for bad in (row * 2, "123_method,如何调整？, \n"):
        path.write_text(header + bad, encoding="utf8")
        with pytest.raises(ValueError):
            read_method_questions(path, ["123_method"])
