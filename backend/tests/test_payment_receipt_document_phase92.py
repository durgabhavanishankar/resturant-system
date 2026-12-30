"""Payment receipt document acceptance."""

from io import BytesIO
from uuid import UUID, uuid4

import pytest
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm

from app.services.payment_receipt import (
    receipt_id,
    render_receipt,
)


def transaction(method="cash"):
    return {
        "id": str(uuid4()),
        "created_at": "2026-12-11T10:00:00Z",
        "method": method,
        "currency": "INR",
        "amount": "1250.00",
        "cash_received": ("1500.00" if method == "cash" else None),
        "reference": (None if method == "cash" else "REF-20261211-001"),
        "actor_user_id": str(uuid4()),
    }


def document(data, paper="a4"):
    content = render_receipt(
        data,
        "B2627-000000001",
        "Restaurant A & B <Central>",
        paper,
    )

    assert content.startswith(b"%PDF-")

    reader = PdfReader(BytesIO(content))

    extracted = " ".join(page.extract_text() or "" for page in reader.pages)

    normalized = " ".join(extracted.split())

    return reader, normalized


@pytest.mark.parametrize(
    ("paper", "width", "height"),
    [
        ("a4", A4[0], A4[1]),
        ("58", 58 * mm, 200 * mm),
        ("80", 80 * mm, 200 * mm),
    ],
)
def test_paper_dimensions(paper, width, height):
    reader, content = document(transaction(), paper)

    assert len(reader.pages) >= 1

    for page in reader.pages:
        assert float(page.mediabox.width) == pytest.approx(width, abs=0.1)
        assert float(page.mediabox.height) == pytest.approx(height, abs=0.1)

    assert "PAYMENT RECEIPT" in content


def test_stable_receipt_identity():
    tid = uuid4()

    expected = "R-" + tid.hex.upper()

    assert receipt_id(tid) == expected
    assert receipt_id(str(tid)) == expected
    assert receipt_id(UUID(str(tid))) == expected


def test_unique_receipt_identity():
    identifiers = {receipt_id(UUID(int=index)) for index in range(1, 1001)}

    assert len(identifiers) == 1000


def test_invoice_number():
    _, content = document(transaction())

    assert "Invoice: B2627-000000001" in content


def test_payment_amount():
    _, content = document(transaction())

    assert "Amount: INR 1250.00" in content


def test_cash_received():
    _, content = document(transaction())

    assert "Cash received: 1500.00" in content


def test_cash_change():
    _, content = document(transaction())

    assert "Change: 250.00" in content


def test_digital_payment_reference():
    _, content = document(transaction("upi"))

    assert "Reference: REF-20261211-001" in content
    assert "Cash received:" not in content
    assert "Change:" not in content


def test_staff_attribution():
    data = transaction()

    _, content = document(data)

    assert f"Staff ID: {data['actor_user_id']}" in content


def test_verification_disclaimer():
    _, content = document(transaction("upi"))

    assert "Staff recorded; not gateway verified" in content


def test_special_characters():
    _, content = document(transaction())

    assert "Restaurant A & B <Central>" in content


def test_unsupported_paper():
    with pytest.raises(ValueError):
        render_receipt(
            transaction(),
            "B2627-000000001",
            "Restaurant",
            "invalid",
        )


@pytest.mark.parametrize(
    "method",
    [
        "cash",
        "upi",
        "debit_card",
        "credit_card",
        "bank_transfer",
    ],
)
def test_payment_methods(method):
    data = transaction(method)

    _, content = document(data)

    assert f"Method: {method}" in content
    assert "Amount: INR 1250.00" in content

    if method == "cash":
        assert "Cash received: 1500.00" in content
        assert "Change: 250.00" in content
        assert "Reference:" not in content
    else:
        assert "Reference: REF-20261211-001" in content
        assert "Cash received:" not in content
        assert "Change:" not in content


@pytest.mark.parametrize("paper", ["a4", "58", "80"])
def test_complete_receipt_content(paper):
    data = transaction()

    _, content = document(data, paper)

    compact = "".join(content.split())

    expected = [
        "PAYMENT RECEIPT",
        "Restaurant A & B <Central>",
        "Seller name: current profile",
        receipt_id(data["id"]),
        "Invoice: B2627-000000001",
        f"Recorded: {data['created_at']}",
        "Method: cash",
        "Amount: INR 1250.00",
        f"Staff ID: {data['actor_user_id']}",
        "Cash received: 1500.00",
        "Change: 250.00",
        "Staff recorded; not gateway verified",
    ]

    for value in expected:
        assert "".join(value.split()) in compact, value
