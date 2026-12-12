"""Point-in-time trading universe (spec: data layer, Universe; ADR 0003).

A stock is in the universe on day T if, using only data up to T's close:
- its average daily turnover over the last 20 market days is at least ₹20 crore
  (days it did not trade count as zero), with at least 15 traded days in that window;
- it traded on T and its raw close on T is at least ₹50.

Raw (unadjusted) closes are used on purpose: the ₹50 floor is about the real price then.
"""

import pandas as pd

MIN_AVG_TURNOVER = 20e7  # ₹20 crore (spec)
MIN_PRICE = 50.0  # ₹ (spec, Gate 2)
TURNOVER_WINDOW_DAYS = 20
MIN_TRADED_DAYS = 15

FRAME_COLUMNS = ("symbol", "trade_date", "close", "turnover")
MEMBER_COLUMNS = ("trade_date", "symbol", "avg_turnover", "close")


def eligible_universe(frame: pd.DataFrame) -> pd.DataFrame:
    """Members per day from a long frame with columns `FRAME_COLUMNS`.

    Market days are the dates present in `frame`. Returns `MEMBER_COLUMNS`, sorted.
    The first `TURNOVER_WINDOW_DAYS - 1` days of the frame are warm-up and never qualify.
    """
    if frame.empty:
        return pd.DataFrame(columns=list(MEMBER_COLUMNS))
    turnover = frame.pivot_table(
        index="trade_date", columns="symbol", values="turnover", aggfunc="first"
    ).sort_index()
    close = frame.pivot_table(
        index="trade_date", columns="symbol", values="close", aggfunc="first"
    ).reindex_like(turnover)

    traded = turnover.notna()
    window = turnover.fillna(0.0).rolling(TURNOVER_WINDOW_DAYS, min_periods=TURNOVER_WINDOW_DAYS)
    avg_turnover = window.mean()
    traded_days = traded.astype(int).rolling(TURNOVER_WINDOW_DAYS).sum()

    eligible = (
        traded
        & (close >= MIN_PRICE)
        & (avg_turnover >= MIN_AVG_TURNOVER)
        & (traded_days >= MIN_TRADED_DAYS)
    )
    stacked = eligible.stack()
    keys = stacked.index[stacked.to_numpy(dtype=bool)]
    members = pd.DataFrame(
        {
            "trade_date": keys.get_level_values(0),
            "symbol": keys.get_level_values(1),
            "avg_turnover": avg_turnover.stack().reindex(keys).to_numpy(),
            "close": close.stack().reindex(keys).to_numpy(),
        }
    )
    return members.sort_values(["trade_date", "symbol"], ignore_index=True)
