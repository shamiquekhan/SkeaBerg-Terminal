"""Load and validate the committed fundamentals datasets."""

from __future__ import annotations

import json
import re
from pathlib import Path

from backend.core.config import settings
from backend.fundamentals.models import FundamentalDataset

# Keep the symbol path-safe before it is used to build a filename. The Pydantic
# model validates the same shape after load, which is too late for traversal.
_SYMBOL = re.compile(r"[A-Z0-9&.-]{1,20}")


class FundamentalsUnavailable(LookupError):
    """No usable dataset for the requested symbol."""


class FundamentalsStore:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or settings().data_dir / "fundamentals"

    def symbols(self) -> list[str]:
        if not self.root.exists():
            return []
        return sorted(p.stem.upper() for p in self.root.glob("*.json"))

    def load(self, symbol: str) -> FundamentalDataset:
        symbol = symbol.strip().upper()
        if not _SYMBOL.fullmatch(symbol) or symbol in {".", ".."}:
            raise FundamentalsUnavailable(
                f"invalid symbol {symbol!r}; expected 1-20 characters from A-Z, 0-9, &, ., -"
            )
        root = self.root.resolve()
        path = (root / f"{symbol}.json").resolve()
        if not path.is_relative_to(root):
            raise FundamentalsUnavailable(f"symbol {symbol!r} resolves outside the fundamentals store")
        if not path.exists():
            raise FundamentalsUnavailable(
                f"no fundamentals dataset for {symbol}; covered symbols: "
                + (", ".join(self.symbols()) or "none")
            )
        try:
            payload = json.loads(path.read_text())
        except json.JSONDecodeError as exc:
            raise FundamentalsUnavailable(f"{path} is not valid JSON: {exc}") from exc
        try:
            dataset = FundamentalDataset.model_validate(payload)
        except Exception as exc:  # noqa: BLE001 - surface validation detail to the caller
            raise FundamentalsUnavailable(f"{path} failed validation: {exc}") from exc
        if dataset.symbol != symbol:
            raise FundamentalsUnavailable(
                f"{path} contains {dataset.symbol}, not the requested {symbol}"
            )
        return dataset
