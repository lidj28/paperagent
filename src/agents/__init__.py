"""Agent base classes and implementations"""

from src.agents.base import Agent, AgentState, AgentRole, AgentConfig, QualityControlMixin
from src.agents.coordinator import Coordinator, TaskPriority, WorkflowStep
from src.agents.coordinator_types import TaskComplexity, TASK_PIPELINES, COMPLEXITY_THRESHOLDS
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
    # v3.0 简化协作接口
    SimpleCollaboration,
    CollaborationTrigger,
    COLLABORATION_TRIGGERS,
    get_simple_collaboration,
)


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
    "TaskComplexity",
    "WorkflowStep",
    "TASK_PIPELINES",
    "COMPLEXITY_THRESHOLDS",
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
    # v3.0 简化协作
    "SimpleCollaboration",
    "CollaborationTrigger",
    "COLLABORATION_TRIGGERS",
    "get_simple_collaboration",
]
