"""增强版Agent记忆系统

核心改进：
1. 加速学习曲线（学习率提升5x）
2. 语义化模式匹配（集成RAG）
3. 自动最佳实践提取
4. 增量持久化（减少IO）
5. 记忆压缩与遗忘机制
"""

import json
import logging
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional, Literal
from collections import deque
from pydantic import BaseModel, Field
import hashlib

from src.config import get_settings


# 设置日志
logger = logging.getLogger(__name__)


# =============================================================================
# 数据模型
# =============================================================================

class MemoryItemV2(BaseModel):
    """增强版记忆项"""
    id: str
    type: Literal["observation", "action", "result", "feedback", "insight", "lesson"]
    content: dict[str, Any]
    importance: float = Field(ge=0.0, le=1.0, default=0.5)
    timestamp: datetime = Field(default_factory=datetime.now)

    # 关联和标签
    related_items: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)

    # 访问统计
    access_count: int = 0
    last_accessed: Optional[datetime] = None

    # 新增：嵌入向量ID（用于语义检索）
    embedding_id: Optional[str] = None

    # 新增：记忆衰减
    decay_rate: float = 0.01  # 每天衰减1%
    boosted_until: Optional[datetime] = None  # 强化期

    def get_effective_importance(self) -> float:
        """获取考虑衰减后的有效重要性"""
        if self.boosted_until and datetime.now() < self.boosted_until:
            return min(1.0, self.importance * 1.5)  # 强化期1.5x

        days_old = (datetime.now() - self.timestamp).days
        decay = days_old * self.decay_rate
        return max(0.1, self.importance - decay)


class AnalysisPatternV2(BaseModel):
    """增强版分析模式"""
    id: str
    name: str
    description: str

    # 模式内容
    trigger_conditions: list[str] = Field(default_factory=list)
    trigger_embedding_id: Optional[str] = None  # 用于语义匹配
    recommended_actions: list[str] = Field(default_factory=list)
    common_pitfalls: list[str] = Field(default_factory=list)

    # 效果统计
    success_count: int = 0
    failure_count: int = 0

    # 元数据
    learned_from: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)

    @property
    def confidence(self) -> float:
        """计算模式置信度"""
        total = self.success_count + self.failure_count
        if total == 0:
            return 0.5
        # Wilson score interval (简化版)
        success_rate = self.success_count / total
        # 样本量越大，越接近真实成功率
        confidence_factor = min(1.0, total / 10)
        return 0.5 + (success_rate - 0.5) * confidence_factor


class BestPractice(BaseModel):
    """最佳实践"""
    id: str
    task_type: str
    practice: str
    source_lessons: list[str] = Field(default_factory=list)
    effectiveness_score: float = 0.5
    created_at: datetime = Field(default_factory=datetime.now)


class AgentExperienceV2(BaseModel):
    """增强版Agent经验"""
    agent_id: str
    agent_role: str

    # 经验统计
    total_tasks: int = 0
    successful_tasks: int = 0
    failed_tasks: int = 0

    # 擅长领域（加速学习）
    expertise_areas: dict[str, float] = Field(default_factory=dict)

    # 学到的模式
    patterns: list[str] = Field(default_factory=list)

    # 常见错误（带上下文）
    common_mistakes: list[dict] = Field(default_factory=list)

    # 最佳实践（自动生成）
    best_practices: dict[str, BestPractice] = Field(default_factory=dict)

    # 新增：学习速度调节
    learning_momentum: float = 1.0  # 连续成功会加速学习
    last_success_streak: int = 0

    @property
    def success_rate(self) -> float:
        if self.total_tasks == 0:
            return 0.0
        return self.successful_tasks / self.total_tasks


# =============================================================================
# 学习率配置
# =============================================================================

class LearningConfig(BaseModel):
    """学习率配置"""
    # 基础学习率（相比原0.02提升5x）
    base_success_rate: float = 0.10
    base_failure_rate: float = -0.05

    # 动态调节
    momentum_bonus: float = 0.02     # 连续成功奖励
    quality_multiplier: float = 0.5  # 高质量输出加成
    user_feedback_bonus: float = 0.15  # 用户正反馈加成

    # 衰减
    inactivity_decay: float = 0.005  # 长期不用的领域衰减
    decay_threshold_days: int = 30   # 多久不用开始衰减

    # 上限
    max_expertise: float = 1.0
    min_expertise: float = 0.1


# =============================================================================
# 增强版记忆系统
# =============================================================================

class MemorySystemV2:
    """增强版Agent记忆系统

    核心改进：
    1. 加速学习曲线
    2. 语义化模式匹配
    3. 自动最佳实践提取
    4. 智能记忆管理
    """

    def __init__(
        self,
        agent_id: str,
        storage_path: Optional[Path] = None,
        learning_config: Optional[LearningConfig] = None
    ):
        self.agent_id = agent_id
        self.settings = get_settings()
        self.storage_path = storage_path or self.settings.data_dir / "memory_v2" / agent_id
        self.storage_path.mkdir(parents=True, exist_ok=True)

        self.learning_config = learning_config or LearningConfig()

        # 短期记忆（内存）
        self.short_term: deque[MemoryItemV2] = deque(maxlen=100)

        # 工作记忆
        self.working: dict[str, Any] = {}

        # 长期记忆（持久化）
        self._long_term: dict[str, MemoryItemV2] = {}

        # 分析模式库
        self._patterns: dict[str, AnalysisPatternV2] = {}

        # Agent经验
        self._experience: AgentExperienceV2 = AgentExperienceV2(
            agent_id=agent_id, agent_role=""
        )

        # 脏标记（用于增量持久化）
        self._dirty_items: set[str] = set()
        self._dirty_patterns: set[str] = set()
        self._experience_dirty: bool = False

        # RAG服务（延迟加载）
        self._rag_service = None

        self._load()

    def _get_rag_service(self):
        """延迟加载RAG服务"""
        if self._rag_service is None:
            try:
                from src.services.rag import get_retriever
                self._rag_service = get_retriever()
                logger.debug("RAG服务初始化成功")
            except ImportError as e:
                logger.warning(f"RAG服务不可用 (未安装依赖): {e}")
                self._rag_service = "unavailable"
            except Exception as e:
                logger.warning(f"RAG服务初始化失败: {e}")
                self._rag_service = "unavailable"
        return self._rag_service if self._rag_service != "unavailable" else None

    # =========================================================================
    # 记忆操作
    # =========================================================================

    def remember(
        self,
        type: str,
        content: dict[str, Any],
        importance: float = 0.5,
        tags: list[str] | None = None,
        boost_days: int = 0
    ) -> str:
        """添加记忆

        Args:
            type: 记忆类型
            content: 内容
            importance: 重要性（0-1）
            tags: 标签
            boost_days: 强化天数（在此期间重要性提升1.5x）

        Returns:
            记忆ID
        """
        import uuid
        item_id = str(uuid.uuid4())[:8]

        item = MemoryItemV2(
            id=item_id,
            type=type,
            content=content,
            importance=importance,
            tags=tags or [],
            boosted_until=datetime.now() + timedelta(days=boost_days) if boost_days > 0 else None
        )

        # 添加到短期记忆
        self.short_term.append(item)

        # 重要的记忆直接存入长期记忆
        if importance >= 0.7:
            self._long_term[item_id] = item
            self._dirty_items.add(item_id)

            # 索引到RAG
            rag = self._get_rag_service()
            if rag:
                try:
                    rag.index_memory(item_id, content)
                    item.embedding_id = item_id
                except Exception as e:
                    logger.debug(f"记忆索引失败 (RAG): {e}")
                    # 继续执行，RAG索引失败不影响记忆存储

            self._auto_save()

        return item_id

    def recall_recent(
        self,
        limit: int = 10,
        type: str | None = None,
        min_importance: float = 0.0
    ) -> list[MemoryItemV2]:
        """回忆最近的记忆"""
        items = list(self.short_term)

        if type:
            items = [i for i in items if i.type == type]

        if min_importance > 0:
            items = [i for i in items if i.get_effective_importance() >= min_importance]

        # 按有效重要性排序
        items.sort(key=lambda x: x.get_effective_importance(), reverse=True)

        return items[:limit]

    def recall_by_tags(
        self,
        tags: list[str],
        limit: int = 10,
        include_long_term: bool = True
    ) -> list[MemoryItemV2]:
        """按标签回忆"""
        all_items = list(self.short_term)
        if include_long_term:
            all_items.extend(self._long_term.values())

        matched = []
        for item in all_items:
            if any(tag in item.tags for tag in tags):
                matched.append(item)
                item.access_count += 1
                item.last_accessed = datetime.now()

        matched.sort(key=lambda x: x.get_effective_importance(), reverse=True)
        return matched[:limit]

    def recall_semantic(
        self,
        query: str,
        limit: int = 5
    ) -> list[MemoryItemV2]:
        """语义检索记忆"""
        rag = self._get_rag_service()
        if not rag:
            return []

        try:
            results = rag.retrieve(query, index_type="memory")
            memory_items = []
            for result in results[:limit]:
                if result.item_id in self._long_term:
                    item = self._long_term[result.item_id]
                    item.access_count += 1
                    item.last_accessed = datetime.now()
                    memory_items.append(item)
            return memory_items
        except Exception as e:
            logger.debug(f"语义检索记忆失败: {e}")
            return []

    # =========================================================================
    # 经验学习（加速版）
    # =========================================================================

    def record_task_result(
        self,
        task_type: str,
        success: bool,
        quality_score: float = 0.0,
        user_feedback: Optional[Literal["positive", "negative", "neutral"]] = None,
        details: dict | None = None
    ) -> None:
        """记录任务结果，积累经验（加速学习版）

        Args:
            task_type: 任务类型
            success: 是否成功
            quality_score: 输出质量分（0-1）
            user_feedback: 用户反馈
            details: 额外细节
        """
        exp = self._experience
        cfg = self.learning_config
        exp.total_tasks += 1

        if success:
            exp.successful_tasks += 1
            exp.last_success_streak += 1

            # 计算学习率
            base_rate = cfg.base_success_rate

            # 动量加成（连续成功）
            momentum_bonus = min(0.1, exp.last_success_streak * cfg.momentum_bonus)

            # 质量加成
            quality_bonus = quality_score * cfg.quality_multiplier

            # 用户反馈加成
            feedback_bonus = 0.0
            if user_feedback == "positive":
                feedback_bonus = cfg.user_feedback_bonus
            elif user_feedback == "negative":
                feedback_bonus = -cfg.user_feedback_bonus * 0.5

            # 总学习率
            total_rate = base_rate + momentum_bonus + quality_bonus + feedback_bonus
            exp.learning_momentum = min(2.0, exp.learning_momentum + 0.1)

            # 更新专业度
            current = exp.expertise_areas.get(task_type, 0.5)
            new_value = min(cfg.max_expertise, current + total_rate * exp.learning_momentum)
            exp.expertise_areas[task_type] = new_value

        else:
            exp.failed_tasks += 1
            exp.last_success_streak = 0
            exp.learning_momentum = max(0.5, exp.learning_momentum - 0.2)

            # 负向学习
            current = exp.expertise_areas.get(task_type, 0.5)
            new_value = max(cfg.min_expertise, current + cfg.base_failure_rate)
            exp.expertise_areas[task_type] = new_value

            # 提取教训
            if details:
                self._extract_lesson(task_type, details)

        self._experience_dirty = True
        self._auto_save()

    def _extract_lesson(self, task_type: str, failure_details: dict) -> None:
        """从失败中提取教训"""
        lesson = {
            "id": hashlib.md5(json.dumps(failure_details).encode()).hexdigest()[:8],
            "task_type": task_type,
            "failure_reason": failure_details.get("error", "unknown"),
            "context": failure_details.get("context", {}),
            "timestamp": datetime.now().isoformat(),
            "prevention_hint": self._generate_prevention_hint(failure_details)
        }

        exp = self._experience
        exp.common_mistakes.append(lesson)
        exp.common_mistakes = exp.common_mistakes[-50:]  # 保留最近50个

        # 记忆教训
        self.remember(
            type="lesson",
            content=lesson,
            importance=0.8,
            tags=["lesson", task_type, lesson["failure_reason"][:20]],
            boost_days=7  # 教训强化一周
        )

        # 尝试生成最佳实践
        self._maybe_generate_best_practice(task_type)

    def _generate_prevention_hint(self, details: dict) -> str:
        """生成预防提示"""
        error = details.get("error", "")

        # 常见错误模式映射
        hints = {
            "timeout": "考虑增加超时时间或优化处理逻辑",
            "parse": "检查输出格式是否符合预期",
            "confidence": "尝试获取更多上下文信息",
            "empty": "确保输入数据不为空",
        }

        for key, hint in hints.items():
            if key.lower() in error.lower():
                return hint

        return "检查输入和上下文是否完整"

    def _maybe_generate_best_practice(self, task_type: str) -> None:
        """从失败模式中自动生成最佳实践"""
        exp = self._experience
        relevant_mistakes = [
            m for m in exp.common_mistakes
            if m["task_type"] == task_type
        ]

        if len(relevant_mistakes) < 3:
            return

        # 分析共同模式
        reasons = Counter([m["failure_reason"] for m in relevant_mistakes])
        most_common_reason, count = reasons.most_common(1)[0]

        if count >= 3:
            # 生成最佳实践
            practice_id = f"{task_type}_{most_common_reason[:10]}"

            if practice_id not in exp.best_practices:
                hints = [m.get("prevention_hint", "") for m in relevant_mistakes if m.get("prevention_hint")]
                combined_hint = hints[0] if hints else f"避免 {most_common_reason}"

                practice = BestPractice(
                    id=practice_id,
                    task_type=task_type,
                    practice=f"在进行{task_type}时：{combined_hint}",
                    source_lessons=[m["id"] for m in relevant_mistakes[:3]],
                    effectiveness_score=0.5
                )
                exp.best_practices[practice_id] = practice

    def get_expertise_level(self, area: str) -> float:
        """获取某领域的熟练度"""
        return self._experience.expertise_areas.get(area, 0.5)

    def get_best_practices(self, task_type: str) -> list[str]:
        """获取某任务类型的最佳实践"""
        practices = []
        for practice in self._experience.best_practices.values():
            if practice.task_type == task_type:
                practices.append(practice.practice)
        return practices

    # =========================================================================
    # 模式学习与匹配
    # =========================================================================

    def learn_pattern(
        self,
        name: str,
        description: str,
        trigger_conditions: list[str],
        recommended_actions: list[str],
        learned_from: list[str] | None = None,
        common_pitfalls: list[str] | None = None
    ) -> str:
        """学习新的分析模式"""
        import uuid
        pattern_id = str(uuid.uuid4())[:8]

        pattern = AnalysisPatternV2(
            id=pattern_id,
            name=name,
            description=description,
            trigger_conditions=trigger_conditions,
            recommended_actions=recommended_actions,
            common_pitfalls=common_pitfalls or [],
            learned_from=learned_from or [],
        )

        # 索引到RAG用于语义匹配
        rag = self._get_rag_service()
        if rag:
            try:
                trigger_text = " ".join(trigger_conditions) + " " + description
                rag.index_memory(f"pattern_{pattern_id}", {
                    "type": "pattern",
                    "name": name,
                    "text": trigger_text
                })
                pattern.trigger_embedding_id = f"pattern_{pattern_id}"
            except Exception as e:
                logger.debug(f"模式索引到RAG失败: {e}")

        self._patterns[pattern_id] = pattern
        self._experience.patterns.append(pattern_id)
        self._dirty_patterns.add(pattern_id)
        self._auto_save()

        return pattern_id

    def get_applicable_patterns(
        self,
        context: dict[str, Any],
        use_semantic: bool = True
    ) -> list[AnalysisPatternV2]:
        """获取适用于当前上下文的模式

        支持语义匹配（如果RAG可用）
        """
        applicable = []

        # 1. 关键词匹配（原逻辑）
        context_str = json.dumps(context, ensure_ascii=False).lower()
        for pattern in self._patterns.values():
            match_count = sum(
                1 for cond in pattern.trigger_conditions
                if cond.lower() in context_str
            )
            if match_count > 0:
                applicable.append((match_count + pattern.confidence, pattern))

        # 2. 语义匹配
        if use_semantic:
            rag = self._get_rag_service()
            if rag:
                try:
                    query = context_str[:500]  # 限制查询长度
                    results = rag.retrieve(query, index_type="memory")
                    for result in results:
                        if result.item_id.startswith("pattern_"):
                            pattern_id = result.item_id.replace("pattern_", "")
                            if pattern_id in self._patterns:
                                pattern = self._patterns[pattern_id]
                                # 避免重复，语义匹配的分数较低
                                if pattern not in [p for _, p in applicable]:
                                    applicable.append((result.score, pattern))
                except Exception as e:
                    logger.debug(f"语义匹配模式失败: {e}")

        # 排序
        applicable.sort(key=lambda x: x[0], reverse=True)
        return [p for _, p in applicable[:5]]

    def update_pattern_feedback(self, pattern_id: str, success: bool) -> None:
        """更新模式的反馈"""
        pattern = self._patterns.get(pattern_id)
        if not pattern:
            return

        if success:
            pattern.success_count += 1
        else:
            pattern.failure_count += 1

        pattern.updated_at = datetime.now()
        self._dirty_patterns.add(pattern_id)
        self._auto_save()

    # =========================================================================
    # 上下文生成
    # =========================================================================

    def get_context_for_task(self, task_info: dict[str, Any]) -> str:
        """为任务生成上下文提示"""
        context_parts = []

        # 1. 经验水平
        task_type = task_info.get("type", "")
        expertise = self.get_expertise_level(task_type)
        if expertise > 0.7:
            context_parts.append(
                f"[经验丰富] 你在 {task_type} 任务上有丰富经验 (熟练度: {expertise:.0%})"
            )
        elif expertise < 0.4:
            context_parts.append(
                f"[需要谨慎] 你在 {task_type} 任务上经验较少，请仔细分析"
            )

        # 2. 适用模式
        patterns = self.get_applicable_patterns(task_info)
        if patterns:
            context_parts.append("[可用分析模式]")
            for p in patterns[:3]:
                context_parts.append(f"- {p.name} (置信度: {p.confidence:.0%})")
                if p.recommended_actions:
                    context_parts.append(f"  推荐: {p.recommended_actions[0]}")
                if p.common_pitfalls:
                    context_parts.append(f"  注意避免: {p.common_pitfalls[0]}")

        # 3. 最佳实践
        practices = self.get_best_practices(task_type)
        if practices:
            context_parts.append("[最佳实践]")
            for practice in practices[:2]:
                context_parts.append(f"- {practice}")

        # 4. 相关记忆（语义检索）
        query = task_info.get("title", "") or json.dumps(task_info)
        memories = self.recall_semantic(query, limit=3)
        if memories:
            context_parts.append("[相关经验]")
            for m in memories:
                if m.type == "insight":
                    insight = m.content.get("insight", "")[:100]
                    context_parts.append(f"- {insight}")

        # 5. 近期教训
        lessons = self.recall_by_tags(["lesson", task_type], limit=2)
        if lessons:
            context_parts.append("[近期教训]")
            for lesson in lessons:
                hint = lesson.content.get("prevention_hint", "")
                if hint:
                    context_parts.append(f"- {hint}")

        return "\n".join(context_parts) if context_parts else ""

    # =========================================================================
    # 持久化
    # =========================================================================

    def _load(self):
        """加载持久化数据"""
        # 加载长期记忆
        memory_file = self.storage_path / "long_term_v2.json"
        if memory_file.exists():
            try:
                data = json.loads(memory_file.read_text(encoding="utf-8"))
                for item_id, item_data in data.items():
                    self._long_term[item_id] = MemoryItemV2(**item_data)
                logger.debug(f"加载长期记忆成功: {len(self._long_term)} 条")
            except json.JSONDecodeError as e:
                logger.warning(f"长期记忆文件JSON解析失败: {memory_file}, 错误: {e}")
            except Exception as e:
                logger.error(f"加载长期记忆失败: {memory_file}, 错误: {e}")

        # 加载模式
        patterns_file = self.storage_path / "patterns_v2.json"
        if patterns_file.exists():
            try:
                data = json.loads(patterns_file.read_text(encoding="utf-8"))
                for pattern_id, pattern_data in data.items():
                    self._patterns[pattern_id] = AnalysisPatternV2(**pattern_data)
                logger.debug(f"加载分析模式成功: {len(self._patterns)} 个")
            except json.JSONDecodeError as e:
                logger.warning(f"分析模式文件JSON解析失败: {patterns_file}, 错误: {e}")
            except Exception as e:
                logger.error(f"加载分析模式失败: {patterns_file}, 错误: {e}")

        # 加载经验
        exp_file = self.storage_path / "experience_v2.json"
        if exp_file.exists():
            try:
                data = json.loads(exp_file.read_text(encoding="utf-8"))
                self._experience = AgentExperienceV2(**data)
                logger.debug(f"加载Agent经验成功: {self._experience.total_tasks} 个任务记录")
            except json.JSONDecodeError as e:
                logger.warning(f"经验文件JSON解析失败: {exp_file}, 错误: {e}")
            except Exception as e:
                logger.error(f"加载Agent经验失败: {exp_file}, 错误: {e}")

    def _auto_save(self):
        """自动保存（增量）"""
        # 只有在有脏数据时才保存
        if not (self._dirty_items or self._dirty_patterns or self._experience_dirty):
            return

        self._save()

    def _save(self):
        """持久化记忆"""
        # 保存长期记忆
        if self._dirty_items or not (self.storage_path / "long_term_v2.json").exists():
            memory_data = {
                mid: m.model_dump(mode="json")
                for mid, m in self._long_term.items()
            }
            (self.storage_path / "long_term_v2.json").write_text(
                json.dumps(memory_data, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
            self._dirty_items.clear()

        # 保存模式
        if self._dirty_patterns or not (self.storage_path / "patterns_v2.json").exists():
            patterns_data = {
                pid: p.model_dump(mode="json")
                for pid, p in self._patterns.items()
            }
            (self.storage_path / "patterns_v2.json").write_text(
                json.dumps(patterns_data, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
            self._dirty_patterns.clear()

        # 保存经验
        if self._experience_dirty or not (self.storage_path / "experience_v2.json").exists():
            exp_data = self._experience.model_dump(mode="json")
            (self.storage_path / "experience_v2.json").write_text(
                json.dumps(exp_data, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
            self._experience_dirty = False

    def get_experience_summary(self) -> dict[str, Any]:
        """获取经验摘要"""
        exp = self._experience
        return {
            "agent_id": self.agent_id,
            "total_tasks": exp.total_tasks,
            "success_rate": f"{exp.success_rate:.1%}",
            "learning_momentum": f"{exp.learning_momentum:.1f}x",
            "expertise_areas": exp.expertise_areas,
            "learned_patterns": len(self._patterns),
            "best_practices": len(exp.best_practices),
            "long_term_memories": len(self._long_term),
            "current_streak": exp.last_success_streak,
        }


# =============================================================================
# 全局实例管理
# =============================================================================

_memory_systems_v2: dict[str, MemorySystemV2] = {}


def get_memory_system_v2(agent_id: str) -> MemorySystemV2:
    """获取或创建Agent的增强版记忆系统"""
    if agent_id not in _memory_systems_v2:
        _memory_systems_v2[agent_id] = MemorySystemV2(agent_id)
    return _memory_systems_v2[agent_id]


# ==================== 兼容别名（Phase 2 重构） ====================
# 统一使用 v2，提供 v1 接口兼容

MemorySystem = MemorySystemV2
MemoryItem = MemoryItemV2
AnalysisPattern = AnalysisPatternV2
AgentExperience = AgentExperienceV2
get_memory_system = get_memory_system_v2

