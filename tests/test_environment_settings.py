"""Legacy .env entries must not block startup or shadow active preferences."""

from types import SimpleNamespace

from src.config import Settings
from src.services.paper_service import PaperService


def test_old_environment_ignores_retired_fields_and_preserves_live_controls(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in (
        "LLM__DEFAULT_SYSTEM_PROMPT", "DEFAULT_SYSTEM_PROMPT", "CRAWLER__ARXIV_ENABLED",
        "CRAWLER__REQUEST_TIMEOUT", "CRAWLER__SEMANTIC_SCHOLAR_API_KEY", "PDF__MAX_PAGES_FOR_NATIVE",
    ):
        monkeypatch.delenv(name, raising=False)
    env = tmp_path / ".env"
    env.write_text(
        "LLM__MODEL=old\nLLM__NATIVE_PDF_SUPPORT=false\nLLM__DEFAULT_SYSTEM_PROMPT=active\n"
        "QUALITY__ENABLE_CRITIC_REVIEW=true\nCRAWLER__ARXIV_MAX_RESULTS=17\n"
        "CRAWLER__ARXIV_ENABLED=false\nCRAWLER__REQUEST_TIMEOUT=19\n"
        "CRAWLER__SEMANTIC_SCHOLAR_API_KEY=offline-test\n"
        "PDF__MAX_PAGES_FOR_NATIVE=23\nPDF__CHUNK_MAX_TOKENS=10\n"
        "OUTPUT__MARKDOWN_ENABLED=true\nOUTPUT__HTML_ENABLED=true\n",
        encoding="utf-8",
    )
    settings = Settings(_env_file=env)
    assert settings.llm.model_dump() == {"default_system_prompt": "active"}
    assert not hasattr(settings, "quality")
    assert not hasattr(settings.crawler, "arxiv_max_results")
    assert not hasattr(settings.pdf, "chunk_max_tokens")
    assert not hasattr(settings.output, "markdown_enabled")
    assert settings.pdf.max_pages_for_native == 23
    assert settings.crawler.request_timeout == 19
    assert settings.crawler.semantic_scholar_api_key == "offline-test"
    papers = PaperService.__new__(PaperService)
    saved_sources = {}
    papers.db = SimpleNamespace(settings=settings, general_settings=lambda: {"sources": saved_sources})
    assert not papers.source_enabled("arxiv")
    saved_sources["arxiv"] = True
    assert papers.source_enabled("arxiv")
