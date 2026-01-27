"""单向数据流管道 (v2.0)

实现Agent间的单向数据流，确保：
1. 数据只能单向流动（Reader → Analyst → Critic → Evaluator）
2. 类型安全的数据传递
3. 自动质量门控
4. 错误处理和恢复
"""

from datetime import datetime
from typing import Any, Optional, Callable, Awaitable
from enum import Enum
from dataclasses import dataclass, field
import asyncio
import logging

from src.models.paper import Paper
from src.models.contracts import (
    ReadingNote,
    TechnicalAnalysis,
    CriticReport,
    FinalEvaluation,
    PipelineStage,
    PipelineContext,
)
from src.services.error_handling import (
    ErrorHandler,
    ErrorCategory,
    ErrorSeverity,
    RecoveryAction,
    Result,
    get_error_handler,
)

logger = logging.getLogger(__name__)


# =============================================================================
# 管道配置
# =============================================================================

@dataclass
class PipelineConfig:
    """管道配置"""
    # 是否启用Critic（可选步骤）
    enable_critic: bool = True
    # Critic触发阈值（低于此置信度时触发）
    critic_threshold: float = 0.7
    # 是否启用质量门控
    enable_quality_gates: bool = True
    # 超时设置（秒）
    stage_timeout: float = 120.0
    # 最大重试次数
    max_retries: int = 2
    # 并行处理数
    max_parallel: int = 5


# =============================================================================
# 管道步骤定义
# =============================================================================

class StepResult(str, Enum):
    """步骤执行结果"""
    SUCCESS = "success"
    SKIPPED = "skipped"
    FAILED = "failed"
    RETRY = "retry"


@dataclass
class StepExecution:
    """步骤执行记录"""
    stage: PipelineStage
    started_at: datetime
    completed_at: Optional[datetime] = None
    result: StepResult = StepResult.SUCCESS
    error_message: Optional[str] = None
    retry_count: int = 0
    output_type: str = ""

    @property
    def duration_ms(self) -> float:
        if self.completed_at:
            return (self.completed_at - self.started_at).total_seconds() * 1000
        return 0


# =============================================================================
# 论文分析管道
# =============================================================================

class PaperAnalysisPipeline:
    """论文分析管道

    实现单向数据流：
    Paper → Reader(ReadingNote) → Analyst(TechnicalAnalysis)
                                       ↓
                              [Critic(CriticReport)] ← 可选
                                       ↓
                              Evaluator(FinalEvaluation)

    数据流是单向的，每个Agent只能接收上游的输出作为输入。
    """

    def __init__(
        self,
        config: Optional[PipelineConfig] = None,
        error_handler: Optional[ErrorHandler] = None,
        reader=None,
        analyst=None,
        critic=None,
        evaluator=None,
    ):
        self.config = config or PipelineConfig()
        self.error_handler = error_handler or get_error_handler()

        # Agent引用（可外部注入，否则延迟加载）
        self._reader = reader
        self._analyst = analyst
        self._critic = critic
        self._evaluator = evaluator

        # 最后执行的上下文（用于获取中间结果）
        self._last_context: Optional[PipelineContext] = None

        # 执行历史（限制最大条目数防止内存泄漏）
        self._executions: list[StepExecution] = []
        self._max_execution_history = 500

    def reset(self, reset_agents: bool = False) -> None:
        """重置Pipeline状态

        Args:
            reset_agents: 是否同时重置Agent实例（释放内存）
        """
        self._executions.clear()

        if reset_agents:
            self._reader = None
            self._analyst = None
            self._critic = None
            self._evaluator = None
            logger.debug("Pipeline reset with agent instances cleared")
        else:
            logger.debug("Pipeline execution history cleared")

    def _record_execution(self, execution: StepExecution) -> None:
        """记录执行步骤（带历史限制）"""
        self._executions.append(execution)
        if len(self._executions) > self._max_execution_history:
            # 保留最近的执行记录
            self._executions = self._executions[-self._max_execution_history:]

    def _get_reader(self):
        if self._reader is None:
            from src.agents.reader import ReaderAgent
            self._reader = ReaderAgent()
        return self._reader

    def _get_analyst(self):
        if self._analyst is None:
            from src.agents.analyst import AnalystAgent
            self._analyst = AnalystAgent()
        return self._analyst

    def _get_critic(self):
        if self._critic is None:
            from src.agents.critic import CriticAgent
            self._critic = CriticAgent()
        return self._critic

    def _get_evaluator(self):
        if self._evaluator is None:
            from src.agents.evaluator import EvaluatorAgent
            self._evaluator = EvaluatorAgent()
        return self._evaluator

    async def execute(
        self,
        paper: Paper,
        pdf_content: Optional[str] = None,
        pdf_path: Optional[str] = None,
        user_weights: Optional[dict[str, float]] = None,
        user_preferences: Optional[dict[str, Any]] = None,
    ) -> Result[FinalEvaluation]:
        """执行完整的论文分析管道

        数据流：
        1. Reader读取论文 → ReadingNote
        2. Analyst分析 → TechnicalAnalysis
        3. [可选] Critic评审 → CriticReport
        4. Evaluator聚合 → FinalEvaluation

        Args:
            paper: 待分析论文
            pdf_content: 已提取的PDF文本内容（可选）
            pdf_path: PDF文件路径（可选，优先于pdf_content使用原生分析）
            user_weights: 用户自定义评分权重
            user_preferences: 用户偏好设置

        Returns:
            Result[FinalEvaluation]: 管道执行结果
        """
        context = PipelineContext(
            paper_id=paper.id,
            current_stage=PipelineStage.READ,
        )

        logger.info(f"Starting pipeline for paper: {paper.id}")

        # Step 1: Reader → ReadingNote
        reading_result = await self._execute_reader_step(paper, pdf_content, pdf_path, context)
        if not reading_result.success:
            return Result.err(reading_result.error)

        context.reading_note = reading_result.value
        context.advance_to(PipelineStage.ANALYZE)

        # Step 2: Analyst → TechnicalAnalysis
        analysis_result = await self._execute_analyst_step(
            context.reading_note, context
        )
        if not analysis_result.success:
            return Result.err(analysis_result.error)

        context.technical_analysis = analysis_result.value
        context.advance_to(PipelineStage.CRITIQUE)

        # Step 3: [可选] Critic → CriticReport
        critic_report: Optional[CriticReport] = None
        if self._should_trigger_critic(context.technical_analysis):
            critic_result = await self._execute_critic_step(
                context.technical_analysis, context
            )
            if critic_result.success:
                critic_report = critic_result.value
                context.critic_report = critic_report

        context.advance_to(PipelineStage.EVALUATE)

        # Step 4: Evaluator → FinalEvaluation
        eval_result = await self._execute_evaluator_step(
            context.technical_analysis,
            critic_report,
            user_weights,
            user_preferences,
            context,
        )
        if not eval_result.success:
            return Result.err(eval_result.error)

        context.final_evaluation = eval_result.value

        # 保存上下文供外部访问（用于获取中间结果）
        self._last_context = context

        logger.info(
            f"Pipeline completed for paper: {paper.id}, "
            f"score: {context.final_evaluation.final_score}"
        )

        return Result.ok(context.final_evaluation)

    async def _execute_reader_step(
        self,
        paper: Paper,
        pdf_content: Optional[str],
        pdf_path: Optional[str],
        context: PipelineContext,
    ) -> Result[ReadingNote]:
        """执行Reader步骤

        优先级：pdf_path > pdf_content > abstract
        - pdf_path: 使用原生PDF分析（最佳质量）
        - pdf_content: 使用已提取的文本
        - 否则: 仅使用摘要
        """
        execution = StepExecution(
            stage=PipelineStage.READ,
            started_at=datetime.now(),
        )

        try:
            reader = self._get_reader()

            # 选择读取方法
            if pdf_path:
                logger.info(f"Using native PDF analysis for paper {paper.id}")
                reading_note = await asyncio.wait_for(
                    reader.read_pdf_to_note(paper, pdf_path),
                    timeout=self.config.stage_timeout * 2,  # PDF分析需要更长时间
                )
            else:
                reading_note = await asyncio.wait_for(
                    reader.read_to_note(paper, pdf_content),
                    timeout=self.config.stage_timeout,
                )

            execution.completed_at = datetime.now()
            execution.result = StepResult.SUCCESS
            execution.output_type = "ReadingNote"
            self._record_execution(execution)

            return Result.ok(reading_note)

        except asyncio.TimeoutError:
            execution.completed_at = datetime.now()
            execution.result = StepResult.FAILED
            execution.error_message = "Reader step timed out"
            self._record_execution(execution)

            error = self.error_handler.create_error(
                category=ErrorCategory.TIMEOUT_ERROR,
                message=f"Reader timed out for paper {paper.id}",
                agent_id="reader",
                task_id=context.paper_id,
            )
            context.record_error(PipelineStage.READ, str(error.message), False)
            return Result.err(error)

        except Exception as e:
            execution.completed_at = datetime.now()
            execution.result = StepResult.FAILED
            execution.error_message = str(e)
            self._record_execution(execution)

            error = self.error_handler.create_error(
                category=ErrorCategory.AGENT_ERROR,
                message=f"Reader failed: {e}",
                agent_id="reader",
                task_id=context.paper_id,
                exception=e,
            )
            context.record_error(PipelineStage.READ, str(e), True)
            return Result.err(error)

    async def _execute_analyst_step(
        self,
        reading_note: ReadingNote,
        context: PipelineContext,
    ) -> Result[TechnicalAnalysis]:
        """执行Analyst步骤"""
        execution = StepExecution(
            stage=PipelineStage.ANALYZE,
            started_at=datetime.now(),
        )

        try:
            analyst = self._get_analyst()
            analysis = await asyncio.wait_for(
                analyst.analyze_from_note(reading_note),
                timeout=self.config.stage_timeout,
            )

            execution.completed_at = datetime.now()
            execution.result = StepResult.SUCCESS
            execution.output_type = "TechnicalAnalysis"
            self._record_execution(execution)

            return Result.ok(analysis)

        except asyncio.TimeoutError:
            execution.completed_at = datetime.now()
            execution.result = StepResult.FAILED
            execution.error_message = "Analyst step timed out"
            self._record_execution(execution)

            error = self.error_handler.create_error(
                category=ErrorCategory.TIMEOUT_ERROR,
                message=f"Analyst timed out for paper {context.paper_id}",
                agent_id="analyst",
                task_id=context.paper_id,
            )
            return Result.err(error)

        except Exception as e:
            execution.completed_at = datetime.now()
            execution.result = StepResult.FAILED
            execution.error_message = str(e)
            self._record_execution(execution)

            error = self.error_handler.create_error(
                category=ErrorCategory.AGENT_ERROR,
                message=f"Analyst failed: {e}",
                agent_id="analyst",
                task_id=context.paper_id,
                exception=e,
            )
            return Result.err(error)

    def _should_trigger_critic(self, analysis: TechnicalAnalysis) -> bool:
        """判断是否应该触发Critic评审

        触发逻辑（按优先级）：
        1. 低置信度（< critic_threshold）→ 强制触发（忽略enable_critic设置）
        2. 分析自己标记需要评审 → 强制触发
        3. enable_critic=True → 可选触发

        设计原则：质量门控不可绕过，低置信度必须经过Critic验证。
        """
        # 低置信度强制触发（质量门控，不可绕过）
        if analysis.analysis_confidence < self.config.critic_threshold:
            logger.info(
                f"Critic triggered: low confidence ({analysis.analysis_confidence:.2f} < {self.config.critic_threshold})"
            )
            return True

        # 分析自己标记需要评审（强制触发）
        if analysis.needs_critic_review:
            logger.info("Critic triggered: needs_critic_review flag is set")
            return True

        # 可选触发（由配置控制）
        if self.config.enable_critic:
            logger.debug("Critic triggered: enable_critic=True (optional)")
            return True

        return False

    async def _execute_critic_step(
        self,
        analysis: TechnicalAnalysis,
        context: PipelineContext,
    ) -> Result[CriticReport]:
        """执行Critic步骤"""
        execution = StepExecution(
            stage=PipelineStage.CRITIQUE,
            started_at=datetime.now(),
        )

        try:
            critic = self._get_critic()
            # 调用Critic的v2接口
            report = await asyncio.wait_for(
                critic.review_analysis_v2(analysis),
                timeout=self.config.stage_timeout,
            )

            execution.completed_at = datetime.now()
            execution.result = StepResult.SUCCESS
            execution.output_type = "CriticReport"
            self._record_execution(execution)

            return Result.ok(report)

        except asyncio.TimeoutError:
            execution.completed_at = datetime.now()
            execution.result = StepResult.SKIPPED
            execution.error_message = "Critic step timed out, skipping"
            self._record_execution(execution)

            # Critic超时不算致命错误，可以继续
            context.warnings.append("Critic review skipped due to timeout")
            return Result.ok(None)

        except AttributeError:
            # Critic可能没有v2接口，跳过
            execution.completed_at = datetime.now()
            execution.result = StepResult.SKIPPED
            execution.error_message = "Critic v2 interface not available"
            self._record_execution(execution)

            return Result.ok(None)

        except Exception as e:
            execution.completed_at = datetime.now()
            execution.result = StepResult.SKIPPED
            execution.error_message = str(e)
            self._record_execution(execution)

            context.warnings.append(f"Critic review failed: {e}")
            return Result.ok(None)

    async def _execute_evaluator_step(
        self,
        analysis: TechnicalAnalysis,
        critic_report: Optional[CriticReport],
        user_weights: Optional[dict[str, float]],
        user_preferences: Optional[dict[str, Any]],
        context: PipelineContext,
    ) -> Result[FinalEvaluation]:
        """执行Evaluator步骤"""
        execution = StepExecution(
            stage=PipelineStage.EVALUATE,
            started_at=datetime.now(),
        )

        try:
            evaluator = self._get_evaluator()
            evaluation = evaluator.aggregate_evaluation(
                analysis=analysis,
                critic_report=critic_report,
                user_weights=user_weights,
                user_preferences=user_preferences,
            )

            execution.completed_at = datetime.now()
            execution.result = StepResult.SUCCESS
            execution.output_type = "FinalEvaluation"
            self._record_execution(execution)

            return Result.ok(evaluation)

        except Exception as e:
            execution.completed_at = datetime.now()
            execution.result = StepResult.FAILED
            execution.error_message = str(e)
            self._record_execution(execution)

            error = self.error_handler.create_error(
                category=ErrorCategory.AGENT_ERROR,
                message=f"Evaluator failed: {e}",
                agent_id="evaluator",
                task_id=context.paper_id,
                exception=e,
            )
            return Result.err(error)

    async def execute_batch(
        self,
        papers: list[Paper],
        pdf_contents: Optional[dict[str, str]] = None,
        user_weights: Optional[dict[str, float]] = None,
        user_preferences: Optional[dict[str, Any]] = None,
    ) -> list[Result[FinalEvaluation]]:
        """批量执行管道

        使用信号量控制并行度。
        """
        semaphore = asyncio.Semaphore(self.config.max_parallel)
        pdf_contents = pdf_contents or {}

        async def process_paper(paper: Paper) -> Result[FinalEvaluation]:
            async with semaphore:
                pdf_content = pdf_contents.get(paper.id)
                return await self.execute(
                    paper=paper,
                    pdf_content=pdf_content,
                    user_weights=user_weights,
                    user_preferences=user_preferences,
                )

        results = await asyncio.gather(
            *[process_paper(p) for p in papers],
            return_exceptions=True,
        )

        # 处理异常
        processed_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                error = self.error_handler.create_error(
                    category=ErrorCategory.WORKFLOW_ERROR,
                    message=str(result),
                    task_id=papers[i].id,
                    exception=result,
                )
                processed_results.append(Result.err(error))
            else:
                processed_results.append(result)

        return processed_results

    def get_execution_stats(self) -> dict[str, Any]:
        """获取执行统计"""
        if not self._executions:
            return {"total_steps": 0}

        success_count = sum(1 for e in self._executions if e.result == StepResult.SUCCESS)
        failed_count = sum(1 for e in self._executions if e.result == StepResult.FAILED)
        skipped_count = sum(1 for e in self._executions if e.result == StepResult.SKIPPED)

        avg_duration = sum(e.duration_ms for e in self._executions) / len(self._executions)

        return {
            "total_steps": len(self._executions),
            "success_count": success_count,
            "failed_count": failed_count,
            "skipped_count": skipped_count,
            "success_rate": success_count / len(self._executions),
            "average_duration_ms": avg_duration,
            "by_stage": {
                stage.value: {
                    "count": sum(1 for e in self._executions if e.stage == stage),
                    "avg_duration_ms": sum(
                        e.duration_ms for e in self._executions if e.stage == stage
                    ) / max(1, sum(1 for e in self._executions if e.stage == stage)),
                }
                for stage in PipelineStage
            },
        }


# =============================================================================
# 全局管道实例
# =============================================================================

_pipeline: Optional[PaperAnalysisPipeline] = None


def get_pipeline(config: Optional[PipelineConfig] = None) -> PaperAnalysisPipeline:
    """获取全局管道实例"""
    global _pipeline
    if _pipeline is None or config is not None:
        _pipeline = PaperAnalysisPipeline(config)
    return _pipeline


async def analyze_paper(
    paper: Paper,
    pdf_content: Optional[str] = None,
    user_weights: Optional[dict[str, float]] = None,
    user_preferences: Optional[dict[str, Any]] = None,
) -> Result[FinalEvaluation]:
    """便捷函数：分析单篇论文"""
    pipeline = get_pipeline()
    return await pipeline.execute(
        paper=paper,
        pdf_content=pdf_content,
        user_weights=user_weights,
        user_preferences=user_preferences,
    )
