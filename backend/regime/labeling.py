"""Turn latent states into descriptive labels.

State ids are arbitrary and permute between refits. Two consequences:

  * a label must never be inferred from the id (state 0 is not "bull");
  * labels are derived from each state's own return/volatility profile, and are
    descriptive summaries -- not forecasts (GUIDE_2 SS8.1).
"""

from __future__ import annotations

import numpy as np

from backend.regime.features import FEATURE_NAMES


def unscale(means_scaled: np.ndarray, mean: np.ndarray, scale: np.ndarray) -> np.ndarray:
    return means_scaled * scale + mean


def label_states(
    means_scaled: np.ndarray,
    scaler_mean: np.ndarray,
    scaler_scale: np.ndarray,
) -> list[str]:
    """Label each state from its mean log-return and realised volatility."""
    raw = unscale(means_scaled, scaler_mean, scaler_scale)
    ret_idx = FEATURE_NAMES.index("log_return")
    vol_idx = FEATURE_NAMES.index("vol_20")

    rets = raw[:, ret_idx]
    vols = raw[:, vol_idx]
    vol_cut = float(np.median(vols))

    labels: list[str] = []
    for ret, vol in zip(rets, vols, strict=True):
        high_vol = vol > vol_cut
        if ret > 0:
            labels.append("Bullish / High volatility" if high_vol else "Bullish / Low volatility")
        else:
            labels.append("Bearish / High volatility" if high_vol else "Sideways-Bearish / Low volatility")
    return labels


def match_states(previous: np.ndarray, current: np.ndarray) -> dict[int, int]:
    """Map current state ids to the closest previous state by mean vector.

    Used when comparing refits: without this, "state 2" in one model and
    "state 2" in the next may be opposite regimes.
    """
    mapping: dict[int, int] = {}
    used: set[int] = set()
    for i, row in enumerate(current):
        distances = [(float(np.linalg.norm(row - prev)), j) for j, prev in enumerate(previous) if j not in used]
        if not distances:
            break
        _, best = min(distances)
        mapping[i] = best
        used.add(best)
    return mapping
