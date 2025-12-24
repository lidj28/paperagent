"""Reporter Agent - 报告生成专家"""
from datetime import datetime
from typing import Any, Optional
from pathlib import Path

from src.agents.base import Agent, AgentConfig, AgentRole
from src.models.message import Task
from src.models.paper import Paper
from src.services.llm import get_llm_service, ModelTier
from src.config import get_settings


REPORTER_SYSTEM_PROMPT = """你是一位专业的科技报告撰写专家(Reporter Agent)。

## 职责
1. 整合多个Agent的分析结果
2. 生成结构清晰、内容丰富的研究报告
3. 适应不同的输出格式和受众

## 报告风格
- 专业但易读
- 重点突出，层次分明
- 数据支撑观点
- 适当使用图表和列表

## 报告类型
1. 单篇论文深度分析报告
2. 每日/每周论文速递
3. 研究领域综述
4. 趋势分析报告

## 输出要求
- Markdown格式为主
- 支持HTML导出
- 包含元数据（生成时间、数据来源等）
"""


class ReporterAgent(Agent):
    """
    Reporter Agent - 报告生成专家

    职责：
    - 整合分析结果生成报告
    - 支持多种报告类型
    - 输出多种格式
    """

    def __init__(self, config: AgentConfig | None = None):
        super().__init__(
            agent_id="reporter_main",
            role=AgentRole.WRITER,
            config=config,
        )
        self.llm = get_llm_service()
        self.settings = get_settings()

    @property
    def system_prompt(self) -> str:
        return REPORTER_SYSTEM_PROMPT

    async def process_task(self, task: Task) -> dict[str, Any]:
        """Process report generation task"""
        action = task.input_data.get("action", "generate_report")

        if action == "generate_report":
            return await self._generate_report(task)
        elif action == "daily_digest":
            return await self._generate_daily_digest(task)
        elif action == "paper_summary":
            return await self._generate_paper_summary(task)
        elif action == "trend_report":
            return await self._generate_trend_report(task)

        return {"error": f"Unknown action: {action}"}

    async def _generate_report(self, task: Task) -> dict[str, Any]:
        """Generate a comprehensive report"""
        papers = task.input_data.get("papers", [])
        analysis_results = task.input_data.get("analysis_results", [])
        report_type = task.input_data.get("report_type", "summary")
        format_type = task.input_data.get("format", "markdown")

        if not papers and not analysis_results:
            return {"error": "No papers or analysis results provided"}

        # 构建报告内容
        content = await self._build_report_content(
            papers=papers,
            analysis_results=analysis_results,
            report_type=report_type,
        )

        # 格式化输出
        formatted = self._format_report(content, format_type)

        # 保存报告
        report_path = await self._save_report(formatted, format_type)

        return {
            "action": "generate_report",
            "report_type": report_type,
            "format": format_type,
            "content": formatted,
            "path": str(report_path) if report_path else None,
            "paper_count": len(papers),
            "generated_at": datetime.now().isoformat(),
            "confidence": 0.85,
        }

    async def _generate_daily_digest(self, task: Task) -> dict[str, Any]:
        """Generate daily paper digest"""
        papers = task.input_data.get("papers", [])
        date = task.input_data.get("date", datetime.now().strftime("%Y-%m-%d"))

        if not papers:
            return {"error": "No papers provided for digest"}

        # 按领域分组
        grouped = self._group_papers_by_category(papers)

        # 生成摘要
        digest_parts = [
            f"# 📚 AI论文日报 - {date}\n",
            f"今日共收录 **{len(papers)}** 篇论文\n",
            "---\n",
        ]

        for category, cat_papers in grouped.items():
            digest_parts.append(f"\n## 📁 {category} ({len(cat_papers)}篇)\n")

            for i, paper in enumerate(cat_papers[:5], 1):  # 每类最多5篇
                title = paper.get("title", "Unknown")
                authors = paper.get("authors", [])
                author_str = ", ".join(authors[:3]) + ("..." if len(authors) > 3 else "")
                abstract = paper.get("abstract", "")[:200] + "..."

                digest_parts.append(f"\n### {i}. {title}\n")
                digest_parts.append(f"**作者**: {author_str}\n")
                digest_parts.append(f"\n> {abstract}\n")

        digest_parts.append("\n---\n")
        digest_parts.append(f"*生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}*\n")

        content = "".join(digest_parts)

        # 保存
        report_path = await self._save_report(content, "markdown", f"daily_digest_{date}")

        return {
            "action": "daily_digest",
            "date": date,
            "content": content,
            "path": str(report_path) if report_path else None,
            "paper_count": len(papers),
            "category_count": len(grouped),
            "confidence": 0.9,
        }

    async def _generate_paper_summary(self, task: Task) -> dict[str, Any]:
        """Generate single paper summary using structured analysis data"""
        paper = task.input_data.get("paper", {})
        reader_result = task.input_data.get("reader_result", {})
        analyst_result = task.input_data.get("analyst_result", {})
        critic_result = task.input_data.get("critic_result", {})
        evaluator_result = task.input_data.get("evaluator_result", {})

        if not paper:
            return {"error": "No paper provided"}

        title = paper.get("title", "Unknown")
        paper_id = paper.get("id", "unknown")

        # Get structured analysis
        structured = analyst_result.get("structured", {})
        methodology = structured.get("methodology", {})
        experiments = structured.get("experiments", {})
        evaluation = structured.get("evaluation", {})

        # Get evaluator scores
        eval_data = evaluator_result.get("evaluation", {})
        dim_scores = eval_data.get("dimension_scores", {})
        total_score = eval_data.get("total_score", 0)
        recommendation = eval_data.get("recommendation", {})

        # Build structured report
        report_parts = []

        # Header
        report_parts.append(f"# 📄 论文分析报告\n")
        report_parts.append(f"**标题**: {title}\n")
        report_parts.append(f"**作者**: {', '.join(paper.get('authors', [])[:5])}\n")
        report_parts.append(f"**来源**: {paper.get('source', 'Unknown')}\n")
        report_parts.append(f"**日期**: {paper.get('published_date', 'Unknown')}\n")
        report_parts.append(f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
        report_parts.append("\n---\n\n")

        # One sentence summary
        one_sentence = structured.get("one_sentence_summary", reader_result.get("summary", ""))
        if one_sentence:
            report_parts.append(f"## 📋 一句话总结\n\n{one_sentence}\n\n")

        # Core methodology
        report_parts.append("## 🔬 核心方法\n\n")
        if methodology.get("core_method"):
            report_parts.append(f"**核心算法**: {methodology['core_method']}\n\n")

        if methodology.get("key_components"):
            report_parts.append("**关键组件**:\n")
            for comp in methodology.get("key_components", []):
                report_parts.append(f"- {comp}\n")
            report_parts.append("\n")

        if methodology.get("technical_details"):
            report_parts.append(f"**技术细节**:\n{methodology['technical_details']}\n\n")

        # Innovation points
        if methodology.get("innovation_points"):
            report_parts.append("## 💡 创新点\n\n")
            for i, point in enumerate(methodology.get("innovation_points", []), 1):
                report_parts.append(f"{i}. {point}\n")
            report_parts.append("\n")

        # Experiments
        if experiments:
            report_parts.append("## 🧪 实验分析\n\n")

            if experiments.get("datasets"):
                report_parts.append(f"**数据集**: {', '.join(experiments['datasets'])}\n\n")

            if experiments.get("baselines"):
                report_parts.append(f"**对比方法**: {', '.join(experiments['baselines'])}\n\n")

            if experiments.get("main_results"):
                report_parts.append(f"**主要结果**:\n{experiments['main_results']}\n\n")

            if experiments.get("ablation_findings"):
                report_parts.append(f"**消融实验**:\n{experiments['ablation_findings']}\n\n")

        # Limitations
        if structured.get("limitations"):
            report_parts.append("## ⚠️ 局限性\n\n")
            for lim in structured.get("limitations", []):
                report_parts.append(f"- {lim}\n")
            report_parts.append("\n")

        # Potential applications
        if structured.get("potential_applications"):
            report_parts.append("## 🎯 潜在应用\n\n")
            for app in structured.get("potential_applications", []):
                report_parts.append(f"- {app}\n")
            report_parts.append("\n")

        # Key takeaways
        if structured.get("key_takeaways"):
            report_parts.append("## 📌 核心要点\n\n")
            for i, takeaway in enumerate(structured.get("key_takeaways", []), 1):
                report_parts.append(f"{i}. {takeaway}\n")
            report_parts.append("\n")

        # Multi-dimensional scores
        report_parts.append("## 📊 综合评分\n\n")

        if dim_scores:
            report_parts.append("| 维度 | 评分 | 权重 |\n")
            report_parts.append("|------|------|------|\n")
            for dim_key, dim_data in dim_scores.items():
                name = dim_data.get("name", dim_key)
                score = dim_data.get("score", 0)
                weight = dim_data.get("weight", 0)
                report_parts.append(f"| {name} | {score:.1f}/10 | {weight:.0%} |\n")
            report_parts.append("\n")

        # Analyst scores (from structured analysis)
        if evaluation:
            report_parts.append("**Analyst 技术评分**:\n")
            report_parts.append(f"- 创新性: {evaluation.get('innovation_score', 'N/A')}/10")
            if evaluation.get('score_reasons', {}).get('innovation'):
                report_parts.append(f" - {evaluation['score_reasons']['innovation']}")
            report_parts.append("\n")
            report_parts.append(f"- 严谨性: {evaluation.get('rigor_score', 'N/A')}/10")
            if evaluation.get('score_reasons', {}).get('rigor'):
                report_parts.append(f" - {evaluation['score_reasons']['rigor']}")
            report_parts.append("\n")
            report_parts.append(f"- 清晰度: {evaluation.get('clarity_score', 'N/A')}/10\n")
            report_parts.append(f"- 实用性: {evaluation.get('practicality_score', 'N/A')}/10\n\n")

        # Final recommendation
        report_parts.append("## 🏆 最终评价\n\n")
        report_parts.append(f"**综合评分**: {total_score:.1f}/10\n\n")

        rec_emoji = recommendation.get("emoji", "📄")
        rec_label = recommendation.get("label", "可选")
        report_parts.append(f"**推荐级别**: {rec_emoji} {rec_label}\n\n")

        # Critic review
        if critic_result:
            confidence = critic_result.get("confidence", 0)
            report_parts.append(f"**审核置信度**: {confidence:.0%}\n")
            needs_review = critic_result.get("needs_human_review", False)
            if needs_review:
                report_parts.append("⚠️ *建议人工复核*\n")
            report_parts.append("\n")

        # Related work comparison
        if structured.get("related_work_comparison"):
            report_parts.append("## 📚 相关工作对比\n\n")
            report_parts.append(f"{structured['related_work_comparison']}\n\n")

        report_parts.append("---\n")
        report_parts.append(f"*报告由 PaperAgent 自动生成*\n")

        full_report = "".join(report_parts)

        # Save report
        report_path = await self._save_report(
            full_report, "markdown", f"paper_{paper_id[:20]}"
        )

        return {
            "action": "paper_summary",
            "paper_id": paper_id,
            "title": title,
            "content": full_report,
            "path": str(report_path) if report_path else None,
            "confidence": 0.9,
        }

    async def _generate_trend_report(self, task: Task) -> dict[str, Any]:
        """Generate research trend report"""
        papers = task.input_data.get("papers", [])
        period = task.input_data.get("period", "weekly")
        topic = task.input_data.get("topic", "AI")

        if not papers:
            return {"error": "No papers provided for trend analysis"}

        # 统计信息
        grouped = self._group_papers_by_category(papers)
        category_counts = {k: len(v) for k, v in grouped.items()}

        prompt = f"""请基于以下论文数据生成{topic}领域的研究趋势报告：

## 统计数据
- 论文总数: {len(papers)}
- 时间周期: {period}
- 领域分布: {category_counts}

## 论文样本（前10篇）
{self._format_papers_for_prompt(papers[:10])}

请生成趋势报告，包含：
1. 📈 本期热点方向（3-5个）
2. 🔥 值得关注的论文（5篇）
3. 🌟 新兴研究趋势
4. 📊 领域活跃度分析
5. 🔮 未来展望

使用Markdown格式输出。"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.SONNET,  # 趋势报告需要严谨分析
        )

        header = f"""# 📊 {topic}研究趋势报告

**周期**: {period}
**论文数量**: {len(papers)}
**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}

---

"""

        full_report = header + response

        report_path = await self._save_report(
            full_report, "markdown", f"trend_{period}_{datetime.now().strftime('%Y%m%d')}"
        )

        return {
            "action": "trend_report",
            "period": period,
            "topic": topic,
            "content": full_report,
            "path": str(report_path) if report_path else None,
            "paper_count": len(papers),
            "confidence": 0.8,
        }

    async def _build_report_content(
        self,
        papers: list[dict],
        analysis_results: list[dict],
        report_type: str,
    ) -> str:
        """Build report content from papers and analysis using LLM"""
        if not papers:
            return "# 论文分析报告\n\n暂无论文数据。"

        # 准备论文摘要供 LLM 分析
        papers_summary = []
        for i, paper in enumerate(papers[:15]):  # 限制数量避免 token 过多
            paper_id = paper.get("id", "")
            title = paper.get("title", "Unknown")
            authors = ", ".join(paper.get("authors", [])[:3])
            abstract = paper.get("abstract", "")[:300]
            source = paper.get("source", "Unknown")

            # 查找对应的分析结果
            analysis = next(
                (a for a in analysis_results if a.get("paper_id") == paper_id),
                {}
            )
            analysis_text = analysis.get("summary", analysis.get("analysis", ""))[:200]

            papers_summary.append(
                f"{i+1}. **{title}**\n"
                f"   - 作者: {authors}\n"
                f"   - 来源: {source}\n"
                f"   - 摘要: {abstract}...\n"
                f"   - 分析: {analysis_text}"
            )

        papers_text = "\n\n".join(papers_summary)

        prompt = f"""请基于以下 {len(papers)} 篇论文生成一份结构化的分析报告。

## 论文列表

{papers_text}

## 报告要求

请生成包含以下部分的 Markdown 报告：

1. **概述** (2-3句话总结本批论文的主要方向和特点)

2. **研究热点** (列出3-5个主要研究方向)

3. **重点推荐** (选出2-3篇最值得关注的论文，简要说明推荐理由)

4. **论文列表** (对每篇论文给出一句话总结)

请直接输出 Markdown 格式的报告内容。"""

        try:
            response = await self.llm.generate(
                prompt=prompt,
                system_prompt=self.system_prompt,
                tier=ModelTier.HAIKU,  # 使用快速模型
            )

            # 添加报告头部
            header = f"""# 论文分析报告

**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}
**论文数量**: {len(papers)} 篇
**报告类型**: {report_type}

---

"""
            return header + response

        except Exception as e:
            # 如果 LLM 失败，使用简单拼接作为后备
            return self._build_simple_report(papers, analysis_results)

    def _build_simple_report(
        self,
        papers: list[dict],
        analysis_results: list[dict],
    ) -> str:
        """Build simple report without LLM (fallback)"""
        parts = []

        parts.append(f"# 论文分析报告\n")
        parts.append(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
        parts.append(f"论文数量: {len(papers)}\n\n")
        parts.append("---\n\n")

        # 合并论文和分析结果
        for i, paper in enumerate(papers):
            paper_id = paper.get("id", "")
            title = paper.get("title", "Unknown")

            parts.append(f"## {i+1}. {title}\n\n")
            parts.append(f"**作者**: {', '.join(paper.get('authors', [])[:3])}\n")
            parts.append(f"**来源**: {paper.get('source', 'Unknown')}\n\n")

            # 查找对应的分析结果
            analysis = next(
                (a for a in analysis_results if a.get("paper_id") == paper_id),
                {}
            )

            if analysis:
                parts.append("### 分析摘要\n")
                parts.append(f"{analysis.get('summary', analysis.get('analysis', '无'))}\n\n")

            parts.append("---\n\n")

        return "".join(parts)

    def _format_report(self, content: str, format_type: str) -> str:
        """Format report to specified type"""
        if format_type == "html":
            return self._markdown_to_html(content)
        return content  # Default markdown

    def _markdown_to_html(self, markdown: str) -> str:
        """Convert markdown to HTML"""
        # 简单的Markdown转HTML
        html_parts = [
            "<!DOCTYPE html>",
            "<html><head>",
            '<meta charset="UTF-8">',
            "<title>论文分析报告</title>",
            "<style>",
            "body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; ",
            "max-width: 800px; margin: 0 auto; padding: 20px; line-height: 1.6; }",
            "h1 { color: #2c3e50; border-bottom: 2px solid #3498db; padding-bottom: 10px; }",
            "h2 { color: #34495e; margin-top: 30px; }",
            "blockquote { border-left: 4px solid #3498db; padding-left: 15px; color: #666; }",
            "code { background: #f4f4f4; padding: 2px 6px; border-radius: 3px; }",
            ".tag { display: inline-block; padding: 2px 8px; background: #3498db; color: white; ",
            "border-radius: 12px; font-size: 12px; margin-right: 5px; }",
            "</style>",
            "</head><body>",
        ]

        # 简单转换
        content = markdown
        content = content.replace("\n# ", "\n<h1>").replace("# ", "<h1>")
        content = content.replace("\n## ", "\n</h1><h2>").replace("## ", "<h2>")
        content = content.replace("\n### ", "\n</h2><h3>").replace("### ", "<h3>")
        content = content.replace("\n\n", "</p><p>")
        content = content.replace("**", "<strong>").replace("**", "</strong>")
        content = content.replace("> ", "<blockquote>").replace("\n", "</blockquote>\n")

        html_parts.append(f"<p>{content}</p>")
        html_parts.append("</body></html>")

        return "\n".join(html_parts)

    async def _save_report(
        self,
        content: str,
        format_type: str,
        name: Optional[str] = None,
    ) -> Optional[Path]:
        """Save report to file"""
        try:
            reports_dir = self.settings.data_dir / "reports"
            reports_dir.mkdir(parents=True, exist_ok=True)

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = name or f"report_{timestamp}"
            ext = "html" if format_type == "html" else "md"

            report_path = reports_dir / f"{filename}.{ext}"
            report_path.write_text(content, encoding="utf-8")

            return report_path
        except Exception:
            return None

    def _group_papers_by_category(self, papers: list[dict]) -> dict[str, list[dict]]:
        """Group papers by category"""
        grouped: dict[str, list[dict]] = {}

        for paper in papers:
            categories = paper.get("categories", ["其他"])
            main_category = categories[0] if categories else "其他"

            # 简化分类名
            if "cs.LG" in main_category or "machine learning" in main_category.lower():
                main_category = "机器学习"
            elif "cs.CL" in main_category or "nlp" in main_category.lower():
                main_category = "自然语言处理"
            elif "cs.CV" in main_category or "vision" in main_category.lower():
                main_category = "计算机视觉"
            elif "cs.AI" in main_category:
                main_category = "人工智能"

            if main_category not in grouped:
                grouped[main_category] = []
            grouped[main_category].append(paper)

        return grouped

    def _format_papers_for_prompt(self, papers: list[dict]) -> str:
        """Format papers for LLM prompt"""
        lines = []
        for i, paper in enumerate(papers, 1):
            title = paper.get("title", "Unknown")
            categories = ", ".join(paper.get("categories", [])[:2])
            lines.append(f"{i}. {title} [{categories}]")
        return "\n".join(lines)

    # 便捷方法
    async def generate_paper_report(
        self,
        paper: Paper,
        reader_result: dict | None = None,
        analyst_result: dict | None = None,
        critic_result: dict | None = None,
        evaluator_result: dict | None = None,
    ) -> dict[str, Any]:
        """Generate report for a single paper (convenience method)"""
        task = Task(
            name="paper_summary",
            description=f"Generate report for: {paper.title[:50]}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={
                "paper": paper.model_dump(),
                "reader_result": reader_result or {},
                "analyst_result": analyst_result or {},
                "critic_result": critic_result or {},
                "evaluator_result": evaluator_result or {},
                "action": "paper_summary",
            },
        )
        return await self.process_task(task)

    async def generate_digest(
        self,
        papers: list[Paper],
        date: str | None = None,
    ) -> dict[str, Any]:
        """Generate daily digest (convenience method)"""
        task = Task(
            name="daily_digest",
            description=f"Generate daily digest for {len(papers)} papers",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={
                "papers": [p.model_dump() for p in papers],
                "date": date or datetime.now().strftime("%Y-%m-%d"),
                "action": "daily_digest",
            },
        )
        return await self.process_task(task)
