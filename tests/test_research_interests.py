"""Automatic research interests use reader evidence, not the model's generated answers."""

import json
from datetime import datetime

from tests.discovery_support import isolated_library as isolated_library
from tests.test_research_memory import document, ok, project, remember

AUTO = "/api/research/interests"
FOCUS = "/api/research/focus"
REC = "/api/recommendations?limit=20&project_only=true"


def add(db, pid, title, abstract="", **values):
    assert db.add_paper({"id": pid, "title": title, "abstract": abstract, **values})


def activity(db, pid, typ="view", value=None):
    with db._connect() as conn:
        conn.execute(
            "INSERT INTO paper_interactions(id,paper_id,interaction_type,value,created_at) VALUES(?,?,?,?,?)",
            (typ + pid, pid, typ, value, datetime.now().isoformat()),
        )


def selected(db, sid, text, content="这篇论文里的方法有什么限制？", page=2, mid="m"):
    assert db.add_pdf_chat_message(
        dict(
            id=mid,
            session_id=sid,
            role="user",
            content=content,
            timestamp=datetime.now().isoformat(),
            selections=[{"type": "text", "text": text, "page": page}],
        )
    )


def profile(client):
    return ok(client.get(AUTO))


def results(client):
    return ok(client.get(REC))["papers"]


def directions(data):
    return " ".join(" ".join(item["terms"]) for item in data["directions"]).casefold()


def test_no_project_needed_and_a_view_is_not_a_signal(library):
    db, _, client = library
    add(db, "read", "Neural machine translation for rare words")
    add(db, "match", "Unsupervised neural machine translation")
    add(db, "generic", "A novel method with efficient training for language data")
    activity(db, "read")
    assert profile(client)["directions"] == []
    assert results(client) == []
    ok(client.patch("/api/paper/read/status", json={"reading_status": "read"}))
    data = profile(client)
    assert data["enabled"] and data["automatic"]
    assert "machine translation" in directions(data)
    assert data["counts"]["read"] == 1
    assert ok(client.get("/api/research/projects"))["projects"] == []
    assert [p["id"] for p in results(client)] == ["match"]
    hit = results(client)[0]["research_match"]
    assert hit["kind"] == "automatic" and hit["project_id"] is None
    assert hit["source_id"] == data["directions"][0]["sources"][0]["id"]
    assert "match_text" not in results(client)[0]
    assert "match" in [p["id"] for p in ok(client.get("/api/recommendations"))["papers"]]
    ok(client.patch("/api/paper/read/status", json={"reading_status": "unread"}))
    assert profile(client)["directions"] == [] and results(client) == []


def test_auto_focus_can_be_paused_and_does_not_mix_with_projects(library):
    db, _, client = library
    add(db, "source", "Policy gradients for reinforcement learning")
    add(db, "rl", "Reinforcement learning for robot control")
    add(db, "video", "Efficient video segmentation")
    db.update_paper_user_state("source", {"reading_status": "read", "is_read": 1})
    assert {p["id"] for p in results(client)} == {"rl"}
    p = project(client, keywords=["video segmentation"])
    ok(client.put(FOCUS, json={"project_id": p["id"]}))
    assert [r["id"] for r in results(client)] == ["video"]
    assert not profile(client)["automatic"]
    ok(client.put(FOCUS, json={"project_id": None}))
    assert results(client) == [] and profile(client)["enabled"]
    ok(client.put(FOCUS, json={"project_id": None, "automatic": True}))
    assert results(client)[0]["id"] == "rl"
    ok(client.put(AUTO, json={"enabled": False}))
    assert (
        not profile(client)["enabled"] and not profile(client)["directions"] and not results(client)
    )
    assert client.put(FOCUS, json={"project_id": None, "automatic": True}).status_code == 409
    ok(client.put(AUTO, json={"enabled": True}))
    assert results(client)[0]["id"] == "rl"
    assert client.put(FOCUS, json={"project_id": p["id"], "automatic": True}).status_code == 422


def test_notes_support_clearing_and_never_surface_private_words(library):
    db, _, client = library
    add(db, "p", "An overview of experimental practice")
    add(db, "x", "Contrastive learning for multilingual retrieval")
    add(db, "y", "Graph neural networks for recommendation")
    add(db, "z", "A review of generic methods")
    activity(db, "p", "note", "Graph neural networks")
    assert results(client)[0]["id"] == "y"
    db.update_paper_user_state(
        "p", {"notes": "聚焦对比学习，保密项目 ZetaPrivate alice@example.com"}
    )
    data = profile(client)
    assert data["counts"]["notes"] == 1
    papers = results(client)
    assert [p["id"] for p in papers] == ["x"]
    for text in ["ZetaPrivate", "保密项目", "example.com", "聚焦"]:
        assert text.casefold() not in json.dumps([data, papers], ensure_ascii=False).casefold()
    ok(client.patch("/api/paper/p/user-state", json={"notes": ""}))
    assert results(client) == [] and not profile(client)["directions"]


def test_only_user_selections_and_current_notes_supply_evidence(library):
    db, _, client = library
    add(db, "x", "Sparse attention for long context")
    add(db, "wrong", "Speech recognition with acoustic features")
    document(db, "session", None)
    db.add_pdf_chat_message(
        dict(
            id="chat",
            session_id="session",
            role="user",
            timestamp=datetime.now().isoformat(),
            content="speech recognition",
        )
    )
    db.add_pdf_chat_message(
        dict(
            id="reply",
            session_id="session",
            role="assistant",
            timestamp=datetime.now().isoformat(),
            content="speech recognition",
            selections=[{"text": "speech recognition", "page": 1}],
        )
    )
    assert not results(client)
    # Saved PDF conversation references use zero-based pages, unlike quick-ask events.
    selected(db, "session", "sparse attention", page=2)
    selected(db, "session", "sparse attention", page=2, mid="other")
    data = profile(client)
    assert data["counts"]["selections"] == 1
    assert [r["id"] for r in results(client)] == ["x"]
    src = data["directions"][0]["sources"][0]
    assert (src["session_id"], src["page"]) == ("session", 3)
    ok(client.put(AUTO, json={"ignore": src["id"]}))
    assert not results(client) and profile(client)["ignored"] == 1
    ok(client.put(AUTO, json={"restore": True}))
    assert results(client)[0]["id"] == "x"
    db.delete_pdf_chat_session("session")
    assert not results(client)


def test_research_notes_questions_and_source_removal_are_live(library):
    db, _, client = library
    add(db, "p", "A literature review")
    add(db, "x", "Low rank adaptation of multilingual encoders")
    pid = project(client)["id"]
    entry = remember(
        client, pid, paper_id="p", kind="question", body="How does low rank adaptation generalize?"
    )
    assert results(client)[0]["id"] == "x"
    path = "/api/research/memories/" + entry["id"]
    ok(client.patch(path, json={"resolved": True}))
    assert not results(client)
    ok(client.patch(path, json={"resolved": False}))
    assert results(client)[0]["id"] == "x"
    ok(client.delete(path))
    assert not results(client)


def test_never_override_read_skip_reject_low_quality_and_dismiss(library):
    db, _, client = library
    for pid in ("seed", "read", "later", "negative", "weak", "skip", "favorite", "hide", "okay"):
        add(
            db,
            pid,
            "Dense passage retrieval for " + pid,
            is_analyzed=pid in ("weak", "skip"),
            score=3 if pid == "weak" else 9,
            recommendation="skip" if pid == "skip" else "",
        )
    for pid, state in [
        ("seed", "read"),
        ("read", "read"),
        ("later", "read-later"),
        ("favorite", "favorite"),
    ]:
        ok(client.patch("/api/paper/" + pid + "/status", json={"reading_status": state}))
    db.upsert_paper_triage("negative", {"worth_reading": False, "reason": "no"})
    activity(db, "hide", "dismiss")
    assert {item["id"] for item in results(client)} == {"later", "okay"}
    assert len(profile(client)["directions"][0]["sources"]) == 2


def test_upgrading_from_v16_does_not_rewrite_annotations(library):
    from src.services.database import DatabaseService

    db, _, client = library
    document(db)
    pid = project(client)["id"]
    m = remember(client, pid, kind="excerpt", session_id="pdf", page=3, quote="low rank adaptation")
    with db._connect() as conn:
        conn.execute("DROP TABLE IF EXISTS research_signals")
        conn.execute("DROP TABLE IF EXISTS research_options")
        conn.execute("PRAGMA user_version=16")
    upgraded = DatabaseService(db.db_path)
    with upgraded._connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 17
        assert conn.execute("SELECT id FROM research_memories").fetchone()[0] == m["id"]
        assert conn.execute("SELECT COUNT(*) FROM research_signals").fetchone()[0] == 0
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_legacy_zero_based_first_page_excludes_duplicated_upload_and_duplicate_titles(library):
    db, _, client = library
    add(db, "old", "A Study of Neural Machine Translation")
    add(db, "new", "Neural machine translation with sparse supervision")
    document(db, "upload", None)
    with db._connect() as conn:
        conn.execute(
            "UPDATE pdf_chat_sessions SET title='A study of neural machine translation' WHERE id='upload'"
        )
    selected(db, "upload", "Neural machine translation", page=0)
    data = profile(client)
    src = data["directions"][0]["sources"][0]
    assert src["page"] == 1 and src["paper_id"] == "old"
    assert [p["id"] for p in results(client)] == ["new"]
    # A second vendor may use another ID and punctuation for the same paper.
    with db._connect() as conn:
        conn.execute(
            "INSERT INTO papers(id,title,created_at) VALUES ('mirror','A Study of Neural Machine-Translation','2025-01-01')"
        )
    assert [p["id"] for p in results(client)] == ["new"]


def test_automatic_terms_are_readable_and_broad_words_do_not_swamp_a_library(library):
    db, _, client = library
    add(db, "cjk", "数据结构")
    add(db, "seed", "Capabilities of Deep Neural Models for Learning Price Elasticity")
    for pid in ("seed", "cjk"):
        db.update_paper_user_state(pid, {"reading_status": "read", "is_read": 1})
    add(db, "useful", "New insights in price elasticity")
    for index in range(25):
        add(
            db,
            str(index),
            "Model capabilities for neural systems " + str(index),
            "Learning deep neural models with high performance.",
        )
    labels = {d["label"].casefold() for d in profile(client)["directions"]}
    assert "数据结构" in labels and "price elasticity" in labels
    assert "capabilitie" not in directions(profile(client))
    assert [r["id"] for r in results(client)] == ["useful"]


def test_clearing_quick_signals_preserves_attached_questions_without_counting_twice(library):
    from src.services.research_interests import remember_selection

    db, _, client = library
    document(db, "a", None)
    add(db, "paper", "Applications of sparse attention")
    remember_selection(db, "a", 2, "explain", "Sparse attention")
    assert results(client)[0]["id"] == "paper"
    selected(db, "a", "sparse    attention", page=1)
    assert profile(client)["counts"]["selections"] == 1
    assert ok(client.delete(AUTO + "/quick-ask"))["removed"] == 1
    assert profile(client)["counts"]["selections"] == 1
    assert profile(client)["saved_selections"] == 0
    assert ok(client.delete(AUTO + "/quick-ask"))["removed"] == 0


def test_auto_matching_does_not_recommend_only_an_incidental_english_word(library):
    db, _, client = library
    document(db, "book", None)
    selected(db, "book", "the whole is great and the test is off")
    add(db, "wrong", "Whole body inference", "The whole simulation has great speed and efficiency.")
    assert not results(client)


def test_single_shared_background_word_does_not_make_every_paper_an_interest(library):
    db, _, client = library
    add(
        db,
        "seed",
        "Accelerating transformers with speculative decoding",
        "A decoding method for efficient language model inference using parallel token drafts.",
    )
    db.update_paper_user_state("seed", {"reading_status": "read", "is_read": 1})
    add(db, "yes", "Speculative decoding of generative transformers")
    for i in range(34):
        add(
            db,
            "other" + str(i),
            "Video tracking with application " + str(i),
            "We compare parallel methods for image inference with a new dataset.",
        )
    for i in range(7):
        add(
            db,
            "known" + str(i),
            "Language model " + str(i),
            "A text corpus for evaluation.",
            is_analyzed=True,
            score=8,
        )
    assert [p["id"] for p in results(client)] == ["yes"]
    assert any(
        "known" in p["id"] and not p.get("research_match")
        for p in ok(client.get("/api/recommendations"))["papers"]
    )


def test_automatic_matches_use_the_page_that_supplied_the_evidence(library):
    from src.services.research_interests import remember_selection

    db, _, client = library
    document(db, "two", None)
    add(db, "language", "Technical advances in machine translation")
    add(db, "vision", "Lightweight video segmentation")
    remember_selection(db, "two", 2, "ask", "machine translation", "future improvements?")
    remember_selection(db, "two", 6, "ask", "video segmentation", "other limitations?")
    ok(client.put("/api/research/reading/two", json={"page": 8, "finished": True}))
    hits = {p["id"]: p["research_match"] for p in results(client)}
    assert hits["language"]["page"] == 2 and hits["vision"]["page"] == 6
    assert hits["language"]["session_id"] == "two"


def test_promote_a_complete_multiword_concept_over_partial_phrases(library):
    from src.services.research_interests import remember_selection

    db, _, client = library
    document(db, "standalone", None)
    add(db, "p", "Low-Rank Adaptation for Image Encoders")
    add(db, "q", "Effects of LoRA on compressed encoders")
    remember_selection(
        db,
        "standalone",
        2,
        "explain",
        "Low rank adaptation for visual reasoning with supervision. Low rank",
    )
    topic = profile(client)["directions"][0]
    assert topic["label"] == "低秩适配"
    assert "low rank adaptation" in topic["terms"]
    assert "low rank" not in topic["terms"]
    assert {p["id"] for p in results(client)} == {"p", "q"}


def test_selection_in_a_personal_pdf_needs_subject_support_for_a_direction(library):
    db, _, client = library
    document(db, "single", None)
    with db._connect() as c:
        c.execute(
            "UPDATE pdf_chat_sessions SET title='A personal schedule for summer travel' WHERE id='single'"
        )
    add(db, "p", "Supervised contrastive learning for speech recognition")
    selected(db, "single", "A place for visiting and an evening flight")
    assert not profile(client)["directions"]
    assert not results(client)
    selected(db, "single", "speech recognition", mid="technical")
    assert "speech recognition" in directions(profile(client))


def test_highly_specific_question_terms_outweigh_incidental_background(library):
    db, _, client = library
    document(db, "doc", None)
    add(db, "yes", "Knowledge distillation for speech recognition")
    add(db, "background", "Contrastive learning on speech recognition")
    selected(
        db,
        "doc",
        "a comparison of speech recognition and contrastive learning",
        "知识蒸馏适合这里吗？",
    )
    assert results(client)[0]["id"] == "yes"
    assert "knowledge distillation" in directions(profile(client))


def test_specific_title_phrases_are_preserved_when_the_library_is_diverse(library):
    db, _, client = library
    add(db, "seed", "Scalable Language Models via Knowledge Distillation")
    add(db, "article", "Analysis of Energy Demand Elasticity")
    db.update_paper_user_state("article", {"reading_status": "read", "notes": "Demand forecasts"})
    db.update_paper_user_state("seed", {"reading_status": "read", "notes": "Language models"})
    for i in range(24):
        add(db, "gen" + str(i), "Training language models for computation " + str(i))
    topics = profile(client)["directions"]
    assert {t["label"] for t in topics} == {"知识蒸馏", "Demand elasticity"}
    assert all("language" not in t["label"].casefold() for t in topics)


def test_repeat_copies_of_same_paper_note_are_one_signal(library):
    db, _, client = library
    add(db, "p", "Object detection in aerial images")
    db.update_paper_user_state("p", {"notes": "Try aerial object detection"})
    for name in ("One", "Two"):
        pid = project(client, name=name)["id"]
        remember(client, pid, paper_id="p", kind="note", body="Try aerial object detection")
    assert profile(client)["counts"]["notes"] == 1


def test_old_signals_expire_and_disabling_prevents_extraction(library, monkeypatch):
    from src.services import research_interests as interests

    db, _, client = library
    document(db, "temp", None)
    add(db, "x", "Sparse attention for dense signals")

    def record():
        interests.remember_selection(db, "temp", 1, "explain", "sparse attention")

    record()
    assert results(client)
    with db._connect() as conn:
        conn.execute("UPDATE research_signals SET updated_at='2021-01-01T00:00:00'")
    assert not results(client)
    ok(client.put(AUTO, json={"enabled": False}))

    def prohibited(*args):
        raise AssertionError("A paused reader should not extract new terms")

    monkeypatch.setattr(interests, "private_terms", prohibited)
    record()
    assert not results(client)


def test_dismissed_and_reopened_papers_are_not_automatically_used_as_positive_feedback(library):
    db, _, client = library
    add(db, "p", "A review of graph neural networks")
    document(db, "book", "p")
    add(db, "candidate", "Graph neural networks for molecular prediction")
    ok(client.put("/api/research/reading/book", json={"page": 1}))
    assert results(client) == []
    ok(client.put("/api/research/reading/book", json={"page": 3}))
    assert results(client)
    activity(db, "p", "dismiss")
    assert not results(client) and not profile(client)["directions"]


def test_explore_one_direction_before_limit_without_mutating_the_active_project(library):
    db, _, client = library
    for seed, title in (
        ("a", "An introduction to machine translation"),
        ("b", "Graph neural networks in medicine"),
    ):
        add(db, seed, title)
        db.update_paper_user_state(seed, {"reading_status": "read", "is_read": 1})
    add(db, "target", "Supervised machine translation for small corpora")
    for i in range(8):
        add(db, f"paper{i}", f"Graph neural networks in medicine from research group {i}")
    pid = project(client, keywords=["medicine"])["id"]
    ok(client.put(FOCUS, json={"project_id": pid}))
    data = profile(client)
    chosen = next(d for d in data["directions"] if d["sources"][0]["paper_id"] == "a")
    sid = chosen["sources"][0]["id"]
    response = ok(client.get("/api/recommendations", params={"limit": 1, "direction": sid}))
    assert response["total"] == 1 and response["papers"][0]["id"] == "target"
    assert response["direction_label"] == chosen["label"]
    assert ok(client.get("/api/research/projects"))["active_project_id"] == pid
    assert not profile(client)["automatic"]
    assert all(p["id"] != "target" for p in results(client))
    ok(client.put(AUTO, json={"ignore": sid}))
    assert ok(client.get(REC + "&direction=" + sid))["papers"] == []
    assert client.get(REC + "&direction=invalid").status_code == 422
    ok(client.put(AUTO, json={"restore": True, "enabled": False}))
    assert not ok(client.get("/api/recommendations", params={"direction": sid}))["papers"]


def test_support_for_an_unrelated_paper_is_not_inferred_from_two_loose_words(library):
    db, _, client = library
    add(
        db,
        "seed",
        "Estimating item price elasticity",
        "Estimate price elasticity of each item in a consumer study.",
    )
    db.update_paper_user_state(
        "seed", {"notes": "Household demand, customer purchasing and retail markets"}
    )
    add(
        db,
        "wrong",
        "Branch-and-price for delivery routing",
        "Every item is visited. One item is assigned to one truck.",
    )
    add(db, "right", "A causal estimate of price elasticity", "Retail sales in markets.")
    assert [p["id"] for p in results(client)] == ["right"]


def test_single_direction_requires_its_concept_even_if_the_article_has_other_topics(library):
    db, _, client = library
    add(
        db,
        "seed",
        "Machine translation",
        "Applications include speech recognition, speech recognition is an example.",
    )
    db.update_paper_user_state("seed", {"reading_status": "read", "is_read": 1})
    add(db, "ml", "Machine translation with neural encoders")
    add(db, "speech", "End to end speech recognition")
    direction = profile(client)["directions"][0]
    assert direction["terms"][0] == "machine translation"
    assert {p["id"] for p in results(client)} == {"ml", "speech"}
    path = REC + "&direction=" + direction["sources"][0]["id"]
    assert [p["id"] for p in ok(client.get(path))["papers"]] == ["ml"]
