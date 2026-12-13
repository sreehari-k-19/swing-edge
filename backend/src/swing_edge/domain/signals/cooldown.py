"""One signal, then quiet for N bars: shared by all setups. Pure."""

import numpy as np
import pandas as pd


def cooldown_series(raw: pd.Series, bars: int) -> pd.Series:
    """Keep a trigger only if no *kept* trigger happened in the previous `bars` bars."""
    flags = raw.eq(True).to_numpy(dtype=bool)  # None/NaN count as no trigger
    kept = np.zeros(len(flags), dtype=bool)
    last = -bars - 1
    for i, flag in enumerate(flags):
        if flag and i - last > bars:
            kept[i] = True
            last = i
    return pd.Series(kept, index=raw.index)


def cooldown_frame(raw: pd.DataFrame, bars: int) -> pd.DataFrame:
    """`cooldown_series` applied to every column."""
    return raw.apply(lambda col: cooldown_series(col, bars))
