"""Article model, ingestion and deduplication.

Provenance discipline from GUIDE_2 SS9.1: keep the canonical URL, publisher,
published time, fetch time, extraction status and a text hash. Deduplicate
syndicated copies, because ten copies of one wire story are one observation, not
ten.
"""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

TRACKING_PREFIXES = ("utm_", "fbclid", "gclid", "ref", "source")


@dataclass
class Article:
    url: str
    canonical_url: str
    title: str
    summary: str
    publisher: str
    published_at: datetime
    fetched_at: datetime
    text_hash: str
    guid: str = ""
    entities: list[dict] = field(default_factory=list)
    sentiment: dict | None = None

    def to_dict(self) -> dict:
        payload = asdict(self)
        payload["published_at"] = self.published_at.isoformat()
        payload["fetched_at"] = self.fetched_at.isoformat()
        return payload

    @classmethod
    def from_dict(cls, payload: dict) -> Article:
        data = dict(payload)
        data["published_at"] = datetime.fromisoformat(data["published_at"])
        data["fetched_at"] = datetime.fromisoformat(data["fetched_at"])
        return cls(**data)


def canonicalise(url: str) -> str:
    """Strip tracking parameters, fragments and trailing slashes."""
    try:
        parts = urlparse(url.strip())
    except ValueError:
        return url.strip()
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if not k.lower().startswith(TRACKING_PREFIXES)
    ]
    path = parts.path.rstrip("/") or "/"
    return urlunparse((parts.scheme or "https", parts.netloc.lower(), path, "", urlencode(query), ""))


def text_hash(title: str, summary: str) -> str:
    return hashlib.sha256(f"{title.strip().lower()}|{summary.strip().lower()}".encode()).hexdigest()[:32]


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2}


def near_duplicate(a: Article, b: Article, threshold: float = 0.8) -> bool:
    """Title-token Jaccard similarity. Cheap, explainable, good enough for wires."""
    ta, tb = _tokens(a.title), _tokens(b.title)
    if not ta or not tb:
        return False
    jaccard = len(ta & tb) / len(ta | tb)
    return jaccard >= threshold


def parse_feed(xml_text: str, publisher: str, fetched_at: datetime | None = None) -> list[Article]:
    """Parse RSS 2.0 or Atom into Articles. Stdlib only, no network here."""
    fetched_at = fetched_at or datetime.now(UTC)
    root = ET.fromstring(xml_text)

    articles: list[Article] = []
    rss_items = root.findall(".//item")
    if rss_items:
        for item in rss_items:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            if not title or not link:
                continue
            summary = (item.findtext("description") or "").strip()
            pub = item.findtext("pubDate")
            try:
                published = parsedate_to_datetime(pub) if pub else fetched_at
            except (TypeError, ValueError):
                published = fetched_at
            articles.append(
                Article(
                    url=link,
                    canonical_url=canonicalise(link),
                    title=title,
                    summary=re.sub(r"<[^>]+>", "", summary)[:2000],
                    publisher=publisher,
                    published_at=published,
                    fetched_at=fetched_at,
                    text_hash=text_hash(title, summary),
                    guid=(item.findtext("guid") or "").strip(),
                )
            )
        return articles

    ns = {"a": "http://www.w3.org/2005/Atom"}
    for entry in root.findall(".//a:entry", ns):
        title = (entry.findtext("a:title", default="", namespaces=ns) or "").strip()
        link_el = entry.find("a:link", ns)
        link = (link_el.get("href") if link_el is not None else "") or ""
        if not title or not link:
            continue
        summary = (entry.findtext("a:summary", default="", namespaces=ns) or "").strip()
        published_raw = entry.findtext("a:updated", default="", namespaces=ns)
        try:
            published = datetime.fromisoformat(published_raw.replace("Z", "+00:00"))
        except ValueError:
            published = fetched_at
        articles.append(
            Article(
                url=link,
                canonical_url=canonicalise(link),
                title=title,
                summary=summary[:2000],
                publisher=publisher,
                published_at=published,
                fetched_at=fetched_at,
                text_hash=text_hash(title, summary),
                guid=(entry.findtext("a:id", default="", namespaces=ns) or "").strip(),
            )
        )
    return articles
