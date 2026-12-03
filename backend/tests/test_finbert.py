from __future__ import annotations

import pytest


def test_finbert_scores_and_reports_pinned_version():
    pytest.importorskip("transformers", reason="optional FinBERT extra is not installed")
    from backend.core.config import settings
    from backend.sentiment.scorer import FinBertScorer

    scorer = FinBertScorer(
        model_name=settings().finbert_model,
        revision=settings().finbert_revision,
    )
    result = scorer.score("Reliance Industries beats estimates as profit rises.")
    assert result.model_version.startswith("ProsusAI/finbert@")
    assert result.positive + result.neutral + result.negative == pytest.approx(1.0, abs=1e-3)
    assert result.label in {"positive", "neutral", "negative"}
