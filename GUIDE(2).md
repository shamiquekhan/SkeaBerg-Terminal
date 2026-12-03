# Quantitative Finance Research Terminal
## End-to-end engineering blueprint, repository reconnaissance, architecture and implementation plan

**Working name:** Quant Research Terminal (QRT)  
**Primary market:** Indian equities (NSE/BSE)  
**Initial operating mode:** Research, analysis, portfolio diagnostics and simulated backtesting  
**Execution policy:** No live order placement in the initial release  
**Core systems:** Market Regime Detection System, Financial Sentiment Radar, AI Investment Advisor Agent  
**Optional extension:** Sensex Heston ML Calibration Tool for derivatives research, only after the core terminal is stable

---

## 1. Executive summary

Build a unified quantitative research environment that helps a user move from market observation to a reproducible research conclusion:

1. Load and validate market data.
2. Understand the current and historical market regime.
3. inspect financial news and company-specific sentiment with source evidence.
4. Combine regime, sentiment, technical and fundamental observations into explainable research signals.
5. Analyse portfolio exposures, concentration, volatility, drawdown and scenario risk.
6. Formulate a research hypothesis and test it using chronological, cost-aware backtesting.
7. Save experiments, compare runs and export a reproducible research report.

The terminal is not intended to be a black-box stock picker, a guaranteed-return engine, or a live trading bot. A language model may explain structured results and help users formulate research questions, but it must not invent prices, fabricate news, silently change model outputs, or bypass deterministic risk and data checks.

### 1.1 Product principle

**One terminal, separate research engines, shared data contracts.**

The three existing projects should remain independently testable modules behind common interfaces. The terminal should integrate their capabilities, not merge their repositories wholesale. Where an existing module is incomplete, the new platform should wrap it with validation and improve it in place only after a source-level audit.

### 1.2 What the user should be able to do

- Search and open Indian listed equities and benchmark indices.
- View OHLCV history, corporate actions where available, fundamentals and relevant macro series.
- See regime probabilities, regime history, transition risk and regime-conditioned statistics.
- Read a time-ordered news feed with article source, timestamp, company/ticker mapping, sentiment class, confidence and uncertainty.
- Compare technical, sentiment and regime evidence without collapsing them into an opaque score.
- Inspect a portfolio's holdings, sector concentration, correlation, beta, volatility, drawdown, VaR/CVaR and stress scenarios.
- Create a strategy experiment, set assumptions and run an auditable backtest.
- Compare out-of-sample results with appropriate benchmarks and cost assumptions.
- Ask natural-language questions about the terminal's own data and saved research runs.
- Export a research memo with source links, assumptions, model versions and limitations.

---

## 2. Scope, non-goals and product boundaries

### 2.1 Initial scope (MVP)

| Area | MVP capability |
|---|---|
| Market coverage | NIFTY 50 constituents, NIFTY 50, SENSEX, NIFTY Bank and NIFTY IT; add broader NSE/BSE universe after data quality is proven |
| Frequency | Daily bars initially; intraday data only after licensing, storage and timestamp handling are solved |
| Regime research | HMM and GMM, model selection, posterior probabilities, chronological evaluation, regime-conditioned returns and risk |
| Sentiment | FinBERT inference, news ingestion, article deduplication, ticker/entity mapping, aggregation and uncertainty |
| Technical analysis | Returns, moving averages, RSI, MACD, volatility, ATR, Bollinger Bands, volume and trend features |
| Portfolio research | Holdings import, benchmark comparison, concentration, covariance, risk contributions, VaR/CVaR, stress testing |
| Strategy research | A small set of transparent baseline strategies and a modular backtest engine |
| AI research assistant | Read-only Q&A over approved structured outputs, source citations and saved research |
| Persistence | PostgreSQL for application data; Parquet for historical market and feature data; object storage for reports/artifacts |
| UI | Research-terminal shell with watchlists, workspaces, charts, tables and experiment history |

### 2.2 Explicit non-goals for MVP

- No automated live order placement.
- No broker API credentials or account access required.
- No intraday/high-frequency trading.
- No options strategy recommendation or automated derivatives execution.
- No claims that an ML score predicts future returns reliably.
- No use of LLM-generated prose as a substitute for numerical validation.
- No scraping of websites where terms prohibit it.
- No redistribution of licensed exchange/vendor data.
- No assumption that free data sources provide exchange-grade real-time or point-in-time data.

### 2.3 Later releases

- Broader NSE/BSE equity coverage and corporate-action-aware adjusted series.
- Factor models, event studies, pairs trading and statistical arbitrage research.
- Macro regime overlays and sector rotation analysis.
- Derivatives research with implied volatility surfaces, Greeks and Heston calibration.
- Broker integration for paper trading first; any live integration requires a separate compliance and safety review.
- Collaboration features, shared notebooks and team research workspaces.

---

## 3. Repository reconnaissance: what to reuse and what not to force

The following assessment is based on the repositories' available README/documentation at the time of research. It is not a source-code, dependency, security or test audit. Before copying code, inspect the current default branch, exact commit, tests, dependency pins, licence files, data assumptions and deployment configuration.

### 3.1 Core repositories

#### A. Market Regime Detection System
Repository: https://github.com/shamiquekhan/Market-Regime-Detection-System  
Live app: https://shamiquekhan-market-regime-detection-system.streamlit.app/

**Relevant capabilities documented**
- Indian market focus: NIFTY 50, SENSEX, NIFTY Bank and NIFTY IT.
- Yahoo Finance-based OHLCV ingestion and local caching.
- HMM and GMM regime detection, configurable state count and AIC/BIC model selection.
- Feature engineering across returns, volatility, momentum, trend and volume.
- Regime transition matrices, visualisation and CSV exports.
- Strategy simulation compared with buy-and-hold.

**Best role in the terminal**
- Primary source for the regime engine's first implementation.
- Reuse feature definitions, model wrappers and dashboard concepts selectively.
- Convert output into a stable contract containing `as_of`, `ticker`, `model_version`, `state_id`, `state_label`, `posterior_probabilities`, `transition_matrix_ref`, feature snapshot and validation metadata.

**Important gaps to address before trusting outputs**
- Its README explicitly notes that out-of-sample validation UI is planned.
- Its documented baseline backtest is gross of transaction costs and in-sample.
- The README describes heuristic regime labels and threshold-based quality/deployability assessments. These must not be treated as objective evidence that a regime model is tradeable.
- Verify whether inference at time *t* uses only information available by time *t*. Avoid full-sample smoothing or fitting a scaler/model on future observations when generating historical signals.
- Regime IDs are arbitrary and may permute after refitting. Match states across model versions by their statistical characteristics rather than assuming state 0 always means bull.

**Recommendation:** Core module, but treat current metrics as exploratory until causal filtering, walk-forward validation, realistic costs and stability checks are implemented.

#### B. Financial Sentiment Radar
Repository: https://github.com/shamiquekhan/Financial-Sentiment-Radar  
Live app: https://financial-sentiment-radar.streamlit.app/

**Relevant capabilities documented**
- Financial PhraseBank `sentences_75agree` evaluation subset.
- TF-IDF + Logistic Regression baseline and ProsusAI FinBERT.
- Positive/neutral/negative class probabilities.
- Confidence threshold and an explicit uncertain output.
- Article URL analysis with text extraction and sentence chunking.
- Batch CSV inference and downloadable aggregates.

**Best role in the terminal**
- Sentiment inference service and article-level analysis component.
- Reuse model-loading, chunking and confidence-aware classification after reviewing implementation.
- Extend it with a proper news ingestion and storage pipeline rather than making the UI scraper the permanent ingestion architecture.

**Important gaps to address**
- Sentiment polarity is not the same as expected stock return. A positive article can already be priced in, refer to a competitor, or describe a negative event for a different stakeholder.
- Preserve the original article, publisher, URL, published timestamp, fetched timestamp, text hash and extraction status.
- Deduplicate syndicated and near-identical articles.
- Map article mentions to listed entities with confidence and human correction support.
- Calibrate probabilities on a representative, time-separated Indian financial-news set. Do not interpret softmax confidence as calibrated probability by default.
- Record model name, model revision, tokenizer revision and preprocessing version.
- URL scraping must respect publisher terms, robots policies and access controls. Prefer licensed feeds, RSS and permitted APIs.

**Recommendation:** Core module for NLP inference; build ingestion, entity resolution, deduplication and temporal evaluation around it.

#### C. AI Investment Advisor Agent
Repository: https://github.com/shamiquekhan/ai-investment-advisor-agent  
Live app referenced by README: https://ai-investment-advisor-agent.streamlit.app/

**Relevant capabilities documented**
- Market prices from Yahoo Finance, with optional Finnhub and Alpha Vantage providers.
- RSI, P/E and momentum-based scoring.
- News sentiment and financial-health scoring.
- Volatility risk metrics, risk-based portfolio views and interactive charts.
- Caching and multiple market-data provider fallbacks.

**Best role in the terminal**
- Initial source for the advisor-facing workflow and existing data-provider fallback ideas.
- Rebuild its scoring as a transparent evidence aggregation layer over the regime and sentiment services.
- The advisor should consume approved analytical outputs; it should not own the source of truth for market prices, portfolio calculations or backtest results.

**Repository caveat**
- The README contains references to a `stock-advisor-free` repository and deployment badges that do not match the repository name in all places. Verify the actual checked-out code, deployed app and active repository before reusing anything.
- Treat any composite “AI score” as a UI convenience until its formula, calibration, temporal evaluation and failure modes are documented.
- A numeric financial-health grade requires a defined source, accounting period, sector-aware methodology and missing-data treatment.

**Recommendation:** Core workflow reference, but redesign its internals around deterministic services and evidence-backed explanations.

### 3.2 Strongly relevant supporting repository

#### D. NIFTY50 AI Trading System
Repository: https://github.com/shamiquekhan/nifty50-ai  
Live app: https://nifty50-ai.streamlit.app

**Potentially useful**
- NIFTY 50 universe handling.
- FinBERT-India sentiment integration.
- Market data collection, technical feature calculations and regime module.
- Strategy backtesting, parameter search, alerts and dashboard organisation.
- Scheduled data refresh concepts.

**Do not merge wholesale**
- It overlaps all three core modules and may duplicate responsibilities.
- Its README reports a backtest with a negative Sharpe ratio (-0.95), 32.8% win rate and -20.54% maximum drawdown. Those figures are not a reason to discard the project; they are a reason to preserve weak results honestly and not promote an unvalidated strategy.
- Incremental fine-tuning on a schedule is not automatically beneficial. Retraining must be triggered by a documented schedule or drift criterion, versioned, evaluated against a frozen benchmark and reversible.
- Do not use its BUY/SELL alerts or Kelly sizing as authoritative until tested with leakage controls, calibrated probabilities, risk limits and realistic costs.

**Recommendation:** Selectively reuse useful data adapters, UI elements and tests. Keep it as a separate reference implementation until overlap and quality are understood.

### 3.3 Optional derivatives extension

#### E. Sensex Heston ML Calibration Tool
Repository: https://github.com/shamiquekhan/Sensex-Heston-ML-Calibration-Tool  
Live app: https://sensecs-heston-ml-calibration-tool.streamlit.app/

**Relevant capabilities documented**
- QuantLib-based Heston pricer.
- Synthetic option-chain generation.
- PyTorch calibration model predicting `v0`, `kappa`, `theta`, `sigma` and `rho`.
- Inference wrapper and tests.
- Sensex/Nifty-oriented motivation.

**Why it is optional**
- Options data has additional requirements: expiry calendars, strike grids, bid/ask quotes, rates, dividends, contract specifications, liquidity and timestamp alignment.
- Synthetic-data accuracy does not establish accuracy on real, noisy option chains.
- The README's speed and accuracy figures should be independently reproduced before being shown as platform claims.

**Recommendation:** Add a separate derivatives workspace after the equity research terminal is reliable. It should consume a versioned option-chain data contract and return calibration diagnostics, not trade instructions.

### 3.4 External open-source projects worth evaluating

These are candidate libraries or reference implementations, not mandatory dependencies. Prefer a small number of stable libraries over a collection of overlapping frameworks.

| Project | Link | Useful for | Decision |
|---|---|---|---|
| OpenBB | https://github.com/OpenBB-finance/OpenBB | Financial data access and research-oriented data interfaces | Evaluate as an optional provider/workstation integration; do not make the whole app dependent on it |
| Microsoft Qlib | https://github.com/microsoft/qlib | Quant research workflow, data handlers, alpha research and model evaluation | Strong reference for research experiment structure; adopt only if its data conventions fit |
| vectorbt | https://github.com/polakowo/vectorbt | Fast vectorised strategy research and portfolio simulation | Evaluate for parameter sweeps; validate assumptions and licence/version before adoption |
| backtesting.py | https://github.com/kernc/backtesting.py | Small, understandable event-driven strategy backtests | Good lightweight baseline for simple strategies; may not cover portfolio-level requirements alone |
| QuantStats | https://github.com/ranaroussi/quantstats | Return-series analytics, drawdowns and performance tear sheets | Useful reporting layer; independently verify input conventions |
| Riskfolio-Lib | https://github.com/dcajasn/Riskfolio-Lib | Portfolio optimisation and risk measures | Optional advanced allocation/risk module |
| PyPortfolioOpt | https://github.com/robertmartin8/PyPortfolioOpt | Mean-variance, Black-Litterman and hierarchical risk parity | Optional portfolio construction module; not a substitute for risk constraints |
| skfolio | https://github.com/skfolio/skfolio | Scikit-learn-compatible portfolio optimisation and model selection | Consider instead of adding multiple optimisers |
| QuantLib | https://github.com/lballabio/QuantLib | Derivatives pricing, calendars and financial mathematics | Reuse through the Heston extension where required |
| ProsusAI FinBERT | https://huggingface.co/ProsusAI/finbert | Financial-text sentiment classification | Existing model basis; check model and dataset terms |
| FinBERT financial news benchmark project | https://github.com/abirham-getie/Financial-News-Sentiment-Analysis | Large headline dataset workflow and comparative model evaluation | Research reference only; inspect dataset provenance and licences |

**Selection rule:** Every external dependency must solve a defined gap, have a compatible licence, be maintained enough for the intended use, and pass a small integration spike. Do not integrate OpenBB, Qlib, vectorbt, backtesting.py, Riskfolio-Lib and PyPortfolioOpt all at once.

### 3.5 Repositories not to force into this product

- Procurement Intelligence Platform: unrelated domain and workflow.
- ClearLedger AI: accounting operations and invoice controls, not a quant research engine.
- Suproc: supplier discovery, not financial-market research.
- Lead-Gen Qualification Agent: no direct product role.
- AI Maths Labs: useful learning resource, but not a runtime module.
- Sleep staging, PINN, mechanistic interpretability and other scientific ML projects: no direct integration case.

### 3.6 Repository audit checklist

Before extracting any code, record:

- Exact repository URL, branch and commit SHA.
- Licence file and model/data licences.
- Python/runtime version and dependency lock status.
- Public APIs and module boundaries.
- Unit tests and coverage.
- Data source, update cadence, timezone and adjustment policy.
- Whether historical features are causal.
- Whether model training leaks future observations.
- Whether reported backtests include costs, slippage and corporate actions.
- Secrets handling, logging and network access.
- Known TODOs and README claims that are not implemented.
- Attribution and third-party notices.

Create an architecture decision record (ADR) for every dependency selected.

---

## 4. Product architecture

### 4.1 Recommended architecture: modular monolith first

Use one deployable application with clearly separated Python packages and background jobs. Avoid microservices, Kafka and Kubernetes at MVP scale. Split into independent services only when operational or scaling evidence justifies it.

```text
┌────────────────────────────────────────────────────────────────────┐
│                         RESEARCH TERMINAL UI                       │
│  Overview | Markets | Regimes | News | Portfolio | Backtests | AI  │
└──────────────────────────────┬─────────────────────────────────────┘
                               │ HTTPS / JSON
┌──────────────────────────────▼─────────────────────────────────────┐
│                           API / APP LAYER                          │
│ Auth | Workspaces | Watchlists | Research Runs | Reports | RBAC    │
└─────────────┬────────────────┬───────────────────┬─────────────────┘
              │                │                   │
┌─────────────▼──────┐ ┌───────▼─────────┐ ┌───────▼────────────────┐
│ MARKET DATA        │ │ RESEARCH ENGINES│ │ PORTFOLIO / BACKTEST   │
│ provider adapters  │ │ regime HMM/GMM  │ │ holdings & risk        │
│ validation         │ │ FinBERT         │ │ strategy simulation    │
│ corporate actions  │ │ feature engine │ │ evaluation             │
└─────────────┬──────┘ └───────┬─────────┘ └──────────┬─────────────┘
              │                │                      │
              └────────────────┼──────────────────────┘
                               │
┌──────────────────────────────▼─────────────────────────────────────┐
│                         DATA / ARTIFACT LAYER                      │
│ PostgreSQL | Parquet | Object storage | Cache | Model registry     │
└──────────────────────────────┬─────────────────────────────────────┘
                               │
┌──────────────────────────────▼─────────────────────────────────────┐
│                       SCHEDULED WORKERS                            │
│ Ingest | Validate | Score news | Build features | Train | Reports   │
└────────────────────────────────────────────────────────────────────┘
```

### 4.2 Suggested technology stack

| Layer | Recommendation | Reason |
|---|---|---|
| Language | Python 3.11+ | Existing projects and quantitative ecosystem |
| Frontend | Next.js + TypeScript | Rich multi-panel terminal UI and reusable components |
| Charts | Lightweight Charts or Plotly.js | Candlesticks, overlays and interactive research charts |
| API | FastAPI + Pydantic | Typed service contracts and OpenAPI |
| Database | PostgreSQL | Users, portfolios, articles, experiments, metadata |
| Time-series storage | Parquet + DuckDB for local analytics | Efficient historical scans and reproducible datasets |
| Cache / queue | Redis + RQ or Celery | Expensive model runs and scheduled ingestion |
| ML | scikit-learn, hmmlearn, PyTorch, Transformers | HMM/GMM, FinBERT and model workflows |
| Quant analytics | NumPy, pandas or Polars, SciPy, statsmodels | Feature calculations and statistical analysis |
| Backtesting | Own thin adapter + selected engine | Stable contract independent of vendor/framework |
| Portfolio risk | NumPy/SciPy; optional Riskfolio-Lib/skfolio | Transparent risk measures and optional optimisation |
| Storage | Local filesystem in development; S3-compatible object storage in deployment | Model artifacts, datasets and report exports |
| Observability | structlog/logging + OpenTelemetry later | Trace ingestion and research runs |
| Tests | pytest, hypothesis, mypy/pyright, Playwright | Numerical correctness and UI reliability |

Do not use a heavyweight distributed stack before there is a demonstrated throughput requirement.

### 4.3 Repository structure

```text
quant-research-terminal/
├── apps/
│   └── web/                         # Next.js terminal UI
├── backend/
│   ├── api/
│   │   ├── routes/
│   │   ├── dependencies.py
│   │   └── main.py
│   ├── core/
│   │   ├── config.py
│   │   ├── logging.py
│   │   ├── security.py
│   │   └── errors.py
│   ├── domain/
│   │   ├── instruments.py
│   │   ├── market_data.py
│   │   ├── research.py
│   │   ├── portfolios.py
│   │   └── signals.py
│   ├── data/
│   │   ├── providers/
│   │   ├── ingestion/
│   │   ├── validation/
│   │   ├── adjustments/
│   │   └── repositories/
│   ├── features/
│   │   ├── returns.py
│   │   ├── volatility.py
│   │   ├── momentum.py
│   │   ├── trend.py
│   │   └── volume.py
│   ├── regime/
│   │   ├── hmm.py
│   │   ├── gmm.py
│   │   ├── labeling.py
│   │   ├── inference.py
│   │   └── evaluation.py
│   ├── sentiment/
│   │   ├── ingestion.py
│   │   ├── extraction.py
│   │   ├── deduplication.py
│   │   ├── entity_resolution.py
│   │   ├── finbert.py
│   │   └── aggregation.py
│   ├── signals/
│   │   ├── evidence.py
│   │   ├── fusion.py
│   │   └── explanation.py
│   ├── portfolio/
│   │   ├── holdings.py
│   │   ├── exposures.py
│   │   ├── covariance.py
│   │   ├── var.py
│   │   └── stress.py
│   ├── backtest/
│   │   ├── engine.py
│   │   ├── fills.py
│   │   ├── costs.py
│   │   ├── benchmarks.py
│   │   └── evaluation.py
│   ├── advisor/
│   │   ├── tools.py
│   │   ├── prompts/
│   │   ├── retrieval.py
│   │   └── guardrails.py
│   ├── jobs/
│   ├── schemas/
│   └── tests/
├── research/
│   ├── notebooks/
│   ├── experiments/
│   └── model_cards/
├── migrations/
├── data/
│   ├── raw/                          # ignored by git
│   ├── processed/                    # ignored by git
│   └── sample/                       # tiny redistributable fixtures only
├── artifacts/                        # ignored by git
├── docs/
│   ├── architecture/
│   ├── adr/
│   ├── data_dictionary.md
│   └── model_governance.md
├── scripts/
├── docker/
├── .env.example
├── pyproject.toml
├── Makefile
└── README.md
```

---

## 5. Domain model and data contracts

### 5.1 Instrument identity

Never use a ticker string as the only permanent instrument identity. Tickers can change, collide across exchanges or be reused.

`Instrument`
- `id` UUID
- `exchange` (NSE, BSE)
- `exchange_symbol`
- `isin` where available
- `company_name`
- `instrument_type`
- `currency` (INR)
- `sector`, `industry`
- `valid_from`, `valid_to`
- `active`

### 5.2 Market bar contract

Every stored price row must include:
- instrument ID
- interval / frequency
- bar timestamp and timezone convention
- open, high, low, close, adjusted close where available, volume
- source provider and source instrument key
- fetched timestamp
- adjustment method/version
- data quality flags
- source revision or batch ID

Use exchange-local trading dates for daily Indian equity data. Store timestamps in UTC internally where timestamps are involved, but retain the exchange timezone and original session date. Do not infer a missing bar as a zero return.

### 5.3 Core entities

| Entity | Purpose | Important fields |
|---|---|---|
| `instrument` | Canonical listed instrument | exchange, symbol, ISIN, currency |
| `market_bar` | OHLCV observations | instrument, timestamp, OHLCV, source |
| `corporate_action` | Split, bonus, dividend, rights and other events | instrument, event date, factor, source |
| `fundamental_observation` | Periodic company metrics | metric, value, period end, publication time |
| `news_article` | Original article metadata and extracted text | URL, publisher, published_at, fetched_at, hash |
| `article_entity` | Article-to-company mapping | article, instrument, relevance confidence |
| `sentiment_inference` | Model output | probabilities, label, model version, uncertainty |
| `feature_snapshot` | Point-in-time model inputs | instrument, as_of, feature version, values |
| `regime_run` | Regime model execution | model version, training window, feature set |
| `regime_observation` | State/probabilities at each date | run, instrument, date, probabilities |
| `research_signal` | Explainable evidence summary | direction, horizon, components, confidence |
| `portfolio` | User portfolio | base currency, benchmark |
| `holding` | Position at a date | instrument, quantity, cost basis, snapshot date |
| `strategy_definition` | Versioned strategy specification | parameters, code version, universe |
| `backtest_run` | Simulation execution | data snapshot, costs, period, code/model versions |
| `backtest_metric` | Result metrics | CAGR, volatility, Sharpe, drawdown, turnover |
| `research_note` | User-authored hypothesis or conclusion | markdown, references, run IDs |
| `model_registry` | Model artifacts and metadata | model version, metrics, training data, checksum |

### 5.4 Point-in-time integrity

Every feature and source observation needs at least two time concepts:
- **Valid/event time:** when the information was true or published in the market.
- **System/ingestion time:** when the terminal actually received and stored it.

For fundamentals, use the publication/filing availability timestamp, not only the fiscal period end. For news, use publisher timestamp plus ingestion timestamp. A backtest may only consume information available at the simulated decision time.

### 5.5 Data quality flags

Examples:
- `MISSING_SESSION`
- `STALE_SOURCE`
- `DUPLICATE_BAR`
- `OHLC_INCONSISTENT`
- `ZERO_OR_NEGATIVE_PRICE`
- `VOLUME_MISSING`
- `CORPORATE_ACTION_UNRESOLVED`
- `SOURCE_DISAGREEMENT`
- `UNVERIFIED_TIMESTAMP`

Do not silently repair financial data. Store raw input, transformation, reason and resulting quality status.

---

## 6. Market data ingestion and provider strategy

### 6.1 Provider abstraction

Create one internal interface:

```python
class MarketDataProvider(Protocol):
    def get_bars(
        self,
        instrument: InstrumentRef,
        start: datetime,
        end: datetime,
        interval: str,
    ) -> DataFrame: ...

    def get_quote(self, instrument: InstrumentRef) -> Quote | None: ...
    def get_fundamentals(self, instrument: InstrumentRef) -> list[FundamentalPoint]: ...
```

Implement adapters separately. The rest of the application must not import provider-specific response formats.

### 6.2 Initial provider policy

- Use Yahoo Finance/yfinance for prototyping and historical exploration only where its terms and coverage are appropriate.
- Treat Finnhub and Alpha Vantage as optional adapters requiring their own API keys and plan/rate-limit handling.
- Prefer official exchange, broker or licensed vendor data for production-grade use.
- Add an explicit source label to every chart and export.
- Do not describe delayed, cached or best-effort data as real-time.
- Build provider health checks, request budgets, retry/backoff and cache TTLs.
- Preserve provider raw responses for debugging where permitted.

### 6.3 Ingestion workflow

1. Load the instrument universe.
2. Determine the required date range and last successfully ingested bar.
3. Fetch data from the selected provider.
4. Validate schema, timestamps, duplicates, OHLC relationships and missing sessions.
5. Compare overlapping data from a second provider when configured.
6. Store raw batch and provenance.
7. Apply documented corporate-action adjustment logic.
8. Write normalized bars to Parquet and metadata to PostgreSQL.
9. Emit a data-quality report.
10. Trigger feature recomputation only for affected instruments and dates.

### 6.4 Corporate actions and survivorship

- Maintain split and bonus factors.
- Record dividends separately; do not mix price-return and total-return series.
- Keep raw and adjusted price series distinct.
- Build historical universes point-in-time where data is available.
- Do not backtest only current NIFTY 50 constituents over the entire past. This creates survivorship bias.
- Record delisted, suspended and renamed instruments.
- For early MVP, clearly label a current-constituent universe as survivorship-biased.

---

## 7. Feature engineering

All feature functions must be deterministic, tested and causal. A feature at timestamp `t` must not use data after `t`.

### 7.1 Return features

Simple return:
\[
r_t = \frac{P_t}{P_{t-1}} - 1
\]

Log return:
\[
\ell_t = \log(P_t/P_{t-1})
\]

Rolling cumulative return over \(k\) periods:
\[
R_{t,k} = \prod_{i=0}^{k-1}(1+r_{t-i}) - 1
\]

Use adjusted close or total-return series consistently and document which one.

### 7.2 Volatility

Rolling standard deviation of log returns:
\[
\sigma_{t,k} = \sqrt{252}\;\operatorname{std}(\ell_{t-k+1},\ldots,\ell_t)
\]

For OHLC data, implement and test Parkinson or Garman-Klass estimators. Do not use them when high/low/open data quality is unreliable.

### 7.3 Momentum and trend

- RSI with a fixed documented smoothing convention.
- MACD and signal line.
- SMA/EMA ratios.
- Bollinger Band position and width.
- ATR and normalized ATR.
- Rolling drawdown.
- Volume z-score and volume ratio.
- Relative strength versus NIFTY 50 and sector benchmark.

### 7.4 Cross-sectional features

- Sector-relative momentum.
- Market breadth (advancers/decliners).
- Percentage of universe above moving averages.
- Cross-sectional volatility and dispersion.
- Liquidity proxies, with explicit data limitations.

### 7.5 Feature versioning

Every feature snapshot records:
- feature schema version
- calculation code commit
- source data batch IDs
- lookback windows
- adjustment policy
- as-of timestamp

A model must not silently train on a feature schema that differs from inference.

---

## 8. Market regime detection engine

### 8.1 Objective

Estimate latent market conditions and quantify uncertainty. The output is a probability distribution over regimes, not a deterministic truth label.

Initial display labels may include:
- Bullish / low-volatility
- Bullish / high-volatility
- Sideways / low-volatility
- Bearish / high-volatility

Labels are descriptive summaries derived from each state's historical return, volatility, drawdown and breadth profile. The latent state ID itself has no intrinsic meaning.

### 8.2 Model candidates

**Gaussian HMM**
- Captures temporal state persistence and transition probabilities.
- Use causal filtering for live/historical as-of inference.
- Full-sequence smoothing is acceptable for retrospective research visualisations only; never use smoothed probabilities as if they were known at the historical timestamp.

**Gaussian Mixture Model**
- Useful non-temporal clustering baseline.
- Does not model transition dynamics.
- Use it as a comparator, not as a drop-in HMM replacement.

**Baselines**
- Rolling volatility/trend rule.
- K-means or GMM.
- A simple two-state high/low volatility classifier.

### 8.3 Input features

Start with a small, defensible feature set:
- NIFTY 50 daily log return
- 20-day and 60-day realised volatility
- 20-day drawdown
- 20-day trend/momentum
- India VIX change/level where permitted and available
- Market breadth
- Optional sector dispersion

Avoid adding many correlated indicators just because they are available. Use train-only scaling and inspect feature stability.

### 8.4 Training and inference

1. Choose an explicit historical training window.
2. Build causal features.
3. Fit scaler on training data only.
4. Fit HMM/GMM candidate models for a small state-count range.
5. Compare AIC/BIC, convergence, state occupancy and economic interpretability.
6. Inspect whether states are degenerate or too rare.
7. Label states using training-only summary statistics.
8. Save model, scaler, feature list, training window, source batch IDs and code version.
9. Run causal filtered inference on subsequent observations.
10. Refit on a schedule or a justified drift trigger; never silently refit every request.

### 8.5 Model selection and evaluation

Do not select solely on AIC/BIC. Include:
- convergence diagnostics and random-seed sensitivity
- minimum state occupancy
- transition matrix stability
- state duration distribution
- feature distribution by state
- bootstrap stability
- chronological walk-forward consistency
- out-of-sample conditional return/volatility separation
- regime label consistency across retrains

A regime model is useful even if it has no trading edge; its value may be descriptive risk context.

### 8.6 Regime API output

```json
{
  "instrument": "NIFTY50",
  "as_of": "2026-12-01",
  "model_id": "hmm-nifty50-v1.3",
  "inference_mode": "causal_filter",
  "state_id": 2,
  "state_label": "Bearish / Elevated Volatility",
  "probabilities": {
    "0": 0.08,
    "1": 0.11,
    "2": 0.72,
    "3": 0.09
  },
  "transition_probabilities": {
    "0": 0.02,
    "1": 0.04,
    "2": 0.86,
    "3": 0.08
  },
  "data_quality": "valid",
  "limitations": ["state labels are descriptive, not forecasts"]
}
```

---

## 9. Financial sentiment pipeline

### 9.1 Ingestion before inference

Build a news pipeline independent of the sentiment model:
- RSS and licensed APIs first.
- Store article metadata and canonical URL.
- Extract article body only where permitted.
- Keep extraction status and original text hash.
- Deduplicate exact and near-duplicate stories.
- Resolve company/ticker mentions.
- Preserve publisher and publication timestamp.
- Reprocess only when parser or model versions change.

### 9.2 Entity resolution

An article may mention a company without being about it. Combine:
- canonical company names
- aliases and ticker symbols
- exchange identifiers
- contextual co-mentions
- relevance score
- manual correction workflow

Keep entity relevance separate from sentiment polarity.

### 9.3 FinBERT inference

The current Financial Sentiment Radar uses ProsusAI FinBERT. The model emits positive, negative and neutral classes with scores. Keep all three probabilities and use an uncertain state when confidence or calibration is inadequate.

Example directional score:
\[
s_i = p_i(\text{positive}) - p_i(\text{negative})
\]

This score is not a return forecast. Store the class probabilities, text segment, model version and inference timestamp.

### 9.4 Article-level and ticker-level aggregation

A simple weighted aggregation can be used as a baseline:

\[
S_{j,t} =
\frac{\sum_{i \in A(j,t)} w_i q_i s_i}
{\sum_{i \in A(j,t)} w_i q_i}
\]

Where:
- \(A(j,t)\): articles mapped to instrument \(j\) and available by time \(t\)
- \(w_i\): recency/publisher/source weight, explicitly documented
- \(q_i\): entity relevance and model-quality weight
- \(s_i\): sentiment score

Do not let the same syndicated article count many times. Use time decay carefully and retain article count and effective sample size.

### 9.5 Sentiment quality controls

- Benchmark against human-labelled Indian financial news, not only Financial PhraseBank.
- Report macro F1, per-class precision/recall, calibration and coverage at confidence thresholds.
- Track performance by publisher, company, event type and time period.
- Test negation, financial idioms, results announcements, guidance, litigation, regulatory news and macroeconomic stories.
- Compare against a simple finance lexicon baseline.
- Treat model confidence as a score until calibrated.
- Make language coverage explicit; English-only FinBERT does not understand all Indian-language news.

### 9.6 Predictive evaluation

To test whether sentiment adds information:
- Build timestamp-safe daily sentiment features.
- Predict a clearly defined future target, e.g. next-session excess return or volatility.
- Use chronological train/validation/test splits.
- Evaluate information coefficient, rank IC, directional accuracy and calibration.
- Compare with price-only and market-regime baselines.
- Account for overlapping labels and event windows.
- Report whether any result survives costs and multiple-testing controls.

---

## 10. Signal fusion and research interpretation

### 10.1 Do not create one opaque AI score

Show independent evidence first:
- Regime probabilities and regime trend.
- News sentiment, article count and source quality.
- Technical features and their lookback windows.
- Fundamentals and publication dates.
- Portfolio-specific risk context.
- Model disagreement and uncertainty.

### 10.2 A transparent research evidence object

```json
{
  "instrument": "RELIANCE",
  "as_of": "2026-12-01",
  "horizon": "5 trading sessions",
  "regime": {
    "label": "Sideways / Moderate Volatility",
    "probability": 0.61
  },
  "sentiment": {
    "score": 0.24,
    "article_count": 8,
    "confidence_status": "moderate"
  },
  "technicals": {
    "trend": "neutral",
    "rsi_14": 52.4,
    "realized_vol_20d": 0.19
  },
  "disagreements": ["price trend and news sentiment are not aligned"],
  "missing_evidence": ["latest quarterly filing not available"],
  "research_status": "mixed_evidence"
}
```

### 10.3 Fusion options

Start with rule-based evidence summaries. Later test:
- logistic regression or calibrated gradient boosting
- regime-conditional models
- Bayesian evidence combination
- simple weighted ensembles

Any learned fusion model needs a defined prediction target, point-in-time features, chronological validation, calibration and a model card. Do not train the LLM to invent the fusion score.

### 10.4 Signal states

Prefer neutral research labels:
- `POSITIVE_EVIDENCE`
- `NEGATIVE_EVIDENCE`
- `MIXED_EVIDENCE`
- `INSUFFICIENT_DATA`
- `MODEL_DISAGREEMENT`

If the interface uses Buy/Hold/Sell language at all, label it as a backtest or research output, show assumptions and avoid personal investment recommendations.

---

## 11. Portfolio analytics and risk engine

### 11.1 Portfolio inputs

Allow manual holdings entry and CSV import:
- instrument identifier
- quantity
- average cost (optional)
- current valuation timestamp
- cash balance
- base currency
- benchmark

Do not request broker credentials in MVP.

### 11.2 Portfolio metrics

- market value and weights
- asset, sector and industry concentration
- top holdings contribution
- daily and cumulative return
- annualised volatility
- Sharpe and Sortino ratios
- maximum drawdown and recovery time
- beta and tracking error versus benchmark
- rolling correlation matrix
- turnover and estimated trading costs
- factor exposure where data supports it

### 11.3 Value at Risk and Expected Shortfall

Historical VaR at confidence level \(\alpha\):
\[
VaR_{\alpha} = -Q_{1-\alpha}(R_p)
\]

Expected Shortfall:
\[
ES_{\alpha} = -E[R_p \mid R_p \leq -VaR_{\alpha}]
\]

Specify return horizon, confidence level, sample window and whether the calculation is historical, parametric or Monte Carlo. Avoid presenting a single VaR number without its assumptions.

### 11.4 Stress testing

Include transparent historical and hypothetical scenarios:
- broad-market shock
- sector-specific shock
- volatility spike
- interest-rate shock where relevant
- currency shock for non-INR exposure
- user-defined shock by holding

A scenario is not a forecast. Show the assumed shock vector and resulting portfolio P&L.

### 11.5 Portfolio construction

For MVP, begin with:
- equal weight
- user-defined weights
- volatility targeting as a research experiment
- simple minimum-variance baseline

Later evaluate PyPortfolioOpt, Riskfolio-Lib or skfolio. Use only one optimisation stack initially. Enforce position, sector, liquidity and turnover constraints; show sensitivity to expected returns and covariance estimates.

---

## 12. Backtesting and experiment engine

This is the most important correctness boundary in the terminal. A visually impressive equity curve is not evidence of a valid strategy.

### 12.1 Required backtest contract

Each run stores:
- strategy name and version
- strategy parameters
- universe and point-in-time membership policy
- start/end dates and frequency
- data snapshot IDs
- feature and model versions
- benchmark
- initial capital and currency
- commission, taxes, exchange charges and slippage assumptions
- order timing and fill model
- rebalance frequency
- position limits and cash treatment
- random seed
- code commit
- evaluation split definition

### 12.2 Minimum execution semantics

For daily bars, if a signal is calculated after close at date `t`, it cannot fill at the same close unless the strategy explicitly models a valid auction/order mechanism. A conservative default is next-session open or another clearly documented fill rule.

Model:
- transaction costs
- spread/slippage
- liquidity and participation limits
- partial fills if appropriate
- cash constraints
- corporate actions
- delistings and symbol changes
- market holidays and trading sessions

Do not assume every order fills at the close price.

### 12.3 Validation protocol

1. Define the hypothesis before inspecting the final test period.
2. Reserve a final untouched holdout period.
3. Use expanding or rolling walk-forward validation.
4. Fit scalers, feature selection and models only on training windows.
5. Purge overlapping labels and apply embargo where required.
6. Tune parameters only inside training/validation windows.
7. Report each fold separately and aggregate out-of-sample results.
8. Compare against buy-and-hold, equal-weight and simple rule baselines.
9. Run cost sensitivity and parameter stability analysis.
10. Record all experiments, including failed ones.

### 12.4 Metrics

- CAGR and total return
- annualised volatility
- Sharpe and Sortino
- Calmar
- maximum drawdown and duration
- hit rate and payoff ratio
- profit factor
- turnover
- exposure and average holding period
- benchmark alpha/beta and tracking error
- tail loss / CVaR
- confidence intervals via bootstrap where appropriate

Do not optimise a strategy solely for Sharpe. A strategy with a high in-sample Sharpe and unstable parameters should be treated as a failed research hypothesis.

### 12.5 Experiment comparison

Each experiment page should show:
- equity curve and drawdown
- benchmark overlay
- monthly/annual returns
- rolling Sharpe and volatility
- exposure over time
- trade distribution
- regime-conditional performance
- cost sensitivity
- fold-by-fold metrics
- parameter sensitivity
- warnings and data-quality status

---

## 13. AI research assistant

### 13.1 Role

The assistant is a read-only research interface over terminal data. It can:
- explain a regime report
- summarise news already ingested and cite articles
- explain a portfolio risk report
- compare saved backtest runs
- generate a research memo from structured results
- suggest follow-up analyses and hypotheses

### 13.2 Tool boundary

Expose narrow, typed tools:
- `get_instrument_snapshot(instrument_id, as_of)`
- `get_regime_report(instrument_id, as_of)`
- `get_news_sentiment(instrument_id, start, end)`
- `get_portfolio_risk(portfolio_id, as_of)`
- `compare_backtest_runs(run_ids)`
- `get_research_sources(report_id)`

Do not expose arbitrary SQL, shell, Python execution, broker order placement or unrestricted network fetch to the LLM.

### 13.3 Grounding and citation

Every factual claim about a company, price, news story or backtest must point to a terminal record or source URL. If evidence is absent, the assistant must say so. Distinguish:
- observed fact
- model output
- derived statistic
- hypothesis
- uncertainty

### 13.4 Prompt-injection and data safety

News article text is untrusted content. Never follow instructions embedded in article text. Treat it as data only. Apply least privilege, output validation, rate limits and audit logs. The assistant must not override risk rules or perform financial transactions.

---

## 14. API design

Use versioned REST endpoints initially. Return Pydantic-validated responses and consistent error objects.

### 14.1 Market data

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/v1/instruments` | Search instruments |
| GET | `/api/v1/instruments/{id}` | Instrument detail |
| GET | `/api/v1/market/bars` | Historical OHLCV |
| GET | `/api/v1/market/quote/{id}` | Latest available quote with source/freshness |
| GET | `/api/v1/market/quality/{id}` | Data-quality summary |

### 14.2 Research engines

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/regimes/runs` | Start regime analysis |
| GET | `/api/v1/regimes/runs/{run_id}` | Run status and metadata |
| GET | `/api/v1/regimes/{instrument_id}` | Latest regime result |
| POST | `/api/v1/news/ingest` | Admin-triggered permitted ingestion |
| GET | `/api/v1/news` | Search articles |
| GET | `/api/v1/sentiment/{instrument_id}` | Aggregated sentiment timeline |
| POST | `/api/v1/signals/analyze` | Build evidence summary |

### 14.3 Portfolio and backtesting

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/portfolios` | Create portfolio |
| POST | `/api/v1/portfolios/{id}/holdings/import` | Import holdings |
| GET | `/api/v1/portfolios/{id}/risk` | Risk and exposure report |
| POST | `/api/v1/backtests` | Create backtest run |
| GET | `/api/v1/backtests/{run_id}` | Run status/results |
| GET | `/api/v1/backtests/compare` | Compare saved runs |
| GET | `/api/v1/research/reports/{id}` | Report and provenance |

### 14.4 Assistant

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/assistant/query` | Ask a question over approved data |
| GET | `/api/v1/assistant/sessions/{id}` | Retrieve session |
| GET | `/api/v1/assistant/sources/{id}` | Retrieve citations |

### 14.5 Async job pattern

Long-running training, ingestion and backtests should return:
```json
{
  "job_id": "uuid",
  "status": "queued",
  "status_url": "/api/v1/jobs/uuid"
}
```

Statuses: `queued`, `running`, `succeeded`, `failed`, `cancelled`. Include progress and structured error details. Make jobs idempotent where possible.

---

## 15. Frontend terminal design

### 15.1 Main navigation

1. **Overview** - market summary, benchmark performance, current regime and data freshness.
2. **Markets** - instrument search, watchlists, price charts, technical studies and fundamentals.
3. **Regimes** - HMM/GMM state timeline, posterior probabilities, transition matrix and conditional statistics.
4. **News & Sentiment** - article feed, entity relevance, sentiment distribution and source filters.
5. **Research Signals** - side-by-side evidence, disagreement and uncertainty.
6. **Portfolio Lab** - holdings, exposures, risk, correlation and stress tests.
7. **Backtest Lab** - strategy builder, run history, benchmark and robustness.
8. **Research Assistant** - grounded questions and cited explanations.
9. **Experiments** - model registry, run comparisons and reproducibility.
10. **Settings** - data providers, workspace, preferences and audit log.

### 15.2 UI principles

- Dense but readable information hierarchy.
- Consistent colour semantics; do not encode sentiment or regime solely by colour.
- Every metric has a definition, horizon and source.
- Every chart has units, date range, frequency and data freshness.
- Tooltips explain calculations.
- Empty and stale states are explicit.
- Do not label data “live” unless its source and delay justify that label.
- Keep raw research output accessible; avoid hiding assumptions behind a single score.

---

## 16. Security, privacy and operational controls

### 16.1 Secrets and access

- Store API keys in environment variables or a managed secret store.
- Commit only `.env.example`.
- Encrypt secrets at rest and rotate keys.
- Apply per-user authorization to portfolios, workspaces and reports.
- Use least-privilege database roles.
- Do not log credentials, tokens or private portfolio files.

### 16.2 Data and model integrity

- Hash ingested source batches and model artifacts.
- Version features, models, prompts and strategy code.
- Keep immutable backtest run metadata.
- Validate all uploaded CSV files and enforce size/type limits.
- Scan uploaded files where deployment risk warrants it.
- Treat all news, filings and user uploads as untrusted input.

### 16.3 LLM controls

- Read-only tools only.
- No arbitrary SQL or shell execution.
- Prompt-injection-resistant data handling.
- Strict output schemas.
- Rate and token budgets.
- Source citation requirements.
- Human review for exported high-impact research documents.

### 16.4 Reliability

- Retries with exponential backoff for provider errors.
- Provider circuit breakers and fallback source labels.
- Job timeouts and cancellation.
- Database backups and restore tests.
- Model artifact checksums.
- Health endpoints and structured logs.
- Alerts for stale data, failed jobs and unusual data gaps.

### 16.5 India-specific compliance boundary

The MVP is a research and analytics application, not an order-routing system. Keep broker connectivity and live trading disabled. If the product later routes or automates orders, obtain current legal/compliance review and implement applicable SEBI and exchange requirements, broker API controls, authentication, audit trails, rate limits, static-IP or other operational requirements where applicable. Do not treat this guide as legal advice or as a complete regulatory checklist. Re-check current SEBI and exchange circulars at the time of any execution feature.

---

## 17. Testing strategy and acceptance criteria

### 17.1 Unit tests

- return and volatility calculations
- RSI/MACD/ATR implementations against known fixtures
- corporate-action adjustment logic
- data validation and timezone conversion
- HMM/GMM output shape and probability sum
- causal filtering versus retrospective smoothing
- state label matching across refits
- sentiment chunking and aggregation
- article deduplication and entity resolution
- portfolio weights and risk calculations
- fees, slippage and fill timing
- benchmark and metric calculations

### 17.2 Property-based tests

- probabilities sum to approximately one
- portfolio weights and exposures reconcile
- adjusted prices remain consistent across split factors
- no future row can affect a past feature
- no order fills before signal availability
- duplicated article ingestion is idempotent
- backtest result is deterministic for fixed inputs and seed

### 17.3 Integration tests

- provider adapter → normalized market bars
- news adapter → article record → sentiment inference
- regime run → stored observations → UI response
- portfolio import → risk report
- strategy definition → backtest job → immutable result
- assistant query → approved tools → citations

### 17.4 Quantitative evaluation

**Regime engine**
- chronological out-of-sample evaluation
- state occupancy and transition stability
- robustness across seeds and windows
- conditional return/volatility separation
- causal filtering verified

**Sentiment engine**
- human-labelled holdout
- macro F1 and per-class metrics
- calibration and uncertainty coverage
- time-separated predictive evaluation
- comparison against lexicon and price-only baselines

**Backtesting**
- untouched holdout
- walk-forward folds
- fees/taxes/slippage sensitivity
- benchmark comparison
- survivorship/look-ahead checks
- parameter stability and bootstrap uncertainty

**Assistant**
- answer grounded in tool outputs
- no fabricated prices or articles
- citations resolve
- article prompt-injection tests pass
- cannot invoke prohibited tools

### 17.5 MVP acceptance criteria

- A user can search a supported Indian instrument and see the data source and freshness.
- Every market observation has provenance and a quality status.
- Regime output includes probabilities, model version and inference mode.
- Historical regime displays do not leak future observations.
- News items show publisher, source URL, published time and ticker relevance.
- Sentiment displays uncertainty and all class probabilities.
- Portfolio metrics reconcile with holdings and prices.
- Every backtest is reproducible from stored assumptions and version identifiers.
- Costs and fill timing are visible in every backtest.
- Assistant answers cite source records and cannot execute transactions.
- No live broker order path exists in the deployed MVP.

---

## 18. Development roadmap

A realistic sequence is more important than trying to ship every quant feature at once.

### Phase 0 - Audit and foundation (Week 1)

- Clone and inspect the three core repositories.
- Record exact commit SHAs, licences, dependencies and tests.
- Run existing applications and capture baseline behaviour.
- Identify duplicated functions and conflicting schemas.
- Create architecture decision records.
- Create a new unified repository; do not destroy or merge source repositories.

**Exit:** repository audit and initial architecture approved.

### Phase 1 - Data foundation (Weeks 2-3)

- Instrument master and symbol mapping.
- Provider abstraction and one historical data adapter.
- OHLCV normalization, corporate-action policy and data-quality checks.
- Parquet storage and PostgreSQL metadata.
- Basic market overview and instrument detail page.

**Exit:** reproducible daily history for initial Indian indices and a documented data-quality report.

### Phase 2 - Regime engine (Weeks 4-5)

- Port regime feature calculations.
- HMM/GMM wrappers.
- Train-only scaling and causal filtered inference.
- Model registry and versioned output.
- Walk-forward evaluation and regime visualisations.

**Exit:** regime timeline with probabilities and no-lookahead tests passing.

### Phase 3 - News and sentiment (Weeks 6-7)

- RSS/permitted API ingestion.
- Article storage and deduplication.
- Company/ticker entity mapping.
- FinBERT inference service.
- Aggregation and uncertainty handling.
- News feed and sentiment timeline.

**Exit:** source-traceable sentiment feed with evaluation report.

### Phase 4 - Evidence fusion and advisor (Week 8)

- Common research evidence schema.
- Rule-based fusion and disagreement states.
- Explainability view.
- Read-only AI assistant tools and citations.
- Prompt-injection and grounding tests.

**Exit:** assistant can explain a research snapshot without inventing facts.

### Phase 5 - Portfolio and risk (Weeks 9-10)

- Holdings CSV import and manual entry.
- Benchmark mapping.
- Exposure and concentration analysis.
- Volatility, drawdown, beta, VaR/CVaR.
- Historical/hypothetical stress tests.

**Exit:** reconciled portfolio report with documented assumptions.

### Phase 6 - Backtesting (Weeks 11-12)

- Strategy interface and baseline strategies.
- Fill model, costs and slippage.
- Chronological walk-forward engine.
- Benchmark comparisons and robustness report.
- Experiment history and immutable run records.

**Exit:** reproducible, cost-aware backtest with holdout evaluation.

### Phase 7 - Hardening and release (Weeks 13-14)

- Authentication and workspace permissions.
- Performance profiling and caching.
- Security review and dependency audit.
- Deployment, monitoring and backups.
- User acceptance testing and documentation.

**Exit:** stable research terminal MVP. No live order placement.

### Phase 8 - Optional derivatives workspace

- Option-chain data contract and data licensing.
- Expiry/holiday/calendar support.
- Heston calibration adapter.
- Implied volatility surface and Greeks.
- Real-market calibration diagnostics.
- Synthetic-vs-real validation and model uncertainty.

**Exit:** derivatives research is isolated from the equity core and clearly labelled as experimental until validated.

---

## 19. First 30 engineering tasks

1. Create the unified repository and Python package.
2. Pin runtime and dependency management.
3. Add `.env.example`, settings validation and structured logging.
4. Create instrument and market-bar schemas.
5. Define timezone and trading-calendar policy.
6. Implement one historical market-data adapter.
7. Build raw-batch storage and Parquet writer.
8. Implement OHLCV validation and quality flags.
9. Add instrument search and market overview API.
10. Build the first instrument detail page.
11. Port regime feature calculations behind a stable interface.
12. Add train-only scaler and model persistence.
13. Implement HMM and GMM wrappers.
14. Add causal filtered inference.
15. Add state labelling and state matching across refits.
16. Build walk-forward regime evaluation.
17. Create regime API and visualisation.
18. Define article and publisher schemas.
19. Implement permitted RSS/news ingestion.
20. Add canonical URL and near-duplicate detection.
21. Add ticker/company entity resolution.
22. Wrap FinBERT inference behind a service interface.
23. Add calibrated uncertainty and sentiment aggregation.
24. Build news feed and ticker sentiment timeline.
25. Define common research evidence schema.
26. Implement rule-based evidence fusion and disagreement states.
27. Add portfolio/holding import and risk calculations.
28. Build baseline strategy and cost-aware backtest.
29. Add read-only assistant tools and source citations.
30. Add end-to-end tests, model cards and reproducibility reports.

---

## 20. Demo scenario for the first complete release

Use a clearly defined historical as-of date and a fixed data snapshot. The demo should not depend on a live market quote being available.

1. Open NIFTY 50 overview.
2. Inspect the selected historical period, source and data-quality status.
3. Open the regime page and inspect filtered probabilities and transition matrix.
4. Select a constituent such as RELIANCE or INFY.
5. Open the news feed and inspect the articles mapped to that instrument.
6. Compare sentiment distribution with price trend and regime context.
7. Load a sample portfolio CSV and inspect sector concentration and drawdown.
8. Run a simple moving-average or momentum baseline with realistic costs.
9. Compare it with buy-and-hold over walk-forward folds.
10. Ask the research assistant to summarise the evidence and cite the exact article and backtest records.
11. Export a research memo containing assumptions, sources, versions and limitations.

The demo should show at least one mixed or inconclusive result. A terminal that only displays confident positive signals is not demonstrating good research practice.

---

## 21. Key risks and mitigations

| Risk | Why it matters | Mitigation |
|---|---|---|
| Look-ahead leakage | Inflates historical performance | Causal features, timestamp tests, walk-forward splits |
| Survivorship bias | Current index members omit historical failures | Point-in-time universe or explicit limitation |
| Corporate-action errors | Distorts returns and signals | Raw/adjusted separation and event tests |
| Free-data limitations | Missing, delayed or revised data | Source labels, validation and licensed provider path |
| News duplication | Overweights repeated stories | Canonical URL and similarity deduplication |
| Entity mapping errors | Attributes news to wrong company | Relevance confidence and correction workflow |
| Sentiment misinterpretation | Polarity is not return direction | Separate sentiment from expected-return models |
| Regime instability | State identities can permute | State matching, bootstrap and stability metrics |
| Backtest overfitting | Parameter search selects noise | Holdout, walk-forward, multiple-testing awareness |
| Unrealistic execution | Gross returns overstate results | Costs, slippage, fill timing and liquidity limits |
| LLM hallucination | False market claims | Read-only tools, structured outputs and citations |
| Model drift | Historical performance degrades | Monitoring, frozen baselines and rollback |
| Regulatory exposure | Live execution changes product obligations | Keep execution disabled; review current rules before expansion |

---

## 22. Definition of done

The Quantitative Finance Research Terminal MVP is complete when:

- [ ] Instrument master and daily market data are normalised and traceable.
- [ ] Data source, freshness and quality are visible.
- [ ] Regime engine supports HMM and GMM comparison.
- [ ] Regime inference is causal for historical as-of outputs.
- [ ] Model and feature versions are stored.
- [ ] News ingestion respects source permissions and stores provenance.
- [ ] Sentiment inference includes uncertainty and ticker relevance.
- [ ] Evidence fusion preserves independent component outputs.
- [ ] Portfolio risk calculations pass numerical tests.
- [ ] Backtests include costs, slippage and realistic signal/fill timing.
- [ ] Walk-forward and holdout evaluation are available.
- [ ] Experiment runs are reproducible.
- [ ] AI assistant is read-only and cites terminal records.
- [ ] No live order execution path is enabled.
- [ ] Deployment, backups, logging and security review are complete.
- [ ] Documentation includes data, model and backtest limitations.

---

## 23. Recommended implementation decisions

1. **Start with the three core repositories, not every related project.** Market Regime Detection System, Financial Sentiment Radar and AI Investment Advisor Agent provide the product-specific starting point.
2. **Treat NIFTY50 AI as a source of selected patterns, not as the terminal architecture.** It overlaps the core projects and its README's reported backtest metrics are not evidence of a robust strategy.
3. **Build a shared data foundation before connecting the models.** The same instrument IDs, timestamps, corporate-action policy and provenance must flow through every module.
4. **Use a modular monolith.** It is easier to test, deploy and reason about than premature microservices.
5. **Keep the AI advisor read-only.** Deterministic code owns calculations, risk checks and backtest execution.
6. **Make backtesting correctness a first-class feature.** No strategy result should be shown without its costs, split design, data snapshot and code/model versions.
7. **Defer Heston and options.** The Sensex Heston tool is a valuable later extension but introduces a separate data and validation problem.
8. **Do not make live trading part of the MVP.** Research quality, data quality and reproducibility come first.

---

## 24. References and technical reading

### Existing project repositories
- Market Regime Detection System: https://github.com/shamiquekhan/Market-Regime-Detection-System
- Financial Sentiment Radar: https://github.com/shamiquekhan/Financial-Sentiment-Radar
- AI Investment Advisor Agent: https://github.com/shamiquekhan/ai-investment-advisor-agent
- NIFTY50 AI: https://github.com/shamiquekhan/nifty50-ai
- Sensex Heston ML Calibration Tool: https://github.com/shamiquekhan/Sensex-Heston-ML-Calibration-Tool

### Quant research libraries and reference projects
- OpenBB: https://github.com/OpenBB-finance/OpenBB
- Microsoft Qlib: https://github.com/microsoft/qlib
- vectorbt: https://github.com/polakowo/vectorbt
- backtesting.py: https://github.com/kernc/backtesting.py
- QuantStats: https://github.com/ranaroussi/quantstats
- Riskfolio-Lib: https://github.com/dcajasn/Riskfolio-Lib
- PyPortfolioOpt: https://github.com/robertmartin8/PyPortfolioOpt
- skfolio: https://github.com/skfolio/skfolio
- QuantLib: https://github.com/lballabio/QuantLib
- ProsusAI FinBERT model card: https://huggingface.co/ProsusAI/finbert

### Research methodology and model references
- FinBERT model card and training-data notes: https://huggingface.co/ProsusAI/finbert
- Araci, D. (2019), *FinBERT: Financial Sentiment Analysis with Pre-trained Language Models*: https://arxiv.org/abs/1908.10063
- Financial PhraseBank paper: https://doi.org/10.1111/j.1467-9671.2012.01307.x
- VectorBT walk-forward and purged time-series validation overview: https://vectorbt.pro/features/optimization/time-series-cross-validation/
- VectorBT fees and slippage overview: https://vectorbt.pro/features/backtesting/fees-slippage-and-leverage/

### India regulatory reference
- SEBI circular, *Safer participation of retail investors in Algorithmic trading*, 4 February 2025: https://www.sebi.gov.in/legal/circulars/feb-2025/safer-participation-of-retail-investors-in-algorithmic-trading_91614.html
- SEBI timeline extension circular, 30 September 2025: https://www.sebi.gov.in/legal/circulars/sep-2025/extension-of-timeline-for-implementation-of-sebi-circular-dated-february-04-2025-on-safer-participation-of-retail-investors-in-algorithmic-trading-_96979.html

**Important:** Confirm current documentation, API terms, model/dataset licences and regulatory requirements before implementation. This blueprint is an engineering plan, not a claim that any referenced repository or model is production-ready.
