"""Parse NSE corporate-action payloads into the local action contract.

NSE's public corporate-actions endpoint returns one row per event, with a
free-text ``subject``. That text is the only place the ratio lives, so parsing
it is a data-integrity boundary: a wrong ratio silently rewrites history. The
parser therefore accepts only the narrow set of subjects it can prove, and
returns ``None`` for everything else (demergers, buy-backs, AGMs, rights) rather
than guessing.

The mapping follows :mod:`backend.domain.corporate_actions`:

* ``Bonus a:b`` (a new shares for every b held) -> share ratio ``(a+b)/b``
* ``Face Value Split ... From Rs OLD To Rs NEW`` -> share ratio ``OLD/NEW``
* dividends -> cash per share, summed when one subject carries several
  dividend legs. Cash events never touch the price-adjustment factor.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime
from typing import Any

from backend.domain.corporate_actions import CorporateAction, bonus_ratio

SOURCE = "nse_corporate_actions"


def parse_date(raw: str) -> date:
    """NSE writes ``DD-Mon-YYYY`` (e.g. ``26-Aug-2025``)."""
    return datetime.strptime(raw.strip(), "%d-%b-%Y").date()


def _split_ratio(subject: str) -> float | None:
    match = re.search(
        r"Face\s+Value\s+Split.*?From\s+R[se]\.?\s*([\d.]+)\s*/-?\s*Per\s+Share.*?"
        r"To\s+R[se]\.?\s*([\d.]+)",
        subject,
        re.IGNORECASE,
    )
    if match is None:
        return None
    old_face, new_face = float(match.group(1)), float(match.group(2))
    if old_face <= 0 or new_face <= 0 or old_face == new_face:
        return None
    return round(old_face / new_face, 8)


def _bonus_ratio(subject: str) -> float | None:
    match = re.search(r"Bonus\s+(\d+)\s*:\s*(\d+)", subject, re.IGNORECASE)
    if match is None:
        return None
    new_shares, held_shares = int(match.group(1)), int(match.group(2))
    if held_shares <= 0:
        return None
    return round(bonus_ratio(new_shares, held_shares), 8)


def _dividend_amount(subject: str) -> float | None:
    if re.search(r"\bdividend\b", subject, re.IGNORECASE) is None:
        return None
    amounts = re.findall(r"R[se]\.?\s*([\d.]+)\s*Per\s+Sh", subject, re.IGNORECASE)
    if not amounts:
        return None
    return round(sum(float(value) for value in amounts), 6)


def parse_subject(subject: str) -> tuple[str, float | None, float | None] | None:
    """Return ``(action_type, ratio, amount)`` or ``None`` if not understood."""
    if not subject or not subject.strip():
        return None

    ratio = _split_ratio(subject)
    if ratio is not None:
        return ("split", ratio, None)

    ratio = _bonus_ratio(subject)
    if ratio is not None:
        return ("bonus", ratio, None)

    amount = _dividend_amount(subject)
    if amount is not None:
        return ("dividend", None, amount)

    return None


def parse_actions(
    rows: Iterable[dict[str, Any]],
    *,
    symbols: set[str] | None = None,
) -> list[CorporateAction]:
    """Filter an NSE payload to EQ-series events for the requested universe."""
    wanted = {s.upper() for s in symbols} if symbols else None
    actions: list[CorporateAction] = []
    seen: set[tuple] = set()

    for row in rows:
        symbol = str(row.get("symbol") or "").strip().upper()
        if not symbol:
            continue
        if wanted is not None and symbol not in wanted:
            continue
        if str(row.get("series") or "").strip().upper() != "EQ":
            continue

        parsed = parse_subject(str(row.get("subject") or ""))
        if parsed is None:
            continue
        action_type, ratio, amount = parsed

        try:
            ex_date = parse_date(str(row.get("exDate") or ""))
        except ValueError:
            continue

        key = (symbol, ex_date, action_type, ratio, amount)
        if key in seen:
            continue
        seen.add(key)

        actions.append(
            CorporateAction(
                symbol=symbol,
                ex_date=ex_date,
                action_type=action_type,  # type: ignore[arg-type]
                ratio=ratio,
                amount=amount,
                source=SOURCE,
                source_ref=f"NSE corporate-actions exDate={ex_date.isoformat()}",
            )
        )

    return sorted(actions, key=lambda a: (a.symbol, a.ex_date, a.action_type))
