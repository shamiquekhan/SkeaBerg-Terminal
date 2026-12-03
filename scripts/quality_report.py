"""Data-quality report across the stored universe.

This is Phase 1's deliverable: a document that says, per instrument, how many
bars exist, which sessions are missing, and whether anything is structurally
wrong. It never repairs data -- it reports.
"""

from __future__ import annotations

import argparse
import json
from datetime import date

from backend.core.config import settings
from backend.data import universe
from backend.data.storage import BarStore, root_for_provider
from backend.services.market import MarketService


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate stored bars and report")
    parser.add_argument("--symbols", default="", help="comma-separated; default is the full universe")
    parser.add_argument("--json", default="artifacts/data_quality.json")
    parser.add_argument("--only-problems", action="store_true")
    args = parser.parse_args()

    store = BarStore(root_for_provider(settings().provider))
    svc = MarketService(store=store)
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    if not symbols:
        symbols = [e.symbol for e in universe.UNIVERSE]

    rows = []
    for symbol in symbols:
        if not store.has(symbol):
            continue
        report = svc.quality(symbol)
        rows.append(report)

    problems = [r for r in rows if not r["ok"] or r["warnings"]]
    print(f"{'SYMBOL':<14}{'ROWS':>7}  {'OK':<4} FLAGS")
    for r in rows:
        if args.only_problems and r not in problems:
            continue
        flags = ", ".join(r["flags"]) or "-"
        print(f"{r['symbol']:<14}{r['rows']:>7}  {'yes' if r['ok'] else 'NO':<4} {flags}")

    summary = {
        "generated_at": date.today().isoformat(),
        "provider": settings().provider,
        "instruments": len(rows),
        "critical": sum(1 for r in rows if not r["ok"]),
        "with_warnings": sum(1 for r in rows if r["warnings"]),
        "holiday_list_loaded": svc.calendar.has_holiday_list,
        "corporate_actions_recorded": len(svc.actions.load()),
        "results": rows,
    }
    from pathlib import Path

    out = Path(args.json)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2))
    print(
        f"\n{len(rows)} instruments · {summary['critical']} critical · "
        f"{summary['with_warnings']} with warnings · report -> {out}"
    )
    return 1 if summary["critical"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
