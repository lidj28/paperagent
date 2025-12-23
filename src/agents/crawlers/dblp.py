"""DBLP crawler agent"""
import asyncio
from datetime import datetime
from typing import Any

import aiohttp

from src.agents.base import AgentConfig, AgentRole
from src.agents.crawlers.base_crawler import BaseCrawler
from src.models.paper import Paper, PaperSource
from src.config import get_settings


class DBLPCrawler(BaseCrawler):
    """
    DBLP论文爬虫

    计算机领域权威文献数据库
    API: https://dblp.org/faq/13501473.html
    """

    BASE_URL = "https://dblp.org/search/publ/api"

    def __init__(self, config: AgentConfig | None = None):
        super().__init__(
            agent_id="crawler_dblp",
            role=AgentRole.SCOUT,
            config=config,
        )
        self.settings = get_settings()

    @property
    def source_name(self) -> str:
        return "DBLP"

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """Fetch latest AI papers from DBLP"""
        # DBLP doesn't have a "latest" endpoint, use search
        query = "machine learning neural network"
        return await self.search(query, max_results)

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """Search papers on DBLP"""
        papers = []

        params = {
            "q": query,
            "format": "json",
            "h": min(max_results, 100),
        }

        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(
                    self.BASE_URL,
                    params=params,
                    timeout=aiohttp.ClientTimeout(total=self.settings.crawler.request_timeout)
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        hits = data.get("result", {}).get("hits", {}).get("hit", [])
                        for item in hits:
                            paper = self._parse_paper(item.get("info", {}))
                            if paper:
                                papers.append(paper)

            except Exception as e:
                self.memory.add({"error": str(e), "timestamp": datetime.now().isoformat()})

        keywords = self.settings.focus_keywords
        return self.filter_by_relevance(papers, keywords, min_score=0.1)

    def _parse_paper(self, data: dict[str, Any]) -> Paper | None:
        """Parse DBLP paper data"""
        try:
            title = data.get("title", "")
            if not title:
                return None

            # Extract authors (can be string or list)
            authors_data = data.get("authors", {}).get("author", [])
            if isinstance(authors_data, str):
                authors = [authors_data]
            elif isinstance(authors_data, list):
                authors = [a if isinstance(a, str) else a.get("text", "") for a in authors_data]
            else:
                authors = []

            # Generate ID from key
            key = data.get("key", "")
            paper_id = key.replace("/", "_") if key else title[:50].replace(" ", "_")

            return Paper(
                id=f"dblp:{paper_id}",
                title=title.rstrip("."),
                authors=authors,
                abstract="",  # DBLP doesn't provide abstracts
                source=PaperSource.DBLP,
                source_id=key,
                url=data.get("url", ""),
                pdf_url=data.get("ee"),  # Electronic edition URL
            )
        except Exception:
            return None
