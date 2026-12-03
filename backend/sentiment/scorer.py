"""Sentiment scorers.

The terminal ships with a deterministic lexicon scorer so the pipeline is
testable and offline. FinBERT is available as an optional adapter with the same
interface -- it is *not* installed here, and a missing model must fail loudly
rather than silently degrade.

Both return all three class probabilities plus an explicit ``uncertain`` state,
because a softmax score is not a calibrated probability (GUIDE_2 SS9.5).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

# Small, auditable finance lexicon. Weak but honest: it exists so the pipeline
# has a baseline to beat, not to be the product's final model.
POSITIVE = {
    "beat", "beats", "profit", "profits", "growth", "grew", "surge", "surges", "record",
    "upgrade", "upgraded", "outperform", "dividend", "expansion", "win", "wins", "approval",
    "approved", "strong", "rise", "rises", "rose", "gain", "gains", "higher", "boost",
    "contract", "order", "buyback", "bonus", "improve", "improved", "recovery", "rebound",
}
NEGATIVE = {
    "loss", "losses", "fall", "falls", "fell", "decline", "declines", "miss", "misses",
    "downgrade", "downgraded", "underperform", "probe", "investigation", "fraud", "penalty",
    "fine", "lawsuit", "default", "downturn", "weak", "lower", "cut", "cuts", "warning",
    "resign", "resignation", "halt", "recall", "strike", "layoff", "layoffs", "slump",
}
NEGATORS = {"not", "no", "never", "without", "fails", "failed", "unlikely"}


@dataclass(frozen=True)
class SentimentScore:
    positive: float
    neutral: float
    negative: float
    label: str
    confidence: float
    uncertain: bool
    model_version: str

    def directional(self) -> float:
        """p(positive) - p(negative). A description of tone, not a return forecast."""
        return round(self.positive - self.negative, 6)


class Scorer(Protocol):
    model_version: str

    def score(self, text: str) -> SentimentScore: ...


class LexiconScorer:
    """Deterministic bag-of-words baseline with negation handling."""

    model_version = "lexicon-v1"
    uncertain_below = 0.15

    def score(self, text: str) -> SentimentScore:
        import re

        tokens = re.findall(r"[a-z']+", text.lower())
        pos = neg = 0
        for i, tok in enumerate(tokens):
            window = tokens[max(0, i - 2) : i]
            flip = any(w in NEGATORS for w in window)
            if tok in POSITIVE:
                neg += 1 if flip else 0
                pos += 0 if flip else 1
            elif tok in NEGATIVE:
                pos += 1 if flip else 0
                neg += 0 if flip else 1

        total = pos + neg
        if total == 0:
            return SentimentScore(0.1, 0.8, 0.1, "neutral", 0.0, True, self.model_version)

        # Confidence grows with the number of opinionated terms, saturating.
        confidence = round(min(1.0, total / 4.0), 4)
        share = pos / total
        neutral = max(0.05, 0.6 - 0.12 * total)
        pos_p = round((1 - neutral) * share, 4)
        neg_p = round((1 - neutral) * (1 - share), 4)
        label = "positive" if pos_p > neg_p else "negative" if neg_p > pos_p else "neutral"
        uncertain = confidence < self.uncertain_below
        return SentimentScore(pos_p, round(neutral, 4), neg_p, label, confidence, uncertain, self.model_version)


class FinBertScorer:
    """Optional FinBERT adapter.

    Deliberately lazy: importing transformers costs seconds and gigabytes. If it
    is not installed, say so -- never fall back silently, because a silent
    fallback changes the meaning of every stored score.
    """

    model_version = "ProsusAI/finbert"

    def __init__(self, model_name: str = "ProsusAI/finbert", revision: str | None = None) -> None:
        try:
            from transformers import pipeline  # noqa: F401
        except ImportError as exc:  # pragma: no cover - optional path
            raise ImportError(
                "FinBERT requires `pip install torch transformers` "
                "(`pip install -e '.[finbert]'`). The terminal runs on the "
                "lexicon scorer without it."
            ) from exc
        self._model_name = model_name
        self._revision = revision
        self.model_version = f"{model_name}@{revision or 'default'}"
        self._pipe = None

    def _load(self):  # pragma: no cover - optional path
        from transformers import pipeline

        if self._pipe is None:
            self._pipe = pipeline(
                "text-classification",
                model=self._model_name,
                revision=self._revision,
                top_k=None,
                truncation=True,
            )
        return self._pipe

    def score(self, text: str) -> SentimentScore:  # pragma: no cover - optional path
        out = self._load()(text[:2000])[0]
        probs = {row["label"].lower(): float(row["score"]) for row in out}
        pos = probs.get("positive", 0.0)
        neg = probs.get("negative", 0.0)
        neu = probs.get("neutral", 0.0)
        top = max(pos, neg, neu)
        label = "positive" if top == pos else "negative" if top == neg else "neutral"
        return SentimentScore(
            positive=round(pos, 4),
            neutral=round(neu, 4),
            negative=round(neg, 4),
            label=label,
            confidence=round(top, 4),
            uncertain=top < 0.55,
            model_version=self.model_version,
        )
