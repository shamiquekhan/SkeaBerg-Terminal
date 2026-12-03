"""Corporate action store.

Kept as a small CSV rather than a database table because the volume is tiny
(dozens of rows per instrument per decade) and a CSV is reviewable by hand --
which matters when the file changes historical prices.

Columns: symbol, ex_date, action_type, ratio, amount, source, source_ref
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from backend.core.config import settings
from backend.domain.corporate_actions import CorporateAction

COLUMNS = ["symbol", "ex_date", "action_type", "ratio", "amount", "source", "source_ref"]


class CorporateActionStore:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else settings().data_dir / "reference" / "corporate_actions.csv"
        self._cache: list[CorporateAction] | None = None
        self._mtime: float | None = None

    def load(self) -> list[CorporateAction]:
        if not self.path.exists():
            return []
        mtime = self.path.stat().st_mtime
        if self._cache is not None and self._mtime == mtime:
            return self._cache

        actions: list[CorporateAction] = []
        with self.path.open(newline="") as fh:
            for row in csv.DictReader(fh):
                try:
                    actions.append(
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
                    continue  # a malformed row must not poison the whole file
        self._cache = actions
        self._mtime = mtime
        return actions

    def for_symbol(self, symbol: str, *, as_of: date | None = None) -> list[CorporateAction]:
        symbol = symbol.upper()
        actions = [a for a in self.load() if a.symbol == symbol]
        if as_of is not None:
            actions = [a for a in actions if a.ex_date <= as_of]
        return sorted(actions, key=lambda a: a.ex_date)

    def append(self, action: CorporateAction) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new_file = not self.path.exists()
        with self.path.open("a", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=COLUMNS)
            if new_file:
                writer.writeheader()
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
        self._cache = None
