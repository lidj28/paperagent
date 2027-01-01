"""Offline UI integration. Run python -m tests.discovery_browser [screenshot directory]."""

import asyncio
import gc
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import fitz
import uvicorn
from fastapi import FastAPI

from src.services import agent_profile, database, paper_service, pdf_chat, scheduler
from src.services.analysis import grounding, intervention, triage
from src.services.analysis.state import AnalysisRunState
from src.web import pdf_chat_routes as reader_api
from src.web.routes import agent_profiles, analysis, preferences, research, subscriptions
from src.web.routes import scheduler as scheduler_api


class OfflineSource:
    is_available = True
    display_name = "arXiv"

    def get_health(self):
        return {
            "source": "arxiv",
            "display_name": self.display_name,
            "is_available": True,
            "circuit_state": "closed",
            "request_count": 1,
            "error_count": 0,
            "error_rate": 0,
        }

    async def discover(self, **kwargs):
        from src.models.paper import Paper, PaperSource

        await asyncio.sleep(0.15)
        return [
            Paper(
                id=f"demo:{i}",
                title=f"New vision study {i}",
                abstract="Vision models",
                source=PaperSource.ARXIV,
                source_id=f"demo-{i}",
                categories=["cs.CV"],
                published_date="2025-05-01",
                authors=["Test Author"],
            )
            for i in range(3)
        ]


class OfflineHarness:
    async def run(self, config, control_ref, **kwargs):
        state = AnalysisRunState(config.paper_id, run_id=config.run_id)
        control_ref["state"] = state
        await asyncio.sleep(0.8)
        state.report = {
            "markdown": "A verified result [p.1]",
            "scores": {"rigor": {"score": 8}},
            "recommendation": "建议检查表 2 的对照实验",
        }
        yield {"type": "report", **state.report}


async def offline_triage(self, paper, *args, **kwargs):
    await asyncio.sleep(0.1)
    return triage.TriageVerdict(
        paper["id"], True, 0.89, "有完整基线对比，建议核对表 2 的消融实验。"
    )


def app_with_library(root, *, include_chat=False):
    db = database.DatabaseService(root / "paperagent.db")
    service = paper_service.PaperService.__new__(paper_service.PaperService)
    service.db = db
    service._adapters = {"arxiv": OfflineSource()}
    if include_chat:
        service._adapters["dblp"] = OfflineSource()
    for module in (
        paper_service,
        subscriptions,
        analysis,
        intervention,
        grounding,
        agent_profile,
        database,
        scheduler,
        reader_api,
    ):
        module.get_database = lambda: db
    schedules = scheduler.SchedulerService()
    scheduler.get_scheduler = lambda: schedules
    paper_service.get_paper_service = subscriptions.get_paper_service = lambda: service
    intervention.get_harness = OfflineHarness
    triage.TriageService.triage_paper = offline_triage
    if not include_chat:
        from types import SimpleNamespace
        from src.services import llm

        async def digest(**kwargs):
            assert "A verified result" in kwargs["prompt"]
            return "离线简报已包含本次深读的证据"

        llm.get_llm_service = lambda: SimpleNamespace(generate=digest)
    reader = pdf_chat.PDFChatService.__new__(pdf_chat.PDFChatService)
    reader.db = db
    reader.pdf_dir = root

    async def generate(*args, **kwargs):
        yield {"type": "chunk", "content": "本地选区测试回答"}

    reader._generate_response_with_tools = generate
    pdf_chat.get_pdf_chat_service = reader_api.get_pdf_chat_service = lambda: reader
    path = root / "sample.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_textbox(fitz.Rect(10, 10, 470, 500), "Visual reasoning. " * 30)
        doc.new_page().insert_textbox(
            fitz.Rect(20, 40, 525, 500),
            "Low rank adaptation for visual reasoning with supervision. " * 10,
        )
        doc.new_page().insert_textbox(fitz.Rect(20, 40, 525, 500), "Discussion and future work.")
        doc.save(path)
    for i in range(32):
        pid = f"arxiv:2501.{10000 + i}v1"
        db.add_paper(
            {
                "id": pid,
                "title": f"Efficient visual reasoning in multimodal language models · Study {i}",
                "abstract": (
                    "We study how supervision affects visual reasoning. "
                    "Our controlled experiments compare multiple models and training strategies. "
                )
                * 4
                + (
                    "Low rank adaptation can reduce annotation requirements."
                    if i in (24, 27, 29)
                    else ""
                ),
                "topics": ["cs.CV", "cs.LG"],
                "source": "arxiv",
                "authors": ["An Li", "Yun Wu", "Bo Yang"],
                "published_date": f"2025-03-{i % 28 + 1:02d}",
                "pdf_local_path": str(path),
                "pdf_downloaded": True,
                "created_at": f"2025-05-01T22:{i:02d}:00",
            }
        )
    db.update_paper_analysis(
        "arxiv:2501.10029v1",
        {"dimension_scores": {"rigor": 7.8}, "summary": "Archived summary with results."},
        7.8,
        "recommended",
    )
    db.upsert_paper_triage(
        "arxiv:2501.10030v1",
        {"worth_reading": True, "confidence": 0.9, "reason": "建议核查基线差异"},
    )
    db.create_analysis_run("sample-run", "arxiv:2501.10028v1")
    db.upsert_analysis_finding(
        "sample-run", {"id": "F1", "claim": "独立分析结论用于验证来源", "anchors": ["[p.2]"]}
    )
    db.update_analysis_run("sample-run", status="done")
    app = FastAPI()
    if include_chat:
        from tests.assistant_browser import add_chat_fixtures
        from tests.profile_fixtures import seed_profile

        add_chat_fixtures(app, db, root)
        seed_profile(db, {
            "name": "验证方案",
            "model_config": {"analysis": {"provider_id": "p", "model_id": "test-large"}},
            "pipeline_params": {"budget": 47, "skills": False, "reasoning_effort": "high"},
        })
    else:
        from src.web.routes import llm_providers
        llm_providers.get_database = lambda: db
        db.add_llm_provider({"id": "offline", "name": "offline", "type": "openai", "enabled": True,
                             "apiHost": "https://offline.invalid/v1", "models": [{"id": "offline-model"}]})
        db.set_active_model("offline", "offline-model")
        app.include_router(llm_providers.router)
    research.get_database = lambda: db
    app.include_router(research.router)
    app.include_router(scheduler_api.router)
    app.include_router(reader_api.router, prefix="/api/pdf-chat")
    for router in (
        subscriptions.router,
        subscriptions.papers_router,
        analysis.router,
        preferences.router,
        agent_profiles.router,
    ):
        app.include_router(router)

    # The reader toolbar also loads unrelated app integrations. Keep these
    # empty in the temporary server, while using the real PDF routes above.
    @app.get("/api/document-library/tree")
    async def tree():
        return {"folders": [], "documents": [], "tree": []}

    if not include_chat:
        @app.get("/api/kb/bases")
        async def bases():
            return {"bases": [], "total": 0}

        @app.get("/api/assistants")
        async def assistants():
            return {"assistants": []}

    @app.get("/api/mcp/servers")
    async def mcp():
        return {"servers": []}

    @app.get("/api/mcp/events")
    async def events():
        from fastapi import Response

        return Response(status_code=204)

    @app.get("/api/skills/registry")
    async def skills():
        return {"skills": []}

    return app


def main():
    args = sys.argv[1:]
    script = "frontend/tests/discovery.e2e.mjs"
    if args[:1] in (["--settings"], ["--controls"], ["--knowledge"]):
        script = f"frontend/tests/{args[0][2:]}.e2e.mjs"
        args = args[1:]
    with tempfile.TemporaryDirectory() as temp, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        app = app_with_library(Path(temp), include_chat=not script.endswith("discovery.e2e.mjs"))
        if "--dist" in args:
            from src.web.app import _mount_frontend
            _mount_frontend(app)
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            if script.endswith("knowledge.e2e.mjs"):
                # Simulate an orphan appearing after the initial startup scan.
                db = database.get_database()
                base_id = db.get_knowledge_item("doc")["base_id"]
                for item_id, state in [("orphan", "processing"), ("legacy", "error")]:
                    db.add_knowledge_item(dict(
                        id=item_id, base_id=base_id, type="note", content=item_id, status=state,
                    ))
            return subprocess.run(
                [
                    "node",
                    script,
                    str(sock.getsockname()[1]),
                    temp,
                    *args,
                ],
                check=False,
                timeout=150,
            ).returncode
        finally:
            server.should_exit = True
            thread.join(5)
            # This test app owns its SQLite readers outside the production lifespan.
            database.get_database().close_readers()
            gc.collect()


if __name__ == "__main__":
    raise SystemExit(main())
