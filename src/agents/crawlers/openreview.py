"""
OpenReview Adapter

获取顶会投稿论文（ICLR, NeurIPS, ICML 等）
API: https://api.openreview.net/
"""
from datetime import datetime
from typing import Any

from src.agents.crawlers.base_adapter import RobustAdapter
from src.models.paper import Paper, PaperSource


class OpenReviewAdapter(RobustAdapter):
    """
    OpenReview 数据源适配器

    获取顶会投稿论文：
    - ICLR (International Conference on Learning Representations)
    - NeurIPS (Neural Information Processing Systems)
    - ICML (International Conference on Machine Learning)
    """

    BASE_URL = "https://api2.openreview.net"

    @staticmethod
    def _compute_default_venues() -> dict[str, str]:
        """根据当前年份动态生成 venue 列表"""
        current_year = datetime.now().year
        venues = {}
        for year in [current_year, current_year - 1]:
            venues[f"iclr{year}"] = f"ICLR.cc/{year}/Conference"
            venues[f"neurips{year}"] = f"NeurIPS.cc/{year}/Conference"
            venues[f"icml{year}"] = f"ICML.cc/{year}/Conference"
        return venues

    def __init__(self, venues: list[str] | None = None):
        """
        Args:
            venues: 要获取的会议列表，默认获取最近的会议
        """
        super().__init__()
        self._all_venues = self._compute_default_venues()
        # 默认取最近 2 个会议
        self.venues = venues or list(self._all_venues.keys())[:2]

    @property
    def source_name(self) -> str:
        return "openreview"

    @property
    def display_name(self) -> str:
        return "OpenReview"

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        """
        获取最新顶会论文

        从配置的会议中获取最新论文。
        """
        all_papers: list[Paper] = []
        per_venue = max(1, (max_results + len(self.venues) - 1) // len(self.venues))

        for venue_key in self.venues:
            venue_id = self._all_venues.get(venue_key)
            if not venue_id:
                continue

            try:
                papers = await self._fetch_venue(venue_id, per_venue)
                all_papers.extend(papers)
            except Exception:
                continue

            if len(all_papers) >= max_results:
                break

        return all_papers[:max_results]

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        """
        搜索论文

        OpenReview API 支持全文搜索。
        """
        papers: list[Paper] = []

        try:
            params = {
                "term": query,
                "limit": min(max_results, 100),
                "type": "terms",
                "source": "forum",
            }

            data = await self._request_json(f"{self.BASE_URL}/notes/search", params)
            if data and "notes" in data:
                for note in data["notes"]:
                    paper = self._parse_note(note)
                    if paper:
                        papers.append(paper)

        except Exception:
            pass

        return papers[:max_results]

    async def _fetch_venue(self, venue_id: str, limit: int) -> list[Paper]:
        """获取特定会议的论文"""
        papers: list[Paper] = []

        try:
            params = {
                "invitation": f"{venue_id}/-/Submission",
                "limit": limit,
                "sort": "cdate:desc",
                "details": "original",
            }

            data = await self._request_json(f"{self.BASE_URL}/notes", params)
            if data and "notes" in data:
                for note in data["notes"]:
                    paper = self._parse_note(note, venue_id)
                    if paper:
                        papers.append(paper)

        except Exception:
            pass

        return papers

    def _parse_note(self, note: dict[str, Any], venue_id: str = "") -> Paper | None:
        """解析 OpenReview note 为 Paper 对象"""
        try:
            note_id = note.get("id", "")
            if not note_id or (note.get("forum") and note["forum"] != note_id):
                return None

            content = note.get("content", {})

            # 提取标题
            title = content.get("title", {})
            if isinstance(title, dict):
                title = title.get("value", "")

            if not title:
                return None

            # 提取摘要
            abstract = content.get("abstract", {})
            if isinstance(abstract, dict):
                abstract = abstract.get("value", "")

            # 提取作者
            authors = content.get("authors", {})
            if isinstance(authors, dict):
                authors = authors.get("value", [])
            if not isinstance(authors, list):
                authors = []

            # 提取关键词/分类
            keywords = content.get("keywords", {})
            if isinstance(keywords, dict):
                keywords = keywords.get("value", [])
            if not isinstance(keywords, list):
                keywords = []

            # 构建 URL
            url = f"https://openreview.net/forum?id={note_id}"

            # Indexed proceedings can link to a publisher rather than an attachment.
            raw_pdf = content.get("pdf")
            if isinstance(raw_pdf, dict):
                raw_pdf = raw_pdf.get("value")
            pdf_url = None
            if isinstance(raw_pdf, str):
                if raw_pdf.startswith("/"):
                    pdf_url = f"https://openreview.net/pdf?id={note_id}"
                elif raw_pdf.startswith(("https://", "http://")):
                    pdf_url = raw_pdf.replace("http://arxiv.org/", "https://arxiv.org/", 1)

            # 发布日期
            cdate = note.get("pdate") or note.get("cdate")
            published_date = None
            if cdate:
                try:
                    published_date = datetime.fromtimestamp(cdate / 1000)
                except (ValueError, TypeError):
                    pass

            # 解析 venue 名称（从 venue_id 提取友好名称）
            venue = content.get("venue") or ""
            if isinstance(venue, dict):
                venue = venue.get("value") or ""
            if not venue and venue_id:
                # venue_id 格式如 "ICLR.cc/2025/Conference" -> "ICLR 2025"
                parts = venue_id.split("/")
                if len(parts) >= 2:
                    conf_name = parts[0].split(".")[0]  # "ICLR.cc" -> "ICLR"
                    year = parts[1] if parts[1].isdigit() else ""
                    venue = f"{conf_name} {year}".strip()

            return Paper(
                id=f"openreview:{note_id}",
                title=title,
                authors=authors[:10],  # 限制作者数量
                abstract=abstract or "",
                source=PaperSource.OPENREVIEW,
                source_id=note_id,
                url=url,
                pdf_url=pdf_url,
                venue=venue,
                categories=keywords[:5],  # 使用关键词作为分类
                published_date=published_date,
            )

        except Exception:
            return None


# 导出
__all__ = ["OpenReviewAdapter"]
