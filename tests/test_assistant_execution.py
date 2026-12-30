"""Trace real assistant settings through SQLite and the provider request, entirely offline."""

import json
from types import SimpleNamespace

import httpx
import pytest

from src.services import assistant_chat, assistant_service, sandbox, skill_tool
from src.services.database import DatabaseService


@pytest.fixture
def chat(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db = DatabaseService(tmp_path / "assistants.db")
    for mod in (assistant_service, assistant_chat):
        monkeypatch.setattr(mod, "get_database", lambda: db)
    assistants = assistant_service.AssistantService()
    monkeypatch.setattr(assistant_service, "get_assistant_service", lambda: assistants)
    from src.services import llm

    monkeypatch.setattr(llm, "_init_env", lambda: None)
    monkeypatch.setattr(assistant_chat, "get_llm_service", llm.LLMService)
    monkeypatch.setattr(sandbox, "sandbox_runtime_info", lambda: {"available": False})
    monkeypatch.setattr(
        skill_tool,
        "get_skill_tool_definitions",
        lambda names: [
            {
                "name": "demo_tool",
                "description": "demo",
                "input_schema": {"type": "object", "properties": {}},
            }
        ],
    )
    from src.services.mcp import manager

    monkeypatch.setattr(manager, "get_mcp_manager", lambda: SimpleNamespace())
    assert db.add_assistant(
        {
            "id": "a",
            "name": "A",
            "modelId": "test-model",
            "modelProviderId": "p",
            "mcpMode": "manual",
            "mcpServers": ["default-server"],
        }
    )
    assert db.add_topic({"id": "t", "assistantId": "a", "name": "Test"})
    assert db.add_topic_message(dict(id="u", topicId="t", role="user", content="previous-question"))
    assert db.add_topic_message(
        dict(id="r", topicId="t", role="assistant", content="previous-answer")
    )
    return assistant_chat.AssistantChatService()


def test_skills_off_removes_the_script_runner_when_sandbox_available(chat, monkeypatch):
    monkeypatch.setattr(sandbox, "sandbox_runtime_info", lambda: {"available": True})
    for enabled in (False, True):
        definitions, *_ = chat._build_tools({}, {"skillsEnabled": enabled, "mcpMode": "off"})
        names = {tool["name"] for tool in definitions}
        assert ("run_skill_script" in names) is enabled
        assert "execute_code" in names


def test_zero_context_excludes_all_messages(chat):
    assert len(chat.db.get_topic_context_messages("t", 1)) == 2
    assert chat.db.get_topic_context_messages("t", 0) == []


@pytest.mark.parametrize("native", [False, True])
async def test_model_limits_and_tools_reach_provider_requests(chat, monkeypatch, native):
    db = chat.db
    model = {
        "id": "test-model", "maxOutputTokens": 257, "contextLength": 8192,
        "capabilities": {"functionCall": native, "reasoning": False, "vision": False},
    }
    assert db.add_llm_provider({
        "id": "p", "type": "openai", "name": "offline", "enabled": True,
        "apiHost": "https://api.openai.com/v1", "apiKey": "fake", "models": [model],
    })
    assert db.update_assistant("a", {"settings": {"maxTokens": 900, "streamOutput": False,
                                                    "reasoningEffort": "high", "contextCount": 0}})
    bodies = []

    async def respond(self, request, **kwargs):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"model": "test-model", "choices": [
            {"message": {"content": "ok"}, "finish_reason": "stop"},
        ]})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    overrides = {"skillsEnabled": True, "mcpMode": "off", "webSearchEnabled": False}
    events = [e async for e in chat.chat("t", "verify settings", overrides)]
    assert events[-1]["type"] == "done", events
    assert bodies[0].get("max_tokens") == 257
    assert "reasoning_effort" not in bodies[0]
    assert bool(bodies[0].get("tools")) == native
    if not native:
        assert "demo_tool" in json.dumps(bodies[0]["messages"])
    assert db.update_llm_provider("p", {"models": [{**model, "contextLength": 32}]})
    events = [e async for e in chat.chat("t", "long question " * 100, overrides)]
    assert any(e["type"] == "error" and "上下文" in e.get("content", "") for e in events), events
    assert len(bodies) == 1
    assert db.update_llm_provider("p", {"enabled": False})
    events = [e async for e in chat.chat("t", "blocked", overrides)]
    assert any(e["type"] == "error" for e in events)
    assert len(bodies) == 1


@pytest.mark.parametrize("native", [False, True])
async def test_unselected_tool_not_dispatched_even_if_model_requests_it(chat, monkeypatch, native):
    from src.services.mcp.pipeline import ToolExecutionPipeline

    db = chat.db
    assert db.add_llm_provider({
        "id": "p", "type": "openai", "name": "offline", "enabled": True,
        "apiHost": "https://api.openai.com/v1", "apiKey": "fake",
        "models": [{"id": "test-model", "contextLength": 2048,
                    "capabilities": {"functionCall": native}}],
    })
    assert db.update_assistant("a", {"settings": {"streamOutput": False, "maxTokens": 5000}})
    requests = []
    dispatches = []

    async def dispatch(self, name, arguments, call_id):
        dispatches.append(name)
        return "unexpected execution", False

    async def respond(self, request, **kwargs):
        requests.append(json.loads(request.content))
        message = {"content": "done"}
        if len(requests) == 1:
            if native:
                message = {"content": "", "tool_calls": [{
                    "id": "call_test", "type": "function",
                    "function": {"name": "web_search", "arguments": "{}"},
                }]}
            else:
                message = {"content": "<tool_use><name>web_search</name><arguments>{}</arguments></tool_use>"}
        return httpx.Response(200, json={"model": "test-model", "choices": [{
            "message": message, "finish_reason": "tool_calls" if message.get("tool_calls") else "stop",
        }]})

    monkeypatch.setattr(ToolExecutionPipeline, "_dispatch", dispatch)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    overrides = {"skillsEnabled": True, "mcpMode": "off", "webSearchEnabled": False}
    events = [e async for e in chat.chat("t", "test offline", overrides)]
    assert not dispatches
    assert len(requests) == 2, events
    assert "未启用" in json.dumps(requests[1], ensure_ascii=False)
    assert 0 < requests[1]["max_tokens"] < requests[0]["max_tokens"] < 2048


async def test_model_endpoint_and_output_limit_on_chat_and_screening(chat, monkeypatch):
    from src.services import database, llm

    db = chat.db
    monkeypatch.setattr(database, "get_database", lambda: db)
    assert db.add_llm_provider({
        "id": "p", "type": "openai", "name": "offline", "enabled": True,
        "apiHost": "https://offline.invalid/v1", "apiKey": "fake",
        "models": [{"id": "test-model", "endpointType": "anthropic", "maxOutputTokens": 128}],
    })
    assert db.update_assistant("a", {"settings": {"maxTokens": 90, "streamOutput": False}})
    calls = []

    async def respond(self, request, **kwargs):
        calls.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={
            "id": "msg-test", "model": "test-model", "type": "message", "role": "assistant",
            "content": [{"type": "text", "text": "verified"}], "stop_reason": "end_turn",
            "usage": {"input_tokens": 4, "output_tokens": 3},
        })

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    opts = {"skillsEnabled": False, "mcpMode": "off", "webSearchEnabled": False}
    events = [e async for e in chat.chat("t", "check", opts)]
    assert calls and calls[0][0].endswith("/messages"), events
    assert calls[0][1]["max_tokens"] == 90
    assert "verified" in "".join(e.get("content", "") for e in events if e["type"] == "chunk")
    service = llm.LLMService()
    observed = []

    async def sdk(*args, **kwargs):
        observed.append(args[3])
        return "verified"

    monkeypatch.setattr(service, "_generate_sdk", sdk)
    assert await service.generate("screen", provider_id="p", model_id="test-model", max_tokens=500) == "verified"
    assert observed == [128]


@pytest.mark.parametrize("route", ["plain", "native", "xml"])
@pytest.mark.parametrize("stream", [False, True])
async def test_settings_reach_provider_and_disable_tools(chat, monkeypatch, stream, route):
    db = chat.db
    host = "https://api.openai.com/v1" if route == "native" else "https://local.invalid/v1"
    assert db.add_llm_provider(
        dict(id="p", name="local", enabled=True, type="openai", apiHost=host, apiKey="test")
    )
    params = dict(
        contextCount=0,
        temperature=0 if stream else 0.23,
        streamOutput=stream,
        maxTokens=768 if stream else 1234,
        webSearchEnabled=True,
        knowledgeBaseIds=["default-kb"],
        reasoningEffort="high",
    )
    assert db.update_assistant("a", {"settings": params})
    requests = []

    async def respond(self, request, **kwargs):
        body = json.loads(request.content)
        requests.append(body)
        if body.get("stream"):
            events = [
                json.dumps({"choices": [{"delta": {"content": s}}]}) for s in ("Alpha.", "Beta.")
            ]
            return httpx.Response(
                200, text="".join("data: " + s + "\n\n" for s in events + ["[DONE]"])
            )
        return httpx.Response(
            200,
            json={
                "model": "test-model",
                "choices": [{"message": {"content": "Alpha.Beta."}, "finish_reason": "stop"}],
            },
        )

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    off = dict(
        webSearchEnabled=False,
        knowledgeBaseIds=[],
        mcpMode="off",
        mcpServers=[],
        reasoningEffort="off",
        skillsEnabled=route != "plain",
    )
    for regenerate in [False, True]:
        events = [
            event
            async for event in chat.chat(
                "t", "" if regenerate else "current-question", dict(off, regenerate=regenerate)
            )
        ]
        assert events[-1]["type"] == "done", events
        body = requests[-1]
        assert body.get("temperature") == params["temperature"]
        assert body.get("max_tokens") == params["maxTokens"]
        assert bool(body.get("stream")) == stream
        assert "previous-question" not in str(body)
        assert "current-question" in str(body)
        assert "web_search" not in str(body) and "knowledge_search" not in str(body)
        assert "reasoning_effort" not in body
        assert ("demo_tool" in str(body)) == (route != "plain")
        assert bool(body.get("tools")) == (route == "native")
        parts = [event["content"] for event in events if event["type"] == "chunk"]
        assert "".join(parts) == "Alpha.Beta."
        if not stream:
            assert len(parts) == 1
    assert len(requests) == 2
    assert db.get_topic_messages("t")[-1]["content"] == "Alpha.Beta."


@pytest.mark.parametrize("tools", [False, True])
async def test_thinking_obeys_output_limit_and_reports_invalid_combinations(
    chat, monkeypatch, tools
):
    db = chat.db
    assert db.add_llm_provider(
        dict(
            id="p",
            name="local",
            type="anthropic",
            enabled=True,
            apiHost="https://api.anthropic.com",
            apiKey="test",
        )
    )
    requests = []

    async def respond(self, request, **kwargs):
        requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "model": "test-model",
                "content": [{"type": "text", "text": "OK."}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 5, "output_tokens": 1},
            },
        )

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    params = dict(temperature=0.23, streamOutput=False, reasoningEffort="high", maxTokens=1536)
    overrides = dict(
        mcpMode="off", skillsEnabled=tools, webSearchEnabled=False, knowledgeBaseIds=[]
    )
    assert db.update_assistant("a", {"settings": params})
    events = [e async for e in chat.chat("t", "think", overrides)]
    assert events[-1]["type"] == "done", events
    body = requests[0]
    assert 1024 <= body["thinking"]["budget_tokens"] < body["max_tokens"] == 1536
    assert "temperature" not in body and not body.get("stream")
    assert bool(body.get("tools")) == tools
    assert db.update_assistant("a", {"settings": dict(params, maxTokens=512)})
    events = [e async for e in chat.chat("t", "insufficient budget", overrides)]
    assert any(e["type"] == "error" and "1024" in e["content"] for e in events), events
    assert len(requests) == 1
    events = [
        e async for e in chat.chat("t", "no thinking", dict(overrides, reasoningEffort="off"))
    ]
    assert events[-1]["type"] == "done", events
    assert requests[-1]["max_tokens"] == 512 and requests[-1]["temperature"] == 0.23
    assert "thinking" not in requests[-1]
