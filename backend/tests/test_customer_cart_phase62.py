from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas.customer_cart import Quantity, Selection, Version
from app.services.customer_cart import check_version, digest, money


@pytest.mark.parametrize("quantity", [0, -1, 101, True, "2"])
def test_invalid_quantity(quantity):
    with pytest.raises(ValidationError):
        Quantity(version=1, quantity=quantity)


def test_duplicate_options():
    oid = uuid4()
    with pytest.raises(ValidationError):
        Selection(version=1, menu_item_id=uuid4(), quantity=1, option_ids=[oid, oid])


def test_client_price_rejected():
    with pytest.raises(ValidationError):
        Selection(version=1, menu_item_id=uuid4(), quantity=1, price="0.01")


def test_version_conflict():
    with pytest.raises(HTTPException) as exc:
        check_version(SimpleNamespace(version=2), 1)
    assert exc.value.status_code == 409


def test_version_valid():
    check_version(SimpleNamespace(version=2), Version(version=2).version)


def test_money():
    assert money(Decimal("100.10"), Decimal("10.20"), 3)["subtotal"] == Decimal(
        "330.90"
    )


@pytest.mark.parametrize(
    "base,extras,qty",
    [("1", "-1", 1), ("-1", "1", 1), ("999999999999", "1", 1), ("1", "1", 0)],
)
def test_money_limits(base, extras, qty):
    with pytest.raises(HTTPException):
        money(Decimal(base), Decimal(extras), qty)


def test_hash():
    assert len(digest("abc")) == 64
    assert digest("abc") != digest("abd")
