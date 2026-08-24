#!/usr/bin/env python3
"""
Search for jobs by partial job name, number, or project manager.

Usage:
    python scripts/search_jobs.py cianbro
    python scripts/search_jobs.py "Nathan Lothridge"
    python scripts/search_jobs.py UI240
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import load_current_report, out

from sec_pm_agent.analysis.forecasting import _resolve_jobs


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python scripts/search_jobs.py <query>", file=sys.stderr)
        sys.exit(1)

    query = " ".join(sys.argv[1:])
    report = load_current_report()
    matched = _resolve_jobs(report, [query])

    out({
        "query": query,
        "count": len(matched),
        "matches": [
            {
                "job_number": j.job_number,
                "job_name": j.job_name,
                "project_manager": j.project_manager,
                "job_status": j.job_status,
                "period_ending": j.period_ending,
            }
            for j in matched
        ],
    })


if __name__ == "__main__":
    main()
