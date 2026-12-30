from decimal import Decimal as D

import pytest

from app.services.billing_calculation import calculate


@pytest.mark.parametrize(
    "inclusive,classification,rate,subtotal,total,tax",
    [
        (False, "intra", "5", "1000", "1050", "50"),
        (True, "intra", "5", "1050", "1050", "50"),
        (False, "inter", "18", "1000", "1180", "180"),
        (True, "inter", "18", "1180", "1180", "180"),
        (False, "none", "0", "1000", "1000", "0"),
        (False, "intra", "5", "0.20", "0.21", "0.01"),
    ],
)
def test_tax(inclusive, classification, rate, subtotal, total, tax):
    result = calculate(
        D(subtotal),
        inclusive=inclusive,
        classification=classification,
        tax_rate=D(rate),
    )
    assert result["total"] == D(total)
    assert result["tax"] == D(tax)
    assert result["cgst"] + result["sgst"] + result["igst"] == result["tax"]
    assert result["taxable"] + result["tax"] == result["total"]


def test_discount_and_charge():
    result = calculate(
        D("1000"),
        discount_percent=D("10"),
        charge=D("100"),
        tax_rate=D("18"),
        classification="intra",
    )
    assert result["discount"] == D("100")
    assert result["total"] == D("1180")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"discount": D("101")},
        {"discount": D("-1")},
        {"charge": D("NaN")},
        {"tax_rate": D("5")},
        {"tax_rate": D("101")},
        {"classification": "unknown"},
        {"discount": D("1"), "discount_percent": D("1")},
        {"charge": D("0.001")},
        {"charge": D("999999999999.99")},
        {"charge": 1.0},
    ],
)
def test_invalid(kwargs):
    with pytest.raises(ValueError):
        calculate(D("100"), **kwargs)
