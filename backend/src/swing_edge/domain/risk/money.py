"""Money and quantity helpers. Rupees are `Decimal`; quantity is whole shares, rounded down."""

from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation

from swing_edge.core.errors import InvalidModelError

PAISE = Decimal("0.01")

type Numeric = Decimal | float | int | str


def to_decimal(value: Numeric) -> Decimal:
    """Convert without float artefacts: 0.1 becomes Decimal('0.1'), not 0.1000000000000000055."""
    try:
        # repr() gives the shortest string that round-trips the float.
        result = Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
    except InvalidOperation as exc:
        raise InvalidModelError(f"not a number: {value!r}") from exc
    if not result.is_finite():
        raise InvalidModelError(f"not a finite number: {value!r}")
    return result


def to_rupees(value: Numeric) -> Decimal:
    """Round to paise, half up, as contract notes do."""
    return to_decimal(value).quantize(PAISE, rounding=ROUND_HALF_UP)


def floor_quantity(value: Numeric) -> int:
    """Whole shares, always rounded down so risk is never exceeded (spec: position size)."""
    amount = to_decimal(value)
    if amount < 0:
        raise InvalidModelError(f"quantity cannot be negative: {value!r}")
    return int(amount.to_integral_value(rounding=ROUND_DOWN))
