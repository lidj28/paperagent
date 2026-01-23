"""Agent Memory System - 记忆机制

⚠️ DEPRECATED: 此模块已废弃，请使用 memory_v2.py
Phase 2 重构：统一使用 MemorySystemV2

迁移指南:
    # 旧代码
    from src.services.memory import MemorySystem, get_memory_system

    # 新代码（推荐）
    from src.services.memory_v2 import MemorySystem, get_memory_system
    # 或使用 v2 显式名称
    from src.services.memory_v2 import MemorySystemV2, get_memory_system_v2

让Agent具备记忆能力：
1. 短期记忆 - 当前会话上下文
2. 工作记忆 - 当前任务状态
3. 长期记忆 - 持久化的经验和知识
4. 情景记忆 - 特定事件和交互记录
"""
import warnings

warnings.warn(
    "src.services.memory 已废弃，请使用 src.services.memory_v2",
    DeprecationWarning,
    stacklevel=2,
)

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from collections import deque
from pydantic import BaseModel, Field

from src.config import get_settings


class MemoryItem(BaseModel):
    """单条记忆"""
    id: str
    type: str  # observation, action, result, feedback, insight
    content: dict[str, Any]
    importance: float = 0.5  # 0-1, 重要性评分
    timestamp: datetime = Field(default_factory=datetime.now)

    # 关联
    related_items: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)

    # 访问统计
    access_count: int = 0
    last_accessed: Optional[datetime] = None


class AnalysisPattern(BaseModel):
    """分析模式 - 从经验中学到的模式"""
    id: str
    name: str
    description: str

    # 模式内容
    trigger_conditions: list[str] = Field(default_factory=list)  # 触发条件
    recommended_actions: list[str] = Field(default_factory=list)  # 推荐动作
    common_pitfalls: list[str] = Field(default_factory=list)  # 常见陷阱

    # 效果统计
    success_count: int = 0
    failure_count: int = 0
    confidence: float = 0.5

    # 元数据
    learned_from: list[str] = Field(default_factory=list)  # 学习来源
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class AgentExperience(BaseModel):
    """Agent经验记录"""
    agent_id: str
    agent_role: str

    # 经验统计
    total_tasks: int = 0
    successful_tasks: int = 0
    failed_tasks: int = 0

    # 擅长领域
    expertise_areas: dict[str, float] = Field(default_factory=dict)  # area -> proficiency

    # 学到的模式
    patterns: list[str] = Field(default_factory=list)  # pattern IDs

    # 常见错误
    common_mistakes: list[dict] = Field(default_factory=list)

    # 最佳实践
    best_practices: list[str] = Field(default_factory=list)


class MemorySystem:
    """
    Agent记忆系统

    功能：
    1. 管理短期/长期记忆
    2. 记录和检索经验
    3. 学习分析模式
    4. 提供上下文支持
    """

    def __init__(self, agent_id: str, storage_path: Optional[Path] = None):
        self.agent_id = agent_id
        self.settings = get_settings()
        self.storage_path = storage_path or self.settings.data_dir / "memory" / agent_id
        self.storage_path.mkdir(parents=True, exist_ok=True)

        # 短期记忆 (内存，有限容量)
        self.short_term: deque[MemoryItem] = deque(maxlen=100)

        # 工作记忆 (当前任务相关)
        self.working: dict[str, Any] = {}

        # 长期记忆 (持久化)
        self._long_term: dict[str, MemoryItem] = {}

        # 分析模式库
        self._patterns: dict[str, AnalysisPattern] = {}

        # Agent经验
        self._experience: AgentExperience = AgentExperience(
            agent_id=agent_id, agent_role=""
        )

        self._load()

    def _load(self):
        """加载持久化记忆"""
        # 加载长期记忆
        memory_file = self.storage_path / "long_term.json"
        if memory_file.exists():
            data = json.loads(memory_file.read_text(encoding="utf-8"))
            for item_id, item_data in data.items():
                self._long_term[item_id] = MemoryItem(**item_data)

        # 加载分析模式
        patterns_file = self.storage_path / "patterns.json"
        if patterns_file.exists():
            data = json.loads(patterns_file.read_text(encoding="utf-8"))
            for pattern_id, pattern_data in data.items():
                self._patterns[pattern_id] = AnalysisPattern(**pattern_data)

        # 加载经验
        exp_file = self.storage_path / "experience.json"
        if exp_file.exists():
            data = json.loads(exp_file.read_text(encoding="utf-8"))
            self._experience = AgentExperience(**data)

    def _save(self):
        """持久化记忆"""
        # 保存长期记忆
        memory_data = {mid: m.model_dump(mode="json") for mid, m in self._long_term.items()}
        (self.storage_path / "long_term.json").write_text(
            json.dumps(memory_data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        # 保存分析模式
        patterns_data = {pid: p.model_dump(mode="json") for pid, p in self._patterns.items()}
        (self.storage_path / "patterns.json").write_text(
            json.dumps(patterns_data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        # 保存经验
        (self.storage_path / "experience.json").write_text(
            json.dumps(self._experience.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

    # ===== 短期记忆操作 =====

    def remember(
        self,
        type: str,
        content: dict[str, Any],
        importance: float = 0.5,
        tags: list[str] | None = None,
    ) -> str:
        """添加记忆"""
        import uuid
        item_id = str(uuid.uuid4())[:8]

        item = MemoryItem(
            id=item_id,
            type=type,
            content=content,
            importance=importance,
            tags=tags or [],
        )

        # 添加到短期记忆
        self.short_term.append(item)

        # 重要的记忆直接存入长期记忆
        if importance >= 0.7:
            self._long_term[item_id] = item
            self._save()

        return item_id

    def recall_recent(self, limit: int = 10, type: str | None = None) -> list[MemoryItem]:
        """回忆最近的记忆"""
        items = list(self.short_term)

        if type:
            items = [i for i in items if i.type == type]

        return items[-limit:]

    def recall_by_tags(self, tags: list[str], limit: int = 10) -> list[MemoryItem]:
        """按标签回忆"""
        all_items = list(self.short_term) + list(self._long_term.values())

        matched = []
        for item in all_items:
            if any(tag in item.tags for tag in tags):
                matched.append(item)

        matched.sort(key=lambda x: x.importance, reverse=True)
        return matched[:limit]

    # ===== 工作记忆操作 =====

    def set_working_context(self, key: str, value: Any):
        """设置工作上下文"""
        self.working[key] = value

    def get_working_context(self, key: str) -> Any:
        """获取工作上下文"""
        return self.working.get(key)

    def clear_working(self):
        """清空工作记忆"""
        self.working.clear()

    # ===== 长期记忆和学习 =====

    def consolidate_memory(self, item_id: str):
        """将短期记忆固化到长期记忆"""
        for item in self.short_term:
            if item.id == item_id:
                self._long_term[item_id] = item
                self._save()
                return True
        return False

    def learn_pattern(
        self,
        name: str,
        description: str,
        trigger_conditions: list[str],
        recommended_actions: list[str],
        learned_from: list[str] | None = None,
    ) -> str:
        """学习新的分析模式"""
        import uuid
        pattern_id = str(uuid.uuid4())[:8]

        pattern = AnalysisPattern(
            id=pattern_id,
            name=name,
            description=description,
            trigger_conditions=trigger_conditions,
            recommended_actions=recommended_actions,
            learned_from=learned_from or [],
        )

        self._patterns[pattern_id] = pattern
        self._experience.patterns.append(pattern_id)
        self._save()

        return pattern_id

    def get_applicable_patterns(self, context: dict[str, Any]) -> list[AnalysisPattern]:
        """获取适用于当前上下文的模式"""
        applicable = []
        context_str = json.dumps(context, ensure_ascii=False).lower()

        for pattern in self._patterns.values():
            # 简单的关键词匹配
            match_count = sum(
                1 for cond in pattern.trigger_conditions
                if cond.lower() in context_str
            )
            if match_count > 0:
                applicable.append((match_count, pattern))

        applicable.sort(key=lambda x: (x[0], x[1].confidence), reverse=True)
        return [p for _, p in applicable]

    def update_pattern_feedback(self, pattern_id: str, success: bool):
        """更新模式的反馈"""
        pattern = self._patterns.get(pattern_id)
        if not pattern:
            return

        if success:
            pattern.success_count += 1
        else:
            pattern.failure_count += 1

        # 更新置信度
        total = pattern.success_count + pattern.failure_count
        if total > 0:
            pattern.confidence = pattern.success_count / total

        pattern.updated_at = datetime.now()
        self._save()

    # ===== 经验管理 =====

    def record_task_result(self, task_type: str, success: bool, details: dict | None = None):
        """记录任务结果，积累经验"""
        exp = self._experience
        exp.total_tasks += 1

        if success:
            exp.successful_tasks += 1
            # 增加领域熟练度
            if task_type:
                current = exp.expertise_areas.get(task_type, 0.5)
                exp.expertise_areas[task_type] = min(1.0, current + 0.02)
        else:
            exp.failed_tasks += 1
            # 记录错误
            if details:
                exp.common_mistakes.append({
                    "task_type": task_type,
                    "details": details,
                    "timestamp": datetime.now().isoformat(),
                })
                # 保留最近的50个错误
                exp.common_mistakes = exp.common_mistakes[-50:]

        self._save()

    def get_expertise_level(self, area: str) -> float:
        """获取某领域的熟练度"""
        return self._experience.expertise_areas.get(area, 0.5)

    def get_experience_summary(self) -> dict[str, Any]:
        """获取经验摘要"""
        exp = self._experience
        success_rate = (
            exp.successful_tasks / exp.total_tasks
            if exp.total_tasks > 0 else 0
        )

        return {
            "agent_id": self.agent_id,
            "total_tasks": exp.total_tasks,
            "success_rate": f"{success_rate:.1%}",
            "expertise_areas": exp.expertise_areas,
            "learned_patterns": len(self._patterns),
            "long_term_memories": len(self._long_term),
        }

    # ===== 上下文生成 =====

    def get_context_for_task(self, task_info: dict[str, Any]) -> str:
        """为任务生成上下文提示"""
        context_parts = []

        # 添加相关经验
        expertise = self.get_expertise_level(task_info.get("type", ""))
        if expertise > 0.7:
            context_parts.append(f"[经验丰富] 你在这类任务上有丰富经验 (熟练度: {expertise:.0%})")

        # 添加适用的模式
        patterns = self.get_applicable_patterns(task_info)
        if patterns:
            context_parts.append("[可用模式]")
            for p in patterns[:3]:
                context_parts.append(f"- {p.name}: {p.description}")
                if p.common_pitfalls:
                    context_parts.append(f"  注意避免: {', '.join(p.common_pitfalls[:2])}")

        # 添加最近的相关记忆
        recent = self.recall_recent(5, type="insight")
        if recent:
            context_parts.append("[近期洞察]")
            for item in recent:
                if "insight" in item.content:
                    context_parts.append(f"- {item.content['insight']}")

        return "\n".join(context_parts) if context_parts else ""


# 全局记忆系统缓存
_memory_systems: dict[str, MemorySystem] = {}


def get_memory_system(agent_id: str) -> MemorySystem:
    """获取或创建Agent的记忆系统"""
    if agent_id not in _memory_systems:
        _memory_systems[agent_id] = MemorySystem(agent_id)
    return _memory_systems[agent_id]
