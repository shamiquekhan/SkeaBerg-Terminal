"""Corporate actions and the price-adjustment rules they imply.

The dangerous part of corporate actions is not the arithmetic, it is *when* the
arithmetic is allowed to happen. A back-adjusted series applies today's split
factor to ten years of history, which means a backtest running in 2019 would
have "known" about a 2024 split. That is look-ahead leakage hiding inside a
cleaned-up chart.

So this module distinguishes three things:

  * raw bars            -- as printed by the exchange
  * back-adjusted bars  -- all known actions applied, for *display only*
  * point-in-time bars  -- only actions with ``ex_date <= as_of`` applied

``adjust`` defaults to point-in-time when ``as_of`` is supplied. Callers that
want display adjustment must ask for it explicitly.

Dividends are deliberately excluded from the price factor. A price-return
series and a total-return series are different objects; mixing them silently
overstates historical returns (GUIDE_2 SS6.4).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

ActionType = Literal["split", "bonus", "dividend", "rights"]


@dataclass(frozen=True)
class CorporateAction:
    symbol: str
    ex_date: date
    action_type: ActionType
    ratio: float | None = None  # split/bonus: shares after per share held before
    amount: float | None = None  # dividend/rights: cash per share, in INR
    source: str = "manual"
    source_ref: str | None = None

    def __post_init__(self) -> None:
        if self.action_type in ("split", "bonus"):
            if self.ratio is None or self.ratio <= 0:
                raise ValueError(f"{self.action_type} requires a positive ratio")
        elif self.action_type in ("dividend", "rights"):
            if self.amount is None or self.amount < 0:
                raise ValueError(f"{self.action_type} requires a non-negative amount")

    @property
    def price_factor(self) -> float | None:
        """Multiplier applied to prices *before* the ex-date.

        A 2:1 split (ratio 2) halves historical prices, so the factor is 1/2.
        Returns None for cash events, which do not adjust a price-return series.
        """
        if self.action_type in ("split", "bonus"):
            assert self.ratio is not None
            return 1.0 / self.ratio
        return None

    @property
    def share_factor(self) -> float | None:
        """Multiplier for share counts / volume: the inverse of the price factor."""
        pf = self.price_factor
        return None if pf is None else 1.0 / pf


def bonus_ratio(new_shares: int, held_shares: int) -> float:
    """Convert an ``a:b`` bonus into a share ratio.

    A 1:2 bonus (one new share for every two held) turns 2 shares into 3, so the
    ratio is 1.5 -- a common source of off-by-one errors.
    """
    if held_shares <= 0 or new_shares < 0:
        raise ValueError("bonus components must be positive")
    return (new_shares + held_shares) / held_shares


def split_ratio(old_face: int, new_face: int) -> float:
    """Convert a face-value split into a share ratio (e.g. 10 -> 2 gives 5.0)."""
    if old_face <= 0 or new_face <= 0:
        raise ValueError("face values must be positive")
    return old_face / new_face


def cumulative_factor(
    actions: list[CorporateAction],
    *,
    symbol: str,
    bar_date: date,
    as_of: date | None,
) -> float:
    """Product of price factors from actions that take effect *after* ``bar_date``.

    ``as_of`` is the knowledge cut-off: actions with ``ex_date > as_of`` have not
    happened yet and must not influence the number.
    """
    factor = 1.0
    for action in actions:
        if action.symbol.upper() != symbol.upper():
            continue
        if action.ex_date <= bar_date:
            continue  # the bar is already post-action
        if as_of is not None and action.ex_date > as_of:
            continue  # not yet knowable at the as-of date
        pf = action.price_factor
        if pf is not None:
            factor *= pf
    return factor
