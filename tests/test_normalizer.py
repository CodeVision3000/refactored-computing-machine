"""Tests for the text normalizer."""
from decimal import Decimal

import pytest

from sec_pm_agent.parser.normalizer import (
    normalize_row_label,
    parse_number,
)


def test_parse_positive_integer():
    assert parse_number("1,234,567") == Decimal("1234567")


def test_parse_positive_float():
    assert parse_number("76.63") == Decimal("76.63")


def test_parse_parenthetical_negative():
    assert parse_number("(360,906)") == Decimal("-360906")


def test_parse_blank_dash():
    assert parse_number("-") is None


def test_parse_empty_string():
    assert parse_number("") is None


def test_parse_none():
    assert parse_number(None) is None


def test_parse_percentage():
    assert parse_number("13.57%") == Decimal("13.57")


def test_parse_zero():
    assert parse_number("0") == Decimal("0")


def test_normalize_labor_hours():
    assert normalize_row_label("LABOR Hours") == "labor_hours"


def test_normalize_case_insensitive():
    assert normalize_row_label("labor hours") == "labor_hours"


def test_normalize_materials():
    assert normalize_row_label("MATERIALS") == "materials"


def test_normalize_total_cost_with_job_number():
    assert normalize_row_label("Job UI24038- Total Cost") == "total_cost"


def test_normalize_unrecognized():
    assert normalize_row_label("Some Random Header") is None


def test_normalize_margin():
    assert normalize_row_label("Margin") == "margin"
