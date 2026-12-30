"""Render persisted financial amounts; no tax recomputation."""

from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def render_invoice(bill, name, address, paper="a4"):
    if bill["status"] != "finalized" or not bill["invoice_number"]:
        raise ValueError("Finalized invoice required")
    if paper not in {"a4", "58", "80"}:
        raise ValueError("Unsupported paper")
    output = BytesIO()
    size = A4 if paper == "a4" else (int(paper) * mm, 200 * mm)
    margin = 12 * mm if paper == "a4" else 3 * mm
    doc = SimpleDocTemplate(
        output,
        pagesize=size,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
    )
    styles = getSampleStyleSheet()
    style = styles["BodyText"]
    style.fontSize = 10 if paper == "a4" else 8
    style.leading = style.fontSize + 3
    story = []

    def line(value, bold=False):
        text = escape(str(value))
        story.append(Paragraph(f"<b>{text}</b>" if bold else text, style))

    snap = bill["snapshot"]
    line(name, True)
    line(address)
    line("Seller name/address: current profile")
    line(f"Invoice {bill['invoice_number']}", True)
    line(f"Bill created: {bill['created_at']}")
    line(f"GSTIN: {snap.get('gstin') or 'Not supplied'}")
    line(f"Currency: {snap['currency']}")
    story.append(Spacer(1, 4 * mm))
    for item in snap["items"]:
        line(item["name"], True)
        line(f"Qty {item['quantity']} x {item['unit_price']} = {item['subtotal']}")
        if "tax_rate" in item:
            line(f"Tax rate {item['tax_rate']}%; discount {item.get('discount', '0')}")
    totals = snap["totals"]
    for group in totals.get("groups", []):
        line(f"Rate {group['rate']}% | taxable {group['taxable']} | tax {group['tax']}")
        line(f"CGST {group['cgst']} / SGST {group['sgst']} / IGST {group['igst']}")
    for key in (
        "subtotal",
        "discount",
        "charge",
        "taxable",
        "cgst",
        "sgst",
        "igst",
        "tax",
        "rounding_adjustment",
        "total",
    ):
        if key in totals:
            line(f"{key.replace('_', ' ').title()}: {totals[key]}", key == "total")
    line("Payment status not recorded in this module.")
    doc.build(story)
    return output.getvalue()
