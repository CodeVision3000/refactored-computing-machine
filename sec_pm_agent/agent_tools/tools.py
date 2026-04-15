"""
Claude tool definitions and dispatcher for the SEC PM forecasting agent.

Tool schemas are defined here as plain dicts matching the Anthropic API format.
The dispatcher routes tool_use blocks from Claude to the analysis functions.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from ..analysis.forecasting import (
    compare_periods,
    forecast_cost_to_complete,
    get_at_risk_jobs,
    get_job_detail,
    labor_productivity_analysis,
    list_jobs,
    portfolio_summary,
)
from ..parser.models import Report

# ---------------------------------------------------------------------------
# Tool schema definitions
# ---------------------------------------------------------------------------

TOOL_DEFINITIONS: list[dict] = [
    {
        "name": "list_jobs",
        "description": (
            "List all jobs in the current report with key summary fields: "
            "job number, name, project manager, status, current estimate, "
            "cost to date, projected at completion, and variance to estimate. "
            "Use this to get an overview or find a job number before querying details."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "status_filter": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Filter by job status, e.g. ['Open', 'Closed']. Omit for all jobs.",
                },
                "pm_filter": {
                    "type": "string",
                    "description": "Filter to a specific project manager (partial name match).",
                },
                "sort_by": {
                    "type": "string",
                    "enum": ["job_number", "margin_pct", "variance_to_estimate", "projected_completion"],
                    "description": "Sort order for results. Default: job_number.",
                },
            },
            "required": [],
        },
    },
    {
        "name": "get_job_detail",
        "description": (
            "Get the full line-item cost breakdown for one or more jobs, including "
            "all cost categories (labor, materials, subcontractors, etc.) with "
            "original estimate, current estimate, cost to date, and variances."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "job_identifiers": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Job numbers or partial job names to look up. E.g. ['UI24038'] or ['Cianbro'].",
                },
            },
            "required": ["job_identifiers"],
        },
    },
    {
        "name": "get_at_risk_jobs",
        "description": (
            "Find jobs that are over budget, worsening vs prior projection, "
            "or have negative cash flow. Returns a prioritized risk list with "
            "specific risk factors explained for each job."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "variance_threshold_pct": {
                    "type": "number",
                    "description": "Flag jobs where projected_at_completion exceeds current_estimate by this percentage. Default: 5.",
                },
                "pm_filter": {
                    "type": "string",
                    "description": "Limit results to a specific project manager.",
                },
            },
            "required": [],
        },
    },
    {
        "name": "forecast_cost_to_complete",
        "description": (
            "Forecast the final cost at completion for one or more jobs using "
            "three methods: (1) report_eac — the PM's own projected-at-completion "
            "from the report, (2) burn_rate — extrapolated from current period spend, "
            "(3) cpi — Cost Performance Index based estimate. "
            "Also shows percent complete and remaining work."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "job_identifiers": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Job numbers or partial names. Pass [] for all active jobs.",
                },
                "method": {
                    "type": "string",
                    "enum": ["report_eac", "burn_rate", "cpi"],
                    "description": "Primary forecast method to highlight. Default: report_eac.",
                },
            },
            "required": ["job_identifiers"],
        },
    },
    {
        "name": "labor_productivity_analysis",
        "description": (
            "Analyze labor efficiency for one or more jobs: "
            "actual hours vs estimated hours, actual average labor rate vs estimated, "
            "and whether variances are favorable or unfavorable. "
            "Use this to understand if a job is running efficiently on labor."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "job_identifiers": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Job numbers or partial names. Pass [] for all jobs.",
                },
            },
            "required": ["job_identifiers"],
        },
    },
    {
        "name": "compare_periods",
        "description": (
            "Compare a job's key metrics between the current and a prior report period. "
            "Shows delta changes in cost to date, projected at completion, and variance. "
            "Requires prior period data to be loaded (via --history flag or multiple PDFs)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "job_identifiers": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Job numbers or partial names to compare.",
                },
                "prior_period": {
                    "type": "string",
                    "description": "Prior period string to compare against, e.g. '02/2026'. If omitted, uses most recent prior period.",
                },
            },
            "required": ["job_identifiers"],
        },
    },
    {
        "name": "portfolio_summary",
        "description": (
            "Get a high-level portfolio view: total active jobs, total contract value, "
            "total projected at completion, aggregate variance, billed to date, "
            "cash received, and breakdown by project manager."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "status_filter": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Filter by job status, e.g. ['Open']. Omit for all.",
                },
                "pm_filter": {
                    "type": "string",
                    "description": "Filter to a specific project manager.",
                },
            },
            "required": [],
        },
    },
    {
        "name": "search_jobs",
        "description": (
            "Search for jobs by partial job name, job number, or project manager name. "
            "Useful for finding a job when you only know part of its name."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search term to match against job name, number, or PM.",
                },
            },
            "required": ["query"],
        },
    },
]


# ---------------------------------------------------------------------------
# Tool dispatcher
# ---------------------------------------------------------------------------

class ToolDispatcher:
    """Routes Claude tool_use requests to the appropriate analysis functions."""

    def __init__(
        self,
        current_report: Report,
        history: Optional[dict[str, Report]] = None,
    ):
        self.report = current_report
        self.history = history or {}

    def dispatch(self, tool_name: str, tool_input: dict[str, Any]) -> dict:
        """
        Execute a tool by name with the given input dict.
        Returns a JSON-serializable dict result.
        """
        try:
            handler = getattr(self, f"_tool_{tool_name}", None)
            if handler is None:
                return {"error": f"Unknown tool: {tool_name}"}
            return handler(**tool_input)
        except Exception as exc:
            return {
                "error": f"Tool '{tool_name}' failed: {type(exc).__name__}: {exc}",
                "input": tool_input,
            }

    def _tool_list_jobs(
        self,
        status_filter: Optional[list[str]] = None,
        pm_filter: Optional[str] = None,
        sort_by: str = "job_number",
    ) -> dict:
        return list_jobs(self.report, status_filter, pm_filter, sort_by)

    def _tool_get_job_detail(self, job_identifiers: list[str]) -> dict:
        return get_job_detail(self.report, job_identifiers)

    def _tool_get_at_risk_jobs(
        self,
        variance_threshold_pct: float = 5.0,
        pm_filter: Optional[str] = None,
    ) -> dict:
        return get_at_risk_jobs(self.report, variance_threshold_pct, pm_filter)

    def _tool_forecast_cost_to_complete(
        self,
        job_identifiers: list[str],
        method: str = "report_eac",
    ) -> dict:
        return forecast_cost_to_complete(self.report, job_identifiers, method)

    def _tool_labor_productivity_analysis(
        self,
        job_identifiers: list[str],
    ) -> dict:
        return labor_productivity_analysis(self.report, job_identifiers)

    def _tool_compare_periods(
        self,
        job_identifiers: list[str],
        prior_period: Optional[str] = None,
    ) -> dict:
        prior_report = self._get_prior_report(prior_period)
        return compare_periods(self.report, prior_report, job_identifiers)

    def _tool_portfolio_summary(
        self,
        status_filter: Optional[list[str]] = None,
        pm_filter: Optional[str] = None,
    ) -> dict:
        return portfolio_summary(self.report, status_filter, pm_filter)

    def _tool_search_jobs(self, query: str) -> dict:
        from ..analysis.forecasting import _resolve_jobs
        matched = _resolve_jobs(self.report, [query])
        return {
            "query": query,
            "matches": [
                {
                    "job_number": j.job_number,
                    "job_name": j.job_name,
                    "project_manager": j.project_manager,
                    "job_status": j.job_status,
                }
                for j in matched
            ],
            "count": len(matched),
        }

    def _get_prior_report(self, prior_period: Optional[str]) -> Optional[Report]:
        """Get a prior report from history. If prior_period is None, use most recent."""
        if not self.history:
            return None
        if prior_period and prior_period in self.history:
            return self.history[prior_period]
        # Get the most recent period before the current one
        current = self.report.period_ending
        periods = sorted(self.history.keys())
        prior_periods = [p for p in periods if p < current]
        if prior_periods:
            return self.history[prior_periods[-1]]
        return None
