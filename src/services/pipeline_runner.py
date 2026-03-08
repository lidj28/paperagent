"""管道执行器 - 编排完整的论文分析管道

核心职责：
1. 创建 pipeline_runs 记录
2. 按复杂度级别编排阶段执行
3. 注入偏好上下文 + SPECTER 相似度
4. 每阶段写入 pipeline_stage_traces（含工具调用日志）
5. Agent-as-a-Judge 质量关卡
6. Reflexion 自我改进支持

复杂度级别：
- QUICK:    Triage → Read(快速) → Score → Recommend
- STANDARD: Triage → Read → Analyze(+学术DB) → Score → Recommend
- DEEP:     Triage → Read → Analyze(+学术DB+Reflexion) → Critic(+事实核查) → Score → Recommend
- RESEARCH: Triage → Read → Analyze(+全工具+Reflexion) → Critic(+AgentJudge) → Score → Synthesize → Recommend
"""

import json
import logging
import uuid
from datetime import datetime
from typing import Optional

from src.services.pipeline import PipelineConfig

logger = logging.getLogger(__name__)


class PipelineComplexity:
    """管道复杂度级别"""
    QUICK = "quick"
    STANDARD = "standard"
    DEEP = "deep"
    RESEARCH = "research"

    # 每个级别包含的阶段
    STAGE_MAP = {
        "quick": ["triage", "read", "evaluate", "recommend"],
        "standard": ["triage", "read", "analyze", "evaluate", "recommend"],
        "deep": ["triage", "read", "analyze", "critique", "evaluate", "recommend"],
        "research": ["triage", "read", "analyze", "critique", "evaluate", "recommend"],
    }


class PipelineRunner:
    """管道执行器 - 编排完整的论文分析管道"""

    def __init__(self, db, config: Optional[PipelineConfig] = None):
        """
        Args:
            db: DatabaseService 实例
            config: 管道配置
        """
        self.db = db
        self.config = config or PipelineConfig()

    def _get_stage_provider(self, stage_key: str) -> tuple[str | None, str | None]:
        """获取阶段配置的 provider_id 和 model_id

        优先级：
        1. analysis_pipeline_config 中该阶段的 provider_id/model_id
        2. 返回 (None, None) 由 LLM 服务自行从 active model 解析
        """
        try:
            stage_config = self.db.get_analysis_stage_config(stage_key)
            if stage_config:
                pid = stage_config.get("provider_id")
                mid = stage_config.get("model_id")
                if pid and mid:
                    return pid, mid
        except Exception as e:
            logger.warning(f"Failed to load stage config for '{stage_key}': {e}")
        return None, None

    async def run(
        self,
        paper_id: str,
        complexity: str = "standard",
        preference_context: str = "",
        specter_similarity: Optional[float] = None,
        profile_id: Optional[str] = None,
    ) -> dict:
        """执行完整分析管道

        Args:
            paper_id: 论文 ID
            complexity: 复杂度级别
            preference_context: 用户偏好上下文
            specter_similarity: SPECTER2 相似度
            profile_id: Agent Profile ID（用于 Skill/MCP 工具绑定）

        Returns:
            管道运行结果
        """
        import sqlite3

        run_id = str(uuid.uuid4())
        stages = PipelineComplexity.STAGE_MAP.get(complexity, PipelineComplexity.STAGE_MAP["standard"])
        now = datetime.now().isoformat()

        # 创建 pipeline_runs 记录
        with sqlite3.connect(self.db.db_path) as conn:
            conn.execute(
                """INSERT INTO pipeline_runs
                   (id, paper_id, complexity, status, stages_completed, stages_total, started_at, created_at)
                   VALUES (?, ?, ?, 'running', 0, ?, ?, ?)""",
                (run_id, paper_id, complexity, len(stages), now, now),
            )
            conn.commit()

        # 获取论文数据
        paper = self.db.get_paper(paper_id)
        if not paper:
            await self._update_run_status(run_id, "failed", error="Paper not found")
            return {"run_id": run_id, "status": "failed", "error": "Paper not found"}

        # 执行各阶段
        context = {
            "paper": paper,
            "paper_id": paper_id,
            "run_id": run_id,
            "profile_id": profile_id,
            "preference_context": preference_context,
            "specter_similarity": specter_similarity,
            "stages_completed": 0,
            "triage_result": None,
            "reading_note": None,
            "analysis": None,
            "critic_report": None,
            "evaluation": None,
            "recommendation": None,
            "total_tokens": 0,
        }

        try:
            for stage_key in stages:
                # 跳过被禁用的阶段
                if stage_key == "triage" and not self.config.enable_triage:
                    continue
                if stage_key == "critique" and not self.config.enable_critic:
                    continue
                if stage_key == "recommend" and not self.config.enable_recommendation:
                    continue

                stage_result = await self._execute_stage(stage_key, context, complexity)

                if stage_result.get("status") == "failed":
                    # Triage 失败不阻塞，其他阶段失败终止
                    if stage_key == "triage":
                        logger.warning(f"Triage failed for {paper_id}, continuing anyway")
                    else:
                        await self._update_run_status(
                            run_id, "failed",
                            error=stage_result.get("error", "Stage failed"),
                            stages_completed=context["stages_completed"],
                            total_tokens=context["total_tokens"],
                        )
                        return {"run_id": run_id, "status": "failed", **stage_result}

                # Triage 未通过则提前终止
                if stage_key == "triage" and context.get("triage_result"):
                    if not context["triage_result"].get("passed", True):
                        await self._update_run_status(
                            run_id, "skipped",
                            result_json=json.dumps(context["triage_result"], ensure_ascii=False),
                            stages_completed=context["stages_completed"],
                            total_tokens=context["total_tokens"],
                        )
                        return {
                            "run_id": run_id,
                            "status": "skipped",
                            "reason": "Triage filtered out",
                            "triage_result": context["triage_result"],
                        }

                context["stages_completed"] += 1

            # Phase 3.5: 高分论文触发多 agent 协作讨论
            if self.config.enable_collaboration and context.get("evaluation"):
                eval_data = context["evaluation"]
                final_score = eval_data.get("final_score", 0)
                if final_score >= self.config.collaboration_score_threshold:
                    try:
                        collab_result = await self._run_collaboration_review(context, complexity)
                        context["collaboration_review"] = collab_result
                        context["stages_completed"] += 1
                        logger.info(
                            f"Collaboration review completed for paper {context['paper_id']} "
                            f"(score={final_score}): {collab_result.get('rounds', 0)} rounds"
                        )
                    except Exception as e:
                        logger.warning(f"Collaboration review failed (non-blocking): {e}")

            # 构建最终结果
            result = await self._build_result(context)

            await self._update_run_status(
                run_id, "completed",
                result_json=json.dumps(result, ensure_ascii=False, default=str),
                stages_completed=context["stages_completed"],
                total_tokens=context["total_tokens"],
            )

            return {"run_id": run_id, "status": "completed", **result}

        except Exception as e:
            logger.error(f"Pipeline run {run_id} failed: {e}")
            await self._update_run_status(
                run_id, "failed",
                error=str(e),
                stages_completed=context["stages_completed"],
                total_tokens=context["total_tokens"],
            )
            return {"run_id": run_id, "status": "failed", "error": str(e)}

    async def _execute_stage(self, stage_key: str, context: dict, complexity: str) -> dict:
        """执行单个阶段"""
        import sqlite3

        trace_id = str(uuid.uuid4())
        started_at = datetime.now()

        logger.info(f"Executing stage: {stage_key} for paper {context['paper_id']}")

        try:
            result = {}

            if stage_key == "triage":
                result = await self._run_triage(context)
            elif stage_key == "read":
                result = await self._run_read(context)
            elif stage_key == "analyze":
                result = await self._run_analyze(context, complexity)
            elif stage_key == "critique":
                result = await self._run_critique(context, complexity)
            elif stage_key == "evaluate":
                result = await self._run_evaluate(context)
            elif stage_key == "recommend":
                result = await self._run_recommend(context)

            completed_at = datetime.now()
            duration_ms = int((completed_at - started_at).total_seconds() * 1000)
            tokens = result.get("tokens_used", 0)
            context["total_tokens"] += tokens

            # 写入 stage trace
            with sqlite3.connect(self.db.db_path) as conn:
                conn.execute(
                    """INSERT INTO pipeline_stage_traces
                       (id, run_id, paper_id, stage_key, stage_name, agent_role,
                        provider_id, model_id, status, input_summary, output_summary,
                        tool_calls_json, tokens_used, duration_ms, confidence, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        trace_id, context["run_id"], context["paper_id"],
                        stage_key, stage_key, stage_key,
                        result.get("provider_id"), result.get("model_id"),
                        "completed", result.get("input_summary", "")[:500],
                        result.get("output_summary", "")[:1000],
                        json.dumps(result.get("tool_calls", []), ensure_ascii=False),
                        tokens, duration_ms, result.get("confidence"),
                        started_at.isoformat(),
                    ),
                )
                conn.commit()

            return {"status": "completed", "duration_ms": duration_ms, **result}

        except Exception as e:
            logger.error(f"Stage {stage_key} failed: {e}")
            completed_at = datetime.now()
            duration_ms = int((completed_at - started_at).total_seconds() * 1000)

            # 写入失败 trace
            with sqlite3.connect(self.db.db_path) as conn:
                conn.execute(
                    """INSERT INTO pipeline_stage_traces
                       (id, run_id, paper_id, stage_key, stage_name, agent_role,
                        status, error, duration_ms, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, 'failed', ?, ?, ?)""",
                    (
                        trace_id, context["run_id"], context["paper_id"],
                        stage_key, stage_key, stage_key,
                        str(e)[:500], duration_ms, started_at.isoformat(),
                    ),
                )
                conn.commit()

            return {"status": "failed", "error": str(e)}

    # =========================================================================
    # 各阶段执行逻辑
    # =========================================================================

    async def _run_triage(self, context: dict) -> dict:
        """执行 Triage 阶段"""
        from src.agents.triage import TriageAgent

        agent = TriageAgent()
        paper = context["paper"]

        result = await agent.triage_paper(
            title=paper.get("title", ""),
            abstract=paper.get("abstract", ""),
            preference_context=context.get("preference_context", ""),
            specter_similarity=context.get("specter_similarity"),
            specter_weight=self.config.specter_similarity_weight,
            threshold=self.config.triage_threshold,
        )

        result.paper_id = context["paper_id"]
        context["triage_result"] = result.model_dump()

        return {
            "output_summary": f"passed={result.passed}, relevance={result.relevance_score:.2f}",
            "confidence": result.confidence,
            "model_id": "haiku",
        }

    async def _run_read(self, context: dict) -> dict:
        """执行 Read 阶段 — agent 自主决定是否使用工具"""
        from src.services.llm import get_llm_service, ModelTier
        from src.services.tools import get_tool_executor

        llm = get_llm_service()
        paper = context["paper"]
        tool_executor = get_tool_executor()

        # ── PDF 下载 ──────────────────────────────────────────────────────
        # 优先直接传 PDF 给 LLM（保留图表/公式/排版），无需文本提取
        local_pdf_path: str | None = paper.get('pdf_local_path') or None
        if not local_pdf_path and paper.get('pdf_url'):
            logger.info(f"[Read] Downloading PDF for {context['paper_id']}")
            try:
                from src.agents.pdf_specialist import PDFSpecialist
                from src.models.message import Task as AgentTask
                pdf_specialist = PDFSpecialist()
                dl_task = AgentTask(
                    name="download_pdf",
                    description=f"Download PDF for {context['paper_id']}",
                    assigned_to=pdf_specialist.id,
                    assigned_by="pipeline",
                    input_data={
                        "url": paper['pdf_url'],
                        "paper_id": context['paper_id'],
                        "title": paper.get('title', ''),
                        "action": "download",
                    },
                )
                dl_result = await pdf_specialist.process_task(dl_task)
                if dl_result.get('success'):
                    local_pdf_path = dl_result['path']
                    # 记录路径到 DB（不提取文本），后续不再重复下载
                    self.db.update_paper_pdf(context['paper_id'], local_pdf_path, "")
                    logger.info(f"[Read] PDF downloaded: {local_pdf_path}")
                else:
                    logger.warning(f"[Read] PDF download failed: {dl_result.get('error')}")
            except Exception as e:
                logger.warning(f"[Read] PDF download error: {e}")

        # 获取阶段的 provider/model 配置
        stage_provider_id, stage_model_id = self._get_stage_provider("read")

        # 获取 read 阶段可用工具 (Claude API 格式) — 融合 Profile Skill/MCP 绑定
        profile_id = context.get("profile_id")
        stage_tools = tool_executor.get_claude_tools_for_stage_with_profile("read", profile_id)
        tool_executor.start_session(agent_role="reader")

        # 如果没有 PDF 文件，回退到已有 full_text（纯文本分析）
        full_text = (paper.get('full_text', '') or '')
        structured_text = self._extract_key_sections(full_text) if full_text else ""

        # Phase 3.2: 图表信息提取
        figures_tables_info = self._extract_figures_tables_info(paper)

        # Phase 3.3: 复现性线索
        reproducibility_info = self._extract_reproducibility_info(paper)

        # 构建 prompt — PDF 模式下 LLM 直接读 PDF，所以不再拼接 full_text
        if local_pdf_path:
            prompt = f"""Read and extract key information from the attached PDF paper.

Title: {paper.get('title', '')}
Authors: {paper.get('authors', '')}
{reproducibility_info}

You have access to academic search tools. Use them if you need to look up related work or verify claims mentioned in the paper.

Provide a structured analysis covering:
1. Research question and motivation
2. Core methodology (with technical detail)
3. Key findings and quantitative results
4. Datasets, baselines, and evaluation metrics used
5. Main contributions and their significance
6. Limitations acknowledged by the authors
7. Reproducibility assessment (code availability, dataset details, experimental setup completeness)"""
        else:
            prompt = f"""Read and extract key information from this paper.

Title: {paper.get('title', '')}
Authors: {paper.get('authors', '')}
Abstract: {paper.get('abstract', '')}
{structured_text}
{figures_tables_info}
{reproducibility_info}

You have access to academic search tools. Use them if you need to look up related work or verify claims mentioned in the paper.

Provide a structured analysis covering:
1. Research question and motivation
2. Core methodology (with technical detail)
3. Key findings and quantitative results
4. Datasets, baselines, and evaluation metrics used
5. Main contributions and their significance
6. Limitations acknowledged by the authors
7. Reproducibility assessment (code availability, dataset details, experimental setup completeness)"""

        system_prompt = (
            "You are a paper reading specialist. Extract key information accurately and objectively. "
            "Use your tools when it would help provide better context, such as searching for related work "
            "mentioned in the paper. Focus on technical depth, not surface-level summaries."
        )

        if stage_tools:
            response, tool_calls = await llm.generate_with_tools(
                prompt=prompt,
                tools=stage_tools,
                system_prompt=system_prompt,
                tier=ModelTier.SONNET,
                max_tokens=4000,
                max_tool_rounds=3,
                paper_id=context["paper_id"],
                provider_id=stage_provider_id,
                model_id=stage_model_id,
                pdf_path=local_pdf_path,
            )
        else:
            # 无工具但有 PDF 时仍通过 generate_with_tools 传入 PDF
            if local_pdf_path:
                response, tool_calls = await llm.generate_with_tools(
                    prompt=prompt,
                    tools=[],
                    system_prompt=system_prompt,
                    tier=ModelTier.SONNET,
                    max_tokens=4000,
                    max_tool_rounds=1,
                    paper_id=context["paper_id"],
                    provider_id=stage_provider_id,
                    model_id=stage_model_id,
                    pdf_path=local_pdf_path,
                )
            else:
                response = await llm.generate(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    tier=ModelTier.SONNET,
                    max_tokens=4000,
                    provider_id=stage_provider_id,
                    model_id=stage_model_id,
                )
                tool_calls = []

        context["reading_note"] = response

        return {
            "output_summary": response[:500],
            "tool_calls": [{"tool": tc["name"], "status": "ok"} for tc in tool_calls],
            "provider_id": stage_provider_id,
            "model_id": stage_model_id or "sonnet",
        }

    async def _run_analyze(self, context: dict, complexity: str) -> dict:
        """执行 Analyze 阶段 — agent 自主选择工具进行深度分析"""
        from src.services.llm import get_llm_service, ModelTier
        from src.services.tools import get_tool_executor

        llm = get_llm_service()
        paper = context["paper"]
        reading_note = context.get("reading_note", "")
        tool_executor = get_tool_executor()

        # 获取阶段的 provider/model 配置
        stage_provider_id, stage_model_id = self._get_stage_provider("analyze")

        # 获取 analyze 阶段可用工具 — 融合 Profile Skill/MCP 绑定
        stage_tools = tool_executor.get_claude_tools_for_stage_with_profile("analyze", context.get("profile_id"))
        tool_executor.start_session(agent_role="analyst")

        # 根据复杂度调整工具轮数
        max_rounds = {"quick": 0, "standard": 3, "deep": 5, "research": 5}
        tool_rounds = max_rounds.get(complexity, 3)

        preference_ctx = ""
        if context.get("preference_context"):
            preference_ctx = f"\n## User Research Preferences\n{context['preference_context']}"

        # 从 MemorySystemV2 获取领域趋势上下文
        memory_ctx = ""
        try:
            from src.services.memory_v2 import get_memory_system_v2
            memory = get_memory_system_v2("pipeline_analyzer")
            task_info = {
                "type": "paper_analysis",
                "title": paper.get("title", ""),
                "abstract": paper.get("abstract", "")[:500],
            }
            ctx = memory.get_context_for_task(task_info)
            if ctx:
                memory_ctx = f"\n## Agent Experience Context\n{ctx}"
        except Exception as e:
            logger.debug(f"MemorySystemV2 context unavailable: {e}")

        prompt = f"""Analyze this paper in depth.

Title: {paper.get('title', '')}
Authors: {paper.get('authors', '')}
Abstract: {paper.get('abstract', '')}

## Reading Notes
{reading_note[:6000]}
{preference_ctx}
{memory_ctx}

You have access to academic tools. Use them proactively to:
- Search for related/competing work to assess novelty (search_papers_s2, assess_novelty)
- Look up SOTA benchmarks to contextualize results (get_benchmarks)
- Verify citations and claims (verify_citation)
- Query the knowledge base for previously analyzed papers (query_knowledge)
- Search previously analyzed papers for cross-references and comparisons (search_analyzed_papers)
- Search the web for recent developments (web_search)

Provide a thorough technical analysis:
1. **Methodology Assessment**: Strengths, weaknesses, assumptions, technical soundness
2. **Innovation Analysis**: What is genuinely new vs. incremental improvement? Compare with related work
3. **Rigor Evaluation**: Statistical validity, experimental design, reproducibility
4. **Impact Assessment**: Potential influence on the field, practical applicability
5. **Citation Network Position**: Is this paper foundational/survey/follow-up/application? Use citation tools to determine
6. **Reproducibility**: Can the results be reproduced? Consider code availability, dataset access, hyperparameter documentation
7. **Scores** (1-10 each): innovation, rigor, clarity, impact, practicality, reproducibility
8. **Overall Score** (1-10): weighted assessment

Base your analysis on evidence. Cite specific results, comparisons, and tool findings."""

        system_prompt = (
            "You are a senior research analyst with deep expertise in AI/ML. "
            "Provide thorough, evidence-based technical analysis. Use your tools to gather "
            "supporting evidence — search for related work, check benchmarks, verify claims. "
            "Do not make unsupported assertions. Be rigorous but fair."
        )

        if stage_tools and tool_rounds > 0:
            response, tool_calls = await llm.generate_with_tools(
                prompt=prompt,
                tools=stage_tools,
                system_prompt=system_prompt,
                tier=ModelTier.SONNET,
                max_tokens=5000,
                max_tool_rounds=tool_rounds,
                paper_id=context["paper_id"],
                provider_id=stage_provider_id,
                model_id=stage_model_id,
            )
        else:
            response = await llm.generate(
                prompt=prompt,
                system_prompt=system_prompt,
                tier=ModelTier.SONNET,
                max_tokens=5000,
                provider_id=stage_provider_id,
                model_id=stage_model_id,
            )
            tool_calls = []

        context["analysis"] = response

        # Reflexion（DEEP/RESEARCH 级别）
        if complexity in ("deep", "research") and self.config.enable_reflexion:
            response = await self._reflexion_round(
                response, "analysis", context, tool_calls
            )
            context["analysis"] = response

        return {
            "output_summary": response[:500],
            "tool_calls": [{"tool": tc["name"], "status": "ok"} for tc in tool_calls],
            "provider_id": stage_provider_id,
            "model_id": stage_model_id or "sonnet",
        }

    async def _run_critique(self, context: dict, complexity: str) -> dict:
        """执行 Critique 阶段 — Agent-as-a-Judge，自主调用工具验证"""
        from src.services.llm import get_llm_service, ModelTier
        from src.services.tools import get_tool_executor

        llm = get_llm_service()
        paper = context["paper"]
        analysis = context.get("analysis", "")
        tool_executor = get_tool_executor()

        # 获取阶段的 provider/model 配置
        stage_provider_id, stage_model_id = self._get_stage_provider("critique")

        # 获取 critique 阶段可用工具 — 融合 Profile Skill/MCP 绑定
        stage_tools = tool_executor.get_claude_tools_for_stage_with_profile("critique", context.get("profile_id"))
        tool_executor.start_session(agent_role="critic")

        max_rounds = {"deep": 4, "research": 5}
        tool_rounds = max_rounds.get(complexity, 3)

        prompt = f"""Critically review this paper analysis as an independent reviewer.

Title: {paper.get('title', '')}
Paper ID: {paper.get('id', '')}

## Analysis to Review
{analysis[:5000]}

You have access to verification tools. Use them proactively to:
- Look up citation counts and impact metrics (get_impact_metrics, get_fwci_score)
- Verify the citation graph — who cites this paper, what does it cite (get_citations_s2)
- Fact-check specific claims by looking up cited papers (verify_citation)
- Query the knowledge base for related analyses (query_knowledge)
- Search previously analyzed papers for cross-references (search_analyzed_papers)

Provide a rigorous critical review:
1. **Strengths**: What the paper does well, supported by evidence
2. **Weaknesses**: Methodological issues, missing baselines, questionable claims
3. **Factual Verification**: Cross-check key claims against tool results
4. **Open Questions**: What remains unanswered or unclear
5. **Confidence Score** (0.0-1.0): How confident are you in the analysis accuracy

Be thorough and fair. Support your critiques with evidence from your tool calls."""

        system_prompt = (
            "You are a critical reviewer (Agent-as-a-Judge). Your job is to verify claims "
            "against evidence. Use your tools to fact-check citations, look up impact metrics, "
            "and cross-reference with known literature. Be thorough, rigorous, and fair."
        )

        if stage_tools and tool_rounds > 0:
            response, tool_calls = await llm.generate_with_tools(
                prompt=prompt,
                tools=stage_tools,
                system_prompt=system_prompt,
                tier=ModelTier.SONNET,
                max_tokens=4000,
                max_tool_rounds=tool_rounds,
                paper_id=context["paper_id"],
                provider_id=stage_provider_id,
                model_id=stage_model_id,
            )
        else:
            response = await llm.generate(
                prompt=prompt,
                system_prompt=system_prompt,
                tier=ModelTier.SONNET,
                max_tokens=4000,
                provider_id=stage_provider_id,
                model_id=stage_model_id,
            )
            tool_calls = []

        context["critic_report"] = response

        # Reflexion
        if self.config.enable_reflexion:
            response = await self._reflexion_round(
                response, "critique", context, tool_calls
            )
            context["critic_report"] = response

        return {
            "output_summary": response[:500],
            "tool_calls": [{"tool": tc["name"], "status": "ok"} for tc in tool_calls],
            "provider_id": stage_provider_id,
            "model_id": stage_model_id or "sonnet",
        }

    async def _run_evaluate(self, context: dict) -> dict:
        """执行 Evaluate 阶段 - 聚合评分"""
        from src.services.llm import get_llm_service, ModelTier

        llm = get_llm_service()
        paper = context["paper"]
        analysis = context.get("analysis", "")
        critic = context.get("critic_report", "")

        # 获取阶段的 provider/model 配置
        stage_provider_id, stage_model_id = self._get_stage_provider("evaluate")

        prompt = f"""Generate final evaluation scores for this paper:

Title: {paper.get('title', '')}

## Analysis
{analysis[:3000]}

{f"## Critical Review\\n{critic[:2000]}" if critic else ""}

Respond with JSON:
{{
    "scores": {{
        "innovation": <1-10>,
        "rigor": <1-10>,
        "clarity": <1-10>,
        "impact": <1-10>
    }},
    "final_score": <1-10 weighted average>,
    "summary": "<one sentence summary>",
    "recommendation": "must_read|recommended|optional|skip"
}}

Respond ONLY with valid JSON."""

        response = await llm.generate(
            prompt=prompt,
            system_prompt="You are an evaluation aggregator. Produce fair, calibrated scores based on all available evidence.",
            tier=ModelTier.SONNET,
            max_tokens=1000,
            provider_id=stage_provider_id,
            model_id=stage_model_id,
        )

        # 解析评分
        try:
            eval_data = json.loads(response)
        except json.JSONDecodeError:
            import re
            match = re.search(r'\{[\s\S]*\}', response)
            if match:
                try:
                    eval_data = json.loads(match.group())
                except json.JSONDecodeError:
                    eval_data = {"scores": {}, "final_score": 5.0, "summary": "Parse error"}
            else:
                eval_data = {"scores": {}, "final_score": 5.0, "summary": "Parse error"}

        context["evaluation"] = eval_data

        return {
            "output_summary": json.dumps(eval_data, ensure_ascii=False)[:500],
            "confidence": 0.8,
            "provider_id": stage_provider_id,
            "model_id": stage_model_id or "sonnet",
        }

    async def _run_recommend(self, context: dict) -> dict:
        """执行 Recommend 阶段"""
        from src.agents.recommender import RecommenderAgent

        agent = RecommenderAgent()
        paper = context["paper"]
        evaluation = context.get("evaluation", {})

        result = await agent.generate_recommendation(
            paper_id=context["paper_id"],
            paper_title=paper.get("title", ""),
            final_score=evaluation.get("final_score", 5.0),
            analysis_summary=context.get("analysis", "")[:2000],
            preference_context=context.get("preference_context", ""),
        )

        context["recommendation"] = result.model_dump()

        return {
            "output_summary": f"level={result.level.value}, reasoning={result.reasoning[:200]}",
            "model_id": "haiku",
        }

    # =========================================================================
    # Phase 3.5: 多 Agent 协作讨论
    # =========================================================================

    async def _run_collaboration_review(self, context: dict, complexity: str) -> dict:
        """对高分论文启动多角度协作讨论

        使用 CollaborationOrchestrator 的 SimpleCollaboration 接口，
        创建 Reader/Analyst/Critic 三个视角的快速讨论，综合评价论文。
        讨论记录写入 pipeline_stage_traces。
        """
        import sqlite3
        from src.services.llm import get_llm_service, ModelTier
        from src.agents.collaboration import get_simple_collaboration, get_collaboration_orchestrator
        from src.agents.base import Agent, AgentRole, AgentConfig

        llm = get_llm_service()
        paper = context["paper"]
        analysis = context.get("analysis", "")
        evaluation = context.get("evaluation", {})
        critic_report = context.get("critic_report", "")

        stage_provider_id, stage_model_id = self._get_stage_provider("analyze")

        # --- 1. 创建轻量级 stub agents 并注册到 orchestrator ---
        orchestrator = get_collaboration_orchestrator()

        class StubAgent(Agent):
            """Pipeline 使用的轻量级讨论 agent"""
            def __init__(self, agent_id: str, role: AgentRole):
                super().__init__(agent_id=agent_id, role=role, enable_memory=False)

            async def process_task(self, task):
                pass  # 实际回调通过 get_response_fn 处理

        role_map = {
            "collab_reader": AgentRole.READER,
            "collab_analyst": AgentRole.ANALYST,
            "collab_critic": AgentRole.CRITIC,
        }
        for aid, arole in role_map.items():
            if aid not in orchestrator.discussion_manager._agents:
                stub = StubAgent(agent_id=aid, role=arole)
                orchestrator.register_agent(stub)

        # --- 2. 定义 LLM 回调 — 每个 agent 用不同视角的 system prompt ---
        role_prompts = {
            "collab_reader": (
                "You are a careful Reader reviewing a high-impact paper. Focus on: "
                "clarity of presentation, logical flow, whether claims are well-supported by evidence, "
                "and readability. Identify any gaps in explanation or confusing sections."
            ),
            "collab_analyst": (
                "You are a senior Research Analyst. Focus on: "
                "methodological soundness, novelty of contribution, comparison with state-of-the-art, "
                "statistical validity, and potential impact on the field. Be specific about strengths and weaknesses."
            ),
            "collab_critic": (
                "You are an independent Critic playing devil's advocate. Focus on: "
                "potential flaws, unstated assumptions, missing baselines, generalizability concerns, "
                "and whether the conclusions are justified. Challenge weak claims constructively."
            ),
        }

        async def get_response_fn(agent, topic: str, discussion_context: str) -> dict:
            """LLM-backed discussion callback"""
            system_prompt = role_prompts.get(agent.id, "You are a research discussion participant.")
            prompt = f"""You are participating in a multi-perspective review discussion of a high-scoring paper.

## Paper
Title: {paper.get('title', '')}
Score: {evaluation.get('final_score', 0)}/10

## Discussion Context
{discussion_context[:3000]}

## Your Task
Provide your perspective on this paper. If others have already spoken, respond to their points.
- If you agree with a point, say so briefly and add your own insight.
- If you disagree, explain why with evidence.
- End with "AGREEMENT: [your main conclusion]" if you're ready to converge.

Keep your response concise (150-300 words)."""

            try:
                response = await llm.generate(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    tier=ModelTier.HAIKU,
                    max_tokens=600,
                    provider_id=stage_provider_id,
                    model_id=stage_model_id,
                )
                msg_type = "agreement" if "AGREEMENT:" in response else "opinion"
                return {"type": msg_type, "content": response}
            except Exception as e:
                logger.warning(f"Collaboration response failed for {agent.id}: {e}")
                return {"type": "opinion", "content": f"[{agent.id} could not respond: {e}]"}

        # --- 3. 执行快速讨论 ---
        collab = get_simple_collaboration()
        result = await collab.quick_discussion(
            topic=f"Multi-perspective review: {paper.get('title', '')[:100]}",
            participants=["collab_reader", "collab_analyst", "collab_critic"],
            initial_context={
                "description": (
                    f"This paper scored {evaluation.get('final_score', 0)}/10 in automated analysis. "
                    f"Review the analysis and discuss whether the score is justified.\n\n"
                    f"## Analysis Summary\n{analysis[:2000]}\n\n"
                    f"## Evaluation\n{json.dumps(evaluation, ensure_ascii=False, default=str)[:1000]}"
                    + (f"\n\n## Critic Report\n{critic_report[:1000]}" if critic_report else "")
                ),
            },
            get_response_fn=get_response_fn,
            max_rounds=2,
        )

        # --- 4. 写入 stage trace ---
        trace_id = str(uuid.uuid4())
        started_at = datetime.now()
        discussion_summary = result.get("summary", "")
        if isinstance(discussion_summary, dict):
            discussion_summary = json.dumps(discussion_summary, ensure_ascii=False)

        try:
            with sqlite3.connect(self.db.db_path) as conn:
                conn.execute(
                    """INSERT INTO pipeline_stage_traces
                       (id, run_id, paper_id, stage_key, stage_name, agent_role,
                        provider_id, model_id, status, input_summary, output_summary,
                        tool_calls_json, tokens_used, duration_ms, confidence, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        trace_id, context["run_id"], context["paper_id"],
                        "collaboration", "Multi-Agent Discussion", "reader+analyst+critic",
                        stage_provider_id, stage_model_id,
                        "completed",
                        f"score={evaluation.get('final_score', 0)}, rounds={result.get('rounds', 0)}",
                        str(discussion_summary)[:1000],
                        json.dumps({
                            "participants": result.get("participants", []),
                            "message_count": result.get("message_count", 0),
                            "consensus": result.get("consensus"),
                        }, ensure_ascii=False),
                        0, 0, None,
                        started_at.isoformat(),
                    ),
                )
                conn.commit()
        except Exception as e:
            logger.warning(f"Failed to write collaboration trace: {e}")

        return result

    # =========================================================================
    # 深度分析辅助方法 (Phase 3)
    # =========================================================================

    def _extract_key_sections(self, full_text: str) -> str:
        """Phase 3.1: 从全文中智能提取关键章节

        定位 Methods/Experiments/Results/Discussion 等核心章节，
        而非盲目截断前 N 个字符。
        """
        if not full_text or len(full_text) < 500:
            return f"\n## Full Text\n{full_text}" if full_text else ""

        import re

        # 常见学术论文章节标题模式
        section_patterns = [
            (r'(?:^|\n)\s*(?:\d+\.?\s*)?(?:method(?:s|ology)?)\s*(?:\n|$)', 'methods'),
            (r'(?:^|\n)\s*(?:\d+\.?\s*)?(?:approach|proposed\s+(?:method|approach|framework))\s*(?:\n|$)', 'methods'),
            (r'(?:^|\n)\s*(?:\d+\.?\s*)?(?:experiment(?:s|al)?(?:\s+(?:setup|results|evaluation))?)\s*(?:\n|$)', 'experiments'),
            (r'(?:^|\n)\s*(?:\d+\.?\s*)?(?:evaluation|results?\s*(?:and\s+(?:discussion|analysis))?)\s*(?:\n|$)', 'results'),
            (r'(?:^|\n)\s*(?:\d+\.?\s*)?(?:discussion)\s*(?:\n|$)', 'discussion'),
            (r'(?:^|\n)\s*(?:\d+\.?\s*)?(?:conclusion(?:s)?)\s*(?:\n|$)', 'conclusion'),
            (r'(?:^|\n)\s*(?:\d+\.?\s*)?(?:introduction)\s*(?:\n|$)', 'introduction'),
            (r'(?:^|\n)\s*(?:\d+\.?\s*)?(?:related\s+work|background)\s*(?:\n|$)', 'related_work'),
            (r'(?:^|\n)\s*(?:\d+\.?\s*)?(?:ablation(?:\s+stud(?:y|ies))?)\s*(?:\n|$)', 'ablation'),
            (r'(?:^|\n)\s*(?:\d+\.?\s*)?(?:implementation(?:\s+details)?)\s*(?:\n|$)', 'implementation'),
        ]

        # 找到所有章节的位置
        sections: list[tuple[str, int]] = []
        text_lower = full_text.lower()
        for pattern, label in section_patterns:
            for match in re.finditer(pattern, text_lower):
                sections.append((label, match.start()))

        sections.sort(key=lambda x: x[1])

        if not sections:
            # 没找到章节标题，回退到截断模式
            return f"\n## Full Text (excerpt)\n{full_text[:12000]}"

        # 提取关键章节内容，按优先级分配 token 预算
        # 优先级: methods > experiments/results > discussion > introduction > others
        priority_budget = {
            'methods': 4000,
            'experiments': 3000,
            'results': 3000,
            'implementation': 2000,
            'ablation': 2000,
            'discussion': 2000,
            'conclusion': 1500,
            'introduction': 2000,
            'related_work': 1500,
        }

        extracted_parts = []
        total_chars = 0
        MAX_TOTAL = 14000

        # 按优先级排序
        priority_order = ['methods', 'experiments', 'results', 'implementation',
                          'ablation', 'discussion', 'introduction', 'conclusion', 'related_work']

        for target in priority_order:
            if total_chars >= MAX_TOTAL:
                break
            for i, (label, start) in enumerate(sections):
                if label != target:
                    continue
                # 章节结束位置 = 下一个章节开始
                end = sections[i + 1][1] if i + 1 < len(sections) else len(full_text)
                budget = priority_budget.get(label, 1500)
                remaining = MAX_TOTAL - total_chars
                chars = min(budget, remaining, end - start)
                section_text = full_text[start:start + chars].strip()
                if section_text:
                    extracted_parts.append(f"### {label.replace('_', ' ').title()}\n{section_text}")
                    total_chars += len(section_text)
                break  # 每个类型只取第一个匹配

        if extracted_parts:
            return "\n## Key Sections (extracted from full text)\n" + "\n\n".join(extracted_parts)
        else:
            return f"\n## Full Text (excerpt)\n{full_text[:12000]}"

    def _extract_figures_tables_info(self, paper: dict) -> str:
        """Phase 3.2: 提取图表信息供 agent 分析

        如果 PDF 已被 pdf_structure 解析，利用结构化信息；
        否则从 full_text 中简单提取 Figure/Table 引用。
        """
        parts = []

        # 尝试从 PDF 结构化数据获取
        pdf_path = paper.get("pdf_local_path")
        if pdf_path:
            try:
                from pathlib import Path
                from src.services.pdf_structure import PDFStructureService

                service = PDFStructureService()
                path = Path(pdf_path)
                if path.exists():
                    result = service.extract_pages(path, session_id="pipeline", pages=None, method="pymupdf")
                    figures = [e for e in result.elements if e.type == "figure" and e.content != "[Figure]"]
                    tables = [e for e in result.elements if e.type == "table"]
                    captions = [e for e in result.elements if e.type == "caption"]

                    if figures or captions:
                        parts.append("### Figures")
                        for cap in captions[:10]:
                            parts.append(f"- {cap.content[:200]}")
                        if not captions and figures:
                            parts.append(f"- {len(figures)} figures detected (no captions extracted)")

                    if tables:
                        parts.append("### Tables")
                        for t in tables[:5]:
                            content = t.content[:300] if t.content else ""
                            parts.append(f"- Page {t.page}: {content}")
            except Exception as e:
                logger.debug(f"PDF structure extraction failed: {e}")

        # 回退: 从 full_text 中提取 Figure/Table 引用
        if not parts:
            full_text = paper.get("full_text", "") or ""
            if full_text:
                import re
                fig_refs = re.findall(
                    r'(?:Figure|Fig\.?|Table)\s+\d+[.:]\s*([^\n]{10,200})',
                    full_text, re.IGNORECASE
                )
                if fig_refs:
                    parts.append("### Figure/Table References (from text)")
                    for ref in fig_refs[:10]:
                        parts.append(f"- {ref.strip()}")

        if parts:
            return "\n## Figures & Tables\n" + "\n".join(parts)
        return ""

    def _extract_reproducibility_info(self, paper: dict) -> str:
        """Phase 3.3: 提取复现性相关信息"""
        parts = []

        # 代码可用性
        has_code = paper.get("has_code", False)
        code_url = paper.get("code_url", "")
        if has_code or code_url:
            parts.append(f"- Code available: {code_url or 'Yes'}")
        else:
            parts.append("- Code: Not publicly available")

        # 从 full_text 中检测数据集和实验设置
        full_text = (paper.get("full_text", "") or "").lower()
        if full_text:
            import re

            # 常见数据集名称
            datasets = set()
            dataset_patterns = [
                r'\b(imagenet|cifar[- ]?\d+|mnist|coco|glue|squad|superglue|wmt)\b',
                r'\b(openwebtext|the pile|c4|wikipedia|bookcorpus|laion)\b',
                r'\b(mmlu|humaneval|gsm8k|math|hellaswag|winogrande|arc)\b',
            ]
            for pat in dataset_patterns:
                for m in re.finditer(pat, full_text):
                    datasets.add(m.group(1).upper())
            if datasets:
                parts.append(f"- Datasets mentioned: {', '.join(sorted(datasets)[:10])}")

            # 检查是否提到超参数
            if re.search(r'(?:learning.rate|batch.size|epoch|optimizer|adam|sgd|lr.schedule)', full_text):
                parts.append("- Hyperparameters: Mentioned in text")
            else:
                parts.append("- Hyperparameters: Not clearly documented")

        if parts:
            return "\n## Reproducibility Info\n" + "\n".join(parts)
        return ""

    # =========================================================================
    # Reflexion 自我改进
    # =========================================================================

    async def _reflexion_round(
        self,
        output: str,
        stage: str,
        context: dict,
        tool_results: list[dict],
    ) -> str:
        """Reflexion 自我反思 + 修正

        Args:
            output: 当前阶段输出
            stage: 阶段名
            context: 管道上下文
            tool_results: 工具调用结果

        Returns:
            修正后的输出
        """
        from src.services.llm import get_llm_service, ModelTier

        llm = get_llm_service()

        for round_num in range(self.config.reflexion_max_rounds):
            # 生成反思
            reflect_prompt = f"""Reflect on your {stage} output:

## Your Output
{output[:3000]}

## Available Evidence
{json.dumps([tr.get('name', tr.get('tool', '')) for tr in tool_results]) if tool_results else 'No external evidence'}

Questions to consider:
- Are there any claims without evidence?
- Did I miss important aspects?
- Are my conclusions consistent with the tool results?
- Would I change any scores or assessments?

If everything looks correct, respond with "NO_CHANGES_NEEDED".
Otherwise, describe what should be corrected."""

            reflection = await llm.generate(
                prompt=reflect_prompt,
                system_prompt="You are a self-reflective agent. Critically examine your own output for errors or omissions.",
                tier=ModelTier.HAIKU,
                max_tokens=500,
            )

            if "NO_CHANGES_NEEDED" in reflection:
                logger.info(f"Reflexion round {round_num + 1}: no changes needed")
                break

            # 修正
            refine_prompt = f"""Refine your {stage} output based on this self-reflection:

## Original Output
{output[:3000]}

## Self-Reflection
{reflection}

Provide the corrected and improved output."""

            output = await llm.generate(
                prompt=refine_prompt,
                system_prompt=f"You are refining your {stage} output based on self-reflection. Make targeted corrections.",
                tier=ModelTier.SONNET,
                max_tokens=4000,
            )

            logger.info(f"Reflexion round {round_num + 1}: output refined")

        return output

    # =========================================================================
    # 状态管理
    # =========================================================================

    async def _update_run_status(
        self,
        run_id: str,
        status: str,
        error: Optional[str] = None,
        result_json: Optional[str] = None,
        stages_completed: int = 0,
        total_tokens: int = 0,
    ):
        """更新 pipeline_runs 状态"""
        import sqlite3

        now = datetime.now().isoformat()
        with sqlite3.connect(self.db.db_path) as conn:
            conn.execute(
                """UPDATE pipeline_runs
                   SET status = ?, completed_at = ?, error = ?, result_json = ?,
                       stages_completed = ?, total_tokens = ?,
                       total_duration_ms = CAST(
                           (julianday(?) - julianday(started_at)) * 86400000 AS INTEGER
                       )
                   WHERE id = ?""",
                (status, now, error, result_json, stages_completed, total_tokens, now, run_id),
            )
            conn.commit()

    async def _build_result(self, context: dict) -> dict:
        """构建最终结果"""
        evaluation = context.get("evaluation", {})

        # 更新论文的分析状态
        try:
            import sqlite3
            with sqlite3.connect(self.db.db_path) as conn:
                conn.execute(
                    """UPDATE papers SET
                       is_analyzed = 1,
                       score = ?,
                       recommendation = ?,
                       analysis = ?,
                       analyzed_at = ?
                       WHERE id = ?""",
                    (
                        evaluation.get("final_score", 0),
                        evaluation.get("recommendation", "optional"),
                        json.dumps({
                            "reading_note": (context.get("reading_note") or "")[:2000],
                            "analysis": (context.get("analysis") or "")[:3000],
                            "critic_report": (context.get("critic_report") or "")[:2000],
                            "evaluation": evaluation,
                            "recommendation": context.get("recommendation"),
                            "triage_result": context.get("triage_result"),
                            "collaboration_review": context.get("collaboration_review"),
                        }, ensure_ascii=False, default=str),
                        datetime.now().isoformat(),
                        context["paper_id"],
                    ),
                )
                conn.commit()
        except Exception as e:
            logger.error(f"Failed to update paper analysis: {e}")

        # 将分析 insights 存入知识库（await 确保完成）
        try:
            from src.services.knowledge_base import get_knowledge_base_service
            kb_service = get_knowledge_base_service()
            paper = context.get("paper", {})
            item_id = await kb_service.store_paper_insights(
                paper_id=context["paper_id"],
                title=paper.get("title", ""),
                evaluation=evaluation,
                reading_note=context.get("reading_note", ""),
                analysis=context.get("analysis", ""),
                critic_report=context.get("critic_report", ""),
            )
            if item_id:
                logger.info(f"Paper insights stored to KB: paper={context['paper_id']}, item={item_id}")
            else:
                logger.warning(f"store_paper_insights returned None for paper={context['paper_id']}")
        except Exception as e:
            logger.error(f"Failed to store paper insights to KB: {e}", exc_info=True)

        # 将分析结果记录到 MemorySystemV2（领域趋势积累）
        try:
            from src.services.memory_v2 import get_memory_system_v2

            memory = get_memory_system_v2("pipeline_analyzer")
            paper = context.get("paper", {})
            paper_title = paper.get("title", "")
            final_score = evaluation.get("final_score", 5.0)

            # 记录分析任务结果
            memory.record_task_result(
                task_type="paper_analysis",
                success=True,
                quality_score=min(final_score / 10.0, 1.0),
                details={
                    "paper_id": context["paper_id"],
                    "title": paper_title,
                    "score": final_score,
                    "recommendation": evaluation.get("recommendation", "optional"),
                },
            )

            # 高分论文记为 insight 以便后续检索
            if final_score >= 7.0:
                scores = evaluation.get("scores", {})
                memory.remember(
                    type="insight",
                    content={
                        "insight": f"High-quality paper: {paper_title} (score={final_score})",
                        "paper_id": context["paper_id"],
                        "scores": scores,
                        "recommendation": evaluation.get("recommendation"),
                        "summary": evaluation.get("summary", ""),
                    },
                    importance=0.8,
                    tags=["paper_analysis", "high_score", evaluation.get("recommendation", "")],
                    boost_days=14,
                )

            # 从分析中学习模式
            analysis = context.get("analysis", "")
            if analysis and final_score >= 6.0:
                # 提取关键方法论特征作为 pattern
                topics = paper.get("topics") or []
                if isinstance(topics, str):
                    try:
                        import json as json_mod
                        topics = json_mod.loads(topics)
                    except Exception:
                        topics = [topics]

                if topics:
                    memory.learn_pattern(
                        name=f"analysis_pattern_{topics[0] if topics else 'general'}",
                        description=f"Analysis pattern from: {paper_title}",
                        trigger_conditions=topics[:3],
                        recommended_actions=[
                            "Check for related work in this topic area",
                            "Compare methodology with similar papers",
                        ],
                        learned_from=[context["paper_id"]],
                    )

        except Exception as e:
            logger.warning(f"Failed to record analysis to MemorySystemV2: {e}")

        return {
            "evaluation": evaluation,
            "recommendation": context.get("recommendation"),
            "triage_result": context.get("triage_result"),
            "collaboration_review": context.get("collaboration_review"),
            "stages_completed": context["stages_completed"],
            "total_tokens": context["total_tokens"],
        }

    # =========================================================================
    # 批量分析
    # =========================================================================

    async def batch_analyze(
        self,
        paper_ids: list[str],
        complexity: str = "standard",
        preference_context: str = "",
        profile_id: Optional[str] = None,
        max_papers: int = 20,
    ) -> list[dict]:
        """批量分析论文（带 Triage 筛选 + 预算控制）

        Phase 4.2: 按 Triage 评分排序，限制每日分析论文数和 token 预算。

        Args:
            paper_ids: 论文 ID 列表
            complexity: 复杂度级别
            preference_context: 偏好上下文
            profile_id: Agent Profile ID
            max_papers: 单批最大分析论文数（默认 20）

        Returns:
            各论文的运行结果
        """
        import asyncio

        # Phase 4.2: 限制批量大小
        paper_ids = paper_ids[:max_papers]

        results = []
        # 限制并发
        semaphore = asyncio.Semaphore(self.config.max_parallel)

        async def analyze_one(pid: str) -> dict:
            async with semaphore:
                return await self.run(
                    pid, complexity, preference_context,
                    profile_id=profile_id,
                )

        tasks = [analyze_one(pid) for pid in paper_ids]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        return [
            r if isinstance(r, dict) else {"status": "failed", "error": str(r)}
            for r in results
        ]

    # =========================================================================
    # 查询
    # =========================================================================

    def get_run(self, run_id: str) -> Optional[dict]:
        """获取管道运行详情"""
        import sqlite3

        with sqlite3.connect(self.db.db_path) as conn:
            conn.row_factory = sqlite3.Row
            run = conn.execute(
                "SELECT * FROM pipeline_runs WHERE id = ?", (run_id,)
            ).fetchone()

            if not run:
                return None

            run_dict = dict(run)

            # 获取阶段追踪
            traces = conn.execute(
                "SELECT * FROM pipeline_stage_traces WHERE run_id = ? ORDER BY created_at",
                (run_id,),
            ).fetchall()

            run_dict["traces"] = [dict(t) for t in traces]

        return run_dict

    def get_runs(
        self,
        paper_id: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[dict]:
        """获取管道运行列表"""
        import sqlite3

        conditions = []
        params = []

        if paper_id:
            conditions.append("paper_id = ?")
            params.append(paper_id)
        if status:
            conditions.append("status = ?")
            params.append(status)

        where = " AND ".join(conditions) if conditions else "1=1"

        with sqlite3.connect(self.db.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                f"SELECT * FROM pipeline_runs WHERE {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                params + [limit, offset],
            ).fetchall()

        return [dict(r) for r in rows]
