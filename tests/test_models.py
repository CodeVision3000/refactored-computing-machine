"""Tests for data models and serialization."""
from decimal import Decimal

from sec_pm_agent.parser.models import JobFooter, JobLineItem, JobStatus, Report


def _make_line(category: str, **kwargs) -> JobLineItem:
    return JobLineItem(category=category, **kwargs)


def test_job_line_item_as_dict():
    item = _make_line(
        "LABOR",
        original_estimate=Decimal("1000000"),
        cost_to_date=Decimal("500000"),
        variance_to_estimate=Decimal("-50000"),
    )
    d = item.as_dict()
    assert d["category"] == "LABOR"
    assert d["original_estimate"] == "1000000"
    assert d["variance_to_estimate"] == "-50000"
    assert d["cost_this_period"] is None


def test_job_status_as_dict():
    job = JobStatus(
        job_number="UI24038",
        job_name="CIANBRO CROSS TOWN ENERGY STORAGE",
        project_manager="NATHAN LOTHRIDGE",
        job_status="Open",
        period_ending="03/2026",
        total_cost=_make_line(
            "Total Cost",
            current_estimate=Decimal("4888878"),
            cost_to_date=Decimal("3287808"),
            projected_at_completion=Decimal("3306889"),
            variance_to_estimate=Decimal("-1581989"),
        ),
        footer=JobFooter(
            billed_to_date=Decimal("5971779"),
            net_cash_flow=Decimal("2683971"),
        ),
    )
    d = job.as_dict()
    assert d["job_number"] == "UI24038"
    assert d["pm"] == "NATHAN LOTHRIDGE"
    assert "total_cost" in d
    assert d["footer"]["billed_to_date"] == "5971779"


def test_report_total_jobs():
    report = Report(filename="test.pdf", period_ending="03/2026", generated_date="04/06/26")
    assert report.total_jobs == 0

    report.jobs.append(JobStatus("J001", "Test Job", project_manager="PM1"))
    assert report.total_jobs == 1


def test_report_get_job():
    job = JobStatus("UI24038", "Cianbro Test")
    report = Report(filename="test.pdf", period_ending="03/2026", generated_date="", jobs=[job])
    assert report.get_job("UI24038") is job
    assert report.get_job("ui24038") is job  # case insensitive
    assert report.get_job("NOTFOUND") is None
