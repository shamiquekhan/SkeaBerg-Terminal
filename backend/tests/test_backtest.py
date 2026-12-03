from datetime import date

import numpy as np
import pandas as pd
import pytest

from backend.backtest.engine import BacktestConfig, run_backtest, walk_forward
from backend.backtest.strategies import build, random_signal, sma_crossover
from backend.data.providers.synthetic import SyntheticProvider


@pytest.fixture(scope="module")
def bars():
    df = SyntheticProvider().get_daily_bars("NIFTY50", date(2021, 1, 1), date(2024, 12, 31))
    return df.reset_index(drop=True)


def test_always_in_tracks_buy_and_hold_minus_friction(bars):
    """Entry is at the open of day 1, so compare against the same basis."""
    signal = pd.Series(1.0, index=bars.index)
    config = BacktestConfig(cost_bps=10, slippage_bps=5)
    res = run_backtest(bars, signal, config)

    bh_from_open = bars["close"].iloc[-1] / bars["open"].iloc[1] - 1
    assert res.metrics["total_return"] == pytest.approx(bh_from_open - config.friction, abs=0.01)
    assert res.metrics["exposure"] > 0.99


def test_first_day_has_no_position(bars):
    """A signal at the first close cannot be held on the first day."""
    res = run_backtest(bars, pd.Series(1.0, index=bars.index), BacktestConfig())
    assert res.equity[0] == pytest.approx(BacktestConfig().initial_capital)


def test_engine_has_no_lookahead(bars):
    """Rewriting future prices must not change any past equity value."""
    signal = pd.Series(1.0, index=bars.index)
    base = run_backtest(bars, signal, BacktestConfig())

    tampered = bars.copy()
    cut = len(tampered) - 50
    wobble = 1.0 + 0.06 * np.sin(np.arange(50))
    tampered.loc[cut:, ["open", "high", "low", "close"]] = (
        tampered.loc[cut:, ["open", "high", "low", "close"]].to_numpy() * wobble[:, None]
    )
    after = run_backtest(tampered, signal, BacktestConfig())

    assert base.equity[:cut] == pytest.approx(after.equity[:cut], rel=1e-9)
    assert base.equity[-1] != pytest.approx(after.equity[-1], rel=1e-6)


def test_random_signal_has_no_edge(bars):
    """The negative control: a meaningless strategy must not beat buy-and-hold."""
    rng = random_signal(bars, seed=42)
    config = BacktestConfig(cost_bps=10, slippage_bps=5)
    rand = run_backtest(bars, rng, config)

    always_in = run_backtest(bars, pd.Series(1.0, index=bars.index), config)
    assert rand.metrics["final_equity"] < always_in.metrics["final_equity"]
    assert rand.metrics["turnover"] > 5


def test_strategies_are_causal(bars):
    """A strategy's signal at t must not change when later bars are appended."""
    full = sma_crossover(bars, 20, 60)
    prefix = sma_crossover(bars.iloc[:800].copy(), 20, 60)
    pd.testing.assert_series_equal(prefix, full.iloc[:800], check_names=False)


def test_strategy_registry_dispatch(bars):
    assert build({"name": "momentum", "params": {"lookback": 40}}, bars).isin([0.0, 1.0]).all()
    with pytest.raises(ValueError):
        build({"name": "magic"}, bars)


def test_walk_forward_reports_folds_and_verdict(bars):
    out = walk_forward(
        bars,
        [{"fast": 10, "slow": 40}, {"fast": 20, "slow": 60}],
        sma_crossover,
        folds=3,
        config=BacktestConfig(cost_bps=10, slippage_bps=5),
    )
    assert out["n_folds"] == 3
    assert out["verdict"] in {"positive_oos", "failed_oos", "inconclusive"}
    assert len(out["folds"]) == 3
    assert all("selected_params" in f for f in out["folds"])


def test_insufficient_history_is_refused(bars):
    with pytest.raises(ValueError):
        walk_forward(bars.iloc[:100], [{"fast": 10, "slow": 40}], sma_crossover, folds=3)
