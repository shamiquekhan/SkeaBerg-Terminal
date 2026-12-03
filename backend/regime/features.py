"""Regime input features.

Deliberately small and defensible (GUIDE_2 SS8.3). Adding correlated indicators
because they are available makes regimes unstable, not better.

Every column here is a trailing window: a value at row t is computed only from
rows <= t. ``test_regime.py`` asserts that extending the series cannot change
any earlier row.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

FEATURE_VERSION = "regime-features-v1"
FEATURE_NAMES = [
    "log_return",
    "vol_20",
    "vol_60",
    "drawdown_20",
    "momentum_20",
]


def build_features(bars: pd.DataFrame) -> pd.DataFrame:
    """Return a date-indexed feature frame with no NaNs.

    ``bars`` must contain ``date`` and ``close``, ascending by date.
    """
    if bars.empty:
        return pd.DataFrame(columns=["date", *FEATURE_NAMES])

    df = bars.sort_values("date").reset_index(drop=True)
    close = df["close"].astype("float64")

    log_ret = np.log(close).diff()

    out = pd.DataFrame(
        {
            "date": df["date"],
            "log_return": log_ret,
            "vol_20": log_ret.rolling(20, min_periods=20).std() * np.sqrt(252),
            "vol_60": log_ret.rolling(60, min_periods=60).std() * np.sqrt(252),
            "drawdown_20": close / close.rolling(20, min_periods=20).max() - 1.0,
            "momentum_20": close / close.shift(20) - 1.0,
        }
    )
    out = out.dropna().reset_index(drop=True)
    return out[["date", *FEATURE_NAMES]]


def to_matrix(features: pd.DataFrame) -> np.ndarray:
    return features[FEATURE_NAMES].to_numpy(dtype="float64")
