"""Papers With Code crawler agent"""
import asyncio
from datetime import datetime
from typing import Any

import aiohttp

from src.agents.base import AgentConfig, AgentRole
from src.agents.crawlers.base_crawler import BaseCrawler
from src.models.paper import Paper, PaperSource
from src.config import get_settings


class PapersWithCodeCrawler(BaseCrawler):
    """
    Papers With Code爬虫

    提供论文与代码仓库的关联
    API: https://paperswithcode.com/api/v1/
    """

    BASE_URL = "https://paperswithcode.com/api/v1"

    def __init__(self, config: AgentConfig | None = None):
        super().__init__(
            agent_id="crawler_papers_with_code",
            role=AgentRole.SCOUT,
            config=config,
        )
        self.settings = get_settings()

    @property
    def source_name(self) -> str:
        return "Papers With Code"

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """Fetch latest papers from Papers With Code"""
        papers = []

        async with aiohttp.ClientSession() as session:
            try:
                # Get latest papers
                async with session.get(
                    f"{self.BASE_URL}/papers/",
                    params={"items_per_page": min(max_results, 50), "ordering": "-proceeding"},
                    timeout=aiohttp.ClientTimeout(total=self.settings.crawler.request_timeout)
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        for item in data.get("results", []):
                            paper = self._parse_paper(item)
                            if paper:
                                papers.append(paper)

            except Exception as e:
                self.memory.add({"error": str(e), "timestamp": datetime.now().isoformat()})

        # Filter by relevance
        keywords = self.settings.focus_keywords
        return self.filter_by_relevance(papers, keywords, min_score=0.1)

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """Search papers on Papers With Code"""
        papers = []

        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(
                    f"{self.BASE_URL}/papers/",
                    params={"q": query, "items_per_page": min(max_results, 50)},
                    timeout=aiohttp.ClientTimeout(total=self.settings.crawler.request_timeout)
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        for item in data.get("results", []):
                            paper = self._parse_paper(item)
                            if paper:
                                papers.append(paper)

            except Exception as e:
                self.memory.add({"error": str(e), "timestamp": datetime.now().isoformat()})

        return papers

    def _parse_paper(self, data: dict[str, Any]) -> Paper | None:
        """Parse Papers With Code paper data"""
        try:
            paper_id = data.get("id", "")
            if not paper_id:
                return None

            # Extract code URL if available
            code_url = None
            if data.get("repository_url"):
                code_url = data["repository_url"]

            return Paper(
                id=f"pwc:{paper_id}",
                title=data.get("title", ""),
                authors=data.get("authors", []) or [],
                abstract=data.get("abstract", "") or "",
                source=PaperSource.PAPERS_WITH_CODE,
                source_id=str(paper_id),
                url=data.get("url_abs", "") or f"https://paperswithcode.com/paper/{paper_id}",
                pdf_url=data.get("url_pdf"),
                code_url=code_url,
            )
        except Exception:
            return None
