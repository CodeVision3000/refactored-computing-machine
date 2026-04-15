"""
CLI entry point for the SEC PM Job Status Report Agent.

Usage:
    sec-pm-agent report.pdf
    sec-pm-agent report.pdf --api-key sk-ant-...
    sec-pm-agent report.pdf --no-save        # don't persist to history
    python -m sec_pm_agent.main report.pdf
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from rich.console import Console

from .parser.pdf_parser import parse_report
from .storage.store import list_periods, save_report
from .ui.display import Display


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="sec-pm-agent",
        description="AI agent for SEC PM Job Status Reports (Sargent Electric Company)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  sec-pm-agent "2026.04.06-MARCH - SEC PM Job Status Report.pdf"
  sec-pm-agent march.pdf --no-save
  sec-pm-agent march.pdf --api-key sk-ant-...
        """,
    )
    parser.add_argument(
        "pdf_path",
        type=Path,
        help="Path to the SEC PM Job Status Report PDF",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("ANTHROPIC_API_KEY"),
        help="Anthropic API key (defaults to ANTHROPIC_API_KEY environment variable)",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Do not save the parsed report to history (no disk writes)",
    )
    parser.add_argument(
        "--use-cache",
        action="store_true",
        help="Use a cached .parsed.json file if available (skip PDF re-parsing)",
    )
    args = parser.parse_args()

    console = Console()
    display = Display(console)

    # Validate inputs
    if not args.pdf_path.exists():
        display.show_error(f"PDF not found: {args.pdf_path}")
        sys.exit(1)

    if not args.api_key:
        display.show_error(
            "Anthropic API key not set. "
            "Pass --api-key or set the ANTHROPIC_API_KEY environment variable."
        )
        sys.exit(1)

    # --- Load .env if present ---
    _load_dotenv()

    # --- Parse the PDF ---
    cache_path = args.pdf_path.with_suffix(".parsed.json")

    if args.use_cache and cache_path.exists():
        console.print(f"[dim]Loading cached parse from {cache_path.name}...[/dim]")
        from .storage.store import _dict_to_report
        import json
        report = _dict_to_report(json.loads(cache_path.read_text()))
        console.print(f"[green]✓[/green] Loaded {report.total_jobs} jobs from cache.")
    else:
        with display.parse_progress(args.pdf_path.name) as progress_cb:
            report = parse_report(args.pdf_path, progress_callback=progress_cb)

        display.show_parse_complete(report)

        # Cache the parse result for fast re-use
        if args.use_cache:
            from .storage.store import _report_to_dict
            import json
            from .storage.store import _DecimalEncoder
            cache_path.write_text(json.dumps(_report_to_dict(report), cls=_DecimalEncoder, indent=2))
            console.print(f"[dim]Cached to {cache_path.name}[/dim]")

    # --- Save to history ---
    if not args.no_save and report.period_ending:
        saved_path = save_report(report)
        display.show_save_complete(saved_path)
    elif not report.period_ending:
        console.print(
            "[yellow]Warning:[/yellow] Could not extract period from report — "
            "skipping history save."
        )

    # --- Show available history ---
    prior = [p for p in list_periods() if p != report.period_ending]
    if prior:
        console.print(f"[dim]Prior periods in history: {', '.join(prior)}[/dim]")

    # --- Launch the conversation ---
    from .agent.conversation import ConversationManager
    mgr = ConversationManager(report, args.api_key, display)
    mgr.run()


def _load_dotenv() -> None:
    """Load .env file if python-dotenv is available and .env exists."""
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass


if __name__ == "__main__":
    main()
