"""Apply corporate actions to a raw bar series.

Contract:
  * input is never mutated -- the raw series stays the source of truth;
  * ``as_of=None`` back-adjusts with every action in the store (display only);
  * ``as_of=<date>`` applies only actions knowable by that date (research use);
  * volume moves inversely to price, so turnover stays consistent;
  * cash dividends never touch the price series.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from backend.domain.corporate_actions import CorporateAction, cumulative_factor

PRICE_COLUMNS = ("open", "high", "low", "close")


def adjust_bars(
    bars: pd.DataFrame,
    actions: list[CorporateAction],
    *,
    as_of: date | None = None,
) -> pd.DataFrame:
    """Return an adjusted copy of ``bars``.

    Prices before an ex-date are multiplied by the cumulative factor of the
    actions that come after them; volume is divided by the same factor.
    """
    if bars.empty:
        return bars.copy()

    out = bars.copy()
    symbol = str(out["symbol"].iloc[0]) if "symbol" in out.columns else None
    if symbol is None or not actions:
        out["price_factor"] = 1.0
        return out

    factors = [
        cumulative_factor(actions, symbol=symbol, bar_date=d, as_of=as_of)
        for d in out["date"]
    ]
    factor_series = pd.Series(factors, index=out.index, dtype="float64")

    for col in PRICE_COLUMNS:
        if col in out.columns:
            out[col] = (out[col].astype("float64") * factor_series).round(4)

    if "volume" in out.columns:
        # Shares outstanding change with the split; keep traded value comparable.
        out["volume"] = (out["volume"].astype("float64") / factor_series).round(0).astype("int64")

    out["price_factor"] = factor_series.round(8)
    return out


def price_jumps(bars: pd.DataFrame, threshold: float = 0.35) -> list[tuple[date, float]]:
    """Single-session close-to-close moves large enough to suggest an unhandled action."""
    if len(bars) < 2:
        return []
    close = bars["close"].astype("float64")
    rets = close.pct_change()
    dates = bars["date"].tolist()
    return [
        (dates[i], float(r))
        for i, r in enumerate(rets)
        if i > 0 and pd.notna(r) and abs(r) > threshold
    ]
