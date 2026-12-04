"""The provenance envelope.

This module is the trust boundary of the terminal. Anything the UI renders or the
agent says must trace back to an ``Evidence`` record minted here.

Design rules (see SKEABERG_TERMINAL_BUILD_GUIDE.md SS1.2 and SS5.2):
  * ids are deterministic, so the same fact always cites the same record;
  * ``as_of`` (when the fact was true) is separate from ``fetched_at`` (when we
    learned it) -- conflating them is how point-in-time discipline is lost;
  * ``limitations`` is mandatory in spirit, not just in type. Empty means
    "we checked and found none", not "we did not think about it".
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

QualityFlag = Literal[
    "VALID",
    "STALE_SOURCE",
    "MISSING_SESSION",
    "DUPLICATE_BAR",
    "OHLC_INCONSISTENT",
    "ZERO_OR_NEGATIVE_PRICE",
    "VOLUME_MISSING",
    "CORPORATE_ACTION_UNRESOLVED",
    "SOURCE_DISAGREEMENT",
    "UNVERIFIED_TIMESTAMP",
    "ESTIMATED",
    "MISSING_FUNDAMENTAL",
    "RESTATED",
]

EvidenceKind = Literal[
    "bar_series",
    "bar",
    "instrument",
    "quote",
    "regime",
    "article",
    "sentiment",
    "risk",
    "backtest",
    "memo",
    "regime_comparison",
    "fundamental",
    "fundamental_brief",
]


def utcnow() -> datetime:
    return datetime.now(UTC)


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


class Provenance(BaseModel):
    source: str
    source_ref: str | None = None
    as_of: datetime
    fetched_at: datetime = Field(default_factory=utcnow)
    model_version: str | None = None
    quality: list[QualityFlag] = Field(default_factory=lambda: ["VALID"])
    limitations: list[str] = Field(default_factory=list)

    @field_validator("as_of", "fetched_at")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("timestamps must be timezone-aware (store UTC, display IST)")
        return v

    @property
    def is_stale(self) -> bool:
        return "STALE_SOURCE" in self.quality


class Evidence(BaseModel):
    """A single verifiable fact, plus where it came from and what it cannot tell you."""

    id: str
    kind: EvidenceKind
    data: Any
    provenance: Provenance

    @classmethod
    def mint(
        cls,
        *,
        kind: EvidenceKind,
        data: Any,
        provenance: Provenance,
        key: str | None = None,
    ) -> Evidence:
        """Create evidence with a deterministic id.

        ``key`` should identify the fact (e.g. ``"RELIANCE:2026-12-02:daily"``).
        Two calls for the same fact produce the same id, which lets the citation
        checker dedupe and lets the UI cache safely.
        """
        seed = key if key is not None else _canonical({"kind": kind, "data": data})
        digest = hashlib.blake2b(seed.encode(), digest_size=8).hexdigest()
        return cls(id=f"ev_{digest}", kind=kind, data=data, provenance=provenance)

    def citation(self) -> str:
        """Short human/agent-readable citation token."""
        return f"[{self.id}]"

    def summary(self) -> str:
        return f"{self.id} {self.kind} from {self.provenance.source} as_of={self.provenance.as_of.date()}"


def envelope(evidence: Evidence | list[Evidence]) -> dict[str, Any]:
    """Serialise one or more evidence records into the standard API shape."""
    items = evidence if isinstance(evidence, list) else [evidence]
    if not items:
        raise ValueError("an envelope must carry at least one evidence record")
    return {
        "ok": True,
        "data": items[0].data if len(items) == 1 else [e.data for e in items],
        "evidence": [e.model_dump(mode="json") for e in items],
        "evidence_ids": [e.id for e in items],
    }
