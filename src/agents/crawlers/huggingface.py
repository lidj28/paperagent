"""HuggingFace Daily Papers crawler"""
import asyncio
from datetime import datetime
from typing import Any

import aiohttp

from src.agents.base import AgentConfig, AgentRole
from src.agents.crawlers.base_crawler import BaseCrawler
from src.models.paper import Paper, PaperSource
from src.config import get_settings


class HuggingFaceCrawler(BaseCrawler):
    """
    HuggingFace Daily Papers爬虫

    获取HuggingFace社区热门论文
    关注开源模型相关研究
    """

    BASE_URL = "https://huggingface.co/api"

    def __init__(self, config: AgentConfig | None = None):
        super().__init__(
            agent_id="crawler_huggingface",
            role=AgentRole.SCOUT,
            config=config,
        )
        self.settings = get_settings()

    @property
    def source_name(self) -> str:
        return "HuggingFace Papers"

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """Fetch latest papers from HuggingFace Daily Papers"""
        papers = []

        async with aiohttp.ClientSession() as session:
            try:
                # HuggingFace daily papers API
                async with session.get(
                    f"{self.BASE_URL}/daily_papers",
                    timeout=aiohttp.ClientTimeout(total=self.settings.crawler.request_timeout)
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        for item in data[:max_results]:
                            paper = self._parse_paper(item)
                            if paper:
                                papers.append(paper)

            except Exception as e:
                self.memory.add({"error": str(e), "timestamp": datetime.now().isoformat()})

        keywords = self.settings.focus_keywords
        return self.filter_by_relevance(papers, keywords, min_score=0.1)

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """Search is not directly supported, return latest filtered"""
        papers = await self.fetch_latest(max_results * 2)
        # Filter by query terms
        query_terms = query.lower().split()
        filtered = []
        for p in papers:
            text = f"{p.title} {p.abstract}".lower()
            if any(term in text for term in query_terms):
                filtered.append(p)
        return filtered[:max_results]

    def _parse_paper(self, data: dict[str, Any]) -> Paper | None:
        """Parse HuggingFace paper data"""
        try:
            paper_data = data.get("paper", {})
            paper_id = paper_data.get("id", "")

            if not paper_id:
                return None

            # Extract authors
            authors = []
            for author in paper_data.get("authors", []):
                name = author.get("name", "")
                if name:
                    authors.append(name)

            # Build URLs
            arxiv_id = paper_id  # HF uses arxiv IDs
            url = f"https://huggingface.co/papers/{arxiv_id}"
            pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"

            return Paper(
                id=f"hf:{arxiv_id}",
                title=paper_data.get("title", ""),
                authors=authors,
                abstract=paper_data.get("summary", "") or "",
                source=PaperSource.HUGGINGFACE,
                source_id=arxiv_id,
                url=url,
                pdf_url=pdf_url,
            )
        except Exception:
            return None
