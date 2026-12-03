"""Rule-based evidence fusion.

Deliberately not a score out of 100 and not a learned model. The output is a
*state* plus the disagreements that produced it, because "mixed evidence" is a
useful research conclusion and "62/100" is not (GUIDE_2 SS10.1).
"""

from __future__ import annotations

from typing import Any, Literal

ResearchStatus = Literal[
    "POSITIVE_EVIDENCE",
    "NEGATIVE_EVIDENCE",
    "MIXED_EVIDENCE",
    "MODEL_DISAGREEMENT",
    "INSUFFICIENT_DATA",
]


def _direction(value: float | None, threshold: float = 0.02) -> int:
    if value is None:
        return 0
    if value > threshold:
        return 1
    if value < -threshold:
        return -1
    return 0


def technical_component(quote: dict[str, Any]) -> dict[str, Any]:
    ret20 = quote.get("return_20d")
    ret1 = quote.get("return_1d")
    direction = _direction(ret20)
    return {
        "name": "technical",
        "direction": direction,
        "strength": None if ret20 is None else round(min(abs(ret20), 0.25) / 0.25, 4),
        "detail": {
            "return_1d": ret1,
            "return_20d": ret20,
            "vol_20d_annualised": quote.get("vol_20d_annualised"),
            "max_drawdown_1y": quote.get("max_drawdown_1y"),
        },
    }


def sentiment_component(sentiment: dict[str, Any]) -> dict[str, Any]:
    score = sentiment.get("score")
    count = sentiment.get("article_count", 0)
    direction = _direction(score, threshold=0.15) if count else 0
    return {
        "name": "sentiment",
        "direction": direction,
        "strength": 0.0 if score is None else round(min(abs(score), 1.0), 4),
        "detail": {
            "score": score,
            "article_count": count,
            "effective_n": sentiment.get("effective_n"),
            "dispersion": sentiment.get("dispersion"),
            "uncertain_share": sentiment.get("uncertain_share"),
        },
    }


def regime_component(regime: dict[str, Any]) -> dict[str, Any]:
    label = str(regime.get("state_label", ""))
    direction = 1 if label.startswith("Bullish") else -1 if label.startswith("Bearish") else 0
    probs = regime.get("probabilities") or {}
    top = max(probs.values()) if probs else None
    return {
        "name": "regime",
        "direction": direction,
        "strength": top,
        "detail": {
            "state_label": label,
            "state_id": regime.get("state_id"),
            "probability": top,
            "model_id": regime.get("model_id"),
        },
    }


def fuse(components: list[dict[str, Any]]) -> dict[str, Any]:
    present = [c for c in components if c is not None]
    if not present:
        return {
            "status": "INSUFFICIENT_DATA",
            "components": [],
            "disagreements": [],
            "missing_evidence": ["no components available"],
            "net_direction": 0,
        }

    votes = [c["direction"] for c in present if c["direction"] != 0]
    missing = [c["name"] for c in present if c["direction"] == 0]

    if not votes:
        status: ResearchStatus = "INSUFFICIENT_DATA"
    elif len(set(votes)) == 1:
        status = "POSITIVE_EVIDENCE" if votes[0] > 0 else "NEGATIVE_EVIDENCE"
    else:
        # Strong opposing views are a disagreement, not a blend.
        strong_positive = any(c["direction"] > 0 and (c["strength"] or 0) >= 0.3 for c in present)
        strong_negative = any(c["direction"] < 0 and (c["strength"] or 0) >= 0.3 for c in present)
        status = "MODEL_DISAGREEMENT" if strong_positive and strong_negative else "MIXED_EVIDENCE"

    disagreements = []
    names = {c["name"]: c["direction"] for c in present if c["direction"] != 0}
    if 1 in names.values() and -1 in names.values():
        positives = [n for n, d in names.items() if d > 0]
        negatives = [n for n, d in names.items() if d < 0]
        disagreements.append(
            f"{' and '.join(sorted(positives))} point positive while {' and '.join(sorted(negatives))} point negative"
        )
    for comp in present:
        if comp["name"] == "sentiment" and (comp["detail"].get("article_count") or 0) == 0:
            disagreements.append("no news coverage, so sentiment carries no information")

    return {
        "status": status,
        "components": present,
        "disagreements": disagreements,
        "missing_evidence": missing,
        "net_direction": int(sum(votes)),
    }
