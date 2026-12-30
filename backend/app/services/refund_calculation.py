from decimal import Decimal

from app.services.payment_calculation import money


def refundable(total: Decimal, refunded: Decimal) -> dict:
    total, refunded = money(total), money(refunded)
    if refunded > total:
        raise ValueError("Over-refund")
    return {
        "original_amount": str(total),
        "refunded": str(refunded),
        "refundable": str(total - refunded),
    }
