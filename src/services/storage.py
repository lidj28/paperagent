"""Storage Service - 数据持久化服务"""
import json
from datetime import datetime
from pathlib import Path
from typing import Optional
from pydantic import BaseModel, Field

from src.config import get_settings


class StoredPaper(BaseModel):
    """存储的论文数据"""
    id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    abstract: str = ""
    source: str = ""
    url: str = ""
    pdf_url: str = ""
    published_date: str = ""

    # 分析结果
    score: float = 0.0
    recommendation: str = "optional"  # must_read, recommended, optional, skip
    topics: list[str] = Field(default_factory=list)
    has_code: bool = False
    code_url: str = ""
    citation_count: int = 0

    # 分析状态
    is_analyzed: bool = False
    analysis: Optional[dict] = None
    analyzed_at: Optional[str] = None

    # 时间戳
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())


class StoredReport(BaseModel):
    """存储的报告数据"""
    id: str
    title: str
    report_type: str  # daily, weekly, topic
    content: str = ""
    paper_count: int = 0
    paper_ids: list[str] = Field(default_factory=list)
    status: str = "draft"  # draft, published
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())


class StorageService:
    """数据存储服务"""

    def __init__(self):
        self.settings = get_settings()
        # 使用项目根目录下的data文件夹
        self.data_dir = Path(__file__).parent.parent.parent / "data"
        self.papers_file = self.data_dir / "papers.json"
        self.reports_file = self.data_dir / "reports.json"
        self.stats_file = self.data_dir / "stats.json"

        self._ensure_data_dir()
        self._load_data()

    def _ensure_data_dir(self):
        """确保数据目录存在"""
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def _load_data(self):
        """加载数据"""
        self.papers: dict[str, StoredPaper] = {}
        self.reports: dict[str, StoredReport] = {}

        # 加载论文
        if self.papers_file.exists():
            try:
                with open(self.papers_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    for paper_data in data:
                        paper = StoredPaper(**paper_data)
                        self.papers[paper.id] = paper
            except Exception as e:
                print(f"Error loading papers: {e}")

        # 加载报告
        if self.reports_file.exists():
            try:
                with open(self.reports_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    for report_data in data:
                        report = StoredReport(**report_data)
                        self.reports[report.id] = report
            except Exception as e:
                print(f"Error loading reports: {e}")

    def _save_papers(self):
        """保存论文数据"""
        with open(self.papers_file, 'w', encoding='utf-8') as f:
            json.dump([p.model_dump() for p in self.papers.values()], f, ensure_ascii=False, indent=2)

    def _save_reports(self):
        """保存报告数据"""
        with open(self.reports_file, 'w', encoding='utf-8') as f:
            json.dump([r.model_dump() for r in self.reports.values()], f, ensure_ascii=False, indent=2)

    # 论文操作

    def add_paper(self, paper: StoredPaper) -> bool:
        """添加论文"""
        self.papers[paper.id] = paper
        self._save_papers()
        return True

    def add_papers_from_crawl(self, papers: list) -> int:
        """从爬取结果添加论文"""
        count = 0
        for paper in papers:
            paper_id = getattr(paper, 'id', '') or getattr(paper, 'arxiv_id', '')
            if not paper_id or paper_id in self.papers:
                continue

            # 获取source，处理枚举类型
            source = getattr(paper, 'source', 'unknown')
            if hasattr(source, 'value'):
                source = source.value

            stored = StoredPaper(
                id=paper_id,
                title=getattr(paper, 'title', ''),
                authors=getattr(paper, 'authors', []),
                abstract=getattr(paper, 'abstract', ''),
                source=str(source),
                url=getattr(paper, 'url', ''),
                pdf_url=getattr(paper, 'pdf_url', '') or '',
                published_date=str(getattr(paper, 'published_date', '') or ''),
                topics=getattr(paper, 'categories', [])[:3],
                has_code=bool(getattr(paper, 'code_url', '')),
                code_url=getattr(paper, 'code_url', '') or '',
            )
            self.papers[paper_id] = stored
            count += 1

        if count > 0:
            self._save_papers()
        return count

    def get_paper(self, paper_id: str) -> Optional[StoredPaper]:
        """获取论文"""
        return self.papers.get(paper_id)

    def get_papers(self, limit: int = 50, offset: int = 0, filter_type: str = "all") -> list[StoredPaper]:
        """获取论文列表"""
        papers = list(self.papers.values())

        # 过滤
        if filter_type == "must_read":
            papers = [p for p in papers if p.recommendation == "must_read"]
        elif filter_type == "recommended":
            papers = [p for p in papers if p.recommendation in ["must_read", "recommended"]]
        elif filter_type == "has_code":
            papers = [p for p in papers if p.has_code]
        elif filter_type == "analyzed":
            papers = [p for p in papers if p.is_analyzed]

        # 按时间排序
        papers.sort(key=lambda x: x.created_at, reverse=True)

        return papers[offset:offset + limit]

    def update_paper_analysis(self, paper_id: str, analysis: dict, score: float, recommendation: str) -> bool:
        """更新论文分析结果"""
        if paper_id not in self.papers:
            return False

        paper = self.papers[paper_id]
        paper.is_analyzed = True
        paper.analysis = analysis
        paper.score = score
        paper.recommendation = recommendation
        paper.analyzed_at = datetime.now().isoformat()

        self._save_papers()
        return True

    def get_paper_count(self) -> int:
        """获取论文总数"""
        return len(self.papers)

    def get_analyzed_count(self) -> int:
        """获取已分析论文数"""
        return sum(1 for p in self.papers.values() if p.is_analyzed)

    def get_today_count(self) -> int:
        """获取今日新增论文数"""
        today = datetime.now().date().isoformat()
        return sum(1 for p in self.papers.values() if p.created_at.startswith(today))

    # 报告操作

    def add_report(self, report: StoredReport) -> bool:
        """添加报告"""
        self.reports[report.id] = report
        self._save_reports()
        return True

    def get_report(self, report_id: str) -> Optional[StoredReport]:
        """获取报告"""
        return self.reports.get(report_id)

    def get_reports(self, limit: int = 20) -> list[StoredReport]:
        """获取报告列表"""
        reports = list(self.reports.values())
        reports.sort(key=lambda x: x.created_at, reverse=True)
        return reports[:limit]

    def get_report_count(self) -> int:
        """获取报告总数"""
        return len(self.reports)

    # 统计

    def get_stats(self) -> dict:
        """获取统计数据"""
        # 计算热门主题
        topic_count: dict[str, int] = {}
        for paper in self.papers.values():
            for topic in paper.topics:
                topic_count[topic] = topic_count.get(topic, 0) + 1

        trending_topics = sorted(topic_count.items(), key=lambda x: x[1], reverse=True)[:5]

        return {
            "total_papers": self.get_paper_count(),
            "today_papers": self.get_today_count(),
            "analyzed_papers": self.get_analyzed_count(),
            "reports_generated": self.get_report_count(),
            "trending_topics": [
                {"name": name, "count": count, "trend": "+15%"}
                for name, count in trending_topics
            ] if trending_topics else [
                {"name": "LLM", "count": 0, "trend": "-"},
                {"name": "Multimodal", "count": 0, "trend": "-"},
            ],
        }


# 全局存储服务实例
_storage: Optional[StorageService] = None


def get_storage() -> StorageService:
    """获取全局存储服务"""
    global _storage
    if _storage is None:
        _storage = StorageService()
    return _storage
