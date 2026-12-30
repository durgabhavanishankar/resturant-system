"""Deterministic mixed-rate arithmetic; tax policy must be supplied by trusted callers."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext

from app.services.billing_calculation import CENT, ZERO, calculate, checked


def allocate(amount: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Largest remainder allocation, stable ties by input order."""
    with localcontext() as ctx:
        ctx.prec = 40
        checked(amount)
        for weight in weights:
            checked(weight)
        total = sum(weights, ZERO)
        if not total:
            if amount:
                raise ValueError("Cannot allocate against zero weights")
            return [ZERO for _ in weights]
        cents = int(amount / CENT)
        units = [int(w / CENT) for w in weights]
        denominator = sum(units)
        parts = [divmod(cents * w, denominator) for w in units]
        result = [p[0] for p in parts]
        remaining = cents - sum(result)
        order = sorted(range(len(parts)), key=lambda i: (-parts[i][1], i))
        for i in order[:remaining]:
            result[i] += 1
        return [Decimal(n) * CENT for n in result]


def calculate_mixed(
    lines: list[tuple[Decimal, Decimal]],
    *,
    discount: Decimal = ZERO,
    discount_percent: Decimal = ZERO,
    charge: Decimal = ZERO,
    charge_rate: Decimal = ZERO,
    inclusive: bool = False,
    classification: str = "none",
    round_to_rupee: bool = False,
) -> dict:
    """Group discounted amounts by rate; charges have an explicit rate.

    All lines and charges use the same inclusive/exclusive price basis.
    Rounding is optional and applied after tax, not to the taxable base.
    """
    with localcontext() as ctx:
        ctx.prec = 40
        if not lines:
            raise ValueError("At least one line required")
        checked(discount)
        checked(discount_percent, Decimal(100))
        checked(charge)
        checked(charge_rate, Decimal(100))
        if discount and discount_percent:
            raise ValueError("Choose one discount type")
        for amount, rate in lines:
            checked(amount)
            checked(rate, Decimal(100))
        subtotal = checked(sum((a for a, _ in lines), ZERO))
        if discount_percent:
            discount = (subtotal * discount_percent / 100).quantize(
                CENT, rounding=ROUND_HALF_UP
            )
        if discount > subtotal:
            raise ValueError("Discount exceeds subtotal")
        allocations = allocate(discount, [a for a, _ in lines])
        groups: dict[Decimal, Decimal] = {}
        for (amount, rate), reduction in zip(lines, allocations, strict=True):
            groups[rate] = groups.get(rate, ZERO) + amount - reduction
        if charge:
            groups[charge_rate] = groups.get(charge_rate, ZERO) + charge
        breakdown = []
        for rate, base in sorted(groups.items()):
            row = calculate(
                base, tax_rate=rate, inclusive=inclusive, classification=classification
            )
            breakdown.append({"rate": rate, **row})
        totals = {
            k: checked(sum((r[k] for r in breakdown), ZERO))
            for k in ("taxable", "tax", "cgst", "sgst", "igst", "total")
        }
        unrounded = totals["total"]
        payable = checked(
            unrounded.quantize(Decimal(1), rounding=ROUND_HALF_UP)
            if round_to_rupee
            else unrounded
        )
        return {
            **totals,
            "subtotal": subtotal,
            "discount": discount,
            "charge": charge,
            "unrounded_total": unrounded,
            "rounding_adjustment": payable - unrounded,
            "total": payable,
            "groups": breakdown,
            "line_discounts": allocations,
        }


def financial_year(day: date) -> int:
    """Indian April-March financial year start, using caller's local date."""
    return day.year if day.month >= 4 else day.year - 1


def invoice_number(day: date, sequence: int) -> str:
    """Format only; atomic allocation and statutory validation are separate."""
    if type(sequence) is not int or not 1 <= sequence <= 999999999:
        raise ValueError("Invalid invoice sequence")
    year = financial_year(day)
    if not 2000 <= year <= 2099:
        raise ValueError("Unsupported financial year")
    return f"B{year % 100:02d}{(year + 1) % 100:02d}-{sequence:09d}"
