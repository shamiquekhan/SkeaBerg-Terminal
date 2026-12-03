"""Ingest news from RSS feeds.

Feeds are configuration, not code: pass URLs on the command line or put them in
`config/feeds.txt` (one `publisher|url` per line). Respect each publisher's terms
and robots rules; this script does not bypass access controls.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from backend.sentiment.service import NewsService

FEEDS_FILE = Path("config/feeds.txt")


def load_feeds(path: Path) -> list[tuple[str, str]]:
    if not path.exists():
        return []
    feeds: list[tuple[str, str]] = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        publisher, _, url = line.partition("|")
        if url:
            feeds.append((publisher.strip(), url.strip()))
    return feeds


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest RSS feeds into the news store")
    parser.add_argument("--feed", action="append", default=[], help="publisher|url (repeatable)")
    parser.add_argument("--sample", action="store_true", help="seed clearly-labelled sample headlines")
    parser.add_argument("--feeds-file", default=str(FEEDS_FILE))
    args = parser.parse_args()

    service = NewsService()

    if args.sample:
        print(f"sample: {service.ingest_sample()}")

    feeds = [(p, u) for item in args.feed for p, _, u in [item.partition("|")] if u]
    feeds += load_feeds(Path(args.feeds_file))

    for publisher, url in feeds:
        try:
            result = service.ingest_url(url, publisher)
            print(f"  {publisher:<24} new={result['new']:<4} duplicates={result['duplicates']}")
        except Exception as exc:  # noqa: BLE001 - a dead feed must not stop the run
            print(f"  {publisher:<24} FAILED: {exc}")

    print(f"\ncoverage: {service.coverage()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
