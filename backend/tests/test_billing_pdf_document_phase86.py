from io import BytesIO

import pytest
from pypdf import PdfReader

from app.services.billing_pdf import render_invoice


@pytest.mark.parametrize(
    "paper,width,height", [("a4", 210, 297), ("58", 58, 200), ("80", 80, 200)]
)
def test_document_dimensions_and_pagination(paper, width, height):
    items = [
        {
            "name": f"Item {i:03d} Tea & coffee",
            "quantity": 2,
            "unit_price": "10.00",
            "subtotal": "20.00",
        }
        for i in range(100)
    ]
    bill = {
        "status": "finalized",
        "invoice_number": "INV-TEST-001",
        "created_at": "2026-12-10",
        "snapshot": {
            "currency": "INR",
            "gstin": "GST-TEST",
            "items": items,
            "totals": {"subtotal": "2000.00", "total": "2000.00"},
        },
    }
    reader = PdfReader(
        BytesIO(render_invoice(bill, "Test restaurant", "Test address", paper))
    )
    assert len(reader.pages) > 1
    for page in reader.pages:
        assert float(page.mediabox.width) == pytest.approx(width * 72 / 25.4, abs=0.1)
        assert float(page.mediabox.height) == pytest.approx(height * 72 / 25.4, abs=0.1)
    text = " ".join(" ".join(page.extract_text().split()) for page in reader.pages)
    assert "INV-TEST-001" in text
    assert "GST-TEST" in text
    assert "Total: 2000.00" in text
    for i in range(100):
        assert f"Item {i:03d} Tea & coffee" in text
