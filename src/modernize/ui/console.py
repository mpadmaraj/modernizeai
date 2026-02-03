"""
Console utilities for the Agentic Modernization Framework.

Provides styled output functions using Rich library.
"""

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

console = Console()


def print_banner() -> None:
    """Print the application banner."""
    banner_text = Text()
    banner_text.append("╔══════════════════════════════════════════════════════════════╗\n", style="bold blue")
    banner_text.append("║", style="bold blue")
    banner_text.append("       AGENTIC MODERNIZATION FRAMEWORK v0.1.0         ", style="bold white")
    banner_text.append("       ║\n", style="bold blue")
    banner_text.append("║", style="bold blue")
    banner_text.append("    Autonomous Legacy Code Modernization System       ", style="dim")
    banner_text.append("       ║\n", style="bold blue")
    banner_text.append("╚══════════════════════════════════════════════════════════════╝", style="bold blue")

    console.print(banner_text)
    console.print()


def print_success(message: str) -> None:
    """Print a success message."""
    console.print(f"[bold green]✓[/] {message}")


def print_error(message: str) -> None:
    """Print an error message."""
    console.print(f"[bold red]✗[/] {message}")


def print_warning(message: str) -> None:
    """Print a warning message."""
    console.print(f"[bold yellow]⚠[/] {message}")


def print_info(message: str) -> None:
    """Print an info message."""
    console.print(f"[bold blue]ℹ[/] {message}")


def print_agent_status(agent_name: str, status: str, task: str | None = None) -> None:
    """Print agent status update."""
    status_colors = {
        "idle": "dim",
        "working": "yellow",
        "success": "green",
        "error": "red",
        "waiting": "cyan",
    }
    color = status_colors.get(status.lower(), "white")

    if task:
        console.print(f"[bold]{agent_name}[/] [{color}]{status}[/]: {task}")
    else:
        console.print(f"[bold]{agent_name}[/] [{color}]{status}[/]")


def print_phase_header(phase_name: str, phase_number: int, total_phases: int) -> None:
    """Print a phase header."""
    console.print()
    console.print(Panel(
        f"[bold]{phase_name}[/]",
        title=f"Phase {phase_number}/{total_phases}",
        border_style="blue",
        expand=False,
    ))


def print_module_status(
    module_name: str,
    status: str,
    details: str | None = None,
) -> None:
    """Print module migration status."""
    icons = {
        "pending": "○",
        "in_progress": "◐",
        "completed": "●",
        "failed": "✗",
        "skipped": "⊘",
    }
    colors = {
        "pending": "dim",
        "in_progress": "yellow",
        "completed": "green",
        "failed": "red",
        "skipped": "dim",
    }

    icon = icons.get(status.lower(), "?")
    color = colors.get(status.lower(), "white")

    line = f"[{color}]{icon}[/] [bold]{module_name}[/]"
    if details:
        line += f" [dim]({details})[/]"

    console.print(line)


def create_progress_table(items: list[dict]) -> None:
    """Create and print a progress table."""
    from rich.table import Table

    table = Table(show_header=True, header_style="bold")
    table.add_column("Module", style="cyan")
    table.add_column("Status")
    table.add_column("Agent")
    table.add_column("Duration")

    for item in items:
        status = item.get("status", "pending")
        status_colors = {
            "pending": "dim",
            "in_progress": "yellow",
            "completed": "green",
            "failed": "red",
        }
        color = status_colors.get(status, "white")

        table.add_row(
            item.get("module", "Unknown"),
            f"[{color}]{status}[/]",
            item.get("agent", "-"),
            item.get("duration", "-"),
        )

    console.print(table)
