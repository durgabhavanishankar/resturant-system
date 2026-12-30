from decimal import Decimal


def money(value: Decimal) -> Decimal:
    if not value.is_finite() or value < 0 or value > Decimal("999999999999.99"):
        raise ValueError("Invalid amount")
    if value != value.quantize(Decimal("0.01")):
        raise ValueError("Amount must have at most two decimal places")
    return value.quantize(Decimal("0.01"))


def balance(total: Decimal, paid: Decimal) -> dict:
    total, paid = money(total), money(paid)
    if paid > total:
        raise ValueError("Overpayment")
    return {
        "total": str(total),
        "paid": str(paid),
        "outstanding": str(total - paid),
        "status": "paid" if total == paid else "partial" if paid else "unpaid",
    }
