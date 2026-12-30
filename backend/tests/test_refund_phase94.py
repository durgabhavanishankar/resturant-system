from decimal import Decimal

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.db.models import PaymentRefund
from app.services.refund_calculation import refundable


@pytest.mark.parametrize(
    "total,used,left",
    [("100", "0", "100.00"), ("100", "30", "70.00"), ("100", "100", "0.00")],
)
def test_refundable(total, used, left):
    assert refundable(Decimal(total), Decimal(used))["refundable"] == left


@pytest.mark.parametrize("used", ["101", "-1", "NaN", "Infinity", "0.001"])
def test_invalid_refunded(used):
    with pytest.raises(ValueError):
        refundable(Decimal("100"), Decimal(used))


def test_refund_schema():
    ddl = str(
        CreateTable(PaymentRefund.__table__).compile(dialect=postgresql.dialect())
    )
    assert "fk94_refund_payment" in ddl
    assert "uq94_refund_key" in ddl
    assert "ck94_refund_amount" in ddl
