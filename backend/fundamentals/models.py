"""Fundamentals data contract.

The dataset is deliberately small and explicit. A financial fact is not just a
number: it carries the statement basis, reporting period, filing date, unit,
source row/column and quality status. The service may derive metrics, but it may
not invent a reported value or silently fill a missing one.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from backend.evidence.envelope import QualityFlag

PeriodType = Literal["quarter", "year"]
StatementBasis = Literal["consolidated", "standalone"]
RestatementStatus = Literal["original", "comparative_as_reported", "restated"]


class SourceRef(BaseModel):
    name: str
    accession: str
    filing_url: str
    exhibit_url: str
    exhibit_sha256: str
    retrieved_at: datetime
    rights: str
    limitations: list[str] = Field(default_factory=list)

    @field_validator("exhibit_sha256")
    @classmethod
    def _sha256(cls, value: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ValueError("exhibit_sha256 must be a 64-character lowercase hex digest")
        return value

    @field_validator("filing_url", "exhibit_url")
    @classmethod
    def _https(cls, value: str) -> str:
        if not value.startswith("https://"):
            raise ValueError("source URLs must use https")
        return value


class FinancialFact(BaseModel):
    metric: str
    value: float | None
    unit: str
    source_row: str
    source_column: str
    quality: list[QualityFlag] = Field(default_factory=lambda: ["VALID"])
    limitations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _missing_is_flagged(self) -> FinancialFact:
        if self.value is None and "MISSING_FUNDAMENTAL" not in self.quality:
            raise ValueError(f"{self.metric}: a missing value must carry MISSING_FUNDAMENTAL")
        if self.value is not None and "MISSING_FUNDAMENTAL" in self.quality:
            raise ValueError(f"{self.metric}: a present value cannot be MISSING_FUNDAMENTAL")
        return self


class FundamentalPeriod(BaseModel):
    period_id: str
    fiscal_year: int
    fiscal_quarter: int = Field(ge=1, le=4)
    period_type: PeriodType = "quarter"
    start: date
    end: date
    basis: StatementBasis
    accounting_standard: str
    restatement_status: RestatementStatus
    filed_at: date
    source: SourceRef
    facts: dict[str, FinancialFact]
    exceptional_item_note: str | None = None

    @model_validator(mode="after")
    def _coherent(self) -> FundamentalPeriod:
        if self.start >= self.end:
            raise ValueError(f"{self.period_id}: start must be before end")
        if self.filed_at < self.end:
            raise ValueError(f"{self.period_id}: filing date cannot precede period end")
        if not self.facts:
            raise ValueError(f"{self.period_id}: no facts")
        for key, fact in self.facts.items():
            if key != fact.metric:
                raise ValueError(f"{self.period_id}: fact key {key!r} != metric {fact.metric!r}")
        return self

    def fact(self, metric: str) -> FinancialFact | None:
        return self.facts.get(metric)

    def value(self, metric: str) -> float | None:
        fact = self.fact(metric)
        return None if fact is None else fact.value

    @property
    def label(self) -> str:
        return f"FY{self.fiscal_year % 100:02d} Q{self.fiscal_quarter}"


class FundamentalDataset(BaseModel):
    schema_version: Literal["fundamentals-v1"]
    symbol: str
    company: str
    cik: str
    currency: str
    scale: str
    basis: StatementBasis
    accounting_standard: str
    source_name: str
    source_rights: str
    generated_at: datetime
    periods: list[FundamentalPeriod]

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, value: str) -> str:
        value = value.strip().upper()
        if not re.fullmatch(r"[A-Z0-9&.-]{1,20}", value):
            raise ValueError("symbol must be an exchange ticker")
        return value

    @model_validator(mode="after")
    def _coherent(self) -> FundamentalDataset:
        if not self.periods:
            raise ValueError("dataset has no periods")
        ids = [p.period_id for p in self.periods]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate period_id in dataset")
        ordered = sorted(self.periods, key=lambda p: p.end)
        if ordered != self.periods:
            raise ValueError("periods must be ordered by end date")
        for period in self.periods:
            if period.basis != self.basis:
                raise ValueError(f"{period.period_id}: basis differs from dataset")
            if period.accounting_standard != self.accounting_standard:
                raise ValueError(f"{period.period_id}: accounting standard differs from dataset")
        return self

    def by_period_id(self, period_id: str) -> FundamentalPeriod | None:
        return next((p for p in self.periods if p.period_id == period_id), None)

    def available(self, as_of: date) -> list[FundamentalPeriod]:
        """Periods whose filing was public on or before ``as_of``."""
        return [p for p in self.periods if p.filed_at <= as_of]

    def latest(self, as_of: date) -> FundamentalPeriod | None:
        available = self.available(as_of)
        return available[-1] if available else None
