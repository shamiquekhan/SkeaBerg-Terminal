"""News service: ingest, deduplicate, link, score, aggregate.

Storage is a JSONL file rather than a database because the volume is small and
the file is auditable by hand. Ingest is idempotent: re-running the same feed
adds nothing.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from backend.core.config import settings
from backend.core.http import open_url
from backend.evidence.envelope import Evidence, Provenance
from backend.sentiment.aggregate import aggregate
from backend.sentiment.article import Article, canonicalise, near_duplicate, parse_feed
from backend.sentiment.entities import link_article
from backend.sentiment.scorer import FinBertScorer, LexiconScorer, Scorer

IST = ZoneInfo("Asia/Kolkata")
_UA = "Mozilla/5.0 (compatible; skeaberg-research-terminal/0.1)"


def default_scorer() -> Scorer:
    """Pick the scorer from configuration. A missing FinBERT fails loudly."""
    name = settings().sentiment_scorer.strip().lower()
    if name in {"finbert", "prosusai", "prosusai/finbert"}:
        return FinBertScorer(
            model_name=settings().finbert_model,
            revision=settings().finbert_revision,
        )
    if name == "lexicon":
        return LexiconScorer()
    raise ValueError(f"unknown SKEABERG_SENTIMENT_SCORER: {name}")


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


class NewsService:
    def __init__(self, path: Path | str | None = None, scorer: Scorer | None = None) -> None:
        self.path = (
            Path(path)
            if path is not None
            else settings().data_dir / "processed" / "news" / "articles.jsonl"
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.scorer = scorer or default_scorer()
        self._articles: list[Article] | None = None

    # ------------------------------------------------------------------ store
    def load(self) -> list[Article]:
        if self._articles is not None:
            return self._articles
        if not self.path.exists():
            self._articles = []
            return self._articles
        items: list[Article] = []
        for line in self.path.read_text().splitlines():
            if line.strip():
                try:
                    items.append(Article.from_dict(json.loads(line)))
                except (json.JSONDecodeError, TypeError, KeyError):
                    continue
        self._articles = items
        return items

    def _persist(self) -> None:
        with self.path.open("w") as fh:
            for article in self._articles or []:
                fh.write(json.dumps(article.to_dict(), default=str) + "\n")

    # ----------------------------------------------------------------- ingest
    def ingest(self, articles: list[Article], *, score: bool = True) -> dict[str, int]:
        existing = self.load()
        known_urls = {a.canonical_url for a in existing}
        new_count = duplicate_count = 0

        for article in articles:
            article.canonical_url = canonicalise(article.url)
            article.published_at = _aware(article.published_at)
            article.fetched_at = _aware(article.fetched_at)

            if article.canonical_url in known_urls:
                duplicate_count += 1
                continue
            if any(near_duplicate(article, prev) for prev in existing[-200:]):
                duplicate_count += 1
                continue

            link_article(article)
            if score:
                result = self.scorer.score(f"{article.title}. {article.summary}")
                article.sentiment = {
                    "positive": result.positive,
                    "neutral": result.neutral,
                    "negative": result.negative,
                    "label": result.label,
                    "confidence": result.confidence,
                    "uncertain": result.uncertain,
                    "directional": result.directional(),
                    "model_version": result.model_version,
                }
            existing.append(article)
            known_urls.add(article.canonical_url)
            new_count += 1

        if new_count:
            self._persist()
        return {"new": new_count, "duplicates": duplicate_count, "total": len(existing)}

    def ingest_feed(self, xml_text: str, publisher: str, *, score: bool = True) -> dict[str, int]:
        return self.ingest(parse_feed(xml_text, publisher), score=score)

    def ingest_url(self, url: str, publisher: str, *, score: bool = True) -> dict[str, int]:
        with open_url(url, headers={"User-Agent": _UA}, timeout=20) as resp:
            payload = resp.read().decode("utf-8", errors="replace")
        return self.ingest_feed(payload, publisher, score=score)

    # ------------------------------------------------------------------ query
    def articles(
        self,
        symbol: str | None = None,
        start: date | None = None,
        end: date | None = None,
    ) -> list[Article]:
        items = self.load()
        if symbol is not None:
            symbol = symbol.upper()
            items = [a for a in items if any(e["symbol"] == symbol for e in a.entities)]
        if start is not None:
            items = [a for a in items if a.published_at.date() >= start]
        if end is not None:
            items = [a for a in items if a.published_at.date() <= end]
        return sorted(items, key=lambda a: a.published_at, reverse=True)

    # -------------------------------------------------------------- sentiment
    def sentiment(
        self,
        symbol: str,
        start: date | None = None,
        end: date | None = None,
    ) -> Evidence:
        symbol = symbol.upper()
        items = self.articles(symbol, start, end)
        scored: list[dict[str, Any]] = []
        for article in items:
            sentiment = article.sentiment or {}
            if not sentiment:
                continue
            relevance = next(
                (e["relevance"] for e in article.entities if e["symbol"] == symbol), 0.5
            )
            scored.append(
                {
                    "directional": sentiment.get("directional", 0.0),
                    "label": sentiment.get("label", "neutral"),
                    "confidence": sentiment.get("confidence", 0.0),
                    "uncertain": sentiment.get("uncertain", True),
                    "relevance": relevance,
                    "published_at": article.published_at,
                    "title": article.title,
                    "publisher": article.publisher,
                    "url": article.url,
                }
            )

        as_of = datetime.now(UTC)
        summary = aggregate(scored, as_of=as_of)
        window_start = start or (min((a.published_at.date() for a in items), default=None))
        window_end = end or (max((a.published_at.date() for a in items), default=None))

        data = {
            "symbol": symbol,
            "start": str(window_start) if window_start else None,
            "end": str(window_end) if window_end else None,
            "score": summary["score"],
            "article_count": summary["article_count"],
            "effective_n": summary["effective_n"],
            "dispersion": summary["dispersion"],
            "label_counts": summary["label_counts"],
            "uncertain_share": summary["uncertain_share"],
            "model_version": self.scorer.model_version,
            "coverage_note": (
                "no articles ingested yet; run scripts/ingest_news.py or POST /api/v1/news/ingest"
                if not self.load()
                else None
            ),
            "top_articles": [
                {
                    "title": row["title"],
                    "publisher": row["publisher"],
                    "url": row["url"],
                    "published_at": row["published_at"].isoformat(),
                    "label": row["label"],
                    "directional": row["directional"],
                }
                for row in sorted(scored, key=lambda r: r["published_at"], reverse=True)[:5]
            ],
        }

        provenance_as_of = (
            max(a.published_at for a in items)
            if items
            else datetime.combine(date.today(), datetime.min.time(), tzinfo=IST)
        )
        provenance = Provenance(
            source=f"news:{self.scorer.model_version}",
            source_ref=str(self.path),
            as_of=provenance_as_of,
            model_version=self.scorer.model_version,
            quality=["VALID"] if items else ["MISSING_SESSION"],
            limitations=list(summary["limitations"])
            + [
                "entity linking is rule-based and carries false positives",
                "English-language sources only in this build",
            ],
        )
        key = f"sentiment:{symbol}:{data['start']}:{data['end']}:{data['article_count']}:{self.scorer.model_version}"
        return Evidence.mint(kind="sentiment", data=data, provenance=provenance, key=key)

    def coverage(self) -> dict:
        items = self.load()
        publishers: dict[str, int] = {}
        for a in items:
            publishers[a.publisher] = publishers.get(a.publisher, 0) + 1
        return {
            "articles": len(items),
            "publishers": publishers,
            "earliest": str(min((a.published_at.date() for a in items), default="")),
            "latest": str(max((a.published_at.date() for a in items), default="")),
            "scorer": self.scorer.model_version,
            "path": str(self.path),
        }

    def ingest_sample(self) -> dict[str, int]:
        """Seed with clearly-labelled sample headlines so the panel is not empty.

        These exist to exercise the pipeline, not to describe real events.
        """
        now = datetime.now(UTC)
        samples = [
            ("Reliance Industries beats estimates as profit rises", "positive"),
            ("Infosys flags weak deal pipeline, shares fall", "negative"),
            ("TCS wins multi-year contract from European client", "positive"),
            ("HDFC Bank faces probe into service charges", "negative"),
            ("ITC reports flat quarterly growth", "neutral"),
            ("NIFTY 50 ends higher as banks rally", "positive"),
        ]
        articles = [
            Article(
                url=f"https://example.invalid/sample/{i}",
                canonical_url=f"https://example.invalid/sample/{i}",
                title=title,
                summary="Sample headline ingested to exercise the sentiment pipeline.",
                publisher="SAMPLE",
                published_at=now - timedelta(days=i),
                fetched_at=now,
                text_hash=f"sample{i}",
            )
            for i, (title, _) in enumerate(samples)
        ]
        return self.ingest(articles)

    def rescore(self) -> dict[str, int | str]:
        """Re-run the configured scorer over every stored article.

        Used when switching from the lexicon baseline to FinBERT: stored scores
        are replaced with one model version, never silently mixed.
        """
        items = self.load()
        for article in items:
            result = self.scorer.score(f"{article.title}. {article.summary}")
            article.sentiment = {
                "positive": result.positive,
                "neutral": result.neutral,
                "negative": result.negative,
                "label": result.label,
                "confidence": result.confidence,
                "uncertain": result.uncertain,
                "directional": result.directional(),
                "model_version": result.model_version,
            }
        if items:
            self._persist()
        return {"rescored": len(items), "scorer": self.scorer.model_version}
