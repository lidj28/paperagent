"""HuggingFace Daily Papers crawler"""
import asyncio
import re
from datetime import datetime
from typing import Any

import aiohttp

from src.agents.base import AgentConfig, AgentRole
from src.agents.crawlers.base_crawler import BaseCrawler
from src.models.paper import Paper, PaperSource
from src.config import get_settings


# arXiv ID 格式正则表达式 (新格式: 2401.12345, 旧格式: cs/0501001)
ARXIV_ID_PATTERN = re.compile(r'^(\d{4}\.\d{4,5}(v\d+)?|[a-z-]+/\d{7})$', re.IGNORECASE)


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


# ==================== v2.0 适配器 ====================

class HuggingFaceAdapter:
    """
    HuggingFace Daily Papers 数据源适配器 (v2.0)

    实现 SourceAdapter 接口，用于统一 Crawler。

    注意: HuggingFace API 在部分网络环境下可能无法访问。
    如遇连接问题，可通过 enable 参数禁用。
    """

    BASE_URL = "https://huggingface.co/api"

    def __init__(self, enable: bool = True):
        self.settings = get_settings()
        self._enabled = enable

    @property
    def source_name(self) -> str:
        return "huggingface"

    @property
    def display_name(self) -> str:
        return "HuggingFace Papers"

    @property
    def is_available(self) -> bool:
        return self._enabled

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """Fetch latest papers from HuggingFace Daily Papers"""
        papers = []

        async with aiohttp.ClientSession() as session:
            try:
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

            except Exception:
                pass

        return papers

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """
        Enhanced search with better filtering and scoring

        由于 HuggingFace API 不直接支持搜索，我们获取更多论文并进行智能过滤。
        """
        # 获取更多论文以提高命中率
        papers = await self.fetch_latest(max_results * 3)

        if not papers:
            return []

        query_terms = query.lower().split()
        scored_papers: list[tuple[float, Paper]] = []

        for paper in papers:
            # 计算匹配分数
            title_lower = paper.title.lower()
            abstract_lower = paper.abstract.lower() if paper.abstract else ""

            score = 0.0
            for term in query_terms:
                # 标题匹配权重更高
                if term in title_lower:
                    score += 2.0
                # 摘要匹配
                if term in abstract_lower:
                    score += 1.0

            # 完全匹配加分
            if query.lower() in title_lower:
                score += 3.0

            if score > 0:
                scored_papers.append((score, paper))

        # 按分数排序
        scored_papers.sort(key=lambda x: x[0], reverse=True)

        return [paper for _, paper in scored_papers[:max_results]]

    def _parse_paper(self, data: dict[str, Any]) -> Paper | None:
        """Parse HuggingFace paper data"""
        try:
            paper_data = data.get("paper", {})
            paper_id = paper_data.get("id", "")

            if not paper_id:
                return None

            authors = []
            for author in paper_data.get("authors", []):
                name = author.get("name", "")
                if name:
                    authors.append(name)

            arxiv_id = paper_id
            url = f"https://huggingface.co/papers/{arxiv_id}"

            # 验证 arXiv ID 格式，只有有效的 ID 才构建 PDF URL
            pdf_url = None
            if ARXIV_ID_PATTERN.match(arxiv_id):
                # 移除版本号以获取基础 ID
                base_id = re.sub(r'v\d+$', '', arxiv_id)
                pdf_url = f"https://arxiv.org/pdf/{base_id}.pdf"

            # 解析发布日期
            published_date = None
            published_at = data.get("publishedAt") or paper_data.get("publishedAt")
            if published_at:
                try:
                    # ISO 格式: 2024-01-15T12:00:00.000Z
                    published_date = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
                except (ValueError, AttributeError):
                    pass

            return Paper(
                id=f"hf:{arxiv_id}",
                title=paper_data.get("title", ""),
                authors=authors,
                abstract=paper_data.get("summary", "") or "",
                source=PaperSource.HUGGINGFACE,
                source_id=arxiv_id,
                url=url,
                pdf_url=pdf_url,
                published_date=published_date,
            )
        except Exception:
            return None
