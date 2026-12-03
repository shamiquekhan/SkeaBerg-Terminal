"""Ticker-level sentiment aggregation.

A mean sentiment number is not enough. Ten articles agreeing and two articles
disagreeing violently produce a very different picture from twelve articles that
all say "meh", yet both can average the same. So the aggregate carries the
article count, an effective sample size, the dispersion and the share of
uncertain classifications (GUIDE_2 SS9.4).
"""

from __future__ import annotations

import math
from datetime import UTC, datetime


def _recency_weight(published_at: datetime, as_of: datetime, half_life_days: float) -> float:
    age_days = max(0.0, (as_of - published_at).total_seconds() / 86400.0)
    return 0.5 ** (age_days / half_life_days)


def aggregate(
    scored: list[dict],
    *,
    as_of: datetime | None = None,
    half_life_days: float = 3.0,
) -> dict:
    """Aggregate scored articles.

    ``scored`` items need: directional, relevance, confidence, uncertain, label,
    published_at (datetime), plus display fields.
    """
    as_of = as_of or datetime.now(UTC)
    if not scored:
        return {
            "score": None,
            "article_count": 0,
            "effective_n": 0.0,
            "dispersion": None,
            "label_counts": {},
            "uncertain_share": None,
            "as_of": as_of.isoformat(),
            "limitations": ["no articles matched this instrument in the window"],
        }

    weights: list[float] = []
    scores: list[float] = []
    for item in scored:
        relevance = float(item.get("relevance", 0.5))
        confidence = float(item.get("confidence", 0.0))
        recency = _recency_weight(item["published_at"], as_of, half_life_days)
        w = max(1e-6, relevance * max(confidence, 0.05) * recency)
        weights.append(w)
        scores.append(float(item["directional"]) * relevance)

    total_w = sum(weights)
    weighted_mean = sum(w * s for w, s in zip(weights, scores, strict=True)) / total_w
    variance = sum(w * (s - weighted_mean) ** 2 for w, s in zip(weights, scores, strict=True)) / total_w
    effective_n = (total_w**2) / sum(w**2 for w in weights)

    label_counts: dict[str, int] = {}
    for item in scored:
        label_counts[item.get("label", "neutral")] = label_counts.get(item.get("label", "neutral"), 0) + 1

    uncertain = sum(1 for item in scored if item.get("uncertain"))

    return {
        "score": round(weighted_mean, 6),
        "article_count": len(scored),
        "effective_n": round(effective_n, 2),
        "dispersion": round(math.sqrt(variance), 6),
        "label_counts": label_counts,
        "uncertain_share": round(uncertain / len(scored), 4),
        "as_of": as_of.isoformat(),
        "limitations": [
            "sentiment polarity is not an expected return",
            "scores are model output, not calibrated probabilities",
            "recency-weighted with a 3-day half-life",
        ],
    }
