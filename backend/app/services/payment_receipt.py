"""Receipt identity derives from immutable ledger UUID."""

from decimal import Decimal
from io import BytesIO
from uuid import UUID
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate


def receipt_id(value):
    return "R-" + UUID(str(value)).hex.upper()


def render_receipt(transaction, invoice, name, paper="a4"):
    if paper not in {"a4", "58", "80"}:
        raise ValueError("Unsupported paper")
    output = BytesIO()
    size = A4 if paper == "a4" else (int(paper) * mm, 200 * mm)
    margin = (12 if paper == "a4" else 3) * mm
    doc = SimpleDocTemplate(
        output,
        pagesize=size,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
    )
    style = getSampleStyleSheet()["BodyText"]
    style.fontSize = 10 if paper == "a4" else 8
    style.leading = style.fontSize + 3
    lines = [
        "PAYMENT RECEIPT",
        name,
        "Seller name: current profile",
        receipt_id(transaction["id"]),
        f"Invoice: {invoice}",
        f"Recorded: {transaction['created_at']}",
        f"Method: {transaction['method']}",
        f"Amount: {transaction['currency']} {transaction['amount']}",
        f"Staff ID: {transaction['actor_user_id']}",
        "Staff recorded; not gateway verified",
    ]
    if transaction.get("reference"):
        lines.append(f"Reference: {transaction['reference']}")
    if transaction.get("cash_received") is not None:
        lines.extend(
            [
                f"Cash received: {transaction['cash_received']}",
                f"Change: {Decimal(str(transaction['cash_received'])) - Decimal(str(transaction['amount'])):.2f}",
            ]
        )
    doc.build([Paragraph(escape(str(line)), style) for line in lines])
    return output.getvalue()
