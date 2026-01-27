"""
CVF Open Access Adapter

获取计算机视觉顶级会议论文（CVPR/ICCV/ECCV）。
https://openaccess.thecvf.com/
"""
import re
from datetime import datetime
from typing import Any

from src.agents.crawlers.base_adapter import RobustAdapter
from src.models.paper import Paper, PaperSource
from src.config import get_settings


class CVFAdapter(RobustAdapter):
    """
    CVF Open Access 数据源适配器

    获取计算机视觉顶级会议论文：
    - CVPR (IEEE/CVF Conference on Computer Vision and Pattern Recognition)
    - ICCV (IEEE/CVF International Conference on Computer Vision)
    - ECCV (European Conference on Computer Vision)
    - WACV (IEEE/CVF Winter Conference on Applications of Computer Vision)
    """

    BASE_URL = "https://openaccess.thecvf.com"

    # 最近的会议列表（按时间排序）
    RECENT_CONFERENCES = [
        ("CVPR", 2024),
        ("ECCV", 2024),
        ("WACV", 2024),
        ("ICCV", 2023),
        ("CVPR", 2023),
        ("WACV", 2023),
        ("ECCV", 2022),
    ]

    def __init__(self, conferences: list[tuple[str, int]] | None = None):
        """
        Args:
            conferences: 要获取的会议列表 [(name, year), ...]
                        默认获取最近的会议
        """
        super().__init__()
        self.conferences = conferences or self.RECENT_CONFERENCES[:4]

    @property
    def source_name(self) -> str:
        return "cvf"

    @property
    def display_name(self) -> str:
        return "CVF Open Access"

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """
        获取最新计算机视觉论文

        从配置的会议中获取论文列表。
        """
        all_papers: list[Paper] = []
        per_conf = max(max_results // len(self.conferences), 20)

        for conf_name, year in self.conferences:
            try:
                papers = await self._fetch_conference(conf_name, year, per_conf)
                all_papers.extend(papers)
            except Exception:
                continue

            if len(all_papers) >= max_results:
                break

        return all_papers[:max_results]

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """
        搜索论文

        CVF 没有搜索 API，从已获取的论文中过滤。
        """
        # 获取更多论文用于过滤
        all_papers = await self.fetch_latest(max_results * 3)

        query_lower = query.lower()
        query_terms = query_lower.split()

        matched = []
        for paper in all_papers:
            # 检查标题和摘要
            text = f"{paper.title} {paper.abstract}".lower()
            if all(term in text for term in query_terms):
                matched.append(paper)

        return matched[:max_results]

    async def _fetch_conference(
        self,
        conf_name: str,
        year: int,
        limit: int
    ) -> list[Paper]:
        """获取特定会议的论文"""
        papers: list[Paper] = []

        # CVF 使用不同的 URL 结构
        # CVPR/ICCV/WACV: /{CONF}{YEAR}
        # ECCV: /{CONF}{YEAR}
        conf_url = f"{self.BASE_URL}/{conf_name}{year}"

        try:
            content = await self._request_text(conf_url)
            if not content:
                return papers

            # 解析会议页面获取论文列表
            papers = self._parse_conference_page(content, conf_name, year, limit)

            # 批量获取论文详情（限制数量避免过多请求）
            if papers:
                detailed = await self._enrich_papers(papers[:min(limit, 20)])
                return detailed

        except Exception:
            pass

        return papers

    async def _enrich_papers(self, papers: list[Paper]) -> list[Paper]:
        """批量获取论文详细信息"""
        import asyncio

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
                # CVF 页面的作者格式: <div id="authors">Author1, Author2, ...</div>
                author_match = re.search(
                    r'<div[^>]*id=["\']authors["\'][^>]*>([^<]+)</div>',
                    content,
                    re.IGNORECASE
                )
                if author_match:
                    authors_text = author_match.group(1).strip()
                    # 处理 "Author1, Author2, Author3" 格式
                    authors = [a.strip() for a in authors_text.split(",")]
                    if authors:
                        paper_dict["authors"] = authors[:15]
                        updated = True

            # 提取摘要
            if not paper.abstract:
                # 尝试多种摘要模式
                abstract_match = re.search(
                    r'<div[^>]*id=["\']abstract["\'][^>]*>([^<]+)</div>',
                    content,
                    re.IGNORECASE
                )
                if not abstract_match:
                    abstract_match = re.search(
                        r'<div[^>]*class=["\'][^"\']*abstract[^"\']*["\'][^>]*>(.+?)</div>',
                        content,
                        re.IGNORECASE | re.DOTALL
                    )
                if abstract_match:
                    abstract = abstract_match.group(1).strip()
                    # 清理 HTML
                    abstract = re.sub(r'<[^>]+>', '', abstract)
                    abstract = abstract.replace('&nbsp;', ' ')
                    abstract = re.sub(r'\s+', ' ', abstract).strip()
                    if len(abstract) > 50:
                        paper_dict["abstract"] = abstract[:2000]
                        updated = True

            # 确认 PDF URL
            pdf_match = re.search(
                r'href=["\']([^"\']+\.pdf)["\']',
                content,
                re.IGNORECASE
            )
            if pdf_match:
                pdf_url = pdf_match.group(1)
                if not pdf_url.startswith('http'):
                    pdf_url = f"{self.BASE_URL}/{pdf_url.lstrip('/')}"
                paper_dict["pdf_url"] = pdf_url
                updated = True

            # 提取 arXiv 链接（如果有）
            arxiv_match = re.search(
                r'arxiv\.org/abs/(\d+\.\d+)',
                content,
                re.IGNORECASE
            )
            if arxiv_match:
                arxiv_id = arxiv_match.group(1)
                # 如果没有 PDF URL，使用 arXiv
                if not paper_dict.get("pdf_url"):
                    paper_dict["pdf_url"] = f"https://arxiv.org/pdf/{arxiv_id}.pdf"
                    updated = True

            if updated:
                return Paper(**paper_dict)

        except Exception:
            pass

        return paper

    def _parse_conference_page(
        self,
        html: str,
        conf_name: str,
        year: int,
        limit: int
    ) -> list[Paper]:
        """解析会议页面获取论文列表"""
        papers: list[Paper] = []

        # CVF 页面的论文列表格式（多种可能的模式）
        # 模式1: <dt class="ptitle"><a href="...">Title</a></dt>
        # 模式2: <div class="link"><a href="...">Title</a></div>

        # 查找论文链接和标题
        patterns = [
            # 模式1: <dt class="ptitle">
            r'<dt[^>]*class=["\'][^"\']*ptitle[^"\']*["\'][^>]*>\s*<a[^>]*href=["\']([^"\']+)["\'][^>]*>([^<]+)</a>',
            # 模式2: bibref 链接
            r'<a[^>]*href=["\']([^"\']+/html/[^"\']+)["\'][^>]*>([^<]+)</a>',
            # 模式3: 通用论文链接
            r'<a[^>]*href=["\']([^"\']+_paper\.html)["\'][^>]*>([^<]+)</a>',
        ]

        matches = []
        for pattern in patterns:
            found = re.findall(pattern, html, re.IGNORECASE)
            if found:
                matches.extend(found)
                break  # 使用第一个匹配的模式

        seen_titles = set()
        for href, title in matches:
            title = title.strip()

            # 过滤无效标题
            if not title or len(title) < 10:
                continue

            # 去重
            title_lower = title.lower()
            if title_lower in seen_titles:
                continue
            seen_titles.add(title_lower)

            # 构建完整 URL
            if not href.startswith('http'):
                href = f"{self.BASE_URL}/{href.lstrip('/')}"

            # 构建 paper_id
            # 从 URL 提取 ID，例如 /content/cvpr2024/html/Author_Title_CVPR_2024_paper.html
            id_match = re.search(r'/([^/]+)_paper\.html$', href, re.IGNORECASE)
            paper_id = id_match.group(1) if id_match else f"{conf_name}{year}_{len(papers)}"

            # PDF URL 通常是将 .html 替换为 .pdf
            pdf_url = href.replace('/html/', '/papers/').replace('_paper.html', '_paper.pdf')

            # 发布日期（根据会议推断）
            # CVPR: 6月, ICCV: 10月, ECCV: 10月, WACV: 1月
            month_map = {"CVPR": 6, "ICCV": 10, "ECCV": 10, "WACV": 1}
            month = month_map.get(conf_name, 6)
            published_date = datetime(year, month, 1)

            papers.append(Paper(
                id=f"cvf:{paper_id}",
                title=title,
                authors=[],  # 需要从详情页获取
                abstract="",  # 需要从详情页获取
                source=PaperSource.CVF,
                source_id=paper_id,
                url=href,
                pdf_url=pdf_url,
                venue=f"{conf_name} {year}",
                categories=[f"{conf_name} {year}"],
                published_date=published_date,
            ))

            if len(papers) >= limit:
                break

        return papers

    def _get_main_page_papers(self, html: str, limit: int) -> list[Paper]:
        """从主页获取最近的论文（作为备选）"""
        papers: list[Paper] = []

        # 查找最近的会议链接
        conf_links = re.findall(
            r'<a[^>]*href=["\']/((?:CVPR|ICCV|ECCV|WACV)\d{4})["\'][^>]*>',
            html,
            re.IGNORECASE
        )

        return papers


# 导出
__all__ = ["CVFAdapter"]
