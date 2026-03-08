"""单向数据流管道 (v2.0)

实现Agent间的单向数据流，确保：
1. 数据只能单向流动（Reader → Analyst → Critic → Evaluator）
2. 类型安全的数据传递
3. 自动质量门控
4. 错误处理和恢复
5. DB 持久化 + SSE 进度回调
"""

import json
import sqlite3
import uuid
from pathlib import Path
from datetime import datetime
from typing import Any, Optional, Callable, Awaitable
from enum import Enum
from dataclasses import dataclass, field
import asyncio
import time
import logging

from src.models.paper import Paper
from src.models.contracts import (
    ReadingNote,
    TechnicalAnalysis,
    CriticReport,
    FinalEvaluation,
    Recommendation,
    PipelineStage,
    PipelineContext,
    RecommendationLevel,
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
# 进度回调类型
# =============================================================================

# progress_callback(event_type, data) — 用于 SSE 流式推送
ProgressCallback = Callable[[str, dict], Awaitable[None]]


def _json_serializer(obj):
    """JSON 序列化器，处理 datetime/Enum/Pydantic"""
    if hasattr(obj, 'isoformat'):
        return obj.isoformat()
    if hasattr(obj, 'value') and isinstance(obj, Enum):
        return obj.value
    if hasattr(obj, 'model_dump'):
        return obj.model_dump()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


# =============================================================================
# 管道配置
# =============================================================================

@dataclass
class PipelineConfig:
    """管道配置"""
    # Triage 配置
    enable_triage: bool = True
    triage_threshold: float = 0.4
    # 是否启用Critic（可选步骤）
    enable_critic: bool = True
    # Critic触发阈值（低于此置信度时触发）
    critic_threshold: float = 0.7
    # 推荐配置
    enable_recommendation: bool = True
    # 是否启用质量门控（Agent-as-a-Judge）
    enable_quality_gates: bool = True
    # Reflexion 自我改进
    enable_reflexion: bool = True
    reflexion_max_rounds: int = 2
    # Collaboration — 高分论文多 agent 讨论
    enable_collaboration: bool = True
    collaboration_score_threshold: float = 8.0
    # SPECTER2 相似度在 Triage 中的权重
    specter_similarity_weight: float = 0.4
    # 超时设置（秒）—— 代理 API 延迟较高，需要更长超时
    stage_timeout: float = 300.0
    # 最大重试次数
    max_retries: int = 2
    # 并行处理数
    max_parallel: int = 2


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
        db=None,
        reader=None,
        analyst=None,
        critic=None,
        evaluator=None,
    ):
        self.config = config or PipelineConfig()
        self.error_handler = error_handler or get_error_handler()
        self.db = db  # DatabaseService — 可选，有则持久化

        # Agent引用（可外部注入，否则延迟加载）
        self._reader = reader
        self._analyst = analyst
        self._critic = critic
        self._evaluator = evaluator
        self._recommender = None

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

    def _load_stage_config(self, stage_key: str):
        """从DB加载该阶段的LLM配置，返回AgentConfig"""
        from src.agents.base import AgentConfig
        if not self.db:
            return AgentConfig()
        try:
            config = self.db.get_analysis_stage_config(stage_key)
            if config:
                return AgentConfig(
                    provider_id=config.get("provider_id") or None,
                    model_id=config.get("model_id") or None,
                    llm_max_tokens=config.get("max_tokens") or None,
                    llm_temperature=config.get("temperature") or None,
                )
        except Exception as e:
            logger.warning(f"Failed to load stage config for {stage_key}: {e}")
        return AgentConfig()

    def _get_reader(self):
        if self._reader is None:
            from src.agents.reader import ReaderAgent
            self._reader = ReaderAgent(config=self._load_stage_config("read"))
        return self._reader

    def _get_analyst(self):
        if self._analyst is None:
            from src.agents.analyst import AnalystAgent
            self._analyst = AnalystAgent(config=self._load_stage_config("analyze"))
        return self._analyst

    def _get_critic(self):
        if self._critic is None:
            from src.agents.critic import CriticAgent
            self._critic = CriticAgent(config=self._load_stage_config("critique"))
        return self._critic

    @staticmethod
    def _drain_agent_tool_calls(agent) -> list[dict]:
        """从 agent 提取并清空 tool call 历史"""
        if agent is None or not hasattr(agent, '_last_tool_calls'):
            return []
        calls = list(agent._last_tool_calls)
        agent._last_tool_calls.clear()
        return calls

    def _get_evaluator(self):
        if self._evaluator is None:
            from src.agents.evaluator import EvaluatorAgent
            self._evaluator = EvaluatorAgent()
        return self._evaluator

    def _get_recommender(self):
        if self._recommender is None:
            from src.agents.recommender import RecommenderAgent
            self._recommender = RecommenderAgent()
        return self._recommender

    async def execute(
        self,
        paper: Paper,
        pdf_content: Optional[str] = None,
        pdf_path: Optional[str] = None,
        user_weights: Optional[dict[str, float]] = None,
        user_preferences: Optional[dict[str, Any]] = None,
        progress_callback: Optional[ProgressCallback] = None,
        complexity: str = "standard",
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
            progress_callback: SSE 进度回调 (event_type, data)

        Returns:
            Result[FinalEvaluation]: 管道执行结果
        """
        run_id = str(uuid.uuid4())
        # Complexity 级别决定管道行为
        # quick: 跳过 Critic + Reflexion，仅 Read → Analyze → Evaluate → Recommend
        # standard: 完整管道
        # deep/research: 完整管道 + 更多 Reflexion 轮数
        skip_critic = complexity == "quick"
        if complexity == "quick":
            self.config.enable_critic = False
            self.config.enable_reflexion = False
        elif complexity in ("deep", "research"):
            self.config.enable_critic = True
            self.config.enable_reflexion = True
            self.config.reflexion_max_rounds = 3 if complexity == "research" else 2

        stages = ["read", "analyze"]
        if not skip_critic:
            stages.append("critique")
        stages.append("evaluate")
        if self.config.enable_recommendation:
            stages.append("recommend")
        total_stages = len(stages)

        context = PipelineContext(
            paper_id=paper.id,
            current_stage=PipelineStage.READ,
        )

        pdf_content = (pdf_content or "").strip() or None
        if isinstance(pdf_path, Path):
            pdf_path = str(pdf_path)
        pdf_path = pdf_path or None

        if not pdf_path and not pdf_content and self.db and hasattr(self.db, "get_paper"):
            try:
                row = self.db.get_paper(paper.id)
            except Exception as e:
                logger.warning(f"Failed to load paper {paper.id} from DB: {e}")
                row = None
            if row:
                pdf_content = (row.get("full_text") or "").strip() or None
                pdf_path = row.get("pdf_local_path") or None

        async def _notify(event_type: str, data: dict):
            if progress_callback:
                try:
                    await progress_callback(event_type, data)
                except Exception as e:
                    logger.warning(f"Progress callback error: {e}")

        logger.info(f"Starting pipeline for paper: {paper.id} (run={run_id})")

        # DB: 创建 pipeline_runs 记录
        self._persist_run_start(run_id, paper.id, total_stages, complexity)

        # Step 1: Reader → ReadingNote
        await _notify("stage_started", {"stage": "read", "index": 0, "total": total_stages})
        _t0 = time.monotonic()
        reading_result = await self._execute_reader_step(paper, pdf_content, pdf_path, context)

        if not reading_result.success:
            await _notify("stage_failed", {"stage": "read", "error": str(reading_result.error)})
            self._persist_run_end(run_id, "failed", error=str(reading_result.error))
            return Result.err(reading_result.error)

        _read_ms = int((time.monotonic() - _t0) * 1000)
        context.reading_note = reading_result.value
        context.advance_to(PipelineStage.ANALYZE)
        reader_tc = self._drain_agent_tool_calls(self._reader)
        self._persist_stage_trace(run_id, paper.id, "read", reading_result.value, tool_calls=reader_tc, duration_ms=_read_ms)
        await _notify("stage_completed", {"stage": "read", "index": 0, "total": total_stages, "duration_ms": _read_ms})

        # Step 2: Analyst → TechnicalAnalysis
        await _notify("stage_started", {"stage": "analyze", "index": 1, "total": total_stages})
        _t0 = time.monotonic()

        # 收集上下文：KB已分析论文 + 用户偏好
        kb_context = await self._gather_kb_context(paper, context.reading_note)
        preference_context = await self._gather_preference_context()

        analysis_result = await self._execute_analyst_step(
            context.reading_note, context,
            kb_context=kb_context,
            preference_context=preference_context,
        )

        if not analysis_result.success:
            await _notify("stage_failed", {"stage": "analyze", "error": str(analysis_result.error)})
            self._persist_run_end(run_id, "failed", error=str(analysis_result.error), stages_completed=1)
            return Result.err(analysis_result.error)

        _analyze_ms = int((time.monotonic() - _t0) * 1000)
        context.technical_analysis = analysis_result.value
        context.advance_to(PipelineStage.CRITIQUE)
        analyst_tc = self._drain_agent_tool_calls(self._analyst)
        self._persist_stage_trace(run_id, paper.id, "analyze", analysis_result.value, tool_calls=analyst_tc, duration_ms=_analyze_ms)
        await _notify("stage_completed", {"stage": "analyze", "index": 1, "total": total_stages, "duration_ms": _analyze_ms})

        # Step 3: [可选] Critic → CriticReport
        critic_report: Optional[CriticReport] = None
        if not skip_critic and self._should_trigger_critic(context.technical_analysis):
            critique_idx = stages.index("critique")
            await _notify("stage_started", {"stage": "critique", "index": critique_idx, "total": total_stages})
            _t0 = time.monotonic()
            critic_result = await self._execute_critic_step(
                context.technical_analysis, context
            )
            _critique_ms = int((time.monotonic() - _t0) * 1000)
            if critic_result.success and critic_result.value is not None:
                critic_report = critic_result.value
                context.critic_report = critic_report
                critic_tc = self._drain_agent_tool_calls(self._critic)
                self._persist_stage_trace(run_id, paper.id, "critique", critic_report, tool_calls=critic_tc, duration_ms=_critique_ms)
            await _notify("stage_completed", {"stage": "critique", "index": critique_idx, "total": total_stages, "duration_ms": _critique_ms})
        else:
            if "critique" in stages:
                await _notify("stage_skipped", {"stage": "critique", "index": stages.index("critique"), "total": total_stages})

        context.advance_to(PipelineStage.EVALUATE)

        # Step 4: Evaluator → FinalEvaluation
        eval_idx = stages.index("evaluate")
        await _notify("stage_started", {"stage": "evaluate", "index": eval_idx, "total": total_stages})
        _t0 = time.monotonic()
        eval_result = await self._execute_evaluator_step(
            context.technical_analysis,
            critic_report,
            user_weights,
            user_preferences,
            context,
        )

        if not eval_result.success:
            await _notify("stage_failed", {"stage": "evaluate", "error": str(eval_result.error)})
            self._persist_run_end(run_id, "failed", error=str(eval_result.error), stages_completed=eval_idx)
            return Result.err(eval_result.error)

        _eval_ms = int((time.monotonic() - _t0) * 1000)
        context.final_evaluation = eval_result.value
        self._persist_stage_trace(run_id, paper.id, "evaluate", eval_result.value, duration_ms=_eval_ms)
        await _notify("stage_completed", {"stage": "evaluate", "index": eval_idx, "total": total_stages, "duration_ms": _eval_ms})

        # Step 5: [可选] Recommender → Recommendation
        if self.config.enable_recommendation:
            recommend_index = stages.index("recommend")
            await _notify("stage_started", {"stage": "recommend", "index": recommend_index, "total": total_stages})
            _t0 = time.monotonic()
            rec_result = await self._execute_recommender_step(paper, context)
            _rec_ms = int((time.monotonic() - _t0) * 1000)
            if rec_result.success and rec_result.value is not None:
                context.recommendation = rec_result.value
                self._persist_stage_trace(run_id, paper.id, "recommend", rec_result.value, duration_ms=_rec_ms)
            await _notify("stage_completed", {"stage": "recommend", "index": recommend_index, "total": total_stages, "duration_ms": _rec_ms})

        # 保存上下文供外部访问
        self._last_context = context

        # DB: 持久化完整结果到 papers 表
        stages_completed = len(stages)
        self._persist_analysis_result(paper.id, context)
        self._persist_run_end(run_id, "completed", stages_completed=stages_completed)

        # KB: 存储 insights
        await self._store_insights_to_kb(paper, context)

        # SPECTER2: 预获取 embedding（缓存供推荐系统使用）
        await self._prefetch_embedding(paper.id)

        logger.info(
            f"Pipeline completed for paper: {paper.id}, "
            f"score: {context.final_evaluation.final_score}"
        )

        await _notify("completed", {
            "paper_id": paper.id,
            "run_id": run_id,
            "score": context.final_evaluation.final_score,
            "recommendation": context.final_evaluation.recommendation.value,
        })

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

        # Full text is required; abstract-only analysis is not allowed.
        normalized_content = (pdf_content or "").strip()
        normalized_path: Optional[str] = None

        if pdf_path:
            try:
                path_obj = Path(pdf_path)
                if path_obj.exists():
                    normalized_path = str(path_obj)
                else:
                    logger.warning(f"PDF path not found for paper {paper.id}: {pdf_path}")
            except Exception as e:
                logger.warning(f"Invalid PDF path for paper {paper.id}: {e}")

        if not normalized_path and not normalized_content:
            execution.completed_at = datetime.now()
            execution.result = StepResult.FAILED
            execution.error_message = "Missing full text"
            self._record_execution(execution)

            error = self.error_handler.create_error(
                category=ErrorCategory.MISSING_DATA,
                message=f"Full text required for paper {paper.id}. Download the PDF before analysis.",
                agent_id="reader",
                task_id=context.paper_id,
            )
            context.record_error(PipelineStage.READ, str(error.message), False)
            return Result.err(error)

        try:
            reader = self._get_reader()

            # 重置工具会话计数器（防止跨论文累积导致工具调用被拒绝）
            from src.services.tools import get_tool_executor
            get_tool_executor().start_session(agent_role="reader")

            # 选择读取方法
            if normalized_path:
                logger.info(f"Using native PDF analysis for paper {paper.id}")
                reading_note = await asyncio.wait_for(
                    reader.read_pdf_to_note(paper, normalized_path),
                    timeout=self.config.stage_timeout * 2,  # PDF分析需要更长时间
                )
            else:
                reading_note = await asyncio.wait_for(
                    reader.read_to_note(paper, normalized_content),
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
        kb_context: str = "",
        preference_context: str = "",
    ) -> Result[TechnicalAnalysis]:
        """执行Analyst步骤"""
        execution = StepExecution(
            stage=PipelineStage.ANALYZE,
            started_at=datetime.now(),
        )

        try:
            analyst = self._get_analyst()

            # 重置工具会话计数器
            from src.services.tools import get_tool_executor
            get_tool_executor().start_session(agent_role="analyst")

            analysis = await asyncio.wait_for(
                analyst.analyze_from_note(
                    reading_note,
                    kb_context=kb_context,
                    preference_context=preference_context,
                ),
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

    async def _gather_kb_context(self, paper: Paper, reading_note: Optional[ReadingNote]) -> str:
        """从KB查询相关已分析论文 — 轻量种子，Agent通过tool call自行深入查询"""
        try:
            from src.services.knowledge_base import get_knowledge_base_service
            kb = get_knowledge_base_service()

            # 查找 "Paper Insights" 知识库
            insights_kb = kb.db.get_knowledge_base_by_name("Paper Insights")
            if not insights_kb:
                return ""

            query = paper.title[:100]
            if reading_note and reading_note.problem_statement:
                query += " " + reading_note.problem_statement[:100]

            results = await kb.search(insights_kb["id"], query, top_k=2)
            if not results:
                return ""

            parts = ["以下是知识库中已分析的相关论文（概要，可通过工具查询更多细节）："]
            for r in results[:2]:
                content = r.get("content", "")[:200]
                score = r.get("score", 0)
                parts.append(f"- [相关度{score:.2f}] {content}")

            return "\n".join(parts)
        except Exception as e:
            logger.warning(f"KB context gathering failed: {e}")
            return ""

    async def _gather_preference_context(self) -> str:
        """获取用户偏好上下文"""
        if not self.db:
            return ""
        try:
            from src.services.preference_manager import PreferenceManager
            pref_mgr = PreferenceManager(self.db)
            return await pref_mgr.get_preference_context()
        except Exception as e:
            logger.debug(f"Preference context gathering skipped: {e}")
            return ""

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

            # 重置工具会话计数器
            from src.services.tools import get_tool_executor
            get_tool_executor().start_session(agent_role="critic")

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

    async def _execute_recommender_step(
        self,
        paper: Paper,
        context: PipelineContext,
    ) -> Result[Recommendation]:
        """执行 Recommender 步骤 — 生成个性化推荐理由

        非致命：超时或失败不中断管道，仅跳过推荐。
        """
        execution = StepExecution(
            stage=PipelineStage.RECOMMEND,
            started_at=datetime.now(),
        )

        try:
            recommender = self._get_recommender()

            # 构建分析摘要
            analysis_summary = ""
            if context.reading_note:
                analysis_summary += context.reading_note.problem_statement[:500]
            if context.technical_analysis:
                analysis_summary += "\n" + context.technical_analysis.technical_depth[:1000]

            # 获取用户偏好上下文
            preference_context = ""
            if self.db:
                try:
                    from src.services.preference_manager import PreferenceManager
                    pref_mgr = PreferenceManager(self.db)
                    preference_context = await pref_mgr.get_preference_context()
                except Exception as e:
                    logger.warning(f"Failed to get preference context for recommender: {e}")

            # 从 KB 搜索相关论文
            related_papers = []
            try:
                from src.services.knowledge_base import get_knowledge_base_service
                kb = get_knowledge_base_service()
                query = paper.title[:100]
                if context.reading_note:
                    query += " " + context.reading_note.problem_statement[:100]
                results = await kb.search_paper_insights(query, top_k=5)
                if results:
                    related_papers = [
                        {
                            "title": r.get("title", ""),
                            "id": r.get("paper_id", ""),
                            "score": r.get("score", 0),
                            "similarity": r.get("similarity", 0),
                        }
                        for r in results
                    ]
            except Exception as e:
                logger.debug(f"KB search for recommender failed: {e}")

            recommendation = await asyncio.wait_for(
                recommender.generate_recommendation(
                    paper_id=paper.id,
                    paper_title=paper.title,
                    final_score=context.final_evaluation.final_score,
                    analysis_summary=analysis_summary,
                    preference_context=preference_context,
                    related_papers=related_papers,
                ),
                timeout=self.config.stage_timeout,
            )

            execution.completed_at = datetime.now()
            execution.result = StepResult.SUCCESS
            execution.output_type = "Recommendation"
            self._record_execution(execution)

            return Result.ok(recommendation)

        except asyncio.TimeoutError:
            execution.completed_at = datetime.now()
            execution.result = StepResult.SKIPPED
            execution.error_message = "Recommender timed out"
            self._record_execution(execution)
            context.warnings.append("Recommendation skipped due to timeout")
            return Result.ok(None)

        except Exception as e:
            execution.completed_at = datetime.now()
            execution.result = StepResult.SKIPPED
            execution.error_message = str(e)
            self._record_execution(execution)
            context.warnings.append(f"Recommendation failed: {e}")
            return Result.ok(None)

    # =========================================================================
    # DB 持久化方法
    # =========================================================================

    def _get_db_path(self) -> Optional[str]:
        """获取数据库路径"""
        if self.db and hasattr(self.db, 'db_path'):
            return self.db.db_path
        return None

    def _persist_run_start(self, run_id: str, paper_id: str, total_stages: int, complexity: str = "standard"):
        """创建 pipeline_runs 记录"""
        db_path = self._get_db_path()
        if not db_path:
            return
        try:
            now = datetime.now().isoformat()
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    """INSERT INTO pipeline_runs
                       (id, paper_id, complexity, status, stages_completed, stages_total, started_at, created_at)
                       VALUES (?, ?, ?, 'running', 0, ?, ?, ?)""",
                    (run_id, paper_id, complexity, total_stages, now, now),
                )
                conn.commit()
        except Exception as e:
            logger.warning(f"Failed to persist run start: {e}")

    def _persist_run_end(self, run_id: str, status: str, error: Optional[str] = None,
                         stages_completed: int = 0):
        """更新 pipeline_runs 状态"""
        db_path = self._get_db_path()
        if not db_path:
            return
        try:
            now = datetime.now().isoformat()
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    """UPDATE pipeline_runs
                       SET status = ?, completed_at = ?, error = ?,
                           stages_completed = ?,
                           total_duration_ms = CAST(
                               (julianday(?) - julianday(started_at)) * 86400000 AS INTEGER
                           )
                       WHERE id = ?""",
                    (status, now, error, stages_completed, now, run_id),
                )
                conn.commit()
        except Exception as e:
            logger.warning(f"Failed to persist run end: {e}")

    def _persist_stage_trace(self, run_id: str, paper_id: str, stage_key: str,
                             output: Any, tool_calls: list[dict] | None = None,
                             duration_ms: int = 0):
        """写入 pipeline_stage_traces"""
        db_path = self._get_db_path()
        if not db_path:
            return
        try:
            trace_id = str(uuid.uuid4())
            now = datetime.now().isoformat()

            # 生成输出摘要
            if hasattr(output, 'model_dump'):
                dump = output.model_dump()
                output_summary = json.dumps(dump, ensure_ascii=False, default=_json_serializer)[:1000]
            else:
                output_summary = str(output)[:1000]

            # 序列化 tool calls
            tc_json = json.dumps(tool_calls or [], ensure_ascii=False, default=str)

            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    """INSERT INTO pipeline_stage_traces
                       (id, run_id, paper_id, stage_key, stage_name, agent_role,
                        status, output_summary, tool_calls_json, duration_ms, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, 'completed', ?, ?, ?, ?)""",
                    (trace_id, run_id, paper_id, stage_key, stage_key, stage_key,
                     output_summary, tc_json, duration_ms, now),
                )
                conn.commit()
        except Exception as e:
            logger.warning(f"Failed to persist stage trace for {stage_key}: {e}")

    def _persist_analysis_result(self, paper_id: str, context: PipelineContext):
        """将完整结构化结果持久化到 papers.analysis"""
        if not self.db:
            return
        try:
            evaluation = context.final_evaluation
            analysis = context.technical_analysis

            # 构建完整结构化 JSON
            structured = {}

            # 完整契约数据
            if context.reading_note:
                structured["reading_note"] = context.reading_note.model_dump()
            if analysis:
                structured["technical_analysis"] = analysis.model_dump()
            if context.critic_report:
                structured["critic_report"] = context.critic_report.model_dump()
            if evaluation:
                structured["evaluation"] = evaluation.model_dump()
            if context.recommendation:
                structured["recommendation_detail"] = context.recommendation.model_dump()

            # 生成前端兼容的扁平字段（安全合并：不覆盖已有的嵌套契约 key）
            flat = self._generate_flat_fields(context)
            for k, v in flat.items():
                if k not in structured:
                    structured[k] = v

            # 持久化
            # 优先使用 Recommender 的个性化推荐级别，退化到 Evaluator 的纯数学推荐
            if context.recommendation and context.recommendation.level:
                recommendation_str = context.recommendation.level.value
            elif evaluation:
                recommendation_str = evaluation.recommendation.value
            else:
                recommendation_str = "optional"
            score = evaluation.final_score if evaluation else 0.0

            self.db.update_paper_analysis(
                paper_id=paper_id,
                analysis=structured,
                score=score,
                recommendation=recommendation_str,
            )
            logger.info(f"Persisted analysis for paper {paper_id}: score={score}, rec={recommendation_str}")

        except Exception as e:
            logger.error(f"Failed to persist analysis result for {paper_id}: {e}", exc_info=True)

    def _generate_flat_fields(self, context: PipelineContext) -> dict:
        """从结构化契约数据生成前端兼容的扁平字段

        PaperAnalysisView.vue 期望的字段：
        - summary, technical_analysis, methodology, key_findings
        - strengths, weaknesses, novelty_assessment, open_questions
        - innovation_score, rigor_score, clarity_score, impact_score
        """
        flat: dict[str, Any] = {}
        note = context.reading_note
        analysis = context.technical_analysis
        critic = context.critic_report
        evaluation = context.final_evaluation

        # 从 ReadingNote 提取
        if note:
            flat["summary"] = note.problem_statement
            flat["methodology"] = note.methodology.description if note.methodology else ""
            flat["key_findings"] = [c.claim for c in note.main_contributions]
            flat["research_questions"] = note.problem_statement
            flat["core_contributions"] = [c.claim for c in note.main_contributions]

        # 从 TechnicalAnalysis 提取
        if analysis:
            flat["technical_analysis_text"] = analysis.technical_depth
            flat["novelty_assessment"] = analysis.innovation.novelty_description
            flat["strengths"] = analysis.key_insights
            flat["weaknesses"] = analysis.potential_issues

            # 评分（从 aggregated_scores 或原始 scores）
            if evaluation and evaluation.aggregated_scores:
                for dim, agg in evaluation.aggregated_scores.items():
                    flat[f"{dim}_score"] = agg.final_score
            else:
                for dim, score in analysis.scores.items():
                    flat[f"{dim}_score"] = score.score

        # 从 CriticReport 提取
        if critic:
            flat["open_questions"] = critic.major_concerns + [
                f"[{i.severity.value}] {i.description}"
                for i in critic.issues[:3]
            ]
        elif analysis:
            flat["open_questions"] = analysis.potential_issues

        # 从 FinalEvaluation 提取
        if evaluation:
            flat["review"] = (
                f"Score: {evaluation.final_score}/10 — "
                f"Recommendation: {evaluation.recommendation.value}"
            )

        return flat

    async def _store_insights_to_kb(self, paper: Paper, context: PipelineContext):
        """将分析 insights 存入知识库"""
        try:
            from src.services.knowledge_base import get_knowledge_base_service
            kb_service = get_knowledge_base_service()

            evaluation = context.final_evaluation
            if not evaluation:
                return

            # 构建 evaluation dict for KB
            compared_to_titles = []
            key_insights = []
            if context.technical_analysis:
                for comp in context.technical_analysis.compared_to[:5]:
                    if isinstance(comp, dict) and comp.get("title"):
                        compared_to_titles.append(comp["title"])
                key_insights = context.technical_analysis.key_insights[:5]

            eval_dict = {
                "scores": {dim: agg.final_score for dim, agg in evaluation.aggregated_scores.items()},
                "final_score": evaluation.final_score,
                "recommendation": evaluation.recommendation.value,
                "summary": context.reading_note.problem_statement if context.reading_note else "",
                "compared_to": compared_to_titles,
                "key_insights": key_insights,
            }

            reading_note_text = ""
            if context.reading_note:
                reading_note_text = context.reading_note.problem_statement

            analysis_text = ""
            if context.technical_analysis:
                analysis_text = context.technical_analysis.technical_depth[:2000]

            critic_text = ""
            if context.critic_report:
                critic_text = "; ".join(context.critic_report.major_concerns[:3])

            item_id = await kb_service.store_paper_insights(
                paper_id=paper.id,
                title=paper.title,
                evaluation=eval_dict,
                reading_note=reading_note_text,
                analysis=analysis_text,
                critic_report=critic_text,
            )
            if item_id:
                logger.info(f"Paper insights stored to KB: paper={paper.id}")
        except Exception as e:
            logger.warning(f"Failed to store insights to KB: {e}")

    async def _prefetch_embedding(self, paper_id: str):
        """分析完成后预获取 SPECTER2 embedding，缓存到 DB 供推荐系统使用"""
        try:
            from src.services.specter_service import SpecterService
            if not self.db:
                return
            specter = SpecterService(self.db)
            emb = await specter.get_embedding(paper_id)
            if emb:
                logger.info(f"SPECTER2 embedding cached for paper: {paper_id}")
        except Exception as e:
            logger.debug(f"Failed to prefetch SPECTER2 embedding for {paper_id}: {e}")

    # =========================================================================
    # 批量执行
    # =========================================================================

    async def execute_batch(
        self,
        papers: list[Paper],
        pdf_contents: Optional[dict[str, str]] = None,
        pdf_paths: Optional[dict[str, str]] = None,
        user_weights: Optional[dict[str, float]] = None,
        user_preferences: Optional[dict[str, Any]] = None,
    ) -> list[Result[FinalEvaluation]]:
        """批量执行管道

        使用信号量控制并行度。
        """
        semaphore = asyncio.Semaphore(self.config.max_parallel)
        pdf_contents = pdf_contents or {}
        pdf_paths = pdf_paths or {}

        async def process_paper(paper: Paper, index: int) -> Result[FinalEvaluation]:
            # 批量分析时在论文间加入冷却延迟，避免触发 API 限速 / 熔断器
            if index > 0:
                await asyncio.sleep(5 * index)
            async with semaphore:
                pdf_content = pdf_contents.get(paper.id)
                pdf_path = pdf_paths.get(paper.id)
                return await self.execute(
                    paper=paper,
                    pdf_content=pdf_content,
                    pdf_path=pdf_path,
                    user_weights=user_weights,
                    user_preferences=user_preferences,
                )

        results = await asyncio.gather(
            *[process_paper(p, i) for i, p in enumerate(papers)],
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


def get_pipeline(config: Optional[PipelineConfig] = None, db=None) -> PaperAnalysisPipeline:
    """获取全局管道实例

    Args:
        config: 管道配置（传入时重新创建实例）
        db: DatabaseService 实例（用于持久化）
    """
    global _pipeline
    if _pipeline is None or config is not None:
        _pipeline = PaperAnalysisPipeline(config=config, db=db)
    elif db is not None and _pipeline.db is None:
        _pipeline.db = db
    return _pipeline


def get_runs(db, paper_id: Optional[str] = None, status: Optional[str] = None,
             limit: int = 20, offset: int = 0) -> list[dict]:
    """查询管道运行列表"""
    conditions = []
    params = []
    if paper_id:
        conditions.append("paper_id = ?")
        params.append(paper_id)
    if status:
        conditions.append("status = ?")
        params.append(status)
    where = " AND ".join(conditions) if conditions else "1=1"

    with sqlite3.connect(db.db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            f"SELECT * FROM pipeline_runs WHERE {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
            params + [limit, offset],
        ).fetchall()
    return [dict(r) for r in rows]


def get_run(db, run_id: str) -> Optional[dict]:
    """查询管道运行详情（含阶段追踪）"""
    with sqlite3.connect(db.db_path) as conn:
        conn.row_factory = sqlite3.Row
        run = conn.execute(
            "SELECT * FROM pipeline_runs WHERE id = ?", (run_id,)
        ).fetchone()
        if not run:
            return None
        run_dict = dict(run)
        traces = conn.execute(
            "SELECT * FROM pipeline_stage_traces WHERE run_id = ? ORDER BY created_at",
            (run_id,),
        ).fetchall()
        run_dict["traces"] = [dict(t) for t in traces]
    return run_dict
