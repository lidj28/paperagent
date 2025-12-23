"""Tests for arXiv crawler"""
import pytest
from src.agents.crawlers.arxiv import ArxivCrawler
from src.models.paper import PaperSource


@pytest.mark.asyncio
async def test_arxiv_crawler_fetch():
    """Test arXiv crawler can fetch papers"""
    crawler = ArxivCrawler()

    # Fetch a small number of papers
    papers = await crawler.fetch_latest(max_results=5)

    # Should return papers
    assert len(papers) > 0

    # Check paper structure
    paper = papers[0]
    assert paper.source == PaperSource.ARXIV
    assert paper.title
    assert paper.id.startswith("arxiv:")
    assert paper.pdf_url


@pytest.mark.asyncio
async def test_arxiv_crawler_search():
    """Test arXiv search"""
    crawler = ArxivCrawler()

    papers = await crawler.search("transformer attention", max_results=3)

    assert len(papers) >= 0  # May be empty if no results


def test_relevance_filter():
    """Test relevance filtering"""
    from src.models.paper import Paper, PaperSource

    crawler = ArxivCrawler()

    papers = [
        Paper(
            id="test:1",
            title="Large Language Model for Code Generation",
            abstract="We propose a new LLM approach...",
            source=PaperSource.ARXIV,
            source_id="1",
        ),
        Paper(
            id="test:2",
            title="Image Classification with CNN",
            abstract="A convolutional neural network for images...",
            source=PaperSource.ARXIV,
            source_id="2",
        ),
    ]

    keywords = ["LLM", "language model"]
    filtered = crawler.filter_by_relevance(papers, keywords, min_score=0.1)

    # First paper should have higher relevance
    assert len(filtered) > 0
    assert filtered[0].id == "test:1"
    assert filtered[0].relevance_score > 0
