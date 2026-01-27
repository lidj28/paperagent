"""Semantic Scholar 数据源适配器"""
import asyncio
from datetime import datetime
from typing import Any

import aiohttp

from src.models.paper import Paper, PaperSource
from src.config import get_settings


class SemanticScholarAdapter:
    """
    Semantic Scholar 数据源适配器 (v2.0)

    实现 SourceAdapter 接口，用于统一 Crawler。
    """

    BASE_URL = "https://api.semanticscholar.org/graph/v1"

    def __init__(self):
        self.settings = get_settings()

    @property
    def source_name(self) -> str:
        return "semantic_scholar"

    @property
    def display_name(self) -> str:
        return "Semantic Scholar"

    @property
    def is_available(self) -> bool:
        return True

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """Fetch latest AI papers from Semantic Scholar"""
        query = "artificial intelligence machine learning"
        return await self.search(query, max_results)

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """Search papers on Semantic Scholar"""
        papers = []
        fields = "paperId,title,abstract,authors,year,publicationDate,citationCount,url,openAccessPdf,fieldsOfStudy,externalIds"

        params = {
            "query": query,
            "limit": min(max_results, 100),
            "fields": fields,
            "fieldsOfStudy": "Computer Science",
        }

        headers = {}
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

            except Exception:
                pass

        return papers

    def _parse_paper(self, data: dict[str, Any]) -> Paper | None:
        """Parse Semantic Scholar paper data"""
        try:
            paper_id = data.get("paperId", "")
            if not paper_id:
                return None

            authors = [a.get("name", "") for a in data.get("authors", []) if a.get("name")]

            # Extract PDF URL
            pdf_url = None
            open_access = data.get("openAccessPdf")
            if open_access:
                pdf_url = open_access.get("url")

            # Fallback: 尝试从 externalIds 获取 arXiv ID 并构建 PDF URL
            if not pdf_url:
                external_ids = data.get("externalIds", {})
                arxiv_id = external_ids.get("ArXiv")
                if arxiv_id:
                    pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"

            # 解析发布日期
            published_date = None
            pub_date_str = data.get("publicationDate")
            if pub_date_str:
                try:
                    published_date = datetime.strptime(pub_date_str, "%Y-%m-%d")
                except ValueError:
                    pass
            # 回退到年份
            if not published_date:
                year = data.get("year")
                if year:
                    try:
                        published_date = datetime(int(year), 1, 1)
                    except (ValueError, TypeError):
                        pass

            # 解析引用量
            citation_count = data.get("citationCount", 0) or 0

            # 解析发表场所
            venue = data.get("venue", "") or ""

            return Paper(
                id=f"s2:{paper_id}",
                title=data.get("title", ""),
                authors=authors,
                abstract=data.get("abstract", "") or "",
                source=PaperSource.SEMANTIC_SCHOLAR,
                source_id=paper_id,
                url=data.get("url", f"https://www.semanticscholar.org/paper/{paper_id}"),
                pdf_url=pdf_url,
                venue=venue,
                categories=data.get("fieldsOfStudy", []) or [],
                published_date=published_date,
                citation_count=citation_count,
            )
        except Exception:
            return None
