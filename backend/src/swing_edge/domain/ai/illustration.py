"""Example share counts for the simulated AI lanes. Pure.

The AI scorecards keep no cash, so they have no real share counts. This shows what a weight
would mean in shares if the money were `EXAMPLE_CAPITAL`. It is for reading only: the
scorecard returns do not use it.
"""

from decimal import ROUND_DOWN, Decimal

EXAMPLE_CAPITAL = Decimal("100000")  # same Rs 1 lakh as the paper accounts


def example_position(
    weight: float, price: float, capital: Decimal = EXAMPLE_CAPITAL
) -> tuple[int, Decimal]:
    """(shares, rupees paid) for `weight` of `capital` at `price`. Shares round down."""
    cost = Decimal(str(price))
    if cost <= 0 or weight <= 0:
        return 0, Decimal(0)
    shares = int((capital * Decimal(str(weight)) / cost).to_integral_value(rounding=ROUND_DOWN))
    return shares, (cost * shares).quantize(Decimal("0.01"))


def example_pnl(
    weight: float, buy: float, sell: float, capital: Decimal = EXAMPLE_CAPITAL
) -> Decimal:
    """Rupee gain or loss of the example shares from `buy` to `sell`, before costs."""
    shares, _ = example_position(weight, buy, capital)
    move = Decimal(str(sell)) - Decimal(str(buy))
    return (move * shares).quantize(Decimal("0.01"))
