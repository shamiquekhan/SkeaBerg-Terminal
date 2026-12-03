"""Structured claims and the citation checker.

The agent never returns free prose directly. It returns ``Answer`` objects built
from ``Claim``s, and every claim must survive ``check``. This is the mechanism
that makes "no unsourced numbers" structural rather than a prompt request
(guide SS5.2).

Failure modes are explicit and logged. An answer is never silently repaired: if
a number cannot be traced, the answer is rejected and regenerated once, then
refused.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.evidence.envelope import Evidence

ClaimKind = Literal["fact", "derived", "model_output", "hypothesis"]

# Numbers that are horizons or labels, not facts: "20d", "1y", "5 sessions".
_HORIZON = re.compile(r"\b\d+(?:\.\d+)?\s*(?:d|day|days|w|week|weeks|mo|month|months|y|yr|year|years|bps)\b", re.I)
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
# A number, optionally with thousands separators, optionally percentages.
_NUMBER = re.compile(r"(?<![\w.])(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)\s*(%)?")


class Claim(BaseModel):
    text: str
    evidence_ids: list[str] = Field(default_factory=list)
    kind: ClaimKind = "fact"


class Answer(BaseModel):
    claims: list[Claim] = Field(default_factory=list)
    refused: bool = False
    refusal_reason: str | None = None
    model: str = "deterministic-v1"

    def render(self) -> str:
        if self.refused:
            return f"I can't answer that with the data this terminal holds. {self.refusal_reason or ''}".strip()
        lines = []
        for c in self.claims:
            cites = " ".join(f"[{i}]" for i in c.evidence_ids)
            lines.append(f"{c.text} {cites}".strip())
        return "\n".join(lines)

    def cited_ids(self) -> set[str]:
        return {i for c in self.claims for i in c.evidence_ids}


class CitationFailure(BaseModel):
    claim_index: int
    reason: Literal[
        "uncited_claim",
        "unknown_evidence_id",
        "untraceable_number",
    ]
    detail: str


class CitationReport(BaseModel):
    ok: bool
    checked_claims: int
    resolved_ids: int
    failures: list[CitationFailure] = Field(default_factory=list)

    def summary(self) -> str:
        if self.ok:
            return f"grounded: {self.checked_claims} claims, {self.resolved_ids} citations resolved"
        top = "; ".join(f"claim {f.claim_index}: {f.reason} ({f.detail})" for f in self.failures[:5])
        return f"NOT grounded: {len(self.failures)} failure(s): {top}"


def _flatten_numbers(obj: Any, out: list[float]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, int | float):
        out.append(float(obj))
    elif isinstance(obj, str):
        cleaned = obj.replace(",", "")
        try:
            out.append(float(cleaned))
        except ValueError:
            pass
        # Labels such as "NIFTY 50" or "BSE SENSEX 30" carry digits that are part
        # of the record's own text, not independent claims about a quantity.
        for token in re.findall(r"\d+(?:\.\d+)?", obj):
            try:
                out.append(float(token))
            except ValueError:
                pass
    elif isinstance(obj, dict):
        for v in obj.values():
            _flatten_numbers(v, out)
    elif isinstance(obj, list | tuple):
        for v in obj:
            _flatten_numbers(v, out)


def extract_numbers(text: str) -> list[tuple[float, int, bool]]:
    """Return (value, decimal_places, is_percent) for each factual number in text."""
    stripped = _ISO_DATE.sub(" ", text)
    stripped = _HORIZON.sub(" ", stripped)
    found: list[tuple[float, int, bool]] = []
    for raw, pct in _NUMBER.findall(stripped):
        cleaned = raw.replace(",", "")
        decimals = len(cleaned.split(".")[1]) if "." in cleaned else 0
        found.append((float(cleaned), decimals, bool(pct)))
    return found


def _matches(value: float, decimals: int, is_percent: bool, candidates: list[float]) -> bool:
    for cand in candidates:
        # A figure stated as "0.42%" may be stored as 0.0042 (fraction) or 0.42 (percent).
        for scaled in (cand, cand * 100.0, cand / 100.0) if is_percent else (cand,):
            if round(scaled, decimals) == round(value, decimals):
                return True
    return False


def check(answer: Answer, evidence: list[Evidence] | dict[str, Evidence]) -> CitationReport:
    """Verify every claim is cited and every number traceable to a cited record."""
    pool = evidence if isinstance(evidence, dict) else {e.id: e for e in evidence}
    failures: list[CitationFailure] = []
    resolved = 0

    for idx, claim in enumerate(answer.claims):
        if not claim.evidence_ids:
            failures.append(
                CitationFailure(
                    claim_index=idx,
                    reason="uncited_claim",
                    detail=f"{claim.kind} claim without evidence: {claim.text[:80]}",
                )
            )
            continue

        cited: list[Evidence] = []
        for eid in claim.evidence_ids:
            ev = pool.get(eid)
            if ev is None:
                failures.append(
                    CitationFailure(
                        claim_index=idx,
                        reason="unknown_evidence_id",
                        detail=f"{eid} was not returned by a tool in this turn",
                    )
                )
            else:
                resolved += 1
                cited.append(ev)

        if not cited:
            continue

        numbers: list[float] = []
        for ev in cited:
            _flatten_numbers(ev.data, numbers)
            # Caveats are part of the record: "last bar is 6 days old" is sourced
            # by the provenance that states it, not an independent claim.
            _flatten_numbers(ev.provenance.limitations, numbers)

        for value, decimals, is_percent in extract_numbers(claim.text):
            if not _matches(value, decimals, is_percent, numbers):
                failures.append(
                    CitationFailure(
                        claim_index=idx,
                        reason="untraceable_number",
                        detail=f"{value} does not appear in the cited record(s)",
                    )
                )

    return CitationReport(
        ok=not failures and bool(answer.claims or answer.refused),
        checked_claims=len(answer.claims),
        resolved_ids=resolved,
        failures=failures,
    )
