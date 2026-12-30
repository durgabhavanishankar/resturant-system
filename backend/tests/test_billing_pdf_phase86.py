import pytest

from app.services.billing_pdf import render_invoice


@pytest.mark.parametrize("paper", ["a4", "58", "80"])
def test_invoice_pdf(paper):
    bill = {
        "status": "finalized",
        "invoice_number": "B2627-000000001",
        "created_at": "2026-12-10",
        "snapshot": {
            "currency": "INR",
            "gstin": None,
            "items": [
                {
                    "name": "Tea & coffee",
                    "quantity": 2,
                    "unit_price": "10.00",
                    "subtotal": "20.00",
                }
            ],
            "totals": {"total": "20.00"},
        },
    }
    result = render_invoice(bill, "Test restaurant", "Test address", paper)
    assert result.startswith(b"%PDF-")
    assert result.rstrip().endswith(b"%%EOF")


def test_draft_rejected():
    with pytest.raises(ValueError):
        render_invoice({"status": "draft"}, "Test", "")
