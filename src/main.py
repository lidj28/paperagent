"""Main entry point for PaperAgent"""
import asyncio
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from src.config import get_settings
from src.agents.coordinator import Coordinator
from src.agents.crawlers import ArxivCrawler, SemanticScholarCrawler, HuggingFaceCrawler
from src.agents.reader import ReaderAgent
from src.agents.analyst import AnalystAgent
from src.agents.critic import CriticAgent
from src.agents.pdf_specialist import PDFSpecialist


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

        # Register with coordinator
        for agent in [
            self.arxiv_crawler,
            self.semantic_crawler,
            self.hf_crawler,
            self.reader,
            self.analyst,
            self.critic,
            self.pdf_specialist,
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
        table.add_row(
            paper.source.value,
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


if __name__ == "__main__":
    app()
