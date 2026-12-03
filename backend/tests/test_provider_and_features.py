from datetime import date

import pandas as pd
import pytest

from backend.data.providers.synthetic import SyntheticProvider
from backend.features import returns as feat


@pytest.fixture(scope="module")
def provider():
    return SyntheticProvider()


def test_synthetic_is_deterministic_across_instances():
    a = SyntheticProvider().get_daily_bars("RELIANCE", date(2024, 1, 1), date(2024, 6, 30))
    b = SyntheticProvider().get_daily_bars("RELIANCE", date(2024, 1, 1), date(2024, 6, 30))
    pd.testing.assert_frame_equal(a, b)


def test_bars_are_ohlc_consistent(provider):
    df = provider.get_daily_bars("INFY", date(2023, 1, 1), date(2023, 12, 31))
    assert not df.empty
    assert (df["high"] >= df["low"]).all()
    assert (df["high"] >= df[["open", "close"]].max(axis=1)).all()
    assert (df["low"] <= df[["open", "close"]].min(axis=1)).all()
    assert (df["close"] > 0).all()


def test_provider_is_causal(provider):
    """Extending the end date must not change bars that already existed."""
    short = provider.get_daily_bars("TCS", date(2022, 1, 1), date(2022, 12, 31))
    long = provider.get_daily_bars("TCS", date(2022, 1, 1), date(2023, 12, 31))
    pd.testing.assert_frame_equal(short, long.iloc[: len(short)].reset_index(drop=True))


def test_trailing_return_matches_manual_calculation():
    close = pd.Series([100.0, 110.0, 121.0])
    assert feat.trailing_return(close, 1) == pytest.approx(0.10, abs=1e-6)
    assert feat.trailing_return(close, 2) == pytest.approx(0.21, abs=1e-6)
    assert feat.trailing_return(close, 5) is None


def test_features_are_causal(provider):
    """Adding observations after t must not change any value computed at or before t."""
    df = provider.get_daily_bars("SBIN", date(2021, 1, 1), date(2023, 12, 31))
    cut = 400

    prefix_returns = feat.log_return(df.iloc[:cut]["close"])
    full_returns = feat.log_return(df["close"])
    pd.testing.assert_series_equal(
        prefix_returns, full_returns.iloc[:cut], check_names=False
    )

    prefix_dd = feat.drawdown(df.iloc[:cut]["close"])
    full_dd = feat.drawdown(df["close"])
    pd.testing.assert_series_equal(prefix_dd, full_dd.iloc[:cut], check_names=False)


def test_annualised_vol_is_positive(provider):
    close = provider.get_daily_bars("HDFCBANK", date(2022, 1, 1), date(2023, 1, 1))["close"]
    vol = feat.annualised_vol(close, 20)
    assert vol is not None and 0 < vol < 5


def test_max_drawdown_is_negative_or_zero():
    close = pd.Series([100.0, 120.0, 60.0, 90.0])
    assert feat.max_drawdown(close) == pytest.approx(-0.5, abs=1e-9)
