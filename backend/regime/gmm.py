"""Gaussian mixture comparator.

A GMM has no transition dynamics, so it cannot say anything about persistence.
That is precisely why it is useful as a *comparator*: if a 4-state GMM and a
4-state HMM disagree about today's state, the HMM's temporal structure is doing
real work rather than just clustering.

Causality: GMM responsibilities are per-row and independent, so a row's
posterior cannot depend on later rows by construction. Tested anyway.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.mixture import GaussianMixture


def fit_gmm(x_scaled: np.ndarray, n_components: int = 4, seed: int = 7) -> GaussianMixture:
    model = GaussianMixture(
        n_components=n_components,
        covariance_type="diag",
        random_state=seed,
        n_init=3,
        max_iter=300,
    )
    model.fit(x_scaled)
    return model


def responsibilities(model: GaussianMixture, x: np.ndarray) -> np.ndarray:
    return np.asarray(model.predict_proba(x), dtype="float64")


def compare(
    x_scaled: np.ndarray,
    *,
    n_states: int = 4,
    seed: int = 7,
) -> dict[str, Any]:
    """Fit HMM and GMM on the same scaled features and compare them."""
    from backend.regime.hmm import fit_gaussian_hmm, forward_filter

    means, variances, transmat, startprob = fit_gaussian_hmm(
        x_scaled, n_states=n_states, seed=seed
    )
    hmm_probs = forward_filter(x_scaled, means, variances, transmat, startprob)

    gmm = fit_gmm(x_scaled, n_components=n_states, seed=seed)
    gmm_probs = responsibilities(gmm, x_scaled)

    hmm_states = hmm_probs.argmax(axis=1)
    gmm_states = gmm_probs.argmax(axis=1)

    def occupancy(states: np.ndarray) -> dict[str, float]:
        return {
            str(k): round(float((states == k).mean()), 4) for k in range(n_states)
        }

    # Compare on today's row, which is what a panel shows.
    return {
        "hmm": {
            "state_id": int(hmm_states[-1]),
            "probabilities": {str(k): round(float(p), 6) for k, p in enumerate(hmm_probs[-1])},
            "occupancy": occupancy(hmm_states),
            "transitions_modelled": True,
        },
        "gmm": {
            "state_id": int(gmm_states[-1]),
            "probabilities": {str(k): round(float(p), 6) for k, p in enumerate(gmm_probs[-1])},
            "occupancy": occupancy(gmm_states),
            "transitions_modelled": False,
        },
        "agreement": round(float((hmm_states == gmm_states).mean()), 4),
        "same_current_state": bool(hmm_states[-1] == gmm_states[-1]),
        "note": (
            "state ids are independent between the two models; agreement is measured on id "
            "only and is indicative, not a like-for-like label match"
        ),
    }
