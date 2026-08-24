#!/usr/bin/env python3
"""
Parse a SEC PM Job Status Report PDF and write to data/current_report.json.

Usage:
    python parse_pdf.py <path_to_report.pdf>

Output:
    data/current_report.json   — full parsed report (current session)
    data/history/<period>.json — archived for month-over-month comparison
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from sec_pm_agent.parser.pdf_parser import parse_report
from sec_pm_agent.storage.store import DecimalEncoder, report_to_dict, save_report


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python parse_pdf.py <path_to_report.pdf>")
        sys.exit(1)

    pdf_path = Path(sys.argv[1])
    if not pdf_path.exists():
        print(f"Error: file not found — {pdf_path}")
        sys.exit(1)

    print(f"Parsing {pdf_path.name} ...")

    def on_progress(current: int, total: int, label: str) -> None:
        print(f"\r  Page {current:>3}/{total}: {label[:60]:<60}", end="", flush=True)

    report = parse_report(pdf_path, progress_callback=on_progress)
    print()  # newline after progress

    print(f"  ✓ {report.total_jobs} jobs found  |  period: {report.period_ending}")

    if report.parse_warnings:
        print(f"  ⚠  {len(report.parse_warnings)} parse warning(s):")
        for w in report.parse_warnings[:5]:
            print(f"     {w}")
        if len(report.parse_warnings) > 5:
            print(f"     ... and {len(report.parse_warnings) - 5} more")

    # Write current report
    data_dir = Path("data")
    data_dir.mkdir(exist_ok=True)
    current_path = data_dir / "current_report.json"
    current_path.write_text(
        json.dumps(report_to_dict(report), cls=DecimalEncoder, indent=2),
        encoding="utf-8",
    )
    print(f"  ✓ Saved → {current_path}")

    # Archive to history for trend analysis
    if report.period_ending:
        saved = save_report(report)
        print(f"  ✓ Archived → {saved}")
    else:
        print("  ⚠  Period not detected — skipping history archive")

    print()
    print("Ready. Start Claude Code:")
    print("  claude")
    print()
    print("Example questions:")
    print('  "Which jobs are most at risk?"')
    print('  "Forecast the Cianbro job"')
    print('  "How is labor tracking on UI24038?"')
    print('  "Give me a portfolio summary by PM"')


if __name__ == "__main__":
    main()
