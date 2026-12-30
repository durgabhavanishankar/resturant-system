from datetime import date
from decimal import Decimal as D

import pytest

from app.services.billing_advanced import allocate, calculate_mixed, invoice_number


def test_mixed():
    result = calculate_mixed(
        [(D("100"), D("5")), (D("100"), D("18"))], classification="intra"
    )
    assert result["total"] == D("223")
    assert result["cgst"] == result["sgst"] == D("11.50")


def test_inclusive():
    result = calculate_mixed(
        [(D("105"), D("5")), (D("118"), D("18"))],
        classification="inter",
        inclusive=True,
    )
    assert result["taxable"] == D("200")
    assert result["igst"] == D("23")


def test_allocation():
    assert allocate(D("0.02"), [D("1")] * 3) == [D("0.01"), D("0.01"), D("0")]


def test_discount_charge():
    result = calculate_mixed(
        [(D("100"), D("5")), (D("100"), D("18"))],
        discount_percent=D("10"),
        charge=D("10"),
        charge_rate=D("18"),
        classification="inter",
    )
    assert result["discount"] == D("20")
    assert result["total"] == D("212.50")


@pytest.mark.parametrize("amount,expected", [("10.49", "10"), ("10.50", "11")])
def test_rounding(amount, expected):
    result = calculate_mixed([(D(amount), D("0"))], round_to_rupee=True)
    assert result["total"] == D(expected)
    assert result["unrounded_total"] + result["rounding_adjustment"] == result["total"]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"discount": D("101")},
        {"discount": D("1"), "discount_percent": D("1")},
        {"charge_rate": D("101")},
        {"discount": D("NaN")},
    ],
)
def test_invalid(kwargs):
    with pytest.raises(ValueError):
        calculate_mixed([(D("100"), D("0"))], **kwargs)


def test_year_boundary():
    assert invoice_number(date(2027, 3, 31), 1) == "B2627-000000001"
    assert invoice_number(date(2027, 4, 1), 1) == "B2728-000000001"
