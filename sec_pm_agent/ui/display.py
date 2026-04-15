"""
Rich-based terminal UI for the SEC PM agent.

Provides formatted output, progress spinners, and styled prompts.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Generator

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table
from rich.text import Text

from ..parser.models import Report


class Display:
    """Handles all terminal output for the agent."""

    def __init__(self, console: Optional[Console] = None):
        self.console = console or Console()

    def show_welcome(self, report: Report, prior_periods: list[str]) -> None:
        """Display the startup banner with report summary."""
        info = Table.grid(padding=(0, 2))
        info.add_column(style="dim")
        info.add_column()
        info.add_row("Report:", report.filename)
        info.add_row("Period:", report.period_ending)
        info.add_row("Generated:", report.generated_date)
        info.add_row("Jobs loaded:", str(report.total_jobs))
        if prior_periods:
            info.add_row("History:", ", ".join(prior_periods))
        else:
            info.add_row("History:", "[dim]None (load more PDFs to enable trend analysis)[/dim]")
        if report.parse_warnings:
            info.add_row(
                "[yellow]Warnings:[/yellow]",
                f"[yellow]{len(report.parse_warnings)} parse issue(s)[/yellow]",
            )

        self.console.print()
        self.console.print(Panel(
            info,
            title="[bold green]SEC PM Job Status Report Agent[/bold green]",
            subtitle="[dim]Sargent Electric Company, LLC[/dim]",
            border_style="green",
        ))
        self.console.print(
            "[dim]Type your question below. "
            "Examples: 'Which jobs are at risk?'  |  "
            "'Forecast UI24038'  |  "
            "'How is labor tracking on the Cianbro job?'[/dim]"
        )
        self.console.print("[dim]Type 'exit' to quit.[/dim]\n")

    def prompt_user(self) -> str:
        """Display the input prompt and return the user's input."""
        try:
            return self.console.input("[bold cyan]You:[/bold cyan] ").strip()
        except (EOFError, KeyboardInterrupt):
            return "exit"

    def show_response(self, text: str) -> None:
        """Render the agent's response as a formatted panel."""
        self.console.print()
        self.console.print(Panel(
            Markdown(text),
            title="[bold blue]Agent[/bold blue]",
            border_style="blue",
            padding=(1, 2),
        ))
        self.console.print()

    def show_parse_complete(self, report: Report) -> None:
        """Show a summary after PDF parsing completes."""
        status = "[green]OK[/green]"
        if report.parse_warnings:
            status = f"[yellow]{len(report.parse_warnings)} warning(s)[/yellow]"

        self.console.print(
            f"[green]✓[/green] Parsed [bold]{report.total_jobs}[/bold] jobs "
            f"from [bold]{report.filename}[/bold]  {status}"
        )

    def show_save_complete(self, path) -> None:
        """Confirm that the report was saved to history."""
        self.console.print(f"[dim]Saved to history: {path}[/dim]")

    def show_error(self, message: str) -> None:
        """Display an error message."""
        self.console.print(f"\n[red]Error:[/red] {message}\n")

    @contextmanager
    def thinking_spinner(self) -> Generator[None, None, None]:
        """Show a spinner while Claude is generating a response."""
        with Progress(
            SpinnerColumn(),
            TextColumn("[dim]Thinking...[/dim]"),
            console=self.console,
            transient=True,
        ) as progress:
            progress.add_task("")
            yield

    @contextmanager
    def tool_spinner(self, tool_name: str) -> Generator[None, None, None]:
        """Show a spinner while a tool is executing."""
        with Progress(
            SpinnerColumn(),
            TextColumn(f"[dim]Running {tool_name}...[/dim]"),
            console=self.console,
            transient=True,
        ) as progress:
            progress.add_task("")
            yield

    @contextmanager
    def parse_progress(self, filename: str):
        """Context manager that returns a callback for parse progress updates."""
        with Progress(
            SpinnerColumn(),
            TextColumn("[dim]{task.description}[/dim]"),
            console=self.console,
            transient=False,
        ) as progress:
            task = progress.add_task(f"Parsing {filename}...", total=None)

            def update(current: int, total: int, label: str):
                progress.update(
                    task,
                    total=total,
                    completed=current,
                    description=f"[dim]Page {current}/{total}: {label[:50]}[/dim]",
                )

            yield update


# Make Optional importable from this module
from typing import Optional
