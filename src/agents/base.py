"""Base Agent class and common types"""
import asyncio
from abc import ABC, abstractmethod
from datetime import datetime
from enum import Enum
from typing import Any, Optional, TYPE_CHECKING
from pydantic import BaseModel, Field
import uuid

from src.models.message import AgentMessage, MessageType, Task, TaskStatus

if TYPE_CHECKING:
    from src.services.memory import MemorySystem


class AgentState(str, Enum):
    """Agent operational state"""
    IDLE = "idle"               # 空闲
    WORKING = "working"         # 工作中
    WAITING = "waiting"         # 等待其他Agent
    DISCUSSING = "discussing"   # 讨论中
    ERROR = "error"             # 错误状态


class AgentRole(str, Enum):
    """Agent roles in the system"""
    # Command layer
    DIRECTOR = "director"  # Deprecated: use COORDINATOR
    COORDINATOR = "coordinator"

    # Collection layer (v2.0)
    CRAWLER = "crawler"  # 统一的数据采集角色
    PDF_PROCESSOR = "pdf_processor"

    # Collection layer (legacy - deprecated)
    SCOUT = "scout"  # Deprecated: use CRAWLER
    COLLECTOR = "collector"  # Deprecated: use CRAWLER
    ARCHIVIST = "archivist"  # Deprecated: use CRAWLER

    # Analysis layer
    READER = "reader"
    ANALYST = "analyst"
    CRITIC = "critic"              # 质量检验
    CONNECTOR = "connector"

    # Insight layer
    TREND_WATCHER = "trend_watcher"
    EVALUATOR = "evaluator"        # 质量检验
    SYNTHESIZER = "synthesizer"

    # Output layer
    WRITER = "writer"
    EDITOR = "editor"              # 质量检验
    PUBLISHER = "publisher"

    # Specialized
    PDF_SPECIALIST = "pdf_specialist"
    FIGURE_ANALYST = "figure_analyst"


class AgentMemory(BaseModel):
    """Agent memory for context retention"""
    short_term: list[dict] = Field(default_factory=list)  # 当前会话
    working: dict[str, Any] = Field(default_factory=dict)  # 当前任务状态
    max_short_term: int = 100

    def add(self, item: dict) -> None:
        self.short_term.append(item)
        if len(self.short_term) > self.max_short_term:
            self.short_term.pop(0)

    def clear_working(self) -> None:
        self.working.clear()


class AgentConfig(BaseModel):
    """Agent configuration"""
    model: str = "claude-sonnet-4-20250514"  # Default LLM model
    max_retries: int = 3
    timeout: int = 300
    temperature: float = 0.7


class Agent(ABC):
    """Base Agent class - all agents inherit from this"""

    def __init__(
        self,
        agent_id: Optional[str] = None,
        role: AgentRole = AgentRole.COORDINATOR,
        config: Optional[AgentConfig] = None,
        enable_memory: bool = True,
    ):
        self.id = agent_id or f"{role.value}_{uuid.uuid4().hex[:8]}"
        self.role = role
        self.config = config or AgentConfig()

        self.state = AgentState.IDLE
        self.memory = AgentMemory()  # 基础内存（向后兼容）
        self.current_task: Optional[Task] = None

        self._message_queue: asyncio.Queue[AgentMessage] = asyncio.Queue()
        self._coordinator: Optional["Agent"] = None

        self.created_at = datetime.now()
        self.last_active_at = datetime.now()

        # 高级记忆系统
        self._memory_system: Optional["MemorySystem"] = None
        if enable_memory:
            self._init_memory_system()

    def _init_memory_system(self) -> None:
        """初始化高级记忆系统"""
        try:
            from src.services.memory import get_memory_system
            self._memory_system = get_memory_system(self.id)
        except Exception:
            # 如果记忆系统初始化失败，继续使用基础内存
            pass

    @property
    def memory_system(self) -> Optional["MemorySystem"]:
        """获取高级记忆系统"""
        return self._memory_system

    @property
    def system_prompt(self) -> str:
        """Override this to provide agent-specific system prompt"""
        return f"You are a {self.role.value} agent in a multi-agent paper analysis system."

    @abstractmethod
    async def process_task(self, task: Task) -> dict[str, Any]:
        """Process a task and return result - must be implemented by subclasses"""
        raise NotImplementedError

    async def receive_message(self, message: AgentMessage) -> None:
        """Receive a message and add to queue"""
        await self._message_queue.put(message)
        self.last_active_at = datetime.now()

    async def send_message(
        self,
        to_agent: str | list[str],
        message_type: MessageType,
        content: dict[str, Any],
        **kwargs
    ) -> AgentMessage:
        """Send a message to another agent"""
        message = AgentMessage(
            from_agent=self.id,
            to_agent=to_agent,
            message_type=message_type,
            content=content,
            **kwargs
        )

        # Route through coordinator if available
        if self._coordinator:
            await self._coordinator.route_message(message)

        return message

    async def process_messages(self) -> None:
        """Process all pending messages"""
        while not self._message_queue.empty():
            message = await self._message_queue.get()
            await self.handle_message(message)

    async def handle_message(self, message: AgentMessage) -> None:
        """Handle incoming message - override for custom handling"""
        self.memory.add({
            "type": "message_received",
            "from": message.from_agent,
            "message_type": message.message_type.value,
            "timestamp": datetime.now().isoformat(),
        })

        # Default handling based on message type
        if message.message_type == MessageType.TASK_ASSIGN:
            task = Task(**message.content.get("task", {}))
            await self.execute_task(task)

    async def execute_task(self, task: Task) -> dict[str, Any]:
        """Execute a task with state management and memory"""
        self.state = AgentState.WORKING
        self.current_task = task
        task.status = TaskStatus.IN_PROGRESS
        task.started_at = datetime.now()

        # 设置工作上下文
        if self._memory_system:
            self._memory_system.set_working_context("current_task", task.name)
            self._memory_system.set_working_context("task_input", task.input_data)

        success = False
        try:
            result = await self.process_task(task)
            task.status = TaskStatus.COMPLETED
            task.output_data = result
            success = True

            # 记录成功经验
            if self._memory_system:
                self._memory_system.record_task_result(
                    task_type=task.name,
                    success=True,
                    details={"confidence": result.get("confidence", 0.8)}
                )
                # 记忆重要结果
                if result.get("confidence", 0) >= 0.8:
                    self._memory_system.remember(
                        type="result",
                        content={"task": task.name, "summary": str(result)[:500]},
                        importance=result.get("confidence", 0.8),
                        tags=[task.name, self.role.value],
                    )

            return result

        except Exception as e:
            task.status = TaskStatus.FAILED
            task.output_data = {"error": str(e)}
            self.state = AgentState.ERROR

            # 记录失败经验
            if self._memory_system:
                self._memory_system.record_task_result(
                    task_type=task.name,
                    success=False,
                    details={"error": str(e)}
                )

            raise

        finally:
            task.completed_at = datetime.now()
            self.current_task = None
            if self.state != AgentState.ERROR:
                self.state = AgentState.IDLE
            # 清理工作上下文
            if self._memory_system:
                self._memory_system.clear_working()

    def set_coordinator(self, coordinator: "Agent") -> None:
        """Set the coordinator for message routing"""
        self._coordinator = coordinator

    def get_status(self) -> dict[str, Any]:
        """Get agent status"""
        status = {
            "id": self.id,
            "role": self.role.value,
            "state": self.state.value,
            "current_task": self.current_task.id if self.current_task else None,
            "last_active": self.last_active_at.isoformat(),
            "queue_size": self._message_queue.qsize(),
        }

        # 添加记忆系统状态
        if self._memory_system:
            status["experience"] = self._memory_system.get_experience_summary()

        return status

    def get_memory_context(self, task_info: dict[str, Any]) -> str:
        """获取任务相关的记忆上下文"""
        if self._memory_system:
            return self._memory_system.get_context_for_task(task_info)
        return ""

    def learn_from_feedback(
        self,
        pattern_name: str,
        description: str,
        trigger_conditions: list[str],
        recommended_actions: list[str],
    ) -> Optional[str]:
        """从反馈中学习新模式"""
        if self._memory_system:
            return self._memory_system.learn_pattern(
                name=pattern_name,
                description=description,
                trigger_conditions=trigger_conditions,
                recommended_actions=recommended_actions,
                learned_from=[self.current_task.id if self.current_task else "direct"],
            )
        return None


class QualityControlMixin:
    """Mixin for agents that perform quality control"""

    async def validate_result(
        self,
        result: dict[str, Any],
        min_confidence: float = 0.7
    ) -> tuple[bool, str]:
        """Validate a result meets quality standards"""
        confidence = result.get("confidence", 0.0)

        if confidence < min_confidence:
            return False, f"Confidence {confidence} below threshold {min_confidence}"

        # Check completeness
        required_fields = result.get("_required_fields", [])
        for field in required_fields:
            if field not in result or not result[field]:
                return False, f"Missing required field: {field}"

        return True, "Validation passed"

    async def request_review(
        self,
        result: dict[str, Any],
        reviewer_role: AgentRole
    ) -> AgentMessage:
        """Request review from a quality control agent"""
        return await self.send_message(
            to_agent=reviewer_role.value,
            message_type=MessageType.REVIEW_REQUEST,
            content={"result": result},
            requires_review=True,
        )

    def mark_as_reviewed(
        self,
        result: dict[str, Any],
        reviewer_id: str,
        approved: bool,
        notes: str = ""
    ) -> dict[str, Any]:
        """Mark a result as reviewed"""
        result["_review"] = {
            "reviewed_by": reviewer_id,
            "reviewed_at": datetime.now().isoformat(),
            "approved": approved,
            "notes": notes,
        }
        return result
