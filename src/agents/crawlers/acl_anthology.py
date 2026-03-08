"""
ACL Anthology Adapter

NLP 领域权威论文库，获取 ACL、EMNLP、NAACL 等会议论文。
"""
import asyncio
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any

import aiohttp

from src.agents.crawlers.base_adapter import RobustAdapter
from src.models.paper import Paper, PaperSource
from src.config import get_settings


# 从 HTML 中提取论文元数据的正则表达式
AUTHOR_PATTERN = re.compile(r'<span class="[^"]*author[^"]*"[^>]*>([^<]+)</span>', re.IGNORECASE)
ABSTRACT_PATTERN = re.compile(r'<div class="[^"]*abstract[^"]*"[^>]*>\s*<p>([^<]+)</p>', re.IGNORECASE | re.DOTALL)
PDF_LINK_PATTERN = re.compile(r'href="([^"]+\.pdf)"', re.IGNORECASE)


class ACLAnthologyAdapter(RobustAdapter):
    """
    ACL Anthology 数据源适配器

    获取 NLP 领域顶级会议论文：
    - ACL (Annual Meeting of the Association for Computational Linguistics)
    - EMNLP (Empirical Methods in Natural Language Processing)
    - NAACL (North American Chapter of the ACL)
    - EACL (European Chapter of the ACL)
    - CoNLL (Conference on Computational Natural Language Learning)
    - Findings (ACL Findings papers)
    """

    BASE_URL = "https://aclanthology.org"

    # 最近的会议 ID
    RECENT_VENUES = [
        "2024.acl-long",
        "2024.acl-short",
        "2024.emnlp-main",
        "2024.naacl-long",
        "2024.naacl-short",
        "2024.findings-acl",
        "2024.findings-emnlp",
        "2023.acl-long",
        "2023.emnlp-main",
    ]

    def __init__(self, venues: list[str] | None = None):
        """
        Args:
            venues: 要获取的会议列表，默认获取最近的会议
        """
        super().__init__()
        self.venues = venues or self.RECENT_VENUES[:4]

    @property
    def source_name(self) -> str:
        return "acl_anthology"

    @property
    def display_name(self) -> str:
        return "ACL Anthology"

    @property
    def is_available(self) -> bool:
        return False  # Disabled: HTML scraper is fragile, pdf_url construction unreliable

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """
        获取最新 NLP 论文

        从 RSS feed 获取最新发布的论文。
        """
        papers: list[Paper] = []

        try:
            # 使用 RSS feed 获取最新论文
            content = await self._request_text(f"{self.BASE_URL}/rss.xml")
            if content:
                papers = self._parse_rss(content, max_results)

        except Exception:
            pass

        # 如果 RSS 获取失败，尝试从特定会议获取
        if not papers:
            for venue in self.venues:
                try:
                    venue_papers = await self._fetch_venue(venue, max_results // len(self.venues))
                    papers.extend(venue_papers)
                    if len(papers) >= max_results:
                        break
                except Exception:
                    continue

        return papers[:max_results]

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """
        搜索论文

        ACL Anthology 有搜索 API。
        """
        papers: list[Paper] = []

        try:
            # ACL Anthology 搜索 API
            params = {
                "q": query,
            }

            # 使用 HTML 搜索页面（API 有限制）
            content = await self._request_text(
                f"{self.BASE_URL}/search/",
                params=params
            )

            if content:
                # 简单解析搜索结果页面
                papers = self._parse_search_results(content, max_results)

                # 为搜索结果补充详细信息（限制数量以避免过多请求）
                if papers:
                    papers = await self._enrich_papers(papers[:min(len(papers), 10)])

        except Exception:
            pass

        # 如果搜索失败，从 RSS 中过滤
        if not papers:
            all_papers = await self.fetch_latest(max_results * 2)
            query_lower = query.lower()
            papers = [
                p for p in all_papers
                if query_lower in p.title.lower() or query_lower in p.abstract.lower()
            ]

        return papers[:max_results]

    async def _enrich_papers(self, papers: list[Paper]) -> list[Paper]:
        """批量获取论文详细信息"""
        tasks = [self._fetch_paper_details(paper) for paper in papers]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        enriched = []
        for paper, result in zip(papers, results):
            if isinstance(result, Paper):
                enriched.append(result)
            else:
                enriched.append(paper)

        return enriched

    async def _fetch_paper_details(self, paper: Paper) -> Paper:
        """获取单篇论文的详细信息"""
        try:
            content = await self._request_text(paper.url)
            if not content:
                return paper

            paper_dict = paper.model_dump()
            updated = False

            # 提取作者
            if not paper.authors:
                # 更精确的作者模式：匹配 ACL Anthology 的作者链接
                author_matches = re.findall(
                    r'<a[^>]*href="/people/[^"]*"[^>]*>([^<]+)</a>',
                    content
                )
                if author_matches:
                    paper_dict["authors"] = [a.strip() for a in author_matches[:15]]
                    updated = True

            # 提取摘要
            if not paper.abstract:
                # 尝试多种摘要模式
                abstract_match = re.search(
                    r'<div[^>]*class="[^"]*acl-abstract[^"]*"[^>]*>\s*<span[^>]*>([^<]+)</span>',
                    content,
                    re.IGNORECASE | re.DOTALL
                )
                if not abstract_match:
                    abstract_match = re.search(
                        r'<div[^>]*class="[^"]*abstract[^"]*"[^>]*>.*?<p>(.+?)</p>',
                        content,
                        re.IGNORECASE | re.DOTALL
                    )
                if abstract_match:
                    abstract = abstract_match.group(1).strip()
                    # 清理 HTML 实体
                    abstract = re.sub(r'<[^>]+>', '', abstract)
                    abstract = abstract.replace('&nbsp;', ' ').strip()
                    if len(abstract) > 50:  # 确保是有效摘要
                        paper_dict["abstract"] = abstract[:2000]
                        updated = True

            # 验证 PDF URL
            pdf_match = re.search(
                r'<a[^>]*class="[^"]*pdf[^"]*"[^>]*href="([^"]+\.pdf)"',
                content,
                re.IGNORECASE
            )
            if pdf_match:
                pdf_url = pdf_match.group(1)
                if not pdf_url.startswith('http'):
                    pdf_url = f"{self.BASE_URL}{pdf_url}"
                paper_dict["pdf_url"] = pdf_url
                updated = True

            if updated:
                return Paper(**paper_dict)

        except Exception:
            pass

        return paper

    async def _fetch_venue(self, venue_id: str, limit: int) -> list[Paper]:
        """获取特定会议的论文"""
        papers: list[Paper] = []

        try:
            # 获取会议页面的 BibTeX 数据
            content = await self._request_text(f"{self.BASE_URL}/events/{venue_id}/")

            if content:
                # 从 HTML 中提取论文信息
                papers = self._parse_venue_page(content, venue_id, limit)

        except Exception:
            pass

        return papers

    def _parse_rss(self, content: str, max_results: int) -> list[Paper]:
        """解析 RSS feed"""
        papers: list[Paper] = []

        try:
            root = ET.fromstring(content)
            channel = root.find("channel")
            if channel is None:
                return papers

            for item in channel.findall("item")[:max_results]:
                paper = self._parse_rss_item(item)
                if paper:
                    papers.append(paper)

        except ET.ParseError:
            pass

        return papers

    def _parse_rss_item(self, item: ET.Element) -> Paper | None:
        """解析单个 RSS item"""
        try:
            title_elem = item.find("title")
            title = title_elem.text if title_elem is not None and title_elem.text else ""

            if not title:
                return None

            link_elem = item.find("link")
            url = link_elem.text if link_elem is not None and link_elem.text else ""

            description_elem = item.find("description")
            abstract = description_elem.text if description_elem is not None and description_elem.text else ""

            # 从 URL 提取 ID
            paper_id = url.split("/")[-2] if url else ""

            # 提取作者（从 dc:creator 或 description）
            authors: list[str] = []
            creator_elem = item.find("{http://purl.org/dc/elements/1.1/}creator")
            if creator_elem is not None and creator_elem.text:
                authors = [a.strip() for a in creator_elem.text.split(",")]

            # PDF URL
            pdf_url = f"{url.rstrip('/')}.pdf" if url else ""

            # 发布日期
            pub_date_elem = item.find("pubDate")
            published_date = None
            if pub_date_elem is not None and pub_date_elem.text:
                try:
                    # RSS 日期格式: Wed, 01 Jan 2024 00:00:00 +0000
                    published_date = datetime.strptime(
                        pub_date_elem.text[:25],
                        "%a, %d %b %Y %H:%M:%S"
                    )
                except ValueError:
                    pass

            # 从 URL 提取 venue 信息
            # 格式如 /anthology/2024.acl-long.123/ -> ACL 2024
            venue = ""
            if paper_id:
                parts = paper_id.split(".")
                if len(parts) >= 2:
                    year = parts[0] if parts[0].isdigit() else ""
                    conf = parts[1].upper().replace("-LONG", "").replace("-SHORT", "").replace("-MAIN", "")
                    venue = f"{conf} {year}".strip()

            return Paper(
                id=f"acl:{paper_id}",
                title=title,
                authors=authors[:10],
                abstract=abstract[:2000] if abstract else "",  # 限制摘要长度
                source=PaperSource.ACL_ANTHOLOGY,
                source_id=paper_id,
                url=url,
                pdf_url=pdf_url,
                venue=venue,
                published_date=published_date,
            )

        except Exception:
            return None

    def _parse_search_results(self, html: str, max_results: int) -> list[Paper]:
        """解析搜索结果页面"""
        papers: list[Paper] = []

        # 简单的 HTML 解析（查找论文链接和标题）
        # ACL Anthology 的搜索结果格式: <a href="/anthology/...">Title</a>
        import re

        pattern = r'<a\s+href="(/anthology/[^"]+)"[^>]*>([^<]+)</a>'
        matches = re.findall(pattern, html)

        for href, title in matches[:max_results]:
            if not title.strip():
                continue

            paper_id = href.split("/")[-1].rstrip("/")
            url = f"{self.BASE_URL}{href}"
            pdf_url = f"{url}.pdf"

            # 从 paper_id 提取 venue 信息
            # 格式如 2024.acl-long.123 -> ACL 2024
            venue = ""
            if paper_id:
                parts = paper_id.split(".")
                if len(parts) >= 2:
                    year = parts[0] if parts[0].isdigit() else ""
                    conf = parts[1].upper().replace("-LONG", "").replace("-SHORT", "").replace("-MAIN", "")
                    venue = f"{conf} {year}".strip()

            papers.append(Paper(
                id=f"acl:{paper_id}",
                title=title.strip(),
                authors=[],
                abstract="",
                source=PaperSource.ACL_ANTHOLOGY,
                source_id=paper_id,
                url=url,
                pdf_url=pdf_url,
                venue=venue,
            ))

        return papers

    def _parse_venue_page(self, html: str, venue_id: str, limit: int) -> list[Paper]:
        """解析会议页面"""
        papers: list[Paper] = []

        # 简单提取论文链接
        import re

        # 匹配论文条目
        pattern = r'<a\s+class="[^"]*"\s+href="(/anthology/[^"]+)"[^>]*>([^<]+)</a>'
        matches = re.findall(pattern, html)

        for href, title in matches[:limit]:
            if not title.strip() or len(title) < 10:  # 过滤太短的标题
                continue

            paper_id = href.split("/")[-1].rstrip("/")
            url = f"{self.BASE_URL}{href}"
            pdf_url = f"{url}.pdf"

            # 从 venue_id 提取 venue 信息
            # 格式如 2024.acl-long -> ACL 2024
            venue = ""
            if venue_id:
                parts = venue_id.split(".")
                if len(parts) >= 2:
                    year = parts[0] if parts[0].isdigit() else ""
                    conf = parts[1].upper().replace("-LONG", "").replace("-SHORT", "").replace("-MAIN", "")
                    venue = f"{conf} {year}".strip()

            papers.append(Paper(
                id=f"acl:{paper_id}",
                title=title.strip(),
                authors=[],
                abstract="",
                source=PaperSource.ACL_ANTHOLOGY,
                source_id=paper_id,
                url=url,
                pdf_url=pdf_url,
                venue=venue,
                categories=[venue_id],
            ))

        return papers


# 导出
__all__ = ["ACLAnthologyAdapter"]
