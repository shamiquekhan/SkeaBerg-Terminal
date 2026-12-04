# ADR 0002 — SEC 6-K filings as the first fundamentals source

**Status:** accepted
**Date:** 2026-12-04
**Deciders:** project owner
**Related:** `docs/source-register.md`, `backend/fundamentals/`, `scripts/ingest_fundamentals_sec.py`

## Context

The terminal needs reported financial statements before it can support company
research. Market prices alone cannot answer "what did the company earn?" and a
model cannot be allowed to recall numbers from training data.

The available paths were reviewed against two constraints: the data must be
traceable to a document a reader can open, and its terms must allow the use this
repository makes of it.

| Candidate | Finding |
|---|---|
| NSE / BSE exchange filings and XBRL | The public endpoints returned 403/404 from this environment, and the redistribution terms are unresolved. A public display would need a reviewed licence. |
| Yahoo / `yfinance` fundamentals | An unofficial derivative of an underlying filing, with no redistribution right and incomplete history. Not acceptable as the primary evidence record. |
| Licensed Indian fundamentals vendor | The correct long-term path for broad coverage, but no contract or trial with redistribution rights exists today. |
| SEC EDGAR Form 6-K | Public, stable, documented access; Infosys files its Ind AS consolidated results as Exhibit 99.10, in INR crore, the same statement published in India. |

Infosys is an SEC foreign private issuer, so its quarterly results are available
on EDGAR even though it is an Indian listed company. The exhibit is a full
condensed consolidated statement of profit and loss with current-quarter and
prior-year-comparative columns.

## Decision

Use **SEC EDGAR Form 6-K, Exhibit 99.10** as the first permitted fundamentals
source, initially for **Infosys (INFY)** only.

- Ingest four consecutive reported quarters: FY26 Q3, FY26 Q4, FY27 Q1 and
  FY27 Q2, plus the prior-year comparative column from each filing. The
  committed dataset therefore contains eight periods (FY25 Q3 to FY27 Q2).
- Store the dataset as reviewable JSON at `data/fundamentals/INFY.json`, not as a
  live scrape. Each period records the filing accession, filing date, exhibit
  URL, exhibit SHA-256, retrieval time, statement basis, accounting standard,
  currency, scale, restatement status and source limitations.
- Each reported fact records its row label and column label in the exhibit.
  Derived metrics record their formula and inputs in
  `backend/fundamentals/registry.py`.
- The parser may not guess. A missing row is recorded as `MISSING_FUNDAMENTAL`;
  a changed table shape is an error. It never fills a value from another period.
- Point-in-time filtering uses the SEC filing date. A period is invisible to an
  `as_of` query before the filing that contains it.
- The brief is deterministic. No LLM writes or amends a sentence in this slice.

## Consequences

- Coverage is one company and one statement. There is no balance sheet, cash-flow
  statement, segment table, estimate, guidance, peer comparison or ownership data.
- SEC coverage applies only to SEC-reporting companies. Most of the NSE universe
  is not covered by this source.
- The Form 6-K copy may differ from, or be published later than, the NSE/BSE
  exchange filing. Every period records this limitation.
- The dataset is consolidated Ind AS only. Standalone results are out of scope.
- The Q4 FY26 exhibit presents the Labour Codes exceptional item in the annual
  column, while the quarter column is blank. The parser reads the quarter column,
  so Q4 FY26 has no exceptional item and FY26 Q3 carries INR 1,289 crore. This is
  a column-selection decision, not a missing value.
- The comparative column is re-reported in a later filing. Its original
  prior-year filing date is not tracked in this slice; the dataset says so.
- Automated SEC access requires a descriptive `User-Agent`. Refresh with
  `SKEABERG_SEC_USER_AGENT="Name email" make fundamentals`.
- The exhibit hash makes a silent upstream change visible; a refresh that changes
  a parsed value should be reviewed as a data change, not accepted blindly.

## Review triggers

- Before adding a second company, confirm that its filing contains the same
  statement shape, or add a parser and tests for the new shape.
- Before public display, review the terms that apply to company-authored exhibit
  content, not just SEC access. Update `docs/source-register.md`.
- Before any LLM synthesis, keep the current gates: every numeric claim must
  resolve to an evidence record, and the metric tests must pass.
- Revisit a licensed vendor when coverage moves beyond a handful of
  SEC-reporting companies or when balance-sheet and cash-flow data are required.
