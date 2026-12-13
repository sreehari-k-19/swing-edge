import pandas as pd

from swing_edge.domain.signals.cooldown import cooldown_frame, cooldown_series


def test_persistent_trigger_repeats_after_cooldown() -> None:
    raw = pd.Series([True] * 8)
    assert cooldown_series(raw, 3).tolist() == [
        True,
        False,
        False,
        False,
        True,
        False,
        False,
        False,
    ]


def test_sparse_and_frame() -> None:
    raw = pd.Series([False, True, False, True, False, False, True, None])
    assert cooldown_series(raw, 2).tolist() == [
        False,
        True,
        False,
        False,
        False,
        False,
        True,
        False,
    ]
    frame = pd.DataFrame({"A": [True, True, True], "B": [False, True, True]})
    assert cooldown_frame(frame, 5).to_dict("list") == {
        "A": [True, False, False],
        "B": [False, True, False],
    }
