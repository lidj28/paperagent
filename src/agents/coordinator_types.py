"""Coordinator Types and Constants

Phase 2 重构：从 coordinator.py 提取的类型定义和常量。
"""
from enum import Enum
from typing import Optional

from src.agents.base import AgentRole


class TaskPriority(int, Enum):
    """任务优先级"""
    CRITICAL = 1
    HIGH = 2
    NORMAL = 3
    LOW = 4


class TaskComplexity(str, Enum):
    """任务复杂度级别 (v2.0新增)

    QUICK: 仅摘要分析，跳过Critic/Evaluator
    STANDARD: 标准流程，Critic按需触发
    DEEP: 完整流程 + 强制Critic评审
    RESEARCH: 多论文 + 协作讨论
    """
    QUICK = "quick"
    STANDARD = "standard"
    DEEP = "deep"
    RESEARCH = "research"


# 不同复杂度对应的处理管道 (v2.0新增)
TASK_PIPELINES = {
    TaskComplexity.QUICK: [
        ("Reader", "quick_read"),
        ("Analyst", "analyze"),
        ("Reporter", "quick_report"),
    ],
    TaskComplexity.STANDARD: [
        ("Reader", "read_paper"),
        ("Analyst", "analyze_technical"),
        ("Evaluator", "score_paper"),
        ("Reporter", "generate_report"),
    ],
    TaskComplexity.DEEP: [
        ("Reader", "deep_read"),
        ("Analyst", "analyze_technical"),
        ("Critic", "review_analysis"),
        ("Evaluator", "score_paper"),
        ("Reporter", "generate_report"),
    ],
    TaskComplexity.RESEARCH: [
        ("Reader", "batch_read"),
        ("Analyst", "comparative_analysis"),
        ("Critic", "review_analysis"),
        ("Synthesizer", "cross_paper_synthesis"),
        ("Coordinator", "discussion_mode"),
        ("Evaluator", "final_evaluation"),
        ("Reporter", "research_report"),
    ],
}


class WorkflowStep:
    """工作流步骤"""
    def __init__(
        self,
        name: str,
        agent_role: AgentRole,
        action: str,
        depends_on: Optional[list[str]] = None,
        parallel: bool = False,
    ):
        self.name = name
        self.agent_role = agent_role
        self.action = action
        self.depends_on = depends_on or []
        self.parallel = parallel
        self.status = "pending"
        self.result: Optional[dict] = None


# 复杂度判断阈值
COMPLEXITY_THRESHOLDS = {
    "paper_length_quick": 5000,      # 字符数
    "paper_length_deep": 20000,
    "multi_paper_threshold": 3,       # 多论文研究阈值
    "importance_deep_threshold": 0.8, # 高重要性触发深度分析
}
