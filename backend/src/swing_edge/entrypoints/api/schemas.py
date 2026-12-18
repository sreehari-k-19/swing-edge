"""API response models (Pydantic at the edge only). Money is sent as strings, never floats."""

from datetime import date, datetime

from pydantic import BaseModel


class JobStep(BaseModel):
    name: str
    status: str
    started_at: str


class Health(BaseModel):
    latest_data: date | None
    jobs: list[JobStep]


class RunCheckOut(BaseModel):
    running: bool
    last_exit: int | None


class RegimeOut(BaseModel):
    day: date | None
    regime: str | None


class PositionOut(BaseModel):
    symbol: str
    quantity: int
    last_close: str


class PaperStatusOut(BaseModel):
    as_of: date
    capital: str
    cash: str
    equity: str
    return_pct: float
    positions: list[PositionOut]


class CardLineOut(BaseModel):
    symbol: str
    quantity: int
    ref_price: str
    fill_price: str | None = None  # paper fill at the next open, once filled
    slippage_pct: float | None = None  # fill vs card price (+ = paid more / got more)


class CardOut(BaseModel):
    as_of: date
    status: str
    regime: str | None
    sells: list[CardLineOut]
    buys: list[CardLineOut]
    keeps: list[str]
    notes: list[str]
    late: bool = False  # the first 9:15 open after the card may have passed


class EquityPoint(BaseModel):
    day: date
    equity: str


class FillOut(BaseModel):
    fill_date: date
    symbol: str
    side: str
    quantity: int
    price: str
    card_date: date | None
    note: str


class IndexPoint(BaseModel):
    day: date
    close: float


class AlertOut(BaseModel):
    day: date
    kind: str
    symbol: str | None
    urgency: str  # info | important | urgent
    text: str


class ReasonOut(BaseModel):
    symbol: str
    action: str  # sell | buy | keep
    text: str


class NewsCheckOut(BaseModel):
    symbol: str
    verdict: str  # confirm | caution | risk_flag
    red_flags: list[str]
    evidence_for: list[str]
    evidence_against: list[str]
    confidence: float
    summary: str
    model: str


class AiCardOut(BaseModel):
    as_of: date
    reasons: list[ReasonOut]
    checks: list[NewsCheckOut]  # shadow mode: these never change the card


class PeerMetricOut(BaseModel):
    label: str
    value: float
    median: float  # of the other stocks in the sector
    peers: int
    better: bool


class PeerViewOut(BaseModel):
    symbol: str
    sector: str
    metrics: list[PeerMetricOut]
    contradiction: str | None


class PeersOut(BaseModel):
    as_of: date
    stocks: list[PeerViewOut]


class NewsStatusOut(BaseModel):
    filings: int
    scored: int
    latest: date | None


class PickAdviceOut(BaseModel):
    timing: str  # now | wait
    timing_why: str
    size: str  # normal | smaller
    size_why: str
    stop_idea: str
    hold_idea: str


class AdviceGroupOut(BaseModel):
    label: str
    count: int
    mean_return: float
    worst_return: float


class AiPickOut(BaseModel):
    symbol: str
    conviction: float
    reasons_for: list[str]
    reasons_against: list[str]
    risks: list[str]
    summary: str
    advice: PickAdviceOut | None  # ADR 0009 A: advice only, the plan is unchanged


class AiPickListOut(BaseModel):
    as_of: date
    regime: str | None
    model: str
    weight: float  # equal weight per pick (fixed formula, ADR 0008)
    picks: list[AiPickOut]


class PickStockOut(BaseModel):
    symbol: str
    buy_price: str  # simulated fill at the next open
    sell_price: str  # next list's open, or the latest close while held
    ret: float  # before costs
    weight: float  # equal share of the list's money
    example_shares: int  # shares if the money were example_capital (reading aid only)
    example_amount: str  # shares x buy price
    example_pnl: str  # rupee gain of the example shares, before costs
    exit_day: date  # day of the sale, or the latest day while held
    exit_reason: str  # stop | target | hold | next list | delisted | held
    held: bool
    stop_price: str  # fixed formula stop (ADR 0016 amendment); the AI sets none
    target_price: str  # buy price + 2 x the stop distance
    hold_until: date  # buy day + 3 weeks


class PickPeriodOut(BaseModel):
    as_of: date
    fill_day: date
    exit_day: date
    symbols: list[str]
    ret: float
    is_open: bool
    stocks: list[PickStockOut]


class PickScorecardOut(BaseModel):
    periods: list[PickPeriodOut]
    ai_total: float | None
    benchmark_total: float | None  # Nifty 200 over the same span
    advice: list[AdviceGroupOut]
    example_capital: str


class PlanLineOut(BaseModel):
    symbol: str
    entry: str  # next_open | skip
    weight: float
    stop_pct: float | None
    hold_weeks: int | None
    why: str


class AiPlanOut(BaseModel):
    as_of: date
    regime: str | None
    model: str
    cash: float
    lines: list[PlanLineOut]


class PlanTradeOut(BaseModel):
    symbol: str
    weight: float
    entry_day: date
    exit_day: date
    reason: str  # hold | stop | target | open
    ret: float
    entry_price: str  # simulated fill at the next open
    exit_price: str  # sell price, or the latest close while open
    stop_price: str | None  # fixed stop level set at the fill
    target_price: str | None  # profit target by formula (buy + 2 x the stop distance)
    hold_weeks: int  # the AI's hold time
    example_shares: int  # shares if the money were example_capital (reading aid only)
    example_amount: str  # shares x buy price
    example_pnl: str  # rupee gain of the example shares, before costs
    hold_until: date  # earliest planned sale by the hold rule (entry + hold months)


class PlanScorecardOut(BaseModel):
    trades: list[PlanTradeOut]
    total: float | None
    benchmark_total: float | None
    stopped: int
    target_hits: int
    example_capital: str


class LaneOut(BaseModel):
    name: str
    has_data: bool
    total: float | None
    benchmark_total: float | None
    max_drawdown: float | None
    trades: int
    win_rate: float | None
    days: int
    too_early: bool  # under about 3 months: do not read a verdict into it


class LaneCompareOut(BaseModel):
    lanes: list[LaneOut]


class CorrelatedPairOut(BaseModel):
    first: str
    second: str
    correlation: float


class PortfolioRiskOut(BaseModel):
    as_of: date
    holdings: int
    beta: float | None
    volatility: float | None  # annualised
    var_95: float | None  # one-day loss fraction
    cvar_95: float | None
    pairs: list[CorrelatedPairOut]  # holdings that move almost together


class ChanceHoldingOut(BaseModel):
    symbol: str
    entry_date: date
    entry_price: str
    quantity: int
    stop: str
    target: str
    days_held: int
    last_close: str
    pnl: str  # before the sell costs
    cost: str  # shares x entry price


class ChanceOrderOut(BaseModel):
    symbol: str
    quantity: int
    signal_date: date
    ref_price: str


class ChanceTradeOut(BaseModel):
    symbol: str
    entry_date: date
    exit_date: date
    exit_kind: str
    pnl: str  # after costs
    r_multiple: float
    quantity: int
    entry_price: str
    exit_price: str
    cost: str  # shares x entry price


class ChanceBookOut(BaseModel):
    as_of: date
    capital: str
    cash: str
    equity: str
    return_pct: float
    enabled: bool  # the Start/Stop switch: off blocks new buys only
    holdings: list[ChanceHoldingOut]
    pending: list[ChanceOrderOut]  # the card: suggestions for the next open
    trades: list[ChanceTradeOut]
    rejections: dict[str, int]


class ChanceSwitchIn(BaseModel):
    enabled: bool


class HoldingOut(BaseModel):
    symbol: str
    quantity: int
    buy_date: date
    buy_price: str
    last_price: str
    value: str
    pnl: str  # after buy costs
    pnl_pct: float
    weight: float
    days_held: int
    cost: str  # shares x buy price, before costs


class ClosedTradeOut(BaseModel):
    symbol: str
    quantity: int
    buy_date: date
    buy_price: str
    sell_date: date
    sell_price: str
    days_held: int
    costs: str
    pnl: str  # after buy and sell costs
    pnl_pct: float
    won: bool
    cost: str  # shares x buy price, before costs


class PaperFillOut(BaseModel):
    fill_date: date
    card_date: date
    symbol: str
    side: str  # buy | sell
    quantity: int
    price: str
    value: str
    costs: str


class TradeSummaryOut(BaseModel):
    trades: int
    wins: int
    losses: int
    win_rate: float | None
    realised_pnl: str
    costs: str
    best: ClosedTradeOut | None
    worst: ClosedTradeOut | None


class TradeBookOut(BaseModel):
    kind: str  # paper | real
    as_of: date
    budget: str | None  # None: real budget not set (SWING_REAL_BUDGET)
    cash: str | None
    invested: str  # holdings at the latest close
    equity: str
    used_pct: float | None  # share of the budget in stocks
    return_pct: float | None
    total_pnl: str  # booked + open
    unrealised_pnl: str
    costs_estimated: bool  # real: costs from the cost model until the broker file has them
    holdings: list[HoldingOut]
    closed: list[ClosedTradeOut]
    summary: TradeSummaryOut
    fills: list[PaperFillOut]


class LiveStatusOut(BaseModel):
    running: bool
    reason: str
    market_open: bool
    last_poll: datetime | None
    last_error: str | None
    watching: int


class LivePricesOut(BaseModel):
    prices: dict[str, str]  # empty when the market is shut or no price source
    at: datetime


class LivePositionOut(BaseModel):
    symbol: str
    quantity: int
    entry_price: str
    entry_day: date
    stop_price: str | None
    target_price: str | None  # profit target by formula (ADR 0016)
    last_price: str | None
    pnl_pct: float | None  # vs the entry price, before costs
    cost: str  # shares x entry price
    entry_at: datetime | None  # when the live watcher filled it (UTC)


class LiveTradeOut(BaseModel):
    symbol: str
    entry_day: date
    exit_day: date
    pnl_pct: float  # after costs
    pnl: str  # rupees, after costs
    reason: str  # card | stop | target | hold
    quantity: int
    entry_price: str
    exit_price: str
    cost: str  # shares x entry price
    entry_at: datetime | None
    exit_at: datetime | None


class LiveLaneOut(BaseModel):
    name: str
    cash: str
    equity: str
    total: float  # equity vs the starting Rs 1 lakh
    fills: int
    positions: list[LivePositionOut]
    trades: list[LiveTradeOut]


class LiveBookOut(BaseModel):
    lanes: list[LiveLaneOut]
