"""Provider contract.

Everything above this layer speaks this interface. Provider response shapes must
not leak into services, tools or the API (GUIDE_2 SS6.1).
"""

from __future__ import annotations

from datetime import date
from typing import Protocol

import pandas as pd

BAR_COLUMNS = [
    "symbol",
    "date",
    "open",
    "high",
    "low",
    "close",
    "volume",
]


class MarketDataProvider(Protocol):
    name: str
    # Providers whose history is already split-adjusted (Yahoo) set this True,
    # so the service does not apply the local action factors twice.
    prices_are_split_adjusted: bool

    def get_daily_bars(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        """Return a DataFrame with BAR_COLUMNS, sorted ascending by date.

        Rows are exchange trading days in IST. Missing sessions are absent, never
        zero-filled. Adjustment is the provider's documented policy.
        """
        ...


class LiveQuoteProvider(Protocol):
    """Optional live overlay; a provider may implement history, live, or both."""

    name: str

    def get_live_quote(self, symbol: str) -> dict:
        """Return normalized last/open/high/low/volume/previous_close/change/timestamp."""
        ...

    def get_intraday_bars(self, symbol: str, *, period: str, interval: str) -> pd.DataFrame:
        """Return INTRADAY_COLUMNS with timezone-aware timestamps."""
        ...


def empty_bars() -> pd.DataFrame:
    return pd.DataFrame(columns=BAR_COLUMNS)
