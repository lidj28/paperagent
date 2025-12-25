"""DBLP crawler agent"""
import asyncio
import re
from datetime import datetime
from typing import Any

import aiohttp

from src.agents.base import AgentConfig, AgentRole
from src.agents.crawlers.base_crawler import BaseCrawler
from src.models.paper import Paper, PaperSource
from src.config import get_settings


# 检测 arXiv 链接的正则
ARXIV_URL_PATTERN = re.compile(r'arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5}(?:v\d+)?)', re.IGNORECASE)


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


# ==================== v2.0 适配器 ====================

class DBLPAdapter:
    """
    DBLP 数据源适配器 (v2.0)

    实现 SourceAdapter 接口，用于统一 Crawler。
    支持从 Semantic Scholar 补充摘要。
    """

    BASE_URL = "https://dblp.org/search/publ/api"
    S2_URL = "https://api.semanticscholar.org/graph/v1/paper/search"

    def __init__(self, enrich_abstracts: bool = True):
        """
        Args:
            enrich_abstracts: 是否从 Semantic Scholar 补充摘要
        """
        self.settings = get_settings()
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

            except Exception:
                pass

        # 批量补充摘要（限制数量以避免速率限制）
        if self.enrich_abstracts and papers:
            papers = await self._enrich_abstracts_batch(papers[:20])

        return papers

    async def _enrich_abstracts_batch(self, papers: list[Paper]) -> list[Paper]:
        """
        批量从 Semantic Scholar 获取摘要

        Args:
            papers: 需要补充摘要的论文列表

        Returns:
            补充摘要后的论文列表
        """
        async with aiohttp.ClientSession() as session:
            tasks = [self._enrich_single_abstract(session, paper) for paper in papers]
            enriched = await asyncio.gather(*tasks, return_exceptions=True)

            result = []
            for paper, enriched_paper in zip(papers, enriched):
                if isinstance(enriched_paper, Paper):
                    result.append(enriched_paper)
                else:
                    result.append(paper)

            return result

    async def _enrich_single_abstract(
        self,
        session: aiohttp.ClientSession,
        paper: Paper
    ) -> Paper:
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

            async with session.get(
                self.S2_URL,
                params=params,
                timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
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
            venue = data.get("venue")
            if venue:
                categories = [venue] if isinstance(venue, str) else venue[:3]

            return Paper(
                id=f"dblp:{paper_id}",
                title=title.rstrip("."),
                authors=authors,
                abstract="",  # DBLP doesn't provide abstracts (will be enriched)
                source=PaperSource.DBLP,
                source_id=key,
                url=data.get("url", ""),
                pdf_url=pdf_url,
                published_date=published_date,
                categories=categories,
            )
        except Exception:
            return None
