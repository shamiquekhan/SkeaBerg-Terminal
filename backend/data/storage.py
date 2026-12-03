"""Parquet store with DuckDB queries.

One file per symbol under data/processed/bars. Parquet+DuckDB is chosen over a
row store deliberately: a 10-year, 500-instrument scan stays sub-second and the
files are diffable, copyable research artifacts (guide SS4.2).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

from backend.core.config import settings
from backend.data.providers.base import BAR_COLUMNS


def root_for_provider(provider: str) -> Path:
    """Provider-specific store root, so real/raw sources never mix.

    NSE bhavcopy keeps the historical default path (``data/processed/bars``).
    Anything else gets its own directory, because Yahoo history is already
    split-adjusted and must not be read back as exchange-raw bars.
    """
    name = (provider or "nse_bhavcopy").strip().lower()
    if name in {"nse_bhavcopy", ""}:
        return settings().bars_dir
    return settings().bars_dir.parent / f"bars_{name}"


class BarStore:
    def __init__(self, root: Path | str | None = None) -> None:
        self.root = Path(root) if root is not None else settings().bars_dir
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, symbol: str) -> Path:
        return self.root / f"{symbol.strip().upper()}.parquet"

    def has(self, symbol: str) -> bool:
        p = self.path(symbol)
        return p.exists() and p.stat().st_size > 0

    def write(self, df: pd.DataFrame) -> int:
        """Upsert bars. New rows win on (symbol, date) collision."""
        if df.empty:
            return 0
        missing = set(BAR_COLUMNS) - set(df.columns)
        if missing:
            raise ValueError(f"bars missing columns: {sorted(missing)}")

        written = 0
        for symbol, chunk in df.groupby("symbol"):
            target = self.path(str(symbol))
            incoming = chunk[BAR_COLUMNS].copy()
            if target.exists():
                existing = pd.read_parquet(target)
                merged = pd.concat([existing, incoming], ignore_index=True)
            else:
                merged = incoming
            merged = (
                merged.drop_duplicates(subset=["date"], keep="last")
                .sort_values("date")
                .reset_index(drop=True)
            )
            merged.to_parquet(target, index=False)
            written += len(incoming)
        return written

    def read(self, symbol: str, start: date | None = None, end: date | None = None) -> pd.DataFrame:
        symbol = symbol.strip().upper()
        if not self.has(symbol):
            return pd.DataFrame(columns=BAR_COLUMNS)

        sql = "SELECT * FROM read_parquet(?) WHERE 1=1"
        params: list[object] = [str(self.path(symbol))]
        if start is not None:
            sql += " AND date >= ?"
            params.append(start)
        if end is not None:
            sql += " AND date <= ?"
            params.append(end)
        sql += " ORDER BY date"

        with duckdb.connect() as con:
            df = con.execute(sql, params).df()
        if df.empty:
            return pd.DataFrame(columns=BAR_COLUMNS)
        # DuckDB hands back numpy datetime64; the rest of the app speaks datetime.date.
        df["date"] = pd.to_datetime(df["date"]).dt.date
        return df[BAR_COLUMNS]

    def coverage(self, symbol: str) -> tuple[date | None, date | None, int]:
        df = self.read(symbol)
        if df.empty:
            return None, None, 0
        return df["date"].iloc[0], df["date"].iloc[-1], len(df)

    def symbols(self) -> list[str]:
        return sorted(p.stem for p in self.root.glob("*.parquet"))
