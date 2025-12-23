"""Agent base classes and implementations"""
from src.agents.base import Agent, AgentState, AgentRole, AgentConfig, QualityControlMixin
from src.agents.coordinator import Coordinator, TaskPriority, WorkflowStep
from src.agents.reader import ReaderAgent
from src.agents.analyst import AnalystAgent
from src.agents.critic import CriticAgent
from src.agents.pdf_specialist import PDFSpecialist
from src.agents.reporter import ReporterAgent
from src.agents.publisher import PublisherAgent

# 新增Agent
from src.agents.director import DirectorAgent
from src.agents.evaluator import EvaluatorAgent
from src.agents.synthesizer import SynthesizerAgent
from src.agents.editor import EditorAgent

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
    # Analysis Agents
    "ReaderAgent",
    "AnalystAgent",
    "CriticAgent",
    "PDFSpecialist",
    # Insight & Output Agents
    "EvaluatorAgent",
    "SynthesizerAgent",
    "EditorAgent",
    "ReporterAgent",
    "PublisherAgent",
    # Command Agents
    "DirectorAgent",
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
]
