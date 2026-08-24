#!/usr/bin/env python3
"""
Forecast cost at completion for one or more jobs.

Usage:
    python scripts/forecast.py UI24038           # one job
    python scripts/forecast.py UI24038 burn_rate # specific method
    python scripts/forecast.py                   # all jobs
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import load_current_report, out

from sec_pm_agent.analysis.forecasting import forecast_cost_to_complete


def main() -> None:
    args = sys.argv[1:]
    job_ids: list[str] = []
    method = "report_eac"

    for arg in args:
        if arg in ("report_eac", "burn_rate", "cpi"):
            method = arg
        else:
            job_ids.append(arg)

    report = load_current_report()
    out(forecast_cost_to_complete(report, job_ids, method=method))


if __name__ == "__main__":
    main()
