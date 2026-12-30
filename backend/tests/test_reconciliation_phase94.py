from datetime import date
from decimal import Decimal

import pytest

from app.services.reconciliation import bounds, csv_report, financial, safe_cell


def test_bounds():
    start, end = bounds(date(2026, 12, 1), date(2026, 12, 1), "Asia/Kolkata")
    assert (end - start).total_seconds() == 86400
    assert start.utcoffset().total_seconds() == 19800


def test_invalid_bounds():
    with pytest.raises(ValueError):
        bounds(date(2026, 12, 2), date(2026, 12, 1), "UTC")


@pytest.mark.parametrize("value", ["=1", "+1", "-1", "@a", "  =1", "\tfoo"])
def test_formula(value):
    assert safe_cell(value) == "'" + value


def test_decimal():
    assert financial({"gross": Decimal("1.20")}) == {"gross": "1.20"}


def test_csv():
    assert (
        csv_report([{"a": "=1", "b": Decimal("-2.00")}], ["a", "b"])
        == "a,b\r\n'=1,-2.00\r\n"
    )


def test_dst():
    start, end = bounds(date(2026, 3, 8), date(2026, 3, 8), "America/New_York")
    assert end.timestamp() - start.timestamp() == 23 * 3600
