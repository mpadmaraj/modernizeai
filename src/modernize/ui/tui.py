"""
Terminal User Interface for the Agentic Modernization Framework.

Provides a rich, interactive TUI for monitoring the modernization process
with agent status boards, streaming logs, and human intervention prompts.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text


@dataclass
class AgentStatus:
    """Status information for an agent."""

    name: str
    status: str = "idle"
    current_task: str = ""
    worktree: str = ""
    started_at: datetime | None = None
    completed_tasks: int = 0
    failed_tasks: int = 0


@dataclass
class LogEntry:
    """A log entry for the streaming log viewer."""

    timestamp: datetime
    agent: str
    level: str
    message: str


@dataclass
class TUIState:
    """State for the TUI."""

    agents: dict[str, AgentStatus] = field(default_factory=dict)
    logs: list[LogEntry] = field(default_factory=list)
    current_phase: str = "Initializing"
    progress_percent: float = 0.0
    completed_modules: list[str] = field(default_factory=list)
    failed_modules: list[str] = field(default_factory=list)
    pending_modules: list[str] = field(default_factory=list)
    human_input_pending: bool = False
    human_input_prompt: str = ""


class ModernizationTUI:
    """
    Terminal User Interface for monitoring modernization progress.

    Features:
    - Agent status board
    - Streaming log viewer
    - Progress tracking
    - Human intervention prompts
    """

    MAX_LOG_ENTRIES = 100

    def __init__(self) -> None:
        self.console = Console()
        self.state = TUIState()
        self._live: Live | None = None
        self._running = False
        self._input_callback: Callable[[str], None] | None = None

    def _create_header(self) -> Panel:
        """Create the header panel."""
        header_text = Text()
        header_text.append("AGENTIC MODERNIZATION FRAMEWORK", style="bold white")
        header_text.append(" │ ", style="dim")
        header_text.append(f"Phase: {self.state.current_phase}", style="cyan")
        header_text.append(" │ ", style="dim")
        header_text.append(f"Progress: {self.state.progress_percent:.1f}%", style="green")

        return Panel(header_text, style="blue", height=3)

    def _create_agents_table(self) -> Panel:
        """Create the agents status table."""
        table = Table(show_header=True, header_style="bold", expand=True)
        table.add_column("Agent", style="cyan", width=15)
        table.add_column("Status", width=12)
        table.add_column("Current Task", ratio=2)
        table.add_column("Worktree", width=20)
        table.add_column("✓/✗", width=8)

        status_styles = {
            "idle": "dim",
            "working": "yellow",
            "waiting": "cyan",
            "success": "green",
            "error": "red",
        }

        for agent in self.state.agents.values():
            style = status_styles.get(agent.status, "white")
            table.add_row(
                agent.name,
                f"[{style}]{agent.status}[/]",
                agent.current_task or "-",
                agent.worktree or "-",
                f"[green]{agent.completed_tasks}[/]/[red]{agent.failed_tasks}[/]",
            )

        if not self.state.agents:
            table.add_row(
                "[dim]No agents active[/]",
                "-", "-", "-", "-"
            )

        return Panel(table, title="[bold]Agent Status Board[/]", border_style="blue")

    def _create_log_viewer(self) -> Panel:
        """Create the streaming log viewer panel."""
        log_text = Text()

        # Show last 15 log entries
        recent_logs = self.state.logs[-15:]

        level_styles = {
            "DEBUG": "dim",
            "INFO": "white",
            "WARNING": "yellow",
            "ERROR": "red",
            "SUCCESS": "green",
        }

        for entry in recent_logs:
            time_str = entry.timestamp.strftime("%H:%M:%S")
            style = level_styles.get(entry.level, "white")

            log_text.append(f"[{time_str}] ", style="dim")
            log_text.append(f"[{entry.agent}] ", style="cyan")
            log_text.append(f"{entry.message}\n", style=style)

        if not recent_logs:
            log_text.append("Waiting for activity...", style="dim")

        return Panel(log_text, title="[bold]Streaming Logs[/]", border_style="green")

    def _create_progress_panel(self) -> Panel:
        """Create the progress panel."""
        content = Text()

        completed = len(self.state.completed_modules)
        failed = len(self.state.failed_modules)
        pending = len(self.state.pending_modules)
        total = completed + failed + pending

        content.append("Completed: ", style="dim")
        content.append(f"{completed}", style="bold green")
        content.append(" │ Failed: ", style="dim")
        content.append(f"{failed}", style="bold red")
        content.append(" │ Pending: ", style="dim")
        content.append(f"{pending}", style="bold yellow")
        content.append(f" │ Total: {total}", style="dim")

        return Panel(content, title="[bold]Module Progress[/]", border_style="yellow")

    def _create_input_panel(self) -> Panel | None:
        """Create the human input panel if needed."""
        if not self.state.human_input_pending:
            return None

        content = Text()
        content.append("⚠ Human Input Required\n\n", style="bold yellow")
        content.append(self.state.human_input_prompt, style="white")
        content.append("\n\nType your response and press Enter:", style="dim")

        return Panel(content, title="[bold]Intervention Required[/]", border_style="yellow")

    def _create_layout(self) -> Layout:
        """Create the full TUI layout."""
        layout = Layout()

        # Main structure
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="body"),
            Layout(name="footer", size=5),
        )

        # Body split
        layout["body"].split_row(
            Layout(name="agents", ratio=1),
            Layout(name="logs", ratio=1),
        )

        # Update content
        layout["header"].update(self._create_header())
        layout["agents"].update(self._create_agents_table())
        layout["logs"].update(self._create_log_viewer())

        input_panel = self._create_input_panel()
        if input_panel:
            layout["footer"].update(input_panel)
        else:
            layout["footer"].update(self._create_progress_panel())

        return layout

    def update_agent(
        self,
        name: str,
        status: str,
        task: str = "",
        worktree: str = "",
    ) -> None:
        """Update agent status."""
        if name not in self.state.agents:
            self.state.agents[name] = AgentStatus(name=name)

        agent = self.state.agents[name]
        agent.status = status
        agent.current_task = task
        agent.worktree = worktree

        if status == "working" and not agent.started_at:
            agent.started_at = datetime.now()

    def log(
        self,
        agent: str,
        message: str,
        level: str = "INFO",
    ) -> None:
        """Add a log entry."""
        entry = LogEntry(
            timestamp=datetime.now(),
            agent=agent,
            level=level,
            message=message,
        )
        self.state.logs.append(entry)

        # Trim old entries
        if len(self.state.logs) > self.MAX_LOG_ENTRIES:
            self.state.logs = self.state.logs[-self.MAX_LOG_ENTRIES:]

    def update_progress(
        self,
        phase: str,
        percent: float,
        completed: list[str],
        failed: list[str],
        pending: list[str],
    ) -> None:
        """Update progress information."""
        self.state.current_phase = phase
        self.state.progress_percent = percent
        self.state.completed_modules = completed
        self.state.failed_modules = failed
        self.state.pending_modules = pending

    def request_input(
        self,
        prompt: str,
        callback: Callable[[str], None],
    ) -> None:
        """Request human input."""
        self.state.human_input_pending = True
        self.state.human_input_prompt = prompt
        self._input_callback = callback

    def provide_input(self, response: str) -> None:
        """Handle human input response."""
        self.state.human_input_pending = False
        self.state.human_input_prompt = ""

        if self._input_callback:
            self._input_callback(response)
            self._input_callback = None

    async def run(self) -> None:
        """Run the TUI in a loop."""
        self._running = True

        with Live(
            self._create_layout(),
            console=self.console,
            refresh_per_second=4,
            screen=True,
        ) as live:
            self._live = live

            while self._running:
                live.update(self._create_layout())
                await asyncio.sleep(0.25)

    def stop(self) -> None:
        """Stop the TUI."""
        self._running = False
