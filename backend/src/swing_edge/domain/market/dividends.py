"""Rupee dividend per share from an NSE ex-date description. Pure."""

import re
from decimal import Decimal

# "Dividend - Rs 5/-", "Special Dividend - Re 0.60": the amount right after "dividend".
_AMOUNT = re.compile(r"dividend[\s\-:]*(?:of\s+)?(?:rs|re)\.?[\s\-]*(\d+(?:\.\d+)?)", re.IGNORECASE)


def dividend_rupees(description: str) -> Decimal:
    """Sum of all dividend amounts in the text; 0 if none is stated in rupees."""
    return sum((Decimal(a) for a in _AMOUNT.findall(description)), Decimal(0))
