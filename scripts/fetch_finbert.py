"""Download and verify the pinned FinBERT weights.

This is a one-off preparation step. It fails loudly if the optional dependencies
or weights are unavailable; the terminal will not silently fall back to the
lexicon when `SKEABERG_SENTIMENT_SCORER=finbert`.
"""

from __future__ import annotations

from backend.core.config import settings
from backend.sentiment.scorer import FinBertScorer


def main() -> int:
    scorer = FinBertScorer(
        model_name=settings().finbert_model,
        revision=settings().finbert_revision,
    )
    result = scorer.score("Reliance Industries beats estimates as profit rises.")
    print(f"model: {scorer.model_version}")
    print(
        "sample: "
        f"{result.label} positive={result.positive:.4f} "
        f"neutral={result.neutral:.4f} negative={result.negative:.4f} "
        f"uncertain={result.uncertain}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
