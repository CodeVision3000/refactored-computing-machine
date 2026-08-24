#!/usr/bin/env python3
"""
Analyze labor productivity for one or more jobs.

Usage:
    python scripts/labor.py UI24038   # one job
    python scripts/labor.py           # all jobs
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import load_current_report, out

from sec_pm_agent.analysis.forecasting import labor_productivity_analysis


def main() -> None:
    job_ids = sys.argv[1:]
    report = load_current_report()
    out(labor_productivity_analysis(report, job_ids))


if __name__ == "__main__":
    main()
