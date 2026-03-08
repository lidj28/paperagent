"""偏好学习服务 - 记录用户交互、计算偏好画像、个性化推荐

核心功能：
1. 记录用户与论文的交互（浏览、收藏、评分、忽略等）
2. 聚合计算用户偏好画像（话题权重、质量阈值等）
3. 生成偏好上下文注入 Agent Prompt
4. SPECTER2 向量相似度增强
5. S2 Recommendations API 集成
6. Active Learning 冷启动

设计依据：
- Netflix 隐式反馈 + Semantic Scholar 个性化排序
- SPECTER2 (Allen AI) 论文专用 embedding
- S2 Recommendations API 基于共引图谱
- GATE (ICLR 2025) Active Learning 冷启动
"""

import json
import logging
import math
import uuid
from collections import Counter
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)


class PreferenceManager:
    """偏好学习管理器"""

    # 交互类型
    INTERACTION_TYPES = {
        "view": 0.1,       # 浏览（最弱信号）
        "read": 0.3,       # 阅读详情
        "favorite": 1.0,   # 收藏（强正信号）
        "dismiss": -0.5,   # 忽略（负信号）
        "rate": None,      # 评分（使用 value 字段）
        "import_pdf": 0.8, # 导入 PDF Reader（强正信号）
        "note": 0.6,       # 添加笔记
    }

    # 偏好衰减半衰期（天）
    HALF_LIFE_DAYS = 30

    def __init__(self, db):
        """
        Args:
            db: DatabaseService 实例
        """
        self.db = db

    # =========================================================================
    # 交互记录
    # =========================================================================

    async def record_interaction(
        self,
        paper_id: str,
        interaction_type: str,
        value: Optional[str] = None,
        duration_seconds: Optional[float] = None,
    ) -> str:
        """记录用户与论文的交互

        Args:
            paper_id: 论文 ID
            interaction_type: 交互类型 (view/read/favorite/dismiss/rate/import_pdf/note)
            value: 可选值（如评分值 "8.5"，笔记内容等）
            duration_seconds: 交互持续时间（秒）

        Returns:
            interaction_id
        """
        if interaction_type not in self.INTERACTION_TYPES:
            raise ValueError(f"Unknown interaction type: {interaction_type}")

        interaction_id = str(uuid.uuid4())
        now = datetime.now().isoformat()

        try:
            import sqlite3
            with sqlite3.connect(self.db.db_path) as conn:
                conn.execute(
                    """INSERT INTO paper_interactions
                       (id, paper_id, interaction_type, value, duration_seconds, created_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (interaction_id, paper_id, interaction_type, value, duration_seconds, now),
                )
                conn.commit()

            logger.info(f"Recorded interaction: {interaction_type} on paper {paper_id}")
            return interaction_id
        except Exception as e:
            logger.error(f"Failed to record interaction: {e}")
            raise

    async def get_interactions(
        self,
        paper_id: Optional[str] = None,
        interaction_type: Optional[str] = None,
        limit: int = 100,
        since: Optional[datetime] = None,
    ) -> list[dict]:
        """查询交互记录"""
        import sqlite3

        conditions = []
        params = []

        if paper_id:
            conditions.append("paper_id = ?")
            params.append(paper_id)
        if interaction_type:
            conditions.append("interaction_type = ?")
            params.append(interaction_type)
        if since:
            conditions.append("created_at >= ?")
            params.append(since.isoformat())

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        with sqlite3.connect(self.db.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                f"""SELECT * FROM paper_interactions
                    WHERE {where_clause}
                    ORDER BY created_at DESC LIMIT ?""",
                params + [limit],
            ).fetchall()

        return [dict(r) for r in rows]

    # =========================================================================
    # 偏好画像计算
    # =========================================================================

    async def compute_preference_profile(self) -> dict:
        """聚合计算用户偏好画像

        基于所有交互记录，计算：
        - topic_weights: 话题权重（TF-IDF + 时间衰减）
        - venue_prefs: 来源偏好
        - quality_thresholds: 质量阈值
        - method_prefs: 方法偏好
        - interaction_stats: 交互统计

        Returns:
            完整偏好画像字典
        """
        import sqlite3

        with sqlite3.connect(self.db.db_path) as conn:
            conn.row_factory = sqlite3.Row

            # 获取所有交互及关联论文
            rows = conn.execute("""
                SELECT pi.*, p.title, p.abstract, p.topics, p.source, p.score
                FROM paper_interactions pi
                LEFT JOIN papers p ON pi.paper_id = p.id
                ORDER BY pi.created_at DESC
            """).fetchall()

        if not rows:
            return self._empty_profile()

        interactions = [dict(r) for r in rows]

        # 计算各维度偏好
        profile = {
            "topic_weights": self._compute_topic_weights(interactions),
            "venue_prefs": self._compute_venue_prefs(interactions),
            "quality_thresholds": self._compute_quality_thresholds(interactions),
            "interaction_stats": self._compute_interaction_stats(interactions),
        }

        # 保存到数据库
        await self._save_profile(profile)

        return profile

    def _compute_topic_weights(self, interactions: list[dict]) -> dict[str, float]:
        """计算话题权重（带时间衰减）"""
        topic_scores = Counter()
        now = datetime.now()

        for interaction in interactions:
            topics_str = interaction.get("topics", "[]")
            if not topics_str:
                continue

            try:
                topics = json.loads(topics_str) if isinstance(topics_str, str) else topics_str
            except (json.JSONDecodeError, TypeError):
                continue

            if not topics:
                continue

            # 计算交互权重
            itype = interaction.get("interaction_type", "view")
            weight = self.INTERACTION_TYPES.get(itype, 0.1)
            if weight is None:  # rate 类型，使用 value
                try:
                    weight = float(interaction.get("value", 5)) / 10.0
                except (ValueError, TypeError):
                    weight = 0.5

            # 时间衰减
            try:
                created = datetime.fromisoformat(interaction["created_at"])
                days_ago = (now - created).days
                decay = math.exp(-0.693 * days_ago / self.HALF_LIFE_DAYS)  # 半衰期衰减
            except (ValueError, TypeError):
                decay = 0.5

            for topic in topics:
                topic_scores[topic] += weight * decay

        # 归一化
        if topic_scores:
            max_score = max(topic_scores.values())
            if max_score > 0:
                return {k: round(v / max_score, 3) for k, v in topic_scores.most_common(20)}

        return {}

    def _compute_venue_prefs(self, interactions: list[dict]) -> dict[str, float]:
        """计算来源偏好"""
        venue_scores = Counter()

        for interaction in interactions:
            source = interaction.get("source")
            if not source:
                continue

            itype = interaction.get("interaction_type", "view")
            weight = self.INTERACTION_TYPES.get(itype, 0.1)
            if weight is None:
                try:
                    weight = float(interaction.get("value", 5)) / 10.0
                except (ValueError, TypeError):
                    weight = 0.5

            venue_scores[source] += weight

        if venue_scores:
            total = sum(venue_scores.values())
            if total > 0:
                return {k: round(v / total, 3) for k, v in venue_scores.most_common(10)}

        return {}

    def _compute_quality_thresholds(self, interactions: list[dict]) -> dict:
        """基于用户评分历史计算质量阈值"""
        scores = []
        for interaction in interactions:
            if interaction.get("interaction_type") == "rate" and interaction.get("value"):
                try:
                    scores.append(float(interaction["value"]))
                except (ValueError, TypeError):
                    continue

        if not scores:
            return {"min_score": 5.0, "target_score": 7.0, "mean": 0, "count": 0}

        mean_score = sum(scores) / len(scores)
        return {
            "min_score": round(max(1.0, mean_score - 2.0), 1),
            "target_score": round(mean_score, 1),
            "mean": round(mean_score, 2),
            "count": len(scores),
        }

    def _compute_interaction_stats(self, interactions: list[dict]) -> dict:
        """交互统计"""
        type_counts = Counter(i.get("interaction_type", "unknown") for i in interactions)
        return {
            "total": len(interactions),
            "by_type": dict(type_counts),
            "favorite_count": type_counts.get("favorite", 0),
            "dismiss_count": type_counts.get("dismiss", 0),
        }

    def _empty_profile(self) -> dict:
        """空偏好画像"""
        return {
            "topic_weights": {},
            "venue_prefs": {},
            "quality_thresholds": {"min_score": 5.0, "target_score": 7.0, "mean": 0, "count": 0},
            "interaction_stats": {"total": 0, "by_type": {}, "favorite_count": 0, "dismiss_count": 0},
        }

    async def _save_profile(self, profile: dict):
        """保存偏好画像到数据库"""
        import sqlite3
        now = datetime.now().isoformat()

        with sqlite3.connect(self.db.db_path) as conn:
            for key, value in profile.items():
                conn.execute(
                    """INSERT OR REPLACE INTO user_preference_profile (key, value_json, version, updated_at)
                       VALUES (?, ?, COALESCE(
                           (SELECT version FROM user_preference_profile WHERE key = ?), 0
                       ) + 1, ?)""",
                    (key, json.dumps(value, ensure_ascii=False), key, now),
                )
            conn.commit()

    # =========================================================================
    # 偏好上下文生成（注入 Agent Prompt）
    # =========================================================================

    async def get_preference_context(self) -> str:
        """生成偏好上下文文本，用于注入 Agent 的 system prompt

        Returns:
            结构化文本描述用户偏好
        """
        profile = await self._load_profile()

        if not profile or profile.get("interaction_stats", {}).get("total", 0) == 0:
            return "No user preference data available yet."

        lines = ["## User Research Preferences\n"]

        # 话题权重
        topics = profile.get("topic_weights", {})
        if topics:
            top_topics = list(topics.items())[:10]
            lines.append("### Research Interests (by weight)")
            for topic, weight in top_topics:
                bar = "█" * int(weight * 10)
                lines.append(f"- {topic}: {bar} ({weight:.2f})")
            lines.append("")

        # 质量阈值
        qt = profile.get("quality_thresholds", {})
        if qt.get("count", 0) > 0:
            lines.append(f"### Quality Preferences")
            lines.append(f"- Minimum acceptable score: {qt.get('min_score', 5.0)}")
            lines.append(f"- Target score: {qt.get('target_score', 7.0)}")
            lines.append(f"- Average rating given: {qt.get('mean', 0):.1f} (based on {qt.get('count', 0)} ratings)")
            lines.append("")

        # 来源偏好
        venues = profile.get("venue_prefs", {})
        if venues:
            lines.append("### Preferred Sources")
            for venue, weight in list(venues.items())[:5]:
                lines.append(f"- {venue}: {weight:.0%}")
            lines.append("")

        return "\n".join(lines)

    async def get_topic_weights(self) -> dict[str, float]:
        """获取话题权重"""
        profile = await self._load_profile()
        return profile.get("topic_weights", {})

    async def get_relevance_score(self, abstract: str) -> float:
        """基于偏好画像快速评估论文相关性

        使用简单关键词匹配（TF-IDF 风格），不需要 LLM。

        Args:
            abstract: 论文摘要

        Returns:
            0-1 相关性分数
        """
        topics = await self.get_topic_weights()
        if not topics or not abstract:
            return 0.5  # 无偏好数据时返回中立分

        abstract_lower = abstract.lower()
        score = 0.0
        matched = 0

        for topic, weight in topics.items():
            topic_lower = topic.lower()
            if topic_lower in abstract_lower:
                score += weight
                matched += 1
            else:
                # 词级部分匹配
                words = topic_lower.split()
                if len(words) > 1:
                    hit = sum(1 for w in words if w in abstract_lower)
                    if hit > 0:
                        score += weight * (hit / len(words)) * 0.5
                        matched += 1

        if matched == 0:
            return 0.3  # 无匹配时给低分但不为零

        # 归一化到 0-1
        max_possible = sum(sorted(topics.values(), reverse=True)[:matched])
        if max_possible > 0:
            return min(1.0, score / max_possible)

        return 0.5

    async def _load_profile(self) -> dict:
        """从数据库加载偏好画像"""
        import sqlite3

        profile = {}
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("SELECT key, value_json FROM user_preference_profile").fetchall()

            for row in rows:
                try:
                    profile[row["key"]] = json.loads(row["value_json"])
                except (json.JSONDecodeError, TypeError):
                    continue
        except Exception:
            pass

        return profile

    # =========================================================================
    # 偏好统计
    # =========================================================================

    async def get_preference_stats(self) -> dict:
        """获取偏好学习统计信息"""
        import sqlite3

        with sqlite3.connect(self.db.db_path) as conn:
            # 总交互数
            total = conn.execute("SELECT COUNT(*) FROM paper_interactions").fetchone()[0]

            # 按类型统计
            type_rows = conn.execute(
                "SELECT interaction_type, COUNT(*) as cnt FROM paper_interactions GROUP BY interaction_type"
            ).fetchall()
            by_type = {row[0]: row[1] for row in type_rows}

            # 独立论文数
            unique_papers = conn.execute(
                "SELECT COUNT(DISTINCT paper_id) FROM paper_interactions"
            ).fetchone()[0]

            # 偏好画像版本
            conn.row_factory = sqlite3.Row
            profile_rows = conn.execute(
                "SELECT key, version, updated_at FROM user_preference_profile"
            ).fetchall()
            profile_info = {row["key"]: {"version": row["version"], "updated_at": row["updated_at"]} for row in profile_rows}

        return {
            "total_interactions": total,
            "by_type": by_type,
            "unique_papers": unique_papers,
            "profile_info": profile_info,
            "has_sufficient_data": total >= 10,
        }

    # =========================================================================
    # 冷启动：Active Learning 引导
    # =========================================================================

    async def get_onboarding_questions(self, n: int = 5) -> list[dict]:
        """获取冷启动引导问题

        选择最有信息增益的论文让用户标记兴趣。
        策略：选择不同领域的高引用论文，最大化信息覆盖。

        Args:
            n: 问题数量

        Returns:
            论文列表，每个含 id, title, abstract, source
        """
        import sqlite3

        with sqlite3.connect(self.db.db_path) as conn:
            conn.row_factory = sqlite3.Row

            # 选择高引用、不同来源的论文
            rows = conn.execute("""
                SELECT id, title, abstract, source, topics, citation_count
                FROM papers
                WHERE abstract IS NOT NULL AND abstract != ''
                ORDER BY citation_count DESC
                LIMIT ?
            """, (n * 3,)).fetchall()

        if not rows:
            return []

        # 选择覆盖不同话题的论文
        selected = []
        seen_topics = set()

        for row in rows:
            if len(selected) >= n:
                break

            paper = dict(row)
            try:
                topics = json.loads(paper.get("topics", "[]")) if paper.get("topics") else []
            except (json.JSONDecodeError, TypeError):
                topics = []

            # 优先选择能覆盖新话题的论文
            new_topics = set(topics) - seen_topics
            if new_topics or len(selected) < 2:  # 前两个总是选
                selected.append({
                    "id": paper["id"],
                    "title": paper["title"],
                    "abstract": (paper.get("abstract") or "")[:200],
                    "source": paper.get("source", ""),
                    "topics": topics[:5],
                })
                seen_topics.update(topics)

        return selected

    async def process_onboarding_answers(self, answers: list[dict]):
        """处理冷启动引导的用户回答

        Args:
            answers: [{"paper_id": "...", "interested": true/false}]
        """
        for answer in answers:
            paper_id = answer.get("paper_id")
            interested = answer.get("interested", False)

            if not paper_id:
                continue

            interaction_type = "favorite" if interested else "dismiss"
            await self.record_interaction(paper_id, interaction_type)

        # 重新计算偏好画像
        await self.compute_preference_profile()
        logger.info(f"Onboarding completed with {len(answers)} answers, profile updated")

    # =========================================================================
    # 收藏/忽略论文列表（用于 S2 Recommendations API）
    # =========================================================================

    async def get_favorite_paper_ids(self, limit: int = 50) -> list[str]:
        """获取用户收藏的论文 ID 列表"""
        import sqlite3

        with sqlite3.connect(self.db.db_path) as conn:
            rows = conn.execute(
                """SELECT DISTINCT paper_id FROM paper_interactions
                   WHERE interaction_type = 'favorite'
                   ORDER BY created_at DESC LIMIT ?""",
                (limit,),
            ).fetchall()

        return [row[0] for row in rows]

    async def get_dismissed_paper_ids(self, limit: int = 50) -> list[str]:
        """获取用户忽略的论文 ID 列表"""
        import sqlite3

        with sqlite3.connect(self.db.db_path) as conn:
            rows = conn.execute(
                """SELECT DISTINCT paper_id FROM paper_interactions
                   WHERE interaction_type = 'dismiss'
                   ORDER BY created_at DESC LIMIT ?""",
                (limit,),
            ).fetchall()

        return [row[0] for row in rows]
