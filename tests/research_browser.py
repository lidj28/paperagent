"""Exercise the production UI with a temporary database and a generated three-page PDF."""

import gc
import os
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import fitz
import uvicorn


def load_library(root):
    # The settings singleton must see the temporary directory before the app imports it.
    os.environ["DATA_DIR"] = str(root)
    from src.services import database
    from src.web.app import app

    db = database.DatabaseService(root / "paperagent.db")
    database._database = db
    pdf = root / "example.pdf"
    sentence = "We probe hidden representations for syntactic information in attention heads."
    with fitz.open() as doc:
        for text in ("Introduction", sentence, "Discussion"):
            doc.new_page().insert_text((32, 92), text)
        doc.save(pdf)
    examples = [
        ("Understanding Transformer Representations", sentence),
        ("Probing Syntax in Attention Heads", "We probe contextual representations to recover syntax."),
        ("Diagnostic Probes for Transformers", "Probing classifiers measure syntactic information."),
        ("Low-Rank Adaptation for Small Models", "We use LoRA to fine-tune a language model."),
        ("Distilling a Language Model", "We use knowledge distillation to transfer soft labels."),
    ]
    for i, (title, abstract) in enumerate(examples):
        assert db.add_paper({
            "id": f"demo-{i}", "title": title, "abstract": abstract,
            "source": "arxiv", "authors": ["Demo Author"], "topics": ["cs.CL"],
            "pdf_local_path": str(pdf), "pdf_downloaded": True, "published_date": "2025-03-01",
        })
    assert db.add_pdf_chat_session({
        "id": "demo-pdf", "paper_id": "demo-0", "title": examples[0][0],
        "filename": pdf.name, "pdf_path": str(pdf), "page_count": 3, "full_text": sentence,
    })
    assert db.add_pdf_chat_message({
        "id": "demo-selection", "session_id": "demo-pdf", "role": "user",
        "content": "怎样探测隐藏表示中编码的句法结构？", "selections": [{"page": 1, "text": sentence}],
    })
    return app


def main():
    if not Path("frontend/dist/index.html").is_file():
        raise SystemExit("Run npm run build --prefix frontend first.")
    with tempfile.TemporaryDirectory() as temp, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        app = load_library(Path(temp))
        config = uvicorn.Config(app, log_level="error", lifespan="off")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            subprocess.run(
                ["node", "frontend/tests/recommendations.e2e.mjs", str(sock.getsockname()[1])],
                check=True,
                timeout=120,
            )
        finally:
            server.should_exit = True
            thread.join(5)
            gc.collect()


if __name__ == "__main__":
    main()
