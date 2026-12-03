"""Offline synthetic provider.

Why this exists: the whole test suite and the UI must run with no network and no
market-data entitlements. It is explicitly labelled ``ESTIMATED`` in provenance
so it can never be mistaken for real prices.

The series is generated once from a fixed seed for a fixed horizon, then sliced.
That gives two properties the tests rely on:
  * determinism -- same symbol, same bar, every process, every day;
  * causality -- adding data after t cannot change the bar at t.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from backend.data.providers.base import BAR_COLUMNS, empty_bars

IST = ZoneInfo("Asia/Kolkata")

# Fixed generation window. Slicing from a fixed series is what makes the provider
# causal and reproducible across calls.
_ORIGIN = date(2015, 1, 1)
_HORIZON = date(2026, 12, 31)


class SyntheticProvider:
    name = "synthetic"

    def __init__(self, seed: str = "skeaberg-v1") -> None:
        self.seed = seed
        self._cache: dict[str, pd.DataFrame] = {}

    def _symbol_seed(self, symbol: str) -> int:
        digest = hashlib.blake2b(f"{self.seed}:{symbol}".encode(), digest_size=4).digest()
        return int.from_bytes(digest, "big")

    def _full_series(self, symbol: str) -> pd.DataFrame:
        if symbol in self._cache:
            return self._cache[symbol]

        rng = np.random.default_rng(self._symbol_seed(symbol))

        days = pd.bdate_range(_ORIGIN, _HORIZON, tz=None)
        n = len(days)

        # Plausible per-symbol parameters; index proxies get lower vol.
        is_index = symbol.startswith("NIFTY") or symbol == "SENSEX"
        base = 18_000.0 + (self._symbol_seed(symbol) % 4_000) if is_index else (
            120.0 + (self._symbol_seed(symbol) % 3_800)
        )
        vol = 0.008 if is_index else 0.010 + (self._symbol_seed(symbol) % 9) / 1000
        drift = 0.00035 if is_index else 0.00045

        # Regime-ish volatility clustering so charts and vol features are not flat.
        shocks = rng.standard_normal(n)
        vol_state = np.ones(n)
        for i in range(1, n):
            vol_state[i] = 0.97 * vol_state[i - 1] + 0.03 * (1.0 + 0.6 * abs(shocks[i - 1]))

        rets = drift + vol * vol_state * shocks
        close = base * np.exp(np.cumsum(rets))

        open_ = close * (1 + rng.normal(0, 0.002, n))
        high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.004, n)))
        low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.004, n)))
        volume = np.round(rng.lognormal(13.2, 0.45, n)).astype("int64")

        df = pd.DataFrame(
            {
                "symbol": symbol,
                "date": days.date,
                "open": open_.round(2),
                "high": high.round(2),
                "low": low.round(2),
                "close": close.round(2),
                "volume": volume,
            }
        )
        self._cache[symbol] = df
        return df

    def get_daily_bars(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        if start > end:
            raise ValueError("start must be on or before end")
        full = self._full_series(symbol)
        mask = (full["date"] >= start) & (full["date"] <= end)
        out = full.loc[mask, BAR_COLUMNS].reset_index(drop=True)
        return out if not out.empty else empty_bars()

    def as_of_time(self, d: date) -> datetime:
        """Synthetic EOD availability: 18:30 IST on the trading date."""
        return datetime.combine(d, time(18, 30), tzinfo=IST)
