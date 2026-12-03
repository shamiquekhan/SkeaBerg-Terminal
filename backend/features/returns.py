"""Deterministic feature functions.

Every function here is pure: same input, same output, no I/O, no clock. A feature
at time t may only use rows up to t (GUIDE_2 SS7). The causality test in
backend/tests/test_features.py enforces that for the ones exposed to the UI.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def simple_return(close: pd.Series) -> pd.Series:
    return close.pct_change()


def log_return(close: pd.Series) -> pd.Series:
    return np.log(close).diff()


def trailing_return(close: pd.Series, periods: int) -> float | None:
    """Return over the last ``periods`` observations, or None if too short."""
    if len(close) <= periods:
        return None
    start, end = float(close.iloc[-periods - 1]), float(close.iloc[-1])
    if start <= 0:
        return None
    return round(end / start - 1.0, 6)


def annualised_vol(close: pd.Series, periods: int = 20, trading_days: int = 252) -> float | None:
    if len(close) <= periods:
        return None
    rets = log_return(close).dropna().iloc[-periods:]
    if len(rets) < 2:
        return None
    return round(float(rets.std(ddof=1)) * np.sqrt(trading_days), 6)


def drawdown(close: pd.Series) -> pd.Series:
    running_max = close.cummax()
    return close / running_max - 1.0


def max_drawdown(close: pd.Series) -> float | None:
    if close.empty:
        return None
    return round(float(drawdown(close).min()), 6)


def high_low_range_pct(df: pd.DataFrame) -> float | None:
    """Mean intraday range as a fraction of close, over the sample."""
    if df.empty:
        return None
    rng = (df["high"] - df["low"]) / df["close"].replace(0, np.nan)
    value = rng.dropna().mean()
    return None if pd.isna(value) else round(float(value), 6)
