"""Semantic Scholar crawler agent"""
import asyncio
from datetime import datetime
from typing import Any

import aiohttp

from src.agents.base import AgentConfig, AgentRole
from src.agents.crawlers.base_crawler import BaseCrawler
from src.models.paper import Paper, PaperSource
from src.config import get_settings


class SemanticScholarCrawler(BaseCrawler):
    """
    Semantic Scholar论文爬虫

    API文档: https://api.semanticscholar.org/
    提供引用关系和影响力数据
    """

    BASE_URL = "https://api.semanticscholar.org/graph/v1"

    def __init__(self, config: AgentConfig | None = None):
        super().__init__(
            agent_id="crawler_semantic_scholar",
            role=AgentRole.SCOUT,
            config=config,
        )
        self.settings = get_settings()

    @property
    def source_name(self) -> str:
        return "Semantic Scholar"

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """Fetch latest AI papers from Semantic Scholar"""
        # Search for recent AI papers
        query = "artificial intelligence machine learning"
        return await self.search(query, max_results)

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """Search papers on Semantic Scholar"""
        papers = []
        fields = "paperId,title,abstract,authors,year,citationCount,url,openAccessPdf,fieldsOfStudy"

        params = {
            "query": query,
            "limit": min(max_results, 100),
            "fields": fields,
            "fieldsOfStudy": "Computer Science",
        }

        headers = {}
        # Add API key if available for higher rate limits
        api_key = getattr(self.settings.crawler, 'semantic_scholar_api_key', None)
        if api_key:
            headers["x-api-key"] = api_key

        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(
                    f"{self.BASE_URL}/paper/search",
                    params=params,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=self.settings.crawler.request_timeout)
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        for item in data.get("data", []):
                            paper = self._parse_paper(item)
                            if paper:
                                papers.append(paper)

            except Exception as e:
                self.memory.add({"error": str(e), "timestamp": datetime.now().isoformat()})

        # Filter by relevance
        keywords = self.settings.focus_keywords
        papers = self.filter_by_relevance(papers, keywords, min_score=0.1)

        return papers

    def _parse_paper(self, data: dict[str, Any]) -> Paper | None:
        """Parse Semantic Scholar paper data"""
        try:
            paper_id = data.get("paperId", "")
            if not paper_id:
                return None

            # Extract authors
            authors = [a.get("name", "") for a in data.get("authors", []) if a.get("name")]

            # Extract PDF URL
            pdf_url = None
            open_access = data.get("openAccessPdf")
            if open_access:
                pdf_url = open_access.get("url")

            return Paper(
                id=f"s2:{paper_id}",
                title=data.get("title", ""),
                authors=authors,
                abstract=data.get("abstract", "") or "",
                source=PaperSource.SEMANTIC_SCHOLAR,
                source_id=paper_id,
                url=data.get("url", f"https://www.semanticscholar.org/paper/{paper_id}"),
                pdf_url=pdf_url,
                categories=data.get("fieldsOfStudy", []) or [],
            )
        except Exception:
            return None
