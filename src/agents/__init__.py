"""Agent base classes and implementations"""

from src.agents.base import Agent, AgentState, AgentRole, AgentConfig
from src.agents.coordinator import Coordinator, TaskPriority, WorkflowStep
from src.agents.coordinator_types import TaskComplexity
from src.agents.pdf_specialist import PDFSpecialist
from src.agents.reporter import ReporterAgent
from src.agents.publisher import PublisherAgent

# v2.0 统一Crawler
from src.agents.crawler import (
    Crawler,
    SourceAdapter,
    CrawlerConfig,
    FetchResult,
    create_default_crawler,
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
    # Coordinator
    "Coordinator",
    "TaskPriority",
    "TaskComplexity",
    "WorkflowStep",
    # v2.0 Crawler
    "Crawler",
    "SourceAdapter",
    "CrawlerConfig",
    "FetchResult",
    "create_default_crawler",
    # Analysis Agents
    # Reader/Analyst/Critic/Evaluator 已删：单篇深读改由
    # src.services.analysis 的自主 harness 负责，不再拆成四个传结构体的 agent
    "PDFSpecialist",
    # Insight & Output Agents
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
