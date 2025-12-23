"""Reader Agent - 论文阅读专家"""
from typing import Any

from src.agents.base import Agent, AgentConfig, AgentRole
from src.models.message import Task
from src.models.paper import Paper
from src.services.llm import get_llm_service, ModelTier, ANALYSIS_PROMPTS


READER_SYSTEM_PROMPT = """你是一位专业的论文阅读专家(Reader Agent)。

## 你的职责
1. 深度阅读论文内容（摘要、方法、实验）
2. 提取关键信息并生成结构化阅读笔记
3. 标记重要段落和创新点
4. 为后续分析Agent提供基础信息

## 输出要求
- 信息提取要准确、完整
- 保持客观，不做主观评价
- 使用结构化格式输出
- 标注信息来源（如"摘要提到..."）

## 你不应该
- 做批判性评价（那是Critic的工作）
- 给出推荐意见（那是Evaluator的工作）
- 遗漏重要信息
"""


class ReaderAgent(Agent):
    """
    Reader Agent - 阅读专家

    职责：
    - 深度阅读论文
    - 提取关键信息
    - 生成结构化阅读笔记
    """

    def __init__(self, config: AgentConfig | None = None):
        super().__init__(
            agent_id="reader_main",
            role=AgentRole.READER,
            config=config,
        )
        self.llm = get_llm_service()

    @property
    def system_prompt(self) -> str:
        return READER_SYSTEM_PROMPT

    async def process_task(self, task: Task) -> dict[str, Any]:
        """Process reading task"""
        action = task.input_data.get("action", "read_abstract")

        if action == "read_abstract":
            return await self._read_abstract(task)
        elif action == "read_full":
            return await self._read_full_paper(task)
        elif action == "extract_info":
            return await self._extract_info(task)

        return {"error": f"Unknown action: {action}"}

    async def _read_abstract(self, task: Task) -> dict[str, Any]:
        """Read and summarize paper abstract"""
        paper_data = task.input_data.get("paper", {})

        if not paper_data:
            return {"error": "No paper data provided"}

        title = paper_data.get("title", "")
        abstract = paper_data.get("abstract", "")

        if not abstract:
            return {"error": "No abstract available", "paper_id": paper_data.get("id")}

        prompt = f"""请阅读以下论文摘要并提取关键信息：

标题：{title}

摘要：{abstract}

请提取：
1. 研究问题（一句话）
2. 解决方法（简要描述）
3. 主要贡献（列举要点）
4. 关键词（3-5个）"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.HAIKU,  # 摘要阅读用轻量模型
        )

        return {
            "paper_id": paper_data.get("id"),
            "action": "read_abstract",
            "summary": response,
            "confidence": 0.85,
        }

    async def _read_full_paper(self, task: Task) -> dict[str, Any]:
        """Read full paper (requires PDF)"""
        pdf_path = task.input_data.get("pdf_path")

        if not pdf_path:
            return {"error": "No PDF path provided"}

        from pathlib import Path
        pdf = Path(pdf_path)

        if not pdf.exists():
            return {"error": f"PDF not found: {pdf_path}"}

        response = await self.llm.analyze_pdf(
            pdf_path=pdf,
            prompt=ANALYSIS_PROMPTS["detailed_analysis"],
            system_prompt=self.system_prompt,
            tier=ModelTier.SONNET,
        )

        return {
            "paper_id": task.input_data.get("paper_id"),
            "action": "read_full",
            "analysis": response,
            "confidence": 0.8,
        }

    async def _extract_info(self, task: Task) -> dict[str, Any]:
        """Extract specific information from paper"""
        paper_data = task.input_data.get("paper", {})
        info_type = task.input_data.get("info_type", "all")

        title = paper_data.get("title", "")
        abstract = paper_data.get("abstract", "")

        prompt = f"""从以下论文信息中提取{info_type}相关内容：

标题：{title}
摘要：{abstract}

请以JSON格式输出提取的信息。"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.HAIKU,
        )

        return {
            "paper_id": paper_data.get("id"),
            "info_type": info_type,
            "extracted": response,
            "confidence": 0.75,
        }

    async def quick_read(self, paper: Paper) -> dict[str, Any]:
        """Quick read a paper (convenience method)"""
        task = Task(
            name="quick_read",
            description=f"Quick read paper: {paper.title[:50]}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={"paper": paper.model_dump(), "action": "read_abstract"},
        )
        return await self.process_task(task)
