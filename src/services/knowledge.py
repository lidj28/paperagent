"""Knowledge Base - 知识库系统

让Agent越用越专业的核心：
1. 论文知识库 - 存储分析过的论文和洞察
2. 领域知识图谱 - 研究方向、关键技术、重要作者
3. 用户偏好模型 - 学习用户兴趣
4. 分析模式库 - 积累分析经验
"""
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from pydantic import BaseModel, Field

from src.config import get_settings


class PaperKnowledge(BaseModel):
    """单篇论文的知识记录"""
    paper_id: str
    title: str
    authors: list[str] = Field(default_factory=list)

    # 核心知识
    key_contributions: list[str] = Field(default_factory=list)  # 主要贡献
    methods: list[str] = Field(default_factory=list)            # 使用的方法
    datasets: list[str] = Field(default_factory=list)           # 数据集
    results_summary: str = ""                                    # 结果摘要

    # 关联
    related_papers: list[str] = Field(default_factory=list)     # 相关论文ID
    cited_by: list[str] = Field(default_factory=list)           # 被引用
    research_area: str = ""                                      # 研究领域

    # 评价
    quality_score: float = 0.0
    recommendation: str = ""  # must_read, recommended, optional, skip

    # 元数据
    analyzed_at: datetime = Field(default_factory=datetime.now)
    analysis_count: int = 1  # 被分析次数
    user_rating: Optional[float] = None  # 用户评分


class ResearchTopic(BaseModel):
    """研究主题/方向"""
    name: str
    aliases: list[str] = Field(default_factory=list)  # 别名
    description: str = ""

    # 关联
    parent_topic: Optional[str] = None
    sub_topics: list[str] = Field(default_factory=list)
    related_methods: list[str] = Field(default_factory=list)
    key_papers: list[str] = Field(default_factory=list)  # 重要论文
    key_authors: list[str] = Field(default_factory=list)  # 重要作者

    # 趋势
    paper_count: int = 0
    trend: str = "stable"  # rising, stable, declining
    last_updated: datetime = Field(default_factory=datetime.now)


class AuthorProfile(BaseModel):
    """作者档案"""
    name: str
    aliases: list[str] = Field(default_factory=list)
    affiliations: list[str] = Field(default_factory=list)

    # 研究领域
    research_areas: list[str] = Field(default_factory=list)
    expertise: list[str] = Field(default_factory=list)

    # 论文
    papers: list[str] = Field(default_factory=list)  # 论文ID列表
    paper_count: int = 0
    citation_count: int = 0

    # 影响力
    h_index: Optional[int] = None
    influence_score: float = 0.0


class UserPreference(BaseModel):
    """用户偏好模型"""
    # 兴趣领域
    interested_topics: dict[str, float] = Field(default_factory=dict)  # topic -> weight
    interested_methods: dict[str, float] = Field(default_factory=dict)
    interested_authors: dict[str, float] = Field(default_factory=dict)

    # 关键词权重
    keyword_weights: dict[str, float] = Field(default_factory=dict)

    # 阅读历史
    read_papers: list[str] = Field(default_factory=list)
    liked_papers: list[str] = Field(default_factory=list)
    disliked_papers: list[str] = Field(default_factory=list)

    # 偏好设置
    preferred_depth: str = "standard"
    preferred_sources: list[str] = Field(default_factory=list)
    daily_paper_limit: int = 20

    # 学习数据
    feedback_count: int = 0
    last_updated: datetime = Field(default_factory=datetime.now)


class KnowledgeBase:
    """
    知识库核心类

    功能：
    1. 存储和检索论文知识
    2. 维护研究主题图谱
    3. 管理作者档案
    4. 学习用户偏好
    """

    def __init__(self, storage_path: Optional[Path] = None):
        self.settings = get_settings()
        self.storage_path = storage_path or self.settings.data_dir / "knowledge"
        self.storage_path.mkdir(parents=True, exist_ok=True)

        # 内存缓存
        self._papers: dict[str, PaperKnowledge] = {}
        self._topics: dict[str, ResearchTopic] = {}
        self._authors: dict[str, AuthorProfile] = {}
        self._user_prefs: UserPreference = UserPreference()

        # 加载持久化数据
        self._load()

    def _load(self):
        """从磁盘加载知识库"""
        # 加载论文知识
        papers_file = self.storage_path / "papers.json"
        if papers_file.exists():
            data = json.loads(papers_file.read_text(encoding="utf-8"))
            for paper_id, paper_data in data.items():
                self._papers[paper_id] = PaperKnowledge(**paper_data)

        # 加载研究主题
        topics_file = self.storage_path / "topics.json"
        if topics_file.exists():
            data = json.loads(topics_file.read_text(encoding="utf-8"))
            for name, topic_data in data.items():
                self._topics[name] = ResearchTopic(**topic_data)

        # 加载用户偏好
        prefs_file = self.storage_path / "user_prefs.json"
        if prefs_file.exists():
            data = json.loads(prefs_file.read_text(encoding="utf-8"))
            self._user_prefs = UserPreference(**data)

    def _save(self):
        """持久化知识库"""
        # 保存论文知识
        papers_data = {pid: p.model_dump(mode="json") for pid, p in self._papers.items()}
        (self.storage_path / "papers.json").write_text(
            json.dumps(papers_data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        # 保存研究主题
        topics_data = {name: t.model_dump(mode="json") for name, t in self._topics.items()}
        (self.storage_path / "topics.json").write_text(
            json.dumps(topics_data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        # 保存用户偏好
        (self.storage_path / "user_prefs.json").write_text(
            json.dumps(self._user_prefs.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

    # ===== 论文知识管理 =====

    def add_paper_knowledge(self, knowledge: PaperKnowledge) -> None:
        """添加论文知识"""
        paper_id = knowledge.paper_id

        if paper_id in self._papers:
            # 更新现有记录
            existing = self._papers[paper_id]
            existing.analysis_count += 1
            # 合并新信息
            existing.key_contributions = list(set(existing.key_contributions + knowledge.key_contributions))
            existing.methods = list(set(existing.methods + knowledge.methods))
        else:
            self._papers[paper_id] = knowledge

        # 更新相关主题
        if knowledge.research_area:
            self._update_topic_stats(knowledge.research_area, paper_id)

        self._save()

    def get_paper_knowledge(self, paper_id: str) -> Optional[PaperKnowledge]:
        """获取论文知识"""
        return self._papers.get(paper_id)

    def search_similar_papers(self, paper_id: str, limit: int = 5) -> list[PaperKnowledge]:
        """搜索相似论文"""
        paper = self._papers.get(paper_id)
        if not paper:
            return []

        # 基于方法和领域的简单相似度
        similar = []
        for pid, p in self._papers.items():
            if pid == paper_id:
                continue

            score = 0
            # 方法重叠
            method_overlap = len(set(paper.methods) & set(p.methods))
            score += method_overlap * 2

            # 领域相同
            if paper.research_area == p.research_area:
                score += 3

            if score > 0:
                similar.append((score, p))

        similar.sort(key=lambda x: x[0], reverse=True)
        return [p for _, p in similar[:limit]]

    # ===== 研究主题管理 =====

    def _update_topic_stats(self, topic_name: str, paper_id: str):
        """更新主题统计"""
        if topic_name not in self._topics:
            self._topics[topic_name] = ResearchTopic(name=topic_name)

        topic = self._topics[topic_name]
        if paper_id not in topic.key_papers:
            topic.key_papers.append(paper_id)
        topic.paper_count = len(topic.key_papers)
        topic.last_updated = datetime.now()

    def get_trending_topics(self, limit: int = 10) -> list[ResearchTopic]:
        """获取热门研究主题"""
        topics = list(self._topics.values())
        topics.sort(key=lambda t: t.paper_count, reverse=True)
        return topics[:limit]

    def get_topic_papers(self, topic_name: str) -> list[PaperKnowledge]:
        """获取某主题下的论文"""
        topic = self._topics.get(topic_name)
        if not topic:
            return []

        return [self._papers[pid] for pid in topic.key_papers if pid in self._papers]

    # ===== 用户偏好学习 =====

    def record_user_feedback(
        self,
        paper_id: str,
        action: str,  # "like", "dislike", "read", "skip"
        rating: Optional[float] = None,
    ):
        """记录用户反馈，用于学习偏好"""
        prefs = self._user_prefs

        if action == "like":
            if paper_id not in prefs.liked_papers:
                prefs.liked_papers.append(paper_id)
            # 学习偏好
            self._learn_from_paper(paper_id, weight=1.0)

        elif action == "dislike":
            if paper_id not in prefs.disliked_papers:
                prefs.disliked_papers.append(paper_id)
            # 负向学习
            self._learn_from_paper(paper_id, weight=-0.5)

        elif action == "read":
            if paper_id not in prefs.read_papers:
                prefs.read_papers.append(paper_id)
            self._learn_from_paper(paper_id, weight=0.3)

        # 更新论文评分
        if rating is not None and paper_id in self._papers:
            self._papers[paper_id].user_rating = rating

        prefs.feedback_count += 1
        prefs.last_updated = datetime.now()
        self._save()

    def _learn_from_paper(self, paper_id: str, weight: float):
        """从论文中学习用户偏好"""
        paper = self._papers.get(paper_id)
        if not paper:
            return

        prefs = self._user_prefs

        # 学习研究领域偏好
        if paper.research_area:
            current = prefs.interested_topics.get(paper.research_area, 0.5)
            prefs.interested_topics[paper.research_area] = min(1.0, max(0.0, current + weight * 0.1))

        # 学习方法偏好
        for method in paper.methods:
            current = prefs.interested_methods.get(method, 0.5)
            prefs.interested_methods[method] = min(1.0, max(0.0, current + weight * 0.1))

        # 学习作者偏好
        for author in paper.authors[:3]:  # 前三作者
            current = prefs.interested_authors.get(author, 0.5)
            prefs.interested_authors[author] = min(1.0, max(0.0, current + weight * 0.05))

    def get_personalized_score(self, paper_id: str) -> float:
        """计算论文的个性化推荐分数"""
        paper = self._papers.get(paper_id)
        if not paper:
            return 0.5

        prefs = self._user_prefs
        score = 0.5  # 基础分

        # 领域匹配
        if paper.research_area in prefs.interested_topics:
            score += prefs.interested_topics[paper.research_area] * 0.3

        # 方法匹配
        for method in paper.methods:
            if method in prefs.interested_methods:
                score += prefs.interested_methods[method] * 0.1

        # 作者匹配
        for author in paper.authors:
            if author in prefs.interested_authors:
                score += prefs.interested_authors[author] * 0.1

        return min(1.0, score)

    def get_recommended_papers(self, limit: int = 10) -> list[tuple[PaperKnowledge, float]]:
        """获取个性化推荐论文"""
        scored_papers = []
        for paper_id, paper in self._papers.items():
            if paper_id in self._user_prefs.read_papers:
                continue  # 跳过已读
            score = self.get_personalized_score(paper_id)
            scored_papers.append((paper, score))

        scored_papers.sort(key=lambda x: x[1], reverse=True)
        return scored_papers[:limit]

    # ===== 统计信息 =====

    def get_stats(self) -> dict[str, Any]:
        """获取知识库统计信息"""
        return {
            "total_papers": len(self._papers),
            "total_topics": len(self._topics),
            "total_authors": len(self._authors),
            "user_feedback_count": self._user_prefs.feedback_count,
            "papers_read": len(self._user_prefs.read_papers),
            "papers_liked": len(self._user_prefs.liked_papers),
            "top_topics": [t.name for t in self.get_trending_topics(5)],
        }


# 全局知识库实例
_knowledge_base: Optional[KnowledgeBase] = None


def get_knowledge_base() -> KnowledgeBase:
    """获取知识库实例"""
    global _knowledge_base
    if _knowledge_base is None:
        _knowledge_base = KnowledgeBase()
    return _knowledge_base
