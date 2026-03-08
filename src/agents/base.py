"""Base Agent class and common types (v2.0)

v2.0增强:
- 支持MemorySystemV2（加速学习）
- 集成RAG语义检索
- 提示词版本切换
- 统一错误处理
"""
import asyncio
from abc import ABC, abstractmethod
from datetime import datetime
from enum import Enum
from typing import Any, Optional, TYPE_CHECKING, Literal
from pydantic import BaseModel, Field
import uuid
import logging

from src.models.message import AgentMessage, MessageType, Task, TaskStatus

if TYPE_CHECKING:
    from src.services.memory_v2 import MemorySystem, MemorySystemV2
    from src.services.rag import HybridRetriever
    from src.services.error_handling import ErrorHandler, Result

logger = logging.getLogger(__name__)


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

    # Triage layer
    TRIAGE = "triage"              # 快速筛选

    # Analysis layer
    READER = "reader"
    ANALYST = "analyst"
    CRITIC = "critic"              # 质量检验
    CONNECTOR = "connector"

    # Insight layer
    TREND_WATCHER = "trend_watcher"
    EVALUATOR = "evaluator"        # 质量检验
    SYNTHESIZER = "synthesizer"
    RECOMMENDER = "recommender"    # 推荐生成

    # Output layer
    WRITER = "writer"
    EDITOR = "editor"  # Deprecated: use QualityGateService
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
    """Agent configuration (v2.0)"""
    model: str = "claude-sonnet-4-20250514"  # Default LLM model
    max_retries: int = 3
    timeout: int = 300
    temperature: float = 0.7

    # Per-stage LLM 配置（用户可为每个分析阶段指定不同的 provider/model）
    provider_id: Optional[str] = None   # 用户为该阶段配置的 provider
    model_id: Optional[str] = None      # 用户为该阶段配置的 model
    llm_max_tokens: Optional[int] = None   # 该阶段的 max_tokens
    llm_temperature: Optional[float] = None  # 该阶段的 temperature

    # v2.0: 新增配置项
    prompt_version: Literal["v1", "v2"] = "v2"  # 提示词版本
    memory_version: Literal["v1", "v2"] = "v2"  # 记忆系统版本
    enable_rag: bool = True                     # 是否启用RAG检索
    learning_rate_multiplier: float = 1.0       # 学习速率倍数

    # 错误处理配置
    enable_error_handling: bool = True          # 是否启用统一错误处理
    retry_delay: float = 1.0                    # 重试延迟（秒）
    retry_backoff: float = 2.0                  # 指数退避系数


class Agent(ABC):
    """Base Agent class - all agents inherit from this (v2.0)

    v2.0增强:
    - 支持MemorySystemV2（5x加速学习）
    - 集成RAG语义检索
    - 提示词版本切换
    - 自动最佳实践提取
    - 统一错误处理
    """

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
        self.tasks_completed = 0  # 已完成任务计数

        # 上一次 call_with_tools 的 tool call 历史（供 Pipeline 读取后持久化）
        self._last_tool_calls: list[dict] = []

        # 高级记忆系统（支持v1和v2）
        self._memory_system: Optional["MemorySystem"] = None
        self._memory_system_v2: Optional["MemorySystemV2"] = None
        if enable_memory:
            self._init_memory_system()

        # RAG检索服务（v2.0新增）
        self._rag_service: Optional["HybridRetriever"] = None
        if self.config.enable_rag:
            self._init_rag_service()

        # 错误处理器（v2.0新增）
        self._error_handler: Optional["ErrorHandler"] = None
        if self.config.enable_error_handling:
            self._init_error_handler()

        # 错误统计（v2.0新增）
        self._error_stats = {
            "total_errors": 0,
            "recovered_errors": 0,
            "fatal_errors": 0,
        }

    def _init_memory_system(self) -> None:
        """初始化记忆系统（统一使用v2）"""
        try:
            from src.services.memory_v2 import get_memory_system_v2, get_memory_system
            self._memory_system_v2 = get_memory_system_v2(self.id)
            # v1 兼容接口（实际使用 v2 实现）
            self._memory_system = get_memory_system(self.id)
        except Exception:
            pass

    def _init_rag_service(self) -> None:
        """初始化RAG检索服务（v2.0新增）"""
        try:
            from src.services.rag import get_retriever
            self._rag_service = get_retriever()
        except Exception:
            # RAG服务不可用，继续运行
            pass

    def _init_error_handler(self) -> None:
        """初始化错误处理器（v2.0新增）"""
        try:
            from src.services.error_handling import ErrorHandler, RecoveryStrategy
            strategy = RecoveryStrategy(
                max_retries=self.config.max_retries,
                retry_delay=self.config.retry_delay,
                retry_backoff=self.config.retry_backoff,
                timeout=float(self.config.timeout),
            )
            self._error_handler = ErrorHandler(strategy)
        except Exception as e:
            logger.warning(f"Failed to initialize error handler: {e}")

    @property
    def error_handler(self) -> Optional["ErrorHandler"]:
        """获取错误处理器"""
        return self._error_handler

    @property
    def memory_system(self) -> Optional["MemorySystem"]:
        """获取高级记忆系统（v1兼容）"""
        return self._memory_system

    @property
    def memory_v2(self) -> Optional["MemorySystemV2"]:
        """获取v2记忆系统"""
        return self._memory_system_v2

    @property
    def rag(self) -> Optional["HybridRetriever"]:
        """获取RAG检索服务"""
        return self._rag_service

    def get_available_tools(self) -> list[dict]:
        """获取该Agent可用的工具（Claude API格式）

        子类可以覆盖此方法来自定义可用工具。
        """
        try:
            from src.services.tools import get_tool_executor
            executor = get_tool_executor()
            return executor.get_claude_tools_schema(self.role.value)
        except Exception:
            return []

    async def call_with_tools(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        max_tool_rounds: int = 3,
    ) -> tuple[str, list[dict]]:
        """使用工具增强的LLM调用

        Args:
            prompt: 用户提示
            system_prompt: 系统提示（默认使用self.system_prompt）
            max_tool_rounds: 最大工具调用轮数

        Returns:
            (response_text, tool_calls_history)
        """
        from src.services.llm import get_llm_service

        llm = get_llm_service()
        tools = self.get_available_tools()

        # 从 config 中取 per-stage 的 provider/model
        provider_id = self.config.provider_id if self.config else None
        model_id = self.config.model_id if self.config else None
        max_tokens = self.config.llm_max_tokens if self.config else None
        temperature = self.config.llm_temperature if self.config else None

        if not tools:
            # 没有可用工具，直接调用
            response = await llm.generate(
                prompt=prompt,
                system_prompt=system_prompt or self.system_prompt,
                provider_id=provider_id,
                model_id=model_id,
                max_tokens=max_tokens,
                temperature=temperature,
            )
            return response, []

        result, tool_calls = await llm.generate_with_tools(
            prompt=prompt,
            tools=tools,
            system_prompt=system_prompt or self.system_prompt,
            max_tool_rounds=max_tool_rounds,
            provider_id=provider_id,
            model_id=model_id,
            max_tokens=max_tokens,
        )
        # 记录 tool calls 供 Pipeline 读取
        self._last_tool_calls.extend(tool_calls)
        return result, tool_calls

    async def call_with_tools_pdf(
        self,
        prompt: str,
        pdf_path: str,
        system_prompt: Optional[str] = None,
        max_tool_rounds: int = 2,
    ) -> tuple[str, list[dict]]:
        """PDF分析 + 工具调用

        如果有可用工具，使用 generate_with_tools（支持 pdf_path 参数）；
        否则回退到纯 analyze_pdf。

        Args:
            prompt: 分析提示
            pdf_path: PDF 文件路径
            system_prompt: 系统提示
            max_tool_rounds: 最大工具调用轮数

        Returns:
            (response_text, tool_calls_history)
        """
        from pathlib import Path
        from src.services.llm import get_llm_service

        llm = get_llm_service()
        tools = self.get_available_tools()

        provider_id = self.config.provider_id if self.config else None
        model_id = self.config.model_id if self.config else None
        max_tokens = self.config.llm_max_tokens if self.config else None

        if not tools:
            # 没有可用工具，用纯 PDF 分析
            response = await llm.analyze_pdf(
                pdf_path=Path(pdf_path),
                prompt=prompt,
                system_prompt=system_prompt or self.system_prompt,
                provider_id=provider_id,
                model_id=model_id,
            )
            return response, []

        # 有工具：使用 generate_with_tools + pdf_path
        return await llm.generate_with_tools(
            prompt=prompt,
            tools=tools,
            system_prompt=system_prompt or self.system_prompt,
            max_tool_rounds=max_tool_rounds,
            provider_id=provider_id,
            model_id=model_id,
            max_tokens=max_tokens,
            pdf_path=pdf_path,
        )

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
        """Execute a task with state management, memory, and error handling (v2.0增强)"""
        self.state = AgentState.WORKING
        self.current_task = task
        task.status = TaskStatus.IN_PROGRESS
        task.started_at = datetime.now()

        # 设置工作上下文（优先使用v2）
        if self._memory_system_v2:
            self._memory_system_v2.working["current_task"] = task.name
            self._memory_system_v2.working["task_input"] = task.input_data
        elif self._memory_system:
            self._memory_system.set_working_context("current_task", task.name)
            self._memory_system.set_working_context("task_input", task.input_data)

        success = False
        quality_score = 0.0
        result: dict[str, Any] = {}

        try:
            # 使用错误处理器执行任务（如果可用）
            if self._error_handler:
                exec_result = await self._execute_with_error_handling(task)
                if exec_result.get("_error"):
                    # 错误已被处理但任务失败
                    raise Exception(exec_result["_error"])
                result = exec_result
            else:
                result = await self.process_task(task)

            task.status = TaskStatus.COMPLETED
            task.output_data = result
            success = True
            quality_score = result.get("quality_score", result.get("confidence", 0.8))

            # 记录成功经验（v2支持质量评分）
            self._record_task_success(task, quality_score, result)

            return result

        except Exception as e:
            task.status = TaskStatus.FAILED
            task.output_data = {"error": str(e)}
            self.state = AgentState.ERROR
            self._error_stats["total_errors"] += 1
            self._error_stats["fatal_errors"] += 1

            # 记录失败经验
            self._record_task_failure(task, e)

            # 记录错误到错误处理器
            if self._error_handler:
                from src.services.error_handling import ErrorCategory
                self._error_handler.create_error(
                    category=ErrorCategory.AGENT_ERROR,
                    message=str(e),
                    agent_id=self.id,
                    task_id=task.id,
                    exception=e,
                )

            raise

        finally:
            task.completed_at = datetime.now()
            self.current_task = None
            if self.state != AgentState.ERROR:
                self.state = AgentState.IDLE
            # 清理工作上下文
            if self._memory_system_v2:
                self._memory_system_v2.working.clear()
            elif self._memory_system:
                self._memory_system.clear_working()

    async def _execute_with_error_handling(self, task: Task) -> dict[str, Any]:
        """使用错误处理器执行任务（带重试）"""
        from src.services.error_handling import ErrorCategory, RecoveryAction

        retry_count = 0
        max_retries = self.config.max_retries
        delay = self.config.retry_delay
        last_error: Optional[Exception] = None

        while retry_count <= max_retries:
            try:
                result = await asyncio.wait_for(
                    self.process_task(task),
                    timeout=float(self.config.timeout)
                )
                # 任务成功完成，增加计数
                self.tasks_completed += 1
                # 如果之前有重试，记录恢复统计
                if retry_count > 0:
                    self._error_stats["recovered_errors"] += 1
                    logger.info(f"Task {task.id} recovered after {retry_count} retries")
                return result

            except asyncio.TimeoutError:
                last_error = asyncio.TimeoutError(
                    f"Task {task.id} timed out after {self.config.timeout}s"
                )
                error = self._error_handler.create_error(
                    category=ErrorCategory.TIMEOUT_ERROR,
                    message=str(last_error),
                    agent_id=self.id,
                    task_id=task.id,
                )
                action = self._error_handler.handle_error(error)

            except Exception as e:
                last_error = e
                # 分类错误
                category = self._categorize_error(e)
                error = self._error_handler.create_error(
                    category=category,
                    message=str(e),
                    agent_id=self.id,
                    task_id=task.id,
                    exception=e,
                )
                action = self._error_handler.handle_error(error)

            # 根据恢复动作决定下一步
            if action == RecoveryAction.ABORT:
                break
            elif action == RecoveryAction.SKIP:
                return {"_skipped": True, "reason": str(last_error)}
            elif action == RecoveryAction.CONTINUE:
                return {"_continued": True, "warning": str(last_error)}
            elif action == RecoveryAction.RETRY:
                retry_count += 1
                self._error_stats["total_errors"] += 1
                if retry_count <= max_retries:
                    logger.warning(
                        f"Retrying task {task.id}, attempt {retry_count}/{max_retries}"
                    )
                    await asyncio.sleep(delay)
                    delay *= self.config.retry_backoff
                continue
            else:
                # ESCALATE or FALLBACK
                break

        return {"_error": str(last_error) if last_error else "Unknown error"}

    def _categorize_error(self, e: Exception) -> "ErrorCategory":
        """分类错误类型"""
        from src.services.error_handling import ErrorCategory

        error_str = str(e).lower()

        if "timeout" in error_str:
            return ErrorCategory.TIMEOUT_ERROR
        elif "parse" in error_str or "json" in error_str:
            return ErrorCategory.PARSE_ERROR
        elif "validation" in error_str:
            return ErrorCategory.VALIDATION_ERROR
        elif "api" in error_str or "request" in error_str:
            return ErrorCategory.API_ERROR
        elif "llm" in error_str or "model" in error_str:
            return ErrorCategory.LLM_ERROR
        elif "confidence" in error_str:
            return ErrorCategory.CONFIDENCE_LOW
        elif "quality" in error_str:
            return ErrorCategory.QUALITY_ERROR
        else:
            return ErrorCategory.AGENT_ERROR

    def _record_task_success(
        self,
        task: Task,
        quality_score: float,
        result: dict[str, Any]
    ) -> None:
        """记录任务成功"""
        if self._memory_system_v2:
            self._memory_system_v2.record_task_result(
                task_type=task.name,
                success=True,
                quality_score=quality_score,
                details={"confidence": quality_score}
            )
            # 高质量结果记忆
            if quality_score >= 0.8:
                self._memory_system_v2.remember(
                    type="result",
                    content={"task": task.name, "summary": str(result)[:500]},
                    importance=quality_score,
                    tags=[task.name, self.role.value],
                    boost_days=3 if quality_score >= 0.9 else 0  # 优质结果强化
                )
        elif self._memory_system:
            self._memory_system.record_task_result(
                task_type=task.name,
                success=True,
                details={"confidence": quality_score}
            )
            if quality_score >= 0.8:
                self._memory_system.remember(
                    type="result",
                    content={"task": task.name, "summary": str(result)[:500]},
                    importance=quality_score,
                    tags=[task.name, self.role.value],
                )

    def _record_task_failure(self, task: Task, error: Exception) -> None:
        """记录任务失败"""
        if self._memory_system_v2:
            self._memory_system_v2.record_task_result(
                task_type=task.name,
                success=False,
                details={"error": str(error), "context": task.input_data}
            )
        elif self._memory_system:
            self._memory_system.record_task_result(
                task_type=task.name,
                success=False,
                details={"error": str(error)}
            )

    def get_error_stats(self) -> dict[str, Any]:
        """获取错误统计"""
        stats = self._error_stats.copy()
        if self._error_handler:
            stats["handler_stats"] = self._error_handler.get_error_stats()
        return stats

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
            "tasks_completed": self.tasks_completed,
        }

        # 添加记忆系统状态
        if self._memory_system_v2:
            status["experience"] = self._memory_system_v2.get_experience_summary()
        elif self._memory_system:
            status["experience"] = self._memory_system.get_experience_summary()

        # 添加错误统计（v2.0新增）
        status["error_stats"] = self._error_stats

        return status

    def learn_from_user_feedback(
        self,
        task_type: str,
        quality_score: float,
        feedback_type: Literal["positive", "negative", "neutral"] = "neutral",
        feedback_details: Optional[dict[str, Any]] = None,
    ) -> None:
        """从用户反馈中学习（v2.0新增）

        这是增强学习的关键入口，用户反馈会显著影响学习速度。

        Args:
            task_type: 任务类型
            quality_score: 用户给出的质量分（0-1）
            feedback_type: 反馈类型
            feedback_details: 反馈详情
        """
        if self._memory_system_v2:
            # 记录到经验系统
            self._memory_system_v2.record_task_result(
                task_type=task_type,
                success=feedback_type != "negative",
                quality_score=quality_score,
                user_feedback=feedback_type,
                details=feedback_details or {},
            )

            # 如果有具体反馈，记忆为洞察
            if feedback_details and feedback_type == "positive":
                self._memory_system_v2.remember(
                    type="insight",
                    content={
                        "task_type": task_type,
                        "insight": feedback_details.get("what_worked", ""),
                        "quality_score": quality_score,
                    },
                    importance=quality_score,
                    tags=["user_feedback", task_type, "insight"],
                    boost_days=7,  # 用户反馈强化一周
                )
            elif feedback_details and feedback_type == "negative":
                self._memory_system_v2.remember(
                    type="lesson",
                    content={
                        "task_type": task_type,
                        "lesson": feedback_details.get("what_failed", ""),
                        "improvement": feedback_details.get("suggestion", ""),
                    },
                    importance=0.9,  # 负面反馈高优先级
                    tags=["user_feedback", task_type, "lesson"],
                    boost_days=14,  # 负面反馈强化两周
                )

            logger.info(
                f"Agent {self.id} learned from user feedback: "
                f"type={feedback_type}, quality={quality_score}"
            )

        elif self._memory_system:
            # v1记忆系统的简化处理
            self._memory_system.record_task_result(
                task_type=task_type,
                success=feedback_type != "negative",
                details=feedback_details or {},
            )

    def get_memory_context(self, task_info: dict[str, Any]) -> str:
        """获取任务相关的记忆上下文（v2.0增强）"""
        # 优先使用v2记忆系统
        if self._memory_system_v2:
            return self._memory_system_v2.get_context_for_task(task_info)
        elif self._memory_system:
            return self._memory_system.get_context_for_task(task_info)
        return ""

    def get_rag_context(
        self,
        query: str,
        index_type: str = "paper",
        max_tokens: int = 2000
    ) -> str:
        """获取RAG语义检索上下文（v2.0新增）

        Args:
            query: 查询文本
            index_type: 索引类型 ("paper" 或 "memory")
            max_tokens: 最大token数

        Returns:
            格式化的上下文字符串
        """
        if self._rag_service:
            try:
                return self._rag_service.get_context(
                    query=query,
                    max_tokens=max_tokens,
                    index_type=index_type
                )
            except Exception:
                pass
        return ""

    def get_best_practices(self, task_type: str) -> list[str]:
        """获取任务类型的最佳实践（v2.0新增）"""
        if self._memory_system_v2:
            return self._memory_system_v2.get_best_practices(task_type)
        return []

    def get_expertise_level(self, area: str) -> float:
        """获取某领域的熟练度（v2.0新增）"""
        if self._memory_system_v2:
            return self._memory_system_v2.get_expertise_level(area)
        elif self._memory_system:
            return self._memory_system.get_expertise_level(area)
        return 0.5  # 默认中等水平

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
