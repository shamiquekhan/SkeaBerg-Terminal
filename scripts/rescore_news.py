"""Re-score every stored news article with the configured sentiment model.

Use this after switching `SKEABERG_SENTIMENT_SCORER` (for example lexicon -> finbert)
so the stored scores carry one model version instead of a silent mixture.
"""

from __future__ import annotations

from backend.sentiment.service import NewsService


def main() -> int:
    service = NewsService()
    print(f"scorer: {service.scorer.model_version}")
    result = service.rescore()
    print(f"rescored {result['rescored']} articles with {result['scorer']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
