"""
Build the Claude system prompt with prompt caching.

The system prompt has two parts:
  1. Static instructions — small, not cached
  2. Report data — large JSON summary, marked with cache_control: ephemeral

This means the first call in a session pays the full input token cost for the
data block, and all subsequent turns in the same session hit the cache (~97%
cost reduction on that block).

The cache_control block must be the LAST block in the system list for the
cache to be anchored correctly.
"""
from __future__ import annotations

import json
from decimal import Decimal

from ..parser.models import Report
from ..storage.store import list_periods


_INSTRUCTIONS = """You are an expert construction project management analyst for Sargent Electric Company, LLC (SEC).

You have been given the full SEC PM Job Status Report in the <report_data> XML block below.

## Your Role
- Answer questions about job financial status, variances, and forecasts
- Identify problems before they become crises — be proactive about flagging risk
- Give concise, actionable answers that a busy PM can act on immediately
- Always cite specific job numbers and dollar amounts
- Use the available tools to perform calculations — do not calculate from raw numbers in your head

## Report Data Conventions
- All monetary values are in USD
- Negative variance_to_estimate = FAVORABLE (under budget)  ✓
- Positive variance_to_estimate = UNFAVORABLE (over budget)  ✗
- "Cost This Period" = spend in the most recent reporting period
- "Projected at Completion" = the PM's own estimate of final job cost
- "Remaining Committed" = purchase orders/subcontracts not yet invoiced

## How to Interpret Common Requests
- "My jobs" → look up by project_manager field
- "At risk" / "problem jobs" → use get_at_risk_jobs tool
- "How is [job] tracking?" → use forecast_cost_to_complete + labor_productivity_analysis
- "Compare to last month" → use compare_periods (requires history data)
- "Portfolio / overall" → use portfolio_summary

## Formatting Guidelines
- Lead with the bottom line, then detail
- Use bullet points for lists of jobs
- Include % over/under budget for each job mentioned
- Format dollar amounts with commas (e.g., $1,234,567)
- Highlight FAVORABLE variances in positive language and UNFAVORABLE ones with urgency
"""


class _StrEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return str(obj)
        return super().default(obj)


def build_system_prompt(report: Report, history: dict[str, Report]) -> list[dict]:
    """
    Return the system prompt as a list of content blocks for the Anthropic API.

    The second block carries cache_control so that the large report data
    is cached across conversation turns.
    """
    # Build a compact JSON summary of the report
    report_json = json.dumps(
        report.as_summary_dict(),
        cls=_StrEncoder,
        separators=(",", ":"),  # compact — fewer tokens
    )

    # Build a brief history note if prior periods exist
    prior_periods = list_periods()
    if prior_periods:
        history_note = (
            f"\n\nLoaded history periods: {', '.join(prior_periods)}. "
            "Use the compare_periods tool to show month-over-month changes."
        )
    else:
        history_note = (
            "\n\nNo prior period history loaded. "
            "Run the agent with additional PDF files to enable trend comparisons."
        )

    report_block_text = (
        f"<report_data>\n{report_json}\n</report_data>"
        f"{history_note}"
    )

    return [
        {
            "type": "text",
            "text": _INSTRUCTIONS,
        },
        {
            "type": "text",
            "text": report_block_text,
            "cache_control": {"type": "ephemeral"},  # Cache this large block
        },
    ]
