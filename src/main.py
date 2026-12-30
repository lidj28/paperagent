"""Main entry point for PaperAgent"""
import asyncio
import os
from typing import Optional
from datetime import datetime

# 必须在任何 huggingface_hub/transformers import 之前设置：
# hf_hub 在 import 时固化 ENDPOINT，国内直连 huggingface.co 会 SSL 失败
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from src.config import get_settings


app = typer.Typer(help="PaperAgent - AI论文追踪与分析系统")
console = Console()


class PaperAgentSystem:
    """Main system orchestrator"""

    def __init__(self):
        # 懒导入：agent 链会拉起 llm 等重依赖，
        # 仅在实际构建系统时导入（web 命令等不经过这里）
        from src.agents.coordinator import Coordinator

        self.settings = get_settings()
        self.coordinator = Coordinator()

        # Initialize agents
        self._init_agents()

    def _init_agents(self):
        """Initialize all agents

        Reader/Analyst/Critic/Evaluator 四个 agent 已删：单篇深读改由
        src.services.analysis 的自主 harness 负责（自列待办、按页取证、
        带 [p.N] 锚点提交结论），不再需要在这里注册四个传结构体的 agent。
        """
        from src.agents.crawler import create_default_crawler
        from src.agents.pdf_specialist import PDFSpecialist
        from src.agents.reporter import ReporterAgent
        from src.agents.publisher import PublisherAgent

        # 统一 Crawler (v2.0)
        self.crawler = create_default_crawler()

        # Specialized
        self.pdf_specialist = PDFSpecialist()

        # Output agents
        self.reporter = ReporterAgent()
        self.publisher = PublisherAgent()

        # Register with coordinator
        for agent in [
            self.crawler,
            self.pdf_specialist,
            self.reporter,
            self.publisher,
        ]:
            self.coordinator.register_agent(agent)

    async def fetch_papers(self, source: str = "all", max_results: int = 20):
        """Fetch papers from specified source(s) using unified Crawler

        Args:
            source: 数据源名称，可选值：
                - "all": 所有已注册的数据源
                - "arxiv": arXiv
                - "semantic_scholar": Semantic Scholar
                - "huggingface": HuggingFace Papers
                - "openreview": OpenReview
                - "acl_anthology": ACL Anthology
                - "dblp": DBLP
            max_results: 每个源的最大获取数量

        Returns:
            论文列表（已去重）
        """
        # 映射 source 参数到 Crawler 数据源
        if source == "all":
            sources = None  # 使用 Crawler 的默认源
        else:
            sources = [source]

        console.print(f"[cyan]Fetching papers from {source}...[/cyan]")

        papers = await self.crawler.fetch_latest(sources=sources, limit=max_results)

        console.print(f"  Found {len(papers)} papers (deduplicated)")

        # 显示每个源的统计
        source_counts: dict[str, int] = {}
        for paper in papers:
            src = paper.source.value if hasattr(paper.source, 'value') else str(paper.source)
            source_counts[src] = source_counts.get(src, 0) + 1

        for src, count in source_counts.items():
            console.print(f"    - {src}: {count}")

        return papers

    async def analyze_paper(self, paper, depth: str = "standard", use_pdf: bool = False):
        """深读一篇论文

        走 src.services.analysis 的自主 harness：一个 agent 自列研究待办、
        用 read_pages / search_paper 按页取证、逐条提交带 [p.N] 锚点的结论，
        最后写报告。旧的 Reader→Analyst→Critic→Evaluator 管线已删 ——
        那条路上 Analyst 之后就再也碰不到原文，结论无从追溯。

        Args:
            paper: Paper 对象（只用它的 id）
            depth: quick / standard / deep / comprehensive，映射到轮次预算
            use_pdf: 保留参数位。锚点地基（paper_pages）本来就是从 PDF 逐页
                     抽的，走不走原文不再是这里的开关；没有文本层的 PDF 会由
                     grounding 直接报错，而不是退回摘要硬编。
        """
        from src.services.analysis.harness import AnalysisConfig

        paper_id = getattr(paper, "id", "") or getattr(paper, "arxiv_id", "")
        if not paper_id:
            return {"paper_id": "", "error": "论文缺少 id", "done": True}

        # depth → 轮次预算。和 profile 的 complexity_level 共用一张换算表
        from src.services.agent_profile import budget_for_complexity
        budget = budget_for_complexity(
            {"comprehensive": "research"}.get(depth, depth),
            AnalysisConfig.budget,
        )

        console.print(f"\n[bold]深读:[/bold] {paper.title[:60]}...")
        console.print(f"  [dim]轮次预算 {budget}（depth={depth}）[/dim]")

        def _echo(event: dict) -> None:
            etype = event.get("type")
            if etype == "stage":
                console.print(f"  [cyan]▸ {event.get('stage')}[/cyan] {event.get('content', '')}")
            elif etype == "tool_call":
                console.print(f"  [dim]  · {event.get('name')}[/dim]")
            elif etype == "finding":
                f = event.get("finding") or {}
                console.print(f"  [green]  ✓ {f.get('id')} {str(f.get('claim'))[:70]}[/green]")
            elif etype == "todos":
                console.print(f"  [dim]  待办 {len(event.get('todos') or [])} 条[/dim]")
            elif etype == "error":
                console.print(f"  [red]  ✗ {event.get('content')}[/red]")

        status = await self.coordinator.analyze_paper_deep(
            paper_id, budget=budget, on_event=_echo
        )

        findings = status.get("findings") or []
        if status.get("error"):
            console.print(f"  [red]✗ 深读失败: {status['error']}[/red]")
        else:
            console.print(
                f"  [green]✓ {len(findings)} 条结论 / "
                f"{status.get('rounds_used', 0)} 轮 / "
                f"报告 {'已生成' if status.get('report') else '未生成'}[/green]"
            )
        return status

    async def generate_report(self, papers, analysis_results=None, report_type="digest"):
        """Generate a report from papers"""
        if report_type == "digest":
            return await self.reporter.generate_digest(papers)
        else:
            return await self.reporter._generate_report(
                papers=[p.model_dump() for p in papers],
                analysis_results=analysis_results or [],
                report_type=report_type,
            )

    async def analyze_and_report(self, paper, depth: str = "standard", use_pdf: bool = False):
        """深读一篇论文并取回报告

        harness 的收尾动作本身就是 write_report（markdown + 每维引用 finding
        的评分），所以这里不再另起一次 Reporter 加工 —— 那样等于拿着已经
        带锚点的结论再摘一遍要，锚点会在第二次转述里丢掉。
        """
        status = await self.analyze_paper(paper, depth=depth, use_pdf=use_pdf)
        if status.get("error"):
            return {"analysis": status, "report": {"error": status.get("error")}}
        return {"analysis": status, "report": status.get("report") or {}}

    async def publish_report(self, content, title, channels=None):
        """Publish report to specified channels"""
        return await self.publisher.publish_report(content, title, channels)


# Global system instance
_system: Optional[PaperAgentSystem] = None


def get_system() -> PaperAgentSystem:
    global _system
    if _system is None:
        _system = PaperAgentSystem()
    return _system


@app.command()
def fetch(
    source: str = typer.Option("arxiv", help="Source: arxiv, huggingface, all"),
    max_results: int = typer.Option(10, help="Maximum papers to fetch"),
    download_pdf: bool = typer.Option(True, help="Download PDF and extract full text"),
):
    """Fetch latest papers from sources (with PDF download)"""
    from src.services.storage import get_storage

    system = get_system()
    storage = get_storage()

    papers = asyncio.run(system.fetch_papers(source, max_results))

    # Save to storage first (metadata only)
    if papers:
        saved_count = storage.add_papers_from_crawl(papers)
        console.print(f"\n[green]Saved {saved_count} new papers to storage[/green]")

    # Download PDFs and extract full text if enabled
    if download_pdf and papers:
        console.print(f"\n[cyan]Downloading PDFs and extracting full text...[/cyan]")
        asyncio.run(_download_pdfs_for_papers(system, storage, papers))

    # Display results
    table = Table(title=f"Found {len(papers)} Papers")
    table.add_column("Source", style="cyan")
    table.add_column("Title", style="white")
    table.add_column("ID", style="dim")
    table.add_column("PDF", style="green")

    for paper in papers[:20]:
        source_str = paper.source.value if hasattr(paper.source, 'value') else str(paper.source)
        paper_id = getattr(paper, 'id', '') or getattr(paper, 'arxiv_id', '')
        # Check if PDF was downloaded
        stored = storage.get_paper(paper_id)
        pdf_status = "OK" if stored and stored.pdf_downloaded else "-"
        table.add_row(
            source_str,
            paper.title[:50] + ("..." if len(paper.title) > 50 else ""),
            paper_id,
            pdf_status,
        )

    console.print(table)
    console.print(f"\n[dim]Tip: Use 'analyze <paper_id>' to analyze a specific paper[/dim]")


async def _download_pdfs_for_papers(system, storage, papers):
    """Download PDFs and extract full text locally (no LLM calls)"""
    from pathlib import Path

    success_count = 0
    failed_count = 0

    for i, paper in enumerate(papers, 1):
        paper_id = getattr(paper, 'id', '') or getattr(paper, 'arxiv_id', '')
        pdf_url = getattr(paper, 'pdf_url', '')

        if not pdf_url:
            continue

        # Check if already downloaded
        stored = storage.get_paper(paper_id)
        if stored and stored.pdf_downloaded and stored.full_text:
            console.print(f"  [{i}/{len(papers)}] {paper_id}: [dim]Already cached[/dim]")
            continue

        console.print(f"  [{i}/{len(papers)}] {paper_id}: ", end="")

        try:
            # Download PDF and extract text locally (NO LLM call)
            result = await system.pdf_specialist.download_and_extract(
                url=pdf_url,
                paper_id=paper_id,
            )

            if result.get("success"):
                pdf_path = result.get("pdf_path", "")
                full_text = result.get("full_text", "")

                # Save to database
                storage.update_paper_pdf(paper_id, pdf_path, full_text)
                success_count += 1
                console.print(f"[green]OK[/green] ({result.get('page_count', 0)} pages, {result.get('char_count', 0)} chars)")
            else:
                failed_count += 1
                console.print(f"[yellow]Failed - {result.get('error', 'Unknown')[:40]}[/yellow]")

        except Exception as e:
            failed_count += 1
            console.print(f"[red]Error - {str(e)[:40]}[/red]")

    console.print(f"\n[green]PDF download complete: {success_count} success, {failed_count} failed[/green]")


@app.command()
def analyze(
    paper_id: str = typer.Argument(..., help="Paper ID (e.g., arxiv:2401.12345)"),
    depth: str = typer.Option("standard", help="Analysis depth: quick, standard, comprehensive"),
    use_pdf: bool = typer.Option(False, "--pdf", help="Use PDF native analysis (includes figures/tables, costs more)"),
):
    """Analyze a specific paper"""
    from src.services.storage import get_storage

    console.print(f"[bold]Analyzing paper:[/bold] {paper_id}")
    mode_info = "PDF native (with figures)" if use_pdf else "text-based"
    console.print(f"[dim]Depth: {depth}, Mode: {mode_info}[/dim]")

    system = get_system()
    storage = get_storage()

    # Get paper from storage
    paper_data = storage.get_paper(paper_id)

    if not paper_data:
        console.print(f"[red]Error: Paper {paper_id} not found in storage.[/red]")
        console.print("[yellow]Tip: Use 'fetch' command first to download papers.[/yellow]")
        return

    # Check if full text is available
    if paper_data.full_text:
        console.print(f"[green]Full text available ({len(paper_data.full_text)} chars)[/green]")
    elif paper_data.pdf_downloaded:
        console.print(f"[cyan]Local PDF available: {paper_data.pdf_local_path}[/cyan]")
    else:
        console.print(f"[yellow]No cached full text. Run 'fetch' to download PDF.[/yellow]")

    # Convert StoredPaper to Paper model for analysis
    from src.models.paper import Paper, PaperSource
    paper = Paper(
        id=paper_data.id,
        title=paper_data.title,
        authors=paper_data.authors,
        abstract=paper_data.abstract,
        source=PaperSource(paper_data.source) if paper_data.source else PaperSource.ARXIV,
        source_id=paper_data.id.split(":")[-1] if ":" in paper_data.id else paper_data.id,
        url=paper_data.url,
        pdf_url=paper_data.pdf_url,
        published_date=paper_data.published_date,
        categories=paper_data.topics,
    )

    # Analyze using cached content only (never downloads)
    console.print(f"\n[cyan]Starting analysis...[/cyan]")
    result = asyncio.run(system.analyze_paper(paper, depth=depth, use_pdf=use_pdf))
    if result.get("error"):
        console.print(f"[red]Error: {result['error']}[/red]")
        return

    # ---- 展示结果 ----
    console.print("\n[bold green]深读完成[/bold green]")
    console.print("=" * 60)
    console.print(f"\n[bold]Title:[/bold] {paper.title}")
    console.print(f"[bold]Paper ID:[/bold] {paper_id}")
    console.print(f"[bold]Run ID:[/bold] {result.get('run_id', '')}")
    console.print(
        f"[bold]轮次:[/bold] {result.get('rounds_used', 0)}/{result.get('budget', 0)}"
    )

    todos = result.get("todos") or []
    if todos:
        console.print("\n[bold]🗒 研究待办（模型自列）[/bold]")
        for t in todos:
            mark = {"done": "✓", "doing": "⟳", "dropped": "✗"}.get(t.get("status"), "☐")
            console.print(f"  {mark} {t.get('id')} {t.get('title', '')}")

    findings = result.get("findings") or []
    if findings:
        console.print(f"\n[bold]🔎 结论（{len(findings)} 条，每条带页码锚点）[/bold]")
        table = Table(show_header=True, header_style="bold")
        table.add_column("ID", style="cyan", no_wrap=True)
        table.add_column("结论")
        table.add_column("锚点", style="dim", no_wrap=True)
        table.add_column("置信", justify="center", no_wrap=True)
        for f in findings:
            conf = f.get("confidence") or ""
            color = {"high": "green", "medium": "yellow", "low": "red"}.get(conf, "white")
            table.add_row(
                str(f.get("id", "")),
                str(f.get("claim", ""))[:90],
                " ".join(f.get("anchors") or [])[:24],
                f"[{color}]{conf}[/{color}]",
            )
        console.print(table)
    else:
        # 一条锚点结论都没有，说明这次没查出可追溯的东西 —— 如实说，不编分数
        console.print("\n[yellow]没有产出任何带锚点的结论[/yellow]")

    report = result.get("report") or {}
    scores = report.get("scores") or {}
    if scores:
        console.print("\n[bold]📊 评分（每维必须引用 finding，拿不到证据的维度为 null）[/bold]")
        score_table = Table(show_header=True, header_style="bold")
        score_table.add_column("维度", style="cyan")
        score_table.add_column("分数", justify="center")
        score_table.add_column("依据", style="dim")
        for dim, entry in scores.items():
            if not isinstance(entry, dict):
                continue
            value = entry.get("score")
            shown = "—" if value is None else f"{value:.1f}/10"
            score_table.add_row(dim, shown, " ".join(entry.get("findings") or [])[:40])
        console.print(score_table)

    markdown = report.get("markdown") or ""
    if markdown:
        console.print(f"\n[bold]📄 报告[/bold]（{len(markdown):,} 字符）")
        console.print(markdown[:1200] + ("\n…" if len(markdown) > 1200 else ""))

    paper_updated = storage.get_paper(paper_id)
    if paper_updated and paper_updated.pdf_downloaded:
        console.print(f"\n[dim]PDF: {paper_updated.pdf_local_path}[/dim]")


@app.command()
def analyze_report(
    paper_id: str = typer.Argument(..., help="Paper ID (e.g., arxiv:2401.12345)"),
    depth: str = typer.Option("standard", help="Analysis depth: quick, standard, comprehensive"),
    use_pdf: bool = typer.Option(False, "--pdf", help="Use PDF native analysis"),
    output: str = typer.Option("file", help="Output: file, console"),
):
    """Analyze a paper and generate a full structured report"""
    from src.services.storage import get_storage

    console.print(f"[bold]📊 Full Analysis & Report[/bold]")
    console.print("=" * 60)
    console.print(f"Paper ID: {paper_id}")
    console.print(f"Depth: {depth}, PDF mode: {use_pdf}")

    system = get_system()
    storage = get_storage()

    # Get paper from storage
    paper_data = storage.get_paper(paper_id)

    if not paper_data:
        console.print(f"[red]Error: Paper {paper_id} not found in storage.[/red]")
        console.print("[yellow]Tip: Use 'fetch' command first to download papers.[/yellow]")
        return

    # Convert StoredPaper to Paper model
    from src.models.paper import Paper, PaperSource
    paper = Paper(
        id=paper_data.id,
        title=paper_data.title,
        authors=paper_data.authors,
        abstract=paper_data.abstract,
        source=PaperSource(paper_data.source) if paper_data.source else PaperSource.ARXIV,
        source_id=paper_data.id.split(":")[-1] if ":" in paper_data.id else paper_data.id,
        url=paper_data.url,
        pdf_url=paper_data.pdf_url,
        published_date=paper_data.published_date,
        categories=paper_data.topics,
    )

    console.print(f"\n[cyan]开始深读并取回报告...[/cyan]")

    result = asyncio.run(system.analyze_and_report(paper, depth=depth, use_pdf=use_pdf))

    analysis = result.get("analysis", {})
    report = result.get("report", {})
    if analysis.get("error"):
        console.print(f"[red]Error: {analysis['error']}[/red]")
        return

    console.print("\n[bold green]深读完成[/bold green]")
    console.print("=" * 60)
    console.print(
        f"结论 {len(analysis.get('findings') or [])} 条 / "
        f"{analysis.get('rounds_used', 0)} 轮 / run={analysis.get('run_id', '')}"
    )

    scores = report.get("scores") or {}
    if scores:
        score_table = Table(title="评分（无锚点不给分）", show_header=True, header_style="bold")
        score_table.add_column("维度", style="cyan")
        score_table.add_column("分数", justify="center")
        score_table.add_column("依据", style="dim")
        for dim, entry in scores.items():
            if not isinstance(entry, dict):
                continue
            value = entry.get("score")
            score_table.add_row(
                dim,
                "—" if value is None else f"{value:.1f}/10",
                " ".join(entry.get("findings") or [])[:40],
            )
        console.print(score_table)

    markdown = report.get("markdown") or ""
    if not markdown:
        console.print("[yellow]这次没有产出报告（可能中途终止或没拿到可引用的结论）[/yellow]")
    elif output == "console":
        preview = markdown[:2000] + ("..." if len(markdown) > 2000 else "")
        console.print(Panel(preview, title="分析报告", border_style="blue"))
    else:
        console.print(f"[dim]报告 {len(markdown):,} 字符，加 --output console 看全文[/dim]")


@app.command()
def status():
    """Show system status"""
    system = get_system()
    status = system.coordinator.get_system_status()

    console.print("\n[bold]PaperAgent System Status[/bold]")
    console.print(f"Active Tasks: {status['active_tasks']}")
    console.print(f"Completed Tasks: {status['completed_tasks']}")

    table = Table(title="Registered Agents")
    table.add_column("ID", style="cyan")
    table.add_column("Role", style="yellow")
    table.add_column("State", style="green")

    for agent_id, agent_status in status['agents'].items():
        table.add_row(agent_id, agent_status['role'], agent_status['state'])

    console.print(table)


@app.command()
def batch_analyze(
    limit: int = typer.Option(10, help="Maximum papers to analyze"),
    depth: str = typer.Option("standard", help="Analysis depth: quick, standard, comprehensive"),
):
    """Batch analyze unanalyzed papers (uses cached full text)"""
    from src.services.storage import get_storage

    console.print("[bold]Batch Analysis[/bold]")
    console.print("=" * 60)

    storage = get_storage()
    system = get_system()

    # Get unanalyzed papers
    unanalyzed = storage.get_unanalyzed_papers(limit=limit)

    if not unanalyzed:
        console.print("[green]All papers have been analyzed![/green]")
        return

    # Count papers with full text
    with_fulltext = sum(1 for p in unanalyzed if p.full_text or p.pdf_downloaded)
    console.print(f"\n[cyan]Found {len(unanalyzed)} unanalyzed papers[/cyan]")
    console.print(f"[dim]{with_fulltext} with cached full text, {len(unanalyzed) - with_fulltext} abstract only[/dim]")
    console.print(f"[dim]Depth: {depth}[/dim]\n")

    success_count = 0
    failed_count = 0

    for i, paper_data in enumerate(unanalyzed, 1):
        has_fulltext = bool(paper_data.full_text or paper_data.pdf_downloaded)
        mode = "[green]full[/green]" if has_fulltext else "[yellow]missing[/yellow]"
        console.print(f"\n[bold]({i}/{len(unanalyzed)})[/bold] {paper_data.title[:50]}... ({mode})")

        if not has_fulltext:
            console.print("  [yellow]Skipped (missing full text)[/yellow]")
            failed_count += 1
            continue

        try:
            # Convert to Paper model
            from src.models.paper import Paper, PaperSource
            paper = Paper(
                id=paper_data.id,
                title=paper_data.title,
                authors=paper_data.authors,
                abstract=paper_data.abstract,
                source=PaperSource(paper_data.source) if paper_data.source else PaperSource.ARXIV,
                source_id=paper_data.id.split(":")[-1] if ":" in paper_data.id else paper_data.id,
                url=paper_data.url,
                pdf_url=paper_data.pdf_url,
                published_date=paper_data.published_date,
                categories=paper_data.topics,
            )

            # Analyze using cached content only
            result = asyncio.run(system.analyze_paper(paper, depth=depth))

            if result.get("error"):
                console.print(f"  [red]✗ {result['error']}[/red]")
                failed_count += 1
            else:
                n = len(result.get("findings") or [])
                if n:
                    console.print(f"  [green]✓ {n} 条带锚点结论[/green]")
                else:
                    console.print("  [yellow]⚠ 没查出可追溯的结论[/yellow]")
                success_count += 1

        except Exception as e:
            console.print(f"  [red]✗ Error: {str(e)}[/red]")
            failed_count += 1

    # Summary
    console.print(f"\n[bold]Batch Analysis Complete![/bold]")
    console.print("=" * 60)
    console.print(f"[green]✓ Successful: {success_count}[/green]")
    if failed_count > 0:
        console.print(f"[red]✗ Failed: {failed_count}[/red]")

    # Update stats
    stats = storage.get_stats()
    console.print(f"\n[dim]Total analyzed: {stats['analyzed_papers']}/{stats['total_papers']}[/dim]")


@app.command()
def demo():
    """Run a quick demo"""
    console.print("[bold green]PaperAgent Demo[/bold green]")
    console.print("=" * 50)

    system = get_system()

    # Fetch some papers
    console.print("\n[bold]Step 1: Fetching papers from arXiv...[/bold]")
    papers = asyncio.run(system.fetch_papers("arxiv", 5))

    if papers:
        console.print(f"\n[bold]Step 2: Analyzing top paper...[/bold]")
        top_paper = papers[0]

        result = asyncio.run(system.analyze_paper(top_paper))
        if result.get("error"):
            console.print(f"[red]Error: {result['error']}[/red]")
            return

        findings = result.get("findings") or []
        console.print("\n[bold]Analysis Result:[/bold]")
        console.print(f"Title: {top_paper.title[:60]}...")
        console.print(f"Run ID: {result.get('run_id', '-')}")
        console.print(f"带锚点结论: {len(findings)} 条 / 轮次 {result.get('rounds_used', 0)}")
        if findings:
            top = findings[0]
            console.print(f"首条: {str(top.get('claim'))[:160]}")
            console.print(f"  锚点: {' '.join(top.get('anchors') or []) or '(无)'}")
        console.print(f"报告: {'已生成' if result.get('report') else '未生成'}")


@app.command()
def report(
    source: str = typer.Option("arxiv", help="Source: arxiv, huggingface, all"),
    max_papers: int = typer.Option(10, help="Maximum papers to include"),
    report_type: str = typer.Option("digest", help="Report type: digest, summary, trend"),
    output: str = typer.Option("file", help="Output: file, email, webhook"),
):
    """Generate and publish a paper report"""
    console.print("[bold]📊 Generating Paper Report[/bold]")
    console.print("=" * 50)

    system = get_system()

    # Step 1: Fetch papers
    console.print(f"\n[cyan]Step 1: Fetching papers from {source}...[/cyan]")
    papers = asyncio.run(system.fetch_papers(source, max_papers))
    console.print(f"  Found {len(papers)} papers")

    if not papers:
        console.print("[red]No papers found![/red]")
        return

    # Step 2: Generate report
    console.print(f"\n[cyan]Step 2: Generating {report_type} report...[/cyan]")

    async def generate():
        result = await system.generate_report(papers, report_type=report_type)
        return result

    report_result = asyncio.run(generate())

    if "error" in report_result:
        console.print(f"[red]Error: {report_result['error']}[/red]")
        return

    content = report_result.get("content", "")
    console.print(f"  Report generated ({len(content)} characters)")

    # Step 3: Publish
    console.print(f"\n[cyan]Step 3: Publishing to {output}...[/cyan]")

    async def publish():
        title = f"AI论文日报 - {datetime.now().strftime('%Y-%m-%d')}"
        result = await system.publish_report(content, title, [output])
        return result

    publish_result = asyncio.run(publish())

    if publish_result.get("success_count", 0) > 0:
        console.print("[green]✅ Report published successfully![/green]")
        for r in publish_result.get("results", []):
            if r.get("success"):
                console.print(f"  → {r.get('message', 'Published')}")
    else:
        console.print("[red]❌ Publishing failed[/red]")

    # Show report preview
    console.print("\n[bold]Report Preview:[/bold]")
    preview = content[:500] + "..." if len(content) > 500 else content
    console.print(Panel(preview, title="Preview", border_style="blue"))


@app.command()
def web(
    host: str = typer.Option("127.0.0.1", help="Host to bind"),
    port: int = typer.Option(8200, help="Port to listen on (0 = auto-pick a free port)"),
):
    """Start the web interface"""
    console.print("[bold green][Web] Starting PaperAgent Web Interface[/bold green]")
    if port:
        console.print(f"Server running at: http://{host}:{port}")
    else:
        console.print("Server port: auto (picking a free port...)")
    console.print("Press Ctrl+C to stop\n")

    from src.web.app import run_server
    run_server(host=host, port=port)


@app.command()
def daily():
    """Run daily paper digest workflow"""
    console.print("[bold green]📚 Daily Paper Digest[/bold green]")
    console.print("=" * 50)
    console.print(f"Date: {datetime.now().strftime('%Y-%m-%d')}\n")

    system = get_system()

    async def run_daily():
        # Fetch from multiple sources
        console.print("[cyan]Fetching papers from all sources...[/cyan]")
        papers = await system.fetch_papers("all", 20)
        console.print(f"  Total: {len(papers)} papers\n")

        if not papers:
            return None

        # Generate digest
        console.print("[cyan]Generating daily digest...[/cyan]")
        report = await system.reporter.generate_digest(papers)
        console.print("  ✅ Digest generated\n")

        # Publish to file
        console.print("[cyan]Saving to file...[/cyan]")
        publish_result = await system.publisher.publish_to_file(
            report.get("content", ""),
            title=f"daily_digest_{datetime.now().strftime('%Y%m%d')}",
        )

        return {
            "papers": len(papers),
            "report": report,
            "publish": publish_result,
        }

    result = asyncio.run(run_daily())

    if result:
        console.print("\n[bold green]✅ Daily digest completed![/bold green]")
        console.print(f"Papers processed: {result['papers']}")
        if result['publish'].get('result', {}).get('success'):
            path = result['publish']['result'].get('details', {}).get('path', 'Unknown')
            console.print(f"Report saved to: {path}")
    else:
        console.print("[red]No papers found for today[/red]")


@app.command()
def scheduler(
    action: str = typer.Argument("status", help="Action: status, start, stop, list"),
):
    """Manage scheduled tasks"""
    from src.services.scheduler import get_scheduler

    sched = get_scheduler()

    if action == "status":
        status = sched.get_status()
        console.print("\n[bold]📅 Scheduler Status[/bold]")
        console.print("=" * 50)
        console.print(f"Running: {'✅ Yes' if status['running'] else '❌ No'}")
        console.print(f"Total Tasks: {status['task_count']}")
        console.print(f"Enabled Tasks: {status['enabled_count']}")

    elif action == "start":
        sched.start()
        console.print("[green]✅ Scheduler started[/green]")

    elif action == "stop":
        sched.stop()
        console.print("[yellow]⏹ Scheduler stopped[/yellow]")

    elif action == "list":
        console.print("\n[bold]📅 Scheduled Tasks[/bold]")
        console.print("=" * 50)

        table = Table()
        table.add_column("ID", style="cyan")
        table.add_column("Name", style="white")
        table.add_column("Type", style="yellow")
        table.add_column("Enabled", style="green")
        table.add_column("Schedule", style="dim")
        table.add_column("Last Run", style="dim")

        for task in sched.list_tasks():
            schedule = task.cron or f"Every {task.interval_hours}h"
            last_run = task.last_run.strftime("%m-%d %H:%M") if task.last_run else "Never"
            table.add_row(
                task.id,
                task.name,
                task.task_type.value,
                "✅" if task.enabled else "❌",
                schedule or "-",
                last_run,
            )

        console.print(table)

    else:
        console.print(f"[red]Unknown action: {action}[/red]")
        console.print("Available: status, start, stop, list")


@app.command()
def run_task(
    task_id: str = typer.Argument(..., help="Task ID to run"),
):
    """Run a scheduled task immediately"""
    from src.services.scheduler import get_scheduler

    sched = get_scheduler()
    console.print(f"[cyan]Running task: {task_id}...[/cyan]")

    result = asyncio.run(sched.execute_task(task_id))

    if "error" in result:
        console.print(f"[red]❌ Error: {result['error']}[/red]")
    else:
        console.print("[green]✅ Task completed successfully[/green]")
        console.print(f"Result: {result}")


@app.command()
def download_pdfs(
    limit: int = typer.Option(50, help="Maximum papers to process"),
    force: bool = typer.Option(False, help="Re-download even if already downloaded"),
):
    """Download PDFs for papers that don't have full text yet"""
    from src.services.storage import get_storage

    console.print("[bold]Downloading PDFs for existing papers[/bold]")
    console.print("=" * 50)

    system = get_system()
    storage = get_storage()

    # Get papers without full text
    all_papers = storage.get_papers(limit=limit)

    if force:
        papers_to_download = [p for p in all_papers if p.pdf_url]
    else:
        papers_to_download = [p for p in all_papers if p.pdf_url and not p.full_text]

    if not papers_to_download:
        console.print("[green]All papers already have full text![/green]")
        return

    console.print(f"[cyan]Found {len(papers_to_download)} papers needing PDF download[/cyan]\n")

    success_count = 0
    failed_count = 0

    for i, paper in enumerate(papers_to_download, 1):
        console.print(f"[{i}/{len(papers_to_download)}] {paper.id}: ", end="")

        try:
            result = asyncio.run(system.pdf_specialist.download_and_extract(
                url=paper.pdf_url,
                paper_id=paper.id,
            ))

            if result.get("success"):
                storage.update_paper_pdf(
                    paper.id,
                    result.get("pdf_path", ""),
                    result.get("full_text", "")
                )
                success_count += 1
                console.print(f"[green]OK[/green] ({result.get('page_count', 0)} pages, {result.get('char_count', 0)} chars)")
            else:
                failed_count += 1
                console.print(f"[yellow]Failed - {result.get('error', 'Unknown')[:50]}[/yellow]")

        except Exception as e:
            failed_count += 1
            console.print(f"[red]Error - {str(e)[:50]}[/red]")

    console.print(f"\n[bold]Download complete![/bold]")
    console.print(f"[green]Success: {success_count}[/green]")
    if failed_count > 0:
        console.print(f"[yellow]Failed: {failed_count}[/yellow]")


@app.command()
def notify(
    message: str = typer.Argument("测试通知", help="Notification message"),
    title: str = typer.Option("PaperAgent", help="Notification title"),
):
    """Send a test notification"""
    from src.services.notification import get_notification_service

    console.print(f"[cyan]Sending notification...[/cyan]")

    notifier = get_notification_service()
    success = notifier.notify(title, message)

    if success:
        console.print("[green]✅ Notification sent[/green]")
    else:
        console.print("[yellow]⚠ Notification may not have been displayed[/yellow]")


if __name__ == "__main__":
    app()
