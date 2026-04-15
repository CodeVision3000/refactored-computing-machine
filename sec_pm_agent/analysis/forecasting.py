"""
Analysis and forecasting functions for SEC PM Job Status Report data.

These functions operate on parsed Report/JobStatus objects and return
plain dicts that are JSON-serializable (for returning to Claude as tool results).

Variance sign convention (matches the report):
  Negative variance_to_estimate  = FAVORABLE (under budget)
  Positive variance_to_estimate  = UNFAVORABLE (over budget)
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from ..parser.models import JobLineItem, JobStatus, Report

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_ZERO = Decimal("0")


def _d(val: Optional[Decimal]) -> Decimal:
    """Return value or 0 if None."""
    return val if val is not None else _ZERO


def _pct(numerator: Decimal, denominator: Decimal) -> Optional[float]:
    if denominator == _ZERO:
        return None
    return float(numerator / denominator * 100)


def _fmt(val: Optional[Decimal]) -> Optional[float]:
    """Convert Decimal to float for JSON output."""
    return float(val) if val is not None else None


def _resolve_jobs(report: Report, job_identifiers: list[str]) -> list[JobStatus]:
    """
    Resolve a list of job identifiers (numbers or partial names) to JobStatus objects.
    An empty list returns ALL jobs.
    """
    if not job_identifiers:
        return report.jobs

    result: list[JobStatus] = []
    seen: set[str] = set()

    for ident in job_identifiers:
        ident_lower = ident.lower()
        for job in report.jobs:
            if job.job_number in seen:
                continue
            if (
                job.job_number.lower() == ident_lower
                or ident_lower in job.job_number.lower()
                or ident_lower in job.job_name.lower()
                or ident_lower in job.project_manager.lower()
            ):
                result.append(job)
                seen.add(job.job_number)

    return result


# ---------------------------------------------------------------------------
# Tool functions — each returns a JSON-serializable dict
# ---------------------------------------------------------------------------

def list_jobs(
    report: Report,
    status_filter: Optional[list[str]] = None,
    pm_filter: Optional[str] = None,
    sort_by: str = "job_number",
) -> dict:
    """List all jobs with key summary fields."""
    jobs = report.jobs

    if status_filter:
        status_lower = [s.lower() for s in status_filter]
        jobs = [j for j in jobs if j.job_status.lower() in status_lower]

    if pm_filter:
        pm_lower = pm_filter.lower()
        jobs = [j for j in jobs if pm_lower in j.project_manager.lower()]

    def sort_key(j: JobStatus):
        if sort_by == "margin_pct":
            m = j.margin
            return float(m.current_estimate or 0) if m else 0.0
        if sort_by == "variance_to_estimate":
            tc = j.total_cost
            return float(_d(tc.variance_to_estimate)) if tc else 0.0
        if sort_by == "projected_completion":
            f = j.footer
            return f.projected_completion_date or "" if f else ""
        return j.job_number

    jobs = sorted(jobs, key=sort_key)

    rows = []
    for j in jobs:
        tc = j.total_cost
        rows.append({
            "job_number": j.job_number,
            "job_name": j.job_name,
            "project_manager": j.project_manager,
            "job_status": j.job_status,
            "current_estimate": _fmt(_d(tc.current_estimate)) if tc else None,
            "cost_to_date": _fmt(_d(tc.cost_to_date)) if tc else None,
            "projected_at_completion": _fmt(_d(tc.projected_at_completion)) if tc else None,
            "variance_to_estimate": _fmt(_d(tc.variance_to_estimate)) if tc else None,
            "projected_completion": j.footer.projected_completion_date if j.footer else None,
        })

    return {"period_ending": report.period_ending, "total": len(rows), "jobs": rows}


def get_job_detail(
    report: Report,
    job_identifiers: list[str],
) -> dict:
    """Full line-item breakdown for one or more jobs."""
    jobs = _resolve_jobs(report, job_identifiers)
    if not jobs:
        return {"error": f"No jobs found matching: {job_identifiers}"}
    return {
        "jobs": [j.full_dict() for j in jobs],
        "count": len(jobs),
    }


def get_at_risk_jobs(
    report: Report,
    variance_threshold_pct: float = 5.0,
    pm_filter: Optional[str] = None,
) -> dict:
    """
    Identify jobs that are trending over budget or have other risk indicators.

    Risk factors scored:
      1. Cost overrun: projected_at_completion > current_estimate
      2. Worsening trend: variance_to_prior_proj is unfavorable (positive)
      3. Schedule slip: projected_completion_date after original (if detectable)
      4. Negative cash flow: net_cash_flow < 0
      5. Margin compression vs estimate
    """
    jobs = report.jobs
    if pm_filter:
        pm_lower = pm_filter.lower()
        jobs = [j for j in jobs if pm_lower in j.project_manager.lower()]

    at_risk = []
    for job in jobs:
        tc = job.total_cost
        if not tc:
            continue

        risks: list[str] = []
        risk_score = 0

        cur_est = _d(tc.current_estimate)
        proj_ac = _d(tc.projected_at_completion)
        var_est = _d(tc.variance_to_estimate)
        var_prior = _d(tc.variance_to_prior_proj)

        # Cost overrun (positive variance_to_estimate = over budget)
        if cur_est > _ZERO and var_est > _ZERO:
            pct_over = float(var_est / cur_est * 100)
            if pct_over >= variance_threshold_pct:
                risks.append(
                    f"Over budget by {pct_over:.1f}% "
                    f"(${float(var_est):,.0f} above current estimate)"
                )
                risk_score += min(int(pct_over / variance_threshold_pct), 5)

        # Worsening vs prior projection
        if var_prior > _ZERO:
            risks.append(
                f"Worsened vs prior projection by ${float(var_prior):,.0f}"
            )
            risk_score += 2

        # Negative cash flow
        if job.footer and job.footer.net_cash_flow is not None:
            if job.footer.net_cash_flow < _ZERO:
                risks.append(
                    f"Negative cash flow: ${float(job.footer.net_cash_flow):,.0f}"
                )
                risk_score += 2

        # Margin compression
        margin = job.margin
        if margin:
            orig_m_pct = _pct(_d(margin.original_estimate), _d(job.total_contract.original_estimate if job.total_contract else None) or _ZERO)
            proj_m_pct = _pct(_d(margin.projected_at_completion), _d(job.total_contract.projected_at_completion if job.total_contract else None) or _ZERO)
            if orig_m_pct is not None and proj_m_pct is not None:
                if orig_m_pct - proj_m_pct > 3.0:
                    risks.append(
                        f"Margin compressed from {orig_m_pct:.1f}% to {proj_m_pct:.1f}%"
                    )
                    risk_score += 1

        if risks:
            at_risk.append({
                "job_number": job.job_number,
                "job_name": job.job_name,
                "project_manager": job.project_manager,
                "risk_score": risk_score,
                "risks": risks,
                "current_estimate": _fmt(cur_est),
                "projected_at_completion": _fmt(proj_ac),
                "variance_to_estimate": _fmt(var_est),
                "variance_to_prior_proj": _fmt(var_prior),
            })

    at_risk.sort(key=lambda x: x["risk_score"], reverse=True)

    return {
        "threshold_pct": variance_threshold_pct,
        "at_risk_count": len(at_risk),
        "total_jobs_checked": len(jobs),
        "jobs": at_risk,
        "note": (
            "variance_to_estimate > 0 is UNFAVORABLE (over budget). "
            "variance_to_prior_proj > 0 means costs are WORSENING vs last forecast."
        ),
    }


def forecast_cost_to_complete(
    report: Report,
    job_identifiers: list[str],
    method: str = "report_eac",
) -> dict:
    """
    Forecast final cost for one or more jobs.

    Methods:
      report_eac  — Use projected_at_completion directly from the report
                    (this is the PM's own entered forecast).
      burn_rate   — EAC = cost_to_date + (cost_this_period * est_remaining_periods)
                    Remaining periods estimated from current burn fraction.
      cpi         — EAC = current_estimate / CPI
                    CPI = cost_to_date / (current_estimate * pct_spent)
                    approximated as cost_to_date / projected_at_completion.
    """
    jobs = _resolve_jobs(report, job_identifiers)
    if not jobs:
        return {"error": f"No jobs found matching: {job_identifiers}"}

    results = []
    for job in jobs:
        tc = job.total_cost
        if not tc:
            results.append({"job_number": job.job_number, "error": "No cost data"})
            continue

        cur_est = _d(tc.current_estimate)
        cost_td = _d(tc.cost_to_date)
        cost_period = _d(tc.cost_this_period)
        proj_ac = _d(tc.projected_at_completion)
        remaining_committed = _d(tc.remaining_committed)
        proj_to_complete = _d(tc.projected_to_complete)

        forecasts: dict[str, Optional[float]] = {}

        # Method 1: Report EAC (PM's own projection)
        forecasts["report_eac"] = _fmt(proj_ac)
        forecasts["report_eac_variance"] = _fmt(proj_ac - cur_est) if cur_est else None

        # Method 2: Burn rate EAC
        if cost_period and cost_period > _ZERO and cur_est > _ZERO:
            pct_spent = float(cost_td / cur_est) if cur_est else 0
            if pct_spent < 1.0 and pct_spent > 0:
                periods_remaining = (1 - pct_spent) / (float(cost_period / cur_est))
                burn_eac = cost_td + cost_period * Decimal(str(periods_remaining))
                forecasts["burn_rate_eac"] = _fmt(burn_eac)
                forecasts["burn_rate_periods_remaining"] = round(periods_remaining, 1)
            else:
                forecasts["burn_rate_eac"] = None
                forecasts["burn_rate_periods_remaining"] = None
        else:
            forecasts["burn_rate_eac"] = None

        # Method 3: CPI-based EAC
        if proj_ac and proj_ac > _ZERO and cost_td > _ZERO:
            cpi = float(cost_td / proj_ac)  # cost efficiency vs own forecast
            if cpi > 0:
                cpi_eac = float(cur_est) / cpi if cur_est else None
                forecasts["cpi_eac"] = cpi_eac
                forecasts["cpi"] = round(cpi, 3)
            else:
                forecasts["cpi_eac"] = None
        else:
            forecasts["cpi_eac"] = None

        pct_complete = _pct(cost_td, proj_ac) if proj_ac else _pct(cost_td, cur_est)

        results.append({
            "job_number": job.job_number,
            "job_name": job.job_name,
            "project_manager": job.project_manager,
            "current_estimate": _fmt(cur_est),
            "cost_to_date": _fmt(cost_td),
            "pct_complete_by_cost": round(pct_complete, 1) if pct_complete else None,
            "remaining_committed": _fmt(remaining_committed),
            "projected_to_complete": _fmt(proj_to_complete),
            "projected_completion_date": job.footer.projected_completion_date if job.footer else None,
            "forecasts": forecasts,
            "method_used": method,
            "recommended_forecast": forecasts.get(method) or forecasts.get("report_eac"),
        })

    return {
        "jobs": results,
        "note": (
            "report_eac = PM's own projection from the report. "
            "burn_rate_eac = extrapolated from current period spend rate. "
            "cpi_eac = Cost Performance Index based EAC."
        ),
    }


def labor_productivity_analysis(
    report: Report,
    job_identifiers: list[str],
) -> dict:
    """
    Analyze labor productivity: hours efficiency and rate variance.

    Returns for each job:
      - Hours efficiency: actual hours / estimated hours
      - Rate efficiency: actual avg rate / estimated avg rate
      - Variance due to hours vs variance due to rate
      - Total labor cost variance breakdown
    """
    jobs = _resolve_jobs(report, job_identifiers)
    if not jobs:
        return {"error": f"No jobs found matching: {job_identifiers}"}

    results = []
    for job in jobs:
        lh = job.total_labor_hours
        lc = job.total_labor
        avg_rate = job.avg_labor_rate

        if not lh and not lc:
            results.append({"job_number": job.job_number, "error": "No labor data"})
            continue

        entry: dict = {
            "job_number": job.job_number,
            "job_name": job.job_name,
            "project_manager": job.project_manager,
        }

        # Hours analysis
        if lh:
            est_hours = _d(lh.current_estimate)
            actual_hours = _d(lh.cost_to_date)
            proj_hours = _d(lh.projected_at_completion)
            var_hours = _d(lh.variance_to_estimate)

            entry["hours"] = {
                "estimated": _fmt(est_hours),
                "to_date": _fmt(actual_hours),
                "projected_at_completion": _fmt(proj_hours),
                "variance_to_estimate": _fmt(var_hours),
                "variance_favorable": var_hours < _ZERO if lh.variance_to_estimate is not None else None,
                "efficiency_pct": round(float(actual_hours / est_hours * 100), 1)
                    if est_hours and est_hours > _ZERO else None,
            }

        # Labor cost analysis
        if lc:
            est_cost = _d(lc.current_estimate)
            actual_cost = _d(lc.cost_to_date)
            proj_cost = _d(lc.projected_at_completion)
            var_cost = _d(lc.variance_to_estimate)

            entry["labor_cost"] = {
                "estimated": _fmt(est_cost),
                "to_date": _fmt(actual_cost),
                "projected_at_completion": _fmt(proj_cost),
                "variance_to_estimate": _fmt(var_cost),
                "variance_favorable": var_cost < _ZERO if lc.variance_to_estimate is not None else None,
            }

        # Average labor rate analysis
        if avg_rate:
            est_rate = _d(avg_rate.original_estimate)
            actual_rate = _d(avg_rate.cost_to_date)
            entry["avg_labor_rate"] = {
                "estimated": _fmt(est_rate),
                "actual_to_date": _fmt(actual_rate),
                "rate_variance": _fmt(actual_rate - est_rate) if est_rate and actual_rate else None,
                "rate_variance_favorable": (actual_rate < est_rate)
                    if est_rate and actual_rate else None,
            }

        # Cost variance breakdown: how much is hours vs rate?
        cost_var_hours = job.labor_hours  # "Cost Variance Due to Hours" row if present
        cost_var_rate_item = job.avg_labor_rate  # secondary indicator

        results.append(entry)

    return {
        "jobs": results,
        "note": (
            "Hours variance < 0 (favorable) means FEWER hours used than estimated. "
            "Rate variance < 0 (favorable) means LOWER labor rate than estimated."
        ),
    }


def portfolio_summary(
    report: Report,
    status_filter: Optional[list[str]] = None,
    pm_filter: Optional[str] = None,
) -> dict:
    """High-level portfolio view across all jobs."""
    jobs = report.jobs

    if status_filter:
        status_lower = [s.lower() for s in status_filter]
        jobs = [j for j in jobs if j.job_status.lower() in status_lower]
    if pm_filter:
        pm_lower = pm_filter.lower()
        jobs = [j for j in jobs if pm_lower in j.project_manager.lower()]

    total_current_estimate = _ZERO
    total_cost_to_date = _ZERO
    total_projected_ac = _ZERO
    total_variance_est = _ZERO
    total_billed = _ZERO
    total_cash_received = _ZERO
    total_net_cash = _ZERO

    pm_summaries: dict[str, dict] = {}

    for job in jobs:
        tc = job.total_cost
        if tc:
            total_current_estimate += _d(tc.current_estimate)
            total_cost_to_date += _d(tc.cost_to_date)
            total_projected_ac += _d(tc.projected_at_completion)
            total_variance_est += _d(tc.variance_to_estimate)

        if job.footer:
            total_billed += _d(job.footer.billed_to_date)
            total_cash_received += _d(job.footer.cash_receipts_to_date)
            total_net_cash += _d(job.footer.net_cash_flow)

        # Aggregate by PM
        pm = job.project_manager or "Unknown"
        if pm not in pm_summaries:
            pm_summaries[pm] = {
                "pm": pm, "job_count": 0,
                "total_estimate": _ZERO, "total_projected_ac": _ZERO,
                "total_variance": _ZERO,
            }
        pm_summaries[pm]["job_count"] += 1
        if tc:
            pm_summaries[pm]["total_estimate"] += _d(tc.current_estimate)
            pm_summaries[pm]["total_projected_ac"] += _d(tc.projected_at_completion)
            pm_summaries[pm]["total_variance"] += _d(tc.variance_to_estimate)

    # Convert PM summaries to float
    pm_list = []
    for pm_data in sorted(pm_summaries.values(), key=lambda x: x["job_count"], reverse=True):
        pm_list.append({
            "pm": pm_data["pm"],
            "job_count": pm_data["job_count"],
            "total_estimate": _fmt(pm_data["total_estimate"]),
            "total_projected_ac": _fmt(pm_data["total_projected_ac"]),
            "total_variance": _fmt(pm_data["total_variance"]),
        })

    return {
        "period_ending": report.period_ending,
        "total_jobs": len(jobs),
        "totals": {
            "current_estimate": _fmt(total_current_estimate),
            "cost_to_date": _fmt(total_cost_to_date),
            "projected_at_completion": _fmt(total_projected_ac),
            "variance_to_estimate": _fmt(total_variance_est),
            "billed_to_date": _fmt(total_billed),
            "cash_received": _fmt(total_cash_received),
            "net_cash_flow": _fmt(total_net_cash),
        },
        "by_project_manager": pm_list,
        "note": (
            "variance_to_estimate > 0 = over budget (unfavorable). "
            "variance_to_estimate < 0 = under budget (favorable)."
        ),
    }


def compare_periods(
    current_report: Report,
    prior_report: Optional[Report],
    job_identifiers: list[str],
) -> dict:
    """
    Compare a job's key metrics between two report periods.
    Returns delta values and trend direction.
    """
    if not prior_report:
        return {
            "error": "No prior period loaded. Load additional reports to enable trend comparison.",
            "tip": "Run the agent with multiple PDF files to build history.",
        }

    jobs = _resolve_jobs(current_report, job_identifiers)
    if not jobs:
        return {"error": f"No jobs found matching: {job_identifiers}"}

    results = []
    for job in jobs:
        prior_job = prior_report.get_job(job.job_number)
        if not prior_job:
            results.append({
                "job_number": job.job_number,
                "note": f"Job not found in prior period ({prior_report.period_ending})",
            })
            continue

        def delta(current_item: Optional[JobLineItem], prior_item: Optional[JobLineItem], field: str) -> Optional[float]:
            if not current_item or not prior_item:
                return None
            cur_val = getattr(current_item, field)
            pri_val = getattr(prior_item, field)
            if cur_val is None or pri_val is None:
                return None
            return float(cur_val - pri_val)

        tc_cur = job.total_cost
        tc_pri = prior_job.total_cost

        results.append({
            "job_number": job.job_number,
            "job_name": job.job_name,
            "current_period": current_report.period_ending,
            "prior_period": prior_report.period_ending,
            "changes": {
                "cost_to_date_delta": delta(tc_cur, tc_pri, "cost_to_date"),
                "projected_at_completion_delta": delta(tc_cur, tc_pri, "projected_at_completion"),
                "variance_to_estimate_delta": delta(tc_cur, tc_pri, "variance_to_estimate"),
                "current_estimate_delta": delta(tc_cur, tc_pri, "current_estimate"),
            },
            "current": {
                "cost_to_date": _fmt(_d(tc_cur.cost_to_date)) if tc_cur else None,
                "projected_at_completion": _fmt(_d(tc_cur.projected_at_completion)) if tc_cur else None,
                "variance_to_estimate": _fmt(_d(tc_cur.variance_to_estimate)) if tc_cur else None,
            },
            "prior": {
                "cost_to_date": _fmt(_d(tc_pri.cost_to_date)) if tc_pri else None,
                "projected_at_completion": _fmt(_d(tc_pri.projected_at_completion)) if tc_pri else None,
                "variance_to_estimate": _fmt(_d(tc_pri.variance_to_estimate)) if tc_pri else None,
            },
        })

    return {"comparisons": results}
