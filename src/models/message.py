"""Agent message models for communication"""
from datetime import datetime
from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field
import uuid


class MessageType(str, Enum):
    """Message types for agent communication"""
    # Task management
    TASK_ASSIGN = "task_assign"       # 分配任务
    TASK_RESULT = "task_result"       # 任务结果
    TASK_PROGRESS = "task_progress"   # 进度更新

    # Discussion mode
    QUESTION = "question"             # 提问
    ANSWER = "answer"                 # 回答
    OPINION = "opinion"               # 发表观点
    CHALLENGE = "challenge"           # 质疑
    AGREEMENT = "agreement"           # 同意
    SUMMARY = "summary"               # 总结讨论

    # Quality control
    REVIEW_REQUEST = "review_request"   # 请求审核
    REVIEW_RESULT = "review_result"     # 审核结果
    VALIDATION_ERROR = "validation_error"  # 验证错误

    # System
    BROADCAST = "broadcast"           # 广播通知
    ERROR = "error"                   # 错误
    HEARTBEAT = "heartbeat"           # 心跳


class MessagePriority(int, Enum):
    """Message priority levels"""
    LOW = 0
    NORMAL = 1
    HIGH = 2
    URGENT = 3


class AgentMessage(BaseModel):
    """Message for agent communication"""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    from_agent: str
    to_agent: str | list[str]         # 可以是单个或多个接收者
    message_type: MessageType
    content: dict[str, Any] = Field(default_factory=dict)

    # Context
    context: dict[str, Any] = Field(default_factory=dict)
    task_id: Optional[str] = None     # 关联的任务ID
    reply_to: Optional[str] = None    # 回复哪条消息

    # Metadata
    priority: MessagePriority = MessagePriority.NORMAL
    timestamp: datetime = Field(default_factory=datetime.now)

    # Quality tracking
    confidence: Optional[float] = None
    requires_review: bool = False


class TaskStatus(str, Enum):
    """Task execution status"""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    WAITING = "waiting"           # 等待其他Agent
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Task(BaseModel):
    """Task definition for agents"""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    description: str = ""

    # Assignment
    assigned_to: str              # Agent ID
    assigned_by: str              # Coordinator or other agent
    assigned_at: datetime = Field(default_factory=datetime.now)

    # Status
    status: TaskStatus = TaskStatus.PENDING
    progress: float = 0.0         # 0-100

    # Input/Output
    input_data: dict[str, Any] = Field(default_factory=dict)
    output_data: Optional[dict[str, Any]] = None

    # Dependencies
    depends_on: list[str] = Field(default_factory=list)  # Task IDs

    # Timing
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    timeout: int = 300            # seconds

    # Quality
    requires_review: bool = False
    reviewed: bool = False
