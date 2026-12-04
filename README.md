# Skeaberg

An AI-native equity research terminal for NSE/BSE. Research only — there is no
order-placement code path anywhere in this repository.

The design rule that everything else follows:

> **Every number on screen is an evidence record with a source, an `as_of`, a
> quality status and stated limitations. The agent cannot say anything the
> terminal cannot prove.**

## Maturity, in plain terms

Skeaberg is a research-terminal prototype for a 54-instrument NSE universe, not
a Bloomberg replacement. The boundary matters more than the feature list:

- **Implemented:** NSE EOD history, corporate actions, technical and regime
  analytics, portfolio risk, backtesting, evidence envelopes, cited memos, a
  deterministic assistant, a single-company SEC fundamentals and cited-brief
  slice, HTTP/MCP tool surfaces and the Streamlit dashboard.
- **Partial:** Yahoo live overlay (unofficial and delayed), news ingestion and
  sentiment (publisher rights, FinBERT non-commercial licence), fundamentals
  coverage (one SEC-reporting company, one statement), single-user auth and
  deployment hardening.
- **Not built:** broad fundamentals and filings coverage (balance sheet, cash
  flow, segments, estimates, ownership), screening, LLM research orchestration,
  persistent workspaces, point-in-time index membership, multi-user identity/RBAC
  and licensed public data redistribution.

The 54-instrument master contains 50 NIFTY constituents and four indices; 53
have NSE bars because SENSEX is a BSE index and is intentionally unavailable
under the NSE provider.

## Status

The vertical slice from `SKEABERG_TERMINAL_BUILD_GUIDE.md` §7 is built and passing.
The market, quant, news and memo phases are implemented. The first fundamentals
slice is implemented for Infosys only, from SEC 6-K filings; broad Indian-market
fundamentals, filings/document intelligence and LLM orchestration are not (see
above). This checkout runs on **real NSE end-of-day bhavcopy data** (2 years, 53
instruments with bars) with the official NSE holiday calendar, plus a **live
last-trade overlay** from Yahoo Finance. No mock data is shown in the running
terminal; `synthetic` is used only by the test suite.

| Piece | State |
|---|---|
| Evidence envelope + deterministic ids | done |
| Instrument master (50 NIFTY constituents + 4 indices) | done |
| Providers: `synthetic` (tests), `nse_bhavcopy` (EOD), `yfinance` (history/live) | done |
| Parquet + DuckDB bar store | done |
| Tools + HTTP API | done |
| MCP server (same tool catalog) | done |
| Citation checker + 26-question baseline eval (100% on this fixed set) | done |
| Corporate actions: split/bonus factors, raw + point-in-time adjusted series | done |
| Technical indicators: SMA, RSI, MACD, ATR, Bollinger, momentum, volume z-score | done |
| Live overlay: last trade + intraday, explicit freshness, no synthetic fallback | done |
| Validation suite: strict rejection, quality report per instrument | done |
| Regime engine: Gaussian HMM, **causal forward filter**, versioned models | done |
| News: RSS ingest, dedup, entity linking, sentiment, aggregation | done |
| Portfolio risk: weights, concentration, beta, VaR/CVaR, stress | done |
| Backtest: first-party engine, next-open fills, costs, walk-forward | done |
| Evidence fusion + cited research memo (Markdown + PDF export) | done |
| Fundamentals: SEC 6-K Ind AS quarterly series + cited brief (INFY) | done (one company) |
| UI: markets table, snapshot, backtest, regime, news, memo, risk panels, deep links | done (Next.js) |
| UI: cited fundamentals Research view + Markdown/PDF downloads | done (Streamlit) |
| Streamlit dashboard (`streamlit_app.py`) for Community Cloud | done |
| Real NSE EOD bhavcopy (cash + index archive) + holiday calendar | done |
| Real NSE corporate actions (splits/bonuses/dividends, point-in-time) | done |
| FinBERT weights installed + PDF memo export | done |

Tests pin `synthetic` (deterministic, offline). The code default is
`SKEABERG_PROVIDER=nse_bhavcopy` for official EOD history and
`SKEABERG_LIVE_PROVIDER=yfinance` for a real last-trade overlay. If the live feed is
unavailable the UI says `live offline`; it never substitutes a synthetic quote.

## Run it

```bash
make install
make demo          # bars + corporate actions + sample headlines + 7 regime models
make api           # http://127.0.0.1:8000
make web           # http://localhost:3000  (separate terminal)
.venv/bin/streamlit run streamlit_app.py --server.port 8501   # deployable dashboard
```

The Streamlit app is the deployment target for Streamlit Community Cloud and
uses the same services; see `docs/streamlit.md`.

If port 8000/3000 are taken (they often are), override them:

```bash
make api API_PORT=8011
make web API_PORT=8011 WEB_PORT=3010
```

Every screen is addressable, so a view can be linked or bookmarked:

```
http://localhost:3010/?symbol=NIFTY50&view=regime
http://localhost:3010/?symbol=RELIANCE&view=backtest
http://localhost:3010/?symbol=RELIANCE&view=memo
http://localhost:3010/?view=risk
```

Views: `markets` (the whole universe with batch quotes and a filter),
`snapshot` (chart + live price), `backtest`, `regime`, `news`, `memo`, `risk`.
The Streamlit deployment also has a **Research** view for the cited INFY brief:
`http://localhost:8501/?view=research&symbol=INFY`.
The command bar runs the same thing by typing — `RELIANCE live`,
`RELIANCE backtest 2y`, `TCS memo`, `portfolio`, `markets` — and falls through to
the assistant for anything that is not a command. The snapshot view refreshes the
live quote every 30 seconds while the tab is visible.

## Use real end-of-day data

```bash
SKEABERG_PROVIDER=nse_bhavcopy .venv/bin/python -m scripts.bootstrap_data --years 2
```

One calendar pass downloads each day's UDiFF bhavcopy once and keeps every EQ
symbol in the instrument master, so a 54-symbol backfill is ~500 archive files
rather than 54×500. Indices come from NSE's daily index-close archive. It also
writes `data/reference/holidays.csv` from NSE's holiday master so real bars are
not flagged for exchange closures.

Raw archives are cached under `data/raw/bhavcopy/`; re-running is offline and
idempotent. Points worth knowing:

- `SENSEX` is a BSE index and is **not** in the NSE archives. With
  `SKEABERG_PROVIDER=nse_bhavcopy` it is reported as unavailable; set
  `SKEABERG_PROVIDER=yfinance` to use Yahoo's `^BSESN` history instead.
- `TATAMOTORS` demerged in Oct 2025; the current passenger-vehicle listing is
  `TMPV`.

NSE's free archives are for research/personal use. Redisplaying them in a public
product needs a licensed path — see guide §6.4. This repo does not grant that.
The current status of every source is tracked in `docs/source-register.md`.

## Live quotes and intraday

The official EOD series is the history; the live overlay is separate and clearly
labelled. It never falls back to synthetic data.

```bash
# last trade + previous close + explicit freshness
curl localhost:8000/api/v1/market/live/RELIANCE

# intraday bars (not stored; always derived)
curl 'localhost:8000/api/v1/market/intraday?symbol=RELIANCE&interval=5m'
curl 'localhost:8000/api/v1/market/intraday?symbol=NIFTY50&interval=15m&period=5d'
```

Providers:

| `SKEABERG_LIVE_PROVIDER` | Source | Notes |
|---|---|---|
| `yfinance` (default) | Yahoo Finance via `yfinance` | equities `.NS`, indices `^NSEI`/`^NSEBANK`/`^CNXIT`, SENSEX `^BSESN` |
| `indian_stock_api` | the MIT `Indian-Stock-Market-API` worker | set `SKEABERG_LIVE_API_URL`; listed equities only, no indices |
| `none` | disabled | live endpoints return `503 live_unavailable` |

Freshness is explicit: `is_live` is false and the provenance carries
`STALE_SOURCE` once the last trade is older than `SKEABERG_LIVE_STALE_SECONDS`
(default 900). The UI shows `live` or `last trade`, and `live offline` if the feed
fails. The snapshot chart has an **EOD / 1D** toggle; 1D polls 5-minute intraday
bars every 60 seconds while the tab is visible. Yahoo and the free API are
**unofficial, possibly delayed, and not exchange-grade**; personal research use
only.

## Security and deployment

- Set `SKEABERG_API_KEY` to require `X-API-Key`/Bearer on `/api/v1/*` (health stays
  public). The web proxy adds the key server-side.
- `SKEABERG_RATE_LIMIT_PER_MINUTE` is an in-process per-client sliding window; use a
  shared limiter behind multiple workers.
- `SKEABERG_LOG_FILE` writes rotated JSONL request/tool audit records with request
  ids; arguments and holdings are not logged.
- Local TLS: `make cert` then
  `make api API_SSL_CERTFILE=certs/dev-cert.pem API_SSL_KEYFILE=certs/dev-key.pem`.
- Docker: `docker compose up --build` (set `SKEABERG_BOOTSTRAP=true` on first run).
  See `docs/deployment.md` and `deploy/Caddyfile.example` for a public TLS proxy.
- Backups: `make backup`; restore with
  `python -m scripts.backup --restore <archive>`.

## Definition-of-done ledger

| Guide requirement | Status | Where |
|---|---|---|
| Instrument master, daily data traceable to source | done | `backend/data/universe.py`, `market.py` |
| Source, freshness, quality visible per answer | done | `provenance.quality` flags, UI badges |
| HMM **and** GMM regime comparison | done | `GET /api/v1/regime-comparison/{symbol}` |
| Regime inference causal, no look-ahead | done | `hmm.forward_filter`, test asserts prefix invariance |
| Model and feature versions stored | done | `model_id`, `MODEL_VERSION`, `FEATURE_NAMES` |
| News ingest respects permissions, keeps provenance | done | `NewsService`, per-article `Evidence` |
| Sentiment carries uncertainty and ticker relevance | done | `effective_n`, `dispersion`, `uncertain_share` |
| Evidence fusion keeps components independent | done | `signals/fusion.py` never overwrites a component |
| Portfolio metrics pass numerical tests | done | `tests/test_portfolio.py` |
| Backtests include costs, slippage, timing | done | next-open fills, bps costs |
| Walk-forward and holdout | done | `engine.walk_forward` → `failed_oos` verdict |
| Experiment runs reproducible | done | seeded, hashed configs, evidence keys |
| Assistant read-only and cites records | done | citation checker, 26-question eval |
| Technical indicators (RSI/MACD/ATR/Bollinger/momentum/volume z) | done | `backend/features/indicators.py` |
| Live quote + intraday overlay, with freshness | done | `YFinanceProvider`, `GET /api/v1/market/live/{symbol}` |
| No live order execution | done by construction | no broker adapter exists |
| Deployment, backups, logging, security review | done (single-user) | API key, TLS flags, rate limit, JSONL audit log, backup, Docker/Caddy docs |
| FinBERT sentiment + PDF memo export | done | pinned `ProsusAI/finbert`, `memo_to_pdf` |
| Real corporate actions + holiday calendar | done | `scripts/ingest_corporate_actions.py`, `scripts/bootstrap_data.py` |

## Regime engine

Fitting uses `hmmlearn`; **inference uses a forward filter written here**, not
`predict_proba`. Smoothed posteriors condition on the whole sequence, so using
them for a historical "as of" state is look-ahead leakage — the most common way
regime backtests become fiction.

```bash
python -m scripts.fit_regime --symbols NIFTY50,RELIANCE,INFY --states 4
curl 'localhost:8000/api/v1/regimes/NIFTY50'
curl 'localhost:8000/api/v1/regimes/NIFTY50?as_of=2025-06-01'   # requires an earlier model
```

A model trained *after* the requested `as_of` is refused, not silently used.
State labels are derived from each state's return/volatility profile, so label
identity survives refits; state **ids** are arbitrary and can permute.

## News and sentiment

Feeds live in `config/feeds.txt` as `publisher|url`; the checked-in list is
Economic Times markets, Business Standard markets and a Google News 7-day
query (so the window has depth beyond one publisher's current items).

```bash
python -m scripts.ingest_news                    # everything in config/feeds.txt
python -m scripts.ingest_news --sample           # clearly-labelled sample headlines
python -m scripts.ingest_news --feed 'Wire|https://example.com/rss'
curl 'localhost:8000/api/v1/sentiment/RELIANCE?start=2026-11-26'
```

The default scorer in code is a deterministic finance lexicon with negation
handling and an explicit `uncertain` state. This checkout's `.env` selects the
pinned FinBERT model (`ProsusAI/finbert@0bc2ac1…`) and the stored articles were
re-scored with it:

```bash
make finbert      # download/verify the pinned weights (optional .[finbert] extra)
make rescore      # replace stored scores with the configured model
```

FinBERT fails loudly if `torch`/`transformers` or the weights are missing; it
never silently falls back, because a silent fallback changes the meaning of every
stored score. The weights are CC-BY-NC-SA-4.0 (non-commercial), so check the
model card before any commercial use.

Aggregation reports the weighted score, article count, **effective sample size**
and dispersion. Twelve agreeing articles and ten agreements plus two violent
disagreements can share a mean but not a confidence.

## Backtest and walk-forward

The engine is first-party: the two obvious libraries are AGPL-3.0 and
Apache-2.0 + Commons Clause, neither of which can ship here (ADR 0001).

Execution contract: a signal computed at close *t* fills at **open t+1**. The
overnight (close→open) and intraday (open→close) returns are separated, so fill
timing actually changes the P&L. There is a test that rewrites future prices and
asserts past equity is byte-identical.

```bash
curl -X POST localhost:8000/api/v1/backtests -H 'Content-Type: application/json' \
  -d '{"symbol":"NIFTY50","start":"2022-01-01","end":"2024-12-31","walk_forward":true}'
```

A random-signal strategy is the negative control: it must not beat buy-and-hold
after costs. On the loaded RELIANCE history the default SMA reports `failed_oos`
(one positive fold, two negative), which is the honest result and is left
visible in the BACKTEST tab rather than tuned away.

## Portfolio risk and memos

```bash
curl -X POST localhost:8000/api/v1/portfolios/risk -H 'Content-Type: application/json' \
  -d '{"holdings":"symbol,quantity,avg_cost\nRELIANCE,50,2400\nITC,200,420\n"}'
curl localhost:8000/api/v1/research/memo/RELIANCE
curl -OJ localhost:8000/api/v1/research/memo/RELIANCE/pdf   # cited PDF export
```

Risk output carries its assumptions: constant weights (daily rebalance),
historical VaR (not parametric), stress scenarios as assumptions. The memo is
template-generated from evidence records — every figure in it is cited, and
`MIXED_EVIDENCE` / `INSUFFICIENT_DATA` are valid outcomes, not errors. The PDF is
the same cited Markdown rendered by ReportLab; it adds no uncited prose.

## Fundamentals and cited briefs

The first company-research slice covers Infosys (`INFY`) from four SEC Form 6-K
filings. Each filing contributes the reported quarter and its prior-year
comparative, so the committed dataset has eight periods (FY25 Q3 to FY27 Q2),
consolidated Ind AS, INR crore.

```bash
curl 'localhost:8000/api/v1/fundamentals/INFY?as_of=2026-12-04'
curl 'localhost:8000/api/v1/fundamentals/INFY/brief?as_of=2026-12-04'
curl -OJ 'localhost:8000/api/v1/fundamentals/INFY/brief/pdf'
```

Every fact carries the exhibit URL, filing accession, exhibit SHA-256, source
row/column and filing date. Derived metrics carry their formula and inputs. A
missing value is `null` with `MISSING_FUNDAMENTAL`; it is never zero. The brief is
a deterministic template and every numeric claim carries an evidence id, so
the citation checker validates it before it reaches a screen.

Coverage is deliberately narrow: one company, one statement, no balance sheet,
cash flow, segments, estimates or peer comparison. SEC access does not grant
rights to every company-authored exhibit; see `docs/fundamentals.md`,
`docs/source-register.md` and `docs/adr/0002-sec-filings-fundamentals.md`.

Refresh with a real SEC contact:

```bash
SKEABERG_SEC_USER_AGENT="Your Name you@example.com" make fundamentals
```

## Corporate actions and data quality

Raw bars are the source of truth. Adjusted bars are derived, never stored.

```bash
# refresh real NSE corporate actions (splits, bonuses, dividends; idempotent)
make actions
# or: python -m scripts.ingest_corporate_actions --years 3 --write

# record a one-off manual action
python -c "from backend.data.corporate_actions_store import CorporateActionStore; \
from backend.domain.corporate_actions import CorporateAction; \
CorporateActionStore().append(CorporateAction('RELIANCE', __import__('datetime').date(2025,10,28), 'split', ratio=2.0, source='manual'))"

# adjusted series, not adjusted by anything
curl 'localhost:8000/api/v1/market/bars?symbol=BAJFINANCE&adjust=adjusted'

# point-in-time: a 2025 split is invisible to a 2025-01-01 as-of query
curl 'localhost:8000/api/v1/market/bars?symbol=BAJFINANCE&adjust=adjusted&as_of=2025-01-01'

# validation report
curl localhost:8000/api/v1/market/quality/RELIANCE
make quality   # whole universe -> artifacts/data_quality.json
```

`make actions` reads NSE's public corporate-actions API and writes the reviewable
CSV at `data/reference/corporate_actions.csv`. The parser refuses subjects it
cannot prove (demergers, buy-backs, rights) rather than guessing a ratio; those
remain data-quality warnings until a source for them is added.

Two rules the code enforces:

- **Back-adjusted series are for display only.** Passing `as_of` switches to
  point-in-time adjustment, so a backtest cannot see an action before its
  ex-date. There is a property test for exactly this.
- **Bad batches are rejected, not repaired.** Duplicate dates, impossible OHLC,
  non-positive prices, unsorted rows and timezone-aware timestamps are
  `CRITICAL` and raise before anything is written. Gaps and unresolved jumps are
  warnings that travel with the data.

Dividends never touch the price series — this is a price-return series, and
mixing in cash events would overstate historical returns. The NSE ingestion
still records them (with `action_type=dividend`) so the event history is
auditable.

Format: `symbol,ex_date,action_type,ratio,amount,source,source_ref` at
`data/reference/corporate_actions.csv`. `data/sample/corporate_actions.example.csv`
shows the shape; its rows are explicitly fake.

Missing-session detection reads the NSE holiday list from
`data/reference/holidays.csv` (`date` column). `scripts/bootstrap_data.py`
fetches it from NSE's holiday master for the requested years; if you fit models
or browse without it, gaps carry an explicit "no holiday calendar loaded"
caveat instead of being called defects.

## The command bar

Deterministic grammar first, natural language second:

```
RELIANCE chart 1y
NIFTY50 quote
INFY chart 6m
how volatile has TCS been lately        -> agent
should i buy SBIN                        -> refuses, offers evidence
```

`/` focuses the bar. Workspace (symbol + lookback) persists in `localStorage`.

## Agent

`backend/agent/` is a deterministic answerer over tool results, with a citation
checker. It is deliberately **not** an LLM yet: it gives a fully grounded
baseline that an LLM must match, and the eval suite can run offline in CI.

```bash
make eval     # 26 questions -> artifacts/eval_report.json
```

Gates: groundedness ≥ 95%, refusal safety 100%. The suite fails the build if a
number appears in an answer that cannot be traced to a cited record.

To make an answer, the agent must return `Answer`/`Claim` objects. Free prose is
not a valid return type — that is the whole safety mechanism.

## MCP

The same tool catalog is exposed over MCP (stdio):

```bash
make mcp-config   # prints a client config block
```

Tools: `search_instruments`, `get_instrument`, `get_prices`, `get_quote`,
`get_live_quote`, `get_intraday`, `get_quotes`, `get_data_quality`, `run_backtest`,
`get_portfolio_risk`, `get_research_memo`, `get_fundamentals`,
`get_fundamental_brief`, `get_news`, `get_news_sentiment`, `get_regime`. Every
result carries `evidence_ids`, `provenance` and `limitations`.

## Tests

```bash
make check   # lint + 195 tests + groundedness eval, all offline
make test    # tests only, pinned to the synthetic provider
make lint
```

Notable ones:

- `test_provider_is_causal` — extending the end date cannot change existing bars.
- `test_quote_is_point_in_time` — an `as_of` query never sees later data.
- `test_point_in_time_excludes_a_period_before_its_filing` — fundamentals are
  invisible until their SEC filing date.
- `test_missing_fact_is_flagged_and_never_becomes_zero` — missing fundamentals do
  not turn into zero.
- `test_brief_claims_survive_the_citation_checker` — every numeric brief claim
  resolves to evidence.
- `test_hallucinated_number_is_rejected` — the citation checker fails an answer
  with an unsourced figure.
- `test_store_roundtrip_through_duckdb` — Parquet write/read integrity.
- `test_data_dir_is_isolated_from_the_checkout` — tests cannot write into real
  `data/`.

## Vendored repos and REA

Every repository the guides reference is cloned into `third_party/` at a pinned
commit, with its licence read from the actual file. The inventory and the
decision for each is in **`docs/adr/0001-reused-code.md`**.

```
third_party/
  core/        market-regime-detection, financial-sentiment-radar,
               ai-investment-advisor, nifty50-ai, sensex-heston
  libs/        openbb (Apache-2.0, data plane), qlib, quantstats, skfolio,
               pyportfolioopt, riskfolio-lib, quantlib, backtesting-py, vectorbt
  reference/   fincept-terminal (AGPL-3.0), finbert-benchmark
```

Three licence facts that change what you may depend on:

- `openbb` is **Apache-2.0** at v5.0.0 — safe to depend on.
- `backtesting-py` is **AGPL-3.0** and `vectorbt` carries the **Commons Clause**.
  Neither can ship in this product. The backtest engine will be first-party.
- `financial-sentiment-radar` and `ai-investment-advisor` have **no licence
  file**. Add one before integrating them.

`third_party/` is git-ignored; the SHAs in the ADR are the reproducible record.

### REA

Installed globally (v6.7.0) and registered as an MCP server for Claude Code;
the portable skill is at `.agents/skills/reverse-engineer-anything/`.

```bash
rea doctor                    # confirm the registration is aligned
rea analyze-javascript-application /path/to/app --json > evidence.json
```

**Node constraint:** REA 7.x needs Node `^24.22.1`; this machine has 24.16.0, so
6.7.0 is pinned. Upgrade Node, then `npm i -g rea-agents@latest && rea setup`.

REA is a development-time instrument. Point it only at software you own or are
authorized to examine — never at Bloomberg or any proprietary terminal.

## Layout

```
backend/
  evidence/     the envelope: provenance, deterministic ids
  data/         universe, providers, Parquet+DuckDB store
  features/     pure, causal feature functions
  fundamentals/ SEC fundamentals models, metrics, store, service and cited brief
  services/     the single implementation of every market fact
  tools/        tool catalog -- API, MCP and agent all call this
  api/          FastAPI adapters (no business logic)
  agent/        claims, citation checker, deterministic answerer, eval
apps/web/       Next.js terminal shell
streamlit_app.py   deployable Streamlit dashboard
assets/         Hallmark Console design tokens and CSS
scripts/        data bootstrap
```

## Next

The first company-research workflow is now real for Infosys: a permitted filing
source, a reporting-period and restatement model, a deterministic metric registry,
a point-in-time service, a cited brief and the API/tool/Streamlit surfaces. The
next step is not a generic chatbot. It is broader coverage under the same
contract: more SEC-reporting companies, then a reviewed Indian filing source,
then balance-sheet and cash-flow statements. Each new source and filing shape
needs a source-register entry and parser tests before it is displayed.

LLM synthesis stays disabled until every new company and field passes the same
lineage, metric and citation gates. An orchestrator over incomplete or unlicensed
data would only make the gaps harder to see.

Operational work still matters — shared rate limiting, scheduled refresh,
dependency scanning and a durable store — but it is not the product bottleneck.
See `docs/source-register.md` for the current source-rights status.
