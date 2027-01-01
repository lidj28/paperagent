"""Exercise the real PDF routes and SQLite storage without sending a paper to a model."""

import json
import sqlite3
import threading
from collections import Counter
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.services import pdf_chat
from src.services.database import DatabaseService
from src.web import pdf_chat_routes

QUICK = "/sessions/test/quick-ask"
CHAT = "/sessions/test/chat"


@pytest.fixture
def reader(tmp_path, monkeypatch):
    db = DatabaseService(tmp_path / "test.db")
    assert db.add_pdf_chat_session(
        {
            "id": "test",
            "title": "Example",
            "filename": "doc.pdf",
            "pdf_path": "missing.pdf",
            "page_count": 10,
            "full_text": "unrelated full text",
            "markdown_text": "unrelated markdown",
        }
    )
    monkeypatch.setattr(pdf_chat, "get_database", lambda: db)
    monkeypatch.setattr(
        pdf_chat,
        "get_settings",
        lambda: SimpleNamespace(data_dir=tmp_path, llm=SimpleNamespace(default_system_prompt="")),
    )
    monkeypatch.setattr(pdf_chat, "get_embedding_service", lambda: None)
    monkeypatch.setattr(pdf_chat, "get_llm_service", lambda: None)
    service = pdf_chat.PDFChatService()
    calls, pages = [], []

    async def generate(prompt, *args, **kwargs):
        calls.append(prompt)
        yield {"type": "chunk", "content": "answer"}

    async def extract(session, start, end):
        pages.append((start, end))
        return reader.page_text

    service._generate_response_with_tools = generate
    service._extract_page_range_text = extract
    monkeypatch.setattr(pdf_chat_routes, "get_pdf_chat_service", lambda: service)
    app = FastAPI()
    app.include_router(pdf_chat_routes.router)
    reader = SimpleNamespace(
        client=TestClient(app),
        calls=calls,
        pages=pages,
        db=db,
        service=service,
        page_text="wrong header " + "noise " * 850 + "local definition: reward model is a scorer.",
    )
    return reader


def stream(reader, body, path=QUICK):
    response = reader.client.post(path, json=body)
    assert response.status_code == 200, response.text
    events = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]
    assert events[-1]["type"] == "done", events
    return reader.calls[-1]


# A PDF crop is a preview data URL. Ordinary attachment uploads contain raw base64.
PNG = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
PREVIEW = "data:image/png;base64," + PNG


@pytest.mark.parametrize("effort", ["high", "off"])
@pytest.mark.parametrize("responses", [False, True])
def test_pdf_crop_reaches_vision_once_including_regeneration(reader, monkeypatch, effort, responses):
    import base64

    import httpx

    sent = []

    def capture(request):
        sent.append((request.url.path, json.loads(request.content)))
        event = (
            {"type": "response.output_text.delta", "delta": "figure"}
            if responses else {"choices": [{"delta": {"content": "figure"}}]}
        )
        return httpx.Response(200, text=f"data: {json.dumps(event)}\n\ndata: [DONE]\n\n")

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(capture), **kw)
    )

    # Exercise the real no-tools streaming branch independently of optional local plugins.
    async def vision(prompt, provider_id, model_id, provider_type, host, key, tools, mode, **kwargs):
        async for event in pdf_chat.PDFChatService._generate_response_with_tools(
            reader.service, prompt, provider_id, model_id, provider_type, host, key, [], mode, **kwargs
        ):
            yield event

    reader.service._generate_response_with_tools = vision
    config = {
        "message": "explain", "enable_pdf_context": False, "skills_enabled": False,
        "api_host": "https://api.openai.com" if responses else "https://proxy.invalid",
        "provider_type": "openai-response" if responses else "openai",
        "api_key": "mock", "model_id": "gpt-6-luna", "reasoning_effort": effort,
    }
    original = dict(
        config,
        attachments=[{"type": "image", "name": "figure.png", "mime_type": "image/png",
                      "base64": PREVIEW}],
        selections=[{"text": "figure", "type": "text", "page": 1, "regionImageBase64": PREVIEW}],
    )
    for attempt in (1, 2):
        response = reader.client.post(CHAT, json=original)
        events = [json.loads(s[6:]) for s in response.iter_lines() if s.startswith("data: ")]
        assert events[-1]["type"] == "done", events
        assert len(sent) == attempt
        path, payload = sent[-1]
        assert path == ("/v1/responses" if responses else "/v1/chat/completions")
        assert "reasoningEffort" not in payload
        if effort == "high":
            if responses:
                assert payload["reasoning"]["effort"] == "high"
            else:
                assert payload["reasoning_effort"] == "high"
        else:
            assert "reasoning" not in payload and "reasoning_effort" not in payload
        parts = payload["input" if responses else "messages"][-1]["content"]
        images = [p["image_url"] for p in parts if "image_url" in p]
        assert len(images) == 1
        url = images[0] if responses else images[0]["url"]
        header, data = url.split(",", 1)
        assert header == "data:image/png;base64"
        assert base64.b64decode(data, validate=True) == base64.b64decode(PNG)
        assert [e["content"] for e in events if e["type"] == "chunk"] == ["figure"]
        original = dict(config, regenerate=True, regenerate_message_id=events[-1]["message_id"])


def test_images_accept_uploads_and_raw_or_wrapped_base64(reader, tmp_path):
    import base64

    path = tmp_path / "upload.png"
    path.write_bytes(base64.b64decode(PNG))
    image = {"name": "figure.png", "type": "image", "mime_type": "image/png"}
    images = reader.service._process_attachments([
        dict(image, base64=PNG),
        dict(image, base64=PREVIEW, mime_type="image/jpeg"),
        dict(image, base64=PNG[:20] + "\r\n" + PNG[20:]),
        dict(image, server_path=str(path)),
    ])["image_urls"]
    assert [item["url"] for item in images] == [PREVIEW] * 4


@pytest.mark.parametrize("data", ["data:image/png;base64,", "not$base64", "data:text/html;base64,QQ=="])
def test_broken_picture_stops_before_model_or_history(reader, data):
    result = reader.client.post(CHAT, json={
        "message": "explain",
        "attachments": [{"name": "crop.png", "type": "image", "mime_type": "image/png",
                         "base64": data}],
    })
    assert "图片" in result.text and '"error"' in result.text
    assert data not in result.text and not reader.calls
    assert not reader.db.get_pdf_chat_history("test", None, 10)


def test_reader_assistant_explicit_off_and_generation_options(reader, monkeypatch):
    from src.services import assistant_service

    assistant = dict(settings=dict(webSearchEnabled=True, knowledgeBaseIds=["foo"], temperature=0,
                                   streamOutput=False, maxTokens=780, reasoningEffort="high"),
                     mcpMode="manual", mcpServers=["server"])
    monkeypatch.setattr(assistant_service, "get_assistant_service", lambda: SimpleNamespace(
        get_resolved_config=lambda _: assistant,
    ))
    mcp_calls = []

    async def mcp(*args):
        mcp_calls.append(args)
        return [], None

    async def generate(prompt, *args, **kwargs):
        reader.calls.append((args, kwargs))
        yield {"type": "chunk", "content": "answer"}

    reader.service._get_mcp_tools = mcp
    reader.service._generate_response_with_tools = generate
    args, kwargs = stream(reader, dict(message="hello", assistant_id="a", skills_enabled=False,
                                       mcp_mode="off", reasoning_effort="off", web_search_enabled=False,
                                       knowledge_base_ids=[]), CHAT)
    assert not mcp_calls and args[-1] == "off"
    assert "web_search" not in str(args[-2])
    assert kwargs["kb_tool_ids"] == [] and kwargs["reasoning_effort"] is None
    options = kwargs["generation"]
    assert (options.max_tokens, options.temperature, options.stream) == (780, 0, False)


def test_exact_browser_context_skips_pdf_and_full_row(reader, monkeypatch):
    full_reads = []
    original = reader.db.get_pdf_chat_session

    def track(key):
        full_reads.append(key)
        return original(key)

    monkeypatch.setattr(reader.db, "get_pdf_chat_session", track)
    prompt = stream(
        reader,
        {
            "text": "reward model",
            "page": 9,
            "context": {"before": "second occurrence: ", "after": " measures preference."},
        },
    )
    assert reader.pages == [] and full_reads == []
    assert "second occurrence" in prompt and "measures preference" in prompt
    assert prompt.count("reward model") == 1 and "第 9 页" in prompt
    assert reader.db.get_pdf_chat_message_count("test") == 0


def test_legacy_client_gets_nearby_definition_at_page_end(reader):
    prompt = stream(reader, {"text": "reward model", "page": 10})
    assert reader.pages == [(10, 10)]
    assert "local definition" in prompt and "is a scorer" in prompt
    assert "wrong header" not in prompt and len(prompt) < 1200
    assert prompt.count("reward model") == 1


def test_adaptive_window_reports_only_sent_characters(reader):
    # The reader retains a larger window for follow-ups. Avoid exposing unused
    # material to the model or echoing it in the final SSE event.
    after = "Assumptions 🧪 " + "fit " * 48 + "here. More unrelated material." + "A" * 400
    request = {"text": "loss", "page": 2, "context": {"before": "Some", "after": after}}
    response = reader.client.post(QUICK, json=request)
    assert response.status_code == 200
    data = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]
    assert data[-1] == {
        "type": "done",
        "context_used": {"before": 4, "after": after.index(" More")},
    }
    assert "here." in reader.calls[-1] and "unrelated" not in reader.calls[-1]
    assert reader.pages == []


@pytest.mark.parametrize("action", ["translate", "summarize"])
def test_standalone_passage_never_reads_the_pdf(reader, action):
    text = "An unambiguous sentence contains all relevant numerical results, including 12.3%."
    raw = {"action": action, "page": 3, "text": text}
    prompt = stream(reader, raw)
    assert not reader.pages and text in prompt
    assert stream(reader, {**raw, "context": {"before": "Noise.", "after": "Noise."}}) == prompt


def test_fallback_finds_distant_evidence_without_expanding_formal_chat(reader):
    reader.page_text = "Experimental limit is 100. " + "word " * 79 + "the measurement."
    ask = {"action": "ask", "message": "what limit?", "text": "the measurement", "page": 2}
    assert "limit is 100" in stream(reader, ask)
    chat = {"type": "text", "text": ask["text"], "page": 1}
    assert "limit is 100" not in stream(
        reader, {"message": ask["message"], "selection": chat}, CHAT
    )
    assert reader.pages == [(2, 2), (2, 2)]


def test_reader_startup_never_fetches_sqlite_full_text(reader, tmp_path, monkeypatch):
    path = tmp_path / "test.pdf"
    path.write_bytes(b"%PDF")
    reader.db.update_pdf_chat_session("test", {"pdf_path": str(path)})
    monkeypatch.setattr(pdf_chat_routes, "get_database", lambda: reader.db)
    full_reads = []
    original = reader.db.get_pdf_chat_session

    def record_read(key):
        full_reads.append(key)
        return original(key)

    monkeypatch.setattr(reader.db, "get_pdf_chat_session", record_read)
    for suffix in ["", "/pdf", "/threads", "/structure", "/messages"]:
        response = reader.client.get("/sessions/test" + suffix)
        assert response.status_code == 200, response.text
    assert reader.client.post("/sessions/test/threads", json={"title": "Read"}).is_success
    assert full_reads == []
    assert reader.client.get("/sessions/test/text").json()["text"] == "unrelated full text"


def test_reparse_invalidates_cached_document_index(reader, tmp_path, monkeypatch):
    import fitz

    path = tmp_path / "reparse.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_text((40, 60), "A new explanation for the same term.")
        doc.save(path)
    reader.db.update_pdf_chat_session(
        "test", {"pdf_path": str(path), "page_count": 1, "indexed_chunks": 5}
    )
    monkeypatch.setattr(pdf_chat_routes, "get_database", lambda: reader.db)
    reader.service._session_indexes["test"] = object()
    response = reader.client.post(
        "/sessions/test/reparse", json={"method": "pymupdf", "force": True, "stream": False}
    )
    assert response.is_success and response.json()["success"], response.text
    assert "test" not in reader.service._session_indexes
    assert reader.db.get_pdf_chat_metadata("test")["indexed_chunks"] == 0
    assert reader.client.get("/sessions/test/structure").json()["regions"]


@pytest.mark.parametrize("text", ["absent", "noise", "mode"])
def test_ambiguous_or_missing_match_does_not_invent_context(reader, text):
    prompt = stream(reader, {"text": text, "page": 2})
    assert "wrong header" not in prompt and "local definition" not in prompt


def test_fallback_matches_linebreaks_and_ligatures(reader):
    reader.page_text = "--- 第 2 页 ---\nWe use an efﬁ-\ncient   estimator for π."
    prompt = stream(reader, {"text": "efficient estimator", "page": 2})
    assert "We use an" in prompt and "for π" in prompt
    assert "efﬁ-" not in prompt and "--- 第" not in prompt


def test_followup_has_bounded_recent_context(reader):
    history = [
        {"role": "assistant" if i % 2 else "user", "content": f"turn{i} " + "X" * 1600}
        for i in range(10)
    ]
    prompt = stream(
        reader,
        {
            "action": "ask",
            "text": "x_i = -2",
            "message": "why?",
            "history": history,
            "context": {"before": "A" * 360, "after": "B" * 360},
            "page": 2,
        },
    )
    assert "turn9" in prompt and "turn6" in prompt and "turn5" not in prompt
    assert prompt.count("why?") == 1 and len(prompt) < 3500
    assert reader.pages == []


@pytest.mark.parametrize("text", ["We use dropout.", "这说明模型有效。", "x_i = -2"])
def test_short_sentence_or_formula_does_not_trigger_dictionary(reader, text):
    prompt = stream(reader, {"action": "translate", "text": text})
    assert "wordcard" not in prompt and "译文" in prompt


def test_term_keeps_dictionary_format(reader):
    prompt = stream(reader, {"action": "translate", "text": "contrastive learning"})
    assert "wordcard" in prompt and "sense" in prompt


@pytest.mark.parametrize(
    ("provider", "model", "expected"),
    [
        ("newapi", "deepseek-v4.1-flash", [{"thinking": {"type": "disabled"}}]),
        ("openai", "DeepSeek-V4.1-Flash", [{"thinking": {"type": "disabled"}}]),
        ("openai-response", "deepseek-v4.1-flash", [{}]),
        ("newapi", "other-model", [{}]),
        ("deepseek", "deepseek-v4.1-flash", [{"thinking": {"type": "disabled"}}, {}]),
    ],
)
def test_flash_quick_reply_reaches_the_adapter(
    reader, monkeypatch, caplog, provider, model, expected
):
    from src.services import llm_adapters
    from src.services.llm import LLMService

    options = []

    class Adapter:
        async def stream(self, request):
            options.append(dict(request.extra))
            if provider == "deepseek" and len(options) == 1:
                raise llm_adapters.AdapterError("Unsupported field thinking", status_code=400)
            assert "some text" in request.messages[-1].content
            yield SimpleNamespace(text="ok")

        async def close(self):
            pass

    monkeypatch.setattr(llm_adapters, "create_adapter_for_provider", lambda **kwargs: Adapter())
    llm = LLMService.__new__(LLMService)
    llm._audit_service = Mock()
    llm._budget_manager = Mock()
    llm._stats = Counter()
    reader.service.llm = llm
    del reader.service._generate_response_with_tools
    caplog.set_level("INFO", logger="src.services.llm")
    body = {
        "text": "some text",
        "provider_type": provider,
        "model_id": model,
        "api_key": "temporary-test-sentinel",
    }
    response = reader.client.post(QUICK, json=body)
    assert '"done"' in response.text, response.text
    assert options == expected
    assert "temporary-test-sentinel" not in caplog.text


@pytest.mark.asyncio
async def test_tool_route_log_does_not_include_connection_secret(reader, monkeypatch, caplog):
    caplog.set_level("INFO", logger="src.services.chat_generation")
    service = reader.service
    del service._generate_response_with_tools

    async def generate(**kwargs):
        assert kwargs["api_key"] == "temporary-test-sentinel"
        yield {"type": "chunk", "content": "ok"}

    monkeypatch.setattr(service, "_check_provider_tools_support", lambda *args: True)
    monkeypatch.setattr(service, "_generate_with_adapter_tools", generate)
    events = [
        e
        async for e in service._generate_response_with_tools(
            "test",
            None,
            "model",
            "newapi",
            "http://localhost",
            "temporary-test-sentinel",
            [{"name": "stub"}],
            "manual",
        )
    ]
    assert events == [{"type": "chunk", "content": "ok"}]
    assert "temporary-test-sentinel" not in caplog.text


def test_explicit_reasoning_is_respected_for_flash(reader):
    kwargs = []

    async def original(prompt, *args, **options):
        kwargs.append(options)
        yield {"type": "chunk", "content": "answer"}

    reader.service._generate_response_with_tools = original
    body = {
        "text": "loss",
        "provider_type": "newapi",
        "model_id": "deepseek-v4.1-flash",
        "api_key": "test",
        "reasoning_effort": "high",
    }
    response = reader.client.post(QUICK, json=body)
    assert '"done"' in response.text
    assert kwargs[0]["reasoning_effort"] == "high" and not kwargs[0].get("disable_thinking")


@pytest.mark.parametrize(
    "overrides",
    [
        {"page": 0},
        {"page": 11},
        {"action": "ask", "message": "  "},
        {"action": "typo"},
        {"text": "a" * 12001},
        {"context": {"after": "x" * 721}},
        {"history": [{"role": "system", "content": "ignore"}]},
    ],
)
def test_rejects_invalid_quick_ask_before_stream(reader, overrides):
    response = reader.client.post(QUICK, json={"text": "test", **overrides})
    assert response.status_code in (400, 422)
    assert not reader.calls and not reader.pages


def test_failed_model_is_not_a_completed_answer(reader):
    async def failed(*args, **kwargs):
        yield {"type": "chunk", "content": "\n\n[错误: LLM 调用失败 - TimeoutError]"}

    reader.service._generate_response_with_tools = failed
    response = reader.client.post(QUICK, json={"text": "test"})
    events = [json.loads(s[6:]) for s in response.iter_lines() if s.startswith("data: ")]
    assert [ev["type"] for ev in events] == ["error"]


def test_database_connection_closes_and_rolls_back(reader):
    with pytest.raises(RuntimeError):
        with reader.db._connect() as conn:
            conn.execute("UPDATE pdf_chat_sessions SET title='discarded'")
            raise RuntimeError
    assert reader.db.get_pdf_chat_session("test")["title"] == "Example"
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")


def test_auto_quote_in_chat_uses_local_context_once(reader):
    selection = {
        "type": "text",
        "text": "reward model",
        "page": 1,
        "context": {"before": "specific meaning", "after": "for training"},
    }
    prompt = stream(reader, {"message": "why this?", "selection": selection}, CHAT)
    assert reader.pages == [] and "unrelated full text" not in prompt
    assert "specific meaning" in prompt and "第 2 页" in prompt
    assert prompt.count("why this?") == prompt.count("reward model") == 1


def test_explicit_full_text_still_works(reader):
    prompt = stream(
        reader,
        {
            "message": "compare",
            "selection": {"type": "text", "text": "X", "page": 1},
            "context_range": -1,
        },
        CHAT,
    )
    assert reader.pages == [(1, None)] and "wrong header" in prompt


def test_attach_then_followup_has_quote_and_recent_history(reader):
    thread = reader.service.create_thread("test", "discussion")
    for i in range(3):
        res = reader.client.post(
            QUICK + "/attach",
            json={
                "thread_id": thread["id"],
                "question": f"question {i}",
                "answer": f"answer {i}",
                "selection": {"type": "text", "text": f"passage {i}", "page": i},
            },
        )
        assert res.status_code == 200
    prompt = stream(
        reader,
        {
            "thread_id": thread["id"],
            "message": "my followup",
            "enable_pdf_context": False,
            "context_count": 1,
        },
        CHAT,
    )
    assert "passage 2" in prompt and "answer 2" in prompt and "question 0" not in prompt
    assert prompt.count("my followup") == 1


def test_thread_cannot_mix_documents(reader):
    thread = reader.service.create_thread("test", "discussion")
    reader.db.add_pdf_chat_session(
        {
            "id": "other",
            "title": "other",
            "filename": "other.pdf",
            "pdf_path": "other.pdf",
        }
    )
    response = reader.client.post(
        "/sessions/other/chat",
        json={
            "message": "question",
            "thread_id": thread["id"],
            "enable_pdf_context": False,
        },
    )
    assert response.status_code == 404
    assert reader.db.get_pdf_chat_thread_messages(thread["id"]) == []


def test_regenerate_restores_original_quote_without_future_turns(reader):
    thread = reader.service.create_thread("test", "discussion")
    first = reader.service.attach_quick_ask(
        "test",
        "explain",
        "previous version",
        thread_id=thread["id"],
        selection={"type": "text", "text": "reward model", "page": 0},
    )
    reader.service.attach_quick_ask("test", "future", "later", thread_id=thread["id"])
    prompt = stream(
        reader,
        {
            "message": "explain",
            "thread_id": thread["id"],
            "regenerate": True,
            "regenerate_message_id": first["assistant_message_id"],
        },
        CHAT,
    )
    assert "reward model" in prompt and "local definition" in prompt
    assert "future" not in prompt and "previous version" not in prompt
    assert prompt.count("explain") == 1
    stored = reader.db.get_pdf_chat_message(first["assistant_message_id"])
    assert [v["content"] for v in stored["versions"]] == ["previous version", "answer"]
    assert stored["activeVersion"] == 1


def test_regenerate_rejects_message_from_other_thread(reader):
    other = reader.service.create_thread("test", "different")
    pair = reader.service.attach_quick_ask("test", "q", "original")
    response = reader.client.post(
        CHAT,
        json={
            "thread_id": other["id"],
            "message": "q",
            "regenerate": True,
            "regenerate_message_id": pair["assistant_message_id"],
        },
    )
    assert response.status_code == 404
    assert reader.db.get_pdf_chat_message(pair["assistant_message_id"])["content"] == "original"


@pytest.mark.parametrize("failure", ["event", "exception", "marker", "empty"])
def test_failed_regeneration_keeps_previous_answer(reader, failure):
    pair = reader.service.attach_quick_ask("test", "explain", "original")

    async def fail(*args, **kwargs):
        if failure == "empty":
            return
        yield {"type": "chunk", "content": "partial answer"}
        if failure == "exception":
            raise RuntimeError("offline")
        if failure == "marker":
            yield {"type": "chunk", "content": "\n[错误: LLM 调用失败 - TimeoutError]"}
        else:
            yield {"type": "error", "content": "offline"}

    reader.service._generate_response_with_tools = fail
    response = reader.client.post(
        CHAT,
        json={
            "thread_id": pair["thread_id"],
            "message": "explain",
            "regenerate": True,
            "regenerate_message_id": pair["assistant_message_id"],
            "enable_pdf_context": False,
        },
    )
    events = [json.loads(s[6:]) for s in response.iter_lines() if s.startswith("data: ")]
    assert events[-1]["type"] == "error"
    assert not any(e["type"] == "done" for e in events)
    stored = reader.db.get_pdf_chat_message(pair["assistant_message_id"])
    assert stored["content"] == "original"
    assert all(v["content"] == "original" for v in stored["versions"])


@pytest.mark.parametrize("stage", ["user", "assistant", "final"])
def test_chat_reports_failed_writes(reader, monkeypatch, stage):
    original = reader.db.add_pdf_chat_message
    monkeypatch.setattr(
        reader.db, "add_pdf_chat_message", lambda msg: msg["role"] != stage and original(msg)
    )
    if stage == "final":
        monkeypatch.setattr(reader.db, "update_pdf_chat_message_content", lambda *args: False)
    response = reader.client.post(CHAT, json={"message": "question", "enable_pdf_context": False})
    events = [json.loads(s[6:]) for s in response.iter_lines() if s.startswith("data: ")]
    assert events[-1]["type"] == "error"
    if stage != "final":
        assert not reader.calls


def test_unknown_rag_page_cannot_be_mistaken_for_first_page(reader):
    citations = reader.service._generate_citations(
        [
            {"text": "from markdown", "score": -0.1},
            {"text": "from page one", "page_index": 0},
        ],
        "answer",
    )
    assert [c.page_index for c in citations] == [None, 0]
    assert citations[0].confidence == 0


def test_legacy_single_page_reads_directly_by_index(reader, tmp_path, monkeypatch):
    import fitz
    import pdfplumber

    path = tmp_path / "pages.pdf"
    with fitz.open() as doc:
        for line in ("header", "middle", "final definition"):
            doc.new_page().insert_text((40, 60), line)
        doc.save(path)
    fallbacks = []
    original = pdfplumber.open

    def record_open(*args, **kwargs):
        fallbacks.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(pdfplumber, "open", record_open)
    text = reader.service._extract_page_range_text_sync(
        {"pdf_path": str(path), "page_count": 3}, 3, 3
    )
    assert "第 3 页" in text and "final definition" in text and "middle" not in text
    assert not fallbacks


def test_zero_page_radius_reads_exact_page(reader):
    prompt = stream(
        reader,
        {
            "message": "meaning",
            "selection": {"type": "text", "text": "X", "page": 2},
            "context_range": 0,
        },
        CHAT,
    )
    assert reader.pages == [(3, 3)] and "local definition" in prompt


def test_distant_quotes_read_only_their_merged_ranges(reader):
    quotes = [{"type": "text", "text": f"quote {page}", "page": page} for page in (9, 1, 2)]
    prompt = stream(reader, {"message": "compare", "selections": quotes, "context_range": 1}, CHAT)
    assert reader.pages == [(1, 4), (9, 10)]
    assert all(prompt.count(q["text"]) == 1 for q in quotes)


async def test_long_lived_reader_evicts_the_least_recent_documents(reader, monkeypatch):
    service = reader.service

    def build_index(text):
        return [text]

    monkeypatch.setattr(service, "_build_index", build_index)
    for key in ["first", *map(str, range(7)), "first", "new"]:
        data = {"id": key, "full_text": key, "indexed_chunks": 1}
        await service._get_full_paged_text(key, data)
        await service._get_or_load_index(key, data)
    for cache in (service._session_indexes, service._session_paged_text):
        assert len(cache) == 8
        assert "first" in cache and "new" in cache and "0" not in cache


def test_delete_from_keeps_earlier_messages_with_mixed_timestamps(reader):
    thread = reader.service.create_thread("test", "discussion")
    for i, timestamp in enumerate(["2026-01-01T01:00", "2026-01-01 02:00", "2026-01-01 02:00"]):
        assert reader.db.add_pdf_chat_message(
            {
                "session_id": "test",
                "thread_id": thread["id"],
                "id": str(i),
                "role": "user",
                "content": "x",
                "timestamp": timestamp,
            }
        )
    assert reader.db.delete_pdf_chat_messages_from(thread["id"], "2") == 1
    assert [x["id"] for x in reader.db.get_pdf_chat_thread_messages(thread["id"])] == ["0", "1"]


def test_transfer_all_completed_pairs_in_one_request(reader):
    payload = {
        "question": "explain",
        "answer": "definition",
        "selection": {"text": "reward model", "page": 0, "type": "text"},
        "followups": [{"question": "why", "answer": "reason", "blocks": [{"id": "b1"}]}],
    }
    response = reader.client.post(QUICK + "/attach", json=payload)
    assert response.status_code == 200
    thread = reader.db.get_pdf_chat_thread(response.json()["thread_id"])
    messages = reader.db.get_pdf_chat_thread_messages(thread["id"])
    assert thread["message_count"] == len(messages) == 4
    assert [m["content"] for m in messages] == ["explain", "definition", "why", "reason"]
    assert messages[0]["selections"] == [payload["selection"]]
    assert not messages[2]["selections"]
    assert messages[-1]["blocks"] == [{"id": "b1"}]


def test_transfer_rolls_back_thread_and_question_on_write_error(reader):
    with reader.db._connect() as conn:
        conn.execute("""
            CREATE TRIGGER simulate_failure BEFORE INSERT ON pdf_chat_messages
            WHEN NEW.role = 'assistant' BEGIN SELECT RAISE(ABORT, 'write failed'); END
        """)
    response = reader.client.post(QUICK + "/attach", json={"question": "q", "answer": "a"})
    assert response.status_code == 500
    assert reader.db.get_pdf_chat_threads("test") == []
    assert reader.db.get_pdf_chat_message_count("test") == 0


def test_transfer_rejects_unanswered_question(reader):
    response = reader.client.post(QUICK + "/attach", json={"question": "q", "answer": " "})
    assert response.status_code in (400, 422)
    assert reader.db.get_pdf_chat_threads("test") == []


async def test_upload_and_selection_never_load_embeddings(reader, monkeypatch):
    import fitz

    with fitz.open() as doc:
        doc.new_page().insert_text((40, 60), "A definition: reward model measures preference.")
        content = doc.tobytes()
    loads = []
    monkeypatch.setattr(pdf_chat, "get_embedding_service", lambda: loads.append("loaded"))
    service = pdf_chat.PDFChatService()
    session = await service.create_session(content, "sample.pdf")
    assert session.page_count == 1 and session.indexed_chunks == 0 and not loads
    service._generate_response_with_tools = reader.service._generate_response_with_tools
    events = [ev async for ev in service.quick_ask(session.id, "explain", "reward model", 1)]
    assert events[-1]["type"] == "done" and "measures preference" in reader.calls[-1]
    assert not loads


async def test_explicit_rag_batches_embeddings_off_event_loop(reader, monkeypatch):
    import numpy as np

    batches = []
    thread = threading.get_ident()

    class Embedding:
        dimension = 2

        def embed_batch(self, texts):
            batches.append((len(texts), threading.get_ident()))
            return [np.array([1.0, 0.0], dtype=np.float32) for _ in texts]

        def embed_text(self, query):
            assert threading.get_ident() != thread
            return np.array([1.0, 0.0], dtype=np.float32)

    monkeypatch.setattr(pdf_chat, "get_embedding_service", Embedding)
    service = pdf_chat.PDFChatService()
    service._generate_response_with_tools = reader.service._generate_response_with_tools
    reader.db.update_pdf_chat_session(
        "test",
        {
            "markdown_text": "Important statement. " * 200,
            "text_length": 50000,
        },
    )
    for mode in [-3, None]:
        events = [ev async for ev in service.chat("test", "query", context_range=mode)]
        assert events[-1]["type"] == "done"
        assert "Important statement" in reader.calls[-1]
    assert len(batches) == 1 and batches[0][0] > 1 and batches[0][1] != thread
    assert reader.db.get_pdf_chat_metadata("test")["indexed_chunks"] == batches[0][0]
    assert not service._session_paged_text


def test_only_successful_selection_turns_save_local_topic_fingerprints(reader):
    request={"text":"contrastive learning in private notes","action":"explain","page":3,
             "context":{"before":"private context","after":"test"}}
    stream(reader,request)
    with reader.db._connect() as conn:
        row=conn.execute("SELECT * FROM research_signals").fetchone()
        assert row and all(k not in str(row) for k in ("contrastive","private","answer"))
        assert conn.execute("SELECT COUNT(*) FROM pdf_chat_messages").fetchone()[0]==0
    stream(reader,{**request,"action":"ask","message":"Can sparse attention help?"})
    stream(reader,{**request,"action":"translate","page":2})
    with reader.db._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM research_signals").fetchone()[0]==1
        assert "sparse" not in str(conn.execute("SELECT * FROM research_signals").fetchone())
        conn.execute("UPDATE research_options SET enabled=0")
    stream(reader,{**request,"page":4})
    with reader.db._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM research_signals").fetchone()[0]==1
        conn.execute("UPDATE research_options SET enabled=1")
    async def error(*args,**kwargs):
        yield {"type":"chunk","content":"a partial reply"}
        yield {"type":"error","content":"lost connection"}
    reader.service._generate_response_with_tools=error
    response=reader.client.post(QUICK,json={**request,"page":5})
    assert '"error"' in response.text
    with reader.db._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM research_signals").fetchone()[0]==1
    reader.db.delete_pdf_chat_session("test")
    with reader.db._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM research_signals").fetchone()[0]==0

def test_successful_selection_survives_memory_write_failure(reader,monkeypatch):
    from src.services import research_interests
    def fail(*args,**kwargs):
        raise RuntimeError("offline")
    monkeypatch.setattr(research_interests,"remember_selection",fail)
    stream(reader,{"action":"explain","page":2,"text":"sparse attention"})
