# Fundamentals and cited briefs

The first company-research slice is deliberately narrow: one SEC-reporting
company, one statement, four reported quarters. It exists to prove the lineage
contract before coverage or narrative is expanded.

## Coverage

| Field | Value |
|---|---|
| Company | Infosys Limited (`INFY`) |
| Source | SEC EDGAR Form 6-K, Exhibit 99.10 (Ind AS consolidated) |
| Statement | Condensed consolidated statement of profit and loss |
| Basis | Consolidated |
| Currency / scale | INR crore, as presented by the company |
| Reported quarters | FY26 Q3, FY26 Q4, FY27 Q1, FY27 Q2 |
| Comparatives | FY25 Q3, FY25 Q4, FY26 Q1, FY26 Q2, from the same filings |
| Point-in-time key | SEC filing date |

The dataset lives at `data/fundamentals/INFY.json`. It is committed because it is
small, reviewable and reproducible; no live scraper runs when a user opens a
brief.

## Why SEC, not NSE/BSE

NSE/BSE public endpoints were not reliably accessible from this build and their
redistribution terms are unresolved. Infosys is an SEC foreign private issuer and
files the same Ind AS consolidated results with the SEC. SEC access is public and
stable; the company-authored exhibit content still needs its own review before a
public product displays it. See `docs/source-register.md` and
`docs/adr/0002-sec-filings-fundamentals.md`.

The Form 6-K copy is **not** the exchange filing. It may differ from, or be
published later than, the NSE/BSE copy. Every evidence record says so.

## Refresh

SEC requires a descriptive `User-Agent` for automated access. Set a real contact:

```bash
SKEABERG_SEC_USER_AGENT="Your Name you@example.com" make fundamentals
```

The script fetches the four configured accessions, verifies the exhibit table
shape, and rewrites `data/fundamentals/INFY.json`. It refuses to guess: a missing
row becomes `MISSING_FUNDAMENTAL`, and a changed table shape raises an error.

Review a refresh as a data change. The exhibit SHA-256 and every value are in the
diff; a changed number needs an explanation, not a silent acceptance.

## Contract

Each period records:

- `period_id`, fiscal year/quarter, start and end dates;
- `basis`, accounting standard, restatement status and SEC filing date;
- filing accession, exhibit URL, exhibit SHA-256, retrieval time, rights note and
  limitations;
- per-fact source row label, column label, unit and quality flags.

A missing value is `null` with `MISSING_FUNDAMENTAL`; it is never zero and never
borrowed from another period. A comparative is marked
`comparative_as_reported`, because it was re-reported in the later filing.

## Metrics

Reported metrics are copied from the filing. Derived metrics are computed once in
`backend/fundamentals/registry.py`; the API, Streamlit view, tools and brief all
consume the same result.

| Metric | Definition | Kind |
|---|---|---|
| Revenue from operations | Reported | reported |
| EBITDA | `revenue - (total_expenses - depreciation - finance_cost)` | derived |
| EBITDA margin | `ebitda / revenue` | derived |
| Net margin | `profit_for_period / revenue` | derived |
| Tax expense | `current_tax + deferred_tax` | derived |
| Revenue / net profit / EPS growth | current versus same quarter prior year | derived |

Derived EBITDA is non-GAAP, excludes other income and is not adjusted for
exceptional items. The formulas and input values travel with each derived metric.

The Q4 FY26 exhibit presents the Labour Codes exceptional item in its annual
column; the quarter column is blank. The dataset therefore records no exceptional
item for Q4 FY26 and INR 1,289 crore for FY26 Q3. Reported figures are never
adjusted for it.

## Point-in-time behaviour

`as_of` is a knowledge cut-off. A period is available only when its SEC filing
date is on or before `as_of`. Comparatives are available from the later filing
that re-reported them, not from an untracked original filing. An `as_of` before
the first filing returns an explicit unavailable error, not an empty series.

## Surfaces

API:

```bash
curl 'localhost:8000/api/v1/fundamentals/INFY?as_of=2026-12-04'
curl 'localhost:8000/api/v1/fundamentals/INFY/brief?as_of=2026-12-04'
curl -OJ 'localhost:8000/api/v1/fundamentals/INFY/brief/pdf'
```

Tools: `get_fundamentals` and `get_fundamental_brief`. The Streamlit **Research**
view renders the same payload and offers Markdown and PDF downloads.

## Brief

`backend/fundamentals/brief.py` is a deterministic template. Every sentence with a
number is a `Claim` with at least one evidence id; the same citation checker used
by the assistant validates the brief before it is returned. The brief includes:

- latest-quarter revenue, EBITDA, margin, profit and EPS;
- year-on-year changes;
- a four-quarter trend table with an evidence id per row;
- exceptional items, when present;
- optional point-in-time market context, kept separate from fundamentals;
- limitations, source URLs and metric formulas.

No model writes or edits the text. There is no target price, forecast, peer
comparison or recommendation.

## Limitations

- One company, four reported quarters; no broad Indian-market coverage.
- Consolidated Ind AS profit and loss only: no balance sheet, cash flow, segments,
  order book, guidance, estimates, ownership or management commentary.
- SEC-reporting companies only; most NSE constituents are not covered.
- Exchange filing may differ and may be earlier.
- Reported figures include exceptional items where disclosed; derived EBITDA is
  non-GAAP.
- Research output, not investment advice.

## Tests

`backend/tests/test_fundamentals.py` covers parser lineage, metric arithmetic,
point-in-time filtering, missing-value semantics, citation coverage, HTTP/tool
surfaces, PDF export and path-safe symbol handling.
`backend/tests/test_data_isolation.py` keeps tests out of the checkout's real data
tree.
