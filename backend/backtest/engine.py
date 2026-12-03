"""First-party event-driven backtester.

Why not a library: the two obvious choices are AGPL-3.0 (`backtesting.py`) and
Apache-2.0 + Commons Clause (`vectorbt`). Neither can ship in this product, so
the engine is ours (ADR 0001). That also means fill semantics are explicit.

Execution contract:
  * a signal computed from the close at day t is decided at that close;
  * it executes at the **open of day t+1** -- never at the same close;
  * costs and slippage are charged on the traded fraction at the open;
  * returns are decomposed overnight (close t-1 -> open t) and intraday
    (open t -> close t), so the fill timing actually affects the P&L.

Any strategy result that does not carry costs, fill timing and a data window is
not a result.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class BacktestConfig:
    initial_capital: float = 1_000_000.0
    cost_bps: float = 10.0
    slippage_bps: float = 5.0
    benchmark: str = "NIFTY50"

    @property
    def friction(self) -> float:
        return (self.cost_bps + self.slippage_bps) / 10_000.0


@dataclass
class BacktestResult:
    dates: list[str]
    equity: list[float]
    metrics: dict
    trades: int
    config: dict = field(default_factory=dict)
    limitations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "dates": self.dates,
            "equity": self.equity,
            "metrics": self.metrics,
            "trades": self.trades,
            "config": self.config,
            "limitations": self.limitations,
        }


def _max_drawdown(equity: np.ndarray) -> float:
    peak = np.maximum.accumulate(equity)
    return float((equity / peak - 1).min()) if len(equity) else 0.0


def run_backtest(
    bars: pd.DataFrame,
    signal: pd.Series,
    config: BacktestConfig | None = None,
) -> BacktestResult:
    """Run one pass. ``signal`` is the target position at each close (0..1)."""
    config = config or BacktestConfig()
    if len(bars) < 3:
        raise ValueError("need at least 3 bars")

    frame = bars.reset_index(drop=True)
    close = frame["close"].to_numpy(dtype="float64")
    open_ = frame["open"].to_numpy(dtype="float64")
    dates = [str(d) for d in frame["date"].tolist()]

    target = signal.reset_index(drop=True).astype("float64").clip(0.0, 1.0).to_numpy()
    target = np.nan_to_num(target, nan=0.0)

    # Position held during day t was decided at the previous close.
    pos = np.concatenate([[0.0], target[:-1]])

    # Day t splits into: the gap (held overnight by yesterday's position) and
    # the intraday move (held by today's position). Using pos[t] for the gap
    # would let a signal decided at close t capture close t -> open t+1, which
    # is the exact look-ahead this engine exists to prevent.
    overnight = np.zeros(len(close))
    overnight[1:] = pos[:-1] * (open_[1:] / close[:-1] - 1.0)
    intraday = pos * (close / open_ - 1.0)

    delta = np.diff(np.concatenate([[0.0], pos]))
    costs = np.abs(delta) * config.friction

    net = overnight + intraday - costs
    equity = config.initial_capital * np.cumprod(1.0 + net)

    n = len(net)
    total_return = float(equity[-1] / config.initial_capital - 1.0)
    ann_return = float((1.0 + total_return) ** (252.0 / max(n, 1)) - 1.0)
    vol = float(np.std(net, ddof=1) * np.sqrt(252)) if n > 2 else 0.0
    sharpe = float(np.mean(net) * 252 / vol) if vol > 0 else 0.0

    active = pos > 0
    hit_rate = float((net[active] > 0).mean()) if active.any() else None

    metrics = {
        "total_return": round(total_return, 6),
        "cagr": round(ann_return, 6),
        "ann_volatility": round(vol, 6),
        "sharpe": round(sharpe, 4),
        "max_drawdown": round(_max_drawdown(equity), 6),
        "exposure": round(float(pos.mean()), 4),
        "turnover": round(float(np.abs(delta).sum()), 4),
        "trades": int((np.abs(delta) > 1e-9).sum()),
        "hit_rate": None if hit_rate is None else round(hit_rate, 4),
        "final_equity": round(float(equity[-1]), 2),
        "sessions": n,
    }

    return BacktestResult(
        dates=dates,
        equity=[round(float(v), 2) for v in equity],
        metrics=metrics,
        trades=metrics["trades"],
        config={
            "initial_capital": config.initial_capital,
            "cost_bps": config.cost_bps,
            "slippage_bps": config.slippage_bps,
            "execution": "signal at close t, fill at open t+1",
        },
        limitations=[
            "no taxes, exchange charges or borrow costs",
            "fills assume the full size trades at the open",
            "single instrument; no portfolio-level constraints",
            "survivorship bias if the universe is current-constituent only",
        ],
    )


def walk_forward(
    bars: pd.DataFrame,
    param_sets: list[dict],
    strategy_fn,
    *,
    folds: int = 3,
    config: BacktestConfig | None = None,
) -> dict:
    """Anchored walk-forward: pick parameters on each train window, evaluate on the next.

    This is the minimum honest validation. It does not make overfitting
    impossible; it makes it visible.
    """
    config = config or BacktestConfig()
    n = len(bars)
    if folds < 1 or n < (folds + 1) * 60:
        raise ValueError("not enough history for the requested number of folds")

    size = n // (folds + 1)
    results = []
    oos_returns: list[float] = []

    for fold in range(folds):
        train_end = size * (fold + 1)
        test_end = size * (fold + 2) if fold < folds - 1 else n
        train = bars.iloc[:train_end].reset_index(drop=True)
        test = bars.iloc[train_end:test_end].reset_index(drop=True)
        if len(test) < 20:
            continue

        best = None
        for params in param_sets:
            try:
                sig = strategy_fn(train, **params)
                res = run_backtest(train, sig, config)
            except ValueError:
                continue
            score = res.metrics["sharpe"]
            if best is None or score > best[0]:
                best = (score, params)

        if best is None:
            continue
        params = best[1]
        # Warm up the test window with the tail of the training set so the
        # strategy has its lookback available without refitting.
        warm = bars.iloc[max(0, train_end - 80) : test_end].reset_index(drop=True)
        sig = strategy_fn(warm, **params)
        res = run_backtest(warm, sig, config)
        split = max(0, len(warm) - len(test))
        if split > 0:
            base = res.equity[split]
            res.metrics["test_total_return"] = round(res.equity[-1] / base - 1.0, 6)
        else:
            res.metrics["test_total_return"] = res.metrics["total_return"]
        oos_returns.append(res.metrics["test_total_return"])

        results.append(
            {
                "fold": fold + 1,
                "train": f"{warm['date'].iloc[0]}..{warm['date'].iloc[split - 1] if split else warm['date'].iloc[-1]}",
                "test": f"{test['date'].iloc[0]}..{test['date'].iloc[-1]}",
                "selected_params": params,
                "train_sharpe": round(float(best[0]), 4),
                "test_total_return": res.metrics["test_total_return"],
                "test_sharpe": res.metrics["sharpe"],
            }
        )

    if not results:
        raise ValueError("walk-forward produced no folds")

    return {
        "folds": results,
        "oos_mean_return": round(float(np.mean(oos_returns)), 6),
        "oos_positive_folds": int(sum(1 for r in oos_returns if r > 0)),
        "n_folds": len(results),
        "verdict": (
            "inconclusive"
            if len(oos_returns) < 3
            else "positive_oos"
            if np.mean(oos_returns) > 0 and sum(r > 0 for r in oos_returns) > len(oos_returns) / 2
            else "failed_oos"
        ),
    }
