"""Regime engine tests. The causality test is the release gate for Phase 2."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from backend.data.providers.synthetic import SyntheticProvider
from backend.data.storage import BarStore
from backend.regime.features import FEATURE_NAMES, build_features
from backend.regime.hmm import forward_filter
from backend.regime.labeling import label_states, match_states
from backend.regime.service import RegimeService, RegimeUnavailable
from backend.services.market import MarketService


@pytest.fixture()
def market(tmp_path):
    return MarketService(provider=SyntheticProvider(), store=BarStore(tmp_path / "bars"))


@pytest.fixture()
def regime(market, tmp_path):
    return RegimeService(market, model_dir=tmp_path / "models")


@pytest.fixture(scope="module")
def features_frame():
    bars = SyntheticProvider().get_daily_bars("NIFTY50", date(2018, 1, 1), date(2022, 12, 31))
    return build_features(bars)


def test_features_have_no_nans_and_known_columns(features_frame):
    assert list(features_frame.columns) == ["date", *FEATURE_NAMES]
    assert not features_frame.isna().any().any()
    assert len(features_frame) > 1000


def test_features_are_causal():
    """Extending the series must not change any earlier feature row."""
    p = SyntheticProvider()
    short = build_features(p.get_daily_bars("TCS", date(2020, 1, 1), date(2021, 12, 31)))
    long = build_features(p.get_daily_bars("TCS", date(2020, 1, 1), date(2022, 12, 31)))
    overlap = long.iloc[: len(short)].reset_index(drop=True)
    pd.testing.assert_frame_equal(short, overlap)


def test_forward_filter_is_causal():
    """The filtered posterior at t must be identical whether or not later data exists."""
    x = np.random.default_rng(0).normal(size=(200, 3))
    means = np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]])
    variances = np.ones((2, 3))
    transmat = np.array([[0.9, 0.1], [0.2, 0.8]])
    start = np.array([0.5, 0.5])

    full = forward_filter(x, means, variances, transmat, start)
    truncated = forward_filter(x[:120], means, variances, transmat, start)
    np.testing.assert_allclose(full[:120], truncated, atol=1e-12)


def test_forward_filter_probabilities_sum_to_one():
    x = np.random.default_rng(1).normal(size=(50, 3))
    probs = forward_filter(x, np.zeros((3, 3)), np.ones((3, 3)), np.full((3, 3), 1 / 3), np.full(3, 1 / 3))
    np.testing.assert_allclose(probs.sum(axis=1), 1.0, atol=1e-9)


def test_labels_are_descriptive_not_id_based():
    means = np.array([[-1.0, 0.0, 0.0, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0, 0.0]])
    scaler_mean = np.zeros(5)
    scaler_scale = np.ones(5)
    labels = label_states(means, scaler_mean, scaler_scale)
    assert labels[1].startswith("Bullish")
    assert not labels[0].startswith("Bullish")


def test_state_matching_handles_permutation():
    previous = np.array([[0.0, 0.0], [5.0, 5.0]])
    permuted = np.array([[5.1, 5.1], [0.1, 0.1]])
    mapping = match_states(previous, permuted)
    assert mapping == {0: 1, 1: 0}


def test_fit_persists_a_versioned_model(regime):
    model = regime.fit("NIFTY50", date(2019, 1, 1), date(2023, 12, 31), n_states=3)
    assert model.n_states == 3
    assert model.model_id.startswith("hmm-nifty50-3s")
    assert len(model.means) == 3
    reloaded = regime.load("NIFTY50")
    assert reloaded is not None and reloaded.model_id == model.model_id


def test_infer_returns_the_guide_contract(regime):
    model = regime.fit("NIFTY50", date(2019, 1, 1), date(2023, 12, 31), n_states=3)
    ev = regime.infer("NIFTY50")

    d = ev.data
    assert ev.kind == "regime"
    assert d["inference_mode"] == "causal_filter"
    assert d["model_id"] == model.model_id
    assert d["state_label"] in {s["label"] for s in d["states"]}
    assert abs(sum(d["probabilities"].values()) - 1.0) < 1e-6
    assert abs(sum(d["transition_probabilities"].values()) - 1.0) < 1e-6
    assert d["feature_snapshot"].keys() == set(FEATURE_NAMES)
    assert any("not forecasts" in lim for lim in ev.provenance.limitations)


def test_infer_refuses_a_model_trained_after_as_of(regime):
    regime.fit("INFY", date(2019, 1, 1), date(2023, 12, 31), n_states=2)
    with pytest.raises(RegimeUnavailable, match="trained through"):
        regime.infer("INFY", as_of=date(2022, 6, 1))


def test_infer_refuses_auto_fit_for_a_past_date(regime):
    with pytest.raises(RegimeUnavailable):
        regime.infer("HDFCBANK", as_of=date(2022, 1, 1))


def test_conditional_statistics_cover_states(regime):
    regime.fit("TCS", date(2019, 1, 1), date(2023, 12, 31), n_states=3)
    stats = regime.conditional_statistics("TCS")
    assert set(stats) == {"0", "1", "2"}
    assert sum(v.get("observations", 0) for v in stats.values()) > 500
