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
        """Generate single paper summary"""
        paper = task.input_data.get("paper", {})
        reader_result = task.input_data.get("reader_result", {})
        analyst_result = task.input_data.get("analyst_result", {})
        critic_result = task.input_data.get("critic_result", {})

        if not paper:
            return {"error": "No paper provided"}

        title = paper.get("title", "Unknown")

        prompt = f"""请为以下论文生成一份结构化的分析报告：

## 论文信息
标题：{title}
作者：{', '.join(paper.get('authors', [])[:5])}
摘要：{paper.get('abstract', '')}

## Reader分析
{reader_result.get('summary', '无')}

## Analyst技术分析
{analyst_result.get('analysis', '无')}

## Critic评审意见
{critic_result.get('raw_response', '无')}

请生成报告，包含：
1. 📋 一句话总结
2. 🎯 核心贡献（3-5点）
3. 💡 技术亮点
4. ⚠️ 主要局限
5. 🔮 潜在影响
6. 📊 综合评分（创新性/严谨性/影响力，各10分）
7. 🏷️ 推荐标签（must_read/recommended/optional）

使用Markdown格式输出。"""

        response = await self.llm.generate(
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.SONNET,  # 报告生成需要严谨分析
        )

        # 添加头部信息
        header = f"""# 📄 论文分析报告

**标题**: {title}
**来源**: {paper.get('source', 'Unknown')}
**日期**: {paper.get('published', 'Unknown')}
**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}

---

"""

        full_report = header + response

        # 保存
        paper_id = paper.get("id", "unknown")
        report_path = await self._save_report(
            full_report, "markdown", f"paper_{paper_id[:20]}"
        )

        return {
            "action": "paper_summary",
            "paper_id": paper_id,
            "title": title,
            "content": full_report,
            "path": str(report_path) if report_path else None,
            "confidence": 0.85,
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
        """Build report content from papers and analysis"""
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
