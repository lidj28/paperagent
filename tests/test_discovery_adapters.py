"""Discovery adapter contracts observed on the public endpoints, without live calls."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

from src.agents.crawlers import DBLPAdapter, OpenReviewAdapter, SemanticScholarAdapter
from src.agents.crawlers.base_adapter import capture_source_issues
from src.services.discovery import CollectionPlan, collect_source
from tests.discovery_support import isolated_library as isolated_library


def test_openreview_search_uses_submission_parameters_and_real_pdf_fields(monkeypatch):
    adapter = OpenReviewAdapter()
    captured = []

    async def query(url, params):
        captured.append(params)
        return {
            "notes": [
                {
                    "id": "paper",
                    "forum": "paper",
                    "content": {
                        "title": {"value": "A classifier"},
                        "venue": {"value": "ICLR 2025"},
                        "pdf": {"value": "/pdf/abc.pdf"},
                    },
                },
                {"id": "reply", "forum": "paper", "content": {"title": {"value": "Thanks"}}},
                {"id": "metadata", "content": {"title": {"value": "Index entry"}}},
                {
                    "id": "remote",
                    "content": {
                        "title": {"value": "Preprint"},
                        "pdf": {"value": "https://arxiv.org/pdf/2410.13125v1"},
                    },
                },
            ]
        }

    monkeypatch.setattr(adapter, "_request_json", query)
    papers = asyncio.run(adapter.search("transformer", 4))
    assert captured[0]["type"] == "terms" and captured[0]["source"] == "forum"
    assert len(papers) == 3
    assert str(papers[0].pdf_url) == "https://openreview.net/pdf?id=paper"
    assert papers[0].venue == "ICLR 2025"
    assert not papers[1].pdf_url
    assert str(papers[2].pdf_url) == "https://arxiv.org/pdf/2410.13125v1"


def test_dblp_keeps_unenriched_tail_and_does_not_fetch_outside_selected_source(
    library, monkeypatch
):
    _, service, _ = library
    service._init_adapters()
    assert not service._adapters["dblp"].enrich_abstracts
    adapter = DBLPAdapter(enrich_abstracts=True)

    async def query(url, params):
        return {
            "result": {
                "hits": {
                    "hit": [
                        {"info": {"title": f"Graph Networks {i}", "key": f"p/{i}", "year": "2025"}}
                        for i in range(12)
                    ]
                }
            }
        }

    async def enrich(papers):
        assert len(papers) == 10
        return papers

    monkeypatch.setattr(adapter, "_request_json", query)
    monkeypatch.setattr(adapter, "_enrich_abstracts_batch", enrich)
    assert len(asyncio.run(adapter.search("graph", 12))) == 12


def test_rate_limit_does_not_block_other_sources_or_repeat_requests(library, monkeypatch):
    _, service, _ = library
    adapter = SemanticScholarAdapter()
    service._adapters = {"semantic_scholar": adapter}
    response = MagicMock(status=429, headers={"Retry-After": "75"})
    session = MagicMock()
    session.request.return_value.__aenter__ = AsyncMock(return_value=response)
    session.request.return_value.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(adapter, "_get_session", AsyncMock(return_value=session))
    plan = CollectionPlan(sources=["semantic_scholar"], keywords=["paper", "graph"], max_results=2)

    async def run():
        return await asyncio.wait_for(collect_source(service, "semantic_scholar", plan), 1.0)

    result = asyncio.run(run())
    assert result["error"] and "429" in result["error"]
    assert session.request.call_count == 1
    assert adapter.get_health()["retry_after_seconds"] > 0


def test_verification_and_non_json_page_are_not_empty_successes(monkeypatch):
    adapter = DBLPAdapter()
    for code, body, phrase in [(202, None, "202"), (200, "<HTML>Verification</HTML>", "JSON")]:
        monkeypatch.setattr(adapter, "_request_with_retry", AsyncMock(return_value=(code, body)))
        with capture_source_issues() as issues:
            value = asyncio.run(adapter._request_json(adapter.BASE_URL))
        assert value is None
        assert len(issues) == 1 and phrase in issues[0]
        if code == 202:
            assert "验证" in issues[0]
