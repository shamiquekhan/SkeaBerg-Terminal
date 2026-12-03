"""Article to instrument linking.

An article that mentions a company is not necessarily about it. Every link
carries a confidence and the rule that produced it, and relevance is kept
separate from sentiment -- a negative article about a supplier is not negative
for the company that buys from it.
"""

from __future__ import annotations

import re

from backend.data import universe

SUFFIXES = ("limited", "ltd", "industries", "corporation", "corp", "company", "plc")
STOPWORDS = {"the", "and", "of", "india", "indian", "bank", "services", "enterprises"}


def _alias_tokens(name: str) -> list[str]:
    tokens = [t for t in re.findall(r"[A-Za-z&]+", name.lower()) if t not in STOPWORDS]
    return [t for t in tokens if t not in SUFFIXES and len(t) >= 5]


def link_entities(text: str, threshold: float = 0.5) -> list[dict]:
    """Return [{symbol, relevance, matched_on}] sorted by relevance."""
    lowered = text.lower()
    found: dict[str, dict] = {}

    for entry in universe.UNIVERSE:
        symbol = entry.symbol

        # Exact ticker as a standalone token: strongest signal.
        if len(symbol) >= 3 and re.search(rf"\b{re.escape(symbol)}\b", text):
            found[symbol] = {"symbol": symbol, "relevance": 0.95, "matched_on": "ticker"}
            continue

        # Full company name.
        if entry.name.lower() in lowered:
            found[symbol] = {"symbol": symbol, "relevance": 0.85, "matched_on": "name"}
            continue

        # Index names share generic words ("Nifty 50", "Nifty Bank", "Nifty IT"),
        # so any single alias token would link one mention of "Nifty" to all of
        # them. Indices must be named explicitly; tickers and full names still match.
        if entry.is_index:
            continue

        # A distinctive word from the name (e.g. "Reliance", "Infosys").
        for token in _alias_tokens(entry.name):
            if re.search(rf"\b{re.escape(token)}\b", lowered):
                found[symbol] = {"symbol": symbol, "relevance": 0.6, "matched_on": f"alias:{token}"}
                break

    return sorted(
        (v for v in found.values() if v["relevance"] >= threshold),
        key=lambda v: (-v["relevance"], v["symbol"]),
    )


def link_article(article) -> list[dict]:
    text = f"{article.title} {article.summary}"
    article.entities = link_entities(text)
    return article.entities
