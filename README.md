# SEC PM Job Status Report Toolkit

This repository provides tooling to parse SEC PM Job Status Report PDFs and analyze project performance, risk, labor, and forecasting.

## What’s Included

- PDF parser for monthly reports
- Structured JSON output for current and historical periods
- CLI analysis scripts for common project manager questions

## Requirements

- Python 3.11+

## Installation

```bash
pip install -e .
```

For development dependencies:

```bash
pip install -e ".[dev]"
```

## Parse a Report

```bash
python parse_pdf.py "path/to/report.pdf"
```

This writes:

- `data/current_report.json` (latest parsed report)
- `data/history/<MM-YYYY>.json` (archived historical snapshot)

## Analysis Scripts

Run scripts against `data/current_report.json`:

- `python scripts/list_jobs.py` — list jobs with key metrics
- `python scripts/list_jobs.py --pm "Nathan Lothridge"` — filter by PM
- `python scripts/at_risk_jobs.py` — jobs at risk (default 5%)
- `python scripts/at_risk_jobs.py 10` — jobs over 10% unfavorable
- `python scripts/forecast.py UI24038` — forecast for one job
- `python scripts/forecast.py` — forecast for all open jobs
- `python scripts/labor.py UI24038` — labor productivity for one job
- `python scripts/labor.py` — labor analysis for all jobs
- `python scripts/portfolio.py` — portfolio summary by PM
- `python scripts/compare_periods.py UI24038` — month-over-month comparison
- `python scripts/search_jobs.py cianbro` — search jobs by name or PM

## Variance Sign Convention

- `variance_to_estimate < 0` = favorable (under budget)
- `variance_to_estimate > 0` = unfavorable (over budget)
- `variance_to_prior_proj > 0` = worsening vs prior forecast
- `variance_to_prior_proj < 0` = improving vs prior forecast

## Running Tests

```bash
pytest
```
