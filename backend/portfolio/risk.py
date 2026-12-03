"""Portfolio risk analytics.

Explicit assumptions, because a risk number without them is a decoration:

  * weights are marked at the last close on or before ``as_of``;
  * the return series is a *daily-rebalanced* weighted return, not a
    buy-and-hold path -- a real portfolio drifts, which the limitations say;
  * VaR is historical (empirical quantile), not parametric and not Monte Carlo;
  * stress scenarios are assumptions, not forecasts.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd

from backend.evidence.envelope import Evidence, Provenance, utcnow
from backend.portfolio.holdings import Portfolio
from backend.services.market import MarketService


class PortfolioError(ValueError):
    pass


def build_positions(
    market: MarketService, portfolio: Portfolio, as_of: date
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (positions, close_matrix). Closes are aligned on common dates."""
    rows: list[dict[str, Any]] = []
    series: dict[str, pd.Series] = {}

    for holding in portfolio.holdings:
        quote = market.quote(holding.symbol, as_of=as_of)
        price = float(quote.data["last"])
        bars = market.bars(holding.symbol, as_of - timedelta(days=400), as_of)
        frame = pd.DataFrame(bars.data["bars"])
        frame["date"] = pd.to_datetime(frame["date"]).dt.date
        series[holding.symbol] = frame.set_index("date")["close"].astype("float64")

        rows.append(
            {
                "symbol": holding.symbol,
                "quantity": holding.quantity,
                "price": price,
                "market_value": round(price * holding.quantity, 2),
                "sector": holding.sector,
                "cost_basis": holding.cost_basis,
                "source": quote.provenance.source,
                "as_of": quote.data["date"],
            }
        )

    positions = pd.DataFrame(rows)
    closes = pd.DataFrame(series).sort_index().dropna(how="all")
    return positions, closes


def _returns(closes: pd.DataFrame) -> pd.Series:
    rets = closes.pct_change().dropna(how="all").fillna(0.0)
    return rets


def _beta(port: pd.Series, bench: pd.Series) -> float | None:
    aligned = pd.concat([port, bench], axis=1).dropna()
    if len(aligned) < 30:
        return None
    cov = aligned.cov().iloc[0, 1]
    var = aligned.iloc[:, 1].var()
    return None if var == 0 else round(float(cov / var), 4)


def _var_cvar(returns: pd.Series, confidence: float = 0.95) -> tuple[float | None, float | None]:
    if returns.empty:
        return None, None
    alpha = 1 - confidence
    var = -float(np.quantile(returns, alpha))
    tail = returns[returns <= -var]
    cvar = -float(tail.mean()) if not tail.empty else var
    return round(var, 6), round(cvar, 6)


def analyse(
    market: MarketService,
    portfolio: Portfolio,
    as_of: date,
    *,
    benchmark: str | None = None,
    lookback_days: int = 252,
) -> Evidence:
    benchmark = benchmark or portfolio.benchmark
    positions, closes = build_positions(market, portfolio, as_of)
    if closes.empty:
        raise PortfolioError("no price history for these holdings")

    closes = closes.tail(lookback_days + 1)
    values = positions.set_index("symbol")["market_value"]
    investable = float(values.sum()) + portfolio.cash
    if investable <= 0:
        raise PortfolioError("portfolio has no value")

    weights = (values / investable).to_dict()
    cash_weight = round(portfolio.cash / investable, 6)

    rets = _returns(closes)
    weighted = sum(rets[sym] * w for sym, w in weights.items() if sym in rets.columns)
    weighted = weighted.dropna()

    bench_bars = market.bars(benchmark, as_of - timedelta(days=lookback_days * 2), as_of)
    bench_frame = pd.DataFrame(bench_bars.data["bars"])
    bench_frame["date"] = pd.to_datetime(bench_frame["date"]).dt.date
    bench_rets = bench_frame.set_index("date")["close"].astype("float64").pct_change().dropna()

    equity = (1 + weighted).cumprod()
    drawdown = equity / equity.cummax() - 1
    ann_vol = float(weighted.std() * np.sqrt(252)) if len(weighted) > 2 else None
    ann_ret = float((1 + weighted.mean()) ** 252 - 1) if len(weighted) > 2 else None
    sharpe = None
    if ann_vol:
        sharpe = round(float((weighted.mean() * 252) / ann_vol), 4)

    var95, cvar95 = _var_cvar(weighted)

    sector_exposure: dict[str, float] = {}
    for _, row in positions.iterrows():
        sector_exposure[row["sector"]] = round(
            sector_exposure.get(row["sector"], 0.0) + row["market_value"] / investable, 6
        )

    concentration_hhi = round(float(sum(w**2 for w in weights.values())), 6)
    top5 = round(float(positions.nlargest(5, "market_value")["market_value"].sum() / investable), 6)

    scenarios = {}
    for name, shock in {
        "broad market -10%": -0.10,
        "sector shock -15%": -0.15,
        "volatility spike -7.5%": -0.075,
    }.items():
        scenarios[name] = round(float(values.sum() * shock), 2)

    data = {
        "name": portfolio.name,
        "as_of": str(as_of),
        "currency": "INR",
        "investable_value": round(investable, 2),
        "cash": round(portfolio.cash, 2),
        "cash_weight": cash_weight,
        "holdings": positions.to_dict(orient="records"),
        "weights": {k: round(v, 6) for k, v in weights.items()},
        "sector_exposure": dict(sorted(sector_exposure.items(), key=lambda kv: -kv[1])),
        "concentration_hhi": concentration_hhi,
        "top5_share": top5,
        "ann_return": None if ann_ret is None else round(ann_ret, 6),
        "ann_volatility": None if ann_vol is None else round(ann_vol, 6),
        "sharpe": sharpe,
        "max_drawdown": round(float(drawdown.min()), 6) if not drawdown.empty else None,
        "var_95_daily": var95,
        "cvar_95_daily": cvar95,
        "beta_vs_benchmark": _beta(weighted, bench_rets),
        "benchmark": benchmark,
        "observations": int(len(weighted)),
        "stress_scenarios": scenarios,
    }

    provenance = Provenance(
        source="portfolio:risk-v1",
        source_ref=f"holdings:{portfolio.name}",
        as_of=utcnow(),
        quality=["VALID"],
        limitations=[
            "weights are held constant across the window (daily rebalance assumption)",
            "VaR is historical and daily; it is not a maximum loss",
            "stress scenarios are assumptions, not forecasts",
            "cash is included in weights but earns no return here",
            "no transaction costs, taxes or corporate actions in the risk series",
        ],
    )
    key = f"risk:{portfolio.name}:{as_of}:{len(portfolio.holdings)}:{data['investable_value']}"
    return Evidence.mint(kind="risk", data=data, provenance=provenance, key=key)
