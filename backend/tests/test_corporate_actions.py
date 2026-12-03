"""Corporate action arithmetic, including the property that matters most:
an as-of date must not see actions that had not happened yet."""

from datetime import date

import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from backend.data.adjustments import adjust_bars, price_jumps
from backend.domain.corporate_actions import (
    CorporateAction,
    bonus_ratio,
    cumulative_factor,
    split_ratio,
)


def bars(closes: list[float], start: date = date(2024, 1, 1)) -> pd.DataFrame:
    dates = pd.bdate_range(start, periods=len(closes)).date
    return pd.DataFrame(
        {
            "symbol": ["TEST"] * len(closes),
            "date": list(dates),
            "open": closes,
            "high": [c * 1.01 for c in closes],
            "low": [c * 0.99 for c in closes],
            "close": closes,
            "volume": [1000] * len(closes),
        }
    )


SPLIT_2_1 = CorporateAction("TEST", date(2024, 1, 4), "split", ratio=2.0, source="test")


def test_split_halves_history_and_doubles_volume():
    raw = bars([100.0] * 5)
    adj = adjust_bars(raw, [SPLIT_2_1])

    assert adj.loc[adj["date"] < date(2024, 1, 4), "close"].tolist() == [50.0, 50.0, 50.0]
    assert adj.loc[adj["date"] >= date(2024, 1, 4), "close"].tolist() == [100.0, 100.0]
    assert adj.loc[adj["date"] < date(2024, 1, 4), "volume"].tolist() == [2000, 2000, 2000]


def test_adjustment_removes_the_price_jump():
    raw = bars([100.0, 100.0, 50.0, 50.0])  # 2:1 split lands on the third bar
    assert price_jumps(raw, threshold=0.35), "raw series should look broken at the split"

    action = CorporateAction("TEST", date(2024, 1, 3), "split", ratio=2.0)
    adj = adjust_bars(raw, [action])
    rets = adj["close"].pct_change().dropna()
    assert (rets.abs() < 1e-9).all(), "adjusted series must be continuous across the split"


def test_raw_input_is_not_mutated():
    raw = bars([100.0] * 3)
    before = raw.copy(deep=True)
    adjust_bars(raw, [SPLIT_2_1])
    pd.testing.assert_frame_equal(raw, before)


def test_dividends_do_not_touch_the_price_series():
    div = CorporateAction("TEST", date(2024, 1, 4), "dividend", amount=12.5)
    adj = adjust_bars(bars([100.0] * 4), [div])
    assert adj["close"].tolist() == [100.0] * 4
    assert (adj["price_factor"] == 1.0).all()


def test_point_in_time_ignores_future_actions():
    raw = bars([100.0] * 5)
    pit = adjust_bars(raw, [SPLIT_2_1], as_of=date(2024, 1, 2))
    assert (pit["close"] == 100.0).all(), "a split in the future must not be known yet"

    after = adjust_bars(raw, [SPLIT_2_1], as_of=date(2024, 1, 5))
    assert after["close"].iloc[0] == 50.0


def test_multiple_actions_compound():
    a1 = CorporateAction("TEST", date(2024, 1, 3), "split", ratio=2.0)
    a2 = CorporateAction("TEST", date(2024, 1, 5), "split", ratio=2.0)
    raw = bars([100.0] * 5)
    adj = adjust_bars(raw, [a1, a2])
    assert adj["close"].iloc[0] == 25.0  # divided by 2 twice
    assert adj["close"].iloc[-1] == 100.0


def test_actions_for_other_symbols_are_ignored():
    other = CorporateAction("OTHER", date(2024, 1, 3), "split", ratio=2.0)
    adj = adjust_bars(bars([100.0] * 3), [other])
    assert (adj["close"] == 100.0).all()


def test_bonus_and_split_ratio_helpers():
    assert bonus_ratio(1, 2) == pytest.approx(1.5)  # 1 new for every 2 held
    assert split_ratio(10, 2) == pytest.approx(5.0)  # face value 10 -> 2


def test_invalid_action_is_rejected():
    with pytest.raises(ValueError):
        CorporateAction("TEST", date(2024, 1, 1), "split", ratio=-1)
    with pytest.raises(ValueError):
        CorporateAction("TEST", date(2024, 1, 1), "dividend", amount=-5)


# ------------------------------------------------------------------ properties
@given(
    ratio=st.floats(min_value=1.0, max_value=20.0, allow_nan=False, allow_infinity=False),
    n=st.integers(min_value=2, max_value=30),
    close=st.floats(min_value=1.0, max_value=10_000.0, allow_nan=False, allow_infinity=False),
)
def test_adjusted_prices_stay_positive_and_ordered(ratio, n, close):
    action = CorporateAction("TEST", date(2024, 1, 10), "split", ratio=ratio)
    raw = bars([close] * n)
    adj = adjust_bars(raw, [action])
    assert (adj["close"] > 0).all()
    assert (adj["high"] >= adj["low"]).all()
    assert (adj["price_factor"] <= 1.0).all()


@given(
    ratios=st.lists(
        st.floats(min_value=1.0, max_value=10.0, allow_nan=False, allow_infinity=False),
        min_size=1,
        max_size=4,
    )
)
def test_point_in_time_factor_never_exceeds_full_history_factor(ratios):
    """Knowing less can only mean adjusting less -- never more."""
    actions = [
        CorporateAction("TEST", date(2024, 1, 3 + i), "split", ratio=r) for i, r in enumerate(ratios)
    ]
    full = cumulative_factor(actions, symbol="TEST", bar_date=date(2024, 1, 1), as_of=None)
    partial = cumulative_factor(actions, symbol="TEST", bar_date=date(2024, 1, 1), as_of=date(2024, 1, 3))
    # More known actions means more division, so the factor only shrinks.
    assert full <= partial + 1e-12
    assert 0 < full <= 1.0
