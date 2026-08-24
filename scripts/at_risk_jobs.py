#!/usr/bin/env python3
"""
Identify jobs at risk of going over budget or worsening vs prior projection.

Usage:
    python scripts/at_risk_jobs.py              # default 5% threshold
    python scripts/at_risk_jobs.py 10           # flag jobs >10% over budget
    python scripts/at_risk_jobs.py 5 "Nathan"   # filter by PM
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import load_current_report, out

from sec_pm_agent.analysis.forecasting import get_at_risk_jobs


def main() -> None:
    threshold = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
    pm_filter = sys.argv[2] if len(sys.argv) > 2 else None

    report = load_current_report()
    out(get_at_risk_jobs(report, variance_threshold_pct=threshold, pm_filter=pm_filter))


if __name__ == "__main__":
    main()
