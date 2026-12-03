"""Populate the local bar store.

Usage:
    python -m scripts.bootstrap_data --years 10
    SKEABERG_PROVIDER=nse_bhavcopy python -m scripts.bootstrap_data --years 1 --symbols RELIANCE,INFY

Long historical windows are *not* something you run inside a request handler.
For the NSE provider this script is deliberately slow and polite: one day at a
time, cached, with backoff.
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta

from backend.core.config import settings
from backend.data import universe
from backend.data.providers.nse_bhavcopy import NseBhavcopyProvider
from backend.data.providers.synthetic import SyntheticProvider
from backend.data.providers.yfinance import YFinanceProvider
from backend.data.storage import BarStore, root_for_provider


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch daily bars into the local store")
    parser.add_argument("--years", type=int, default=10)
    parser.add_argument("--symbols", default="", help="comma-separated; default is the full universe")
    parser.add_argument("--end", default=date.today().isoformat())
    args = parser.parse_args()

    end = date.fromisoformat(args.end)
    start = end - timedelta(days=365 * args.years)
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    if not symbols:
        symbols = [e.symbol for e in universe.UNIVERSE]

    store = BarStore(root_for_provider(settings().provider))
    provider_name = settings().provider
    print(f"provider={provider_name} window={start}..{end} symbols={len(symbols)}")

    if provider_name == "nse_bhavcopy":
        # One calendar pass, every requested symbol at once. Indices come from the
        # NSE index-close archive; SENSEX is a BSE index and is not available here.
        provider = NseBhavcopyProvider()

        holidays = provider.get_holidays(list(range(start.year, end.year + 1)))
        if holidays:
            ref = settings().data_dir / "reference" / "holidays.csv"
            ref.parent.mkdir(parents=True, exist_ok=True)
            ref.write_text("date\n" + "\n".join(str(d) for d in holidays) + "\n")
            print(f"calendar: {len(holidays)} NSE trading holidays -> {ref}")

        df = provider.get_range(start, end, symbols=set(symbols))
        if df.empty:
            print("no data fetched")
            return 1
        store.write(df)
        counts = df.groupby("symbol").size().sort_index()
        for symbol, n in counts.items():
            print(f"  {symbol:<12} {n:>5} bars")
        missing = sorted(set(symbols) - set(counts.index))
        if missing:
            print(f"  no rows for: {', '.join(missing)}")
        print(f"\nwrote {len(df)} bars to {store.root}")
        return 0

    if provider_name == "yfinance":
        provider = YFinanceProvider()
        # Yahoo has no exchange calendar; reuse NSE's holiday master so session
        # gaps are not misreported as data defects.
        try:
            holidays = NseBhavcopyProvider().get_holidays(
                list(range(start.year, end.year + 1))
            )
            if holidays:
                ref = settings().data_dir / "reference" / "holidays.csv"
                ref.parent.mkdir(parents=True, exist_ok=True)
                ref.write_text("date\n" + "\n".join(str(d) for d in holidays) + "\n")
                print(f"calendar: {len(holidays)} NSE trading holidays -> {ref}")
        except Exception as exc:  # noqa: BLE001 - calendar is an improvement, not a blocker
            print(f"calendar: unavailable ({exc}); gaps will carry a caveat")
    elif provider_name == "synthetic":
        provider = SyntheticProvider()
    else:
        raise ValueError(
            f"unknown provider: {provider_name}; use nse_bhavcopy, yfinance or synthetic"
        )

    total = 0
    for i, symbol in enumerate(symbols, 1):
        df = provider.get_daily_bars(symbol, start, end)
        if df.empty:
            print(f"  [{i:>3}/{len(symbols)}] {symbol:<12} no data")
            continue
        store.write(df)
        total += len(df)
        print(f"  [{i:>3}/{len(symbols)}] {symbol:<12} {len(df):>5} bars")

    print(f"\nwrote {total} bars to {store.root}")
    return 0 if total else 1


if __name__ == "__main__":
    raise SystemExit(main())
