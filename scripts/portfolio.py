#!/usr/bin/env python3
"""
Portfolio summary: totals, aggregate variance, breakdown by PM.

Usage:
    python scripts/portfolio.py
    python scripts/portfolio.py --pm "Nathan Lothridge"
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import load_current_report, out

from sec_pm_agent.analysis.forecasting import portfolio_summary


def main() -> None:
    args = sys.argv[1:]
    pm_filter = None

    i = 0
    while i < len(args):
        if args[i] == "--pm" and i + 1 < len(args):
            pm_filter = args[i + 1]
            i += 2
        else:
            i += 1

    report = load_current_report()
    out(portfolio_summary(report, pm_filter=pm_filter))


if __name__ == "__main__":
    main()
