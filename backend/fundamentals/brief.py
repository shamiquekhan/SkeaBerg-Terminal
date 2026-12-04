"""Deterministic, cited company brief from fundamentals and market evidence.

No model writes this text. Every sentence with a number is a ``Claim`` tied to
an evidence record, so the same citation checker used by the assistant can audit
the brief before it reaches a screen.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from backend.agent.claims import Claim
from backend.evidence.envelope import Evidence
from backend.fundamentals.models import FundamentalDataset, FundamentalPeriod
from backend.fundamentals.registry import METRICS

DISCLAIMER = (
    "Research output, not investment advice. Figures are reported or derived from "
    "the cited filings; they are not forecasts. The brief covers one company and "
    "does not compare peers."
)


def _crore(value: float | None) -> str:
    return "n/a" if value is None else f"₹{value:,.0f} crore"


def _eps(value: float | None) -> str:
    return "n/a" if value is None else f"₹{value:,.2f}"


def _pct(value: float | None, signed: bool = False) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:+.1f}%" if signed else f"{value * 100:.1f}%"


def _label(period: FundamentalPeriod) -> str:
    return f"{period.label} (ended {period.end})"


def _metric(computed: dict[str, dict[str, Any]], key: str) -> float | None:
    return computed.get(key, {}).get("value")


def _source_line(period: FundamentalPeriod, evidence_id: str) -> str:
    return (
        f"- [{evidence_id}] {period.source.name}, filed {period.filed_at}: "
        f"{period.source.exhibit_url}"
    )


def build_brief(
    *,
    dataset: FundamentalDataset,
    periods: list[FundamentalPeriod],
    computed: list[dict[str, dict[str, Any]]],
    series_id: str,
    period_ids: dict[str, str],
    as_of: date,
    quote: Evidence | None = None,
) -> dict[str, Any]:
    if not periods:
        raise ValueError("a brief needs at least one reported period")
    if len(periods) != len(computed):
        raise ValueError("periods and computed metrics must align")

    latest = periods[-1]
    latest_metrics = computed[-1]
    latest_id = period_ids[latest.period_id]
    claims: list[Claim] = []
    observations: list[str] = []
    table: list[dict[str, Any]] = []

    # Latest-quarter summary.
    latest_text = (
        f"In {_label(latest)}, revenue from operations was "
        f"{_crore(_metric(latest_metrics, 'revenue_from_operations'))}, EBITDA was "
        f"{_crore(_metric(latest_metrics, 'ebitda'))} at a "
        f"{_pct(_metric(latest_metrics, 'ebitda_margin'))} margin, profit for the "
        f"period was {_crore(_metric(latest_metrics, 'profit_for_period'))}, and "
        f"basic EPS was {_eps(_metric(latest_metrics, 'basic_eps'))}."
    )
    claims.append(Claim(text=latest_text, evidence_ids=[latest_id]))

    yoy_text = (
        f"Year on year, revenue changed "
        f"{_pct(_metric(latest_metrics, 'revenue_yoy'), signed=True)}, net profit "
        f"changed {_pct(_metric(latest_metrics, 'net_profit_yoy'), signed=True)}, "
        f"and basic EPS changed {_pct(_metric(latest_metrics, 'eps_yoy'), signed=True)}."
    )
    claims.append(Claim(text=yoy_text, evidence_ids=[latest_id], kind="derived"))

    for period, metrics in zip(periods[:-1], computed[:-1], strict=True):
        text = (
            f"In {_label(period)}, revenue from operations was "
            f"{_crore(_metric(metrics, 'revenue_from_operations'))}, EBITDA margin "
            f"was {_pct(_metric(metrics, 'ebitda_margin'))}, profit for the period "
            f"was {_crore(_metric(metrics, 'profit_for_period'))}, and basic EPS was "
            f"{_eps(_metric(metrics, 'basic_eps'))}."
        )
        claims.append(Claim(text=text, evidence_ids=[period_ids[period.period_id]]))

    for period, metrics in zip(periods, computed, strict=True):
        exceptional = _metric(metrics, "exceptional_item")
        if exceptional is not None:
            text = (
                f"In {_label(period)}, the reported result includes an exceptional "
                f"item of {_crore(exceptional)} related to the Impact of Labour Codes."
            )
            claims.append(Claim(text=text, evidence_ids=[period_ids[period.period_id]]))

    # Cross-period observations. These cite the series record, which contains
    # every period value and the derived metrics.
    first, last = periods[0], periods[-1]
    first_revenue = _metric(computed[0], "revenue_from_operations")
    last_revenue = _metric(computed[-1], "revenue_from_operations")
    if len(periods) >= 2 and first_revenue is not None and last_revenue is not None:
        direction = "rose" if last_revenue > first_revenue else "fell" if last_revenue < first_revenue else "was flat"
        if direction == "was flat":
            text = (
                f"Revenue from operations was flat at {_crore(last_revenue)} between "
                f"{first.label} and {last.label}."
            )
        else:
            text = (
                f"Revenue from operations {direction} from {_crore(first_revenue)} in "
                f"{first.label} to {_crore(last_revenue)} in {last.label}."
            )
        claims.append(Claim(text=text, evidence_ids=[series_id], kind="derived"))
        observations.append(text)

    margins = [
        _metric(metrics, "ebitda_margin")
        for metrics in computed
        if _metric(metrics, "ebitda_margin") is not None
    ]
    if len(periods) >= 2 and margins:
        text = (
            f"EBITDA margin ranged from {_pct(min(margins))} to {_pct(max(margins))} "
            f"across the reported quarters."
        )
        claims.append(Claim(text=text, evidence_ids=[series_id], kind="derived"))
        observations.append(text)

    net_margins = [
        _metric(metrics, "net_margin")
        for metrics in computed
        if _metric(metrics, "net_margin") is not None
    ]
    if len(periods) >= 2 and net_margins:
        text = (
            f"Net margin ranged from {_pct(min(net_margins))} to {_pct(max(net_margins))} "
            f"across the reported quarters."
        )
        claims.append(Claim(text=text, evidence_ids=[series_id], kind="derived"))
        observations.append(text)

    if quote is not None:
        q = quote.data
        text = (
            f"The last close was ₹{q['last']:,.2f} on {q['date']}; the trailing-month "
            f"change was {_pct(q.get('return_20d'), signed=True)} and the trailing-year "
            f"maximum drawdown was {_pct(q.get('max_drawdown_1y'), signed=True)}."
        )
        claims.append(Claim(text=text, evidence_ids=[quote.id], kind="derived"))

    # Markdown.
    lines: list[str] = [
        f"# {dataset.symbol} — {dataset.company}",
        "",
        f"**As of:** {as_of}  ",
        f"**Latest ingested period:** {latest.label}, ended {latest.end}, filed {latest.filed_at}  ",
        f"**Basis:** {dataset.basis} · {dataset.accounting_standard} · {dataset.currency} {dataset.scale}",
        "",
        "## Latest ingested quarter",
        "",
        f"- Revenue from operations: {_crore(_metric(latest_metrics, 'revenue_from_operations'))} "
        f"({_pct(_metric(latest_metrics, 'revenue_yoy'), signed=True)} YoY) [{latest_id}]",
        f"- EBITDA: {_crore(_metric(latest_metrics, 'ebitda'))} "
        f"({_pct(_metric(latest_metrics, 'ebitda_margin'))} margin) [{latest_id}]",
        f"- Profit for the period: {_crore(_metric(latest_metrics, 'profit_for_period'))} "
        f"({_pct(_metric(latest_metrics, 'net_profit_yoy'), signed=True)} YoY) [{latest_id}]",
        f"- Basic EPS: {_eps(_metric(latest_metrics, 'basic_eps'))} "
        f"({_pct(_metric(latest_metrics, 'eps_yoy'), signed=True)} YoY) [{latest_id}]",
    ]
    if _metric(latest_metrics, "exceptional_item") is not None:
        lines.append(
            f"- Exceptional item: {_crore(_metric(latest_metrics, 'exceptional_item'))} "
            f"(Impact of Labour Codes) [{latest_id}]"
        )
    else:
        lines.append(f"- Exceptional item: none reported in the latest quarter [{latest_id}]")

    trend_heading = (
        "Reported period"
        if len(periods) == 1
        else "Four-quarter trend"
        if len(periods) == 4
        else f"{len(periods)}-quarter trend"
    )
    lines += [
        "",
        f"## {trend_heading}",
        "",
        "| Period | Revenue | EBITDA margin | Net profit | Basic EPS | Source |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for period, metrics in zip(periods, computed, strict=True):
        evidence_id = period_ids[period.period_id]
        table.append(
            {
                "period_id": period.period_id,
                "label": period.label,
                "end": str(period.end),
                "filed_at": str(period.filed_at),
                "revenue_from_operations": _metric(metrics, "revenue_from_operations"),
                "ebitda_margin": _metric(metrics, "ebitda_margin"),
                "profit_for_period": _metric(metrics, "profit_for_period"),
                "basic_eps": _metric(metrics, "basic_eps"),
                "evidence_id": evidence_id,
                "source_url": period.source.exhibit_url,
            }
        )
        lines.append(
            f"| {period.label} | {_crore(_metric(metrics, 'revenue_from_operations'))} | "
            f"{_pct(_metric(metrics, 'ebitda_margin'))} | "
            f"{_crore(_metric(metrics, 'profit_for_period'))} | "
            f"{_eps(_metric(metrics, 'basic_eps'))} | [{evidence_id}] |"
        )

    exceptional_periods = [
        (period, _metric(metrics, "exceptional_item"))
        for period, metrics in zip(periods, computed, strict=True)
        if _metric(metrics, "exceptional_item") is not None
    ]
    if exceptional_periods:
        lines += ["", "## Exceptional items", ""]
        for period, exceptional in exceptional_periods:
            evidence_id = period_ids[period.period_id]
            lines.append(
                f"- {period.label}: {_crore(exceptional)} related to the Impact of "
                f"Labour Codes [{evidence_id}]"
            )
        lines.append(
            "- Reported figures above are not adjusted for these exceptional items."
        )

    lines += ["", "## Observations", ""]
    if observations:
        lines += [f"- {text} [{series_id}]" for text in observations]
    else:
        lines.append("- Not enough reported periods to describe a trend.")

    if quote is not None:
        q = quote.data
        lines += [
            "",
            "## Market context",
            "",
            f"- Last close: ₹{q['last']:,.2f} on {q['date']} [{quote.id}]",
            f"- Trailing-month change: {_pct(q.get('return_20d'), signed=True)} [{quote.id}]",
            f"- Trailing-year maximum drawdown: {_pct(q.get('max_drawdown_1y'), signed=True)} [{quote.id}]",
            "- Market context is separate from the reported fundamentals and does not change them.",
        ]
    else:
        lines += [
            "",
            "## Market context",
            "",
            "- No point-in-time quote was available for this brief; the fundamentals stand alone.",
        ]

    lines += [
        "",
        "## Limitations",
        "",
        "- Source is the company's SEC Form 6-K filing, not the NSE/BSE exchange filing; the exchange copy may differ or be published earlier.",
        "- Consolidated Ind AS statement only; standalone results, segment detail, balance-sheet ratios and cash-flow analysis are not included.",
        "- Reported figures include exceptional items where disclosed. Derived EBITDA is non-GAAP and excludes other income.",
        "- The dataset covers four reported quarters and one company; there is no peer comparison, estimate or guidance data.",
        "- Comparative periods are re-reported in the later filing; the original prior-year filing date is not tracked.",
        "- Research output, not investment advice. No forecast or target price is produced.",
        "",
        "## Sources",
        "",
        *[_source_line(period, period_ids[period.period_id]) for period in periods],
        f"- [{series_id}] Derived four-quarter series and metrics from the filings above; formulas are in `backend/fundamentals/registry.py`.",
    ]
    if quote is not None:
        lines.append(f"- [{quote.id}] {quote.provenance.source}: {quote.provenance.source_ref}")
    lines += ["", "---", "", f"_{DISCLAIMER}_"]

    markdown = "\n".join(lines)
    evidence_ids = [series_id, *[period_ids[p.period_id] for p in periods]]
    if quote is not None:
        evidence_ids.append(quote.id)

    return {
        "symbol": dataset.symbol,
        "company": dataset.company,
        "as_of": str(as_of),
        "latest_period": latest.period_id,
        "latest_label": latest.label,
        "latest": {
            "period_id": latest.period_id,
            "label": latest.label,
            "end": str(latest.end),
            "filed_at": str(latest.filed_at),
            "revenue_from_operations": _metric(latest_metrics, "revenue_from_operations"),
            "revenue_yoy": _metric(latest_metrics, "revenue_yoy"),
            "ebitda": _metric(latest_metrics, "ebitda"),
            "ebitda_margin": _metric(latest_metrics, "ebitda_margin"),
            "profit_for_period": _metric(latest_metrics, "profit_for_period"),
            "net_profit_yoy": _metric(latest_metrics, "net_profit_yoy"),
            "basic_eps": _metric(latest_metrics, "basic_eps"),
            "eps_yoy": _metric(latest_metrics, "eps_yoy"),
            "exceptional_item": _metric(latest_metrics, "exceptional_item"),
        },
        "basis": dataset.basis,
        "accounting_standard": dataset.accounting_standard,
        "currency": dataset.currency,
        "scale": dataset.scale,
        "markdown": markdown,
        "claims": [claim.model_dump(mode="json") for claim in claims],
        "table": table,
        "observations": observations,
        "evidence_ids": evidence_ids,
        "sources": [
            {
                "evidence_id": period_ids[period.period_id],
                "period_id": period.period_id,
                "name": period.source.name,
                "filed_at": str(period.filed_at),
                "url": period.source.exhibit_url,
                "accession": period.source.accession,
                "rights": period.source.rights,
            }
            for period in periods
        ],
        "word_count": len(markdown.split()),
        "limitations": [
            "SEC 6-K source; exchange filing may differ",
            "consolidated Ind AS only; no standalone, segment or cash-flow analysis",
            "reported figures include exceptional items where disclosed",
            "one company and four quarters; no peer comparison or estimates",
            "research output, not investment advice",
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
    }
