"""Semantic Scholar 数据源适配器"""
import logging
from datetime import datetime, timedelta
from typing import Any

from src.agents.crawlers.base_adapter import RobustAdapter
from src.models.paper import Paper, PaperSource

logger = logging.getLogger(__name__)


class SemanticScholarAdapter(RobustAdapter):
    """
    Semantic Scholar 数据源适配器 (v2.0)

    继承 RobustAdapter，获得重试、速率限制和连接池复用。
    """

    BASE_URL = "https://api.semanticscholar.org/graph/v1"

    def __init__(self):
        super().__init__()
        if not self.settings.crawler.semantic_scholar_api_key:
            logger.warning(
                "SemanticScholar API key not set — rate limited to ~100 req/5min. "
                "Set CRAWLER__SEMANTIC_SCHOLAR_API_KEY for higher limits."
            )

    @property
    def source_name(self) -> str:
        return "semantic_scholar"

    @property
    def display_name(self) -> str:
        return "Semantic Scholar"

    @property
    def rate_limit_delay(self) -> float:
        """无 API key 时降低请求频率"""
        if self.settings.crawler.semantic_scholar_api_key:
            return 0.5
        return 3.0

    @property
    def default_headers(self) -> dict[str, str]:
        headers = super().default_headers
        api_key = self.settings.crawler.semantic_scholar_api_key
        if api_key:
            headers["x-api-key"] = api_key
        return headers

    async def fetch_latest(self, max_results: int = 100, days_back: int = None) -> list[Paper]:
        """Fetch latest CS papers from Semantic Scholar

        Args:
            max_results: 最大返回数
            days_back: 回看天数（默认从配置读取）
        """
        fields = "paperId,title,abstract,authors,year,publicationDate,citationCount,url,openAccessPdf,fieldsOfStudy,externalIds"

        days = days_back or self.settings.crawler.semantic_scholar_days_back
        date_from = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
        date_to = datetime.now().strftime("%Y-%m-%d")

        params = {
            "query": "artificial intelligence OR machine learning OR deep learning",
            "limit": min(max_results, 100),
            "fields": fields,
            "fieldsOfStudy": "Computer Science",
            "publicationDateOrYear": f"{date_from}:{date_to}",
            "sort": "publicationDate:desc",
        }

        data = await self._request_json(f"{self.BASE_URL}/paper/search", params)
        if not data:
            return []

        papers = []
        for item in data.get("data", []):
            paper = self._parse_paper(item)
            if paper:
                papers.append(paper)
        return papers

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """Search papers on Semantic Scholar"""
        fields = "paperId,title,abstract,authors,year,publicationDate,citationCount,url,openAccessPdf,fieldsOfStudy,externalIds"

        params = {
            "query": query,
            "limit": min(max_results, 100),
            "fields": fields,
            "fieldsOfStudy": "Computer Science",
        }

        data = await self._request_json(f"{self.BASE_URL}/paper/search", params)
        if not data:
            return []

        papers = []
        for item in data.get("data", []):
            paper = self._parse_paper(item)
            if paper:
                papers.append(paper)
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
