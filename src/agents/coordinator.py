"""Coordinator Agent - 协调者，负责任务调度和Agent管理（v2.0）

合并了原 Director 的功能：
- 报告审批
- 任务优先级排序
- 资源分配
- 异常处理
- 质量抽检

v2.0增强：
- 任务复杂度分级（QUICK/STANDARD/DEEP/RESEARCH）
- 快速路径支持
- 自动复杂度判断
- Pipeline集成（单向数据流）

v2.1增强：
- 批量处理器集成（BatchProcessor）
- 并发控制和进度回调
- 结果缓存
"""
import asyncio
import logging
from datetime import datetime
from typing import Any, Optional, Callable, TYPE_CHECKING
from enum import Enum

from src.agents.base import Agent, AgentConfig, AgentRole, AgentState
from src.agents.collaboration import (
    CollaborationMode,
    CollaborationOrchestrator,
    get_collaboration_orchestrator,
    SimpleCollaboration,
    get_simple_collaboration,
    COLLABORATION_TRIGGERS,
)
from src.agents.coordinator_types import (
    TaskPriority,
    TaskComplexity,
    WorkflowStep,
    TASK_PIPELINES,
    COMPLEXITY_THRESHOLDS,
)
from src.models.message import AgentMessage, MessageType, Task, TaskStatus
from src.services.batch_processor import (
    BatchProcessor,
    BatchResult,
    PaperBatchProcessor,
    get_paper_processor,
)

if TYPE_CHECKING:
    from src.services.pipeline import PaperAnalysisPipeline, PipelineConfig
    from src.models.paper import Paper
    from src.models.contracts import FinalEvaluation

logger = logging.getLogger(__name__)


class Coordinator(Agent):
    """
    Coordinator Agent - 系统协调中心（v2.0）

    职责：
    1. 管理所有Agent的生命周期
    2. 分配和调度任务
    3. 路由Agent之间的消息
    4. 监控系统状态
    5. 处理错误和异常
    6. 协调Discussion/Review/Voting协作模式
    7. 智能任务分解和并行执行
    8. 报告审批（原Director功能）
    9. 任务优先级管理（原Director功能）
    10. 质量门控调度
    11. 任务复杂度自动判断（v2.0新增）
    12. 快速路径执行（v2.0新增）
    """

    def __init__(self, config: Optional[AgentConfig] = None):
        super().__init__(
            agent_id="coordinator_main",
            role=AgentRole.COORDINATOR,
            config=config,
        )
        self._agents: dict[str, Agent] = {}
        self._task_queue: asyncio.Queue[Task] = asyncio.Queue()
        self._active_tasks: dict[str, Task] = {}
        self._completed_tasks: list[Task] = []
        self._task_dependencies: dict[str, list[str]] = {}
        self._task_results: dict[str, dict] = {}

        # 协作模式管理
        self._collaboration: CollaborationOrchestrator = get_collaboration_orchestrator()

        # 工作流定义
        self._workflows: dict[str, list[WorkflowStep]] = self._define_workflows()

        # 原 Director 的状态（合并）
        self._pending_approvals: list[dict] = []
        self._decisions_made: list[dict] = []

        # 质量门控服务（延迟加载）
        self._quality_gate = None

        # v3.0: 简化协作接口
        self._simple_collaboration: SimpleCollaboration = get_simple_collaboration()

        # v2.0: Pipeline服务（延迟加载）
        self._pipeline: Optional["PaperAnalysisPipeline"] = None
        self._pipeline_config: Optional["PipelineConfig"] = None

        # v2.0: 任务复杂度统计
        self._complexity_stats: dict[str, int] = {
            "quick": 0, "standard": 0, "deep": 0, "research": 0
        }

    def determine_complexity(
        self,
        task: Task,
        paper_data: Optional[dict] = None
    ) -> TaskComplexity:
        """
        自动判断任务复杂度 (v2.0新增)

        判断依据：
        1. 用户显式指定
        2. 论文长度
        3. 论文数量
        4. 重要性评分
        5. 用户偏好设置
        """
        # 1. 用户显式指定
        explicit = task.input_data.get("complexity")
        if explicit:
            try:
                return TaskComplexity(explicit)
            except ValueError:
                pass

        # 2. 基于任务类型判断
        task_type = task.input_data.get("type", "")
        if task_type in ["quick_scan", "daily_digest_item"]:
            return TaskComplexity.QUICK
        if task_type in ["deep_analyze", "research_report"]:
            return TaskComplexity.DEEP
        if task_type in ["comparative_study", "literature_review"]:
            return TaskComplexity.RESEARCH

        # 3. 基于论文数据判断
        if paper_data:
            # 多论文 -> RESEARCH
            papers = task.input_data.get("papers", [])
            if len(papers) >= COMPLEXITY_THRESHOLDS["multi_paper_threshold"]:
                return TaskComplexity.RESEARCH

            # 论文长度判断
            content_length = len(paper_data.get("abstract", ""))
            if task.input_data.get("pdf_content"):
                content_length += len(task.input_data.get("pdf_content", ""))

            if content_length < COMPLEXITY_THRESHOLDS["paper_length_quick"]:
                return TaskComplexity.QUICK
            elif content_length > COMPLEXITY_THRESHOLDS["paper_length_deep"]:
                return TaskComplexity.DEEP

            # 重要性判断
            importance = paper_data.get("importance", 0.5)
            if importance >= COMPLEXITY_THRESHOLDS["importance_deep_threshold"]:
                return TaskComplexity.DEEP

        # 4. 默认标准模式
        return TaskComplexity.STANDARD

    def get_pipeline_for_complexity(
        self,
        complexity: TaskComplexity
    ) -> list[tuple[str, str]]:
        """获取复杂度对应的处理管道"""
        return TASK_PIPELINES.get(complexity, TASK_PIPELINES[TaskComplexity.STANDARD])

    def _get_quality_gate(self):
        """获取质量门控服务（延迟加载）"""
        if self._quality_gate is None:
            try:
                from src.services.quality_gate import get_quality_gate_service
                self._quality_gate = get_quality_gate_service()
            except ImportError:
                pass
        return self._quality_gate

    def _get_pipeline(self) -> "PaperAnalysisPipeline":
        """获取Pipeline服务（延迟加载）"""
        if self._pipeline is None:
            from src.services.pipeline import PaperAnalysisPipeline, PipelineConfig
            config = self._pipeline_config or PipelineConfig()
            self._pipeline = PaperAnalysisPipeline(config)
        return self._pipeline

    def _get_pipeline_for_complexity(
        self,
        complexity: TaskComplexity
    ) -> "PaperAnalysisPipeline":
        """获取特定复杂度的Pipeline（带缓存）

        为不同复杂度使用预配置的Pipeline实例，避免重复创建。
        使用注册的Agent实例，确保状态追踪正确。
        """
        # 使用复杂度作为缓存键
        cache_key = f"_pipeline_{complexity.value}"

        # 检查缓存（确保缓存的Pipeline有正确的Agent引用）
        cached = getattr(self, cache_key, None)
        if cached is not None:
            # 验证缓存的Pipeline是否有正确的Agent
            if cached._reader is not None or "reader_main" not in self._agents:
                return cached
            # Agent已注册但缓存的Pipeline没有，需要重建
            logger.debug(f"Rebuilding pipeline cache for {complexity.value} with registered agents")

        # 创建新实例
        from src.services.pipeline import PaperAnalysisPipeline, PipelineConfig

        if complexity == TaskComplexity.QUICK:
            config = PipelineConfig(
                enable_critic=False,
                stage_timeout=60.0,
            )
        elif complexity == TaskComplexity.DEEP:
            config = PipelineConfig(
                enable_critic=True,
                critic_threshold=1.0,  # 总是触发
                stage_timeout=180.0,
            )
        else:
            # STANDARD 和 RESEARCH 使用默认配置
            config = self._pipeline_config or PipelineConfig()

        # 从注册的Agent中获取实例（确保状态追踪正确）
        reader = self._agents.get("reader_main")
        analyst = self._agents.get("analyst_main")
        critic = self._agents.get("critic_main")
        evaluator = self._agents.get("evaluator_main")

        pipeline = PaperAnalysisPipeline(
            config=config,
            reader=reader,
            analyst=analyst,
            critic=critic,
            evaluator=evaluator,
        )

        # 缓存实例
        setattr(self, cache_key, pipeline)
        logger.debug(f"Created and cached pipeline for complexity: {complexity.value}")

        return pipeline

    def configure_pipeline(self, config: "PipelineConfig") -> None:
        """配置Pipeline参数"""
        self._pipeline_config = config
        self._pipeline = None  # 重置以使用新配置

    async def analyze_paper_with_pipeline(
        self,
        paper: "Paper",
        pdf_content: Optional[str] = None,
        pdf_path: Optional[str] = None,
        user_weights: Optional[dict[str, float]] = None,
        user_preferences: Optional[dict[str, Any]] = None,
        complexity: Optional[TaskComplexity] = None,
    ) -> dict[str, Any]:
        """使用Pipeline分析论文（v2.0新增）

        这是推荐的论文分析入口，使用Pipeline保证单向数据流。

        Args:
            paper: 待分析论文
            pdf_content: 已提取的PDF文本内容（可选）
            pdf_path: PDF文件路径（可选，优先于pdf_content）
            user_weights: 用户自定义评分权重
            user_preferences: 用户偏好设置
            complexity: 任务复杂度（可选，不指定则自动判断）

        Returns:
            分析结果，包含FinalEvaluation或错误信息
        """
        from src.services.error_handling import Result

        # 自动判断复杂度
        if complexity is None:
            dummy_task = Task(
                name="analyze_paper",
                description="Paper analysis",
                assigned_to=self.id,
                assigned_by=self.id,
                input_data={
                    "paper_id": paper.id,
                    "pdf_content": pdf_content,
                    "pdf_path": pdf_path,
                }
            )
            paper_data = {
                "abstract": paper.abstract or "",
                "importance": getattr(paper, "importance", 0.5),
            }
            complexity = self.determine_complexity(dummy_task, paper_data)

        # 更新复杂度统计
        self._complexity_stats[complexity.value] += 1
        logger.info(f"分析论文 {paper.id}，复杂度: {complexity.value}，PDF: {bool(pdf_path)}")

        # 获取对应复杂度的Pipeline（使用缓存）
        pipeline = self._get_pipeline_for_complexity(complexity)

        # 执行Pipeline
        result: Result = await pipeline.execute(
            paper=paper,
            pdf_content=pdf_content,
            pdf_path=pdf_path,
            user_weights=user_weights,
            user_preferences=user_preferences,
        )

        if result.success:
            evaluation = result.value

            # 获取中间结果用于前端显示
            intermediate_data = {}

            # 从 Pipeline 上下文获取中间结果（如果可用）
            if hasattr(pipeline, '_last_context') and pipeline._last_context:
                ctx = pipeline._last_context

                # ReadingNote 数据
                if ctx.reading_note:
                    rn = ctx.reading_note
                    # 从 main_contributions 提取摘要
                    contributions_text = ""
                    if hasattr(rn, 'main_contributions') and rn.main_contributions:
                        contributions_text = "; ".join([
                            c.claim if hasattr(c, 'claim') else str(c)
                            for c in rn.main_contributions[:3]
                        ])

                    # 从 methodology 提取方法论摘要
                    methodology_summary = ""
                    if hasattr(rn, 'methodology') and rn.methodology:
                        m = rn.methodology
                        methodology_summary = getattr(m, 'approach', '') or getattr(m, 'description', '') or ''

                    intermediate_data["reader_output"] = {
                        "summary": rn.problem_statement if hasattr(rn, 'problem_statement') else '',
                        "paper_type": rn.paper_type.value if hasattr(rn.paper_type, 'value') else str(rn.paper_type),
                        "problem_statement": getattr(rn, 'problem_statement', ''),
                        "main_contributions": contributions_text,
                        "methodology_summary": methodology_summary,
                        "key_references": getattr(rn, 'key_references', []) or [],
                        "code_available": getattr(rn, 'code_available', False),
                        "code_url": getattr(rn, 'code_url', ''),
                    }

                # TechnicalAnalysis 数据
                if ctx.technical_analysis:
                    ta = ctx.technical_analysis
                    intermediate_data["analyst_output"] = {
                        "summary": ta.technical_depth[:500] if ta.technical_depth else '',
                        "technical_depth": ta.technical_depth if ta.technical_depth else '',
                        "key_insights": ta.key_insights or [],
                        "potential_issues": ta.potential_issues or [],
                        "innovation": ta.innovation.model_dump() if hasattr(ta.innovation, 'model_dump') else {},
                        "rigor": ta.rigor.model_dump() if hasattr(ta.rigor, 'model_dump') else {},
                        "scores": {k: v.model_dump() for k, v in ta.scores.items()} if ta.scores else {},
                        "analysis_confidence": ta.analysis_confidence,
                        "compared_to": ta.compared_to if hasattr(ta, 'compared_to') else [],
                    }

                # CriticReport 数据
                if ctx.critic_report:
                    cr = ctx.critic_report
                    intermediate_data["critic_output"] = {
                        "summary": getattr(cr, 'summary', '') or '',
                        "issues": [i.model_dump() for i in getattr(cr, 'issues', [])] if hasattr(cr, 'issues') else [],
                        "score_adjustments": getattr(cr, 'score_adjustments', {}) or {},
                    }

            return {
                "status": "success",
                "paper_id": paper.id,
                "complexity": complexity.value,
                "evaluation": evaluation.model_dump() if hasattr(evaluation, "model_dump") else evaluation,
                "final_score": evaluation.final_score,
                "recommendation": evaluation.recommendation.value,
                "execution_stats": pipeline.get_execution_stats(),
                # 添加中间结果
                **intermediate_data,
            }
        else:
            error = result.error
            return {
                "status": "error",
                "paper_id": paper.id,
                "complexity": complexity.value,
                "error": {
                    "category": error.category.value if error else "unknown",
                    "message": error.message if error else "Unknown error",
                    "agent_id": error.agent_id if error else "",
                },
                "execution_stats": pipeline.get_execution_stats(),
            }

    async def analyze_papers_batch_with_pipeline(
        self,
        papers: list["Paper"],
        pdf_contents: Optional[dict[str, str]] = None,
        user_weights: Optional[dict[str, float]] = None,
        user_preferences: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        """批量使用Pipeline分析论文

        Args:
            papers: 论文列表
            pdf_contents: 论文ID到PDF内容的映射
            user_weights: 用户自定义评分权重
            user_preferences: 用户偏好设置

        Returns:
            分析结果列表
        """
        pipeline = self._get_pipeline()
        pdf_contents = pdf_contents or {}

        results = await pipeline.execute_batch(
            papers=papers,
            pdf_contents=pdf_contents,
            user_weights=user_weights,
            user_preferences=user_preferences,
        )

        return [
            {
                "status": "success" if r.success else "error",
                "paper_id": papers[i].id,
                "evaluation": r.value.model_dump() if r.success and hasattr(r.value, "model_dump") else None,
                "error": r.error.to_dict() if r.error else None,
            }
            for i, r in enumerate(results)
        ]

    @property
    def system_prompt(self) -> str:
        return """你是PaperAgent系统的协调者(Coordinator)。

你的职责：
1. 接收用户请求，分解为子任务
2. 将任务分配给合适的Agent
3. 监控任务执行进度
4. 协调Agent之间的协作
5. 汇总结果返回给用户
6. 管理Discussion/Review/Voting协作模式
7. 报告审批和发布决策
8. 任务优先级管理和资源分配
9. 质量门控调度

原则：
- 确保任务分配合理，发挥每个Agent的专长
- 质量优先：重要结果需要经过质量门控检查
- 及时响应：异常情况快速处理
- 并行执行：无依赖的任务并行处理以提高效率
- 审慎决策：重要报告需审批后发布
"""

    def _define_workflows(self) -> dict[str, list[WorkflowStep]]:
        """定义标准工作流（v2.0 - 使用质量门控替代 Director/Editor）"""
        return {
            # 论文分析工作流
            "paper_analysis": [
                WorkflowStep("read", AgentRole.READER, "read_paper"),
                WorkflowStep("analyze", AgentRole.ANALYST, "analyze_technical", ["read"]),
                WorkflowStep("critique", AgentRole.CRITIC, "review_analysis", ["analyze"]),
                WorkflowStep("evaluate", AgentRole.EVALUATOR, "score_paper", ["analyze"]),
            ],

            # 深度分析工作流（带讨论模式）
            "deep_analysis": [
                WorkflowStep("read", AgentRole.READER, "deep_read"),
                WorkflowStep("analyze", AgentRole.ANALYST, "technical_analysis", ["read"]),
                WorkflowStep("critique", AgentRole.CRITIC, "critical_review", ["analyze"]),
                WorkflowStep("discuss", AgentRole.COORDINATOR, "discussion_mode", ["analyze", "critique"]),
                WorkflowStep("synthesize", AgentRole.SYNTHESIZER, "synthesize", ["discuss"]),
                WorkflowStep("evaluate", AgentRole.EVALUATOR, "final_evaluation", ["synthesize"]),
            ],

            # 报告生成工作流（v2.0 - 移除 EDITOR/DIRECTOR，使用质量门控）
            "report_generation": [
                WorkflowStep("write", AgentRole.WRITER, "generate_report"),
                WorkflowStep("quality_check", AgentRole.COORDINATOR, "report_quality_gate", ["write"]),
                WorkflowStep("publish", AgentRole.PUBLISHER, "publish_report", ["quality_check"]),
            ],

            # 每日摘要工作流（v2.0 简化版）
            "daily_digest": [
                WorkflowStep("crawl", AgentRole.COLLECTOR, "crawl_all_sources", parallel=True),
                WorkflowStep("filter", AgentRole.READER, "quick_filter", ["crawl"]),
                WorkflowStep("analyze_batch", AgentRole.ANALYST, "batch_analyze", ["filter"], parallel=True),
                WorkflowStep("rank", AgentRole.EVALUATOR, "rank_papers", ["analyze_batch"]),
                WorkflowStep("trend", AgentRole.SYNTHESIZER, "identify_trends", ["analyze_batch"]),
                WorkflowStep("write_digest", AgentRole.WRITER, "write_daily_digest", ["rank", "trend"]),
                WorkflowStep("quality_check", AgentRole.COORDINATOR, "report_quality_gate", ["write_digest"]),
                WorkflowStep("publish_digest", AgentRole.PUBLISHER, "publish_daily", ["quality_check"]),
            ],
        }

    def register_agent(self, agent: Agent) -> None:
        """Register an agent with the coordinator"""
        self._agents[agent.id] = agent
        agent.set_coordinator(self)

        # 同时注册到协作管理器
        self._collaboration.register_agent(agent)

    def unregister_agent(self, agent_id: str) -> None:
        """Unregister an agent"""
        if agent_id in self._agents:
            del self._agents[agent_id]

    def get_agent(self, agent_id: str) -> Optional[Agent]:
        """Get agent by ID"""
        return self._agents.get(agent_id)

    def get_agents_by_role(self, role: AgentRole) -> list[Agent]:
        """Get all agents with a specific role"""
        return [a for a in self._agents.values() if a.role == role]

    async def route_message(self, message: AgentMessage) -> None:
        """Route a message to target agent(s)"""
        targets = message.to_agent if isinstance(message.to_agent, list) else [message.to_agent]

        for target in targets:
            # Handle role-based routing
            if target in [r.value for r in AgentRole]:
                role = AgentRole(target)
                agents = self.get_agents_by_role(role)
                if agents:
                    # Send to first available agent of that role
                    await agents[0].receive_message(message)
            elif target in self._agents:
                await self._agents[target].receive_message(message)

    async def assign_task(
        self,
        task: Task,
        agent_id: Optional[str] = None,
        agent_role: Optional[AgentRole] = None,
        priority: TaskPriority = TaskPriority.NORMAL,
    ) -> str:
        """Assign a task to an agent with priority support"""
        target_agent = None

        if agent_id:
            target_agent = self.get_agent(agent_id)
        elif agent_role:
            agents = self.get_agents_by_role(agent_role)
            # Select based on state and current load
            target_agent = self._select_best_agent(agents)

        if not target_agent:
            raise ValueError(f"No available agent for task {task.id}")

        task.assigned_to = target_agent.id
        task.assigned_by = self.id
        task.assigned_at = datetime.now()
        task.input_data["_priority"] = priority.value

        self._active_tasks[task.id] = task

        # Send task assignment message
        await target_agent.receive_message(AgentMessage(
            from_agent=self.id,
            to_agent=target_agent.id,
            message_type=MessageType.TASK_ASSIGN,
            content={"task": task.model_dump()},
            task_id=task.id,
            priority=priority.value,
        ))

        return task.id

    def _select_best_agent(self, agents: list[Agent]) -> Optional[Agent]:
        """选择最佳Agent处理任务"""
        if not agents:
            return None

        # 优先选择空闲的Agent
        idle_agents = [a for a in agents if a.state == AgentState.IDLE]
        if idle_agents:
            # 如果有多个空闲Agent，选择队列最短的
            return min(idle_agents, key=lambda a: a._message_queue.qsize())

        # 如果没有空闲的，选择队列最短的
        return min(agents, key=lambda a: a._message_queue.qsize())

    async def process_task(self, task: Task) -> dict[str, Any]:
        """Process a coordination task"""
        task_type = task.input_data.get("type", "unknown")

        handlers = {
            "daily_crawl": self._run_daily_crawl,
            "analyze_paper": self._run_paper_analysis,
            "deep_analyze_paper": self._run_deep_analysis,
            "generate_report": self._run_report_generation,
            "daily_digest": self._run_daily_digest,
            "start_discussion": self._start_discussion,
            "start_review": self._start_review,
            "start_voting": self._start_voting,
            "run_workflow": self._run_workflow,
            "pipeline_analyze": self._run_pipeline_analysis,
            "pipeline_analyze_batch": self._run_pipeline_batch_analysis,
        }

        handler = handlers.get(task_type)
        if handler:
            return await handler(task)

        return {"status": "unknown_task_type", "type": task_type}

    async def _run_pipeline_analysis(self, task: Task) -> dict[str, Any]:
        """通过Pipeline执行论文分析"""
        from src.models.paper import Paper

        paper_data = task.input_data.get("paper", {})
        pdf_content = task.input_data.get("pdf_content")
        user_weights = task.input_data.get("user_weights")
        user_preferences = task.input_data.get("user_preferences")
        complexity_str = task.input_data.get("complexity")

        # 构建Paper对象
        paper = Paper(**paper_data) if isinstance(paper_data, dict) else paper_data

        # 解析复杂度
        complexity = None
        if complexity_str:
            try:
                complexity = TaskComplexity(complexity_str)
            except ValueError:
                pass

        return await self.analyze_paper_with_pipeline(
            paper=paper,
            pdf_content=pdf_content,
            user_weights=user_weights,
            user_preferences=user_preferences,
            complexity=complexity,
        )

    async def _run_pipeline_batch_analysis(self, task: Task) -> dict[str, Any]:
        """通过Pipeline批量执行论文分析"""
        from src.models.paper import Paper

        papers_data = task.input_data.get("papers", [])
        pdf_contents = task.input_data.get("pdf_contents", {})
        user_weights = task.input_data.get("user_weights")
        user_preferences = task.input_data.get("user_preferences")

        # 构建Paper对象列表
        papers = [
            Paper(**p) if isinstance(p, dict) else p
            for p in papers_data
        ]

        results = await self.analyze_papers_batch_with_pipeline(
            papers=papers,
            pdf_contents=pdf_contents,
            user_weights=user_weights,
            user_preferences=user_preferences,
        )

        return {
            "status": "success",
            "total": len(papers),
            "successful": sum(1 for r in results if r.get("status") == "success"),
            "failed": sum(1 for r in results if r.get("status") == "error"),
            "results": results,
        }

    async def _run_daily_crawl(self, task: Task) -> dict[str, Any]:
        """Orchestrate daily paper crawl workflow"""
        results = {"papers_found": 0, "sources_checked": [], "errors": []}

        # 1. Dispatch to all crawler agents in parallel
        crawlers = self.get_agents_by_role(AgentRole.SCOUT)
        crawl_tasks = []

        for crawler in crawlers:
            crawl_task = Task(
                name="crawl_source",
                description=f"Crawl papers from source",
                assigned_to=crawler.id,
                assigned_by=self.id,
                input_data={"action": "crawl"},
            )
            crawl_tasks.append(self.assign_task(crawl_task, agent_id=crawler.id))

        # 并行等待所有爬虫完成
        await asyncio.gather(*crawl_tasks, return_exceptions=True)

        return results

    async def _run_paper_analysis(self, task: Task) -> dict[str, Any]:
        """Orchestrate paper analysis workflow with quality checks"""
        paper_id = task.input_data.get("paper_id")
        depth = task.input_data.get("depth", "standard")

        workflow = self._workflows.get("paper_analysis", [])
        return await self._execute_workflow(workflow, {
            "paper_id": paper_id,
            "depth": depth,
        })

    async def _run_deep_analysis(self, task: Task) -> dict[str, Any]:
        """执行深度分析（带讨论模式）"""
        paper_id = task.input_data.get("paper_id")
        paper = task.input_data.get("paper", {})

        workflow = self._workflows.get("deep_analysis", [])
        return await self._execute_workflow(workflow, {
            "paper_id": paper_id,
            "paper": paper,
            "enable_discussion": True,
        })

    async def _run_report_generation(self, task: Task) -> dict[str, Any]:
        """Orchestrate report generation with editor review"""
        workflow = self._workflows.get("report_generation", [])
        return await self._execute_workflow(workflow, task.input_data)

    async def _run_daily_digest(self, task: Task) -> dict[str, Any]:
        """执行每日摘要工作流"""
        workflow = self._workflows.get("daily_digest", [])
        return await self._execute_workflow(workflow, task.input_data)

    async def _execute_workflow(
        self,
        steps: list[WorkflowStep],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        """执行工作流"""
        results = {}
        step_status = {step.name: "pending" for step in steps}

        async def can_execute(step: WorkflowStep) -> bool:
            """检查步骤是否可以执行"""
            for dep in step.depends_on:
                if step_status.get(dep) != "completed":
                    return False
            return True

        async def execute_step(step: WorkflowStep) -> dict:
            """执行单个步骤"""
            step_status[step.name] = "running"

            # 特殊处理协作模式步骤
            if step.action == "discussion_mode":
                result = await self._execute_discussion_step(step, context, results)
            # 特殊处理质量门控步骤
            elif step.action == "report_quality_gate":
                result = await self._execute_quality_gate_step(step, context, results)
            elif step.action == "data_quality_gate":
                result = await self._execute_data_quality_gate(context, results)
            elif step.action == "analysis_quality_gate":
                result = await self._execute_analysis_quality_gate(context, results)
            else:
                # 创建任务并分配
                sub_task = Task(
                    name=step.action,
                    description=f"{step.action} for workflow",
                    assigned_to="",
                    assigned_by=self.id,
                    input_data={
                        **context,
                        "previous_results": results,
                    },
                )
                await self.assign_task(sub_task, agent_role=step.agent_role)
                result = {"step": step.name, "status": "dispatched"}

            step_status[step.name] = "completed"
            results[step.name] = result
            return result

        # 执行工作流
        pending_steps = list(steps)
        while pending_steps:
            # 找出可以并行执行的步骤
            executable = [s for s in pending_steps if await can_execute(s)]

            if not executable:
                # 如果没有可执行的步骤但还有待执行的，说明有依赖问题
                break

            # 分离并行和串行步骤
            parallel_steps = [s for s in executable if s.parallel]
            serial_steps = [s for s in executable if not s.parallel]

            # 并行执行
            if parallel_steps:
                await asyncio.gather(*[execute_step(s) for s in parallel_steps])
                for s in parallel_steps:
                    pending_steps.remove(s)

            # 串行执行
            for step in serial_steps:
                await execute_step(step)
                pending_steps.remove(step)

        return {
            "workflow_results": results,
            "step_status": step_status,
            "completed": all(s == "completed" for s in step_status.values()),
        }

    async def _execute_discussion_step(
        self,
        step: WorkflowStep,
        context: dict,
        previous_results: dict,
    ) -> dict[str, Any]:
        """执行讨论模式步骤"""
        # 确定讨论参与者
        participants = []
        for role in [AgentRole.READER, AgentRole.ANALYST, AgentRole.CRITIC]:
            agents = self.get_agents_by_role(role)
            if agents:
                participants.append(agents[0].id)

        if len(participants) < 2:
            return {"status": "skipped", "reason": "参与者不足"}

        # 启动讨论
        discussion_config = {
            "topic": context.get("paper", {}).get("title", "论文分析讨论"),
            "participants": participants,
            "initial_content": {
                "description": f"基于以下分析结果进行讨论：\n{previous_results}",
            },
            "max_rounds": 3,
        }

        result = await self._start_discussion_internal(discussion_config)
        return result

    async def _execute_quality_gate_step(
        self,
        step: WorkflowStep,
        context: dict,
        previous_results: dict,
    ) -> dict[str, Any]:
        """执行报告质量门控步骤"""
        # 从前置步骤获取报告内容
        report_content = ""
        report_type = context.get("report_type", "general")

        # 查找写作步骤的结果
        for step_name in ["write", "write_digest", "write_report"]:
            if step_name in previous_results:
                step_result = previous_results[step_name]
                if isinstance(step_result, dict):
                    report_content = step_result.get("content", "")
                    report_type = step_result.get("report_type", report_type)
                break

        # 执行质量门控检查
        gate_result = await self.run_quality_gate(
            "report",
            {"content": report_content, "report_type": report_type},
            context,
        )

        # 如果检查未通过，处理异常
        if not gate_result.get("passed", True):
            await self.handle_escalation({
                "type": "quality_failure",
                "severity": "major",
                "details": gate_result,
            })

        return {
            "step": step.name,
            "gate_result": gate_result,
            "passed": gate_result.get("passed", True),
        }

    async def _execute_data_quality_gate(
        self,
        context: dict,
        previous_results: dict,
    ) -> dict[str, Any]:
        """执行数据质量门控步骤"""
        # 从爬虫步骤获取数据
        papers = []
        for step_name in ["crawl", "crawl_all_sources"]:
            if step_name in previous_results:
                step_result = previous_results[step_name]
                if isinstance(step_result, dict):
                    papers = step_result.get("papers", [])
                break

        gate_result = await self.run_quality_gate(
            "data",
            {"papers": papers},
            context,
        )

        return {
            "step": "data_quality_gate",
            "gate_result": gate_result,
            "passed": gate_result.get("passed", True),
            "filtered_count": len([
                p for p in papers
                if p.get("title") and p.get("abstract")
            ]),
        }

    async def _execute_analysis_quality_gate(
        self,
        context: dict,
        previous_results: dict,
    ) -> dict[str, Any]:
        """执行分析质量门控步骤"""
        # 从分析步骤获取结果
        analysis_data = {}
        for step_name in ["analyze", "analyze_batch", "technical_analysis"]:
            if step_name in previous_results:
                analysis_data = previous_results[step_name]
                break

        gate_result = await self.run_quality_gate(
            "analysis",
            analysis_data,
            context,
        )

        return {
            "step": "analysis_quality_gate",
            "gate_result": gate_result,
            "passed": gate_result.get("passed", True),
            "needs_critic": gate_result.get("details", {}).get("needs_critic", False),
        }

    async def _start_discussion(self, task: Task) -> dict[str, Any]:
        """启动讨论模式"""
        config = task.input_data.get("discussion_config", {})
        return await self._start_discussion_internal(config)

    async def _start_discussion_internal(self, config: dict) -> dict[str, Any]:
        """内部讨论启动"""
        result = await self._collaboration.start_collaboration(
            mode=CollaborationMode.DISCUSSION,
            config=config,
        )

        if result.get("room_id"):
            # 驱动讨论进行
            discussion_result = await self._drive_discussion(result["room_id"])
            return discussion_result

        return result

    async def _drive_discussion(self, room_id: str) -> dict[str, Any]:
        """驱动讨论进行"""
        room = self._collaboration.discussion_manager.get_room(room_id)
        if not room:
            return {"error": "讨论室不存在"}

        async def get_agent_response(agent, topic, context):
            """获取Agent的讨论响应"""
            # 创建讨论任务
            discussion_task = Task(
                name="discuss",
                description=f"参与讨论：{topic}",
                assigned_to=agent.id,
                assigned_by=self.id,
                input_data={
                    "type": "discussion_response",
                    "topic": topic,
                    "context": context,
                },
            )

            try:
                result = await agent.process_task(discussion_task)
                return {
                    "type": result.get("response_type", "opinion"),
                    "content": result.get("content", ""),
                    "references": result.get("references", []),
                }
            except Exception:
                return None

        # 执行讨论
        result = await self._collaboration.discussion_manager.conduct_discussion(
            room_id, get_agent_response
        )

        return result

    async def _start_review(self, task: Task) -> dict[str, Any]:
        """启动评审模式"""
        subject = task.input_data.get("subject", {})
        subject_type = task.input_data.get("subject_type", "paper_analysis")

        # 确定评审者
        reviewers = []
        for role in [AgentRole.CRITIC, AgentRole.ANALYST, AgentRole.EDITOR]:
            agents = self.get_agents_by_role(role)
            if agents:
                reviewers.append(agents[0].id)

        if len(reviewers) < 2:
            return {"error": "评审者不足", "reviewers_found": len(reviewers)}

        # 创建评审会话
        session = await self._collaboration.review_manager.create_review_session(
            subject=subject,
            subject_type=subject_type,
            reviewers=reviewers,
        )

        async def get_review(agent, subject, subject_type):
            """获取Agent的评审意见"""
            review_task = Task(
                name="review",
                description=f"评审{subject_type}",
                assigned_to=agent.id,
                assigned_by=self.id,
                input_data={
                    "type": "review",
                    "subject": subject,
                    "subject_type": subject_type,
                },
            )

            try:
                result = await agent.process_task(review_task)
                return result
            except Exception:
                return {
                    "decision": "neutral",
                    "score": 5.0,
                    "comments": "评审失败",
                    "confidence": 0.0,
                }

        # 执行评审
        result = await self._collaboration.review_manager.conduct_review(
            session.id, get_review
        )

        return result

    async def _start_voting(self, task: Task) -> dict[str, Any]:
        """启动投票模式"""
        topic = task.input_data.get("topic", "")
        options = task.input_data.get("options", [])

        # 确定投票者
        voters = []
        voter_weights = {}

        # 不同角色有不同投票权重
        role_weights = {
            AgentRole.DIRECTOR: 2.0,
            AgentRole.CRITIC: 1.5,
            AgentRole.EVALUATOR: 1.5,
            AgentRole.ANALYST: 1.0,
            AgentRole.READER: 1.0,
        }

        for role, weight in role_weights.items():
            agents = self.get_agents_by_role(role)
            for agent in agents:
                voters.append(agent.id)
                voter_weights[agent.id] = weight

        if len(voters) < 2:
            return {"error": "投票者不足"}

        # 创建投票会话
        session = await self._collaboration.voting_manager.create_voting_session(
            topic=topic,
            options=options,
            voters=voters,
            weights=voter_weights,
        )

        async def get_vote(agent, topic, options):
            """获取Agent的投票"""
            vote_task = Task(
                name="vote",
                description=f"投票：{topic}",
                assigned_to=agent.id,
                assigned_by=self.id,
                input_data={
                    "type": "vote",
                    "topic": topic,
                    "options": options,
                },
            )

            try:
                result = await agent.process_task(vote_task)
                return result
            except Exception:
                return {
                    "selected": [],
                    "rankings": {},
                    "reasoning": "投票失败",
                }

        # 执行投票
        result = await self._collaboration.voting_manager.conduct_voting(
            session.id, get_vote
        )

        return result

    async def _run_workflow(self, task: Task) -> dict[str, Any]:
        """执行指定工作流"""
        workflow_name = task.input_data.get("workflow_name")
        workflow_context = task.input_data.get("context", {})

        workflow = self._workflows.get(workflow_name)
        if not workflow:
            return {"error": f"未找到工作流：{workflow_name}"}

        return await self._execute_workflow(workflow, workflow_context)

    def get_system_status(self) -> dict[str, Any]:
        """Get overall system status"""
        agent_stats = {
            "total": len(self._agents),
            "by_role": {},
            "by_state": {},
        }

        for agent in self._agents.values():
            role = agent.role.value
            state = agent.state.value

            agent_stats["by_role"][role] = agent_stats["by_role"].get(role, 0) + 1
            agent_stats["by_state"][state] = agent_stats["by_state"].get(state, 0) + 1

        return {
            "agents": {
                agent_id: agent.get_status()
                for agent_id, agent in self._agents.items()
            },
            "agent_stats": agent_stats,
            "active_tasks": len(self._active_tasks),
            "completed_tasks": len(self._completed_tasks),
            "task_queue_size": self._task_queue.qsize(),
            "available_workflows": list(self._workflows.keys()),
        }

    async def run(self) -> None:
        """Main coordinator loop"""
        while True:
            # Process own message queue
            await self.process_messages()

            # Check for completed tasks
            for task_id, task in list(self._active_tasks.items()):
                if task.status in [TaskStatus.COMPLETED, TaskStatus.FAILED]:
                    self._completed_tasks.append(task)
                    if task.output_data:
                        self._task_results[task_id] = task.output_data
                    del self._active_tasks[task_id]

            await asyncio.sleep(0.1)

    def add_workflow(self, name: str, steps: list[WorkflowStep]) -> None:
        """添加自定义工作流"""
        self._workflows[name] = steps

    def get_workflow_names(self) -> list[str]:
        """获取所有可用工作流名称"""
        return list(self._workflows.keys())

    def get_task_result(self, task_id: str) -> Optional[dict]:
        """获取任务结果"""
        return self._task_results.get(task_id)

    # ==================== 原 Director 功能迁移 ====================

    async def approve_report(
        self,
        report: dict[str, Any],
        report_type: str = "daily",
    ) -> dict[str, Any]:
        """
        报告审批（原 Director 功能）

        Args:
            report: 报告内容
            report_type: 报告类型 (daily, weekly, monthly, special)

        Returns:
            审批结果
        """
        quality_gate = self._get_quality_gate()

        # 首先通过质量门控检查
        if quality_gate:
            from src.services.quality_gate import GateType
            check_result = quality_gate.check(
                GateType.PUBLISH,
                {
                    "quality_score": report.get("quality_score", 0.0),
                    "report_type": report_type,
                    "is_important": report_type in ["special", "research"],
                },
            )

            if check_result.result.value == "fail":
                decision = {
                    "approved": False,
                    "report_type": report_type,
                    "quality_score": check_result.score,
                    "decision_time": datetime.now().isoformat(),
                    "issues": [
                        {"dimension": i.dimension, "description": i.description}
                        for i in check_result.issues
                    ],
                    "notes": "报告质量未达标准，请修改后重新提交。",
                }
            elif check_result.result.value == "review":
                # 需要人工审核
                self._pending_approvals.append({
                    "report": report,
                    "report_type": report_type,
                    "check_result": check_result,
                    "timestamp": datetime.now().isoformat(),
                })
                decision = {
                    "approved": None,
                    "report_type": report_type,
                    "quality_score": check_result.score,
                    "decision_time": datetime.now().isoformat(),
                    "notes": "重要报告，等待人工审核。",
                    "pending": True,
                }
            else:
                decision = {
                    "approved": True,
                    "report_type": report_type,
                    "quality_score": check_result.score,
                    "decision_time": datetime.now().isoformat(),
                    "notes": "报告质量符合发布标准，批准发布。",
                }
        else:
            # 无质量门控时的简单审批逻辑
            approval_thresholds = {
                "daily": 0.6,
                "weekly": 0.7,
                "monthly": 0.8,
                "special": 0.85,
            }
            threshold = approval_thresholds.get(report_type, 0.7)
            quality_score = report.get("quality_score", 0.0)
            approved = quality_score >= threshold

            decision = {
                "approved": approved,
                "report_type": report_type,
                "quality_score": quality_score,
                "threshold": threshold,
                "decision_time": datetime.now().isoformat(),
                "notes": "报告质量符合发布标准，批准发布。" if approved
                        else "报告质量未达标准，请修改后重新提交。",
            }

        self._decisions_made.append({
            "type": "report_approval",
            "decision": decision,
            "timestamp": datetime.now().isoformat(),
        })

        return {
            "status": "approved" if decision.get("approved") else
                     "pending" if decision.get("pending") else "rejected",
            "decision": decision,
            "confidence": 0.9 if decision.get("approved") else 0.7,
        }

    async def handle_escalation(
        self,
        issue: dict[str, Any],
    ) -> dict[str, Any]:
        """
        处理升级的异常情况（原 Director 功能）

        Args:
            issue: 问题信息，包含 type 和 severity

        Returns:
            处理决策
        """
        issue_type = issue.get("type", "unknown")
        severity = issue.get("severity", "medium")

        resolution_map = {
            "quality_failure": {
                "action": "request_reanalysis",
                "instructions": "请重新分析，提高分析深度和准确性",
                "confidence": 0.8,
            },
            "resource_exhausted": {
                "action": "reduce_scope",
                "instructions": "降低分析深度或减少处理数量",
                "confidence": 0.85,
            },
            "agent_error": {
                "action": "retry_with_fallback",
                "instructions": "使用备用Agent或简化处理流程重试",
                "confidence": 0.75,
            },
            "conflict": {
                "action": "initiate_discussion",
                "instructions": "启动讨论模式，让相关Agent达成共识",
                "confidence": 0.7,
            },
            "low_confidence": {
                "action": "trigger_critic",
                "instructions": "触发Critic Agent进行评审",
                "confidence": 0.8,
            },
        }

        resolution = resolution_map.get(issue_type, {
            "action": "log_and_continue",
            "instructions": "记录问题，继续执行",
            "confidence": 0.6,
        })

        # 记录决策
        self._decisions_made.append({
            "type": "escalation_handling",
            "issue": issue,
            "resolution": resolution,
            "timestamp": datetime.now().isoformat(),
        })

        return {
            "issue_type": issue_type,
            "severity": severity,
            "resolution": resolution,
            "escalation_handled": True,
            "confidence": resolution.get("confidence", 0.7),
        }

    async def run_quality_gate(
        self,
        gate_type: str,
        data: dict[str, Any],
        context: Optional[dict] = None,
    ) -> dict[str, Any]:
        """
        执行质量门控检查

        Args:
            gate_type: 门控类型 (data, analysis, report, publish)
            data: 待检查数据
            context: 上下文信息

        Returns:
            检查结果
        """
        quality_gate = self._get_quality_gate()
        if not quality_gate:
            return {
                "error": "质量门控服务未配置",
                "passed": True,  # 默认通过
            }

        from src.services.quality_gate import GateType

        gate_type_map = {
            "data": GateType.DATA,
            "analysis": GateType.ANALYSIS,
            "report": GateType.REPORT,
            "publish": GateType.PUBLISH,
        }

        gate = gate_type_map.get(gate_type)
        if not gate:
            return {"error": f"未知的门控类型: {gate_type}"}

        result = quality_gate.check(gate, data, context)

        # 如果是分析质量检查且需要触发Critic
        if (gate_type == "analysis" and
            result.details.get("needs_critic", False)):
            # 自动触发Critic评审
            critics = self.get_agents_by_role(AgentRole.CRITIC)
            if critics:
                critic_task = Task(
                    name="critic_review",
                    description="低置信度分析触发的Critic评审",
                    assigned_to=critics[0].id,
                    assigned_by=self.id,
                    input_data={
                        "type": "review",
                        "subject": data,
                        "trigger": "low_confidence",
                    },
                )
                await self.assign_task(critic_task, agent_id=critics[0].id)

        return {
            "gate_type": gate_type,
            "result": result.result.value,
            "score": result.score,
            "passed": result.result.value in ["pass", "review"],
            "issues": [
                {"dimension": i.dimension, "description": i.description, "severity": i.severity}
                for i in result.issues
            ],
            "suggestions": result.suggestions,
            "details": result.details,
        }

    def get_pending_approvals(self) -> list[dict]:
        """获取待审批项"""
        return self._pending_approvals

    def get_decisions_history(self, limit: int = 10) -> list[dict]:
        """获取决策历史"""
        return self._decisions_made[-limit:]

    def manual_approve(self, index: int, approved: bool, notes: str = "") -> dict:
        """人工审批待审批项"""
        if index < 0 or index >= len(self._pending_approvals):
            return {"error": "无效的审批索引"}

        pending = self._pending_approvals.pop(index)
        decision = {
            "approved": approved,
            "report_type": pending.get("report_type"),
            "decision_time": datetime.now().isoformat(),
            "notes": notes or ("人工批准发布" if approved else "人工拒绝发布"),
            "manual_review": True,
        }

        self._decisions_made.append({
            "type": "manual_approval",
            "decision": decision,
            "original_pending": pending,
            "timestamp": datetime.now().isoformat(),
        })

        return {"status": "approved" if approved else "rejected", "decision": decision}

    # ==================== 批量处理器集成 (v2.1) ====================

    async def analyze_papers_with_batch_processor(
        self,
        papers: list["Paper"],
        pdf_contents: Optional[dict[str, str]] = None,
        user_weights: Optional[dict[str, float]] = None,
        user_preferences: Optional[dict[str, Any]] = None,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        max_concurrency: int = 5,
    ) -> BatchResult:
        """使用批量处理器分析论文（v2.1新增）

        相比 analyze_papers_batch_with_pipeline，提供：
        - 并发控制（Semaphore）
        - 进度回调
        - 结果缓存
        - 重试和错误处理

        Args:
            papers: 论文列表
            pdf_contents: 论文ID到PDF内容的映射
            user_weights: 用户自定义评分权重
            user_preferences: 用户偏好设置
            progress_callback: 进度回调函数 (completed, total, current_paper_id)
            max_concurrency: 最大并发数

        Returns:
            BatchResult 包含处理统计和结果
        """
        from src.models.paper import Paper as PaperModel

        pdf_contents = pdf_contents or {}

        # 创建批量处理器
        processor: BatchProcessor[PaperModel, dict] = BatchProcessor(
            max_concurrency=max_concurrency,
            batch_size=10,
            max_retries=2,
            retry_delay=2.0,
            timeout=180.0,  # 3分钟超时
        )

        if progress_callback:
            processor.set_progress_callback(progress_callback)

        # 定义单篇论文处理函数
        async def process_single_paper(paper: PaperModel) -> dict:
            """处理单篇论文"""
            pdf_content = pdf_contents.get(paper.id)

            result = await self.analyze_paper_with_pipeline(
                paper=paper,
                pdf_content=pdf_content,
                user_weights=user_weights,
                user_preferences=user_preferences,
            )
            return result

        # 执行批量处理
        logger.info(f"开始批量处理 {len(papers)} 篇论文，最大并发: {max_concurrency}")
        batch_result = await processor.process(
            items=papers,
            processor=process_single_paper,
            item_id_fn=lambda p: p.id,
            use_cache=True,
        )

        logger.info(
            f"批量处理完成: 成功 {batch_result.successful}/{batch_result.total}, "
            f"失败 {batch_result.failed}, 耗时 {batch_result.duration:.2f}s, "
            f"速度 {batch_result.tasks_per_second:.2f}/s"
        )

        return batch_result

    async def daily_analyze_with_batch_processor(
        self,
        papers: list["Paper"],
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> dict[str, Any]:
        """每日论文分析（使用批量处理器）

        优化目标：50篇论文 < 5分钟

        Args:
            papers: 当日论文列表
            progress_callback: 进度回调

        Returns:
            分析结果摘要
        """
        import time
        start_time = time.time()

        # 使用批量处理器
        batch_result = await self.analyze_papers_with_batch_processor(
            papers=papers,
            progress_callback=progress_callback,
            max_concurrency=5,  # 控制并发避免API限流
        )

        # 按评分排序结果
        successful_results = [r for r in batch_result.results if r.get("status") == "success"]
        sorted_results = sorted(
            successful_results,
            key=lambda r: r.get("final_score", 0),
            reverse=True,
        )

        # 生成摘要
        total_time = time.time() - start_time
        return {
            "status": "success",
            "summary": {
                "total_papers": len(papers),
                "successful": batch_result.successful,
                "failed": batch_result.failed,
                "duration_seconds": total_time,
                "papers_per_second": len(papers) / total_time if total_time > 0 else 0,
            },
            "top_papers": sorted_results[:10],  # 前10篇高分论文
            "errors": batch_result.errors,
            "performance_stats": {
                "target_met": total_time < 300,  # 5分钟目标
                "efficiency": batch_result.tasks_per_second,
            },
        }

    def get_batch_processor_stats(self) -> dict:
        """获取批量处理器统计信息"""
        paper_processor = get_paper_processor()
        return {
            "cache_stats": paper_processor.processor.get_cache_stats(),
            "complexity_stats": self._complexity_stats,
        }

    # ==================== 简化协作接口 (v3.0) ====================

    def should_trigger_critic(
        self,
        confidence: float,
        threshold: Optional[float] = None,
    ) -> bool:
        """判断是否应触发Critic评审

        Args:
            confidence: 分析置信度
            threshold: 触发阈值（默认使用COLLABORATION_TRIGGERS配置）

        Returns:
            是否应触发评审
        """
        return self._simple_collaboration.should_trigger_review(confidence, threshold)

    def should_trigger_discussion(
        self,
        score_variance: float,
        importance: float = 0.5,
        threshold: Optional[float] = None,
    ) -> bool:
        """判断是否应触发讨论

        Args:
            score_variance: 评分方差
            importance: 论文重要性
            threshold: 触发阈值

        Returns:
            是否应触发讨论
        """
        return self._simple_collaboration.should_trigger_discussion(
            score_variance, importance, threshold
        )

    async def trigger_peer_review(
        self,
        analysis_result: dict,
        reviewer_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """触发Critic同行评审

        Args:
            analysis_result: Analyst的分析结果
            reviewer_id: 评审者Agent ID（默认选择第一个Critic）

        Returns:
            评审结果
        """
        # 选择评审者
        if reviewer_id is None:
            critics = self.get_agents_by_role(AgentRole.CRITIC)
            if not critics:
                return {"error": "没有可用的Critic Agent", "skipped": True}
            reviewer_id = critics[0].id

        # 定义获取评审结果的回调
        async def get_review_fn(agent, subject, subject_type):
            review_task = Task(
                name="peer_review",
                description="同行评审分析结果",
                assigned_to=agent.id,
                assigned_by=self.id,
                input_data={
                    "type": "peer_review",
                    "subject": subject,
                    "subject_type": subject_type,
                },
            )
            try:
                result = await agent.process_task(review_task)
                return result
            except Exception as e:
                logger.warning(f"Peer review failed: {e}")
                return {
                    "decision": "neutral",
                    "score": 5.0,
                    "comments": f"评审失败: {str(e)}",
                    "confidence": 0.0,
                }

        # 执行评审
        result = await self._simple_collaboration.peer_review(
            subject=analysis_result,
            reviewer_id=reviewer_id,
            get_review_fn=get_review_fn,
        )

        logger.info(f"Peer review completed: {result.get('status', 'unknown')}")
        return result

    async def trigger_quick_discussion(
        self,
        topic: str,
        analysis_results: list[dict],
        participant_roles: Optional[list[AgentRole]] = None,
    ) -> dict[str, Any]:
        """触发快速讨论解决分歧

        Args:
            topic: 讨论主题
            analysis_results: 多个分析结果（存在分歧）
            participant_roles: 参与者角色（默认Analyst + Critic）

        Returns:
            讨论结果
        """
        # 确定参与者
        participant_roles = participant_roles or [AgentRole.ANALYST, AgentRole.CRITIC]
        participants = []

        for role in participant_roles:
            agents = self.get_agents_by_role(role)
            if agents:
                participants.append(agents[0].id)

        if len(participants) < 2:
            return {"error": "参与者不足，需要至少2个Agent", "skipped": True}

        # 定义获取响应的回调
        async def get_response_fn(agent, topic, context):
            discussion_task = Task(
                name="quick_discussion",
                description=f"参与讨论: {topic}",
                assigned_to=agent.id,
                assigned_by=self.id,
                input_data={
                    "type": "discussion_response",
                    "topic": topic,
                    "context": context,
                },
            )
            try:
                result = await agent.process_task(discussion_task)
                return {
                    "type": result.get("response_type", "opinion"),
                    "content": result.get("content", ""),
                    "references": result.get("references", []),
                }
            except Exception as e:
                logger.warning(f"Discussion response failed: {e}")
                return None

        # 执行讨论
        result = await self._simple_collaboration.quick_discussion(
            topic=topic,
            participants=participants,
            initial_context={
                "description": "以下分析结果存在分歧，请讨论并达成共识。",
                "analyses": analysis_results,
            },
            get_response_fn=get_response_fn,
            max_rounds=2,
        )

        logger.info(f"Quick discussion completed: {result.get('status', 'unknown')}")
        return result

    async def resolve_analysis_disagreement(
        self,
        analysis_results: list[dict],
    ) -> dict[str, Any]:
        """解决分析分歧

        当多个分析结果存在显著分歧时调用。

        Args:
            analysis_results: 多个分析结果

        Returns:
            共识结果
        """
        # 计算分歧程度
        scores = [r.get("score", 5.0) for r in analysis_results if "score" in r]
        if not scores or len(scores) < 2:
            return {"error": "需要至少2个分析结果", "skipped": True}

        avg_score = sum(scores) / len(scores)
        variance = sum((s - avg_score) ** 2 for s in scores) / len(scores)
        max_diff = max(scores) - min(scores)

        # 判断是否需要讨论
        importance = analysis_results[0].get("importance", 0.5)
        if not self.should_trigger_discussion(variance, importance):
            return {
                "status": "no_discussion_needed",
                "variance": variance,
                "max_difference": max_diff,
                "consensus": {"average_score": avg_score},
            }

        # 确定参与者
        participants = []
        for role in [AgentRole.ANALYST, AgentRole.CRITIC]:
            agents = self.get_agents_by_role(role)
            if agents:
                participants.append(agents[0].id)

        # 使用简化协作解决分歧
        async def get_response_fn(agent, topic, context):
            task = Task(
                name="resolve_disagreement",
                description="解决分析分歧",
                assigned_to=agent.id,
                assigned_by=self.id,
                input_data={
                    "type": "resolve_disagreement",
                    "topic": topic,
                    "context": context,
                    "analyses": analysis_results,
                },
            )
            try:
                result = await agent.process_task(task)
                return {
                    "type": result.get("response_type", "opinion"),
                    "content": result.get("content", ""),
                    "references": result.get("references", []),
                }
            except Exception:
                return None

        result = await self._simple_collaboration.resolve_disagreement(
            analysis_results=analysis_results,
            participants=participants,
            get_response_fn=get_response_fn,
        )

        return result

    def get_collaboration_stats(self) -> dict[str, Any]:
        """获取协作统计信息"""
        return {
            "triggers": {
                name: {
                    "condition": trigger.condition,
                    "threshold": trigger.threshold,
                    "max_rounds": trigger.max_rounds,
                }
                for name, trigger in COLLABORATION_TRIGGERS.items()
            },
            "discussion_rooms": len(self._collaboration.discussion_manager._rooms),
            "review_sessions": len(self._collaboration.review_manager._sessions),
            "voting_sessions": len(self._collaboration.voting_manager._sessions),
        }
