"""Research memo generator.

The LLM (when one is added) writes narrative *around* these facts. The facts
themselves come from evidence records, so the memo is reproducible and every
number in it is traceable. No section may contain a figure that is not drawn
from an evidence payload.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from backend.evidence.envelope import Evidence, Provenance, utcnow
from backend.signals.fusion import fuse, regime_component, sentiment_component, technical_component

DISCLAIMER = (
    "Research output, not investment advice. Figures are point-in-time and may be "
    "synthetic in this build. Model outputs are not forecasts."
)


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:+.2f}%"


def _num(value: float | None, digits: int = 2) -> str:
    return "n/a" if value is None else f"{value:,.{digits}f}"


def build_memo(
    *,
    symbol: str,
    as_of: date,
    quote: Evidence,
    regime: Evidence | None,
    sentiment: Evidence | None,
    backtest: dict[str, Any] | None = None,
) -> Evidence:
    q = quote.data
    components = [technical_component(q)]
    if sentiment is not None:
        components.append(sentiment_component(sentiment.data))
    if regime is not None:
        components.append(regime_component(regime.data))

    fused = fuse(components)
    evidence_ids = [e.id for e in (quote, regime, sentiment) if e is not None]

    vol20 = q.get("vol_20d_annualised")
    vol_text = "n/a" if vol20 is None else f"{vol20 * 100:.2f}%"

    lines: list[str] = [
        f"# {q['symbol']} — {q.get('name', '')}",
        "",
        f"**As of:** {q['date']}  ",
        f"**Status:** `{fused['status']}`  ",
        f"**Close:** ₹{_num(q['last'])} ({_pct(q.get('return_1d'))} on the session)",
        "",
        "## Snapshot",
        "",
        f"- 20-session change: {_pct(q.get('return_20d'))}",
        f"- Realised volatility (20d, annualised): {vol_text}",
        f"- Maximum drawdown (1y): {_pct(q.get('max_drawdown_1y'))}",
        f"- Volume: {_num(q.get('volume'), 0)}",
        f"- Sector: {q.get('sector', 'n/a')}",
        "",
    ]

    if regime is not None:
        r = regime.data
        top = max(r["probabilities"].values())
        lines += [
            "## Regime",
            "",
            f"- State: **{r['state_label']}** (id {r['state_id']})",
            f"- Filtered probability: {top * 100:.2f}%",
            f"- Model: `{r['model_id']}` ({r['inference_mode']})",
            "",
        ]

    if sentiment is not None:
        s = sentiment.data
        if s["article_count"]:
            lines += [
                "## News sentiment",
                "",
                f"- Weighted score: {s['score']:+.2f} across {s['article_count']} articles",
                f"- Effective sample: {s['effective_n']} · dispersion {s['dispersion']}",
                f"- Uncertain classifications: {s['uncertain_share'] * 100:.2f}%",
                "",
            ]
            for article in s.get("top_articles", [])[:3]:
                lines.append(f"  - {article['title']} ({article['publisher']}, {article['label']})")
            lines.append("")
        else:
            lines += ["## News sentiment", "", "- No articles matched this instrument.", ""]

    lines += ["## Evidence fusion", "", f"Status: `{fused['status']}`", ""]
    for comp in fused["components"]:
        lines.append(f"- **{comp['name']}**: direction {comp['direction']:+d}, strength {comp['strength']}")
    if fused["disagreements"]:
        lines += ["", "### Disagreements", ""]
        lines += [f"- {d}" for d in fused["disagreements"]]
    if fused["missing_evidence"]:
        lines += ["", "### Missing evidence", ""]
        lines += [f"- {m}" for m in fused["missing_evidence"]]

    if backtest is not None:
        m = backtest.get("metrics", {})
        lines += [
            "",
            "## Backtest",
            "",
            f"- Strategy: `{backtest.get('strategy', 'n/a')}`",
            f"- Total return: {_pct(m.get('total_return'))} · Sharpe {m.get('sharpe')}",
            f"- Max drawdown: {_pct(m.get('max_drawdown'))} · trades {m.get('trades')}",
            f"- Verdict: `{backtest.get('verdict', 'single_run')}`",
        ]

    limitations: list[str] = []
    for ev in (quote, regime, sentiment):
        if ev is not None:
            limitations.extend(ev.provenance.limitations)

    lines += [
        "",
        "## Limitations",
        "",
        *[f"- {lim}" for lim in dict.fromkeys(limitations)],
        "",
        "## Sources",
        "",
        *[
            f"- `{ev.id}` — {ev.provenance.source} (as_of {ev.provenance.as_of.date()})"
            for ev in (quote, regime, sentiment)
            if ev is not None
        ],
        "",
        "---",
        "",
        f"_{DISCLAIMER}_",
    ]

    markdown = "\n".join(lines)
    data = {
        "symbol": symbol.upper(),
        "as_of": str(as_of),
        "status": fused["status"],
        "markdown": markdown,
        "evidence_ids": evidence_ids,
        "disagreements": fused["disagreements"],
        "missing_evidence": fused["missing_evidence"],
        "components": fused["components"],
        "word_count": len(markdown.split()),
    }

    provenance = Provenance(
        source="memo:template-v1",
        source_ref="backend/research/memo.py",
        as_of=utcnow(),
        quality=["VALID"],
        limitations=[
            "template-generated from evidence records; narrative sections are not model-written yet",
            "mixed or inconclusive status is a valid research outcome, not an error",
        ],
    )
    key = f"memo:{symbol.upper()}:{as_of}:{len(evidence_ids)}"
    return Evidence.mint(kind="memo", data=data, provenance=provenance, key=key)
