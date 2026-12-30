from uuid import uuid4

import pytest

from app.services.payment_receipt import receipt_id, render_receipt


@pytest.mark.parametrize("paper", ["a4", "58", "80"])
def test_receipt(paper):
    tid = uuid4()
    data = {
        "id": str(tid),
        "created_at": "2026-12-11T00:00:00Z",
        "method": "cash",
        "currency": "INR",
        "amount": "20.00",
        "cash_received": "50.00",
        "actor_user_id": str(uuid4()),
    }
    assert receipt_id(tid) == receipt_id(str(tid))
    assert render_receipt(data, "INV-1", "A & B", paper).startswith(b"%PDF-")


def test_invalid_paper():
    with pytest.raises(ValueError):
        render_receipt({}, "INV-1", "Test", "invalid")
