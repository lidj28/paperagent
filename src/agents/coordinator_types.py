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
    """深读档位

    原本描述的是五阶段管线跑几步（Critic 要不要上、Evaluator 跳不跳）。
    新 harness 没有阶段，这四档现在只对应**轮次预算**的起点，
    换算表在 src/services/agent_profile.py 的 _COMPLEXITY_BUDGET。
    agent_profiles.complexity_level 存的就是这几个字符串。
    """
    QUICK = "quick"
    STANDARD = "standard"
    DEEP = "deep"
    RESEARCH = "research"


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
