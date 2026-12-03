"""Holdings import.

CSV only, validated strictly, because this is the one place user-supplied
numbers enter the system and they must not be guessed at.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date

from backend.data import universe

REQUIRED = {"symbol", "quantity"}


class HoldingsError(ValueError):
    pass


@dataclass
class Holding:
    symbol: str
    quantity: float
    avg_cost: float | None = None
    sector: str = "Unknown"

    @property
    def cost_basis(self) -> float | None:
        return None if self.avg_cost is None else round(self.quantity * self.avg_cost, 2)


@dataclass
class Portfolio:
    name: str
    holdings: list[Holding] = field(default_factory=list)
    cash: float = 0.0
    benchmark: str = "NIFTY50"
    as_of: date | None = None


def parse_holdings_csv(text: str, name: str = "portfolio") -> Portfolio:
    reader = csv.DictReader(io.StringIO(text.strip()))
    if reader.fieldnames is None:
        raise HoldingsError("CSV has no header row")

    headers = {h.strip().lower() for h in reader.fieldnames}
    missing = REQUIRED - headers
    if missing:
        raise HoldingsError(f"CSV missing required column(s): {', '.join(sorted(missing))}")

    holdings: list[Holding] = []
    for line, row in enumerate(reader, start=2):
        symbol = (row.get("symbol") or row.get("Symbol") or "").strip().upper()
        if not symbol:
            continue
        entry = universe.get(symbol)
        if entry is None:
            raise HoldingsError(f"line {line}: '{symbol}' is not in the instrument master")

        try:
            quantity = float(row.get("quantity") or row.get("Quantity") or 0)
        except ValueError as exc:
            raise HoldingsError(f"line {line}: quantity is not a number") from exc
        if quantity <= 0:
            raise HoldingsError(f"line {line}: quantity must be positive")

        raw_cost = row.get("avg_cost") or row.get("average_cost") or ""
        try:
            avg_cost = float(raw_cost) if str(raw_cost).strip() else None
        except ValueError as exc:
            raise HoldingsError(f"line {line}: avg_cost is not a number") from exc

        holdings.append(Holding(symbol=symbol, quantity=quantity, avg_cost=avg_cost, sector=entry.sector))

    if not holdings:
        raise HoldingsError("CSV contains no holdings")
    return Portfolio(name=name, holdings=holdings)


def sample_portfolio() -> Portfolio:
    return parse_holdings_csv(
        "symbol,quantity,avg_cost\nRELIANCE,50,2400\nHDFCBANK,80,1500\nINFY,60,1600\nITC,200,420\n",
        name="sample",
    )
