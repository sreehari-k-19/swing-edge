"""Round-trip trading costs for NSE delivery trades (spec: costs modelled, cost filter).

Statutory rates change; they live in one dated `CostModel` so a change is one edit.
Slippage is modelled as a cost: 0.1% of value on each side (spec).
"""

from dataclasses import dataclass
from decimal import Decimal

from swing_edge.domain.risk.money import to_rupees


@dataclass(frozen=True, slots=True)
class CostModel:
    """NSE equity delivery charges. Rates as of 2024-10 (verify yearly)."""

    brokerage_per_order: Decimal = Decimal(0)  # spec: zero-brokerage delivery broker
    stt_rate: Decimal = Decimal("0.001")  # 0.1% on buy and on sell (delivery)
    exchange_rate: Decimal = Decimal("0.0000297")  # NSE transaction charge, both sides
    sebi_rate: Decimal = Decimal("0.000001")  # Rs 10 per crore, both sides
    stamp_duty_rate: Decimal = Decimal("0.00015")  # 0.015% on buy only
    gst_rate: Decimal = Decimal("0.18")  # on brokerage + exchange + SEBI (+ DP charge)
    dp_charge_per_sell: Decimal = Decimal("13.5")  # depository charge per sell, before GST
    slippage_rate: Decimal = Decimal("0.001")  # spec: 0.1% each side


@dataclass(frozen=True, slots=True)
class CostBreakdown:
    brokerage: Decimal
    stt: Decimal
    exchange: Decimal
    sebi: Decimal
    stamp_duty: Decimal
    dp_charge: Decimal
    gst: Decimal
    slippage: Decimal

    @property
    def charges(self) -> Decimal:
        """Real money paid to broker, exchange and government: everything except slippage.

        The spec's cost filter (0.3% of value, 15% of risk) uses this. Slippage alone is
        0.2% of value per round trip, so including it would reject every trade.
        """
        return to_rupees(self.total - self.slippage)

    @property
    def total(self) -> Decimal:
        return to_rupees(
            self.brokerage
            + self.stt
            + self.exchange
            + self.sebi
            + self.stamp_duty
            + self.dp_charge
            + self.gst
            + self.slippage
        )


def round_trip_costs(
    buy_price: Decimal, sell_price: Decimal, quantity: int, model: CostModel
) -> CostBreakdown:
    """All charges and slippage for buying and later selling `quantity` shares."""
    buy_value = buy_price * quantity
    sell_value = sell_price * quantity
    turnover = buy_value + sell_value
    brokerage = model.brokerage_per_order * 2
    exchange = turnover * model.exchange_rate
    sebi = turnover * model.sebi_rate
    dp_charge = model.dp_charge_per_sell if quantity > 0 else Decimal(0)
    return CostBreakdown(
        brokerage=to_rupees(brokerage),
        stt=to_rupees(turnover * model.stt_rate),
        exchange=to_rupees(exchange),
        sebi=to_rupees(sebi),
        stamp_duty=to_rupees(buy_value * model.stamp_duty_rate),
        dp_charge=to_rupees(dp_charge),
        gst=to_rupees((brokerage + exchange + sebi + dp_charge) * model.gst_rate),
        slippage=to_rupees(turnover * model.slippage_rate),
    )


def side_costs(price: Decimal, quantity: int, model: CostModel, *, buy: bool) -> Decimal:
    """Charges and slippage for one side of a trade (a buy or a sell)."""
    value = price * quantity
    exchange = value * model.exchange_rate
    sebi = value * model.sebi_rate
    dp = Decimal(0) if buy or quantity == 0 else model.dp_charge_per_sell
    stamp = value * model.stamp_duty_rate if buy else Decimal(0)
    gst = (model.brokerage_per_order + exchange + sebi + dp) * model.gst_rate
    total = (
        model.brokerage_per_order
        + value * model.stt_rate
        + exchange
        + sebi
        + stamp
        + dp
        + gst
        + value * model.slippage_rate
    )
    return to_rupees(total)
