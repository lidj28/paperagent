"""Agent base classes and implementations"""
import warnings

from src.agents.base import Agent, AgentState, AgentRole, AgentConfig, QualityControlMixin
from src.agents.coordinator import Coordinator, TaskPriority, WorkflowStep
from src.agents.reader import ReaderAgent
from src.agents.analyst import AnalystAgent
from src.agents.critic import CriticAgent
from src.agents.pdf_specialist import PDFSpecialist
from src.agents.reporter import ReporterAgent
from src.agents.publisher import PublisherAgent

# 核心Agent
from src.agents.evaluator import EvaluatorAgent
from src.agents.synthesizer import SynthesizerAgent

# v2.0 统一Crawler
from src.agents.crawler import (
    Crawler,
    SourceAdapter,
    CrawlerConfig,
    FetchResult,
    create_default_crawler,
    BaseCrawlerAdapter,
)

# 协作模式
from src.agents.collaboration import (
    CollaborationMode,
    CollaborationOrchestrator,
    DiscussionManager,
    ReviewManager,
    VotingManager,
    DiscussionRoom,
    ReviewSession,
    VotingSession,
    get_collaboration_orchestrator,
)


# ==================== 废弃的 Agent ====================
# DirectorAgent 和 EditorAgent 已废弃，功能已迁移到：
# - Coordinator: 报告审批、异常处理、任务优先级
# - QualityGateService (src.services.quality_gate): 质量检查

def __getattr__(name: str):
    """延迟导入废弃的Agent并发出警告"""
    if name == "DirectorAgent":
        warnings.warn(
            "DirectorAgent 已废弃，其功能已迁移到 Coordinator。"
            "请使用 Coordinator.approve_report() 和 Coordinator.handle_escalation()。",
            DeprecationWarning,
            stacklevel=2,
        )
        from src.agents.director import DirectorAgent
        return DirectorAgent

    if name == "EditorAgent":
        warnings.warn(
            "EditorAgent 已废弃，其功能已迁移到 QualityGateService。"
            "请使用 src.services.quality_gate.QualityGateService。",
            DeprecationWarning,
            stacklevel=2,
        )
        from src.agents.editor import EditorAgent
        return EditorAgent

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    # Base
    "Agent",
    "AgentState",
    "AgentRole",
    "AgentConfig",
    "QualityControlMixin",
    # Coordinator
    "Coordinator",
    "TaskPriority",
    "WorkflowStep",
    # v2.0 Crawler
    "Crawler",
    "SourceAdapter",
    "CrawlerConfig",
    "FetchResult",
    "create_default_crawler",
    "BaseCrawlerAdapter",
    # Analysis Agents
    "ReaderAgent",
    "AnalystAgent",
    "CriticAgent",
    "PDFSpecialist",
    # Insight & Output Agents
    "EvaluatorAgent",
    "SynthesizerAgent",
    "ReporterAgent",
    "PublisherAgent",
    # Collaboration
    "CollaborationMode",
    "CollaborationOrchestrator",
    "DiscussionManager",
    "ReviewManager",
    "VotingManager",
    "DiscussionRoom",
    "ReviewSession",
    "VotingSession",
    "get_collaboration_orchestrator",
    # Deprecated (仍可用但会发出警告)
    "DirectorAgent",
    "EditorAgent",
]
