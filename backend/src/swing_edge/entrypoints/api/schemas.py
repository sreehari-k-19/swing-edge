"""API response models (Pydantic at the edge only). Money is sent as strings, never floats."""

from datetime import date

from pydantic import BaseModel


class JobStep(BaseModel):
    name: str
    status: str
    started_at: str


class Health(BaseModel):
    latest_data: date | None
    jobs: list[JobStep]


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


class CardOut(BaseModel):
    as_of: date
    status: str
    regime: str | None
    sells: list[CardLineOut]
    buys: list[CardLineOut]
    keeps: list[str]
    notes: list[str]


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
