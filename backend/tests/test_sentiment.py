import json
from datetime import UTC, datetime, timedelta

from backend.sentiment.aggregate import aggregate
from backend.sentiment.article import Article, canonicalise, near_duplicate, parse_feed
from backend.sentiment.entities import link_entities
from backend.sentiment.scorer import LexiconScorer
from backend.sentiment.service import NewsService

RSS = """<?xml version="1.0"?>
<rss version="2.0"><channel>
  <item>
    <title>Reliance Industries beats estimates as profit rises</title>
    <link>https://example.com/a?utm_source=x</link>
    <description>Quarterly profit rose sharply.</description>
    <pubDate>Mon, 01 Dec 2025 10:00:00 GMT</pubDate>
  </item>
  <item>
    <title>Infosys flags weak deal pipeline, shares fall</title>
    <link>https://example.com/b</link>
    <description>Margins under pressure.</description>
    <pubDate>Tue, 02 Dec 2025 09:00:00 GMT</pubDate>
  </item>
</channel></rss>"""


def article(title, days_ago=0, symbol="RELIANCE", relevance=0.9, score=0.5, uncertain=False):
    now = datetime.now(UTC)
    return {
        "title": title,
        "publisher": "TEST",
        "url": f"https://example.com/{abs(hash(title))}",
        "published_at": now - timedelta(days=days_ago),
        "relevance": relevance,
        "confidence": 0.8,
        "uncertain": uncertain,
        "label": "positive" if score > 0 else "negative",
        "directional": score,
    }


# ---------------------------------------------------------------- canonical url
def test_tracking_parameters_are_stripped():
    assert canonicalise("https://Example.com/a/?utm_source=x&id=2#top") == "https://example.com/a?id=2"


def test_parser_handles_rss():
    items = parse_feed(RSS, "Example Wire")
    assert len(items) == 2
    assert items[0].publisher == "Example Wire"
    assert items[0].canonical_url == "https://example.com/a"
    assert items[1].published_at.year == 2025


# ------------------------------------------------------------------- dedupe
def test_duplicate_url_is_not_stored_twice(tmp_path):
    svc = NewsService(tmp_path / "news.jsonl")
    first = svc.ingest_feed(RSS, "Wire")
    second = svc.ingest_feed(RSS, "Wire")
    assert first["new"] == 2
    assert second["new"] == 0 and second["duplicates"] == 2
    assert len(svc.load()) == 2


def test_near_duplicate_titles_are_dropped(tmp_path):
    svc = NewsService(tmp_path / "news.jsonl")
    svc.ingest_feed(RSS, "Wire")
    syndicated = RSS.replace("https://example.com/a?utm_source=x", "https://other.com/copy")
    result = svc.ingest_feed(syndicated, "Other Wire")
    assert result["new"] == 0, "a syndicated copy must not count twice"


def test_near_duplicate_similarity():
    a = Article("u1", "u1", "Reliance beats profit estimates", "", "P", datetime.now(UTC), datetime.now(UTC), "h1")
    b = Article("u2", "u2", "Reliance beats profit estimates", "", "P", datetime.now(UTC), datetime.now(UTC), "h2")
    assert near_duplicate(a, b)


# ----------------------------------------------------------------- entities
def test_entity_linking_finds_ticker():
    hits = link_entities("RELIANCE reported record profit")
    assert hits[0]["symbol"] == "RELIANCE"
    assert hits[0]["matched_on"] == "ticker"


def test_entity_linking_finds_company_name():
    hits = {h["symbol"] for h in link_entities("Infosys won a large deal")}
    assert "INFY" in hits


def test_entity_linking_ignores_unrelated_text():
    assert link_entities("The weather in Mumbai was warm") == []


def test_shared_index_alias_does_not_link_every_index():
    # "Nifty" alone appears in all three index names; only an explicit name matches.
    assert {h["symbol"] for h in link_entities("Nifty ends flat in a quiet session")} == set()
    assert {h["symbol"] for h in link_entities("Nifty Bank rallies as lenders gain")} == {"NIFTYBANK"}
    assert "NIFTY50" in {h["symbol"] for h in link_entities("Nifty 50 closes at a record")}


# ------------------------------------------------------------------ scorer
def test_lexicon_scores_positive_and_negative():
    scorer = LexiconScorer()
    assert scorer.score("Profit beats estimates, shares surge").label == "positive"
    assert scorer.score("Loss widens, probe launched, shares fall").label == "negative"


def test_lexicon_marks_uncertain_when_no_signal():
    result = LexiconScorer().score("The company held its annual meeting")
    assert result.uncertain is True
    assert result.label == "neutral"


def test_negation_reduces_positivity():
    scorer = LexiconScorer()
    plain = scorer.score("profit beats estimates")
    negated = scorer.score("profit fails to beat estimates")
    assert negated.negative > plain.negative
    assert negated.label != "positive"


# --------------------------------------------------------------- aggregation
def test_aggregate_counts_effective_n_and_dispersion():
    rows = [article(f"good {i}", days_ago=i, score=0.6) for i in range(5)]
    out = aggregate(rows)
    assert out["article_count"] == 5
    assert 0 < out["effective_n"] <= 5
    assert out["dispersion"] is not None
    assert out["label_counts"]["positive"] == 5


def test_aggregation_weights_recent_articles_more():
    recent_bad = [article("recent", days_ago=0, score=-0.9)]
    old_good = [article("old", days_ago=60, score=0.9)]
    out = aggregate(recent_bad + old_good)
    assert out["score"] < 0, "a 60-day-old article should barely move a 3-day half-life"


def test_empty_aggregate_is_explicit():
    out = aggregate([])
    assert out["score"] is None
    assert out["article_count"] == 0
    assert out["limitations"]


# ------------------------------------------------------------------ service
def test_sentiment_evidence_is_grounded(tmp_path):
    svc = NewsService(tmp_path / "news.jsonl")
    svc.ingest_sample()
    ev = svc.sentiment("RELIANCE")

    assert ev.kind == "sentiment"
    assert ev.data["article_count"] >= 1
    assert ev.data["model_version"] == "lexicon-v1"
    assert ev.provenance.model_version == "lexicon-v1"
    assert any("not an expected return" in lim for lim in ev.provenance.limitations)
    json.dumps(ev.data, default=str)  # must be serialisable


def test_sentiment_for_symbol_without_news(tmp_path):
    svc = NewsService(tmp_path / "news.jsonl")
    ev = svc.sentiment("SBIN")
    assert ev.data["article_count"] == 0
    assert ev.data["score"] is None
    assert "MISSING_SESSION" in ev.provenance.quality
