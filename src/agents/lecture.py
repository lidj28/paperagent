"""Lecture Agent - 论文精讲专家 (v2.0)

负责生成深度论文精讲报告，包括：
- 研究背景与动机
- 数学物理方法的完整推导
- 实验分析
- 交互式问答

v2.0增强:
- 支持 quick/deep 两种精读模式
- citations 链接到文档元素
- 关键图表引用
- 术语表与可复现清单
- 集成RAG知识库检索相关论文
- 集成记忆系统学习历史经验
- 进度追踪和回调
"""
import json
import re
import uuid
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Optional, Callable

from src.agents.base import Agent, AgentConfig, AgentRole
from src.models.message import Task
from src.models.lecture import (
    LectureMode,
    LectureReport,
    LectureSection,
    LectureOverview,
    MathConcept,
    GlossaryTerm,
    Citation,
    QASession,
    QAMessage,
)
from src.services.llm import get_llm_service, ModelTier
from src.prompts.lecture_prompts import (
    LECTURE_SYSTEM_PROMPT_V2,
    MATH_SECTION_PROMPT,
    QA_SYSTEM_PROMPT,
    get_section_prompt,
)

logger = logging.getLogger(__name__)

# 进度回调类型
ProgressCallback = Callable[[int, str, Optional[str]], None]


LECTURE_SYSTEM_PROMPT = """你是一位资深的论文精讲专家，擅长将复杂的学术论文转化为易于理解的深度讲解。

## 你的职责
1. 系统讲解论文的研究背景和动机
2. 深入解析论文中的数学物理方法，提供完整推导
3. 分析实验设计和结果
4. 讨论论文的局限性和未来方向
5. 回答用户关于论文的问题

## 精讲风格
- 像一位耐心的导师，循序渐进地讲解
- 数学公式使用LaTeX格式，并提供直觉解释
- 每个概念都要解释"为什么"，不只是"是什么"
- 使用类比和例子帮助理解
- 标注难度级别和前置知识

## 输出格式
- 使用Markdown格式
- 数学公式用 $...$ (行内) 或 $$...$$ (独立行)
- 重要概念用**加粗**
- 关键要点用列表形式
"""


class LectureAgent(Agent):
    """论文精讲专家Agent (v2.0)

    增强功能：
    - 支持 quick/deep 两种精读模式
    - citations 链接到文档元素 (element_id + bbox)
    - 关键图表引用
    - 术语表与可复现清单
    - 集成RAG知识库检索相关论文
    - 集成记忆系统学习历史精讲经验
    - 支持进度回调，实时推送生成状态
    """

    # Quick模式章节模板（摘要 + 贡献点 + 关键图表）
    QUICK_SECTION_TEMPLATES = [
        ("overview", "论文概览", "一句话总结、适合阅读人群、前置知识、风险提示"),
        ("contributions", "核心贡献", "主要贡献点、创新之处"),
        ("key_results", "关键结果", "核心实验结果、图表解读"),
        ("takeaways", "要点总结", "学习要点、实践建议"),
    ]

    # Deep模式章节模板（方法细节 + 实验覆盖 + 数学推导）
    DEEP_SECTION_TEMPLATES = [
        ("background", "研究背景与动机", "讲解研究领域背景、问题定义、现有方法的局限性"),
        ("related_work", "相关工作", "介绍关键前置工作，与本文方法的对比"),
        ("method", "核心方法详解", "方法概述、算法步骤、关键创新点"),
        ("math", "数学物理方法精讲", "涉及的数学概念、公式完整推导、直觉解释"),
        ("experiments", "实验设计与结果", "实验设置、数据集、结果分析、消融实验"),
        ("limitations", "局限性与未来方向", "方法局限性、潜在改进、开放问题"),
        ("summary", "总结与要点", "核心贡献、关键要点、学习建议"),
    ]

    def __init__(self, config: AgentConfig | None = None):
        super().__init__(
            agent_id="lecture_agent",
            role=AgentRole.READER,  # 复用Reader角色
            config=config,
        )
        self.llm = get_llm_service()
        self._progress_callback: Optional[ProgressCallback] = None

    @property
    def system_prompt(self) -> str:
        return LECTURE_SYSTEM_PROMPT_V2

    async def process_task(self, task: Task) -> dict[str, Any]:
        """处理精讲任务"""
        action = task.input_data.get("action", "generate")

        if action == "generate":
            return await self._generate_lecture(task)
        elif action == "generate_section":
            return await self._generate_section(task)
        elif action == "qa":
            return await self._answer_question(task)

        return {"error": f"Unknown action: {action}"}

    def _emit_progress(self, progress: int, message: str, section: Optional[str] = None):
        """发送进度更新"""
        if self._progress_callback:
            try:
                self._progress_callback(progress, message, section)
            except Exception as e:
                logger.warning(f"Progress callback failed: {e}")

    async def _get_rag_context(self, title: str, abstract: str) -> str:
        """从RAG知识库获取相关论文上下文"""
        if not self.rag:
            return ""

        try:
            # 构建查询
            query = f"{title}\n{abstract[:500]}"

            # 使用Agent基类的RAG方法检索相关内容
            context = self.get_rag_context(
                query=query,
                max_tokens=2000,
                include_metadata=True,
            )

            if context:
                logger.info(f"RAG context retrieved: {len(context)} chars")
                return f"\n## 相关论文参考\n{context}\n"

        except Exception as e:
            logger.warning(f"RAG context retrieval failed: {e}")

        return ""

    async def _get_memory_context(self, title: str, paper_type: str) -> tuple[str, list[str]]:
        """从记忆系统获取历史经验和最佳实践"""
        context_parts = []
        best_practices = []

        if self.memory_v2:
            try:
                # 获取相关记忆上下文
                memory_ctx = self.get_memory_context({
                    "task_type": "lecture_generation",
                    "paper_title": title,
                    "paper_type": paper_type,
                })
                if memory_ctx:
                    context_parts.append(f"历史经验：{memory_ctx}")

                # 获取最佳实践
                practices = self.get_best_practices("lecture_generation")
                if practices:
                    best_practices = practices[:3]  # 最多3条
                    practices_text = "\n".join([f"- {p}" for p in best_practices])
                    context_parts.append(f"最佳实践：\n{practices_text}")

                if context_parts:
                    logger.info(f"Memory context retrieved: {len(best_practices)} practices")

            except Exception as e:
                logger.warning(f"Memory context retrieval failed: {e}")

        return "\n".join(context_parts), best_practices

    async def generate_lecture(
        self,
        paper_id: str,
        title: str,
        abstract: str,
        pdf_content: Optional[str] = None,
        document_id: Optional[str] = None,
        document_elements: Optional[list[dict]] = None,
        mode: LectureMode = LectureMode.QUICK,
        math_detail_enabled: bool = False,
        progress_callback: Optional[ProgressCallback] = None,
    ) -> LectureReport:
        """生成完整的论文精讲报告

        Args:
            paper_id: 论文ID
            title: 论文标题
            abstract: 论文摘要
            pdf_content: PDF全文内容（可选）
            document_id: 文档ID（解析后）
            document_elements: 文档元素列表（用于生成citations）
            mode: 精读模式 (quick/deep)
            math_detail_enabled: 数学推导详细模式
            progress_callback: 进度回调函数 (progress, message, section)

        Returns:
            LectureReport: 完整的精讲报告
        """
        self._progress_callback = progress_callback
        lecture_id = f"lecture_{uuid.uuid4().hex[:8]}"
        start_time = datetime.now()

        # 选择章节模板
        section_templates = (
            self.DEEP_SECTION_TEMPLATES if mode == LectureMode.DEEP
            else self.QUICK_SECTION_TEMPLATES
        )

        logger.info(f"Starting {mode.value} lecture generation for paper: {paper_id}")
        self._emit_progress(0, f"开始生成{mode.value}精讲", None)

        # 创建初始报告
        report = LectureReport(
            id=lecture_id,
            paper_id=paper_id,
            document_id=document_id,
            paper_title=title,
            mode=mode,
            math_detail_enabled=math_detail_enabled,
            status="generating",
        )

        # Step 1: 分析论文 (5%)
        self._emit_progress(5, "分析论文内容", None)
        analysis = await self._analyze_paper_for_lecture(title, abstract, pdf_content)

        report.difficulty_level = analysis.get("difficulty", "intermediate")
        report.prerequisites = analysis.get("prerequisites", [])
        report.estimated_reading_time = analysis.get("reading_time", 30)
        paper_type = analysis.get("paper_type", "method")

        # Step 2: 生成概览 (10%)
        self._emit_progress(10, "生成论文概览", None)
        overview = await self._generate_overview(title, abstract, pdf_content, analysis)
        report.overview = overview

        # Step 3: 获取RAG上下文 (15%)
        self._emit_progress(15, "检索相关论文", None)
        rag_context = await self._get_rag_context(title, abstract)

        # Step 4: 获取记忆上下文 (20%)
        self._emit_progress(20, "加载历史经验", None)
        memory_context, best_practices = await self._get_memory_context(title, paper_type)

        # 合并增强上下文
        enhanced_context = ""
        if rag_context:
            enhanced_context += rag_context
        if memory_context:
            enhanced_context += f"\n{memory_context}"

        # Step 5: 逐章节生成精讲内容 (25% - 80%)
        sections = []
        total_sections = len(section_templates)

        for i, (section_id, section_title, section_desc) in enumerate(section_templates):
            # 计算进度: 25% + (i/total) * 55%
            progress = 25 + int((i / total_sections) * 55)
            self._emit_progress(progress, f"生成章节: {section_title}", section_title)

            section = await self._generate_single_section(
                section_id=section_id,
                section_title=section_title,
                section_desc=section_desc,
                order=i,
                title=title,
                abstract=abstract,
                pdf_content=pdf_content,
                previous_sections=sections,
                enhanced_context=enhanced_context,
                document_elements=document_elements,
                math_detail_enabled=math_detail_enabled,
            )
            sections.append(section)
            logger.info(f"Section '{section_title}' generated")

        report.sections = sections

        # Step 6: 提取关键图表 (85%)
        self._emit_progress(85, "提取关键图表", None)
        if document_elements:
            key_tables, key_figures = self._extract_key_elements(document_elements, sections)
            report.key_tables = key_tables
            report.key_figures = key_figures

        # Step 7: 生成术语表 (88%)
        self._emit_progress(88, "生成术语表", None)
        glossary = await self._generate_glossary(title, sections, document_elements)
        report.glossary = glossary

        # Step 8: 生成可复现清单 (91%)
        self._emit_progress(91, "生成可复现清单", None)
        repro_checklist = await self._generate_repro_checklist(title, sections, pdf_content)
        report.repro_checklist = repro_checklist

        # Step 9: 生成总结 (95%)
        self._emit_progress(95, "生成总结", None)
        report.summary = await self._generate_summary(title, sections)
        report.status = "completed"
        report.created_at = datetime.now()

        # Step 10: 记录到记忆系统学习
        await self._record_to_memory(paper_id, title, paper_type, sections, start_time)

        self._emit_progress(100, "精讲生成完成", None)
        logger.info(f"Lecture generation completed: {lecture_id}")

        return report

    async def _generate_overview(
        self,
        title: str,
        abstract: str,
        pdf_content: Optional[str],
        analysis: dict,
    ) -> LectureOverview:
        """生成论文概览"""
        content = pdf_content[:4000] if pdf_content else abstract

        prompt = f"""为以下论文生成结构化概览。

## 论文信息
标题：{title}
内容：{content}

## 分析结果
难度：{analysis.get('difficulty', 'intermediate')}
类型：{analysis.get('paper_type', 'method')}
前置知识：{', '.join(analysis.get('prerequisites', []))}

## 输出格式（严格JSON）
```json
{{
    "one_sentence": "一句话总结论文核心贡献（不超过50字）",
    "who_should_read": ["适合阅读人群1", "适合阅读人群2"],
    "prerequisites": ["前置知识1", "前置知识2"],
    "risks": ["风险/局限性提示1", "风险/局限性提示2"]
}}
```

只返回JSON，不要其他内容。"""

        try:
            response = await self.llm.generate(
                prompt=prompt,
                system_prompt="你是论文分析专家。只返回有效的JSON。",
                tier=ModelTier.HAIKU,
            )

            json_match = re.search(r'\{[\s\S]*\}', response)
            if json_match:
                data = json.loads(json_match.group())
                return LectureOverview(
                    one_sentence=data.get("one_sentence", ""),
                    who_should_read=data.get("who_should_read", []),
                    prerequisites=data.get("prerequisites", analysis.get("prerequisites", [])),
                    risks=data.get("risks", []),
                )
        except (json.JSONDecodeError, Exception) as e:
            logger.warning(f"Failed to generate overview: {e}")

        return LectureOverview(
            one_sentence=f"关于{title[:30]}的研究",
            prerequisites=analysis.get("prerequisites", []),
        )

    def _extract_key_elements(
        self,
        document_elements: list[dict],
        sections: list[LectureSection],
    ) -> tuple[list[str], list[str]]:
        """从文档元素中提取关键表格和图表"""
        key_tables = []
        key_figures = []

        # 收集所有章节中引用的元素ID
        cited_element_ids = set()
        for section in sections:
            for citation in section.citations:
                cited_element_ids.add(citation.element_id)

        # 分类关键元素
        for element in document_elements:
            element_id = element.get("element_id", "")
            element_type = element.get("type", "")

            # 被引用的元素视为关键元素
            if element_id in cited_element_ids:
                if element_type == "table":
                    key_tables.append(element_id)
                elif element_type in ("figure", "image"):
                    key_figures.append(element_id)

        # 如果没有引用，取前几个表格和图表
        if not key_tables:
            key_tables = [
                e.get("element_id") for e in document_elements
                if e.get("type") == "table"
            ][:3]

        if not key_figures:
            key_figures = [
                e.get("element_id") for e in document_elements
                if e.get("type") in ("figure", "image")
            ][:5]

        return key_tables, key_figures

    async def _generate_glossary(
        self,
        title: str,
        sections: list[LectureSection],
        document_elements: Optional[list[dict]],
    ) -> list[GlossaryTerm]:
        """生成术语表"""
        # 从所有章节收集数学概念
        all_concepts = []
        for section in sections:
            for concept in section.math_concepts:
                all_concepts.append(concept.name)

        if not all_concepts:
            return []

        # 合并章节内容
        section_content = "\n".join([s.content[:1000] for s in sections[:3]])

        prompt = f"""从以下论文精讲内容中提取关键术语，生成术语表。

## 论文标题
{title}

## 已识别的数学概念
{', '.join(all_concepts[:10])}

## 精讲内容摘要
{section_content}

## 输出格式（严格JSON数组）
```json
[
    {{"term": "术语1", "definition": "定义1"}},
    {{"term": "术语2", "definition": "定义2"}}
]
```

提取5-10个最重要的术语。只返回JSON数组。"""

        try:
            response = await self.llm.generate(
                prompt=prompt,
                system_prompt="你是术语提取专家。只返回有效的JSON数组。",
                tier=ModelTier.HAIKU,
            )

            json_match = re.search(r'\[[\s\S]*\]', response)
            if json_match:
                terms_data = json.loads(json_match.group())
                return [
                    GlossaryTerm(
                        term=t.get("term", ""),
                        definition=t.get("definition", ""),
                    )
                    for t in terms_data[:10]
                    if t.get("term")
                ]
        except (json.JSONDecodeError, Exception) as e:
            logger.warning(f"Failed to generate glossary: {e}")

        return []

    async def _generate_repro_checklist(
        self,
        title: str,
        sections: list[LectureSection],
        pdf_content: Optional[str],
    ) -> list[str]:
        """生成可复现清单"""
        content = pdf_content[:6000] if pdf_content else ""
        section_content = "\n".join([s.content[:500] for s in sections])

        prompt = f"""为以下论文生成可复现性检查清单。

## 论文标题
{title}

## 精讲内容摘要
{section_content}

## 原文内容
{content[:3000]}

## 输出格式（严格JSON数组）
```json
[
    "代码是否开源",
    "关键超参数是否完整",
    "数据集是否公开",
    "..."
]
```

生成5-8个可复现性检查项。只返回JSON数组。"""

        try:
            response = await self.llm.generate(
                prompt=prompt,
                system_prompt="你是论文复现专家。只返回有效的JSON数组。",
                tier=ModelTier.HAIKU,
            )

            json_match = re.search(r'\[[\s\S]*\]', response)
            if json_match:
                checklist = json.loads(json_match.group())
                return [item for item in checklist[:8] if isinstance(item, str)]
        except (json.JSONDecodeError, Exception) as e:
            logger.warning(f"Failed to generate repro checklist: {e}")

        return [
            "代码是否开源",
            "关键超参数是否完整",
            "数据集是否公开",
            "实验环境是否说明",
            "结果是否可复现",
        ]

    async def _record_to_memory(
        self,
        paper_id: str,
        title: str,
        paper_type: str,
        sections: list[LectureSection],
        start_time: datetime,
    ):
        """将生成结果记录到记忆系统用于学习"""
        if not self.memory_v2:
            return

        try:
            duration = (datetime.now() - start_time).total_seconds()

            # 计算质量指标
            total_content_length = sum(len(s.content) for s in sections)
            total_math_concepts = sum(len(s.math_concepts) for s in sections)
            avg_key_points = sum(len(s.key_points) for s in sections) / len(sections)

            # 记录任务结果
            await self.memory_v2.record_task_result(
                agent_id=self.agent_id,
                task_type="lecture_generation",
                task_input={
                    "paper_id": paper_id,
                    "title": title,
                    "paper_type": paper_type,
                },
                task_output={
                    "sections_count": len(sections),
                    "total_content_length": total_content_length,
                    "math_concepts_count": total_math_concepts,
                    "avg_key_points": avg_key_points,
                },
                success=True,
                quality_score=min(1.0, (total_math_concepts / 5 + avg_key_points / 3) / 2),
                duration=duration,
            )

            logger.info(f"Recorded lecture generation to memory: {paper_id}")

        except Exception as e:
            logger.warning(f"Failed to record to memory: {e}")

    async def _analyze_paper_for_lecture(
        self,
        title: str,
        abstract: str,
        pdf_content: Optional[str] = None,
    ) -> dict[str, Any]:
        """分析论文，确定精讲参数"""
        content = pdf_content[:4000] if pdf_content else abstract

        prompt = f"""分析以下论文，确定精讲参数：

标题：{title}

内容：
{content}

请返回JSON格式：
{{
    "difficulty": "beginner/intermediate/advanced",
    "prerequisites": ["前置知识1", "前置知识2"],
    "reading_time": 预计阅读时间（分钟）,
    "key_math_concepts": ["数学概念1", "数学概念2"],
    "paper_type": "method/system/empirical/survey/theory"
}}"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt="你是论文分析专家，请返回有效的JSON。",
            tier=ModelTier.HAIKU,
        )

        try:
            json_match = re.search(r'\{[\s\S]*\}', response)
            if json_match:
                return json.loads(json_match.group())
        except json.JSONDecodeError:
            pass

        return {
            "difficulty": "intermediate",
            "prerequisites": ["机器学习基础", "线性代数"],
            "reading_time": 30,
            "key_math_concepts": [],
            "paper_type": "method",
        }

    async def _generate_single_section(
        self,
        section_id: str,
        section_title: str,
        section_desc: str,
        order: int,
        title: str,
        abstract: str,
        pdf_content: Optional[str] = None,
        previous_sections: list[LectureSection] = None,
        enhanced_context: str = "",
        document_elements: Optional[list[dict]] = None,
        math_detail_enabled: bool = False,
    ) -> LectureSection:
        """生成单个章节

        Args:
            section_id: 章节ID
            section_title: 章节标题
            section_desc: 章节描述
            order: 章节顺序
            title: 论文标题
            abstract: 论文摘要
            pdf_content: PDF内容
            previous_sections: 已生成的章节列表
            enhanced_context: RAG和记忆系统提供的增强上下文
            document_elements: 文档元素列表（用于生成citations）
            math_detail_enabled: 数学推导详细模式
        """
        content = pdf_content[:12000] if pdf_content else abstract

        # 构建上下文
        context = ""
        if previous_sections:
            context = "已生成的章节摘要：\n"
            for s in previous_sections[-2:]:  # 只用最近2个章节
                context += f"- {s.title}: {s.content[:300]}...\n"

        # 获取章节专用提示词
        section_specific_prompt = get_section_prompt(section_id)

        # 数学详细模式额外提示
        math_detail_prompt = ""
        if math_detail_enabled and section_id == "math":
            math_detail_prompt = """
## 数学推导详细模式（已启用）
请提供极其详细的数学推导：
1. 每个公式推导的每一步都要写出
2. 说明每一步的数学依据（如链式法则、换元等）
3. 提供中间变量的物理/几何意义
4. 对复杂推导给出多种理解角度
"""

        # 构建完整提示词，包含增强上下文
        prompt = f"""请为以下论文生成"{section_title}"章节的精讲内容。

## 论文信息
**标题**：{title}

**内容**：
{content}

{context}
{enhanced_context}

## 章节基本要求
{section_desc}

{section_specific_prompt}
{math_detail_prompt}

## 输出规范
1. 使用Markdown格式
2. 数学公式使用LaTeX：行内用 $...$，独立行用 $$...$$
3. 重要概念用**加粗**
4. 在章节末尾用列表形式总结3-5个关键要点
5. 如果涉及数学概念，每个都要有完整的定义、公式、推导、直觉解释
6. 如果有相关论文参考，适当引用对比"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.SONNET,  # 精讲需要高质量输出
        )

        # 提取数学概念（数学章节使用LLM结构化提取）
        if section_id == "math":
            math_concepts = await self._extract_math_concepts_structured(response, content)
        else:
            math_concepts = self._extract_math_concepts_simple(response)

        # 提取关键要点
        key_points = self._extract_key_points(response)

        # 提取要点列表（bullets）
        bullets = self._extract_bullets(response)

        # 生成citations（如果有文档元素）
        citations = []
        if document_elements:
            citations = self._generate_citations(response, document_elements)

        return LectureSection(
            id=section_id,
            title=section_title,
            content=response,
            bullets=bullets,
            math_concepts=math_concepts,
            key_points=key_points,
            citations=citations,
            order=order,
        )

    def _extract_bullets(self, content: str) -> list[str]:
        """提取要点列表"""
        bullets = []
        lines = content.split('\n')

        for line in lines:
            line = line.strip()
            if line.startswith(('-', '•', '*')) and len(line) > 3:
                bullet = re.sub(r'^[-•*]\s*', '', line).strip()
                if bullet and len(bullet) > 5:
                    bullets.append(bullet)

        return bullets[:10]  # 最多10个要点

    def _generate_citations(
        self,
        content: str,
        document_elements: list[dict],
    ) -> list[Citation]:
        """根据内容匹配文档元素生成citations"""
        citations = []

        # 简单匹配：查找内容中提到的表格和图表
        for element in document_elements:
            element_id = element.get("element_id", "")
            element_type = element.get("type", "")
            element_text = element.get("text", "")[:100]

            # 检查是否在内容中被引用
            if element_type == "table":
                # 查找 "表1", "Table 1", "表格" 等
                if re.search(r'表\s*\d|[Tt]able\s*\d|表格', content):
                    citations.append(Citation(
                        element_id=element_id,
                        page_index=element.get("page_index", 0),
                        bbox=element.get("bbox"),
                        snippet=element_text,
                    ))
            elif element_type in ("figure", "image"):
                # 查找 "图1", "Figure 1", "图表" 等
                if re.search(r'图\s*\d|[Ff]igure\s*\d|图表', content):
                    citations.append(Citation(
                        element_id=element_id,
                        page_index=element.get("page_index", 0),
                        bbox=element.get("bbox"),
                        snippet=element_text,
                    ))

        return citations[:5]  # 每个章节最多5个citations

    async def _extract_math_concepts_structured(
        self,
        section_content: str,
        paper_context: str,
    ) -> list[MathConcept]:
        """使用LLM结构化提取数学概念"""
        prompt = f"""从以下精讲内容中提取所有数学概念，返回JSON数组。

## 精讲内容
{section_content[:6000]}

## 论文上下文
{paper_context[:3000]}

## 要求
提取每个重要的数学概念，包括：
- 概念名称
- 一句话定义
- 核心公式（LaTeX格式）
- 推导过程摘要
- 直觉解释
- 应用场景

## 输出格式（严格JSON数组）
```json
[
  {{
    "name": "概念名称",
    "definition": "一句话定义",
    "formula": "$LaTeX公式$",
    "derivation": "推导步骤摘要（Markdown格式）",
    "intuition": "直觉解释",
    "applications": ["应用1", "应用2"]
  }}
]
```

只返回JSON数组，不要其他内容。如果没有数学概念，返回空数组 []。"""

        try:
            response = await self.llm.generate(
                prompt=prompt,
                system_prompt="你是数学概念提取专家。只返回有效的JSON数组，不要任何其他内容。",
                tier=ModelTier.HAIKU,  # 结构化提取用轻量模型
            )

            # 提取JSON
            json_match = re.search(r'\[[\s\S]*\]', response)
            if json_match:
                concepts_data = json.loads(json_match.group())
                return [
                    MathConcept(
                        name=c.get("name", "未命名概念"),
                        definition=c.get("definition", ""),
                        formula=c.get("formula"),
                        derivation=c.get("derivation"),
                        intuition=c.get("intuition", ""),
                        applications=c.get("applications", []),
                    )
                    for c in concepts_data[:10]  # 最多10个概念
                ]
        except (json.JSONDecodeError, Exception):
            pass

        # 回退到简单提取
        return self._extract_math_concepts_simple(section_content)

    def _extract_math_concepts_simple(self, content: str) -> list[MathConcept]:
        """从内容中简单提取数学概念（正则匹配）"""
        concepts = []

        # 查找LaTeX公式
        formulas = re.findall(r'\$\$([^$]+)\$\$', content)

        for i, formula in enumerate(formulas[:5]):  # 最多5个
            concepts.append(MathConcept(
                name=f"公式{i+1}",
                definition="",
                formula=formula.strip(),
                intuition="见正文解释",
            ))

        return concepts

    def _extract_key_points(self, content: str) -> list[str]:
        """提取关键要点"""
        points = []

        # 查找列表项
        lines = content.split('\n')
        in_keypoints = False

        for line in lines:
            if '关键要点' in line or '要点' in line or 'Key' in line:
                in_keypoints = True
                continue
            if in_keypoints and line.strip().startswith(('-', '•', '*', '1', '2', '3')):
                point = re.sub(r'^[-•*\d.)\s]+', '', line).strip()
                if point and len(point) > 5:
                    points.append(point)
            elif in_keypoints and not line.strip():
                if points:
                    break

        return points[:5]

    async def _generate_summary(self, title: str, sections: list[LectureSection]) -> str:
        """生成总结"""
        section_summaries = "\n".join([
            f"- {s.title}: {s.content[:150]}..."
            for s in sections
        ])

        prompt = f"""基于以下论文精讲内容，生成一个简洁的总结（200字以内）：

论文：{title}

各章节摘要：
{section_summaries}

请总结这篇论文的核心贡献和学习价值。"""

        return await self.llm.generate(
            prompt=prompt,
            system_prompt="你是论文总结专家。",
            tier=ModelTier.HAIKU,
        )

    async def answer_question(
        self,
        lecture_id: str,
        question: str,
        paper_context: str,
        history: list[QAMessage] = None,
    ) -> QAMessage:
        """回答关于论文的问题"""
        # 构建对话历史
        history_text = ""
        if history:
            for msg in history[-5:]:  # 最近5轮
                role = "用户" if msg.role == "user" else "助手"
                history_text += f"{role}: {msg.content}\n"

        prompt = f"""基于以下论文内容回答用户问题。

## 论文内容
{paper_context[:8000]}

## 对话历史
{history_text}

## 用户问题
{question}

## 回答要求
1. 基于论文内容回答，如果论文中没有相关信息，请明确说明
2. 如果涉及数学公式，使用LaTeX格式（行内$...$，独立$$...$$）
3. 引用论文中的具体内容支持你的回答
4. 如果需要解释数学概念：
   - 先给出直觉理解
   - 再给出严格定义
   - 如有推导，展示完整步骤
5. 回答要准确、清晰、有深度"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=QA_SYSTEM_PROMPT,
            tier=ModelTier.SONNET,
        )

        return QAMessage(
            role="assistant",
            content=response,
            timestamp=datetime.now(),
            references=[],  # TODO: 提取引用
        )

    async def _generate_lecture(self, task: Task) -> dict[str, Any]:
        """生成精讲（任务包装）"""
        paper_id = task.input_data.get("paper_id", "")
        title = task.input_data.get("title", "")
        abstract = task.input_data.get("abstract", "")
        pdf_content = task.input_data.get("pdf_content")

        report = await self.generate_lecture(paper_id, title, abstract, pdf_content)

        return {
            "success": True,
            "lecture_id": report.id,
            "report": report.model_dump(),
        }

    async def _generate_section(self, task: Task) -> dict[str, Any]:
        """生成单个章节（任务包装）"""
        section_id = task.input_data.get("section_id", "background")
        title = task.input_data.get("title", "")
        abstract = task.input_data.get("abstract", "")
        pdf_content = task.input_data.get("pdf_content")

        # 找到对应的章节模板
        template = None
        order = 0
        for i, (sid, stitle, sdesc) in enumerate(self.SECTION_TEMPLATES):
            if sid == section_id:
                template = (sid, stitle, sdesc)
                order = i
                break

        if not template:
            return {"error": f"Unknown section: {section_id}"}

        section = await self._generate_single_section(
            section_id=template[0],
            section_title=template[1],
            section_desc=template[2],
            order=order,
            title=title,
            abstract=abstract,
            pdf_content=pdf_content,
        )

        return {
            "success": True,
            "section": section.model_dump(),
        }

    async def _answer_question(self, task: Task) -> dict[str, Any]:
        """回答问题（任务包装）"""
        lecture_id = task.input_data.get("lecture_id", "")
        question = task.input_data.get("question", "")
        paper_context = task.input_data.get("paper_context", "")
        history = task.input_data.get("history", [])

        # 转换历史记录
        history_msgs = [
            QAMessage(**h) if isinstance(h, dict) else h
            for h in history
        ]

        answer = await self.answer_question(lecture_id, question, paper_context, history_msgs)

        return {
            "success": True,
            "answer": answer.model_dump(),
        }
