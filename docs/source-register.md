# Source and rights register

Status: engineering record, not legal advice. Every source used by Skeaberg must
have an entry here before it is connected to a user-facing result.

**Current public-redistribution position:** no source in this repository is
cleared for unrestricted public redistribution. The local checkout is a
personal/research build. A public deployment needs a reviewed licence or written
permission for each displayed source.

| Source | Data | Access / freshness | Current status | Constraint |
|---|---|---|---|---|
| NSE UDiFF bhavcopy | EOD OHLCV for cash equities | Free archive; next-day EOD | Research/personal use only | Do not treat public access as a redistribution licence. Public display needs a licensed path. |
| NSE index close archive | NIFTY index history | Free archive; EOD | Research/personal use only | Same as bhavcopy. SENSEX is not in the NSE archive. |
| NSE corporate actions API | Splits, bonuses, dividends | Free archive; event-driven | Research/personal use only | Parser rejects unprovable actions; public display rights unresolved. |
| NSE holiday master | Trading calendar | Free archive; annual | Research/personal use only | Used to avoid false missing-session warnings. |
| Yahoo Finance via `yfinance` | History and last-trade overlay | Unofficial; possibly delayed | Personal research only | Not exchange-grade. No redistribution right. UI labels it as an unofficial overlay and exposes staleness. |
| Indian-Stock-Market-API | Live listed-equity quotes | Third-party worker; configuration-dependent | Unreviewed | Disabled by default. Do not enable for a public app without reviewing the provider terms. |
| RSS feeds (Economic Times, Business Standard, Google News) | Headlines, links, timestamps | Publisher feeds | Metadata and attribution only | Store headline/link/summary; do not republish full article text. Publisher terms still apply. |
| ProsusAI FinBERT (`ProsusAI/finbert@0bc2ac1…`) | Sentiment model weights | Local inference | **CC-BY-NC-SA-4.0** | Non-commercial. Commercial use requires permission or a different model. |
| SEC EDGAR Form 6-K, Exhibit 99.10 | Infosys consolidated quarterly P&L (Ind AS, INR crore) | Public archive; filed 2026 | Public-record access; company-authored content terms not separately reviewed | Implemented for INFY only. Research/personal use in this build. It is not the NSE/BSE filing and may differ. Public display needs a review of the exhibit content terms. |
| LLM provider | Planning, synthesis | **Not selected** | **Blocking for orchestration** | Requires data-retention, privacy, cost and output-schema review. No key is committed. |

## Rules

1. A source without a reviewed rights status cannot feed a public result.
2. Derived metrics inherit the tightest constraint of their inputs.
3. A provider failure must produce an explicit unavailable/degraded state; never
   substitute synthetic or lower-quality data.
4. Store the source record id, retrieval time, reporting period, units, currency
   and calculation lineage with every derived value.
5. Keep credentials server-side; do not log holdings, private documents or raw
   prompts by default.
6. Re-review this register before changing a local research build into a public
   product.

## Next action

The first fundamentals path is recorded in
`docs/adr/0002-sec-filings-fundamentals.md` and implemented for Infosys only:
four reported quarters plus prior-year comparatives from SEC Form 6-K exhibits.

Next steps, in order:

- Keep public display of the SEC exhibit behind a review of the company-authored
  content terms. Do not describe SEC access as a redistribution licence.
- Expand company coverage only when each new filing shape has a parser and tests.
  SEC coverage does not extend to the rest of the NSE universe.
- Add a licensed source, or reviewed exchange XBRL terms, before claiming broad
  Indian-market fundamentals coverage.
- No LLM synthesis until the existing lineage, metric and citation tests continue
  to pass for every new company and field.
