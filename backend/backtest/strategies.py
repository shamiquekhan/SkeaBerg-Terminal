"""Transparent baseline strategies.

Each returns a target position (0 or 1) at every close. Signals use only past
and current bars -- the engine enforces the fill timing, so there is exactly one
place look-ahead can enter and it is tested.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

STRATEGIES = ["sma_crossover", "momentum", "random"]


def sma_crossover(bars: pd.DataFrame, fast: int = 20, slow: int = 60) -> pd.Series:
    if fast >= slow:
        raise ValueError("fast must be shorter than slow")
    close = bars["close"].astype("float64")
    fast_ma = close.rolling(fast, min_periods=fast).mean()
    slow_ma = close.rolling(slow, min_periods=slow).mean()
    return (fast_ma > slow_ma).astype("float64").fillna(0.0)


def momentum(bars: pd.DataFrame, lookback: int = 60) -> pd.Series:
    close = bars["close"].astype("float64")
    return ((close / close.shift(lookback) - 1.0) > 0).astype("float64").fillna(0.0)


def random_signal(bars: pd.DataFrame, seed: int = 0, probability: float = 0.5) -> pd.Series:
    """A deliberately meaningless strategy: the negative control for the engine."""
    rng = np.random.default_rng(seed)
    return pd.Series(rng.random(len(bars)) < probability, index=bars.index).astype("float64")


def build(spec: dict, bars: pd.DataFrame) -> pd.Series:
    name = spec.get("name", "sma_crossover")
    params = spec.get("params", {})
    if name == "sma_crossover":
        return sma_crossover(bars, **params)
    if name == "momentum":
        return momentum(bars, **params)
    if name == "random":
        return random_signal(bars, **params)
    raise ValueError(f"unknown strategy: {name}")
