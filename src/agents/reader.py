"""Reader Agent - 论文阅读专家"""
from typing import Any, Optional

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
        elif action == "read_full_from_content":
            return await self._read_full_from_content(task)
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
        paper_id = paper_data.get("id", "")

        if not abstract:
            return {"error": "No abstract available", "paper_id": paper_id}

        # 获取记忆上下文（经验和模式）
        memory_context = self.get_memory_context({"type": "read_abstract", "title": title})

        # 查找相关论文（从知识库）
        related_context = await self._get_related_papers_context(paper_id)

        prompt = f"""请阅读以下论文摘要并提取关键信息：

标题：{title}

摘要：{abstract}

{memory_context}

{related_context}

请提取：
1. 研究问题（一句话）
2. 解决方法（简要描述）
3. 主要贡献（列举要点）
4. 关键词（3-5个）
5. 与相关工作的联系（如有上下文）"""
        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.HAIKU,  # 摘要阅读用轻量模型
        )

        # 记忆这次阅读（如果有洞察）
        if self._memory_system:
            self._memory_system.remember(
                type="observation",
                content={"paper_id": paper_id, "title": title, "summary": response[:200]},
                importance=0.6,
                tags=["read_abstract", title[:20]],
            )

        return {
            "paper_id": paper_id,
            "action": "read_abstract",
            "summary": response,
            "confidence": 0.85,
        }

    async def _get_related_papers_context(self, paper_id: str) -> str:
        """从知识库获取相关论文上下文"""
        try:
            from src.services.knowledge import get_knowledge_base
            kb = get_knowledge_base()
            related = kb.search_similar_papers(paper_id, limit=3)

            if not related:
                return ""

            context_parts = ["[相关论文参考]"]
            for p in related:
                contributions = p.key_contributions[0][:100] if p.key_contributions else ""
                context_parts.append(f"- {p.title}: {contributions}")

            return "\n".join(context_parts)
        except Exception:
            return ""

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
            tier=ModelTier.SONNET,  # PDF全文分析需要严谨分析
        )

        return {
            "paper_id": task.input_data.get("paper_id"),
            "action": "read_full",
            "analysis": response,
            "confidence": 0.8,
        }

    async def _read_full_from_content(self, task: Task) -> dict[str, Any]:
        """Read full paper from provided PDF content"""
        paper_data = task.input_data.get("paper", {})
        pdf_content = task.input_data.get("pdf_content", "")

        if not pdf_content:
            return await self._read_abstract(task)

        title = paper_data.get("title", "")
        paper_id = paper_data.get("id", "")

        # 获取记忆上下文
        memory_context = self.get_memory_context({"type": "read_full", "title": title})

        # 查找相关论文
        related_context = await self._get_related_papers_context(paper_id)

        # 由于PDF分析结果已经很详细，我们进行二次提取
        prompt = f"""请阅读以下论文的PDF全文分析内容并提取关键信息：

标题：{title}

PDF分析内容：
{pdf_content[:8000]}  # 限制长度避免超出token限制

{memory_context}
{related_context}

请提取：
1. 研究问题和动机
2. 核心方法和创新点
3. 实验设计和主要结果
4. 关键结论和局限性
5. 重要的技术细节"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.SONNET,  # 全文分析需要严谨分析
        )

        # 记忆这次阅读
        if self._memory_system:
            self._memory_system.remember(
                type="observation",
                content={"paper_id": paper_id, "title": title, "summary": response[:200]},
                importance=0.8,  # 全文阅读重要性更高
                tags=["read_full", title[:20]],
            )

        return {
            "paper_id": paper_id,
            "action": "read_full_from_content",
            "summary": response,
            "full_text_analyzed": True,
            "confidence": 0.9,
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
