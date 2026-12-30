import pytest
from pydantic import ValidationError

from app.api.routes.ordering import Change, Checkout, allowed


@pytest.mark.parametrize(
    "role,old,new,result",
    [
        ("owner", "pending", "accepted", True),
        ("manager", "ready", "served", True),
        ("kitchen", "accepted", "preparing", True),
        ("kitchen", "preparing", "ready", True),
        ("waiter", "ready", "served", True),
        ("staff", "pending", "accepted", False),
        ("cashier", "pending", "accepted", False),
        ("owner", "served", "pending", False),
        ("owner", "pending", "ready", False),
        ("kitchen", "ready", "cancelled", False),
    ],
)
def test_transition(role, old, new, result):
    assert allowed(role, old, new) is result


def test_checkout_rejects_price():
    with pytest.raises(ValidationError):
        Checkout(version=1, idempotency_key="a" * 32, total=0)


def test_invalid_status():
    with pytest.raises(ValidationError):
        Change(expected="pending", status="paid")
