"""
Data models for the SEC PM Job Status Report.

All monetary and hour values use Decimal to avoid float rounding errors
in financial calculations. Optional fields reflect that many cells in the
PDF may be blank or dashed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional


@dataclass
class JobLineItem:
    """One cost or hour row in the report table."""
    category: str
    original_estimate: Optional[Decimal] = None
    approved_change: Optional[Decimal] = None
    appr_co_not_intrfcd: Optional[Decimal] = None
    pending_change: Optional[Decimal] = None
    current_estimate: Optional[Decimal] = None
    cost_this_period: Optional[Decimal] = None
    cost_to_date: Optional[Decimal] = None
    remaining_committed: Optional[Decimal] = None
    projected_to_complete: Optional[Decimal] = None
    projected_at_completion: Optional[Decimal] = None
    variance_to_prior_proj: Optional[Decimal] = None
    variance_to_estimate: Optional[Decimal] = None

    def as_dict(self) -> dict:
        return {
            "category": self.category,
            "original_estimate": str(self.original_estimate) if self.original_estimate is not None else None,
            "approved_change": str(self.approved_change) if self.approved_change is not None else None,
            "current_estimate": str(self.current_estimate) if self.current_estimate is not None else None,
            "cost_this_period": str(self.cost_this_period) if self.cost_this_period is not None else None,
            "cost_to_date": str(self.cost_to_date) if self.cost_to_date is not None else None,
            "remaining_committed": str(self.remaining_committed) if self.remaining_committed is not None else None,
            "projected_to_complete": str(self.projected_to_complete) if self.projected_to_complete is not None else None,
            "projected_at_completion": str(self.projected_at_completion) if self.projected_at_completion is not None else None,
            "variance_to_prior_proj": str(self.variance_to_prior_proj) if self.variance_to_prior_proj is not None else None,
            "variance_to_estimate": str(self.variance_to_estimate) if self.variance_to_estimate is not None else None,
        }


@dataclass
class JobFooter:
    """Summary block at the bottom of each job section."""
    start_month: Optional[str] = None
    projected_completion_date: Optional[str] = None
    billed_to_date: Optional[Decimal] = None
    cash_receipts_to_date: Optional[Decimal] = None
    cash_expended_to_date: Optional[Decimal] = None
    net_cash_flow: Optional[Decimal] = None
    last_projection_date: Optional[str] = None
    last_units_completed: Optional[str] = None
    last_labor_posted: Optional[str] = None
    current_open_ap: Optional[Decimal] = None

    def as_dict(self) -> dict:
        return {
            "start_month": self.start_month,
            "projected_completion_date": self.projected_completion_date,
            "billed_to_date": str(self.billed_to_date) if self.billed_to_date is not None else None,
            "cash_receipts_to_date": str(self.cash_receipts_to_date) if self.cash_receipts_to_date is not None else None,
            "cash_expended_to_date": str(self.cash_expended_to_date) if self.cash_expended_to_date is not None else None,
            "net_cash_flow": str(self.net_cash_flow) if self.net_cash_flow is not None else None,
            "last_projection_date": self.last_projection_date,
            "last_units_completed": self.last_units_completed,
            "last_labor_posted": self.last_labor_posted,
            "current_open_ap": str(self.current_open_ap) if self.current_open_ap is not None else None,
        }


@dataclass
class JobStatus:
    """Complete data for one job from the report."""
    job_number: str
    job_name: str
    contract_number: str = ""
    contract_name: str = ""
    project_manager: str = ""
    job_status: str = "Open"
    contract_status: str = "Open"
    period_ending: str = ""

    # Labor hours rows (separate from cost rows)
    labor_hours: Optional[JobLineItem] = None
    labor_premium_hours: Optional[JobLineItem] = None
    total_labor_hours: Optional[JobLineItem] = None

    # Cost rows
    labor_cost: Optional[JobLineItem] = None
    labor_premium_cost: Optional[JobLineItem] = None
    total_labor: Optional[JobLineItem] = None
    avg_labor_rate: Optional[JobLineItem] = None
    materials: Optional[JobLineItem] = None
    major_equipment: Optional[JobLineItem] = None
    subcontractors: Optional[JobLineItem] = None
    sec_rentals: Optional[JobLineItem] = None
    third_party_rentals: Optional[JobLineItem] = None
    general_expenses: Optional[JobLineItem] = None
    contingency: Optional[JobLineItem] = None
    management_reserve: Optional[JobLineItem] = None
    total_material_services: Optional[JobLineItem] = None

    # Summary rows
    total_cost: Optional[JobLineItem] = None
    margin: Optional[JobLineItem] = None
    total_contract: Optional[JobLineItem] = None

    footer: Optional[JobFooter] = None

    def as_dict(self) -> dict:
        """Compact dict for JSON serialization (used in system prompt context)."""
        result: dict = {
            "job_number": self.job_number,
            "job_name": self.job_name,
            "pm": self.project_manager,
            "status": self.job_status,
            "period_ending": self.period_ending,
        }
        if self.total_cost:
            result["total_cost"] = self.total_cost.as_dict()
        if self.total_contract:
            result["total_contract"] = self.total_contract.as_dict()
        if self.margin:
            result["margin"] = self.margin.as_dict()
        if self.total_labor_hours:
            result["total_labor_hours"] = self.total_labor_hours.as_dict()
        if self.total_labor:
            result["total_labor"] = self.total_labor.as_dict()
        if self.footer:
            result["footer"] = self.footer.as_dict()
        return result

    def full_dict(self) -> dict:
        """Full dict including all line items, for detailed tool queries."""
        d = self.as_dict()
        for attr in [
            "labor_hours", "labor_premium_hours",
            "labor_cost", "labor_premium_cost", "avg_labor_rate",
            "materials", "major_equipment", "subcontractors",
            "sec_rentals", "third_party_rentals", "general_expenses",
            "contingency", "management_reserve", "total_material_services",
        ]:
            val = getattr(self, attr)
            if val is not None:
                d[attr] = val.as_dict()
        return d


@dataclass
class Report:
    """Top-level container for a parsed SEC PM Job Status Report."""
    filename: str
    period_ending: str
    generated_date: str
    jobs: list[JobStatus] = field(default_factory=list)
    parse_warnings: list[str] = field(default_factory=list)

    @property
    def total_jobs(self) -> int:
        return len(self.jobs)

    def get_job(self, job_number: str) -> Optional[JobStatus]:
        for j in self.jobs:
            if j.job_number.upper() == job_number.upper():
                return j
        return None

    def as_summary_dict(self) -> dict:
        """Compact summary for the cached system prompt."""
        return {
            "filename": self.filename,
            "period_ending": self.period_ending,
            "generated_date": self.generated_date,
            "total_jobs": self.total_jobs,
            "jobs": [j.as_dict() for j in self.jobs],
        }
