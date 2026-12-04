"""Fundamentals service: point-in-time periods, evidence and cited briefs."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from backend.evidence.envelope import Evidence, Provenance, utcnow
from backend.fundamentals.brief import build_brief
from backend.fundamentals.models import FundamentalDataset, FundamentalPeriod
from backend.fundamentals.registry import METRICS, REGISTRY_VERSION, compute_period
from backend.fundamentals.store import FundamentalsStore, FundamentalsUnavailable
from backend.services.market import MarketService

IST = ZoneInfo("Asia/Kolkata")

REQUIRED_METRICS = (
    "revenue_from_operations",
    "total_expenses",
    "depreciation_and_amortization",
    "finance_cost",
    "profit_for_period",
    "basic_eps",
)


def _fingerprint(periods: list[FundamentalPeriod]) -> str:
    """A short hash of the source exhibits behind a series or brief."""
    joined = "|".join(p.source.exhibit_sha256 for p in periods)
    return hashlib.sha256(joined.encode()).hexdigest()[:16]


class FundamentalsService:
    def __init__(
        self,
        store: FundamentalsStore | None = None,
        market: MarketService | None = None,
    ) -> None:
        self.store = store or FundamentalsStore()
        self.market = market

    def covered(self) -> list[dict[str, Any]]:
        rows = []
        for symbol in self.store.symbols():
            try:
                dataset = self.store.load(symbol)
            except FundamentalsUnavailable as exc:
                # A file that exists but fails validation is a data defect, not
                # "no coverage". Surface it instead of quietly hiding the symbol.
                raise FundamentalsUnavailable(f"{symbol}: {exc}") from exc
            latest = dataset.periods[-1]
            rows.append(
                {
                    "symbol": dataset.symbol,
                    "company": dataset.company,
                    "periods": len(dataset.periods),
                    "latest_period": latest.period_id,
                    "latest_end": str(latest.end),
                    "latest_filed_at": str(latest.filed_at),
                    "basis": dataset.basis,
                    "accounting_standard": dataset.accounting_standard,
                }
            )
        return rows

    def dataset(self, symbol: str) -> FundamentalDataset:
        return self.store.load(symbol)

    def _prior(self, dataset: FundamentalDataset, period: FundamentalPeriod, as_of: date):
        prior_id = f"FY{(period.fiscal_year - 1) % 100:02d}Q{period.fiscal_quarter}"
        prior = dataset.by_period_id(prior_id)
        if prior is not None and prior.filed_at > as_of:
            return None
        return prior

    def period_evidence(
        self,
        dataset: FundamentalDataset,
        period: FundamentalPeriod,
        *,
        as_of: date,
        prior: FundamentalPeriod | None = None,
    ) -> Evidence:
        metrics = compute_period(period, prior)
        missing = [key for key in REQUIRED_METRICS if period.value(key) is None]
        quality = ["VALID"] if not missing else ["MISSING_FUNDAMENTAL"]
        limitations = list(period.source.limitations)
        limitations.extend(
            [
                f"filed with the SEC on {period.filed_at}; not knowable before that date",
                f"reporting period {period.start} to {period.end}",
                "reported figures are copied from the filing; derived metrics carry formulas and inputs",
            ]
        )
        if period.restatement_status == "comparative_as_reported":
            limitations.append(
                "comparative column re-reported in a later filing; the original prior-year filing date is not tracked"
            )
        if missing:
            limitations.append("missing required metrics: " + ", ".join(missing))
        if period.exceptional_item_note:
            limitations.append(period.exceptional_item_note)

        data = {
            "symbol": dataset.symbol,
            "company": dataset.company,
            "period_id": period.period_id,
            "label": period.label,
            "fiscal_year": period.fiscal_year,
            "fiscal_quarter": period.fiscal_quarter,
            "start": str(period.start),
            "end": str(period.end),
            "filed_at": str(period.filed_at),
            "basis": period.basis,
            "accounting_standard": period.accounting_standard,
            "restatement_status": period.restatement_status,
            "currency": dataset.currency,
            "scale": dataset.scale,
            "facts": {key: fact.model_dump(mode="json") for key, fact in period.facts.items()},
            "metrics": metrics,
            "exceptional_item_note": period.exceptional_item_note,
            "source": period.source.model_dump(mode="json"),
            "query_as_of": str(as_of),
        }
        provenance = Provenance(
            source="sec_edgar_6k",
            source_ref=period.source.exhibit_url,
            as_of=datetime.combine(period.end, time(18, 30), tzinfo=IST),
            fetched_at=period.source.retrieved_at,
            quality=quality,
            limitations=limitations,
        )
        key = (
            f"fund:{REGISTRY_VERSION}:{dataset.symbol}:{period.period_id}:"
            f"{period.filed_at}:{period.restatement_status}:"
            f"{period.source.exhibit_sha256[:16]}"
        )
        return Evidence.mint(kind="fundamental", data=data, provenance=provenance, key=key)

    def series(
        self,
        symbol: str,
        *,
        as_of: date | None = None,
        limit: int = 4,
    ) -> tuple[Evidence, list[Evidence]]:
        query_as_of = as_of or date.today()
        dataset = self.dataset(symbol)
        available = dataset.available(query_as_of)
        originals = [p for p in available if p.restatement_status == "original"]
        selected = originals[-limit:]
        if not selected:
            raise FundamentalsUnavailable(
                f"no reported period for {dataset.symbol} was filed on or before {query_as_of}"
            )

        period_evidence: list[Evidence] = []
        period_rows: list[dict[str, Any]] = []
        for period in selected:
            prior = self._prior(dataset, period, query_as_of)
            evidence = self.period_evidence(dataset, period, as_of=query_as_of, prior=prior)
            period_evidence.append(evidence)
            computed = evidence.data["metrics"]
            period_rows.append(
                {
                    "period_id": period.period_id,
                    "label": period.label,
                    "start": str(period.start),
                    "end": str(period.end),
                    "filed_at": str(period.filed_at),
                    "restatement_status": period.restatement_status,
                    "values": {key: computed[key]["value"] for key in METRICS},
                    "metrics": computed,
                    "source_url": period.source.exhibit_url,
                    "evidence_id": evidence.id,
                }
            )

        latest = selected[-1]
        data = {
            "symbol": dataset.symbol,
            "company": dataset.company,
            "as_of": str(query_as_of),
            "latest_period": latest.period_id,
            "latest_label": latest.label,
            "basis": dataset.basis,
            "accounting_standard": dataset.accounting_standard,
            "currency": dataset.currency,
            "scale": dataset.scale,
            "periods": period_rows,
            "display_metrics": [
                "revenue_from_operations",
                "ebitda",
                "ebitda_margin",
                "profit_for_period",
                "net_margin",
                "basic_eps",
            ],
            "metric_definitions": {
                key: {
                    "label": METRICS[key].label,
                    "unit": METRICS[key].unit,
                    "kind": METRICS[key].kind,
                    "formula": METRICS[key].formula,
                }
                for key in METRICS
            },
            "limitations": [
                "series selects the latest reported quarters filed on or before the query date",
                "reported figures are copied from SEC 6-K filings; derived metrics are formula-backed",
                "no estimates, guidance, peer comparison or segment detail",
            ],
        }
        provenance = Provenance(
            source="fundamentals:series-v1",
            source_ref=(
                f"data/fundamentals/{dataset.symbol}.json"
                f"#{_fingerprint(selected)}"
            ),
            as_of=datetime.combine(latest.end, time(18, 30), tzinfo=IST),
            quality=["VALID"],
            limitations=data["limitations"],
        )
        key = (
            f"fundseries:{REGISTRY_VERSION}:{dataset.symbol}:{query_as_of}:"
            f"{_fingerprint(selected)}:"
            + ",".join(p.period_id for p in selected)
        )
        series_evidence = Evidence.mint(kind="fundamental", data=data, provenance=provenance, key=key)
        return series_evidence, period_evidence

    def brief(
        self,
        symbol: str,
        *,
        as_of: date | None = None,
        limit: int = 4,
    ) -> tuple[Evidence, list[Evidence]]:
        query_as_of = as_of or date.today()
        dataset = self.dataset(symbol)
        series_evidence, period_evidence = self.series(
            symbol, as_of=query_as_of, limit=limit
        )
        selected = [
            dataset.by_period_id(row["period_id"]) for row in series_evidence.data["periods"]
        ]
        periods = [p for p in selected if p is not None]
        computed = [
            row["metrics"] for row in series_evidence.data["periods"]
        ]

        quote: Evidence | None = None
        if self.market is not None:
            try:
                quote = self.market.quote(dataset.symbol, as_of=query_as_of)
            except Exception:  # noqa: BLE001 - a brief without a quote is still valid
                quote = None

        period_ids = {
            ev.data["period_id"]: ev.id
            for ev in period_evidence
        }
        payload = build_brief(
            dataset=dataset,
            periods=periods,
            computed=computed,
            series_id=series_evidence.id,
            period_ids=period_ids,
            as_of=query_as_of,
            quote=quote,
        )
        provenance = Provenance(
            source="fundamentals:brief-v1",
            source_ref=(
                f"data/fundamentals/{dataset.symbol}.json#{_fingerprint(periods)}"
            ),
            as_of=datetime.combine(query_as_of, time(18, 30), tzinfo=IST),
            fetched_at=utcnow(),
            quality=["VALID"],
            limitations=payload["limitations"]
            + ["deterministic template; no model-written narrative"],
        )
        key = (
            f"fundbrief:{REGISTRY_VERSION}:{dataset.symbol}:{query_as_of}:"
            f"{series_evidence.id}:{payload['latest_period']}:"
            f"{len(period_evidence)}:{quote.id if quote else 'noquote'}"
        )
        brief_evidence = Evidence.mint(
            kind="fundamental_brief", data=payload, provenance=provenance, key=key
        )
        evidence = [brief_evidence, series_evidence, *period_evidence]
        if quote is not None:
            evidence.append(quote)
        return brief_evidence, evidence
