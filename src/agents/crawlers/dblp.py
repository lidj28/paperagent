"""DBLP 数据源适配器"""
import asyncio
import re
from datetime import datetime
from typing import Any

from src.agents.crawlers.base_adapter import RobustAdapter
from src.models.paper import Paper, PaperSource


# 检测 arXiv 链接的正则
ARXIV_URL_PATTERN = re.compile(r'arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5}(?:v\d+)?)', re.IGNORECASE)


class DBLPAdapter(RobustAdapter):
    """
    DBLP 数据源适配器 (v2.0)

    继承 RobustAdapter，获得重试、速率限制和连接池复用。
    支持从 Semantic Scholar 补充摘要。
    """

    BASE_URL = "https://dblp.org/search/publ/api"
    S2_URL = "https://api.semanticscholar.org/graph/v1/paper/search"

    def __init__(self, enrich_abstracts: bool = True):
        """
        Args:
            enrich_abstracts: 是否从 Semantic Scholar 补充摘要
        """
        super().__init__()
        self.enrich_abstracts = enrich_abstracts

    @property
    def source_name(self) -> str:
        return "dblp"

    @property
    def display_name(self) -> str:
        return "DBLP"

    @property
    def is_available(self) -> bool:
        return True

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """Fetch latest AI papers from DBLP"""
        query = "machine learning neural network"
        return await self.search(query, max_results)

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """Search papers on DBLP"""
        params = {
            "q": query,
            "format": "json",
            "h": min(max_results, 100),
        }

        data = await self._request_json(self.BASE_URL, params)
        if not data:
            return []

        papers = []
        hits = data.get("result", {}).get("hits", {}).get("hit", [])
        for item in hits:
            paper = self._parse_paper(item.get("info", {}))
            if paper:
                papers.append(paper)

        # 批量补充摘要（限制前10篇以避免速率限制）
        if self.enrich_abstracts and papers:
            papers[:10] = await self._enrich_abstracts_batch(papers[:10])

        return papers

    async def _enrich_abstracts_batch(self, papers: list[Paper]) -> list[Paper]:
        """
        批量从 Semantic Scholar 获取摘要（并发限流）

        Args:
            papers: 需要补充摘要的论文列表

        Returns:
            补充摘要后的论文列表
        """
        semaphore = asyncio.Semaphore(5)

        async def enrich_with_limit(paper: Paper) -> Paper:
            async with semaphore:
                return await self._enrich_single_abstract(paper)

        enriched = await asyncio.gather(
            *[enrich_with_limit(p) for p in papers],
            return_exceptions=True,
        )

        result = []
        for paper, enriched_paper in zip(papers, enriched):
            if isinstance(enriched_paper, Paper):
                result.append(enriched_paper)
            else:
                result.append(paper)

        return result

    async def _enrich_single_abstract(self, paper: Paper) -> Paper:
        """从 Semantic Scholar 获取单篇论文的摘要和 PDF URL"""
        # 如果已有摘要和 PDF，跳过
        if paper.abstract and paper.pdf_url and paper.pdf_url.endswith('.pdf'):
            return paper

        try:
            params = {
                "query": paper.title,
                "limit": 1,
                "fields": "abstract,openAccessPdf,externalIds",
            }

            data = await self._request_json(self.S2_URL, params)
            if not data:
                return paper

            results = data.get("data", [])
            if results:
                result = results[0]
                paper_dict = paper.model_dump()
                updated = False

                # 补充摘要
                if not paper.abstract and result.get("abstract"):
                    paper_dict["abstract"] = result["abstract"]
                    updated = True

                # 补充 PDF URL
                if not paper.pdf_url or not paper.pdf_url.endswith('.pdf'):
                    open_access = result.get("openAccessPdf")
                    if open_access and open_access.get("url"):
                        paper_dict["pdf_url"] = open_access["url"]
                        updated = True
                    else:
                        # 尝试从 arXiv ID 构建
                        external_ids = result.get("externalIds", {})
                        arxiv_id = external_ids.get("ArXiv")
                        if arxiv_id:
                            paper_dict["pdf_url"] = f"https://arxiv.org/pdf/{arxiv_id}.pdf"
                            updated = True

                if updated:
                    return Paper(**paper_dict)

        except Exception:
            pass

        return paper

    def _parse_paper(self, data: dict[str, Any]) -> Paper | None:
        """Parse DBLP paper data"""
        try:
            title = data.get("title", "")
            if not title:
                return None

            authors_data = data.get("authors", {}).get("author", [])
            if isinstance(authors_data, str):
                authors = [authors_data]
            elif isinstance(authors_data, list):
                authors = [a if isinstance(a, str) else a.get("text", "") for a in authors_data]
            else:
                authors = []

            key = data.get("key", "")
            paper_id = key.replace("/", "_") if key else title[:50].replace(" ", "_")

            # 处理 EE (电子版 URL)
            ee = data.get("ee")
            pdf_url = None

            if ee:
                # ee 可能是字符串或列表
                ee_urls = [ee] if isinstance(ee, str) else ee

                for ee_url in ee_urls:
                    # 检查是否是 arXiv 链接
                    match = ARXIV_URL_PATTERN.search(ee_url)
                    if match:
                        arxiv_id = match.group(1)
                        base_id = re.sub(r'v\d+$', '', arxiv_id)
                        pdf_url = f"https://arxiv.org/pdf/{base_id}.pdf"
                        break
                    # 检查是否是直接 PDF 链接
                    elif ee_url.endswith('.pdf'):
                        pdf_url = ee_url
                        break

                # 如果没有找到 PDF，使用第一个 EE 链接（可能是 DOI 或出版商页面）
                if not pdf_url and ee_urls:
                    pdf_url = ee_urls[0]

            # 解析发布年份
            published_date = None
            year = data.get("year")
            if year:
                try:
                    published_date = datetime(int(year), 1, 1)
                except (ValueError, TypeError):
                    pass

            # 提取分类/会议信息
            categories = []
            venue_str = ""
            venue = data.get("venue")
            if venue:
                if isinstance(venue, str):
                    venue_str = venue
                    categories = [venue]
                else:
                    venue_str = venue[0] if venue else ""
                    categories = venue[:3]

            return Paper(
                id=f"dblp:{paper_id}",
                title=title.rstrip("."),
                authors=authors,
                abstract="",  # DBLP doesn't provide abstracts (will be enriched)
                source=PaperSource.DBLP,
                source_id=key,
                url=data.get("url", ""),
                pdf_url=pdf_url,
                venue=venue_str,
                published_date=published_date,
                categories=categories,
            )
        except Exception:
            return None
