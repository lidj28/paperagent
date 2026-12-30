"""End-to-end queries use a real SQLite library with no user files or model calls."""

from types import SimpleNamespace

from tests.discovery_support import isolated_library as isolated_library
from tests.discovery_support import seed


def test_composed_filters_apply_to_count_before_paging(library):
    db, _, client = library
    seed(db)
    query = {
        "triage": "worth",
        "source": "arxiv",
        "topic": "cs.AI",
        "published_from": "2025-01-03",
        "published_to": "2025-01-05",
        "limit": 1,
        "offset": 1,
        "filter": "analyzed:false",
    }
    data = client.get("/api/papers", params=query).json()
    assert data["total"] == 2
    assert [p["title"] for p in data["papers"]] == ["Paper 2"]
    query.update(offset=0, reading_status="read-later")
    assert client.get("/api/papers", params=query).json()["total"] == 1
    assert client.get("/api/papers?triage=skip&has_pdf=true").json()["total"] == 0
    assert client.get("/api/papers?triage=pending").json()["total"] == 2
    assert client.get("/api/papers?published_to=2025-01-04").json()["total"] == 3


def test_literal_search_includes_abstract_and_escapes_like(library):
    db, _, client = library
    seed(db)
    data = client.get("/api/papers", params={"search": "with 2%"}).json()
    assert [p["title"] for p in data["papers"]] == ["Paper 2"]
    assert client.get("/api/papers", params={"search": "_"}).json()["total"] == 0


def test_filter_errors_do_not_silently_broaden_results(library):
    _, _, client = library
    assert client.get("/api/papers?triage=whatever").status_code == 422
    assert (
        client.get("/api/papers?published_from=2025-01-05&published_to=2025-01-02").status_code
        == 422
    )


def test_library_facets_are_not_page_local(library):
    db, _, client = library
    seed(db)
    data = client.get("/api/stats").json()
    assert data["sources"] == {"arxiv": 5, "openreview": 1}
    assert data["triage_pending"] == 2
    assert data["worth_pending"] == 2
    assert data["read_later"] == 1


def test_discovery_consolidates_versions_and_keeps_existing_report(library):
    db, service, _ = library
    old_id = "semantic_scholar:abc"
    one = SimpleNamespace(
        id=old_id,
        source="semantic_scholar",
        title="Old paper title",
        pdf_url="https://arxiv.org/pdf/2501.12345v1.pdf",
    )
    assert service._store_papers([one]) == (1, 0, [old_id])
    db.update_paper_analysis(old_id, {"report": "carefully reviewed"}, 9, "recommended")
    db.update_paper_user_state(old_id, {"reading_status": "favorite"})
    two = SimpleNamespace(
        id="arxiv:2501.12345v3", source="arxiv", title="Different published title"
    )
    assert service._store_papers([two]) == (0, 1, [])
    assert db.get_paper(old_id)["score"] == 9
    assert db.get_paper_user_state(old_id)["reading_status"] == "favorite"
    # Distinct numbered papers with almost identical titles must not be merged by similarity.
    three = SimpleNamespace(id="dblp:3", source="dblp", title="A detailed study of graphs volume 1")
    four = SimpleNamespace(id="dblp:4", source="dblp", title="A detailed study of graphs volume 2")
    assert service._store_papers([three, four]) == (2, 0, ["dblp:3", "dblp:4"])


def test_duplicate_discovery_adds_pdf_without_clobbering_metadata(library):
    db, service, _ = library
    item = SimpleNamespace(id="arxiv:2501.34567", source="arxiv", title="Report title")
    service._store_papers([item])
    item.pdf_url = "https://arxiv.org/pdf/2501.34567"
    item.title = "Replacement"
    assert service._store_papers([item]) == (0, 1, [])
    saved = db.get_paper(item.id)
    assert saved["pdf_url"] == item.pdf_url
    assert saved["title"] == "Report title"


def test_schedule_keeps_source_limits_and_arxiv_filters(library):
    _, _, client = library
    res = client.post(
        "/api/subscriptions",
        json={
            "name": "Graph",
            "sources": ["arxiv"],
            "keywords": ["graphs"],
            "arxivCategories": ["cs.SI"],
            "maxResultsPerSource": 4,
            "crawlFrequency": "weekly",
        },
    )
    sub = res.json()["subscription"]
    assert sub["arxivCategories"] == ["cs.SI"]
    assert sub["maxResultsPerSource"] == 4
    assert sub["crawlFrequency"] == "weekly"
    updated = client.put(f"/api/subscriptions/{sub['id']}", json={"maxResultsPerSource": 9})
    assert updated.json()["subscription"]["maxResultsPerSource"] == 9
    assert (
        client.put(f"/api/subscriptions/{sub['id']}", json={"maxResultsPerSource": 0}).status_code
        == 422
    )


def streamed(client, payload):
    import json

    response = client.post("/api/crawl/manual", json=payload)
    assert response.status_code == 200
    return [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
    ]


def test_collection_combines_dates_terms_and_exclusions_before_storage(library, monkeypatch):
    from src.agents.crawlers.arxiv import ArxivAdapter

    db, service, client = library
    adapter = ArxivAdapter()
    service._adapters = {"arxiv": adapter}
    captured = []

    async def fetch(params):
        captured.append(params)

        def item(i, title, day, categories=("cs.CV",), pdf=True):
            return SimpleNamespace(
                id=f"arxiv:2501.7000{i}",
                source="arxiv",
                title=title,
                abstract="",
                published_date=day,
                categories=categories,
                pdf_url="https://arxiv.org/pdf/2501.70001" if pdf else "",
            )

        return [
            item(1, "Graph systems in vision", "2025-01-03"),
            item(2, "Graphs survey", "2025-01-03"),
            item(3, "Orthogonal systems", "2025-01-05"),
            item(4, "Vision graph", "2025-01-06"),
            item(5, "Graphs with no time", None),
            item(6, "Graph networks", "2025-01-04", ("cs.AI",)),
            item(7, "Graph systems without PDF", "2025-01-04", pdf=False),
        ]

    async def no_download(ids):
        raise AssertionError("metadata-only collection must not download PDFs")

    monkeypatch.setattr(service, "download_pdfs_for_papers", no_download)
    monkeypatch.setattr(adapter, "_fetch", fetch)
    payload = {
        "sources": ["arxiv", "arxiv"],
        "maxResults": 10,
        "keywords": ["graph", "Graph"],
        "exclude": ["survey"],
        "arxiv_categories": ["cs.CV"],
        "published_from": "2025-01-03",
        "published_to": "2025-01-05",
        "pdf_only": True,
    }
    events = streamed(client, payload)
    assert db.get_paper_count() == 1
    assert len(captured) == 1
    q = captured[0]["search_query"]
    assert "cat:cs.CV" in q and "cat:cs.AI" not in q and "graph" in q
    assert "202501030000" in q and "202501052359" in q
    assert events[-1]["papers_filtered"] == 6
    assert events[-1]["paper_ids"] == ["arxiv:2501.70001"]
    assert streamed(client, payload)[-1]["papers_duplicated"] == 1


def test_subscription_limit_is_per_source_not_per_keyword(library):
    db, service, client = library

    async def search(query, max_results):
        return [
            SimpleNamespace(id=f"test:{query}{i}", title=f"{query} {i}", source="test")
            for i in range(4)
        ]

    service._adapters = {"test": SimpleNamespace(search=search, is_available=True)}
    sub = service.create_subscription(
        {
            "name": "test",
            "sources": ["test"],
            "keywords": ["graph", "vision"],
            "max_results_per_source": 2,
        }
    )
    result = client.post(f"/api/subscriptions/{sub['id']}/crawl").json()["result"]
    assert result["papers_stored"] == 2
    assert db.get_subscription_paper_count(sub["id"]) == 2
    assert result["errors"] == []


def test_collection_separates_unavailable_http_failure_and_empty(library, monkeypatch):
    from src.agents.crawlers.arxiv import ArxivAdapter

    _, service, client = library
    adapter = ArxivAdapter()

    async def fail(*args, **kwargs):
        return 403, None

    async def empty(max_results):
        return []

    monkeypatch.setattr(adapter, "_request_with_retry", fail)
    service._adapters = {
        "arxiv": adapter,
        "empty": SimpleNamespace(is_available=True, fetch_latest=empty),
        "down": SimpleNamespace(is_available=False, fetch_latest=empty),
    }
    events = streamed(client, {"sources": ["arxiv", "empty", "down"]})
    statuses = {e["source"]: e for e in events if e["type"] == "source_done"}
    assert "403" in statuses["arxiv"].get("error", "")
    assert not statuses["empty"].get("error")
    assert statuses["down"].get("error")
    assert len(events[-1]["errors"]) == 2
    assert client.post("/api/crawl/manual", json={"sources": []}).status_code == 422
    assert (
        client.post(
            "/api/crawl/manual", json={"published_from": "2025-02-01", "published_to": "2025-01-01"}
        ).status_code
        == 422
    )
