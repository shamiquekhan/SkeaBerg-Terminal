import numpy as np
import pytest

from backend.regime.gmm import compare, fit_gmm, responsibilities


@pytest.fixture(scope="module")
def x():
    rng = np.random.default_rng(11)
    return np.vstack(
        [
            rng.normal(0.001, 0.008, size=(300, 4)),
            rng.normal(-0.002, 0.025, size=(300, 4)),
        ]
    )


def test_responsibilities_are_a_distribution(x):
    model = fit_gmm(x, n_components=2, seed=3)
    probs = responsibilities(model, x)
    assert probs.shape == (len(x), 2)
    assert np.allclose(probs.sum(axis=1), 1.0)


def test_responsibilities_are_row_independent(x):
    """A GMM must not let the future change a past row's label."""
    model = fit_gmm(x, n_components=2, seed=3)
    full = responsibilities(model, x)
    prefix = responsibilities(model, x[:200])
    assert np.allclose(full[:200], prefix)


def test_compare_returns_both_families(x):
    out = compare(x, n_states=2, seed=5)
    assert set(out) == {"hmm", "gmm", "agreement", "same_current_state", "note"}
    assert out["hmm"]["transitions_modelled"] is True
    assert out["gmm"]["transitions_modelled"] is False
    for family in ("hmm", "gmm"):
        assert abs(sum(out[family]["probabilities"].values()) - 1) < 1e-5
    assert 0.0 <= out["agreement"] <= 1.0


def test_compare_separates_two_regimes(x):
    """Two clearly different variances should not collapse into one state."""
    out = compare(x, n_states=2, seed=5)
    probs = out["hmm"]["probabilities"]
    assert max(probs.values()) > 0.9
