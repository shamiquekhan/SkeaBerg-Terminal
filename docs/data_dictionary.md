# Data dictionary

This is the contract every engine and panel reads. Units are explicit because a
number without units is not evidence.

## Conventions

- **Currency:** INR unless stated.
- **Frequency:** daily bars are stored; intraday bars are derived on request.
- **Time:** stored timestamps are timezone-aware UTC; display is IST
  (`Asia/Kolkata`). Daily bars carry an exchange **trading date** (`datetime.date`),
  never a timezone-aware midnight.
- **Adjusted vs raw:** raw bars are the source of truth. Adjusted bars are derived
  at read time and never stored. Dividends do not touch the price series; this is
  a price-return series.
- **Point-in-time:** every fact has `as_of` (when it was true) and `fetched_at`
  (when the terminal learned it). Backtests and `as_of` queries may only see facts
  knowable by the decision time.

## Evidence envelope (`backend/evidence/envelope.py`)

Every API/tool result is an envelope:

| Field | Meaning |
|---|---|
| `ok` | request succeeded |
| `data` | the payload (one item, or a list when the tool returns many) |
| `evidence[]` | full evidence records, each with `id`, `kind`, `data`, `provenance` |
| `evidence_ids[]` | deterministic ids; the agent may only cite these |

`Provenance`:

| Field | Meaning |
|---|---|
| `source` | provider or engine, e.g. `nse_bhavcopy`, `regime:hmm-gaussian-v1` |
| `source_ref` | file, archive batch, API reference or model path |
| `as_of` | when the fact was true |
| `fetched_at` | when the terminal fetched/computed it |
| `model_version` | model id when the fact is model output, else `null` |
| `quality` | zero or more quality flags (below) |
| `limitations` | what the record cannot tell you; mandatory in spirit |

`Evidence.id` is a deterministic BLAKE2b hash of a fact key, so the same fact
always resolves to the same citation.

## Quality flags

| Flag | Severity | Meaning |
|---|---|---|
| `VALID` | — | no known defect |
| `STALE_SOURCE` | warning | last bar older than the freshness window |
| `MISSING_SESSION` | warning | expected exchange session absent |
| `DUPLICATE_BAR` | critical | duplicate trading date; batch rejected |
| `OHLC_INCONSISTENT` | critical | high/low bounds violated; batch rejected |
| `ZERO_OR_NEGATIVE_PRICE` | critical | non-positive price; batch rejected |
| `VOLUME_MISSING` | warning | zero/missing volume |
| `CORPORATE_ACTION_UNRESOLVED` | warning | >35% close move with no recorded action |
| `SOURCE_DISAGREEMENT` | warning | providers disagree (reserved) |
| `UNVERIFIED_TIMESTAMP` | critical | unsorted rows, tz-aware dates, or future dates |
| `ESTIMATED` | warning | synthetic/estimated data |
| `MISSING_FUNDAMENTAL` | warning | a required/reported field is absent; value is `null`, never zero |
| `RESTATED` | warning | a period was restated; basis and filing date must travel with it |

## Instruments (`backend/data/universe.py`)

`symbol`, `name`, `sector`, `is_index`.

The universe is a **current-constituent snapshot** (`SNAPSHOT_DATE`). It is not a
point-in-time membership history, so every historical study carries survivorship
bias. `SENSEX` is a BSE index and is absent from NSE archives; it is reported as
unavailable rather than faked.

## Bars (`data/processed/bars/<SYMBOL>.parquet`)

The store root is provider-specific: NSE bhavcopy uses `data/processed/bars`,
Yahoo history uses `data/processed/bars_yfinance`, and synthetic tests use
`data/processed/bars_synthetic`. This prevents split-adjusted Yahoo bars being
read back as exchange-raw NSE bars.

| Column | Type | Unit |
|---|---|---|
| `symbol` | string | NSE ticker |
| `date` | date | exchange trading date |
| `open`, `high`, `low`, `close` | float | INR per share (raw) |
| `volume` | int | shares traded |

The store is an upsert on `(symbol, date)`; new rows win. Reads go through DuckDB.
Adjusted series add `price_factor` in memory only.

## Batch quotes (`GET /api/v1/market/quotes?symbols=A,B,C`)

One evidence record per available symbol, in request order, plus a `missing`
list for symbols with no local series (for example an index absent from the NSE
archive). Unknown symbols do not abort the batch. Used by the MARKET view.

## Live quote (`GET /api/v1/market/live/{symbol}`)

The live overlay is a separate source from the EOD history and never falls back
to synthetic data. Fields: `symbol`, `name`, `sector`, `currency`, `exchange`,
`last`, `open`, `high`, `low`, `volume`, `previous_close`, `change`,
`change_pct`, `timestamp` (ISO, IST), `age_seconds`, `is_live`, `market_state`,
`source`, `refresh_seconds`.

`is_live` is false and provenance carries `STALE_SOURCE` when
`age_seconds > SKEABERG_LIVE_STALE_SECONDS` (default 900). Source is `live:yfinance`
or `live:indian_stock_api`. Limitations state that the feed is unofficial,
possibly delayed, and not exchange-grade.

## Intraday bars (`GET /api/v1/market/intraday`)

`symbol`, `period`, `interval`, `currency`, `count`, `start`, `end`, `bars[]`
with `timestamp`, `open`, `high`, `low`, `close`, `volume`. Intraday bars are
derived on request and are **not** written to the Parquet store.


## Fundamentals (`data/fundamentals/<SYMBOL>.json`)

Committed dataset, schema `fundamentals-v1`. Coverage is currently Infosys
(`INFY`) only. The dataset is a list of periods, each with a source record and a
map of facts.

| Field | Meaning |
|---|---|
| `period_id` | fiscal label, e.g. `FY27Q2` |
| `fiscal_year`, `fiscal_quarter` | Indian fiscal year and quarter |
| `period_type` | `quarter` |
| `start`, `end` | reporting-period boundaries |
| `basis` | `consolidated` or `standalone` |
| `accounting_standard` | e.g. `Ind AS` |
| `restatement_status` | `original`, `comparative_as_reported` or `restated` |
| `filed_at` | SEC filing date; the point-in-time availability key |
| `source` | name, accession, filing/exhibit URLs, SHA-256, retrieval time, rights, limitations |
| `facts` | metric key -> `value`, `unit`, `source_row`, `source_column`, `quality`, `limitations` |

A fact value is `null` exactly when the filing column is blank, and then carries
`MISSING_FUNDAMENTAL`. Derived metrics are not stored as facts; they are computed
by `backend/fundamentals/registry.py` with a formula and input map.

An `as_of` query returns periods whose `filed_at <= as_of`. See
`docs/fundamentals.md` for the metric table and the brief contract.

## Corporate actions (`data/reference/corporate_actions.csv`)

`symbol, ex_date, action_type, ratio, amount, source, source_ref`

| `action_type` | `ratio` | `amount` | Price effect |
|---|---|---|---|
| `split` | shares after / before | — | `1/ratio` on bars before ex-date |
| `bonus` | shares after / before (`(new+held)/held`) | — | `1/ratio` on bars before ex-date |
| `dividend` | — | INR per share | none (price-return series) |
| `rights` | — | INR premium per share | reserved; not applied |

`scripts/ingest_corporate_actions.py` writes real NSE actions. It refuses
subjects it cannot prove (demergers, buy-backs, rights) instead of guessing.

## Regime (`data/models/regime/<SYMBOL>.json`)

`RegimeModel`: `symbol`, `n_states`, `means`, `variances`, `transmat`,
`startprob`, `scaler_mean`, `scaler_scale`, `feature_names`, `training_start`,
`training_end`, `n_observations`, `seed`, `model_id`, `model_version`,
`feature_version`.

Inference output (per GUIDE_2 §8.6): `instrument`, `as_of`, `model_id`,
`model_version`, `inference_mode="causal_filter"`, `state_id`, `state_label`,
`probabilities`, `transition_probabilities`, `states`, `feature_snapshot`,
`training_window`, `observation_count`.

## News (`data/processed/news/articles.jsonl`)

One JSON object per line:

`url`, `canonical_url`, `title`, `summary`, `publisher`, `published_at`,
`fetched_at`, `text_hash`, `guid`, `entities[]`, `sentiment`.

`entities[]` = `{symbol, relevance, matched_on}`. Relevance is separate from
sentiment polarity.

`sentiment` = `{positive, neutral, negative, label, confidence, uncertain,
directional, model_version}`. `directional = p(positive) - p(negative)`; it is
not an expected return. Scores are model output, not calibrated probabilities.
`model_version` is `lexicon-v1` or `ProsusAI/finbert@<pinned-sha>`; `make rescore`
rewrites all stored scores with one model version.

Aggregates add `score` (recency/relevance-weighted), `article_count`,
`effective_n`, `dispersion`, `label_counts`, `uncertain_share`.

## Portfolio and risk (`backend/portfolio/`)

Holdings CSV: `symbol,quantity,avg_cost` (only `symbol` and `quantity` required).
Risk output: `weights`, `sector_exposure`, `concentration_hhi`, `top5_share`,
`ann_return`, `ann_volatility`, `sharpe`, `max_drawdown`, `var_95_daily`,
`cvar_95_daily`, `beta_vs_benchmark`, `stress_scenarios`.

Assumptions: constant weights (daily rebalance), historical VaR, cash earns no
return, no costs/taxes/corporate actions in the risk series.

## Backtest (`backend/backtest/engine.py`)

Execution: signal decided at close `t`, fill at **open `t+1`**. Costs and
slippage are charged on the traded fraction. Metrics: `total_return`, `cagr`,
`ann_volatility`, `sharpe`, `max_drawdown`, `exposure`, `turnover`, `trades`,
`hit_rate`, `final_equity`, `sessions`. Walk-forward adds `folds`,
`oos_mean_return`, `oos_positive_folds`, `verdict`
(`positive_oos` / `failed_oos` / `inconclusive`).

## Technical indicators (`backend/features/indicators.py`)

RSI and ATR use Wilder smoothing; MACD is EMA(12)-EMA(26) with EMA(9) signal;
Bollinger uses a 20-session SMA with population σ; volume z-score uses 20
sessions. All are causal and tested for prefix invariance.
