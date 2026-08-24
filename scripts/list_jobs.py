#!/usr/bin/env python3
"""
List all jobs in the current report with key financial metrics.

Usage:
    python scripts/list_jobs.py
    python scripts/list_jobs.py --pm "Nathan Lothridge"
    python scripts/list_jobs.py --sort variance_to_estimate
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import load_current_report, out

from sec_pm_agent.analysis.forecasting import list_jobs


def main() -> None:
    args = sys.argv[1:]
    pm_filter = None
    sort_by = "job_number"

    i = 0
    while i < len(args):
        if args[i] == "--pm" and i + 1 < len(args):
            pm_filter = args[i + 1]
            i += 2
        elif args[i] == "--sort" and i + 1 < len(args):
            sort_by = args[i + 1]
            i += 2
        else:
            i += 1

    report = load_current_report()
    out(list_jobs(report, pm_filter=pm_filter, sort_by=sort_by))


if __name__ == "__main__":
    main()
