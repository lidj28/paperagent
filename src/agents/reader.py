"""Reader Agent - 论文阅读专家 (v2.0)

职责边界明确：
- Reader = 信息提取（WHAT）
- 提取论文说了什么（事实）
- 不做主观评判（评分是Analyst的职责）
- 输出：结构化ReadingNote
"""
import json
import re
from typing import Any, Optional
from datetime import datetime
from pathlib import Path

from src.agents.base import Agent, AgentConfig, AgentRole
from src.models.message import Task
from src.models.paper import Paper
from src.models.document import ParsedDocument
from src.services.llm import get_llm_service, ModelTier, ANALYSIS_PROMPTS

# 导入v2专业化提示词
from src.prompts.system_prompts_v2 import (
    READER_SYSTEM_PROMPT_V2,
    get_paper_type_specific_prompt,
    PaperType,
)

# 导入数据契约模型
from src.models.contracts import (
    ReadingNote,
    ExtractedClaim,
    ExtractedMethod,
    ExtractedExperiment,
    ExtractedLimitation,
    ConfidenceSource,
    PaperType as ContractPaperType,
    # v2.1 新增：统一证据结构
    Evidence,
    EvidenceLocation,
    EvidenceCollection,
    EvidenceType,
)


# 保留v1提示词用于向后兼容
READER_SYSTEM_PROMPT_V1 = """你是一位专业的论文阅读专家(Reader Agent)。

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

# 默认使用v2提示词
READER_SYSTEM_PROMPT = READER_SYSTEM_PROMPT_V2


class ReaderAgent(Agent):
    """
    Reader Agent - 阅读专家 (v2.0)

    职责：
    - 深度阅读论文
    - 提取关键信息
    - 生成结构化阅读笔记
    - 支持论文类型差异化处理

    v2.0增强：
    - 论文类型识别（method/system/empirical/survey/theory）
    - 分类型提取清单
    - 信息可信度标注
    """

    # 论文类型检测关键词
    PAPER_TYPE_KEYWORDS = {
        "method": ["algorithm", "propose", "novel", "method", "approach", "model", "framework",
                   "算法", "提出", "方法", "模型", "框架"],
        "system": ["system", "platform", "architecture", "infrastructure", "deploy",
                   "系统", "平台", "架构", "部署", "工程"],
        "empirical": ["study", "experiment", "analysis", "benchmark", "evaluation",
                      "研究", "实验", "分析", "基准测试", "评估"],
        "survey": ["survey", "review", "overview", "comprehensive", "tutorial",
                   "综述", "回顾", "概述", "教程"],
        "theory": ["theory", "proof", "theorem", "bound", "complexity",
                   "理论", "证明", "定理", "界", "复杂度"],
    }

    def __init__(self, config: AgentConfig | None = None, prompt_version: str = "v2"):
        super().__init__(
            agent_id="reader_main",
            role=AgentRole.READER,
            config=config,
        )
        self.llm = get_llm_service()
        self.prompt_version = prompt_version

    @property
    def system_prompt(self) -> str:
        if self.prompt_version == "v1":
            return READER_SYSTEM_PROMPT_V1
        return READER_SYSTEM_PROMPT_V2

    def detect_paper_type(self, title: str, abstract: str) -> PaperType:
        """检测论文类型"""
        text = (title + " " + abstract).lower()

        type_scores = {}
        for paper_type, keywords in self.PAPER_TYPE_KEYWORDS.items():
            score = sum(1 for kw in keywords if kw.lower() in text)
            type_scores[paper_type] = score

        # 返回得分最高的类型，默认为method
        best_type = max(type_scores, key=type_scores.get)
        if type_scores[best_type] == 0:
            return "method"
        return best_type

    def get_type_specific_prompt(self, paper_type: PaperType) -> str:
        """获取针对论文类型的补充提示"""
        return get_paper_type_specific_prompt(paper_type, "reader")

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
        """Read and summarize paper abstract with type-aware extraction"""
        paper_data = task.input_data.get("paper", {})

        if not paper_data:
            return {"error": "No paper data provided"}

        title = paper_data.get("title", "")
        abstract = paper_data.get("abstract", "")
        paper_id = paper_data.get("id", "")

        if not abstract:
            return {"error": "No abstract available", "paper_id": paper_id}

        # v2.0: 检测论文类型
        paper_type = self.detect_paper_type(title, abstract)
        type_specific_prompt = self.get_type_specific_prompt(paper_type)

        # 获取记忆上下文（经验和模式）
        memory_context = self.get_memory_context({"type": "read_abstract", "title": title})

        # 查找相关论文（从知识库）
        related_context = await self._get_related_papers_context(paper_id)

        # v2.0: 使用更专业的提示词格式
        prompt = f"""请阅读以下论文摘要并提取关键信息：

## 论文信息
- 标题：{title}
- 检测类型：{paper_type}（方法论文/系统论文/实验论文/综述论文/理论论文）

## 摘要内容
{abstract}

{type_specific_prompt}

{memory_context}

{related_context}

## 请按照系统提示词中的分类型提取清单进行提取

输出要求：
1. 首先确认论文类型（{paper_type}）是否正确
2. 按照该类型的必提取项进行结构化提取
3. 标注每条信息的来源和可信度（[EXPLICIT]/[INFERRED]/[UNCERTAIN]）
4. 生成一句话快速总结（<50字）"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.HAIKU,  # 摘要阅读用轻量模型
        )

        # v2.0: 计算阅读质量分数
        quality_score = self._calculate_reading_quality(
            response=response,
            abstract_length=len(abstract),
            paper_type=paper_type,
        )

        # 记忆这次阅读（如果有洞察）
        if self._memory_system:
            self._memory_system.remember(
                type="observation",
                content={
                    "paper_id": paper_id,
                    "title": title,
                    "paper_type": paper_type,
                    "summary": response[:200]
                },
                importance=0.6,
                tags=["read_abstract", paper_type, title[:20]],
            )

        return {
            "paper_id": paper_id,
            "action": "read_abstract",
            "paper_type": paper_type,
            "summary": response,
            "confidence": 0.85,
            "extraction_quality": quality_score,  # 提取完整性质量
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

        extraction_quality = self._calculate_reading_quality(response, full_text=True)

        return {
            "paper_id": task.input_data.get("paper_id"),
            "action": "read_full",
            "analysis": response,
            "confidence": 0.8,
            "extraction_quality": extraction_quality,  # 提取完整性质量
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

        paper_type = self.detect_paper_type(title, pdf_content[:500] if pdf_content else "")
        extraction_quality = self._calculate_reading_quality(
            response, abstract_length=len(pdf_content) if pdf_content else 0,
            paper_type=paper_type, full_text=True
        )

        return {
            "paper_id": paper_id,
            "action": "read_full_from_content",
            "summary": response,
            "full_text_analyzed": True,
            "confidence": 0.9,
            "extraction_quality": extraction_quality,  # 提取完整性质量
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

        extraction_quality = self._calculate_reading_quality(response, abstract_length=len(abstract))

        return {
            "paper_id": paper_data.get("id"),
            "info_type": info_type,
            "extracted": response,
            "confidence": 0.75,
            "extraction_quality": extraction_quality,  # 提取完整性质量
        }

    async def quick_read(self, paper: Paper) -> dict[str, Any]:
        """Quick read a paper (convenience method)

        .. deprecated::
            Use `read_to_note()` instead for type-safe contract output.
            This method is kept for legacy compatibility (PDF mode).
        """
        import warnings
        warnings.warn(
            "quick_read() is deprecated, use read_to_note() instead",
            DeprecationWarning,
            stacklevel=2
        )
        task = Task(
            name="quick_read",
            description=f"Quick read paper: {paper.title[:50]}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={"paper": paper.model_dump(), "action": "read_abstract"},
        )
        return await self.process_task(task)

    # ==================== v2.0 契约化输出方法 ====================

    async def read_to_note(self, paper: Paper, pdf_content: Optional[str] = None) -> ReadingNote:
        """生成符合契约的ReadingNote输出（支持可选工具调用）

        这是Reader的主要输出接口，生成类型安全的结构化阅读笔记。
        输出保证只包含事实信息，不包含评价性判断。

        工具调用（可选）：
        - search_papers_s2: 搜索相关论文，丰富 key_references
        - search_analyzed_papers: 查阅已分析的相似论文

        Args:
            paper: 论文对象
            pdf_content: 可选的PDF解析内容

        Returns:
            ReadingNote: 符合契约的阅读笔记
        """
        title = paper.title
        abstract = paper.abstract or ""
        paper_id = paper.id

        # 检测论文类型
        paper_type_str = self.detect_paper_type(title, abstract)
        paper_type = ContractPaperType(paper_type_str)

        # 构建提取提示词（纯事实提取，禁止评价）
        extraction_prompt = self._build_extraction_prompt(paper, paper_type_str, pdf_content)

        # 使用工具增强的 LLM 调用
        # Reader 的工具主要用于搜索相关工作上下文（可选，不强制）
        # call_with_tools 在无工具可用时自动回退到 plain generate
        response, tool_calls = await self.call_with_tools(
            prompt=extraction_prompt,
            system_prompt=self._get_extraction_system_prompt(),
            max_tool_rounds=2,  # Reader 工具使用保守，最多2轮
        )

        # 解析响应为结构化数据
        extracted_data = self._parse_extraction_response(response, paper, paper_type)

        # 构建ReadingNote
        contributions, extraction_notes = self._ensure_contributions(
            self._parse_claims(extracted_data.get("contributions", [])),
            extracted_data.get("notes", []),
        )

        # 如果工具搜索到了相关论文，丰富 key_references
        key_references = extracted_data.get("key_references", [])
        if tool_calls:
            key_references = self._enrich_references_from_tools(key_references, tool_calls)

        reading_note = ReadingNote(
            paper_id=paper_id,
            paper_type=paper_type,
            title=title,
            authors=paper.authors,
            venue=paper.venue or "",
            published_date=paper.published_date.isoformat() if paper.published_date else None,
            problem_statement=extracted_data.get("problem_statement", ""),
            main_contributions=contributions,
            methodology=self._parse_method(extracted_data.get("methodology", {})),
            experiments=self._parse_experiments(extracted_data.get("experiments", {})) if extracted_data.get("experiments") else None,
            claimed_improvements=self._parse_claims(extracted_data.get("improvements", [])),
            acknowledged_limitations=self._parse_limitations(extracted_data.get("limitations", [])),
            future_work=extracted_data.get("future_work", []),
            key_references=key_references,
            compared_methods=extracted_data.get("compared_methods", []),
            code_available=extracted_data.get("code_available", False),
            code_url=extracted_data.get("code_url"),
            data_available=extracted_data.get("data_available", False),
            extraction_confidence=extracted_data.get("confidence", 0.8),
            extraction_notes=extraction_notes,
            figure_references=extracted_data.get("figure_references", []),
        )

        # 记忆这次阅读
        if self._memory_system:
            try:
                self._memory_system.remember(
                    type="result",
                    content={
                        "paper_id": paper_id,
                        "title": title,
                        "paper_type": paper_type_str,
                        "contributions_count": len(reading_note.main_contributions),
                    },
                    importance=0.7,
                    tags=["reading_note", paper_type_str],
                )
            except Exception:
                pass  # 记忆系统错误不影响主流程

        return reading_note

    async def read_pdf_to_note(
        self,
        paper: Paper,
        pdf_path: str,
    ) -> ReadingNote:
        """从PDF文件生成ReadingNote（使用Claude原生PDF分析）

        此方法使用Claude的原生PDF分析能力，可以理解图表和公式。

        Args:
            paper: 论文元数据
            pdf_path: PDF文件路径

        Returns:
            ReadingNote: 结构化阅读笔记
        """
        from pathlib import Path

        path = Path(pdf_path)
        if not path.exists():
            raise FileNotFoundError(f"PDF not found: {pdf_path}")

        title = paper.title
        abstract = paper.abstract or ""
        paper_id = paper.id

        # 检测论文类型
        paper_type_str = self.detect_paper_type(title, abstract)
        paper_type = ContractPaperType(paper_type_str)

        # 构建PDF分析提示词
        extraction_prompt = self._build_pdf_extraction_prompt(paper, paper_type_str)

        # 使用带工具的PDF分析（可搜索相关论文、查询知识库）
        response, tool_calls = await self.call_with_tools_pdf(
            prompt=extraction_prompt,
            pdf_path=str(path),
            system_prompt=self._get_extraction_system_prompt(),
            max_tool_rounds=2,  # Reader保守，最多2轮工具调用
        )

        # 解析响应为结构化数据
        extracted_data = self._parse_extraction_response(response, paper, paper_type)

        # 如果工具搜索到了相关论文，丰富 key_references
        key_references = extracted_data.get("key_references", [])
        if tool_calls:
            key_references = self._enrich_references_from_tools(key_references, tool_calls)

        # 构建ReadingNote
        contributions, extraction_notes = self._ensure_contributions(
            self._parse_claims(extracted_data.get("contributions", [])),
            extracted_data.get("notes", []),
        )
        reading_note = ReadingNote(
            paper_id=paper_id,
            paper_type=paper_type,
            title=title,
            authors=paper.authors,
            venue=paper.venue or "",
            published_date=paper.published_date.isoformat() if paper.published_date else None,
            problem_statement=extracted_data.get("problem_statement", ""),
            main_contributions=contributions,
            methodology=self._parse_method(extracted_data.get("methodology", {})),
            experiments=self._parse_experiments(extracted_data.get("experiments", {})) if extracted_data.get("experiments") else None,
            claimed_improvements=self._parse_claims(extracted_data.get("improvements", [])),
            acknowledged_limitations=self._parse_limitations(extracted_data.get("limitations", [])),
            future_work=extracted_data.get("future_work", []),
            key_references=key_references,
            compared_methods=extracted_data.get("compared_methods", []),
            code_available=extracted_data.get("code_available", False),
            code_url=extracted_data.get("code_url"),
            data_available=extracted_data.get("data_available", False),
            extraction_confidence=extracted_data.get("confidence", 0.85),  # PDF分析置信度较高
            extraction_notes=extraction_notes or ["Extracted from PDF with native analysis"],
            figure_references=extracted_data.get("figure_references", []),
        )

        # 记忆这次阅读
        if self._memory_system:
            try:
                self._memory_system.remember(
                    type="result",
                    content={
                        "paper_id": paper_id,
                        "title": title,
                        "paper_type": paper_type_str,
                        "source": "pdf_native",
                        "contributions_count": len(reading_note.main_contributions),
                    },
                    importance=0.8,  # PDF分析更完整，重要性更高
                    tags=["reading_note", paper_type_str, "pdf"],
                )
            except Exception:
                pass

        return reading_note

    async def read_structured_pdf_to_note(
        self,
        paper: Paper,
        pdf_path: str,
        use_structured: bool = True,
        strategy: str = "auto",
    ) -> ReadingNote:
        """从PDF文件生成ReadingNote（使用Unstructured结构化解析）

        此方法使用Unstructured库进行结构化解析，可以：
        - 提取表格结构（HTML格式）
        - 识别图表位置
        - 支持OCR（扫描件）

        Args:
            paper: 论文元数据
            pdf_path: PDF文件路径
            use_structured: 是否使用结构化解析（否则回退到原生PDF分析）
            strategy: 解析策略 (fast/hi_res/auto)

        Returns:
            ReadingNote: 结构化阅读笔记
        """
        path = Path(pdf_path)
        if not path.exists():
            raise FileNotFoundError(f"PDF not found: {pdf_path}")

        # 如果不使用结构化解析，回退到原生PDF分析
        if not use_structured:
            return await self.read_pdf_to_note(paper, pdf_path)

        title = paper.title
        abstract = paper.abstract or ""
        paper_id = paper.id

        # 检测论文类型
        paper_type_str = self.detect_paper_type(title, abstract)
        paper_type = ContractPaperType(paper_type_str)

        # 使用 PDFSpecialist 进行结构化解析
        from src.agents.pdf_specialist import PDFSpecialist

        pdf_specialist = PDFSpecialist()
        parsed_doc = await pdf_specialist.parse_pdf_structured(
            pdf_path=path,
            strategy=strategy,
            extract_images=True,
            extract_tables=True,
        )

        # 构建增强的提示词（包含表格和图表信息）
        extraction_prompt = self._build_structured_extraction_prompt(
            paper=paper,
            paper_type=paper_type_str,
            parsed_doc=parsed_doc,
        )

        # 使用解析后的文本调用 LLM
        if parsed_doc.parse_success and parsed_doc.full_text:
            # 使用结构化解析的文本
            response = await self.llm.generate(
                prompt=extraction_prompt,
                system_prompt=self._get_extraction_system_prompt(),
                tier=ModelTier.SONNET,
            )
        else:
            # 回退到原生 PDF 分析
            return await self.read_pdf_to_note(paper, pdf_path)

        # 解析响应为结构化数据
        extracted_data = self._parse_extraction_response(response, paper, paper_type)

        # 构建ReadingNote
        contributions, extraction_notes = self._ensure_contributions(
            self._parse_claims(extracted_data.get("contributions", [])),
            extracted_data.get("notes", []),
        )
        reading_note = ReadingNote(
            paper_id=paper_id,
            paper_type=paper_type,
            title=title,
            authors=paper.authors,
            venue=paper.venue or "",
            published_date=paper.published_date.isoformat() if paper.published_date else None,
            problem_statement=extracted_data.get("problem_statement", ""),
            main_contributions=contributions,
            methodology=self._parse_method(extracted_data.get("methodology", {})),
            experiments=self._parse_experiments(extracted_data.get("experiments", {})) if extracted_data.get("experiments") else None,
            claimed_improvements=self._parse_claims(extracted_data.get("improvements", [])),
            acknowledged_limitations=self._parse_limitations(extracted_data.get("limitations", [])),
            future_work=extracted_data.get("future_work", []),
            key_references=extracted_data.get("key_references", []),
            compared_methods=extracted_data.get("compared_methods", []),
            code_available=extracted_data.get("code_available", False),
            code_url=extracted_data.get("code_url"),
            data_available=extracted_data.get("data_available", False),
            extraction_confidence=extracted_data.get("confidence", 0.90),  # 结构化解析置信度更高
            extraction_notes=extraction_notes or [
                f"Extracted with Unstructured ({parsed_doc.parse_strategy})",
                f"Tables: {parsed_doc.table_count}, Figures: {parsed_doc.figure_count}",
            ],
            figure_references=extracted_data.get("figure_references", []),
        )

        # 记忆这次阅读
        if self._memory_system:
            try:
                self._memory_system.remember(
                    type="result",
                    content={
                        "paper_id": paper_id,
                        "title": title,
                        "paper_type": paper_type_str,
                        "source": "structured_pdf",
                        "parse_strategy": parsed_doc.parse_strategy,
                        "tables_extracted": parsed_doc.table_count,
                        "figures_extracted": parsed_doc.figure_count,
                        "contributions_count": len(reading_note.main_contributions),
                    },
                    importance=0.85,  # 结构化解析更完整
                    tags=["reading_note", paper_type_str, "pdf", "structured"],
                )
            except Exception:
                pass

        return reading_note

    def _build_structured_extraction_prompt(
        self,
        paper: Paper,
        paper_type: str,
        parsed_doc: ParsedDocument,
    ) -> str:
        """构建结构化解析的提示词（包含表格和图表信息）"""
        type_guidance = {
            "method": "重点提取：算法步骤、模型架构、创新点、与prior work的区别。",
            "system": "重点提取：系统架构、设计决策、工程挑战、性能指标。",
            "empirical": "重点提取：实验设计、数据集、基线对比、统计显著性。",
            "survey": "重点提取：分类体系、覆盖范围、研究空白、趋势分析。",
            "theory": "重点提取：定理陈述、证明思路、理论贡献、与现有理论的关系。",
        }

        guidance = type_guidance.get(paper_type, "全面提取论文的核心信息")

        # 构建表格信息
        tables_info = ""
        if parsed_doc.tables:
            tables_info = "\n\n## 论文表格\n"
            for i, table in enumerate(parsed_doc.tables, 1):
                caption = table.caption or f"Table {i}"
                tables_info += f"\n### {caption}\n"
                tables_info += table.text[:2000]  # 限制长度
                if len(table.text) > 2000:
                    tables_info += "\n... (truncated)"

        # 构建图表信息
        figures_info = ""
        if parsed_doc.figures:
            figures_info = "\n\n## 论文图表\n"
            for i, figure in enumerate(parsed_doc.figures, 1):
                caption = figure.caption or f"Figure {i}"
                figures_info += f"- {caption} (Page {figure.page or '?'})\n"

        # 主要文本内容
        main_text = parsed_doc.full_text
        if len(main_text) > 50000:  # 限制长度避免超出上下文
            main_text = main_text[:50000] + "\n\n... (text truncated for length)"

        return f"""请分析以下论文内容，提取关键信息。

论文标题：{paper.title}
论文类型：{paper_type}
提取重点：{guidance}

## 论文全文
{main_text}
{tables_info}
{figures_info}

请特别注意：
1. 表格中的数据（实验结果、对比数据等）
2. 论文的核心贡献和方法
3. 实验结果的具体数值

严格按照系统提示词中的JSON格式输出。
特别注意：confidence字段只能使用小写值 "explicit"、"inferred" 或 "uncertain"。"""

    def _build_pdf_extraction_prompt(self, paper: Paper, paper_type: str) -> str:
        """构建PDF分析的提示词"""
        type_guidance = {
            "method": "重点提取：算法步骤、模型架构、创新点、与prior work的区别。注意图表中的架构图和算法伪代码。",
            "system": "重点提取：系统架构、设计决策、工程挑战、性能指标。注意系统架构图和性能表格。",
            "empirical": "重点提取：实验设计、数据集、基线对比、统计显著性。注意结果表格和对比图。",
            "survey": "重点提取：分类体系、覆盖范围、研究空白、趋势分析。注意分类图和时间线。",
            "theory": "重点提取：定理陈述、证明思路、理论贡献、与现有理论的关系。注意数学公式。",
        }

        guidance = type_guidance.get(paper_type, "全面提取论文的核心信息")

        return f"""请分析这篇PDF论文，提取关键信息。

论文标题：{paper.title}
论文类型：{paper_type}
提取重点：{guidance}

请特别注意：
1. 图表中的信息（架构图、结果表格、对比图等）
2. 数学公式和算法伪代码
3. 实验结果的具体数值
4. **标注页码**：在 location 字段使用 `p.N` 格式标注内容所在页码（如 `"p.3, Section 3.1"`），图表引用记录在 `figure_references` 中

严格按照系统提示词中的JSON格式输出。
特别注意：confidence字段只能使用小写值 "explicit"、"inferred" 或 "uncertain"。"""

    def _enrich_references_from_tools(
        self,
        existing_refs: list[str],
        tool_calls: list[dict],
    ) -> list[str]:
        """将工具搜索结果中的论文标题合并到 key_references

        Args:
            existing_refs: LLM 提取的引用列表
            tool_calls: 工具调用历史

        Returns:
            合并后的引用列表
        """
        merged = list(existing_refs)
        seen = {ref.lower() for ref in merged}

        for call in tool_calls:
            name = call.get("name", "")
            result = call.get("result", "")

            if name in ("search_papers_s2", "search_analyzed_papers"):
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

                for p in papers[:5]:
                    if isinstance(p, dict):
                        title = p.get("title", "")
                        if title and title.lower() not in seen:
                            seen.add(title.lower())
                            merged.append(title)

        return merged

    def _get_extraction_system_prompt(self) -> str:
        """获取纯事实提取的系统提示词"""
        return """你是一位专业的论文信息提取专家。

## 核心原则
你的唯一职责是**提取论文中的事实信息**，绝对禁止任何主观评价。

## 严格禁止
- ❌ 不做质量评价（如"方法很创新"、"实验充分"）
- ❌ 不给评分或推荐（那是Analyst/Evaluator的职责）
- ❌ 不做推测（除非明确标注）
- ❌ 不使用主观形容词（如"重要"、"优秀"、"令人印象深刻"）

## 必须做到
- ✓ 只提取论文明确陈述的内容
- ✓ 使用引述方式（"作者声称..."、"论文提到..."）
- ✓ 保持中立客观的语气
- ✓ **引用时标注页码**：论文文本中包含 `--- Page N ---` 标记，请在 location 中用 `p.N` 格式标注页码（如 `"p.3, Section 3.1"`）

## 输出格式
必须输出有效的JSON，严格按照以下结构：

```json
{
  "problem_statement": "研究问题陈述（字符串）",
  "contributions": [
    {
      "claim": "贡献内容",
      "location": "p.1, abstract",
      "confidence": "explicit"
    }
  ],
  "methodology": {
    "name": "方法名称",
    "description": "方法描述",
    "components": ["组件1", "组件2"],
    "novelty_claims": [{"claim": "创新点", "location": "p.3, Section 3", "confidence": "explicit"}]
  },
  "experiments": {
    "datasets": ["数据集1", "数据集2"],
    "baselines": ["基线1", "基线2"],
    "metrics": ["指标1", "指标2"],
    "main_results": {"指标": "结果"},
    "ablation_studies": ["消融1"]
  },
  "improvements": [{"claim": "改进内容", "location": "p.5, Table 1", "confidence": "explicit"}],
  "limitations": ["局限1", "局限2"],
  "future_work": ["未来工作1"],
  "key_references": ["关键引用1"],
  "compared_methods": ["对比方法1"],
  "code_available": true,
  "code_url": "https://...",
  "data_available": false,
  "confidence": 0.8,
  "notes": ["提取备注"],
  "figure_references": [
    {"figure_id": "Figure 1", "page": 3, "description": "模型整体架构图"},
    {"figure_id": "Table 2", "page": 6, "description": "主实验结果对比"}
  ]
}
```

## confidence 字段值（重要！）
在JSON中，confidence字段只能使用以下三个小写字符串值之一：
- "explicit" - 论文中明确陈述
- "inferred" - 从上下文合理推断
- "uncertain" - 不确定，需要验证

绝对不要使用括号格式如[EXPLICIT]，那只用于内联文本标注。

## 页码引用规则
- 文本中 `--- Page N ---` 后的内容属于第 N 页
- 在 location 字段使用 `p.N` 格式（如 `"p.3, Section 3.1"`）
- 图表引用请记录在 `figure_references` 中，包含 page（页码数字）和 description

## 工具使用（可选）
如果你有工具可用，你可以在信息不足时搜索相关论文来补充上下文：
- **search_papers_s2**: 搜索该领域的相关论文，帮助理解研究背景
- **search_analyzed_papers**: 查看本系统已分析过的类似论文

注意：工具使用是可选的。你的核心职责仍然是从论文本身提取信息。
只在你认为背景信息不足以理解论文内容时才使用工具。"""

    def _build_extraction_prompt(
        self,
        paper: Paper,
        paper_type: str,
        pdf_content: Optional[str] = None
    ) -> str:
        """构建信息提取提示词"""
        content = pdf_content[:12000] if pdf_content else paper.abstract

        type_guidance = {
            "method": "重点提取：算法步骤、模型架构、创新点、与prior work的区别",
            "system": "重点提取：系统架构、设计决策、工程挑战、性能指标",
            "empirical": "重点提取：实验设计、数据集、基线对比、统计显著性",
            "survey": "重点提取：分类体系、覆盖范围、研究空白、趋势分析",
            "theory": "重点提取：定理陈述、证明思路、理论界限、假设条件",
        }

        return f"""请从以下论文中提取事实信息：

## 论文信息
- 标题：{paper.title}
- 类型：{paper_type}

## 内容
{content}

## 提取指导
{type_guidance.get(paper_type, "按标准格式提取")}

## 要求
1. 只提取论文明确陈述的内容，不做推测
2. 使用中立语言，避免评价性词汇
3. 严格按照系统提示词中的JSON格式输出
4. confidence字段只能使用小写值："explicit"、"inferred" 或 "uncertain"
5. 文本包含 `--- Page N ---` 页码标记，在 location 字段使用 `p.N` 格式标注页码

请输出JSON："""

    def _parse_extraction_response(
        self,
        response: str,
        paper: Paper,
        paper_type: ContractPaperType
    ) -> dict[str, Any]:
        """解析LLM提取响应"""
        # 尝试提取JSON
        try:
            # 查找JSON块
            json_match = re.search(r'\{[\s\S]*\}', response)
            if json_match:
                return json.loads(json_match.group())
        except json.JSONDecodeError:
            pass

        # 解析失败时的回退处理
        return {
            "problem_statement": self._extract_section(response, "问题|problem", paper.abstract[:200] if paper.abstract else ""),
            "contributions": self._extract_list(response, "贡献|contribution"),
            "methodology": {"name": paper.title, "description": paper.abstract[:300] if paper.abstract else ""},
            "improvements": self._extract_list(response, "改进|improvement"),
            "limitations": self._extract_list(response, "局限|limitation"),
            "future_work": [],
            "key_references": [],
            "compared_methods": [],
            "code_available": "github" in response.lower() or "code" in response.lower(),
            "confidence": 0.6,
            "extraction_quality": 0.5,  # 回退提取质量较低
            "notes": ["JSON解析失败，使用回退提取"],
        }

    def _extract_section(self, text: str, pattern: str, default: str) -> str:
        """从文本中提取特定章节"""
        lines = text.split("\n")
        for i, line in enumerate(lines):
            if re.search(pattern, line, re.IGNORECASE):
                # 返回该行及后续内容
                content = "\n".join(lines[i:i+3])
                return content.strip()[:500]
        return default

    def _extract_list(self, text: str, pattern: str) -> list[str]:
        """从文本中提取列表项"""
        results = []
        lines = text.split("\n")
        in_section = False

        for line in lines:
            if re.search(pattern, line, re.IGNORECASE):
                in_section = True
                continue
            if in_section:
                if line.strip().startswith(("-", "•", "*", "1", "2", "3")):
                    item = re.sub(r'^[-•*\d.)\s]+', '', line).strip()
                    if item:
                        results.append(item)
                elif not line.strip():
                    in_section = False

        return results[:5]  # 最多5项

    def _parse_claims(self, claims: list[str | dict]) -> list[ExtractedClaim]:
        """解析声称列表"""
        result = []
        for claim in claims:
            if isinstance(claim, str):
                # 检测可信度标记
                confidence = ConfidenceSource.EXPLICIT
                lowered = claim.lower()
                if "[inferred]" in lowered:
                    confidence = ConfidenceSource.INFERRED
                    claim = re.sub(r"\[inferred\]", "", claim, flags=re.IGNORECASE).strip()
                elif "[uncertain]" in lowered:
                    confidence = ConfidenceSource.UNCERTAIN
                    claim = re.sub(r"\[uncertain\]", "", claim, flags=re.IGNORECASE).strip()

                result.append(ExtractedClaim(
                    claim=re.sub(r"\[explicit\]", "", claim, flags=re.IGNORECASE).strip(),
                    location="abstract",
                    confidence=confidence,
                ))
            elif isinstance(claim, dict):
                result.append(ExtractedClaim(
                    claim=claim.get("claim", claim.get("text", "")),
                    location=claim.get("location", "unknown"),
                    confidence=self._normalize_confidence(claim.get("confidence", "explicit")),
                ))

        return result

    def _normalize_confidence(self, value: Any) -> ConfidenceSource:
        """Normalize confidence values from LLM outputs."""
        if isinstance(value, ConfidenceSource):
            return value
        if not isinstance(value, str):
            return ConfidenceSource.EXPLICIT
        cleaned = value.strip().strip("[]").lower()
        if cleaned in ("explicit", "inferred", "uncertain"):
            return ConfidenceSource(cleaned)
        if "infer" in cleaned:
            return ConfidenceSource.INFERRED
        if "uncertain" in cleaned or "unknown" in cleaned:
            return ConfidenceSource.UNCERTAIN
        return ConfidenceSource.EXPLICIT

    def _parse_method(self, method_data: dict[str, Any]) -> ExtractedMethod:
        """解析方法信息"""
        if not method_data:
            return ExtractedMethod(
                name="Unknown",
                description="方法信息提取失败",
                components=[],
                novelty_claims=[],
            )

        return ExtractedMethod(
            name=method_data.get("name", "Unknown"),
            description=method_data.get("description", ""),
            components=method_data.get("components", []),
            novelty_claims=self._parse_claims(method_data.get("novelty_claims", [])),
        )

    def _parse_experiments(self, exp_data: Any) -> Optional[ExtractedExperiment]:
        """解析实验信息

        处理 LLM 可能返回字符串而非列表的情况。
        """
        if not exp_data or not isinstance(exp_data, dict):
            return None

        def ensure_list(value: Any) -> list[str]:
            """确保值是列表类型"""
            if value is None:
                return []
            if isinstance(value, list):
                return [str(v) for v in value if v]
            if isinstance(value, str):
                # 字符串可能是逗号分隔的列表
                if "," in value:
                    return [v.strip() for v in value.split(",") if v.strip()]
                # 或者是单个值
                return [value] if value.strip() else []
            return []

        def ensure_dict(value: Any) -> dict[str, Any]:
            """确保值是字典类型"""
            if value is None:
                return {}
            if isinstance(value, dict):
                return value
            if isinstance(value, str):
                return {"description": value}
            return {}

        return ExtractedExperiment(
            datasets=ensure_list(exp_data.get("datasets")),
            baselines=ensure_list(exp_data.get("baselines")),
            metrics=ensure_list(exp_data.get("metrics")),
            main_results=ensure_dict(exp_data.get("main_results")),
            ablation_studies=ensure_list(exp_data.get("ablation_studies")),
        )

    def _ensure_contributions(
        self,
        contributions: list[ExtractedClaim],
        notes: list[str],
    ) -> tuple[list[ExtractedClaim], list[str]]:
        """Ensure at least one contribution to satisfy ReadingNote validation."""
        if contributions:
            return contributions, notes
        updated_notes = list(notes) if notes else []
        updated_notes.append("No explicit contributions extracted; placeholder claim inserted.")
        return ([
            ExtractedClaim(
                claim="No explicit contributions extracted from source text.",
                location="unknown",
                confidence=ConfidenceSource.UNCERTAIN,
            )
        ], updated_notes)

    def _parse_limitations(self, limitations: list[str | dict]) -> list[ExtractedLimitation]:
        """解析局限性信息"""
        result = []
        for lim in limitations:
            if isinstance(lim, str):
                result.append(ExtractedLimitation(
                    description=lim,
                    acknowledged_by_authors=True,
                ))
            elif isinstance(lim, dict):
                result.append(ExtractedLimitation(
                    description=lim.get("description", lim.get("text", "")),
                    acknowledged_by_authors=lim.get("acknowledged", True),
                    location=lim.get("location", ""),
                ))

        return result

    async def read_paper_v2(self, paper: Paper, pdf_content: Optional[str] = None) -> dict[str, Any]:
        """v2接口：返回ReadingNote及其dict表示

        兼容旧接口，同时提供类型安全的ReadingNote。

        Returns:
            包含reading_note对象和序列化数据的字典
        """
        reading_note = await self.read_to_note(paper, pdf_content)

        # 生成统一输出格式（符合CLAUDE.md 6.4契约要求）
        unified_output = self.to_unified_output(reading_note)

        return {
            "paper_id": paper.id,
            "action": "read_paper_v2",
            "reading_note": reading_note,
            "reading_note_dict": reading_note.model_dump(),
            "analyst_input": reading_note.to_analyst_input(),
            "confidence": reading_note.extraction_confidence,
            "extraction_quality": reading_note.extraction_confidence,
            # 统一输出格式（CLAUDE.md 6.4 要求）
            **unified_output,
        }

    def to_unified_output(self, reading_note: ReadingNote) -> dict[str, Any]:
        """生成符合CLAUDE.md 6.4契约的统一输出格式

        所有 subagent 必须提供：
        - summary: 结论摘要
        - evidence: 证据引用（章节/图表/引文）
        - confidence: 0-1
        - open_questions: 待验证问题

        Args:
            reading_note: Reader 的阅读笔记输出

        Returns:
            统一格式的输出字典
        """
        # 构建 summary: 提取核心信息的一句话总结
        contributions_text = "; ".join([
            c.claim[:100] for c in reading_note.main_contributions[:3]
        ]) if reading_note.main_contributions else "无明确贡献声称"

        summary = (
            f"[{reading_note.paper_type.value}] {reading_note.title[:80]}... "
            f"研究问题: {reading_note.problem_statement[:100]}... "
            f"核心贡献: {contributions_text}"
        )

        # 构建 evidence: 使用新的 Evidence 结构
        evidence_collection = EvidenceCollection()

        # 来自 main_contributions
        for claim in reading_note.main_contributions:
            evidence_collection.add(Evidence(
                content=claim.claim,
                evidence_type=EvidenceType.TEXT,
                location=EvidenceLocation(section=claim.location),
                confidence=0.9 if claim.confidence == ConfidenceSource.EXPLICIT else 0.7,
                source="reader",
            ))

        # 来自 methodology.novelty_claims
        for claim in reading_note.methodology.novelty_claims:
            evidence_collection.add(Evidence(
                content=claim.claim,
                evidence_type=EvidenceType.TEXT,
                location=EvidenceLocation(section=claim.location),
                confidence=0.85 if claim.confidence == ConfidenceSource.EXPLICIT else 0.6,
                source="reader",
            ))

        # 来自 experiments (如果有)
        if reading_note.experiments:
            exp = reading_note.experiments
            if exp.main_results:
                evidence_collection.add(Evidence(
                    content=f"实验结果: {str(exp.main_results)[:200]}",
                    evidence_type=EvidenceType.TABLE,
                    location=EvidenceLocation(section="Experiments"),
                    confidence=0.85,
                    source="reader",
                ))

        # 构建 open_questions: 待验证问题
        open_questions = []

        # 从 extraction_notes 提取问题
        for note in reading_note.extraction_notes:
            if any(kw in note.lower() for kw in ["待验证", "不确定", "unclear", "unknown", "?", "need"]):
                open_questions.append(note)

        # 基于提取置信度生成问题
        if reading_note.extraction_confidence < 0.7:
            open_questions.append(f"提取置信度较低 ({reading_note.extraction_confidence:.2f})，建议核实关键信息")

        # 检查缺失的关键信息
        if not reading_note.experiments:
            open_questions.append("实验信息未提取，需要全文分析")
        if not reading_note.code_available:
            open_questions.append("代码可用性待确认")
        if not reading_note.acknowledged_limitations:
            open_questions.append("论文局限性未明确提及，需要进一步分析")

        return {
            "summary": summary,
            "evidence": evidence_collection.model_dump(),
            "evidence_list": evidence_collection.to_string_list(),  # 向后兼容
            "confidence": reading_note.extraction_confidence,
            "open_questions": open_questions,
        }

    def _calculate_reading_quality(
        self,
        response: str,
        abstract_length: int = 0,
        paper_type: str = "method",
        full_text: bool = False,
    ) -> float:
        """计算阅读质量分数

        评估标准：
        1. 响应内容长度和丰富度
        2. 结构化程度（是否包含预期章节）
        3. 论文类型的特定提取完整性

        Args:
            response: LLM响应内容
            abstract_length: 摘要长度（用于判断输入质量）
            paper_type: 论文类型
            full_text: 是否为全文分析

        Returns:
            质量分数 0.0-1.0
        """
        if not response:
            return 0.3

        score = 0.5  # 基础分

        # 1. 响应长度评估（10-30%）
        response_len = len(response)
        if full_text:
            # 全文分析期望更长的响应
            if response_len > 2000:
                score += 0.15
            elif response_len > 1000:
                score += 0.10
            elif response_len > 500:
                score += 0.05
        else:
            # 摘要分析
            if response_len > 500:
                score += 0.15
            elif response_len > 300:
                score += 0.10
            elif response_len > 150:
                score += 0.05

        # 2. 结构化评估（15-25%）
        structure_keywords = [
            "贡献", "方法", "创新", "问题", "结论",
            "contribution", "method", "novel", "problem", "conclusion",
            "[EXPLICIT]", "[INFERRED]",
        ]
        structure_count = sum(1 for kw in structure_keywords if kw in response)
        score += min(0.20, structure_count * 0.03)

        # 3. 论文类型特定评估（5-15%）
        type_keywords = {
            "method": ["算法", "模型", "方法", "algorithm", "model", "approach"],
            "system": ["系统", "架构", "部署", "system", "architecture", "deploy"],
            "empirical": ["实验", "结果", "数据集", "experiment", "result", "dataset"],
            "survey": ["分类", "对比", "趋势", "category", "comparison", "trend"],
            "theory": ["证明", "定理", "界", "proof", "theorem", "bound"],
        }
        type_kws = type_keywords.get(paper_type, type_keywords["method"])
        type_match = sum(1 for kw in type_kws if kw in response.lower())
        score += min(0.15, type_match * 0.03)

        # 4. 输入质量调整
        if abstract_length < 100:
            score *= 0.9  # 输入太短，降低期望

        return min(1.0, max(0.3, score))
