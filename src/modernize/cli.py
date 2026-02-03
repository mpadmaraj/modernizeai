"""
CLI module for the Agentic Modernization Framework.

Provides the main entry point using Typer with commands:
- modernize start: Begin modernization process
- modernize analyze: Run discovery phase only
- modernize status: Check running job status
"""

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn

from modernize.config import ModernizationConfig, load_config
from modernize.orchestration.workflow import run_modernization_workflow
from modernize.ui.console import print_banner, print_error, print_success

app = typer.Typer(
    name="modernize",
    help="Agentic Modernization Framework - Autonomous legacy code modernization",
    rich_markup_mode="rich",
    no_args_is_help=True,
)

console = Console()


@app.command()
def start(
    repo: Annotated[
        Path,
        typer.Option(
            "--repo", "-r",
            help="Path to the legacy codebase repository",
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ],
    docs: Annotated[
        Path | None,
        typer.Option(
            "--docs", "-d",
            help="Path to documentation folder",
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    config: Annotated[
        Path | None,
        typer.Option(
            "--config", "-c",
            help="Path to modernization strategy YAML configuration",
            exists=True,
            file_okay=True,
            dir_okay=False,
            resolve_path=True,
        ),
    ] = None,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help="Validate configuration without executing modernization",
        ),
    ] = False,
    parallel_agents: Annotated[
        int,
        typer.Option(
            "--parallel", "-p",
            help="Number of parallel developer agents",
            min=1,
            max=8,
        ),
    ] = 2,
) -> None:
    """
    Start the modernization process on a legacy codebase.

    This command initiates the full modernization workflow:
    1. Discovery phase (Architect Agent)
    2. Human review and approval
    3. Parallel implementation (Developer Agents)
    4. Quality validation (Validator Agent)
    5. Merge and finalization
    """
    print_banner()

    console.print(Panel.fit(
        f"[bold blue]Starting Modernization[/]\n\n"
        f"Repository: [cyan]{repo}[/]\n"
        f"Documentation: [cyan]{docs or 'Not provided'}[/]\n"
        f"Configuration: [cyan]{config or 'Using defaults'}[/]\n"
        f"Parallel Agents: [cyan]{parallel_agents}[/]",
        title="Configuration",
        border_style="blue",
    ))

    # Load configuration
    try:
        mod_config = load_config(config) if config else ModernizationConfig()
        mod_config.parallel_agents = parallel_agents
    except Exception as e:
        print_error(f"Failed to load configuration: {e}")
        raise typer.Exit(code=1)

    if dry_run:
        print_success("Configuration validated successfully (dry run)")
        console.print("\n[dim]No changes were made.[/]")
        raise typer.Exit(code=0)

    # Run the modernization workflow
    try:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Initializing modernization workflow...", total=None)

            result = run_modernization_workflow(
                project_root=repo,
                docs_root=docs,
                config=mod_config,
            )

            progress.update(task, description="Workflow completed")

        if result.success:
            print_success(f"Modernization completed! {result.modules_migrated} modules migrated.")
        else:
            print_error(f"Modernization failed: {result.error_message}")
            raise typer.Exit(code=1)

    except KeyboardInterrupt:
        console.print("\n[yellow]Modernization interrupted by user.[/]")
        raise typer.Exit(code=130)


@app.command()
def analyze(
    repo: Annotated[
        Path,
        typer.Option(
            "--repo", "-r",
            help="Path to the legacy codebase repository",
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ],
    output: Annotated[
        Path | None,
        typer.Option(
            "--output", "-o",
            help="Output path for the analysis report",
            file_okay=True,
            dir_okay=False,
            resolve_path=True,
        ),
    ] = None,
) -> None:
    """
    Analyze a codebase without performing modernization.

    Runs only the discovery phase to generate:
    - Tech stack fingerprint
    - Dependency graph
    - Architecture diagrams (Mermaid)
    - Migration recommendations
    """
    print_banner()

    console.print(f"[bold]Analyzing repository:[/] [cyan]{repo}[/]")

    from modernize.agents.architect import ArchitectAgent
    from modernize.state.schema import create_initial_state

    try:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Scanning codebase...", total=None)

            # Create initial state
            state = create_initial_state(project_root=repo)

            # Run architect analysis
            progress.update(task, description="Running tech stack fingerprinting...")
            architect = ArchitectAgent()
            analysis_result = architect.analyze(state)

            progress.update(task, description="Generating report...")

            # Write report
            output_path = output or (repo / "modernization-report.md")
            output_path.write_text(analysis_result.report)

            progress.update(task, description="Analysis complete")

        print_success(f"Analysis report written to: {output_path}")

    except Exception as e:
        print_error(f"Analysis failed: {e}")
        raise typer.Exit(code=1)


@app.command()
def status() -> None:
    """
    Check the status of a running modernization job.

    Displays:
    - Active agents and their current tasks
    - Progress metrics
    - Recent log entries
    """
    print_banner()

    from modernize.state.persistence import load_checkpoint

    try:
        checkpoint = load_checkpoint()

        if not checkpoint:
            console.print("[yellow]No active modernization job found.[/]")
            raise typer.Exit(code=0)

        console.print(Panel.fit(
            f"[bold]Job Status[/]\n\n"
            f"Started: [cyan]{checkpoint.started_at}[/]\n"
            f"Phase: [cyan]{checkpoint.current_phase}[/]\n"
            f"Progress: [cyan]{checkpoint.progress_percent:.1f}%[/]\n"
            f"Active Agents: [cyan]{len(checkpoint.active_agents)}[/]\n"
            f"Completed Modules: [green]{len(checkpoint.completed_modules)}[/]\n"
            f"Failed Modules: [red]{len(checkpoint.failed_modules)}[/]",
            title="Modernization Status",
            border_style="blue",
        ))

    except FileNotFoundError:
        console.print("[yellow]No active modernization job found.[/]")
        raise typer.Exit(code=0)


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version", "-v",
            help="Show version information",
            is_eager=True,
        ),
    ] = False,
) -> None:
    """
    Agentic Modernization Framework

    A CLI-based multi-agent system for autonomous legacy code modernization
    using LangGraph, MCP protocol, and specialized agents.
    """
    if version:
        from modernize import __version__
        console.print(f"modernize version [bold]{__version__}[/]")
        raise typer.Exit()


if __name__ == "__main__":
    app()
