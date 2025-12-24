"""Analyst Agent - 技术分析专家"""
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
        """Deep technical analysis"""
        paper_data = task.input_data.get("paper", {})
        reader_result = task.input_data.get("reader_result", {})

        title = paper_data.get("title", "")
        abstract = paper_data.get("abstract", "")
        paper_id = paper_data.get("id", "")

        # 检查是否有全文分析
        has_full_text = reader_result.get("full_text_analyzed", False)
        analysis_depth = "全文" if has_full_text else "摘要"

        # 获取记忆上下文（经验和模式）
        memory_context = self.get_memory_context({"type": "analyze_technical", "title": title})

        # 获取相关研究领域的专业度
        expertise_info = ""
        if self._memory_system:
            expertise = self._memory_system.get_expertise_level("technical_analysis")
            if expertise > 0.7:
                expertise_info = f"\n[专业水平] 你在技术分析方面有丰富经验 (熟练度: {expertise:.0%})"

        # 构建提示词，包含全文信息（如果有）
        content_section = f"""## 论文信息
标题：{title}
摘要：{abstract}

## Reader的{"全文" if has_full_text else "摘要"}分析
{reader_result.get('summary', '无')}"""

        prompt = f"""{content_section}

{memory_context}
{expertise_info}

## 请进行深入的技术分析：

### 1. 方法论分析
- 核心算法/模型是什么？
- 与现有方法的关键区别？
- 技术创新点有哪些？

### 2. 实验分析
- 实验设置是否合理？
- 性能提升幅度如何？
- 消融实验说明了什么？

### 3. 技术评价
- 创新性评分（1-10）
- 严谨性评分（1-10）
- 工程实用性评估

### 4. 技术局限
- 方法有什么局限性？
- 适用场景有哪些限制？

注意：{"当前分析基于论文全文，请关注实验细节和技术实现。" if has_full_text else "当前仅基于摘要，请在分析中注明可能需要全文验证的部分。"}"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.SONNET,  # 技术分析需要严谨分析
        )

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
            "analysis": response,
            "based_on_full_text": has_full_text,
            "confidence": 0.9 if has_full_text else 0.75,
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
