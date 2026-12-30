"""arXiv 数据源适配器"""
import asyncio
from datetime import datetime
import xml.etree.ElementTree as ET

from src.agents.crawlers.base_adapter import RobustAdapter, source_issue
from src.models.paper import Paper, PaperSource


# arXiv API namespaces
ARXIV_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
}

class ArxivAdapter(RobustAdapter):
    """
    arXiv 数据源适配器 (v2.0)

    继承 RobustAdapter，获得重试、速率限制和连接池复用。
    """

    BASE_URL = "https://export.arxiv.org/api/query"

    def __init__(self):
        super().__init__()

    @property
    def source_name(self) -> str:
        return "arxiv"

    @property
    def display_name(self) -> str:
        return "arXiv"

    async def fetch_latest(self, max_results: int = 100, categories: list[str] = None) -> list[Paper]:
        """Fetch latest papers from arXiv

        Args:
            max_results: 最大返回数
            categories: arXiv 分类列表（如 ['cs.AI', 'cs.CL']），不传则使用全局配置
        """
        cats = categories or self.settings.crawler.arxiv_categories
        cat_query = " OR ".join(f"cat:{cat}" for cat in cats)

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

    async def _fetch(self, params: dict) -> list[Paper]:
        """Fetch papers from arXiv API using RobustAdapter"""
        xml_content = await self._request_text(self.BASE_URL, params)
        if not xml_content:
            return []
        return self._parse_response(xml_content)

    async def discover(self, *, keywords, categories, start, end, limit) -> list[Paper]:
        """Combine dates, phrases and categories in one bounded, newest-first query."""
        parts = []
        cats = categories or self.settings.crawler.arxiv_categories
        if cats:
            parts.append("(" + " OR ".join(f"cat:{cat}" for cat in cats) + ")")
        if keywords:
            phrases = [word.replace('"', " ") for word in keywords]
            parts.append("(" + " OR ".join(f'all:"{word}"' for word in phrases) + ")")
        if start or end:
            low = start.strftime("%Y%m%d0000") if start else "199101010000"
            high = (end or datetime.now().date()).strftime("%Y%m%d2359")
            parts.append(f"submittedDate:[{low} TO {high}]")
        return await self._fetch({
            "search_query": " AND ".join(parts) or "cat:cs.*",
            "start": 0, "max_results": limit,
            "sortBy": "submittedDate", "sortOrder": "descending",
        })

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
            source_issue("arXiv 数据格式异常")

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
