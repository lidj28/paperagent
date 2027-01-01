"""Offline provider fixture for the single-process settings browser test."""

import json
from types import SimpleNamespace

import httpx
import numpy as np

from src.services import (
    assistant_chat,
    assistant_service,
    knowledge_base,
    llm,
    qdrant_index,
    sandbox,
    skill_tool,
)
from src.services.llm_audit import LLMAuditService
from src.web.routes import assistant_chat as chat_routes
from src.web.routes import assistants
from src.web.routes import knowledge_base as library


def add_chat_fixtures(app, db, root):
    from src.services import prompt_library, user_memory, web_search
    from src.web.routes import llm_providers, memory, prompt_templates, web_search as search_api

    prompt_library.get_database = user_memory.get_database = lambda: db
    app.include_router(memory.router)
    app.include_router(prompt_templates.router)
    app.include_router(search_api.router)

    async def search(self, query, max_results, api_key=""):
        if self.requires_key and api_key != "local-test-key":
            raise ValueError("missing key")
        return [web_search.SearchResult(f"{self.id} {i}", "https://example.org/", query)
                for i in range(max_results)]

    for provider in web_search.PROVIDERS.values():
        type(provider).search = search
    # Keep memory extraction from creating a second provider call in browser tests.
    async def no_extraction(*args, **kwargs):
        return []

    user_memory.UserMemoryService.extract_facts = no_extraction
    llm_providers.get_database = lambda: db
    app.include_router(llm_providers.router)
    for module in (assistant_chat, assistant_service, knowledge_base):
        module.get_database = lambda: db
    isolated = db.settings.model_copy(update={"data_dir": root})
    knowledge_base.get_settings = qdrant_index.get_settings = lambda: isolated
    knowledge_base.get_embedding_service = lambda: SimpleNamespace(
        dimension=2, embed_text=lambda _: np.array([1, 0], dtype=np.float32),
        embed_batch=lambda texts: [np.array([1, 0], dtype=np.float32) for _ in texts],
    )
    skill_tool.get_skill_tool_definitions = lambda _: []
    sandbox.sandbox_runtime_info = lambda: {"available": False}
    llm.get_llm_audit_service = lambda: LLMAuditService(root / "test-audit.db")
    kb = library.get_knowledge_base_service()
    base_id = kb.create_knowledge_base(
        dict(
            name="Offline library",
            keyword_weight=0,
            semantic_weight=1,
            query_rewrite_enabled=False,
        )
    )["id"]
    db.add_knowledge_item(dict(id="doc", base_id=base_id, type="note", content="reference",
                               status="completed", progress=1.0, chunk_count=1))
    db.add_knowledge_chunks(
        [
            dict(
                id="doc_c0",
                item_id="doc",
                base_id=base_id,
                chunk_index=0,
                content="Vector retrieval verified",
                embedding=np.array([1, 0], dtype=np.float32).tobytes(),
            )
        ]
    )
    assistant_service.get_assistant_service()
    assert db.add_llm_provider(
        dict(
            id="p",
            name="offline",
            type="openai",
            enabled=True,
            models=[{"id": name, "name": name} for name in ("test-model", "test-large")],
            apiHost="https://offline.invalid/v1",
            apiKey="test",
        )
    )
    assert db.set_active_model("p", "test-model")
    assert db.update_assistant(
        "asst_default",
        dict(
            modelId="test-model",
            modelProviderId="p",
            mcpMode="manual",
            mcpServers=["server"],
            settings=dict(
                webSearchEnabled=True,
                knowledgeBaseIds=[base_id],
                reasoningEffort="high",
                temperature=0.7,
                contextCount=5,
                maxTokens=4096,
                streamOutput=True,
            ),
        ),
    )
    assert db.add_topic(dict(id="t", assistantId="asst_default", name="Offline"))
    for role in ("user", "assistant"):
        assert db.add_topic_message(
            dict(id=role, topicId="t", role=role, content="previous-" + role)
        )
    calls = []

    async def provider(_, request):
        assert request.url.host == "offline.invalid", request.url.host
        body = json.loads(request.content)
        calls.append(body)
        reply = f"Verified reply {len(calls)}."
        if body.get("stream"):
            event = json.dumps({"choices": [{"delta": {"content": reply}}]})
            return httpx.Response(200, text=f"data: {event}\n\ndata: [DONE]\n\n")
        return httpx.Response(
            200,
            json={
                "model": "test-model",
                "choices": [
                    {"message": {"content": reply}, "finish_reason": "stop"},
                ],
            },
        )

    httpx.AsyncHTTPTransport.handle_async_request = provider
    for router in (assistants.router, assistants.topics_router, chat_routes.router, library.router):
        app.include_router(router)

    @app.get("/api/test/observed")
    def observed():
        index = kb._index_cache.get(base_id)
        return {"requests": calls, "index": index.current_index_type if index is not None else None}
