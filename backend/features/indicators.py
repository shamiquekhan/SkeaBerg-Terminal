"""Technical indicators (GUIDE_2 SS7).

Every function returns a full pandas series so it can be tested for causality:
the value at row ``t`` must not change when rows after ``t`` are removed. The
``snapshot`` helper is the only thing the service uses, and it reads only the
last row of each series.

Conventions are fixed and documented rather than "whatever TA-Lib does":

* RSI and ATR use Wilder smoothing (``alpha = 1 / period``).
* MACD is EMA(12) - EMA(26), signal is EMA(9) of MACD.
* Bollinger uses a 20-session SMA and population standard deviation (ddof=0).
* Volume z-score uses the 20-session mean and sample standard deviation.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def sma(values: pd.Series, period: int) -> pd.Series:
    return values.rolling(period, min_periods=period).mean()


def ema(values: pd.Series, period: int) -> pd.Series:
    return values.ewm(span=period, adjust=False, min_periods=period).mean()


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder RSI. All-gain windows approach 100; all-loss windows approach 0."""
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    out = 100.0 - (100.0 / (1.0 + rs))
    out = out.mask((avg_loss == 0.0) & (avg_gain > 0.0), 100.0)
    out = out.mask((avg_gain == 0.0) & (avg_loss > 0.0), 0.0)
    out = out.mask((avg_gain == 0.0) & (avg_loss == 0.0), 50.0)
    return out


def macd(
    close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> dict[str, pd.Series]:
    if fast >= slow:
        raise ValueError("fast must be shorter than slow")
    line = ema(close, fast) - ema(close, slow)
    signal_line = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return {"macd": line, "signal": signal_line, "histogram": line - signal_line}


def true_range(bars: pd.DataFrame) -> pd.Series:
    prev_close = bars["close"].shift(1)
    ranges = pd.concat(
        [
            bars["high"] - bars["low"],
            (bars["high"] - prev_close).abs(),
            (bars["low"] - prev_close).abs(),
        ],
        axis=1,
    )
    return ranges.max(axis=1)


def atr(bars: pd.DataFrame, period: int = 14) -> pd.Series:
    return true_range(bars).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()


def bollinger(
    close: pd.Series, period: int = 20, deviations: float = 2.0
) -> dict[str, pd.Series]:
    middle = sma(close, period)
    std = close.rolling(period, min_periods=period).std(ddof=0)
    upper = middle + deviations * std
    lower = middle - deviations * std
    width = (upper - lower) / middle.replace(0.0, np.nan)
    span = (upper - lower).replace(0.0, np.nan)
    percent_b = (close - lower) / span
    return {
        "middle": middle,
        "upper": upper,
        "lower": lower,
        "bandwidth": width,
        "percent_b": percent_b,
    }


def momentum(close: pd.Series, period: int = 20) -> pd.Series:
    return close / close.shift(period) - 1.0


def volume_zscore(volume: pd.Series, period: int = 20) -> pd.Series:
    mean = volume.rolling(period, min_periods=period).mean()
    std = volume.rolling(period, min_periods=period).std(ddof=1)
    return (volume - mean) / std.replace(0.0, np.nan)


def _latest(series: pd.Series) -> float | None:
    if series.empty:
        return None
    value = series.iloc[-1]
    return None if pd.isna(value) else round(float(value), 6)


def snapshot(bars: pd.DataFrame) -> dict[str, object]:
    """Latest indicator values for a bar frame (or ``None`` while warming up)."""
    if bars.empty:
        return {}

    close = bars["close"].astype("float64")
    volume = bars["volume"].astype("float64")
    macd_values = macd(close)
    bollinger_values = bollinger(close)

    return {
        "sma_20": _latest(sma(close, 20)),
        "sma_50": _latest(sma(close, 50)),
        "rsi_14": _latest(rsi(close, 14)),
        "macd": _latest(macd_values["macd"]),
        "macd_signal": _latest(macd_values["signal"]),
        "macd_histogram": _latest(macd_values["histogram"]),
        "atr_14": _latest(atr(bars, 14)),
        "atr_14_pct": _latest(
            atr(bars, 14) / close.replace(0.0, np.nan)
        ),
        "bollinger_percent_b": _latest(bollinger_values["percent_b"]),
        "bollinger_bandwidth": _latest(bollinger_values["bandwidth"]),
        "momentum_20d": _latest(momentum(close, 20)),
        "volume_z_20": _latest(volume_zscore(volume, 20)),
    }
