"""Fetch real NSE corporate actions into ``data/reference/corporate_actions.csv``.

Why a script and not a request handler: the archive/API is rate-limited, the
result changes historical prices, and it belongs in a reviewable batch step.
Re-running is idempotent: rows sourced from NSE are replaced, hand-recorded rows
(``source != nse_corporate_actions``) are preserved.

Usage:
    python -m scripts.ingest_corporate_actions --write
    python -m scripts.ingest_corporate_actions --years 3 --write
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date, timedelta
from pathlib import Path

from backend.core.config import settings
from backend.core.http import read_url
from backend.data import universe
from backend.data.corporate_actions_nse import SOURCE, parse_actions
from backend.data.corporate_actions_store import COLUMNS
from backend.domain.corporate_actions import CorporateAction

API = "https://www.nseindia.com/api/corporates-corporateActions"
_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def fetch(start: date, end: date) -> list[dict]:
    """Fetch one date range. NSE returns a JSON array of event rows."""
    url = (
        f"{API}?index=equities&from_date={start:%d-%m-%Y}&to_date={end:%d-%m-%Y}"
    )
    payload = read_url(
        url,
        headers={
            "User-Agent": _UA,
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-actions",
        },
        timeout=45,
    )
    try:
        rows = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise RuntimeError("NSE returned non-JSON (likely a bot challenge); retry later") from exc
    if not isinstance(rows, list):
        raise RuntimeError("NSE returned an unexpected corporate-actions payload")
    return rows


def fetch_years(years: int, end: date) -> list[dict]:
    """Fetch in yearly slices so one bad/oversized range cannot lose the run."""
    start = end - timedelta(days=365 * years)
    rows: list[dict] = []
    cursor = start
    while cursor <= end:
        chunk_end = min(end, cursor + timedelta(days=364))
        try:
            batch = fetch(cursor, chunk_end)
            rows.extend(batch)
            print(f"  {cursor}..{chunk_end}: {len(batch)} rows")
        except Exception as exc:  # noqa: BLE001 - report and continue the remaining slices
            print(f"  {cursor}..{chunk_end}: FAILED: {exc}")
        cursor = chunk_end + timedelta(days=1)
    return rows


def merge(existing_path: Path, actions: list[CorporateAction]) -> list[CorporateAction]:
    """Replace NSE-sourced rows, keep manual rows, then sort deterministically."""
    kept: list[CorporateAction] = []
    if existing_path.exists():
        with existing_path.open(newline="") as fh:
            for row in csv.DictReader(fh):
                try:
                    if (row.get("source") or "").strip() == SOURCE:
                        continue
                    kept.append(
                        CorporateAction(
                            symbol=(row.get("symbol") or "").strip().upper(),
                            ex_date=date.fromisoformat((row.get("ex_date") or "").strip()),
                            action_type=(row.get("action_type") or "").strip().lower(),  # type: ignore[arg-type]
                            ratio=float(row["ratio"]) if row.get("ratio") else None,
                            amount=float(row["amount"]) if row.get("amount") else None,
                            source=(row.get("source") or "manual").strip(),
                            source_ref=(row.get("source_ref") or None),
                        )
                    )
                except (ValueError, TypeError, KeyError):
                    continue

    merged = kept + actions
    deduped: dict[tuple, CorporateAction] = {}
    for action in merged:
        deduped[(action.symbol, action.ex_date, action.action_type)] = action
    return sorted(deduped.values(), key=lambda a: (a.symbol, a.ex_date, a.action_type))


def write(path: Path, actions: list[CorporateAction]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        for action in actions:
            writer.writerow(
                {
                    "symbol": action.symbol,
                    "ex_date": action.ex_date.isoformat(),
                    "action_type": action.action_type,
                    "ratio": "" if action.ratio is None else action.ratio,
                    "amount": "" if action.amount is None else action.amount,
                    "source": action.source,
                    "source_ref": action.source_ref or "",
                }
            )


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest real NSE corporate actions")
    parser.add_argument("--years", type=int, default=3)
    parser.add_argument("--end", default=date.today().isoformat())
    parser.add_argument("--start", default="")
    parser.add_argument(
        "--symbols", default="", help="comma-separated; default is the instrument master"
    )
    parser.add_argument(
        "--write", action="store_true", help="merge into data/reference/corporate_actions.csv"
    )
    args = parser.parse_args()

    end = date.fromisoformat(args.end)
    rows = fetch_years(args.years, end) if not args.start else fetch(
        date.fromisoformat(args.start), end
    )

    symbols = {s.strip().upper() for s in args.symbols.split(",") if s.strip()}
    if not symbols:
        symbols = {e.symbol for e in universe.UNIVERSE}

    actions = parse_actions(rows, symbols=symbols)
    price_actions = [a for a in actions if a.action_type in {"split", "bonus"}]

    print(f"\nparsed {len(actions)} actions ({len(price_actions)} split/bonus)")
    for action in actions:
        detail = (
            f"ratio={action.ratio:g}"
            if action.action_type in {"split", "bonus"}
            else f"amount=₹{action.amount:g}"
        )
        print(f"  {action.symbol:<12} {action.ex_date}  {action.action_type:<8} {detail}")

    if not actions:
        print("nothing parsed; refusing to write an empty file")
        return 1

    if args.write:
        path = settings().data_dir / "reference" / "corporate_actions.csv"
        merged = merge(path, actions)
        write(path, merged)
        print(f"\nwrote {len(merged)} actions -> {path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
