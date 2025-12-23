"""Base crawler agent"""
from abc import abstractmethod
from typing import Any

from src.agents.base import Agent, AgentConfig, AgentRole
from src.models.paper import Paper
from src.models.message import Task


class BaseCrawler(Agent):
    """Base class for all crawler agents"""

    def __init__(
        self,
        agent_id: str,
        role: AgentRole = AgentRole.SCOUT,
        config: AgentConfig | None = None,
    ):
        super().__init__(agent_id=agent_id, role=role, config=config)
        self.papers_found: list[Paper] = []

    @property
    @abstractmethod
    def source_name(self) -> str:
        """Name of the data source"""
        raise NotImplementedError

    @abstractmethod
    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """Fetch latest papers from the source"""
        raise NotImplementedError

    @abstractmethod
    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """Search papers by query"""
        raise NotImplementedError

    async def process_task(self, task: Task) -> dict[str, Any]:
        """Process crawler task"""
        action = task.input_data.get("action", "fetch_latest")

        if action == "fetch_latest":
            max_results = task.input_data.get("max_results", 100)
            papers = await self.fetch_latest(max_results)
            return {
                "source": self.source_name,
                "action": action,
                "papers_count": len(papers),
                "papers": [p.model_dump() for p in papers],
            }

        elif action == "search":
            query = task.input_data.get("query", "")
            max_results = task.input_data.get("max_results", 50)
            papers = await self.search(query, max_results)
            return {
                "source": self.source_name,
                "action": action,
                "query": query,
                "papers_count": len(papers),
                "papers": [p.model_dump() for p in papers],
            }

        return {"error": f"Unknown action: {action}"}

    def filter_by_relevance(
        self,
        papers: list[Paper],
        keywords: list[str],
        min_score: float = 0.3
    ) -> list[Paper]:
        """Filter papers by relevance to keywords"""
        filtered = []
        for paper in papers:
            score = self._calculate_relevance(paper, keywords)
            paper.relevance_score = score
            if score >= min_score:
                filtered.append(paper)

        return sorted(filtered, key=lambda p: p.relevance_score, reverse=True)

    def _calculate_relevance(self, paper: Paper, keywords: list[str]) -> float:
        """Calculate relevance score based on keywords"""
        if not keywords:
            return 0.5

        text = f"{paper.title} {paper.abstract}".lower()
        matches = sum(1 for kw in keywords if kw.lower() in text)
        return min(1.0, matches / len(keywords) * 2)
