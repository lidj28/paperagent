"""Research memory must be local, source-backed and distinct from automated reading."""

from tests.discovery_support import isolated_library as isolated_library

API = "/api/research"


def document(db, sid="pdf", pid="paper", pages=8):
    if pid and not db.get_paper(pid):
        assert db.add_paper({"id": pid, "title": "Evidence from the library"})
    assert db.add_pdf_chat_session(
        {
            "id": sid,
            "title": "Local document",
            "filename": "sample.pdf",
            "pdf_path": "private/path.pdf",
            "paper_id": pid,
            "page_count": pages,
            "full_text": "private full text",
        }
    )


def ok(response):
    assert response.is_success, (response.status_code, response.text[:200])
    return response.json()


def test_progress_resume_is_independent_of_read_completion(library):
    db, _, client = library
    document(db)
    route = API + "/reading/pdf"
    assert ok(client.get(route))["page"] is None
    assert ok(client.get(API + "/history"))["total"] == 0
    for page in (3, 8, 4):
        assert not ok(client.put(route, json={"page": page}))["finished"]
    assert ok(client.get(route))["page"] == 4
    assert db.get_paper_user_state("paper")["reading_status"] == "reading"
    assert db.get_paper_user_state("paper")["last_opened_at"]
    for page in (0, -2, 9, 3.5, True):
        assert client.put(route, json={"page": page}).status_code == 422
    assert client.put(API + "/reading/missing", json={"page": 1}).status_code == 404
    for _ in range(2):
        ok(client.put(route, json={"page": 6, "finished": True}))
    assert ok(client.put(route, json={"page": 2}))["finished"]
    assert db.get_paper_user_state("paper")["reading_status"] == "read"
    history = ok(client.get(API + "/history?state=read"))
    assert history["total"] == 1
    item = history["items"][0]
    assert (item["session_id"], item["paper_id"], item["page"], item["page_count"]) == (
        "pdf",
        "paper",
        2,
        8,
    )
    assert "private" not in str(history)
    with db._connect() as conn:
        assert conn.execute("SELECT interaction_type FROM paper_interactions").fetchall() == [
            ("read",)
        ]
    ok(client.put(route, json={"page": 3, "finished": False}))
    assert db.get_paper_user_state("paper")["reading_status"] == "reading"
    assert ok(client.get(API + "/history?state=read"))["total"] == 0


def test_history_includes_existing_explicit_states_and_uploads_without_guessing(library):
    db, _, client = library
    for pid, state in (("a", "read"), ("b", "reading"), ("c", "favorite"), ("d", "read-later")):
        db.add_paper({"id": pid, "title": "Library " + pid})
        ok(client.patch(f"/api/paper/{pid}/status", json={"reading_status": state}))
    document(db, "upload", None)
    assert not db.get_paper_user_state("c")["is_read"]
    assert ok(client.get(API + "/history"))["total"] == 2
    ok(client.put(API + "/reading/upload", json={"page": 5, "finished": True}))
    assert ok(client.get(API + "/reading/upload"))["finished"]
    document(db, "old", "a")
    document(db, "new", "a")
    ok(client.put(API + "/reading/old", json={"page": 1}))
    ok(client.put(API + "/reading/new", json={"page": 4}))
    history = ok(client.get(API + "/history"))
    assert history["total"] == 3
    assert (history["read_count"], history["reading_count"]) == (2, 1)
    assert [i["session_id"] for i in history["items"] if i["paper_id"] == "a"] == ["new"]
    assert ok(client.get(API + "/history?state=reading"))["items"][0]["paper_id"] == "b"
    assert ok(client.get(API + "/history?limit=1&offset=1"))["items"][0]["session_id"] == "upload"
    ok(client.patch("/api/paper/a/status", json={"reading_status": "unread"}))
    assert ok(client.get(API + "/history"))["total"] == 2
    assert not ok(client.get(API + "/reading/new"))["finished"]


def test_finish_preserves_favorite_notes_rating_and_old_progress(library):
    db, _, client = library
    document(db)
    ok(client.patch("/api/paper/paper/user-state", json={"notes": "personal", "user_rating": 4}))
    ok(client.patch("/api/paper/paper/status", json={"reading_status": "favorite"}))
    route = API + "/reading/pdf"
    for finished in (False, True, False):
        ok(client.put(route, json={"page": 2, "finished": finished}))
        state = db.get_paper_user_state("paper")
        assert state["is_favorited"] and state["is_read"] == finished
        assert state["notes"] == "personal" and state["user_rating"] == 4
        assert ok(client.get(route))["finished"] == finished
        assert ok(client.get(API + "/history"))["read_count"] == int(finished)
    assert db.delete_pdf_chat_session("pdf")
    # Deleting the reader session removes only its bookmark. The saved paper
    # remains in progress, just as it would if the reader had not starred it.
    history = ok(client.get(API + "/history"))
    assert history["total"] == history["reading_count"] == 1
    item = history["items"][0]
    assert item["paper_id"] == "paper"
    assert item["page"] is None and item["session_id"] is None
    with db._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM research_progress").fetchone()[0] == 0


def project(client, name="版面理解", keywords=None):
    return ok(
        client.post(
            API + "/projects",
            json={
                "name": name,
                "question": "如何保留阅读顺序？",
                "keywords": keywords or [" Table extraction  ", "table extraction", "无框表格"],
            },
        )
    )["project"]


def remember(client, project_id, **entry):
    return ok(client.post(API + "/memories", json={"project_id": project_id, **entry}))["memory"]


def records(client, project_id, **params):
    return ok(client.get(API + "/memories", params={"project_id": project_id, **params}))


def test_projects_are_isolated_editable_and_explicitly_removable(library):
    db, _, client = library
    document(db)
    p = project(client)
    assert p["keywords"] == ["Table extraction", "无框表格"]
    assert client.post(API + "/projects", json={"name": " 版面理解 "}).status_code == 409
    assert client.post(API + "/projects", json={"name": "   "}).status_code == 422
    assert (
        client.post(API + "/projects", json={"name": "x", "keywords": ["a"] * 50}).status_code
        == 422
    )
    first = p["id"]
    second = project(client, "检索")["id"]
    ok(client.put(API + "/focus", json={"project_id": first}))
    assert client.put(API + "/focus", json={"project_id": "absent"}).status_code == 404
    assert ok(client.get(API + "/projects"))["active_project_id"] == first
    note = remember(client, first, paper_id="paper", kind="note", body="  我的判断 ")
    assert note["body"] == "我的判断"
    assert records(client, second)["total"] == 0
    assert records(client, first)["total"] == 1
    assert (
        client.post(
            API + "/memories",
            json={"project_id": first, "paper_id": "paper", "kind": "note", "body": "我的判断"},
        ).status_code
        == 409
    )
    upd = ok(
        client.put(
            API + "/projects/" + first,
            json={"name": "新课题", "question": "目标", "keywords": ["Graph"]},
        )
    )
    assert upd["project"]["name"] == "新课题"
    assert ok(client.get(API + "/projects"))["projects"][0]["memory_count"] == 1
    ok(client.delete(API + "/projects/" + first))
    assert ok(client.get(API + "/projects"))["active_project_id"] is None
    assert client.get(API + "/memories", params={"project_id": first}).status_code == 404
    assert client.delete(API + "/memories/" + note["id"]).status_code == 404
    assert db.get_paper("paper") and db.get_pdf_chat_session("pdf")
    assert records(client, second)["total"] == 0


def test_selection_provenance_is_derived_from_pdf_and_not_overwritten_on_edit(library):
    db, _, client = library
    document(db)
    document(db, "standalone", None)
    pid = project(client)["id"]
    entry = remember(
        client, pid, session_id="pdf", page=4, kind="excerpt", quote="Table 4. Results"
    )
    assert (entry["title"], entry["paper_id"], entry["page"], entry["source_status"]) == (
        "Evidence from the library",
        "paper",
        4,
        "available",
    )
    url = API + "/memories/" + entry["id"]
    assert client.patch(url, json={"quote": "伪造原文", "page": 8}).status_code == 422
    edited = ok(client.patch(url, json={"body": "对比指标不同"}))["memory"]
    assert edited["quote"] == entry["quote"] and edited["body"] == "对比指标不同"
    q = remember(client, pid, session_id="standalone", page=2, kind="question", body="还能复现吗")
    assert q["title"] == "Local document" and q["paper_id"] is None
    assert ok(client.patch(API + "/memories/" + q["id"], json={"resolved": True}))["memory"][
        "resolved"
    ]
    assert records(client, pid, kind="question")["total"] == 1
    assert records(client, pid, search="指标")["items"][0]["id"] == entry["id"]
    assert records(client, pid, search="%")["total"] == 0
    assert records(client, pid)["total"] == 2
    assert "private" not in str(records(client, pid))
    db.delete_pdf_chat_session("pdf")
    orphan = records(client, pid, kind="excerpt")["items"][0]
    assert orphan["source_status"] == "missing" and orphan["body"] == "对比指标不同"
    ok(client.delete(url))
    assert records(client, pid)["total"] == 1


def test_reject_spoofed_sources_empty_or_invalid_memories(library):
    db, _, client = library
    document(db)
    pid = project(client)["id"]
    for entry in [
        {"kind": "note", "paper_id": "missing", "body": "x"},
        {"kind": "excerpt", "session_id": "pdf", "page": 9, "quote": "x"},
        {"kind": "excerpt", "session_id": "pdf", "page": 1, "quote": " "},
        {"kind": "note", "paper_id": "paper", "page": 1, "body": "x"},
        {"kind": "note", "paper_id": "paper", "body": " "},
        {"kind": "note", "body": "x"},
        {"kind": "question", "run_id": "run", "body": "x"},
        {"kind": "note", "paper_id": "other", "session_id": "pdf", "page": 2, "body": "x"},
        {"kind": "note", "paper_id": "paper", "quote": "fabricated", "body": "x"},
        {"kind": "finding", "paper_id": "paper", "quote": "fake"},
        {
            "kind": "question",
            "session_id": "pdf",
            "page": 1,
            "body": "x",
            "regionImageBase64": "data:image",
        },
    ]:
        assert client.post(API + "/memories", json={"project_id": pid, **entry}).status_code in (
            404,
            422,
        ), entry
    assert records(client, pid)["total"] == 0


def test_finding_comes_from_matching_run_and_is_invalidated_when_revised(library):
    db, _, client = library
    document(db)
    pid = project(client)["id"]
    db.create_analysis_run("run", "paper")
    finding = {"id": "f1", "claim": "模型给出的分析结论", "anchors": ["[p.3]", "[p.7]"]}
    assert db.upsert_analysis_finding("run", finding)
    source = {"kind": "finding", "run_id": "run", "finding_id": "f1"}
    saved = remember(client, pid, **source)
    assert saved["paper_id"] == "paper" and saved["page"] == 3
    assert saved["quote"] == finding["claim"] and saved["body"] == ""
    assert saved["anchors"] == finding["anchors"]
    db.upsert_analysis_finding("run", {**finding, "claim": "修订"})
    assert records(client, pid)["items"][0]["source_status"] == "changed"
    with db._connect() as conn:
        conn.execute("UPDATE analysis_findings SET revoked=1")
    assert records(client, pid)["items"][0]["source_status"] == "revoked"
    assert client.post(API + "/memories", json={"project_id": pid, **source}).status_code == 409


def suggestible(db, pid, title, abstract="", *, analyzed=True, score=8):
    assert db.add_paper(
        {
            "id": pid,
            "title": title,
            "abstract": abstract,
            "score": score,
            "is_analyzed": analyzed,
            "recommendation": "recommended" if analyzed else "",
            "source": "arxiv",
            "created_at": "2025-01-04" if pid == "base" else "2025-01-01",
        }
    )


def shortlist(client):
    return ok(client.get("/api/recommendations?limit=30"))["papers"]


def test_local_research_match_is_traceable_but_does_not_expose_notes_or_inflate_score(library):
    db, _, client = library
    document(db)
    suggestible(db, "base", "A faster algorithm for storage tiers")
    suggestible(db, "match", "Corrections to geometry", "Equivariant splines on manifolds")
    suggestible(db, "irrelevant", "Analysis of data from the study")
    assert shortlist(client)[0]["id"] == "base"
    p = project(client, keywords=["RAG"])
    ok(client.put(API + "/focus", json={"project_id": p["id"]}))
    item = remember(
        client,
        p["id"],
        session_id="pdf",
        page=6,
        kind="question",
        body="Equivariant splines work? 私人笔记不要输出",
    )
    result = shortlist(client)
    assert result[0]["id"] == "match"
    assert result[0]["score"] == 8 and result[0]["recommendation_signals"]["analysis"] == 0.8
    assert result[0]["recommendation_signals"]["research"] > 0
    reason = result[0]["research_match"]
    assert reason["project_id"] == p["id"] and reason["memory_id"] == item["id"]
    assert reason["page"] == 6 and "splines" in reason["terms"]
    assert "版面理解" in str(result[0]["recommendation_reasons"])
    assert all(not p.get("research_match") for p in result[1:])
    assert "私人笔记" not in str(result) and "Equivariant splines on manifolds" not in str(result)
    ok(client.patch(API + "/memories/" + item["id"], json={"resolved": True}))
    assert shortlist(client)[0]["id"] == "base"
    ok(client.patch(API + "/memories/" + item["id"], json={"resolved": False}))
    assert shortlist(client)[0]["id"] == "match"
    ok(client.delete(API + "/memories/" + item["id"]))
    assert shortlist(client)[0]["id"] == "base"


def test_project_keywords_and_focus_are_separate_and_keyword_matching_respects_boundaries(library):
    db, _, client = library
    suggestible(db, "base", "Storage system evaluation")
    suggestible(db, "table", "High accuracy TABLE-extraction")
    suggestible(db, "zh", "一种无框表格识别方法")
    first = project(client)["id"]
    second = project(client, "Retrieval", ["RAG"])["id"]
    ok(client.put(API + "/focus", json={"project_id": first}))
    result = shortlist(client)
    assert {p["id"] for p in result[:2]} == {"table", "zh"}
    assert all(p["research_match"]["project_id"] == first for p in result[:2])
    ok(client.put(API + "/focus", json={"project_id": second}))
    assert not any(p.get("research_match") for p in shortlist(client))
    ok(client.put(API + "/focus", json={"project_id": None}))
    assert shortlist(client)[0]["id"] == "base"


def test_local_discovery_can_surface_unreviewed_papers_without_overriding_exclusions(library):
    db, _, client = library
    for pid in ["later", "skip", "read", "dismiss", "stored", "seen", "unrelated", "match"]:
        title = (
            f"Table extraction in layout {pid}"
            if pid != "unrelated"
            else "Tables of unrelated numbers"
        )
        suggestible(db, pid, title, analyzed=False, score=0)
    suggestible(db, "weak", "Table extraction despite poor evidence", score=3)
    db.upsert_paper_triage("skip", {"worth_reading": False, "reason": "poor"})
    ok(client.patch("/api/paper/read/status", json={"reading_status": "read"}))
    ok(client.patch("/api/paper/seen/status", json={"reading_status": "reading"}))
    ok(client.patch("/api/paper/later/status", json={"reading_status": "read-later"}))
    import asyncio

    from src.services.preference_manager import PreferenceManager

    asyncio.run(PreferenceManager(db).record_interaction("dismiss", "dismiss"))
    # A confirmed read activates automatic directions by default. Selecting
    # general recommendations should keep the previous candidate policy.
    automatic = shortlist(client)
    assert {p["id"] for p in automatic} == {"match", "later", "stored"}
    assert all(p["research_match"]["kind"] == "automatic" for p in automatic)
    ok(client.put(API + "/focus", json={"project_id": None}))
    assert not shortlist(client)
    pid = project(client)["id"]
    ok(client.put(API + "/focus", json={"project_id": pid}))
    remember(client, pid, paper_id="stored", kind="note", body="已纳入项目")
    result = shortlist(client)
    assert {p["id"] for p in result} == {"match", "later"}
    assert all(p["recommendation_basis"] == "research" for p in result)
    assert all(p["recommendation_signals"]["analysis"] is None and not p["triage"] for p in result)
    assert "尚未分析" in result[0]["recommendation_reasons"][0]
    assert not db.get_paper_triage_batch(["match", "later"])
    ok(client.put(API + "/focus", json={"project_id": None}))
    assert not shortlist(client)


def test_revoked_finding_stops_counting_automatically(library):
    db, _, client = library
    document(db)
    suggestible(db, "match", "Equivariant spline interpolation", analyzed=False)
    db.create_analysis_run("r", "paper")
    assert db.upsert_analysis_finding(
        "r", {"id": "f", "claim": "Equivariant spline properties", "anchors": ["[p.2]"]}
    )
    pid = project(client)["id"]
    ok(client.put(API + "/focus", json={"project_id": pid}))
    remember(client, pid, kind="finding", run_id="r", finding_id="f")
    assert shortlist(client)[0]["research_match"]["kind"] == "finding"
    with db._connect() as conn:
        conn.execute("UPDATE analysis_findings SET revoked=1")
    assert not shortlist(client)


def test_highlight_positions_are_page_relative_and_immutable(library):
    db, _, client = library
    document(db)
    pid = project(client)["id"]
    rect = {"left": 0.5, "top": 0.7, "width": 0.32, "height": 0.02}
    item = remember(
        client, pid, kind="excerpt", session_id="pdf", page=3, quote="sample", rects=[rect]
    )
    assert item["rects"] == [rect]
    assert records(client, pid)["items"][0]["rects"] == [rect]
    assert client.patch(API + "/memories/" + item["id"], json={"rects": []}).status_code == 422
    for bad in (
        [{**rect, "top": -0.1}],
        [{**rect, "width": 0.8}],
        [rect] * 201,
        [{**rect, "height": 0}],
    ):
        res = client.post(
            API + "/memories",
            json={
                "project_id": pid,
                "session_id": "pdf",
                "page": 1,
                "kind": "excerpt",
                "quote": "sample",
                "rects": bad,
            },
        )
        assert res.status_code == 422
    assert (
        client.post(
            API + "/memories",
            json={
                "project_id": pid,
                "paper_id": "paper",
                "kind": "note",
                "body": "no PDF",
                "rects": [rect],
            },
        ).status_code
        == 422
    )


def test_research_upgrade_is_additive_without_rewriting_old_states(library):
    from src.services.database import DatabaseService

    db, _, client = library
    document(db)
    db.update_paper_user_state(
        "paper",
        {"reading_status": "favorite", "is_read": 1, "is_favorited": 1, "notes": "old note"},
    )
    tables = (
        "papers",
        "paper_user_state",
        "agent_profiles",
        "pdf_chat_sessions",
        "scheduler_tasks",
    )

    def content(c):
        return [c.execute("SELECT * FROM " + t).fetchall() for t in tables]

    with db._connect() as conn:
        before = content(conn)
        conn.execute("DROP TABLE research_progress")
        conn.execute("DROP TABLE research_memories")
        conn.execute("DROP TABLE research_projects")
        conn.execute("PRAGMA user_version=15")
    upgraded = DatabaseService(db.db_path)
    with upgraded._connect() as conn:
        assert before == content(conn)
        assert conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert ok(client.get(API + "/history"))["total"] == 0
    assert not ok(client.get(API + "/reading/pdf"))["finished"]
    assert ok(client.get(API + "/projects"))["projects"] == []


def test_matcher_prefers_shared_research_phrases_and_ignores_generic_overlap(library):
    db, _, client = library
    document(db)
    pid = project(client, keywords=["segmentation"])["id"]
    ok(client.put(API + "/focus", json={"project_id": pid}))
    remember(
        client,
        pid,
        kind="excerpt",
        session_id="pdf",
        page=3,
        quote="However, existing approaches show significant accuracy. We propose retrieval-augmented generation with a reranker.",
    )
    for slug, title, abstract in [
        (
            "generic",
            "Efficient world generation",
            "However, existing approaches show significant accuracy. We propose a method.",
        ),
        ("true", "A study of retrieval augmented generation", "Simpler reranking"),
        (
            "reordered",
            "Models for information retrieval",
            "We augmented the training set. Text generation",
        ),
        (
            "word",
            "Significant performance for generation",
            "We propose an existing generative model.",
        ),
    ]:
        suggestible(db, slug, title, abstract, analyzed=False)
    ids = [s["id"] for s in shortlist(client)]
    assert ids == ["true"]


def test_frequent_boilerplate_cannot_generate_an_entire_shortlist(library):
    db, _, client = library
    document(db)
    pid = project(client)["id"]
    ok(client.put(API + "/focus", json={"project_id": pid}))
    remember(
        client,
        pid,
        kind="note",
        paper_id="paper",
        body="Controlled experiments in reasoning systems. Causal disentanglement.",
    )
    for i in range(36):
        suggestible(
            db,
            str(i),
            f"Controlled experiments and other paradigms {i}",
            "Reasoning systems are useful.",
            analyzed=False,
        )
    suggestible(db, "specific", "Causal disentanglement in vision", analyzed=False)
    assert [s["id"] for s in shortlist(client)] == ["specific"]


def test_english_project_acronym_and_plural_keyword_match(library):
    db, _, client = library
    pid = project(client, keywords=["LLM", "vision language model"])["id"]
    ok(client.put(API + "/focus", json={"project_id": pid}))
    for slug, title in [
        ("letters", "Efficient LLMs"),
        ("phrase", "Vision-language models"),
        ("part", "Smallmolecule studies in vision"),
    ]:
        suggestible(db, slug, title, analyzed=False)
    assert {s["id"] for s in shortlist(client)} == {"phrase", "letters"}


def test_one_incidental_word_does_not_promote_an_unscreened_paper(library):
    db, _, client = library
    source = "read"
    suggestible(db, source, "Long videos for multi-agent reasoning")
    suggestible(db, "false", "Long hospital records", analyzed=False)
    suggestible(db, "same", "Planning with multi-agent systems", analyzed=False)
    pid = project(client)["id"]
    ok(client.put(API + "/focus", json={"project_id": pid}))
    remember(client, pid, paper_id=source, kind="note", body="Compare error types")
    assert [p["id"] for p in shortlist(client)] == ["same"]


def test_only_project_filter_operates_before_limiting_and_keeps_general_mode(library):
    db, _, client = library
    for i in range(6):
        suggestible(db, str(i), f"Unrelated work {i}", score=10)
    suggestible(db, "new", "Robust table extraction", analyzed=False)
    assert ok(client.get("/api/recommendations?project_only=true"))["total"] == 0
    p = project(client)
    ok(client.put(API + "/focus", json={"project_id": p["id"]}))
    assert len(shortlist(client)) == 7
    response = ok(client.get("/api/recommendations?project_only=true&limit=1"))
    assert response["total"] == 1
    assert response["papers"][0]["id"] == "new"


def test_removing_favorite_keeps_explicit_read_or_in_progress_without_importing_legacy_false_read(
    library,
):
    db, _, client = library
    document(db)
    ok(client.put(API + "/reading/pdf", json={"page": 5}))
    for finished in (False, True):
        ok(client.put(API + "/reading/pdf", json={"page": 5, "finished": finished}))
        for _ in range(2):
            ok(client.post("/api/paper/paper/favorite"))
        paper = db.get_paper_user_state("paper")
        assert paper["reading_status"] == ("read" if finished else "reading")
        assert ok(client.get(API + "/history"))["total"] == 1
    db.add_paper({"id": "old", "title": "Old favorite"})
    db.update_paper_user_state(
        "old", {"reading_status": "favorite", "is_read": 1, "is_favorited": 1}
    )
    ok(client.post("/api/paper/old/favorite"))
    assert db.get_paper_user_state("old")["reading_status"] == "unread"


def test_favorite_preserves_reading_state_even_without_legacy_interactions(library):
    db, _, client = library
    for status in ("read", "reading", "read-later", "unread"):
        pid = "prior-" + status
        db.add_paper({"id": pid, "title": pid, "score": 8, "is_analyzed": True})
        document(db, pid, pid)
        db.update_paper_user_state(
            pid, {"reading_status": status, "is_read": int(status == "read"), "notes": "keep"}
        )
        path = "/api/paper/" + pid
        assert ok(client.post(path + "/favorite"))["isFavorite"]
        assert ok(client.get(path + "/user-state"))["reading_status"] == "favorite"
        listing = ok(client.get("/api/papers?reading_status=favorite"))
        assert listing["total"] == 1
        assert listing["papers"][0]["reading_status"] == "favorite"
        assert ok(client.get("/api/stats"))["favorite_papers"] == 1
        assert pid not in [item["id"] for item in shortlist(client)]
        assert ok(client.get(API + "/reading/" + pid))["finished"] == (status == "read")
        visible = {item["paper_id"] for item in ok(client.get(API + "/history"))["items"]}
        assert (pid in visible) == (status in ("reading", "read"))
        if status == "read-later":
            assert ok(client.get("/api/stats"))["read_later"] == 0
            assert ok(client.get("/api/papers?reading_status=read-later"))["total"] == 0
        assert not ok(client.post(path + "/favorite"))["isFavorite"]
        state = ok(client.get(path + "/user-state"))
        assert state["reading_status"] == status
        assert bool(state["is_read"]) == (status == "read")
        assert state["notes"] == "keep"
        if status == "read-later":
            assert ok(client.get("/api/stats"))["read_later"] == 1
        assert ok(client.get("/api/papers?reading_status=favorite"))["total"] == 0
    with db._connect() as conn:
        assert not conn.execute(
            "SELECT id FROM paper_interactions WHERE interaction_type='read'"
        ).fetchall()


def test_explicit_keyword_can_trace_an_excerpt_even_when_whole_library_uses_that_phrase(library):
    db, _, client = library
    document(db)
    p = project(client)
    ok(client.put(API + "/focus", json={"project_id": p["id"]}))
    e = remember(
        client, p["id"], kind="excerpt", session_id="pdf", page=2, quote="Table extraction"
    )
    for i in range(22):
        suggestible(db, str(i), f"Table extraction via method {i}")
    assert shortlist(client)[0]["research_match"]["memory_id"] == e["id"]


def test_import_reuses_local_pdf_and_keeps_existing_reading_position(library, tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from src.services import pdf_chat

    db, _, client = library
    path = tmp_path / "paper.pdf"
    path.write_bytes(b"%PDF-1.7\nexample")
    db.add_paper({
        "id": "local", "title": "A cached document",
        "pdf_local_path": str(path), "pdf_downloaded": True,
    })

    async def create(content, filename, title):
        assert content == path.read_bytes()
        assert db.add_pdf_chat_session({
            "id": "reader", "title": title, "filename": filename,
            "pdf_path": str(path), "page_count": 3,
        })
        return SimpleNamespace(id="reader")

    reader = SimpleNamespace(create_session=AsyncMock(side_effect=create))
    monkeypatch.setattr(pdf_chat, "get_pdf_chat_service", lambda: reader)
    url = "/api/paper/local/import-to-pdf"
    assert ok(client.post(url))["session_id"] == "reader"
    ok(client.put(API + "/reading/reader", json={"page": 2}))
    assert ok(client.post(url))["session_id"] == "reader"
    assert ok(client.get(API + "/reading/reader"))["page"] == 2
    assert db.get_pdf_chat_session("reader")["paper_id"] == "local"
    reader.create_session.assert_awaited_once()
