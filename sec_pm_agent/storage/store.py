"""
Persistent storage for parsed report history.

Each month's report is stored as JSON under ./data/history/<period>.json.
This enables month-over-month trend comparisons.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from typing import Optional

from ..parser.models import JobFooter, JobLineItem, JobStatus, Report

_DATA_DIR = Path("data") / "history"


def _ensure_dir() -> Path:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    return _DATA_DIR


class DecimalEncoder(json.JSONEncoder):
    """JSON encoder that converts Decimal to string."""
    def default(self, obj):
        if isinstance(obj, Decimal):
            return str(obj)
        return super().default(obj)


def _decimal_decoder(d: dict) -> dict:
    """Hook for json.loads to keep Decimal values as strings (re-parsed on load)."""
    return d


def save_report(report: Report) -> Path:
    """
    Persist a report to disk. Returns the path written.
    The period_ending string is used as the filename key (slashes replaced with dashes).
    """
    key = report.period_ending.replace("/", "-")
    dest = _ensure_dir() / f"{key}.json"

    payload = report_to_dict(report)
    dest.write_text(json.dumps(payload, cls=DecimalEncoder, indent=2))
    return dest


def load_all_periods() -> dict[str, Report]:
    """
    Load all saved reports from disk.
    Returns a dict keyed by period_ending string.
    """
    data_dir = _DATA_DIR
    if not data_dir.exists():
        return {}

    reports: dict[str, Report] = {}
    for json_file in sorted(data_dir.glob("*.json")):
        try:
            payload = json.loads(json_file.read_text())
            report = dict_to_report(payload)
            reports[report.period_ending] = report
        except Exception as exc:
            # Don't crash on a corrupted history file
            pass
    return reports


def get_period(period: str) -> Optional[Report]:
    """Load a single period's report from disk."""
    key = period.replace("/", "-")
    path = _DATA_DIR / f"{key}.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text())
        return dict_to_report(payload)
    except Exception:
        return None


def list_periods() -> list[str]:
    """Return sorted list of stored period strings."""
    if not _DATA_DIR.exists():
        return []
    periods = []
    for f in _DATA_DIR.glob("*.json"):
        period = f.stem.replace("-", "/", 1)
        periods.append(period)
    return sorted(periods)


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------

def _line_to_dict(item: Optional[JobLineItem]) -> Optional[dict]:
    if item is None:
        return None
    return {
        "category": item.category,
        "original_estimate": str(item.original_estimate) if item.original_estimate is not None else None,
        "approved_change": str(item.approved_change) if item.approved_change is not None else None,
        "appr_co_not_intrfcd": str(item.appr_co_not_intrfcd) if item.appr_co_not_intrfcd is not None else None,
        "pending_change": str(item.pending_change) if item.pending_change is not None else None,
        "current_estimate": str(item.current_estimate) if item.current_estimate is not None else None,
        "cost_this_period": str(item.cost_this_period) if item.cost_this_period is not None else None,
        "cost_to_date": str(item.cost_to_date) if item.cost_to_date is not None else None,
        "remaining_committed": str(item.remaining_committed) if item.remaining_committed is not None else None,
        "projected_to_complete": str(item.projected_to_complete) if item.projected_to_complete is not None else None,
        "projected_at_completion": str(item.projected_at_completion) if item.projected_at_completion is not None else None,
        "variance_to_prior_proj": str(item.variance_to_prior_proj) if item.variance_to_prior_proj is not None else None,
        "variance_to_estimate": str(item.variance_to_estimate) if item.variance_to_estimate is not None else None,
    }


def _footer_to_dict(footer: Optional[JobFooter]) -> Optional[dict]:
    if footer is None:
        return None
    return {
        "start_month": footer.start_month,
        "projected_completion_date": footer.projected_completion_date,
        "billed_to_date": str(footer.billed_to_date) if footer.billed_to_date is not None else None,
        "cash_receipts_to_date": str(footer.cash_receipts_to_date) if footer.cash_receipts_to_date is not None else None,
        "cash_expended_to_date": str(footer.cash_expended_to_date) if footer.cash_expended_to_date is not None else None,
        "net_cash_flow": str(footer.net_cash_flow) if footer.net_cash_flow is not None else None,
        "last_projection_date": footer.last_projection_date,
        "last_units_completed": footer.last_units_completed,
        "last_labor_posted": footer.last_labor_posted,
        "current_open_ap": str(footer.current_open_ap) if footer.current_open_ap is not None else None,
    }


def _job_to_dict(job: JobStatus) -> dict:
    line_attrs = [
        "labor_hours", "labor_premium_hours", "total_labor_hours",
        "labor_cost", "labor_premium_cost", "total_labor", "avg_labor_rate",
        "materials", "major_equipment", "subcontractors",
        "sec_rentals", "third_party_rentals", "general_expenses",
        "contingency", "management_reserve", "total_material_services",
        "total_cost", "margin", "total_contract",
    ]
    d: dict = {
        "job_number": job.job_number,
        "job_name": job.job_name,
        "contract_number": job.contract_number,
        "contract_name": job.contract_name,
        "project_manager": job.project_manager,
        "job_status": job.job_status,
        "contract_status": job.contract_status,
        "period_ending": job.period_ending,
        "footer": _footer_to_dict(job.footer),
    }
    for attr in line_attrs:
        d[attr] = _line_to_dict(getattr(job, attr))
    return d


def report_to_dict(report: Report) -> dict:
    return {
        "filename": report.filename,
        "period_ending": report.period_ending,
        "generated_date": report.generated_date,
        "parse_warnings": report.parse_warnings,
        "jobs": [_job_to_dict(j) for j in report.jobs],
    }


def _d_or_none(val: Optional[str]) -> Optional[Decimal]:
    if val is None:
        return None
    try:
        return Decimal(val)
    except Exception:
        return None


def _dict_to_line(d: Optional[dict]) -> Optional[JobLineItem]:
    if d is None:
        return None
    return JobLineItem(
        category=d.get("category", ""),
        original_estimate=_d_or_none(d.get("original_estimate")),
        approved_change=_d_or_none(d.get("approved_change")),
        appr_co_not_intrfcd=_d_or_none(d.get("appr_co_not_intrfcd")),
        pending_change=_d_or_none(d.get("pending_change")),
        current_estimate=_d_or_none(d.get("current_estimate")),
        cost_this_period=_d_or_none(d.get("cost_this_period")),
        cost_to_date=_d_or_none(d.get("cost_to_date")),
        remaining_committed=_d_or_none(d.get("remaining_committed")),
        projected_to_complete=_d_or_none(d.get("projected_to_complete")),
        projected_at_completion=_d_or_none(d.get("projected_at_completion")),
        variance_to_prior_proj=_d_or_none(d.get("variance_to_prior_proj")),
        variance_to_estimate=_d_or_none(d.get("variance_to_estimate")),
    )


def _dict_to_footer(d: Optional[dict]) -> Optional[JobFooter]:
    if d is None:
        return None
    return JobFooter(
        start_month=d.get("start_month"),
        projected_completion_date=d.get("projected_completion_date"),
        billed_to_date=_d_or_none(d.get("billed_to_date")),
        cash_receipts_to_date=_d_or_none(d.get("cash_receipts_to_date")),
        cash_expended_to_date=_d_or_none(d.get("cash_expended_to_date")),
        net_cash_flow=_d_or_none(d.get("net_cash_flow")),
        last_projection_date=d.get("last_projection_date"),
        last_units_completed=d.get("last_units_completed"),
        last_labor_posted=d.get("last_labor_posted"),
        current_open_ap=_d_or_none(d.get("current_open_ap")),
    )


def _dict_to_job(d: dict) -> JobStatus:
    line_attrs = [
        "labor_hours", "labor_premium_hours", "total_labor_hours",
        "labor_cost", "labor_premium_cost", "total_labor", "avg_labor_rate",
        "materials", "major_equipment", "subcontractors",
        "sec_rentals", "third_party_rentals", "general_expenses",
        "contingency", "management_reserve", "total_material_services",
        "total_cost", "margin", "total_contract",
    ]
    job = JobStatus(
        job_number=d["job_number"],
        job_name=d.get("job_name", ""),
        contract_number=d.get("contract_number", ""),
        contract_name=d.get("contract_name", ""),
        project_manager=d.get("project_manager", ""),
        job_status=d.get("job_status", "Open"),
        contract_status=d.get("contract_status", "Open"),
        period_ending=d.get("period_ending", ""),
        footer=_dict_to_footer(d.get("footer")),
    )
    for attr in line_attrs:
        setattr(job, attr, _dict_to_line(d.get(attr)))
    return job


def dict_to_report(d: dict) -> Report:
    return Report(
        filename=d.get("filename", ""),
        period_ending=d.get("period_ending", ""),
        generated_date=d.get("generated_date", ""),
        parse_warnings=d.get("parse_warnings", []),
        jobs=[_dict_to_job(j) for j in d.get("jobs", [])],
    )
