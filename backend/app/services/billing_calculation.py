"""Pure billing arithmetic; no database or tax applicability decisions."""

from decimal import ROUND_HALF_UP, Decimal, localcontext

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
MAX = Decimal("999999999999.99")


def checked(value: Decimal, maximum: Decimal = MAX) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError("Finite Decimal required")
    if value < ZERO or value > maximum or value != value.quantize(CENT):
        raise ValueError("Amount or rate outside supported range or precision")
    return value


def calculate(
    subtotal: Decimal,
    *,
    discount: Decimal = ZERO,
    discount_percent: Decimal = ZERO,
    charge: Decimal = ZERO,
    tax_rate: Decimal = ZERO,
    inclusive: bool = False,
    classification: str = "none",
) -> dict[str, Decimal]:
    """One uniform tax rate; charges share the price basis and tax treatment."""
    with localcontext() as ctx:
        ctx.prec = 40
        subtotal, discount, charge = map(checked, (subtotal, discount, charge))
        tax_rate = checked(tax_rate, Decimal(100))
        discount_percent = checked(discount_percent, Decimal(100))
        if classification not in {"none", "intra", "inter"}:
            raise ValueError("Invalid tax classification")
        if classification == "none" and tax_rate:
            raise ValueError("Tax classification required")
        if discount and discount_percent:
            raise ValueError("Choose one discount type")
        if discount_percent:
            discount = (subtotal * discount_percent / 100).quantize(
                CENT, rounding=ROUND_HALF_UP
            )
        if discount > subtotal:
            raise ValueError("Discount exceeds subtotal")
        base = checked(subtotal - discount + charge)
        if inclusive:
            taxable = (base / (1 + tax_rate / 100)).quantize(
                CENT, rounding=ROUND_HALF_UP
            )
            tax = base - taxable
        else:
            taxable = base
            tax = (base * tax_rate / 100).quantize(CENT, rounding=ROUND_HALF_UP)
        cgst = (
            (tax / 2).quantize(CENT, rounding=ROUND_HALF_UP)
            if classification == "intra"
            else ZERO
        )
        sgst = tax - cgst if classification == "intra" else ZERO
        igst = tax if classification == "inter" else ZERO
        return dict(
            subtotal=subtotal,
            discount=discount,
            charge=charge,
            taxable=taxable,
            tax=tax,
            cgst=cgst,
            sgst=sgst,
            igst=igst,
            total=checked(taxable + tax),
        )
