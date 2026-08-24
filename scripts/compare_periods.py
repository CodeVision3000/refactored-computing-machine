#!/usr/bin/env python3
"""
Month-over-month comparison for one or more jobs.

Usage:
    python scripts/compare_periods.py UI24038
    python scripts/compare_periods.py UI24038 02/2026   # compare to specific prior period
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import load_current_report, load_history, out

from sec_pm_agent.analysis.forecasting import compare_periods


def main() -> None:
    args = sys.argv[1:]
    job_ids: list[str] = []
    prior_period: str | None = None

    for arg in args:
        if "/" in arg and len(arg) <= 7:   # looks like MM/YYYY
            prior_period = arg
        else:
            job_ids.append(arg)

    if not job_ids:
        print("Usage: python scripts/compare_periods.py <job_number> [prior_period]",
              file=sys.stderr)
        sys.exit(1)

    report = load_current_report()
    history = load_history()

    prior_report = None
    if prior_period and prior_period in history:
        prior_report = history[prior_period]
    elif history:
        current = report.period_ending
        prior_periods = sorted(p for p in history if p < current)
        if prior_periods:
            prior_report = history[prior_periods[-1]]

    out(compare_periods(report, prior_report, job_ids))


if __name__ == "__main__":
    main()
