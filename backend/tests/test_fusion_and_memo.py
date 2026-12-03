from datetime import UTC, date, datetime

from backend.evidence.envelope import Evidence, Provenance
from backend.research.memo import build_memo
from backend.signals.fusion import (
    fuse,
    regime_component,
    sentiment_component,
    technical_component,
)

PROV = Provenance(source="test", as_of=datetime(2026, 12, 1, 18, 30, tzinfo=UTC))

QUOTE = {
    "symbol": "RELIANCE",
    "name": "Reliance Industries",
    "date": "2026-12-01",
    "last": 1284.5,
    "return_1d": 0.0042,
    "return_20d": 0.0631,
    "vol_20d_annualised": 0.205,
    "max_drawdown_1y": -0.177,
    "volume": 1_234_567,
    "sector": "Energy",
}
SENTIMENT = {
    "score": 0.32,
    "article_count": 8,
    "effective_n": 5.2,
    "dispersion": 0.21,
    "uncertain_share": 0.125,
    "top_articles": [],
}
REGIME = {
    "state_id": 1,
    "state_label": "Bullish / Low volatility",
    "probabilities": {"0": 0.1, "1": 0.7, "2": 0.2},
    "model_id": "hmm-reliance-3s-2026-12-01-s7",
    "inference_mode": "causal_filter",
}


def ev(kind, data):
    return Evidence.mint(kind=kind, data=data, provenance=PROV, key=f"{kind}:test")


def test_all_positive_gives_positive_status():
    out = fuse([technical_component(QUOTE), sentiment_component(SENTIMENT), regime_component(REGIME)])
    assert out["status"] == "POSITIVE_EVIDENCE"
    assert out["net_direction"] == 3


def test_conflicting_signals_give_mixed_status():
    bearish_quote = dict(QUOTE, return_20d=-0.08)
    bullish_sentiment = dict(SENTIMENT, score=0.6)
    out = fuse([technical_component(bearish_quote), sentiment_component(bullish_sentiment)])
    assert out["status"] in {"MIXED_EVIDENCE", "MODEL_DISAGREEMENT"}
    assert out["disagreements"]


def test_no_news_is_reported_as_missing_information():
    empty = dict(SENTIMENT, score=None, article_count=0)
    out = fuse([technical_component(QUOTE), sentiment_component(empty)])
    assert any("no news coverage" in d for d in out["disagreements"])


def test_no_components_is_insufficient_data():
    assert fuse([])["status"] == "INSUFFICIENT_DATA"


def test_memo_cites_every_section_and_numbers_come_from_evidence():
    quote = ev("quote", QUOTE)
    regime = ev("regime", REGIME)
    sentiment = ev("sentiment", SENTIMENT)
    memo = build_memo(symbol="RELIANCE", as_of=date(2026, 12, 1), quote=quote, regime=regime, sentiment=sentiment)

    md = memo.data["markdown"]
    assert memo.kind == "memo"
    assert "# RELIANCE" in md
    assert "1,284.50" in md
    assert "Bullish / Low volatility" in md
    assert "8 articles" in md
    assert "## Limitations" in md
    assert "not investment advice" in md
    for evidence_id in (quote.id, regime.id, sentiment.id):
        assert evidence_id in memo.data["evidence_ids"]
        assert evidence_id in md


def test_memo_without_regime_still_builds():
    quote = ev("quote", QUOTE)
    memo = build_memo(symbol="RELIANCE", as_of=date(2026, 12, 1), quote=quote, regime=None, sentiment=None)
    assert "## Regime" not in memo.data["markdown"]
    assert memo.data["status"] in {"POSITIVE_EVIDENCE", "INSUFFICIENT_DATA", "MIXED_EVIDENCE"}


def test_memo_is_deterministic():
    quote = ev("quote", QUOTE)
    a = build_memo(symbol="RELIANCE", as_of=date(2026, 12, 1), quote=quote, regime=None, sentiment=None)
    b = build_memo(symbol="RELIANCE", as_of=date(2026, 12, 1), quote=quote, regime=None, sentiment=None)
    assert a.data["markdown"] == b.data["markdown"]
