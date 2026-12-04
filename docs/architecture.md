# Architecture

Modular monolith. One tool catalog serves the UI, the HTTP API and any external
MCP client, so the agent cannot see a number the UI cannot explain.

```
apps/web (Next.js)
   │  /api/backend/* proxy
   ▼
backend/api/main.py ──┐
backend/mcp_server.py ─┼── backend/tools/catalog.py (one tool catalog)
backend/agent/ ────────┘            │
                                    ▼
                         backend/services/market.py
                         backend/regime/service.py
                         backend/sentiment/service.py
                         backend/portfolio/risk.py
                         backend/backtest/engine.py
                         backend/research/memo.py
                         backend/fundamentals/service.py
                                    │
                                    ▼
        backend/data (providers, Parquet+DuckDB, validation, actions)
        backend/evidence (the provenance envelope)
```

## The one rule

> There is exactly one implementation of every market fact.

The API routes and tool handlers are thin adapters. If a number is not minted by
a service as `Evidence`, it cannot appear in a response. Adding a capability to
`backend/tools/catalog.py` makes it available to the HTTP API, MCP and the agent
simultaneously.

## Layers

| Layer | Responsibility | Must not |
|---|---|---|
| `backend/evidence` | deterministic ids, `Provenance`, `as_of` vs `fetched_at` | compute market facts |
| `backend/data` | providers, storage, validation, corporate actions, calendar | contain business rules |
| `backend/data/providers` | NSE bhavcopy, synthetic (tests only), yfinance live/history, optional Indian-Stock-Market-API | silently fall back to synthetic |
| `backend/features` | pure causal feature functions | do I/O or read the clock |
| `backend/regime` | HMM/GMM fitting, causal filter, labels | refit silently during inference |
| `backend/sentiment` | ingest, dedup, entity linking, scoring, aggregation | treat article text as instructions |
| `backend/signals` | rule-based fusion and disagreement states | collapse evidence into one score |
| `backend/portfolio` | holdings parsing, risk metrics, stress scenarios | claim a risk number without assumptions |
| `backend/backtest` | next-open fills, costs, walk-forward | fill at the signal close |
| `backend/fundamentals` | point-in-time filing periods, metric registry, statement facts, cited brief | invent a value, mix bases, or let a model write the narrative |
| `backend/agent` | structured claims, citation checker, refusal rules | generate free prose or advice |
| `backend/api` | parse/serialise, API-key auth, rate limit, JSONL audit middleware, PDF response | contain business logic |
| `backend/mcp_server` | JSON-RPC over stdio over the same catalog | duplicate tool behaviour |

## Data flow

1. `scripts/bootstrap_data.py` fetches NSE EOD bhavcopy + index closes, writes
   Parquet, and caches raw archives. `data/reference/holidays.csv` is written from
   NSE's holiday master.
2. `scripts/ingest_corporate_actions.py` fetches NSE corporate actions into
   `data/reference/corporate_actions.csv`; the parser only accepts subjects whose
   ratio it can prove.
3. `scripts/ingest_news.py` ingests permitted RSS feeds into JSONL; dedup and
   entity linking happen before scoring.
4. `scripts/fit_regime.py` fits and persists versioned HMM models.
5. `scripts/ingest_fundamentals_sec.py` fetches four Infosys Form 6-K exhibits,
   verifies the table shape and writes `data/fundamentals/INFY.json` with the
   exhibit hash, row/column locators and filing dates. The parser refuses to
   guess; the committed JSON is the runtime source.
6. Requests read bars/actions/models/fundamentals through services; adjusted bars
   are derived at read time and never stored.
7. `GET /api/v1/market/live/{symbol}` (and the `get_live_quote` tool) calls the
   separate live overlay (`yfinance` by default, or a deployed
   Indian-Stock-Market-API worker). `GET /api/v1/market/intraday` is derived and
   never stored. A live failure is an explicit `503 live_unavailable`, never a
   synthetic quote.

## Contracts

- Evidence envelope: `docs/data_dictionary.md`, `backend/evidence/envelope.py`.
- Regime output: GUIDE_2 §8.6; `backend/regime/service.py`.
- Backtest: signal at close `t`, fill at open `t+1`; `backend/backtest/engine.py`.
- Fusion states: `POSITIVE_EVIDENCE`, `NEGATIVE_EVIDENCE`, `MIXED_EVIDENCE`,
  `MODEL_DISAGREEMENT`, `INSUFFICIENT_DATA`.

## Deliberate non-goals

No order-placement code path exists. No broker credentials are required. No
intraday/tick infrastructure, options workspace, multi-tenant auth, microservices,
Kafka or Kubernetes in this build. See `docs/adr/0001-reused-code.md` for the
licence decisions behind the first-party backtest engine.
