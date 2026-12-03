from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.features import indicators as ind


def bars_from_closes(closes: list[float], spread: float = 2.0) -> pd.DataFrame:
    close = pd.Series(closes, dtype="float64")
    return pd.DataFrame(
        {
            "date": pd.date_range("2025-01-01", periods=len(close), freq="B").date,
            "open": close,
            "high": close + spread / 2,
            "low": close - spread / 2,
            "close": close,
            "volume": pd.Series([1000 + i * 10 for i in range(len(close))], dtype="float64"),
        }
    )


def test_sma_and_ema_shapes():
    values = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    assert ind.sma(values, 3).tolist()[2:] == [2.0, 3.0, 4.0]
    assert pd.isna(ind.sma(values, 3).iloc[1])
    ema = ind.ema(values, 3)
    assert ema.iloc[:2].isna().all()
    assert ema.iloc[-1] == pytest.approx(4.0625)


def test_rsi_extremes_and_flat_series():
    rising = pd.Series(np.arange(1.0, 40.0))
    falling = rising.iloc[::-1].reset_index(drop=True)
    flat = pd.Series([100.0] * 40)
    assert ind.rsi(rising, 14).iloc[-1] == pytest.approx(100.0)
    assert ind.rsi(falling, 14).iloc[-1] == pytest.approx(0.0)
    assert ind.rsi(flat, 14).iloc[-1] == pytest.approx(50.0)
    assert ind.rsi(rising, 14).dropna().between(0, 100).all()


def test_atr_matches_constant_true_range():
    bars = bars_from_closes([100.0] * 40, spread=2.0)
    assert ind.atr(bars, 14).iloc[-1] == pytest.approx(2.0)


def test_macd_identity_and_histogram():
    close = pd.Series(np.linspace(100, 200, 80))
    values = ind.macd(close)
    expected = ind.ema(close, 12) - ind.ema(close, 26)
    pd.testing.assert_series_equal(values["macd"], expected, check_names=False)
    pd.testing.assert_series_equal(
        values["histogram"], values["macd"] - values["signal"], check_names=False
    )


def test_bollinger_percent_b_and_bandwidth():
    close = pd.Series([100.0, 101.0, 99.0, 102.0, 98.0] * 8)
    bands = ind.bollinger(close, period=20)
    last = close.iloc[-1]
    upper, lower = bands["upper"].iloc[-1], bands["lower"].iloc[-1]
    assert bands["percent_b"].iloc[-1] == pytest.approx((last - lower) / (upper - lower))
    assert bands["bandwidth"].iloc[-1] == pytest.approx((upper - lower) / bands["middle"].iloc[-1])


def test_momentum_and_volume_zscore():
    close = pd.Series([100.0, 110.0, 121.0])
    assert ind.momentum(close, 1).iloc[-1] == pytest.approx(0.1)
    volume = pd.Series([100.0] * 19 + [140.0])
    z = ind.volume_zscore(volume, 20).iloc[-1]
    assert z is not None and z > 1.0


def test_indicators_are_causal():
    bars = bars_from_closes([100 + i * 0.7 + (i % 3) for i in range(120)])
    cut = 90
    for name, full in {
        "rsi": ind.rsi(bars["close"]),
        "macd": ind.macd(bars["close"])["macd"],
        "atr": ind.atr(bars),
        "momentum": ind.momentum(bars["close"]),
        "volume_z": ind.volume_zscore(bars["volume"]),
    }.items():
        truncated = {
            "rsi": ind.rsi(bars["close"].iloc[:cut]),
            "macd": ind.macd(bars["close"].iloc[:cut])["macd"],
            "atr": ind.atr(bars.iloc[:cut]),
            "momentum": ind.momentum(bars["close"].iloc[:cut]),
            "volume_z": ind.volume_zscore(bars["volume"].iloc[:cut]),
        }[name]
        pd.testing.assert_series_equal(full.iloc[:cut], truncated, check_names=False)


def test_snapshot_returns_latest_values_and_handles_warmup():
    bars = bars_from_closes([100 + i * 0.5 for i in range(80)])
    snap = ind.snapshot(bars)
    assert snap["rsi_14"] is not None
    assert snap["sma_50"] is not None
    assert snap["atr_14"] == pytest.approx(2.0)
    assert set(snap) >= {
        "rsi_14",
        "macd",
        "macd_signal",
        "atr_14",
        "bollinger_percent_b",
        "momentum_20d",
        "volume_z_20",
    }

    short = ind.snapshot(bars.head(5))
    assert short["sma_20"] is None
    assert short["rsi_14"] is None
