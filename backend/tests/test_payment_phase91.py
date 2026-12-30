from decimal import Decimal

import pytest

from app.services.payment_calculation import balance, money


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-1", "0.001", "1000000000000"])
def test_invalid_money(value):
    with pytest.raises(ValueError):
        money(Decimal(value))


@pytest.mark.parametrize(
    "paid,status", [("0", "unpaid"), ("5", "partial"), ("10", "paid")]
)
def test_balance(paid, status):
    result = balance(Decimal("10"), Decimal(paid))
    assert result["status"] == status
    assert Decimal(result["outstanding"]) == Decimal("10") - Decimal(paid)


def test_overpayment():
    with pytest.raises(ValueError):
        balance(Decimal("10"), Decimal("11"))
