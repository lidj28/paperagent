"""Analyst Agent - 技术分析专家"""
import json
import re
from typing import Any, Optional

from src.agents.base import Agent, AgentConfig, AgentRole
from src.models.message import Task
from src.models.paper import Paper
from src.models.analysis import QualityScore
from src.services.llm import get_llm_service, ModelTier


ANALYST_SYSTEM_PROMPT = """你是一位资深的AI技术分析专家(Analyst Agent)。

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


class AnalystAgent(Agent):
    """
    Analyst Agent - 技术分析师

    职责：
    - 技术方法深度分析
    - 实验结果解读
    - SOTA对比分析
    - 技术可行性评估
    """

    def __init__(self, config: AgentConfig | None = None):
        super().__init__(
            agent_id="analyst_main",
            role=AgentRole.ANALYST,
            config=config,
        )
        self.llm = get_llm_service()

    @property
    def system_prompt(self) -> str:
        return ANALYST_SYSTEM_PROMPT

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

        # 存储到知识库
        await self._store_analysis_to_knowledge(paper_id, title, response, paper_data)

        return {
            "paper_id": paper_id,
            "action": "analyze_technical",
            "analysis": structured_analysis.get("one_sentence_summary", response[:500]),
            "structured": structured_analysis,
            "raw_response": response,
            "based_on_full_text": has_full_text,
            "confidence": 0.9 if has_full_text else 0.75,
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

    async def _store_analysis_to_knowledge(
        self,
        paper_id: str,
        title: str,
        analysis: str,
        paper_data: dict
    ) -> None:
        """将分析结果存入知识库"""
        try:
            from src.services.knowledge import get_knowledge_base, PaperKnowledge
            kb = get_knowledge_base()

            # 提取关键信息（简化版）
            knowledge = PaperKnowledge(
                paper_id=paper_id,
                title=title,
                authors=paper_data.get("authors", []),
                key_contributions=[analysis[:500]],  # 截取分析摘要作为贡献
                methods=[],  # 可以从分析中进一步提取
                results_summary=analysis[:300],
                research_area=paper_data.get("categories", [""])[0] if paper_data.get("categories") else "",
            )
            kb.add_paper_knowledge(knowledge)
        except Exception:
            pass  # 知识库操作失败不影响主流程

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

        return {
            "paper_id": paper_data.get("id"),
            "action": "compare_sota",
            "comparison": response,
            "confidence": 0.75,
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

        return {
            "paper_id": paper_data.get("id"),
            "action": "score_paper",
            "scores": scores.model_dump(),
            "raw_response": response,
            "confidence": 0.7,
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
        """Analyze a paper (convenience method)"""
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
