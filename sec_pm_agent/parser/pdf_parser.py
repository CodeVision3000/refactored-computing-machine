"""
PDF parsing for SEC PM Job Status Reports (SECJCJSR_S1S.rpt format).

Strategy:
  Pass 1 — Scan all pages with cheap text extraction to find job boundaries.
  Pass 2 — For each job's page range, extract tables and parse line items.

The report has a consistent structure:
  - Header block:  Job/Contract info (job number, name, PM, status)
  - Column header: "Original Estimate | Approved Change | ..."
  - Data rows:     One row per cost/hour category
  - Footer block:  Start month, completion dates, cash flow summary
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Optional

import pdfplumber

from .models import JobFooter, JobLineItem, JobStatus, Report
from .normalizer import (
    clean_text,
    is_blank,
    normalize_footer_key,
    normalize_row_label,
    parse_date_str,
    parse_number,
)

# ---------------------------------------------------------------------------
# pdfplumber table extraction settings tuned for SEC report layout
# ---------------------------------------------------------------------------
_TABLE_SETTINGS = {
    "vertical_strategy": "lines",
    "horizontal_strategy": "lines",
    "snap_tolerance": 5,
    "join_tolerance": 5,
    "edge_min_length": 10,
    "min_words_vertical": 1,
    "min_words_horizontal": 1,
    "intersection_tolerance": 5,
    "text_tolerance": 3,
}

# Column header text patterns used to identify the data columns row
_COLUMN_HEADER_MARKERS = {
    "original estimate", "approved change", "current estimate",
    "cost to date", "projected at completion",
}

# Ordered list of numeric column indices in the data table
# (after the row-label stub column at index 0)
_NUM_COLS = 13  # original_estimate through variance_to_estimate

# Regex patterns for job header detection
_JOB_HEADER_RE = re.compile(r"Job\s*:\s*(\S+)", re.IGNORECASE)
_PM_RE = re.compile(r"Project\s+Manager\s*:\s*(.+?)(?:Job\s+Status|$)", re.IGNORECASE)
_JOB_STATUS_RE = re.compile(r"Job\s+Status\s*:\s*(\S+)", re.IGNORECASE)
_CONTRACT_RE = re.compile(r"Contract\s*:\s*(\S+)", re.IGNORECASE)
_PERIOD_RE = re.compile(r"Period\s+Ending\s*[:\s]+(\d{2}/\d{4})", re.IGNORECASE)
_DATE_GEN_RE = re.compile(r"(\d{2}/\d{2}/\d{2,4})\s+\d{2}:\d{2}:\d{2}", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def parse_report(
    pdf_path: str | Path,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> Report:
    """
    Parse a SEC PM Job Status Report PDF and return a Report object.

    Args:
        pdf_path: Path to the PDF file.
        progress_callback: Optional fn(current_page, total_pages, label) for UI progress.

    Returns:
        Report with all parsed jobs. Unparseable rows are recorded in parse_warnings.
    """
    pdf_path = Path(pdf_path)
    warnings: list[str] = []

    with pdfplumber.open(pdf_path) as pdf:
        total_pages = len(pdf.pages)

        # --- Pass 1: find job boundaries ---
        if progress_callback:
            progress_callback(0, total_pages, "Scanning job boundaries...")
        boundaries = _find_job_boundaries(pdf, total_pages, progress_callback)

        if not boundaries:
            warnings.append("No job sections found. Parser may need tuning for this PDF version.")

        # Extract period_ending and generated_date from the first page
        first_text = pdf.pages[0].extract_text() or "" if pdf.pages else ""
        period_ending = _extract_period(first_text)
        generated_date = _extract_generated_date(first_text)

        # --- Pass 2: parse each job ---
        jobs: list[JobStatus] = []
        for idx, boundary in enumerate(boundaries):
            if progress_callback:
                progress_callback(
                    boundary["start_page"] + 1,
                    total_pages,
                    f"Parsing {boundary['job_number']} — {boundary['job_name'][:40]}",
                )
            job, job_warnings = _parse_job(pdf, boundary, period_ending)
            jobs.append(job)
            warnings.extend(job_warnings)

    return Report(
        filename=pdf_path.name,
        period_ending=period_ending,
        generated_date=generated_date,
        jobs=jobs,
        parse_warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Pass 1: Boundary detection
# ---------------------------------------------------------------------------

def _find_job_boundaries(
    pdf: pdfplumber.PDF,
    total_pages: int,
    progress_callback: Optional[Callable],
) -> list[dict]:
    """
    Scan pages cheaply (text-only) to identify where each job section starts.
    Returns list of dicts: {job_number, job_name, pm, start_page, end_page}.
    """
    boundaries: list[dict] = []
    current: Optional[dict] = None

    for page_num, page in enumerate(pdf.pages):
        if progress_callback and page_num % 10 == 0:
            progress_callback(page_num + 1, total_pages, "Scanning...")

        text = page.extract_text() or ""
        header = _detect_job_header(text, page_num)
        if header:
            if current:
                current["end_page"] = page_num - 1
                boundaries.append(current)
            current = header

    if current:
        current["end_page"] = total_pages - 1
        boundaries.append(current)

    return boundaries


def _detect_job_header(text: str, page_num: int) -> Optional[dict]:
    """
    Return a job boundary dict if this page starts a new job section.
    A job header page has both "Job:" and "Project Manager:" near the top.
    """
    # Only consider the first ~800 chars to avoid false positives deep in the page
    top = text[:800]

    job_match = _JOB_HEADER_RE.search(top)
    pm_match = _PM_RE.search(top)

    if not job_match:
        return None

    job_number = job_match.group(1).strip().rstrip("-")
    # Job name is typically on the same or next line after the job number
    job_name = _extract_job_name(top, job_match.end())
    pm = clean_text(pm_match.group(1)) if pm_match else ""

    return {
        "job_number": job_number,
        "job_name": job_name,
        "pm": pm,
        "start_page": page_num,
        "end_page": page_num,  # updated in the loop
    }


def _extract_job_name(text: str, after_pos: int) -> str:
    """Extract the job name that follows the job number on the same or next line."""
    snippet = text[after_pos:after_pos + 200]
    # The name often follows on the same line after a space/dash, or next line
    lines = snippet.split("\n")
    for line in lines:
        line = clean_text(line)
        if line and not line.startswith("Contract") and not line.startswith("Project"):
            return line[:80]
    return ""


# ---------------------------------------------------------------------------
# Pass 2: Job section parsing
# ---------------------------------------------------------------------------

def _parse_job(
    pdf: pdfplumber.PDF,
    boundary: dict,
    period_ending: str,
) -> tuple[JobStatus, list[str]]:
    """
    Extract and parse all data for one job from its page range.
    Returns (JobStatus, list_of_warnings).
    """
    warnings: list[str] = []
    start_page = boundary["start_page"]
    end_page = boundary["end_page"]

    # Collect header text (first page only)
    header_text = pdf.pages[start_page].extract_text() or ""

    # Parse header metadata
    job_number = boundary["job_number"]
    job_name = boundary["job_name"]
    pm = boundary["pm"]
    job_status_match = _JOB_STATUS_RE.search(header_text)
    job_status = clean_text(job_status_match.group(1)) if job_status_match else "Open"
    contract_match = _CONTRACT_RE.search(header_text[:400])
    contract_number = clean_text(contract_match.group(1).rstrip("-")) if contract_match else ""

    job = JobStatus(
        job_number=job_number,
        job_name=job_name,
        project_manager=pm,
        job_status=job_status,
        contract_number=contract_number,
        period_ending=period_ending,
    )

    # Collect all table rows from all pages for this job
    all_rows: list[list] = []
    footer_text_blocks: list[str] = []

    for page_num in range(start_page, end_page + 1):
        page = pdf.pages[page_num]
        text = page.extract_text() or ""

        # Collect footer text from any page containing "Billed to Date"
        if "billed to date" in text.lower() or "start month" in text.lower():
            footer_text_blocks.append(text)

        tables = page.extract_tables(_TABLE_SETTINGS)
        if not tables:
            # Fallback: try text-based extraction for this page
            fallback = _fallback_text_rows(text)
            all_rows.extend(fallback)
            continue

        for table in tables:
            # Skip the column-header row(s)
            filtered = _filter_header_rows(table)
            all_rows.extend(filtered)

    # Parse rows into line items
    _populate_line_items(job, all_rows, warnings, job_number)

    # Parse footer
    if footer_text_blocks:
        footer = _parse_footer("\n".join(footer_text_blocks))
        job.footer = footer

    return job, warnings


def _filter_header_rows(table: list[list]) -> list[list]:
    """Remove column-header rows from a table (they repeat on each page)."""
    result = []
    for row in table:
        if row is None:
            continue
        # Check if this row looks like the column header
        row_text = " ".join(clean_text(c) for c in row if c).lower()
        if any(marker in row_text for marker in _COLUMN_HEADER_MARKERS):
            continue
        result.append(row)
    return result


def _populate_line_items(
    job: JobStatus,
    rows: list[list],
    warnings: list[str],
    job_number: str,
) -> None:
    """
    Map table rows to JobStatus fields by matching the row label.
    """
    for row in rows:
        if not row:
            continue

        # First non-blank cell is the row label
        label_cell = next((c for c in row if c and clean_text(c)), None)
        if not label_cell:
            continue

        label_text = clean_text(label_cell)
        field_name = normalize_row_label(label_text)

        if field_name is None:
            # Not a recognized row — skip silently (avoids spam for totals/spacers)
            continue

        # Parse numeric columns
        # The table row may have 1 (label only) to 14+ cells.
        # Skip index 0 (the label), parse the rest as numbers.
        num_cells = [c for c in row[1:] if c != label_cell or row.index(c) > 0]
        # Simpler: just take all cells, find the label position, take the rest
        try:
            label_idx = next(i for i, c in enumerate(row) if c and clean_text(c) == label_text)
        except StopIteration:
            label_idx = 0

        numeric_cells = row[label_idx + 1:]
        nums = [parse_number(c) for c in numeric_cells]

        # Pad to expected column count
        while len(nums) < _NUM_COLS:
            nums.append(None)

        line_item = JobLineItem(
            category=label_text,
            original_estimate=nums[0] if len(nums) > 0 else None,
            approved_change=nums[1] if len(nums) > 1 else None,
            appr_co_not_intrfcd=nums[2] if len(nums) > 2 else None,
            pending_change=nums[3] if len(nums) > 3 else None,
            current_estimate=nums[4] if len(nums) > 4 else None,
            cost_this_period=nums[5] if len(nums) > 5 else None,
            cost_to_date=nums[6] if len(nums) > 6 else None,
            remaining_committed=nums[7] if len(nums) > 7 else None,
            projected_to_complete=nums[8] if len(nums) > 8 else None,
            # cols 9,10 are Job Contract Type and Bonded (text/bool) — skip
            projected_at_completion=nums[10] if len(nums) > 10 else None,
            variance_to_prior_proj=nums[11] if len(nums) > 11 else None,
            variance_to_estimate=nums[12] if len(nums) > 12 else None,
        )

        _assign_line_item(job, field_name, line_item)


def _assign_line_item(job: JobStatus, field_name: str, item: JobLineItem) -> None:
    """Set the appropriate field on the JobStatus for a parsed line item."""
    field_map = {
        "labor_hours": "labor_hours",
        "labor_premium_hours": "labor_premium_hours",
        "total_labor_hours": "total_labor_hours",
        "labor_cost": "labor_cost",
        "labor_premium_cost": "labor_premium_cost",
        "total_labor": "total_labor",
        "avg_labor_rate": "avg_labor_rate",
        "materials": "materials",
        "major_equipment": "major_equipment",
        "subcontractors": "subcontractors",
        "sec_rentals": "sec_rentals",
        "third_party_rentals": "third_party_rentals",
        "general_expenses": "general_expenses",
        "contingency": "contingency",
        "management_reserve": "management_reserve",
        "total_material_services": "total_material_services",
        "total_cost": "total_cost",
        "margin": "margin",
        "total_contract": "total_contract",
    }
    attr = field_map.get(field_name)
    if attr:
        setattr(job, attr, item)


# ---------------------------------------------------------------------------
# Footer parsing
# ---------------------------------------------------------------------------

_FOOTER_PAIRS_RE = re.compile(
    r"(Start Month|Projected Completion Date|Billed to Date|Cash Receipts to Date"
    r"|Cash Expended to Date|Net Cash Flow|Last Projection Date"
    r"|Last Units Completed|Last Labor Posted|Current Open A/P)"
    r"\s*[:\s]+([^\n]+)",
    re.IGNORECASE,
)


def _parse_footer(text: str) -> JobFooter:
    """Extract footer key-value pairs from page text."""
    footer = JobFooter()
    for match in _FOOTER_PAIRS_RE.finditer(text):
        raw_key = match.group(1).strip()
        raw_val = match.group(2).strip()
        field_name, is_numeric = normalize_footer_key(raw_key)
        if field_name is None:
            continue
        if is_numeric:
            setattr(footer, field_name, parse_number(raw_val))
        else:
            setattr(footer, field_name, parse_date_str(raw_val) or raw_val)
    return footer


# ---------------------------------------------------------------------------
# Fallback: text-based row extraction (when pdfplumber finds no tables)
# ---------------------------------------------------------------------------

def _fallback_text_rows(text: str) -> list[list]:
    """
    Very basic fallback: split text into lines and treat each line as a row
    with the first token as the label and remaining tokens as potential values.
    This is a best-effort recovery for pages where table line detection fails.
    """
    rows = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        rows.append(parts)
    return rows


# ---------------------------------------------------------------------------
# Report-level metadata extraction
# ---------------------------------------------------------------------------

def _extract_period(text: str) -> str:
    match = _PERIOD_RE.search(text)
    return match.group(1) if match else ""


def _extract_generated_date(text: str) -> str:
    match = _DATE_GEN_RE.search(text)
    return match.group(1) if match else ""
