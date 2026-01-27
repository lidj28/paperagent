"""Storage Service - 数据持久化服务（SQLite数据库版本）"""
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field

from src.config import get_settings
from src.services.database import get_database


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

    # PDF全文内容
    full_text: str = ""  # PDF提取的全文内容
    pdf_local_path: str = ""  # 本地PDF文件路径
    pdf_downloaded: bool = False  # 是否已下载PDF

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
    """数据存储服务 - 使用SQLite数据库"""

    def __init__(self):
        self.settings = get_settings()
        self.db = get_database()

    # 论文操作

    def add_paper(self, paper: StoredPaper) -> bool:
        """添加论文"""
        return self.db.add_paper(paper.model_dump())

    def add_papers_from_crawl(self, papers: list) -> int:
        """从爬取结果添加论文"""
        count = 0
        for paper in papers:
            paper_id = getattr(paper, 'id', '') or getattr(paper, 'arxiv_id', '')
            if not paper_id:
                continue

            # 检查是否已存在
            existing = self.db.get_paper(paper_id)
            if existing:
                continue  # 跳过已存在的论文

            # 获取source，处理枚举类型
            source = getattr(paper, 'source', 'unknown')
            if hasattr(source, 'value'):
                source = source.value

            paper_data = {
                'id': paper_id,
                'title': getattr(paper, 'title', ''),
                'authors': getattr(paper, 'authors', []),
                'abstract': getattr(paper, 'abstract', ''),
                'source': str(source),
                'url': getattr(paper, 'url', ''),
                'pdf_url': getattr(paper, 'pdf_url', '') or '',
                'published_date': str(getattr(paper, 'published_date', '') or ''),
                'topics': getattr(paper, 'categories', [])[:3],
                'has_code': bool(getattr(paper, 'code_url', '')),
                'code_url': getattr(paper, 'code_url', '') or '',
                'created_at': datetime.now().isoformat(),
            }

            if self.db.add_paper(paper_data):
                count += 1

        return count

    def get_paper(self, paper_id: str) -> Optional[StoredPaper]:
        """获取论文"""
        data = self.db.get_paper(paper_id)
        return StoredPaper(**data) if data else None

    def find_paper_by_title(self, title: str, threshold: float = 0.85) -> Optional[StoredPaper]:
        """根据标题查找论文（用于去重）"""
        data = self.db.find_paper_by_title(title, threshold)
        return StoredPaper(**data) if data else None

    def find_paper_by_arxiv_id(self, arxiv_id: str) -> Optional[StoredPaper]:
        """根据arXiv ID查找论文"""
        data = self.db.find_paper_by_arxiv_id(arxiv_id)
        return StoredPaper(**data) if data else None

    def find_duplicate(self, title: str, arxiv_id: str = None) -> Optional[StoredPaper]:
        """查找重复论文

        Args:
            title: 论文标题
            arxiv_id: arXiv ID（可选）

        Returns:
            如果找到重复论文，返回已存在的论文；否则返回None
        """
        # 优先使用arXiv ID查找（更精确）
        if arxiv_id:
            paper = self.find_paper_by_arxiv_id(arxiv_id)
            if paper:
                return paper

        # 回退到标题匹配
        return self.find_paper_by_title(title)

    def get_papers(self, limit: int = 50, offset: int = 0, filter_type: str = "all") -> list[StoredPaper]:
        """获取论文列表"""
        papers_data = self.db.get_papers(limit=limit, offset=offset, filter_type=filter_type)
        return [StoredPaper(**data) for data in papers_data]

    def get_unanalyzed_papers(self, limit: int = 50) -> list[StoredPaper]:
        """获取未分析的论文"""
        papers_data = self.db.get_unanalyzed_papers(limit=limit)
        return [StoredPaper(**data) for data in papers_data]

    def update_paper_analysis(self, paper_id: str, analysis: dict, score: float, recommendation: str) -> bool:
        """更新论文分析结果"""
        return self.db.update_paper_analysis(paper_id, analysis, score, recommendation)

    def update_paper_pdf(self, paper_id: str, pdf_path: str, full_text: str = "") -> bool:
        """更新论文PDF信息"""
        return self.db.update_paper_pdf(paper_id, pdf_path, full_text)

    def get_paper_count(self, filter_type: str = "all") -> int:
        """获取论文总数"""
        return self.db.get_paper_count(filter_type)

    def get_analyzed_count(self) -> int:
        """获取已分析论文数"""
        return self.db.get_paper_count("analyzed")

    def get_unanalyzed_count(self) -> int:
        """获取未分析论文数"""
        return self.db.get_paper_count("unanalyzed")

    def get_today_count(self) -> int:
        """获取今日新增论文数"""
        stats = self.db.get_stats()
        return stats.get("today_papers", 0)

    # 报告操作

    def add_report(self, report: StoredReport) -> bool:
        """添加报告"""
        return self.db.add_report(report.model_dump())

    def get_report(self, report_id: str) -> Optional[StoredReport]:
        """获取报告"""
        data = self.db.get_report(report_id)
        return StoredReport(**data) if data else None

    def delete_report(self, report_id: str) -> bool:
        """删除报告"""
        return self.db.delete_report(report_id)

    def get_reports(self, limit: int = 20) -> list[StoredReport]:
        """获取报告列表"""
        reports_data = self.db.get_reports(limit=limit)
        return [StoredReport(**data) for data in reports_data]

    def get_report_count(self) -> int:
        """获取报告总数"""
        return len(self.db.get_reports(limit=1000))

    # 统计

    def get_stats(self) -> dict:
        """获取统计数据"""
        return self.db.get_stats()

    # ==================== 精讲相关操作 ====================

    def add_lecture(self, lecture_data: dict) -> bool:
        """添加精讲报告"""
        return self.db.add_lecture(lecture_data)

    def get_lecture(self, lecture_id: str) -> Optional[dict]:
        """获取精讲报告"""
        return self.db.get_lecture(lecture_id)

    def get_lectures(self, limit: int = 20, paper_id: str = None) -> list[dict]:
        """获取精讲列表"""
        return self.db.get_lectures(limit=limit, paper_id=paper_id)

    def update_lecture(self, lecture_id: str, update_data: dict) -> bool:
        """更新精讲报告"""
        return self.db.update_lecture(lecture_id, update_data)

    def delete_lecture(self, lecture_id: str) -> bool:
        """删除精讲报告"""
        return self.db.delete_lecture(lecture_id)

    def add_qa_session(self, session_data: dict) -> bool:
        """添加问答会话"""
        return self.db.add_qa_session(session_data)

    def get_qa_session(self, session_id: str) -> Optional[dict]:
        """获取问答会话"""
        return self.db.get_qa_session(session_id)

    def update_qa_session(self, session_id: str, messages: list) -> bool:
        """更新问答会话"""
        return self.db.update_qa_session(session_id, messages)


# 全局存储服务实例
_storage: Optional[StorageService] = None


def get_storage() -> StorageService:
    """获取全局存储服务"""
    global _storage
    if _storage is None:
        _storage = StorageService()
    return _storage
