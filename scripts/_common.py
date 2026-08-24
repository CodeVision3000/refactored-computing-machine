"""Shared helpers for all analysis scripts."""
from __future__ import annotations

import json
import sys
from pathlib import Path

# Allow running from project root or scripts/
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from sec_pm_agent.storage.store import dict_to_report
from sec_pm_agent.parser.models import Report


def load_current_report() -> Report:
    data_path = ROOT / "data" / "current_report.json"
    if not data_path.exists():
        print("No report loaded. Run: python parse_pdf.py <report.pdf>", file=sys.stderr)
        sys.exit(1)
    return dict_to_report(json.loads(data_path.read_text(encoding="utf-8")))


def load_history() -> dict[str, Report]:
    from sec_pm_agent.storage.store import load_all_periods
    import os
    orig = Path.cwd()
    os.chdir(ROOT)
    result = load_all_periods()
    os.chdir(orig)
    return result


def out(data: object) -> None:
    """Pretty-print a result dict as JSON."""
    print(json.dumps(data, indent=2, default=str))
