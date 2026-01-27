"""arXiv 数据源适配器"""
import asyncio
from datetime import datetime
from typing import Any
import xml.etree.ElementTree as ET

import aiohttp

from src.models.paper import Paper, PaperSource
from src.config import get_settings


# arXiv API namespaces
ARXIV_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
}

class ArxivAdapter:
    """
    arXiv 数据源适配器 (v2.0)

    实现 SourceAdapter 接口，用于统一 Crawler。
    """

    BASE_URL = "http://export.arxiv.org/api/query"

    def __init__(self):
        self.settings = get_settings()

    @property
    def source_name(self) -> str:
        return "arxiv"

    @property
    def display_name(self) -> str:
        return "arXiv"

    @property
    def is_available(self) -> bool:
        return True

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """Fetch latest papers from arXiv"""
        categories = self.settings.crawler.arxiv_categories
        cat_query = " OR ".join(f"cat:{cat}" for cat in categories)

        params = {
            "search_query": cat_query,
            "start": 0,
            "max_results": max_results,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }

        return await self._fetch(params)

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """Search papers on arXiv"""
        categories = self.settings.crawler.arxiv_categories
        cat_query = " OR ".join(f"cat:{cat}" for cat in categories)

        params = {
            "search_query": f"({query}) AND ({cat_query})",
            "start": 0,
            "max_results": max_results,
            "sortBy": "relevance",
        }

        return await self._fetch(params)

    async def _fetch(self, params: dict[str, Any]) -> list[Paper]:
        """Fetch papers from arXiv API"""
        papers = []

        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(
                    self.BASE_URL,
                    params=params,
                    timeout=aiohttp.ClientTimeout(total=self.settings.crawler.request_timeout)
                ) as response:
                    if response.status != 200:
                        return papers

                    xml_content = await response.text()
                    papers = self._parse_response(xml_content)

            except asyncio.TimeoutError:
                pass
            except aiohttp.ClientError:
                pass

        return papers

    def _parse_response(self, xml_content: str) -> list[Paper]:
        """Parse arXiv API XML response"""
        papers = []

        try:
            root = ET.fromstring(xml_content)

            for entry in root.findall("atom:entry", ARXIV_NS):
                paper = self._parse_entry(entry)
                if paper:
                    papers.append(paper)

        except ET.ParseError:
            pass

        return papers

    def _parse_entry(self, entry: ET.Element) -> Paper | None:
        """Parse a single entry from arXiv response"""
        try:
            # Extract ID
            id_elem = entry.find("atom:id", ARXIV_NS)
            if id_elem is None or id_elem.text is None:
                return None

            arxiv_id = id_elem.text.split("/abs/")[-1]

            # Extract title
            title_elem = entry.find("atom:title", ARXIV_NS)
            title = title_elem.text.strip().replace("\n", " ") if title_elem is not None and title_elem.text else ""

            # Extract abstract
            summary_elem = entry.find("atom:summary", ARXIV_NS)
            abstract = summary_elem.text.strip().replace("\n", " ") if summary_elem is not None and summary_elem.text else ""

            # Extract authors
            authors = []
            for author in entry.findall("atom:author", ARXIV_NS):
                name = author.find("atom:name", ARXIV_NS)
                if name is not None and name.text:
                    authors.append(name.text)

            # Extract categories
            categories = []
            primary_cat = entry.find("arxiv:primary_category", ARXIV_NS)
            if primary_cat is not None:
                categories.append(primary_cat.get("term", ""))

            for cat in entry.findall("atom:category", ARXIV_NS):
                term = cat.get("term", "")
                if term and term not in categories:
                    categories.append(term)

            # Extract dates
            published_elem = entry.find("atom:published", ARXIV_NS)
            published_date = None
            if published_elem is not None and published_elem.text:
                try:
                    published_date = datetime.fromisoformat(published_elem.text.replace("Z", "+00:00"))
                except ValueError:
                    pass

            # Extract links
            url = f"https://arxiv.org/abs/{arxiv_id}"
            pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"

            return Paper(
                id=f"arxiv:{arxiv_id}",
                title=title,
                authors=authors,
                abstract=abstract,
                source=PaperSource.ARXIV,
                source_id=arxiv_id,
                url=url,
                pdf_url=pdf_url,
                venue="arXiv",
                categories=categories,
                published_date=published_date,
            )

        except Exception:
            return None


# Quick test
if __name__ == "__main__":
    async def test():
        adapter = ArxivAdapter()
        papers = await adapter.fetch_latest(10)
        for p in papers[:3]:
            print(f"{p.title[:60]}...")

    asyncio.run(test())
