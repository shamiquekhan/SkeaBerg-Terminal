"""Fit regime models for the universe.

Fitting is explicit so a historical display always has a model that predates its
as-of date. Refitting on every request would silently rewrite history.
"""

from __future__ import annotations

import argparse
from datetime import date

from backend.data import universe
from backend.regime.service import RegimeService
from backend.services.market import MarketService


def main() -> int:
    parser = argparse.ArgumentParser(description="Fit and persist regime models")
    # SENSEX is a BSE index and is absent from the NSE archives, so it is not
    # part of the default fit set until a BSE source is added.
    parser.add_argument("--symbols", default="NIFTY50,NIFTYBANK,NIFTYIT,RELIANCE,INFY,TCS,HDFCBANK")
    parser.add_argument("--start", default="2018-01-01")
    parser.add_argument("--end", default=str(date.today()))
    parser.add_argument("--states", type=int, default=4)
    parser.add_argument("--all", action="store_true", help="fit every instrument in the universe")
    args = parser.parse_args()

    symbols = [e.symbol for e in universe.UNIVERSE] if args.all else [
        s.strip().upper() for s in args.symbols.split(",") if s.strip()
    ]

    service = RegimeService(MarketService())
    start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
    ok = failed = 0

    for symbol in symbols:
        try:
            first = service.market.coverage(symbol)["first"]
            symbol_start = max(start, date.fromisoformat(first)) if first else start
            model = service.fit(symbol, symbol_start, end, n_states=args.states)
            print(f"  {symbol:<12} {model.model_id}  obs={model.n_observations}")
            ok += 1
        except Exception as exc:  # noqa: BLE001 - report and continue
            print(f"  {symbol:<12} FAILED: {exc}")
            failed += 1

    print(f"\n{ok} models fitted, {failed} failed")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
