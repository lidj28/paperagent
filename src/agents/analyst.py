"""Analyst Agent - 技术分析专家 (v2.0)

职责边界明确：
- Analyst = 技术分析 + 评分（WHY/HOW GOOD）
- 是系统中唯一产生原始评分的Agent
- 输入：ReadingNote（来自Reader）
- 输出：TechnicalAnalysis（含评分）
"""
import json
import re
from typing import Any, Optional
from datetime import datetime

from src.agents.base import Agent, AgentConfig, AgentRole
from src.models.message import Task
from src.models.paper import Paper
from src.models.analysis import QualityScore
from src.services.llm import get_llm_service, ModelTier

# 导入v2专业化提示词
from src.prompts.system_prompts_v2 import (
    ANALYST_SYSTEM_PROMPT_V2,
    get_paper_type_specific_prompt,
    PaperType,
)

# 导入数据契约模型
from src.models.contracts import (
    ReadingNote,
    TechnicalAnalysis,
    DimensionScore,
    InnovationAnalysis,
    RigorAnalysis,
    InnovationType,
    PaperType as ContractPaperType,
    # v2.1 新增：统一证据结构
    Evidence,
    EvidenceLocation,
    EvidenceCollection,
    EvidenceType,
)


# 保留v1提示词用于向后兼容
ANALYST_SYSTEM_PROMPT_V1 = """你是一位资深的AI技术分析专家(Analyst Agent)。

## 你的职责
1. 深入分析论文的技术方法
2. 解读核心算法和模型架构
3. 评估技术创新点和实用价值
4. 与现有SOTA方法进行对比

## 分析维度
- 方法论创新：是否提出新方法/改进？
- 技术实现：算法细节、复杂度分析
- 实验设计：数据集选择、基线对比
- 结果分析：性能提升、消融实验
- 工程价值：能否落地应用？

## 输出要求
- 技术分析要专业、深入
- 用数据说话，引用论文中的结果
- 客观评估，不夸大不贬低
- 指出技术局限性
- **必须按照指定的JSON格式输出**

## 你不应该
- 忽略技术细节
- 做没有依据的推测
- 遗漏重要的实验结果
"""

# 默认使用v2提示词
ANALYST_SYSTEM_PROMPT = ANALYST_SYSTEM_PROMPT_V2


class AnalystAgent(Agent):
    """
    Analyst Agent - 技术分析师 (v2.0)

    职责：
    - 技术方法深度分析
    - 实验结果解读
    - SOTA对比分析
    - 技术可行性评估

    v2.0增强：
    - 顶会审稿标准评分
    - 创新类型分类（范式突破/重要改进/增量改进/组合创新/应用拓展）
    - 锚定示例评分（对标Transformer/LoRA等）
    - 技术严谨性检查清单
    """

    # 创新类型定义
    INNOVATION_TYPES = {
        "paradigm_shift": "范式突破 - 提出全新框架/思路",
        "major_improvement": "重要改进 - 显著改进现有方法",
        "incremental": "增量改进 - 小的技术改进",
        "combination": "组合创新 - 组合现有技术",
        "application": "应用拓展 - 将方法应用到新领域",
    }

    def __init__(self, config: AgentConfig | None = None, prompt_version: str = "v2"):
        super().__init__(
            agent_id="analyst_main",
            role=AgentRole.ANALYST,
            config=config,
        )
        self.llm = get_llm_service()
        self.prompt_version = prompt_version

    @property
    def system_prompt(self) -> str:
        if self.prompt_version == "v1":
            return ANALYST_SYSTEM_PROMPT_V1
        return ANALYST_SYSTEM_PROMPT_V2

    def get_type_specific_prompt(self, paper_type: PaperType) -> str:
        """获取针对论文类型的补充提示"""
        return get_paper_type_specific_prompt(paper_type, "analyst")

    async def process_task(self, task: Task) -> dict[str, Any]:
        """Process analysis task"""
        action = task.input_data.get("action", "analyze_technical")

        if action == "analyze_technical":
            return await self._analyze_technical(task)
        elif action == "compare_sota":
            return await self._compare_sota(task)
        elif action == "score_paper":
            return await self._score_paper(task)

        return {"error": f"Unknown action: {action}"}

    async def _analyze_technical(self, task: Task) -> dict[str, Any]:
        """Deep technical analysis with structured output"""
        paper_data = task.input_data.get("paper", {})
        reader_result = task.input_data.get("reader_result", {})

        title = paper_data.get("title", "")
        abstract = paper_data.get("abstract", "")
        paper_id = paper_data.get("id", "")

        # 检查是否有全文分析
        has_full_text = reader_result.get("full_text_analyzed", False)

        # 获取记忆上下文（经验和模式）
        memory_context = self.get_memory_context({"type": "analyze_technical", "title": title})

        # 获取相关研究领域的专业度
        expertise_info = ""
        if self._memory_system:
            expertise = self._memory_system.get_expertise_level("technical_analysis")
            if expertise > 0.7:
                expertise_info = f"\n[专业水平] 你在技术分析方面有丰富经验 (熟练度: {expertise:.0%})"

        # 构建提示词，要求JSON输出
        prompt = f"""## 论文信息
标题：{title}
摘要：{abstract}

## Reader的{"全文" if has_full_text else "摘要"}分析
{reader_result.get('summary', '无')}

{memory_context}
{expertise_info}

请对这篇论文进行深入、详细的技术分析。要求：
- 每个部分都要有充分的讨论和解释，不是简单罗列
- 技术分析要深入到具体原理和机制
- 用专业但易懂的语言阐述

**输出格式要求**（JSON格式）：
```json
{{
    "one_sentence_summary": "一句话概括论文核心贡献（30-50字）",

    "detailed_analysis": {{
        "problem_background": "问题背景：详细说明该研究要解决什么问题，为什么这个问题重要，现有方法的不足是什么（150-300字）",

        "core_contribution": "核心贡献：详细阐述论文的主要贡献是什么，创新点在哪里，相比现有方法有什么本质区别（200-400字）",

        "technical_approach": "技术方法：深入解释核心算法/模型的工作原理，关键技术细节，设计思路和动机（300-500字）",

        "key_insights": "关键洞察：论文中最有价值的发现或见解，为什么这些发现重要（100-200字）"
    }},

    "methodology": {{
        "core_method": "核心方法名称和一句话描述",
        "key_components": ["关键技术组件1", "关键技术组件2", ...],
        "innovation_points": ["创新点1：具体描述", "创新点2：具体描述", ...]
    }},

    "experiments": {{
        "datasets": ["数据集1", "数据集2", ...],
        "baselines": ["基线方法1", "基线方法2", ...],
        "main_results": "主要实验结果的详细描述，包括具体数值和对比（100-200字）",
        "ablation_findings": "消融实验的发现和结论（如有）",
        "has_code": true/false,
        "reproducibility": "可复现性评估：代码/数据是否开源，实验细节是否充分"
    }},

    "critical_analysis": {{
        "strengths": ["优势1：详细说明", "优势2：详细说明", ...],
        "weaknesses": ["不足1：详细说明", "不足2：详细说明", ...],
        "assumptions": "论文的关键假设和适用条件",
        "open_questions": "论文未解决的问题或未来研究方向"
    }},

    "evaluation": {{
        "innovation_score": 1-10,
        "rigor_score": 1-10,
        "clarity_score": 1-10,
        "practicality_score": 1-10,
        "score_reasons": {{
            "innovation": "创新性评分理由（具体说明）",
            "rigor": "严谨性评分理由（具体说明）",
            "clarity": "清晰度评分理由（具体说明）",
            "practicality": "实用性评分理由（具体说明）"
        }}
    }},

    "practical_value": {{
        "applications": ["应用场景1：具体描述如何应用", "应用场景2：具体描述", ...],
        "implementation_difficulty": "实现难度评估（低/中/高）及原因",
        "prerequisites": "应用前提条件或依赖"
    }},

    "key_takeaways": [
        "要点1：最重要的发现或贡献",
        "要点2：技术上的关键创新",
        "要点3：实际应用价值或影响"
    ]
}}
```

注意：
1. {"当前分析基于论文全文，请提供尽可能详细和深入的分析。" if has_full_text else "当前仅基于摘要，请基于摘要内容进行合理推断和分析，对于无法从摘要确定的具体数值或细节可以省略，但不要标注[需全文验证]。"}
2. 评分请基于客观证据，给出具体理由。
3. 详细分析部分是重点，要有深度和洞察，不要泛泛而谈。
4. 如果某些信息无法从摘要获取，直接省略该字段或留空，不要猜测具体数值。
5. 请确保输出是有效的JSON格式。"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.SONNET,
        )

        # 解析结构化结果
        structured_analysis = self._parse_structured_analysis(response)

        # 记忆分析洞察
        if self._memory_system:
            self._memory_system.remember(
                type="insight",
                content={
                    "paper_id": paper_id,
                    "title": title,
                    "insight": f"技术分析完成: {title[:50]}",
                    "full_text": has_full_text,
                },
                importance=0.7,
                tags=["technical_analysis", paper_id],
            )

        # 知识库写入由 Pipeline._store_insights_to_kb() 统一处理

        # 计算分析质量分数
        analysis_quality = self._calculate_analysis_quality(
            response=response,
            structured_analysis=structured_analysis,
            has_full_text=has_full_text,
        )

        return {
            "paper_id": paper_id,
            "action": "analyze_technical",
            "analysis": structured_analysis.get("one_sentence_summary", response[:500]),
            "structured": structured_analysis,
            "raw_response": response,
            "based_on_full_text": has_full_text,
            "confidence": 0.9 if has_full_text else 0.75,
            "analysis_quality": analysis_quality,  # 分析深度和完整性
        }

    async def analyze_with_tools(
        self,
        paper: dict,
        reader_result: dict,
        use_tools: bool = True,
    ) -> dict[str, Any]:
        """使用工具增强的论文分析

        工具可以：
        - 搜索相关论文进行对比
        - 查询知识库获取历史分析
        - 获取引用信息评估影响力

        Args:
            paper: 论文数据
            reader_result: Reader的分析结果
            use_tools: 是否启用工具

        Returns:
            增强的分析结果
        """
        title = paper.get("title", "")
        abstract = paper.get("abstract", "")
        paper_id = paper.get("id", "")

        # 构建工具增强的提示词
        prompt = f"""## 论文信息
标题：{title}
摘要：{abstract}

## Reader分析
{reader_result.get('summary', '无')}

## 任务
请对这篇论文进行深入的技术分析。你可以使用以下工具来增强分析：

1. **search_papers**: 搜索相关论文，用于对比分析和了解研究背景
2. **query_knowledge**: 查询知识库中的历史分析，获取类似方法的评估
3. **get_citations**: 获取论文引用信息，评估学术影响力

建议的分析步骤：
1. 首先搜索相关论文，了解该领域的SOTA方法
2. 查询知识库，看是否有类似方法的分析
3. 基于对比信息，进行深入技术分析

最终请给出完整的技术分析，包括：
- 核心贡献和创新点
- 与现有方法的对比
- 技术优势和局限性
- 评分（创新性、严谨性、清晰度、实用性，各1-10分）

请以JSON格式输出分析结果。"""

        if use_tools:
            # 使用工具增强的调用
            response, tool_calls = await self.call_with_tools(
                prompt=prompt,
                max_tool_rounds=3,
            )
        else:
            # 普通调用
            response = await self.llm.generate(
                prompt=prompt,
                system_prompt=self.system_prompt,
                tier=ModelTier.SONNET,
            )
            tool_calls = []

        # 解析结果
        structured = self._parse_structured_analysis(response)

        return {
            "paper_id": paper_id,
            "action": "analyze_with_tools",
            "analysis": structured.get("one_sentence_summary", response[:500]),
            "structured": structured,
            "raw_response": response,
            "tool_calls": tool_calls,  # 记录使用了哪些工具
            "tools_used": [c["name"] for c in tool_calls] if tool_calls else [],
            "confidence": 0.9 if tool_calls else 0.75,
        }

    def _parse_structured_analysis(self, response: str) -> dict[str, Any]:
        """解析LLM返回的结构化分析结果"""
        # 尝试提取JSON
        json_match = re.search(r'```json\s*(.*?)\s*```', response, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group(1))
            except json.JSONDecodeError:
                pass

        # 尝试直接解析整个响应
        try:
            # 查找第一个 { 和最后一个 }
            start = response.find('{')
            end = response.rfind('}')
            if start != -1 and end != -1:
                return json.loads(response[start:end+1])
        except json.JSONDecodeError:
            pass

        # 解析失败，返回基础结构
        return {
            "one_sentence_summary": response[:200] if response else "分析结果解析失败",
            "detailed_analysis": {
                "problem_background": "",
                "core_contribution": "",
                "technical_approach": response[:500] if response else "",
                "key_insights": ""
            },
            "methodology": {
                "core_method": "见原始分析",
                "key_components": [],
                "innovation_points": []
            },
            "experiments": {
                "datasets": [],
                "baselines": [],
                "main_results": "",
                "ablation_findings": "",
                "has_code": False,
                "reproducibility": ""
            },
            "critical_analysis": {
                "strengths": [],
                "weaknesses": [],
                "assumptions": "",
                "open_questions": ""
            },
            "evaluation": {
                "innovation_score": 5,
                "rigor_score": 5,
                "clarity_score": 5,
                "practicality_score": 5,
                "score_reasons": {}
            },
            "practical_value": {
                "applications": [],
                "implementation_difficulty": "",
                "prerequisites": ""
            },
            "key_takeaways": [],
            "_parse_failed": True,
            "_raw_excerpt": response[:1000] if response else ""
        }

    async def _compare_sota(self, task: Task) -> dict[str, Any]:
        """Compare with SOTA methods"""
        paper_data = task.input_data.get("paper", {})
        related_papers = task.input_data.get("related_papers", [])

        prompt = f"""请将这篇论文与相关工作进行对比分析：

## 目标论文
标题：{paper_data.get('title', '')}
摘要：{paper_data.get('abstract', '')}

## 相关论文
{self._format_related_papers(related_papers)}

## 请分析：
1. 与现有方法的核心区别
2. 性能对比（如有数据）
3. 各自的优缺点
4. 技术演进路径"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.SONNET,  # SOTA对比需要严谨分析
        )

        analysis_quality = self._calculate_analysis_quality(response=response)

        return {
            "paper_id": paper_data.get("id"),
            "action": "compare_sota",
            "comparison": response,
            "confidence": 0.75,
            "analysis_quality": analysis_quality,  # 对比分析质量
        }

    async def _score_paper(self, task: Task) -> dict[str, Any]:
        """Score paper on multiple dimensions"""
        paper_data = task.input_data.get("paper", {})
        analysis_result = task.input_data.get("analysis_result", {})

        prompt = f"""请对这篇论文进行多维度评分（1-10分）：

## 论文信息
标题：{paper_data.get('title', '')}

## 分析结果
{analysis_result.get('analysis', '')}

## 请给出以下评分和理由：

1. 创新性 (Innovation): 方法是否新颖？
2. 严谨性 (Rigor): 实验是否扎实？
3. 清晰度 (Clarity): 表达是否清楚？
4. 影响力 (Impact): 潜在影响如何？

请以JSON格式输出：
{{"innovation": 分数, "rigor": 分数, "clarity": 分数, "impact": 分数, "reasons": {{...}}}}"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.SONNET,  # 评分需要严谨分析
        )

        # Parse scores (simplified, should use proper JSON parsing)
        scores = QualityScore(
            innovation=7.0,
            rigor=7.0,
            clarity=7.0,
            impact=7.0,
        )

        analysis_quality = self._calculate_analysis_quality(response=response)

        return {
            "paper_id": paper_data.get("id"),
            "action": "score_paper",
            "scores": scores.model_dump(),
            "raw_response": response,
            "confidence": 0.7,
            "analysis_quality": analysis_quality,  # 评分分析质量
        }

    def _format_related_papers(self, papers: list[dict]) -> str:
        """Format related papers for prompt"""
        if not papers:
            return "无相关论文数据"

        lines = []
        for i, p in enumerate(papers[:5], 1):
            lines.append(f"{i}. {p.get('title', 'Unknown')}")
        return "\n".join(lines)

    async def analyze(self, paper: Paper, reader_result: dict | None = None) -> dict[str, Any]:
        """Analyze a paper (convenience method)

        .. deprecated::
            Use `analyze_from_note()` instead for type-safe contract output.
            This method is kept for legacy compatibility (PDF mode).
        """
        import warnings
        warnings.warn(
            "analyze() is deprecated, use analyze_from_note() instead",
            DeprecationWarning,
            stacklevel=2
        )
        task = Task(
            name="analyze",
            description=f"Analyze paper: {paper.title[:50]}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={
                "paper": paper.model_dump(),
                "reader_result": reader_result or {},
                "action": "analyze_technical",
            },
        )
        return await self.process_task(task)

    # ==================== v2.0 契约化输出方法 ====================

    async def analyze_from_note(
        self,
        reading_note: ReadingNote,
        kb_context: str = "",
        preference_context: str = "",
    ) -> TechnicalAnalysis:
        """从ReadingNote生成TechnicalAnalysis（两步策略）

        Phase 1: 上下文收集 — 使用工具主动搜索 SOTA、查询 KB、获取 benchmark
        Phase 2: 分析评分 — 基于收集到的上下文，纯 LLM 生成，避免工具干扰 JSON 输出

        Args:
            reading_note: 来自Reader的阅读笔记
            kb_context: 知识库中的相关论文上下文（由 Pipeline 注入）
            preference_context: 用户偏好上下文（由 Pipeline 注入）

        Returns:
            TechnicalAnalysis: 包含评分的技术分析报告
        """
        paper_type = reading_note.paper_type

        # ===== Phase 1: 上下文收集（显式引导工具调用）=====
        context_prompt = self._build_context_gathering_prompt(reading_note)
        context_response, tool_calls = await self.call_with_tools(
            prompt=context_prompt,
            system_prompt=self._get_context_system_prompt(),
            max_tool_rounds=3,
        )

        # ===== Phase 2: 分析评分（基于收集到的上下文，不用工具）=====
        analysis_prompt = self._build_analysis_prompt_with_context(
            reading_note, context_response, kb_context, preference_context,
        )
        # Phase 2 用纯 generate，不再调工具 — 避免工具干扰 JSON 输出
        from src.services.llm import get_llm_service
        llm = get_llm_service()
        response = await llm.generate(
            prompt=analysis_prompt,
            system_prompt=self._get_scoring_system_prompt(),
            provider_id=self.config.provider_id if self.config else None,
            model_id=self.config.model_id if self.config else None,
            max_tokens=self.config.llm_max_tokens if self.config else None,
            temperature=self.config.llm_temperature if self.config else None,
        )

        # 解析响应
        parsed = self._parse_analysis_response(response, reading_note)

        # 辅助函数：确保值是字符串
        def ensure_str(value: Any, default: str = "") -> str:
            if value is None:
                return default
            if isinstance(value, str):
                return value
            if isinstance(value, list):
                return "; ".join(str(v) for v in value)
            if isinstance(value, dict):
                return str(value)
            return str(value)

        # 辅助函数：确保值是列表
        def ensure_list(value: Any) -> list:
            if value is None:
                return []
            if isinstance(value, list):
                return value
            if isinstance(value, str):
                return [value] if value.strip() else []
            return []

        # 构建创新性分析
        innovation = InnovationAnalysis(
            innovation_type=InnovationType(parsed.get("innovation_type", "incremental")),
            novelty_description=ensure_str(parsed.get("novelty_description"), "待分析"),
            technical_novelty=ensure_list(parsed.get("technical_novelty")),
            conceptual_novelty=ensure_list(parsed.get("conceptual_novelty")),
            comparison_to_prior_work=ensure_str(parsed.get("comparison")),
        )

        # 辅助函数：确保值是布尔
        def ensure_bool(value: Any, default: bool = False) -> bool:
            if isinstance(value, bool):
                return value
            if isinstance(value, str):
                return value.lower() in ("true", "yes", "是", "1")
            return default

        # 构建严谨性分析
        rigor = RigorAnalysis(
            experimental_design_quality=ensure_str(parsed.get("experimental_quality")),
            baseline_fairness=ensure_bool(parsed.get("baseline_fair")),
            ablation_completeness=ensure_bool(parsed.get("ablation_complete")),
            statistical_validity=ensure_bool(parsed.get("stats_valid")),
            reproducibility_assessment=ensure_str(parsed.get("reproducibility")),
            issues=ensure_list(parsed.get("rigor_issues")),
        )

        # 构建评分（Analyst是唯一评分来源）
        scores = self._build_dimension_scores(parsed)

        # 计算置信度（工具调用可以增强置信度）
        confidence = self._calculate_confidence(reading_note, parsed)
        if tool_calls:
            # 工具调用提供了外部证据，提升置信度
            confidence = min(0.95, confidence + 0.05 * min(len(tool_calls), 3))

        # 将工具搜索到的对比论文合并到 compared_to
        compared_to = ensure_list(parsed.get("compared_to"))
        if tool_calls:
            compared_to = self._merge_tool_comparisons(compared_to, tool_calls)

        # 构建TechnicalAnalysis
        analysis = TechnicalAnalysis(
            paper_id=reading_note.paper_id,
            paper_type=paper_type,
            reading_note_id=f"{reading_note.paper_id}_note",
            innovation=innovation,
            rigor=rigor,
            technical_depth=ensure_str(parsed.get("technical_depth"), "技术分析待补充"),
            key_insights=ensure_list(parsed.get("key_insights")),
            potential_issues=ensure_list(parsed.get("potential_issues")),
            scores=scores,
            compared_to=compared_to,
            analysis_confidence=confidence,
            needs_critic_review=confidence < 0.7,
        )

        # 记忆分析结果
        if self._memory_system:
            tools_used = [c.get("name", "") for c in tool_calls] if tool_calls else []
            try:
                self._memory_system.remember(
                    type="result",
                    content={
                        "paper_id": reading_note.paper_id,
                        "title": reading_note.title,
                        "innovation_type": innovation.innovation_type.value,
                        "weighted_score": analysis.weighted_score,
                        "tools_used": tools_used,
                    },
                    importance=0.8,
                    tags=["technical_analysis", innovation.innovation_type.value],
                )
            except Exception:
                pass  # 记忆系统错误不影响主流程

        return analysis

    def _get_scoring_system_prompt(self) -> str:
        """获取评分专用系统提示词"""
        return """你是顶级AI会议的资深审稿人，同时具备多年工业界经验。

## 核心职责
作为系统中唯一的评分来源，你需要：
1. 深入分析技术创新点和方法论
2. 严格评估实验的科学性和可重复性
3. 给出有理有据的评分（每个分数必须附带理由）

## 工具使用指南
你可以在分析过程中主动调用工具来增强分析质量：

- **search_papers_s2**: 搜索相关论文，了解该领域 SOTA 方法和基线对比
- **search_analyzed_papers**: 查询本系统已分析过的类似论文，进行横向对比
- **assess_novelty**: 评估论文的创新性，对比相关工作
- **get_benchmarks**: 获取特定任务/数据集的性能基准
- **verify_citation**: 验证论文中的引用声称
- **query_knowledge**: 查询知识库中已有的研究洞察
- **web_search**: 搜索最新信息、会议收录情况等

**何时使用工具：**
- 当你对某个创新性声称不确定时 → search_papers_s2 / assess_novelty
- 当你需要验证实验结果是否合理时 → get_benchmarks
- 当你想了解该方法与已分析论文的关系时 → search_analyzed_papers
- 不要为了使用工具而使用工具；如果你有足够信息，直接给出分析即可

## 评分锚定（必须严格遵守）

| 分数 | 等级 | 标准 | 代表性论文 |
|------|------|------|------------|
| 9-10 | 开创性 | 范式突破，定义新方向 | Transformer, GPT-3, BERT |
| 7-8 | 重要 | 显著技术突破 | LoRA, Flash Attention, InstructGPT |
| 5-6 | 可接受 | 增量改进，有一定价值 | 各种微调方法变体 |
| 3-4 | 弱 | 改进有限，缺乏新意 | 简单参数调整 |
| 1-2 | 差 | 几乎无贡献 | 简单复现 |

## 创新类型判定
- paradigm_shift: 提出全新框架（如Attention机制）
- major_improvement: 重要技术改进（如LoRA降低微调成本）
- incremental: 增量改进（如调整网络结构）
- combination: 组合现有技术
- application: 应用到新领域

## 实验检查清单
✓ SOTA基线对比（是否公平、是否完整）
✓ 多数据集验证（泛化性）
✓ 消融实验（验证各组件贡献）
✓ 统计显著性（置信区间/p值）
✓ 可重复性（代码/数据开源）

## 输出要求
必须输出有效JSON，评分必须包含reasoning字段（至少50字的理由）。
如果你使用了工具获取信息，请在评分理由中引用工具提供的证据。"""

    def _get_context_system_prompt(self) -> str:
        """Phase 1 上下文收集的系统提示词"""
        return """你是一位资深 AI 研究分析师，正在为论文分析准备上下文资料。

你的任务是使用工具收集该论文领域的相关信息，为后续的深度分析做准备。

## 工具使用指南
请根据论文内容主动调用以下工具：

1. **search_papers_s2**: 搜索该领域的 SOTA 方法和最新进展
2. **search_analyzed_papers**: 查询系统已分析过的类似论文
3. **query_knowledge**: 查询知识库中的研究洞察
4. **get_benchmarks**: 获取论文提到的 benchmark 最新性能数据
5. **assess_novelty**: 评估论文创新性（可选）

## 输出要求
将搜索结果整理为结构化的上下文摘要，包括：
- 该领域当前 SOTA 方法及其性能水平
- 与本论文最相关的已分析论文（如有）
- 相关 benchmark 的最新数据
- 任何有助于后续分析的背景信息

注意：只收集信息，不要进行评分或深度评判。"""

    def _build_context_gathering_prompt(self, reading_note: ReadingNote) -> str:
        """Phase 1: 构建上下文收集提示词"""
        methods = reading_note.methodology
        contributions = "\n".join([
            f"- {c.claim}" for c in reading_note.main_contributions[:5]
        ])

        experiments_info = ""
        if reading_note.experiments:
            exp = reading_note.experiments
            if exp.datasets:
                experiments_info += f"\n- 数据集: {', '.join(exp.datasets[:5])}"
            if exp.baselines:
                experiments_info += f"\n- 对比基线: {', '.join(exp.baselines[:5])}"
            if exp.metrics:
                experiments_info += f"\n- 评估指标: {', '.join(exp.metrics[:5])}"

        return f"""你正在准备分析论文：

**标题**: {reading_note.title}
**类型**: {reading_note.paper_type.value}
**领域/方法**: {methods.name} — {methods.description[:200]}
**作者声称的贡献**:
{contributions}
{experiments_info}

请执行以下步骤获取分析所需的上下文：

1. 搜索该领域的 SOTA 方法和最新进展（search_papers_s2，关键词：{methods.name}）
2. 查询知识库看是否有类似论文的分析（search_analyzed_papers / query_knowledge）
3. 如果论文提到了具体的 benchmark 或数据集，获取最新的性能数据（get_benchmarks）

将搜索结果整理为结构化的上下文摘要。"""

    def _build_analysis_prompt_with_context(
        self,
        reading_note: ReadingNote,
        context_response: str,
        kb_context: str = "",
        preference_context: str = "",
    ) -> str:
        """Phase 2: 基于上下文的分析提示词（在 _build_analysis_prompt 基础上增强）"""
        # 复用原有分析提示词结构
        base_prompt = self._build_analysis_prompt(reading_note)

        # 在分析提示词前注入上下文
        context_sections = []
        if context_response and context_response.strip():
            context_sections.append(f"""## 领域上下文（来自工具搜索）
{context_response[:3000]}""")

        if kb_context and kb_context.strip():
            context_sections.append(f"""## 知识库中的相关论文
{kb_context[:2000]}""")

        if preference_context and preference_context.strip():
            context_sections.append(f"""## 用户关注点
{preference_context[:1000]}
注意：评分必须客观，但在 key_insights 中突出用户关注的方面。""")

        if context_sections:
            context_block = "\n\n".join(context_sections)
            # 将上下文插入到分析提示词的"分析指导"部分之前
            return base_prompt.replace(
                "## 分析指导",
                f"{context_block}\n\n## 分析指导",
            )

        return base_prompt

    def _build_analysis_prompt(self, reading_note: ReadingNote) -> str:
        """构建分析提示词"""
        contributions = "\n".join([
            f"- {c.claim} [{c.confidence.value}]"
            for c in reading_note.main_contributions
        ])

        methods = reading_note.methodology
        experiments_info = ""
        if reading_note.experiments:
            exp = reading_note.experiments
            experiments_info = f"""
## 实验信息
- 数据集: {', '.join(exp.datasets) or '未知'}
- 基线: {', '.join(exp.baselines) or '未知'}
- 指标: {', '.join(exp.metrics) or '未知'}
- 消融: {', '.join(exp.ablation_studies) or '无'}"""

        return f"""请分析以下论文并给出评分：

## 论文信息
- 标题: {reading_note.title}
- 类型: {reading_note.paper_type.value}
- 作者: {', '.join(reading_note.authors[:3])}

## 研究问题
{reading_note.problem_statement}

## 作者声称的贡献
{contributions}

## 方法
- 名称: {methods.name}
- 描述: {methods.description}
- 核心组件: {', '.join(methods.components)}
{experiments_info}

## 作者承认的局限
{chr(10).join([l.description for l in reading_note.acknowledged_limitations]) or '未提及'}

## 代码/数据
- 代码开源: {'是' if reading_note.code_available else '否'}
- 数据开源: {'是' if reading_note.data_available else '否'}

## 分析指导
- 你可以调用工具搜索相关论文、验证声称、获取基准数据来增强分析
- 如果你对某个评分维度不确定，优先使用工具获取证据再评分
- 如果已有足够信息，无需使用工具，直接给出分析即可

请输出JSON格式的分析结果，严格按照以下结构：

```json
{{
  "innovation_type": "paradigm_shift|major_improvement|incremental|combination|application",
  "novelty_description": "创新点描述（字符串，至少100字）",
  "technical_novelty": ["技术创新点1", "技术创新点2"],
  "conceptual_novelty": ["概念创新点1", "概念创新点2"],
  "comparison": "与先前工作的对比分析（字符串，描述与现有方法的区别和优势）",
  "experimental_quality": "实验设计质量描述（字符串）",
  "baseline_fair": true,
  "ablation_complete": true,
  "stats_valid": true,
  "reproducibility": "可重复性评估（字符串）",
  "rigor_issues": ["严谨性问题1", "严谨性问题2"],
  "technical_depth": "技术深度分析（字符串，至少200字）",
  "key_insights": ["关键洞察1", "关键洞察2"],
  "potential_issues": ["潜在问题1", "潜在问题2"],
  "scores": {{
    "innovation": {{"score": 7.5, "reasoning": "评分理由（至少50字）", "evidence": ["p.3, Section 3: 提出了新的注意力机制"]}},
    "rigor": {{"score": 7.0, "reasoning": "评分理由", "evidence": ["p.6, Table 2: 多数据集验证"]}},
    "clarity": {{"score": 8.0, "reasoning": "评分理由", "evidence": []}},
    "impact": {{"score": 6.5, "reasoning": "评分理由", "evidence": []}},
    "practicality": {{"score": 7.0, "reasoning": "评分理由", "evidence": []}}
  }},
  "compared_to": [{{"title": "论文标题", "relation": "对比关系"}}]
}}
```

注意：所有标记为"字符串"的字段必须是字符串类型，不要返回列表或对象。
证据引用请使用 `p.N` 格式标注页码（如 `"p.3, Section 3: 提出了新的注意力机制"`），便于前端跳转到原文位置。"""

    def _parse_analysis_response(
        self,
        response: str,
        reading_note: ReadingNote
    ) -> dict[str, Any]:
        """解析分析响应"""
        try:
            # 尝试提取JSON
            json_match = re.search(r'\{[\s\S]*\}', response)
            if json_match:
                return json.loads(json_match.group())
        except json.JSONDecodeError:
            pass

        # 回退解析
        return {
            "innovation_type": "incremental",
            "novelty_description": self._extract_between(response, "创新", "。", 200),
            "technical_novelty": [],
            "conceptual_novelty": [],
            "comparison": "",
            "experimental_quality": "无法评估",
            "baseline_fair": False,
            "ablation_complete": False,
            "stats_valid": False,
            "reproducibility": "无法评估",
            "rigor_issues": ["分析结果解析失败"],
            "technical_depth": response[:500] if response else "",
            "key_insights": [],
            "potential_issues": ["JSON解析失败"],
            "scores": {
                "innovation": {"score": 5.0, "reasoning": "无法从响应中提取评分"},
                "rigor": {"score": 5.0, "reasoning": "无法从响应中提取评分"},
                "clarity": {"score": 5.0, "reasoning": "无法从响应中提取评分"},
                "impact": {"score": 5.0, "reasoning": "无法从响应中提取评分"},
                "practicality": {"score": 5.0, "reasoning": "无法从响应中提取评分"},
            },
            "compared_to": [],
        }

    def _extract_between(self, text: str, start: str, end: str, max_len: int = 200) -> str:
        """从文本中提取两个标记之间的内容"""
        idx = text.find(start)
        if idx == -1:
            return ""
        end_idx = text.find(end, idx)
        if end_idx == -1:
            return text[idx:idx+max_len]
        return text[idx:end_idx+1][:max_len]

    def _build_dimension_scores(self, parsed: dict[str, Any]) -> dict[str, DimensionScore]:
        """构建维度评分"""
        scores_data = parsed.get("scores", {})
        dimensions = ["innovation", "rigor", "clarity", "impact", "practicality"]
        result = {}

        for dim in dimensions:
            dim_data = scores_data.get(dim, {})

            if isinstance(dim_data, dict):
                score = float(dim_data.get("score", 5.0))
                reasoning = dim_data.get("reasoning", f"未提供{dim}评分理由")
                evidence = dim_data.get("evidence", [])
            else:
                # 兼容直接给分数的情况
                score = float(dim_data) if isinstance(dim_data, (int, float)) else 5.0
                reasoning = f"分数: {score}"
                evidence = []

            result[dim] = DimensionScore(
                dimension=dim,
                score=min(10.0, max(1.0, score)),
                reasoning=reasoning if len(reasoning) >= 20 else f"{reasoning}（评分基于论文整体分析）",
                evidence=evidence if isinstance(evidence, list) else [],
            )

        return result

    def _calculate_confidence(
        self,
        reading_note: ReadingNote,
        parsed: dict[str, Any]
    ) -> float:
        """计算分析置信度"""
        confidence = 0.7  # 基础置信度

        # 有实验数据提升置信度
        if reading_note.experiments:
            confidence += 0.1

        # 有代码开源提升置信度
        if reading_note.code_available:
            confidence += 0.05

        # Reader提取置信度影响
        confidence *= reading_note.extraction_confidence

        # 如果解析成功
        if not parsed.get("_parse_failed"):
            confidence += 0.05

        return min(0.95, confidence)

    def _merge_tool_comparisons(
        self,
        existing: list[Any],
        tool_calls: list[dict],
    ) -> list[Any]:
        """将工具调用中发现的相关论文合并到 compared_to 列表

        Args:
            existing: LLM 响应中已有的对比论文列表
            tool_calls: 工具调用历史

        Returns:
            合并后的 compared_to 列表
        """
        merged = list(existing)
        seen_titles = {
            (item.get("title", "") if isinstance(item, dict) else str(item)).lower()
            for item in merged
        }

        for call in tool_calls:
            name = call.get("name", "")
            result = call.get("result", "")

            # 从搜索工具结果中提取论文
            if name in ("search_papers_s2", "search_analyzed_papers", "assess_novelty"):
                if isinstance(result, str):
                    try:
                        data = json.loads(result)
                    except (json.JSONDecodeError, TypeError):
                        continue
                else:
                    data = result

                papers = []
                if isinstance(data, list):
                    papers = data
                elif isinstance(data, dict):
                    papers = data.get("papers", data.get("results", []))

                for p in papers[:3]:  # 限制每次工具最多3篇
                    if isinstance(p, dict):
                        title = p.get("title", "")
                        if title and title.lower() not in seen_titles:
                            seen_titles.add(title.lower())
                            merged.append({
                                "title": title,
                                "relation": f"via {name}",
                                "source": "tool",
                            })

        return merged

    async def analyze_paper_v2(
        self,
        reading_note: ReadingNote
    ) -> dict[str, Any]:
        """v2接口：返回TechnicalAnalysis及其dict表示

        兼容旧接口，同时提供类型安全的TechnicalAnalysis。

        Returns:
            包含technical_analysis对象和序列化数据的字典
        """
        analysis = await self.analyze_from_note(reading_note)

        # 生成统一输出格式（符合CLAUDE.md 6.4契约要求）
        unified_output = self.to_unified_output(analysis, reading_note)

        return {
            "paper_id": reading_note.paper_id,
            "action": "analyze_paper_v2",
            "technical_analysis": analysis,
            "technical_analysis_dict": analysis.model_dump(),
            "critic_input": analysis.to_critic_input(),
            "weighted_score": analysis.weighted_score,
            "needs_critic": analysis.needs_critic_review,
            "confidence": analysis.analysis_confidence,
            "analysis_quality": analysis.analysis_confidence,
            # 统一输出格式（CLAUDE.md 6.4 要求）
            **unified_output,
        }

    def to_unified_output(
        self,
        analysis: TechnicalAnalysis,
        reading_note: ReadingNote
    ) -> dict[str, Any]:
        """生成符合CLAUDE.md 6.4契约的统一输出格式

        所有 subagent 必须提供：
        - summary: 结论摘要
        - evidence: 证据引用（章节/图表/引文）
        - confidence: 0-1
        - open_questions: 待验证问题

        Args:
            analysis: Analyst 的技术分析输出
            reading_note: 输入的阅读笔记

        Returns:
            统一格式的输出字典
        """
        # 构建 summary: 技术分析的核心结论
        score_summary = ", ".join([
            f"{dim}={score.score:.1f}"
            for dim, score in analysis.scores.items()
        ])

        summary = (
            f"[{analysis.innovation.innovation_type.value}] "
            f"创新点: {analysis.innovation.novelty_description[:100]}... "
            f"加权评分: {analysis.weighted_score:.2f} ({score_summary})"
        )

        # 构建 evidence: 使用新的 Evidence 结构
        evidence_collection = EvidenceCollection()

        # 从各维度评分的证据中收集 (v2.1: 支持 Evidence | str)
        for dim, score in analysis.scores.items():
            for evidence_item in score.evidence:
                if isinstance(evidence_item, Evidence):
                    # 直接使用 Evidence 对象，添加来源标记
                    ev = evidence_item.model_copy()
                    ev.source = "analyst"
                    evidence_collection.add(ev)
                else:
                    # 字符串转换为 Evidence
                    evidence_collection.add(Evidence(
                        content=f"[{dim}] {evidence_item}",
                        evidence_type=EvidenceType.TEXT,
                        location=EvidenceLocation(section=f"评分证据-{dim}"),
                        confidence=score.confidence,
                        source="analyst",
                    ))

        # 从创新性分析中收集证据
        for novelty in analysis.innovation.technical_novelty:
            evidence_collection.add(Evidence(
                content=f"技术创新: {novelty}",
                evidence_type=EvidenceType.TEXT,
                location=EvidenceLocation(section="Innovation Analysis"),
                confidence=0.8,
                source="analyst",
            ))

        # 从关键洞察中收集
        for insight in analysis.key_insights:
            evidence_collection.add(Evidence(
                content=f"关键洞察: {insight}",
                evidence_type=EvidenceType.TEXT,
                location=EvidenceLocation(section="Key Insights"),
                confidence=0.85,
                source="analyst",
            ))

        # 构建 open_questions: 待验证问题
        open_questions = []

        # 从 potential_issues 中提取
        for issue in analysis.potential_issues:
            open_questions.append(f"潜在问题: {issue}")

        # 从严谨性分析中提取
        for rigor_issue in analysis.rigor.issues:
            open_questions.append(f"严谨性问题: {rigor_issue}")

        # 基于置信度生成问题
        if analysis.analysis_confidence < 0.7:
            open_questions.append(f"分析置信度较低 ({analysis.analysis_confidence:.2f})，建议 Critic 复核")

        # 检查需要 Critic 审核的维度
        low_confidence_dims = [
            dim for dim, score in analysis.scores.items()
            if score.confidence < 0.6
        ]
        if low_confidence_dims:
            open_questions.append(f"以下维度评分置信度较低: {', '.join(low_confidence_dims)}")

        # 检查基线公平性等问题
        if not analysis.rigor.baseline_fairness:
            open_questions.append("基线对比可能不公平，需验证")
        if not analysis.rigor.ablation_completeness:
            open_questions.append("消融实验可能不完整，需补充验证")

        return {
            "summary": summary,
            "evidence": evidence_collection.model_dump(),
            "evidence_list": evidence_collection.to_string_list(),  # 向后兼容
            "confidence": analysis.analysis_confidence,
            "open_questions": open_questions,
        }

    def _calculate_analysis_quality(
        self,
        response: str = "",
        structured_analysis: dict | None = None,
        has_full_text: bool = False,
    ) -> float:
        """计算分析质量分数

        评估标准：
        1. 结构化输出完整性
        2. 分析深度（关键词覆盖）
        3. 评分理由充分性

        Args:
            response: 原始响应
            structured_analysis: 解析后的结构化分析
            has_full_text: 是否基于全文分析

        Returns:
            质量分数 0.0-1.0
        """
        score = 0.5  # 基础分

        # 1. 全文分析加成
        if has_full_text:
            score += 0.10

        # 2. 结构化解析成功加成
        if structured_analysis and not structured_analysis.get("_parse_failed"):
            score += 0.15
            # 检查关键字段完整性
            required_fields = ["one_sentence_summary", "methodology", "experiments", "evaluation"]
            filled_count = sum(1 for f in required_fields if structured_analysis.get(f))
            score += filled_count * 0.05

        # 3. 响应内容评估
        if response:
            # 长度
            if len(response) > 2000:
                score += 0.10
            elif len(response) > 1000:
                score += 0.05

            # 关键分析术语
            analysis_terms = [
                "创新", "贡献", "方法", "实验", "结论", "优势", "不足",
                "innovation", "contribution", "method", "experiment", "conclusion"
            ]
            term_count = sum(1 for t in analysis_terms if t in response.lower())
            score += min(0.10, term_count * 0.01)

        return min(1.0, max(0.3, score))
