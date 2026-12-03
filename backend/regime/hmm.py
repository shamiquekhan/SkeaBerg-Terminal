"""Gaussian HMM plus a causal forward filter.

``hmmlearn`` can fit the model and can return ``predict_proba`` -- but that is
the *smoothed* posterior, which at time t conditions on the whole sequence,
including the future. Using it for a historical "as-of" state is look-ahead
leakage, and it is the single most common way regime backtests become fiction.

So fitting uses hmmlearn, and inference uses ``forward_filter`` below: the
standard forward recursion, computed left to right, normalised at each step.
Filtered probability at t depends only on observations up to t.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
from scipy.special import logsumexp

MODEL_VERSION = "hmm-gaussian-v1"


@dataclass
class RegimeModel:
    """Everything needed to reproduce an inference, serialised as JSON."""

    symbol: str
    n_states: int
    means: list[list[float]]
    variances: list[list[float]]
    transmat: list[list[float]]
    startprob: list[float]
    scaler_mean: list[float]
    scaler_scale: list[float]
    feature_names: list[str]
    training_start: str
    training_end: str
    n_observations: int
    seed: int
    model_id: str
    model_version: str = MODEL_VERSION
    feature_version: str = "regime-features-v1"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> RegimeModel:
        return cls(**payload)


def fit_gaussian_hmm(
    x_scaled: np.ndarray,
    *,
    n_states: int = 4,
    seed: int = 7,
    n_iter: int = 200,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Fit a diagonal-covariance Gaussian HMM. Returns (means, variances, transmat, startprob)."""
    from hmmlearn.hmm import GaussianHMM

    model = GaussianHMM(
        n_components=n_states,
        covariance_type="diag",
        n_iter=n_iter,
        random_state=seed,
        tol=1e-4,
    )
    model.fit(x_scaled)

    covars = np.asarray(model.covars_, dtype="float64")
    # hmmlearn has shipped both (K, D) and (K, D, D) for covariance_type="diag";
    # normalise to the diagonal vector either way.
    if covars.ndim == 3:
        covars = np.diagonal(covars, axis1=1, axis2=2).copy()

    return (
        np.asarray(model.means_, dtype="float64"),
        covars,
        np.asarray(model.transmat_, dtype="float64"),
        np.asarray(model.startprob_, dtype="float64"),
    )


def _log_emission(x: np.ndarray, means: np.ndarray, variances: np.ndarray) -> np.ndarray:
    """log N(x_t; mu_k, diag(var_k)) for every t, k."""
    var = np.clip(variances, 1e-9, None)
    log_norm = -0.5 * (np.log(2.0 * np.pi * var).sum(axis=1))
    # (T, 1, D) - (1, K, D) -> (T, K, D)
    diff = x[:, None, :] - means[None, :, :]
    quad = -0.5 * np.sum(diff**2 / var[None, :, :], axis=2)
    return log_norm[None, :] + quad


def forward_filter(
    x: np.ndarray,
    means: np.ndarray,
    variances: np.ndarray,
    transmat: np.ndarray,
    startprob: np.ndarray,
) -> np.ndarray:
    """Causal filtered posteriors, shape (T, K). Row t uses observations 0..t only."""
    if x.ndim != 2:
        raise ValueError("x must be (T, D)")
    n = x.shape[0]
    k = means.shape[0]
    if n == 0:
        return np.zeros((0, k))

    log_start = np.log(np.clip(startprob, 1e-12, None))
    log_trans = np.log(np.clip(transmat, 1e-12, None))
    log_em = _log_emission(x, means, variances)

    out = np.zeros((n, k), dtype="float64")
    log_alpha = log_start + log_em[0]
    log_alpha -= logsumexp(log_alpha)
    out[0] = np.exp(log_alpha)

    for t in range(1, n):
        # P(state_t | x_1..t) = normalise( sum_k alpha_{t-1,k} * A_kj ) * emission_t
        log_alpha = logsumexp(log_alpha[:, None] + log_trans, axis=0) + log_em[t]
        log_alpha -= logsumexp(log_alpha)
        out[t] = np.exp(log_alpha)

    return out


def standardise(x: np.ndarray, mean: np.ndarray, scale: np.ndarray) -> np.ndarray:
    return (x - mean) / np.clip(scale, 1e-12, None)
