"""Main entry point for PaperAgent"""
import asyncio
from typing import Optional
from datetime import datetime

import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from src.config import get_settings
from src.agents.coordinator import Coordinator
from src.agents.crawlers import ArxivCrawler, SemanticScholarCrawler, HuggingFaceCrawler
from src.agents.reader import ReaderAgent
from src.agents.analyst import AnalystAgent
from src.agents.critic import CriticAgent
from src.agents.pdf_specialist import PDFSpecialist
from src.agents.reporter import ReporterAgent
from src.agents.publisher import PublisherAgent


app = typer.Typer(help="PaperAgent - AI论文追踪与分析系统")
console = Console()


class PaperAgentSystem:
    """Main system orchestrator"""

    def __init__(self):
        self.settings = get_settings()
        self.coordinator = Coordinator()

        # Initialize agents
        self._init_agents()

    def _init_agents(self):
        """Initialize all agents"""
        # Crawlers
        self.arxiv_crawler = ArxivCrawler()
        self.semantic_crawler = SemanticScholarCrawler()
        self.hf_crawler = HuggingFaceCrawler()

        # Analysis agents
        self.reader = ReaderAgent()
        self.analyst = AnalystAgent()
        self.critic = CriticAgent()

        # Specialized
        self.pdf_specialist = PDFSpecialist()

        # Output agents
        self.reporter = ReporterAgent()
        self.publisher = PublisherAgent()

        # Register with coordinator
        for agent in [
            self.arxiv_crawler,
            self.semantic_crawler,
            self.hf_crawler,
            self.reader,
            self.analyst,
            self.critic,
            self.pdf_specialist,
            self.reporter,
            self.publisher,
        ]:
            self.coordinator.register_agent(agent)

    async def fetch_papers(self, source: str = "all", max_results: int = 20):
        """Fetch papers from specified source"""
        papers = []

        if source in ["all", "arxiv"]:
            console.print("[cyan]Fetching from arXiv...[/cyan]")
            arxiv_papers = await self.arxiv_crawler.fetch_latest(max_results)
            papers.extend(arxiv_papers)
            console.print(f"  Found {len(arxiv_papers)} papers")

        if source in ["all", "huggingface"]:
            console.print("[cyan]Fetching from HuggingFace...[/cyan]")
            hf_papers = await self.hf_crawler.fetch_latest(max_results)
            papers.extend(hf_papers)
            console.print(f"  Found {len(hf_papers)} papers")

        return papers

    async def analyze_paper(self, paper, depth: str = "standard"):
        """Analyze a single paper through the pipeline"""
        console.print(f"\n[bold]Analyzing:[/bold] {paper.title[:60]}...")

        # Step 1: Reader
        console.print("  [dim]→ Reader reading...[/dim]")
        reader_result = await self.reader.quick_read(paper)

        # Step 2: Analyst
        console.print("  [dim]→ Analyst analyzing...[/dim]")
        analyst_result = await self.analyst.analyze(paper, reader_result)

        # Step 3: Critic (Quality Check)
        console.print("  [dim]→ Critic reviewing...[/dim]")
        critic_result = await self.critic.review(paper, reader_result, analyst_result)

        return {
            "paper": paper.model_dump(),
            "reader": reader_result,
            "analyst": analyst_result,
            "critic": critic_result,
            "approved": critic_result.get("confidence", 0) >= 0.5,
        }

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
):
    """Fetch latest papers from sources"""
    system = get_system()

    papers = asyncio.run(system.fetch_papers(source, max_results))

    # Display results
    table = Table(title=f"Found {len(papers)} Papers")
    table.add_column("Source", style="cyan")
    table.add_column("Title", style="white")
    table.add_column("Score", style="green")

    for paper in papers[:20]:
        source_str = paper.source.value if hasattr(paper.source, 'value') else str(paper.source)
        table.add_row(
            source_str,
            paper.title[:60] + ("..." if len(paper.title) > 60 else ""),
            f"{paper.relevance_score:.2f}",
        )

    console.print(table)


@app.command()
def analyze(
    paper_id: str = typer.Argument(..., help="Paper ID (e.g., arxiv:2401.12345)"),
    depth: str = typer.Option("standard", help="Analysis depth: quick, standard, deep"),
):
    """Analyze a specific paper"""
    console.print(f"[bold]Analyzing paper:[/bold] {paper_id}")
    console.print(f"[dim]Depth: {depth}[/dim]")

    # For MVP, fetch paper first if needed
    console.print("\n[yellow]Note: Full implementation would fetch paper details first[/yellow]")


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

        console.print("\n[bold]Analysis Result:[/bold]")
        console.print(f"Title: {top_paper.title[:60]}...")
        console.print(f"Reader Summary: {result['reader'].get('summary', 'N/A')[:200]}...")
        console.print(f"Critic Confidence: {result['critic'].get('confidence', 0):.2f}")
        console.print(f"Approved: {'✅' if result['approved'] else '❌'}")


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
    port: int = typer.Option(8000, help="Port to listen on"),
):
    """Start the web interface"""
    console.print("[bold green]🌐 Starting PaperAgent Web Interface[/bold green]")
    console.print(f"Server running at: http://{host}:{port}")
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
def notify(
    message: str = typer.Argument("测试通知", help="Notification message"),
    title: str = typer.Option("PaperAgent", help="Notification title"),
):
    """Send a test notification"""
    from src.services.notification import get_notification_service, NotificationType

    console.print(f"[cyan]Sending notification...[/cyan]")

    notifier = get_notification_service()
    success = notifier.notify(title, message, NotificationType.INFO)

    if success:
        console.print("[green]✅ Notification sent[/green]")
    else:
        console.print("[yellow]⚠ Notification may not have been displayed[/yellow]")


if __name__ == "__main__":
    app()
