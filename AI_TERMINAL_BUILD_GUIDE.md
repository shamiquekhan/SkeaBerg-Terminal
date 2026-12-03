# AI-Native Financial Terminal: Build Guide
Working name: TBD (called QRT in GUIDE_2). Primary market: Indian equities first, global later.
Extends: GUIDE_2 (Quantitative Finance Research Terminal blueprint). This guide does not replace it, it adds the AI layer, the agent runtime and the build order.

## 0. Read this first: what REA is and what it is not

REA (github.com/morluto/rea, npm package `rea-agents`) is an MCP server plus CLI that lets a coding agent inspect software: native binaries, JavaScript/Electron apps, .NET assemblies, Android apps, websites and recorded network activity. It returns evidence (modules, imports, pseudocode, references) so an agent can explain how a feature works and then implement a version of it.

It is not a terminal framework, not a UI base and not a source of financial code. Nothing in it can be forked into a Bloomberg alternative. Its job in this project is investigative tooling for your coding agent.

Two hard boundaries:

1. Bloomberg Terminal is proprietary, licensed software and its terms prohibit reverse engineering. REA's own DISCLAIMER and README limit use to software you own or are authorized to examine. Do not point REA at Bloomberg binaries, its API clients or its network traffic. That is both a legal exposure for you (you are building a product and have a resume and a name to protect) and a poor technical path: you would end up copying a 40-year-old UX instead of building the AI-native one.
2. Do not copy Bloomberg trade dress: the black and amber styling, its function codes verbatim, logos, screenshots. Design your own command grammar.

What you can legitimately do, and what this guide builds on:

- Study public product documentation, public demos and published UX conventions of terminals to define your feature checklist.
- Read and extend genuinely open-source terminals directly (OpenBB's Open Data Platform is on GitHub, AGPL-3.0 for the core repo as of the sources I checked; OpenBB has also announced a move to a more permissive license for its wider suite, so re-read the LICENSE file at the commit you pin).
- Use REA on targets you are authorized to examine: your own deployed apps (Streamlit and Next.js bundles), open-source Electron apps, and apps whose license permits analysis for interoperability. Typical use here is "how does this open-source charting app handle X", answered with evidence, not decompiling a competitor.

## 1. Product vision

A research terminal where the AI is the interface, not a sidebar. Bloomberg's moat is data licensing, chat network and 40 years of function depth. You will not beat that on data. You can beat it on:

- Natural-language and command-bar access to every panel.
- Evidence-backed AI answers: every claim links to a record in the terminal (a price bar, an article, a backtest run).
- Agentic research workflows: "investigate this stock" runs a repeatable multi-step plan and produces a memo.
- Transparent models: regime, sentiment and signals shown with uncertainty and validation status, not a black-box score.
- Open, local-first, scriptable: everything exposed as API and MCP so other agents can use the terminal.
- Emerging-market depth: Indian equities, NSE/BSE specifics, which large terminals serve generically.

Principles inherited from GUIDE_2, unchanged:

- Deterministic code owns numbers. The LLM explains and orchestrates, it never invents prices, news or metrics.
- Research only in the first releases. No live order placement.
- Every result carries data source, as-of time, model version and limitations.

## 2. Your existing assets mapped to terminal modules

| Your project | Terminal module | Role | First action |
|---|---|---|---|
| Market-Regime-Detection-System | Regime engine | HMM/GMM regimes, transition matrix, regime-conditioned stats | Audit for look-ahead, wrap behind a `RegimeService` contract |
| Financial-Sentiment-Radar | Sentiment engine | FinBERT inference with uncertain class, batch scoring | Keep model code, replace UI scraping with an ingestion pipeline |
| ai-investment-advisor-agent | Advisor workflow | Provider fallbacks, scoring ideas | Rebuild scoring as evidence aggregation, drop the opaque composite score |
| nifty50-ai | Reference implementation | Universe handling, FinBERT-India, dashboards, alerts | Mine adapters and tests only, do not merge wholesale |
| Sensex-Heston-ML-Calibration-Tool | Derivatives workspace (Phase 8) | Heston calibration | Defer until equities are stable |
| ShopAgent.ai agent patterns | Agent runtime | Tool-calling, benchmarking harness | Reuse your Claude Sonnet benchmark approach to evaluate terminal agents |
| Quant ML | Optional | Trading infrastructure ideas | Only reference publicly releasable parts |

Resume note: keep this project described by what you shipped, not as a Bloomberg clone. "Built an AI-native equity research terminal with regime detection, FinBERT news analytics and agentic research memos over NSE/BSE data" is accurate and defensible.

## 3. Where REA fits in the build

REA is a development-time tool and an architectural reference, in three places.

1. Feature study on authorized targets (Phase 0). Install with `npx rea-agents setup` from a directory outside your project, restart your agent, then ask it to analyze an open-source app you may examine. For an extracted Electron app or ASAR:
   `npx -y rea-agents@latest analyze-javascript-application /absolute/path/to/app --json`
   Output lists modules, imports and Electron boundaries with evidence. Use it to learn, for example, how a multi-window desktop shell persists layout.
2. Auditing your own modules (Phase 1). Point it at your deployed Streamlit or Next.js bundles to confirm what actually ships (leaked keys, dead code, unexpected network calls) before you reuse them.
3. Design pattern to copy. REA exposes everything through MCP so any agent can drive it and returns evidence plus stated limitations. Do the same for your terminal: an MCP server whose tools return data with provenance. This is the single most useful idea to borrow.

## 4. Target architecture

Keep GUIDE_2's modular monolith. Add three things: a command layer, an agent runtime and an MCP surface.

```text
UI (Next.js + TypeScript): command bar | panel grid | charts | AI chat | memo editor
        |
API (FastAPI + Pydantic) ---- MCP server (same tools, same contracts)
        |
Agent runtime: planner | tool router | citation checker | guardrails
        |
Engines: market-data | regime | sentiment | features | portfolio-risk | backtest
        |
Data: PostgreSQL | Parquet + DuckDB | Redis | object storage | model registry
        |
Workers: ingest | validate | score news | build features | retrain | report
```

Rules:

- One service interface per engine, defined by Pydantic models. The UI, agent and MCP server all call the same interface.
- Agent tools are read-only. Any tool that writes (save workspace, create experiment) goes through an explicit user confirmation path.
- Every tool response includes `source`, `as_of`, `model_version`, `limitations`.

## 5. AI feature catalog

Tier 1 (MVP, build first)
- Command bar with natural-language fallback: `RELIANCE chart 1y`, `regime NIFTY`, `news INFY sentiment`, or free text.
- Grounded Q&A over terminal data with clickable citations to bars, articles and runs.
- News feed with FinBERT sentiment, uncertainty, dedup and ticker mapping.
- Regime panel: filtered probabilities, transition matrix, regime-conditioned return and vol.
- One-click research memo: assumptions, evidence, limitations, exportable.

Tier 2
- Earnings and filing summarizer (BSE/NSE announcements) with section-level citations.
- Evidence fusion panel: technical, sentiment, regime and fundamentals shown side by side with disagreement states.
- Portfolio copilot: concentration, drawdown, VaR/CVaR, stress scenarios explained in plain language.
- Backtest copilot: natural-language to strategy spec, strict cost-aware walk-forward run, honest verdict including "inconclusive".
- Anomaly and event detection: volume shocks, volatility regime breaks, news bursts.

Tier 3
- Multi-agent research (analyst, skeptic, risk reviewer) producing a debate-style memo. The skeptic agent must try to falsify the thesis using the same tools.
- Semantic search over saved research and filings (embeddings in pgvector).
- Alerts defined in natural language, compiled to deterministic rules.
- Derivatives workspace using the Heston tool.
- Paper trading with broker sandbox, only after a compliance review.

Explicitly avoid: "AI says BUY" scores, predicted price targets without calibration, anything that reads as personalized investment advice (see SEBI rules referenced in GUIDE_2).

## 6. Step-by-step build plan

Each phase ends with a demoable result and a test gate. Do not start the next phase before the gate passes.

### Phase 0: Setup and recon (2 to 3 days)
1. Create the monorepo from GUIDE_2 section 4.3 (`apps/web`, `backend/`, `models/`, `docs/adr/`).
2. Pin your three core repos as git submodules or vendor them under `third_party/` at exact commit SHAs. Record SHA, license and dependency versions in `docs/adr/0001-reused-code.md`.
3. Install REA for your coding agent: `npx rea-agents setup`. Run one study on an authorized open-source target and save findings to `docs/research/feature-study-01.md`.
4. Read OpenBB ODP's structure (provider, extension and router pattern). Decide in an ADR: depend on it, borrow the pattern, or ignore it. Default: borrow the pattern, do not depend on it.
5. Gate: ADRs written, repo builds, CI runs an empty test suite.

### Phase 1: Data foundation (1 to 2 weeks)
1. Instrument master: NIFTY 50 constituents, indices, stable internal IDs, symbol mapping table.
2. Provider adapters behind one interface: Yahoo (yfinance) for development, plus one licensed or official path you can upgrade to. Respect each provider's terms and label data freshness in the UI.
3. Store daily OHLCV as Parquet, metadata in PostgreSQL, query with DuckDB.
4. Validators: missing days, split/dividend jumps, timezone (IST), duplicate bars.
5. Corporate actions: keep raw and adjusted series separate.
6. Gate: property tests (hypothesis) on adjustments and timestamp handling pass.

### Phase 2: Regime engine (1 week)
1. Wrap your Market-Regime-Detection-System behind `RegimeService`.
2. Fix causality: use filtered (forward) posteriors for as-of outputs, fit scalers on training windows only, rolling or expanding refits.
3. Match states across refits by mean/vol characteristics, not by state index.
4. Output contract: `as_of, ticker, model_version, state_id, state_label, posterior_probabilities, transition_matrix_ref, feature_snapshot, validation`.
5. Add walk-forward evaluation and a stability report.
6. Gate: a test that proves no future data affects the output at time t.

### Phase 3: News and sentiment (1 to 2 weeks)
1. Ingestion from RSS and permitted APIs only. Store URL, publisher, published and fetched timestamps, text hash, extraction status.
2. Dedup: canonical URL plus similarity (MinHash or embedding cosine).
3. Entity linking: map mentions to instrument IDs with a confidence score and a correction table.
4. Inference: your FinBERT wrapper with a confidence threshold and an explicit `uncertain` class. Log model and tokenizer revisions.
5. Aggregation: per ticker per day with counts and dispersion, not just a mean.
6. Gate: evaluation on a time-separated labeled sample of Indian financial news (even 300 hand-labeled items), with a calibration plot.

### Phase 4: Terminal UI shell (1 to 2 weeks, can overlap Phase 2 and 3)
1. Next.js + TypeScript, a docking panel grid, workspace save and restore.
2. Charts with TradingView Lightweight Charts for price, Plotly for statistics.
3. Command bar: parser for your own grammar first (`<TICKER> <panel> [args]`), natural-language fallback later.
4. Data-quality badge on every panel (source, as-of, freshness).
5. Gate: Playwright test opens a ticker, regime panel and news panel from the command bar.

### Phase 5: Agent runtime and MCP surface (1 to 2 weeks)
1. Define tools, each with a Pydantic input and output schema:
   `get_prices`, `get_regime`, `get_news`, `get_sentiment_summary`, `get_portfolio_risk`, `run_backtest` (async), `get_run`, `search_research`.
2. Build the agent loop with the Anthropic API (tool use). Model choice is a config value, not hardcoded.
3. Citation enforcer: the final answer is rejected and regenerated if it contains a number or claim that does not map to a tool result ID.
4. Expose the same tools as an MCP server so Claude Desktop or Claude Code can drive your terminal.
5. Evaluate with a fixed question set. Reuse the benchmark harness idea from your ShopAgent work: score groundedness, tool-call correctness and refusal behavior.
6. Gate: agent passes a 50-question eval at a groundedness threshold you set in advance (for example 95 percent of numeric claims traceable).

### Phase 6: Portfolio and backtesting (2 weeks)
1. CSV holdings import, sector mapping, benchmark comparison.
2. Risk: covariance with shrinkage, beta, risk contributions, historical and parametric VaR/CVaR, stress scenarios.
3. Backtest engine behind a thin adapter: pick one underlying engine after a spike (backtesting.py for simplicity, vectorbt for sweeps).
4. Mandatory: signal at close t, fill at open t+1, transaction costs, slippage, walk-forward and holdout, baseline comparison.
5. Gate: results always show costs, split design, data snapshot and code version, and a known-bad strategy test (random signals) yields no edge.

### Phase 7: Research memo and evidence fusion (1 week)
1. Evidence schema shared by technical, sentiment, regime and fundamentals modules.
2. Rule-based fusion with explicit disagreement states.
3. Memo generator: template filled from tool results, LLM only writes the narrative around cited facts.
4. Export to Markdown and PDF with sources, versions and limitations.
5. Gate: demo scenario from GUIDE_2 section 20 runs end to end on a frozen snapshot, including at least one inconclusive result.

### Phase 8: Extensions
Derivatives workspace (Heston), filings summarizer, semantic search, multi-agent review, paper trading. Each needs its own ADR, data contract and validation plan.

## 7. Data and licensing checklist (India)

- Free sources (Yahoo, public RSS) are fine for development and research demos, not for redistribution or anything presented as exchange-grade.
- NSE and BSE real-time and tick data are licensed. Plan a licensed vendor path before any public launch.
- Do not scrape sites whose terms or robots rules prohibit it.
- Check model and dataset licenses: ProsusAI FinBERT, Financial PhraseBank, any news dataset.
- If you embed or modify AGPL code (OpenBB ODP) and offer the result over a network, AGPL source-offer obligations apply. Decide this in an ADR before you write integration code.
- Keep the terminal research-only. Review current SEBI circulars on algorithmic trading before adding any execution path.

## 8. Agent design rules (copy into your system prompt and tests)

1. Never state a price, return, ratio or date that is not returned by a tool in the same turn.
2. Every factual sentence ends with a citation ID that resolves to a stored record.
3. If data is stale, missing or low-confidence, say so first.
4. Present sentiment and regime as evidence, never as a forecast.
5. No personalized buy or sell instructions.
6. Tools are read-only by default. Writes require user confirmation.
7. Log every tool call and result for replay.

## 9. Prompts to give your coding agent (Claude Code), phase by phase

Use these with REA and your repo open. Replace bracketed parts.

- Phase 1: "Read docs/adr and GUIDE_2 section 5 on data contracts. Implement the instrument master and Yahoo adapter behind a `MarketDataProvider` interface with tests for IST timestamps, split adjustment and missing-day detection. Do not add any provider other than the interface plus Yahoo."
- Phase 2: "Audit third_party/regime for look-ahead leakage. List each place a fit or transform uses future data, then refactor to filtered posteriors with expanding-window refits. Write a test that perturbs data after time t and asserts the output at t is unchanged."
- Phase 3: "Implement the news pipeline: ingest RSS, store provenance fields, deduplicate, link entities with confidence, run FinBERT with an uncertain class. Provide a notebook that reports calibration on data/labeled_news.csv."
- Phase 5: "Create the agent loop with these tools [list]. Add a citation checker that rejects any numeric claim not present in tool results. Write a 50-question eval and a runner that outputs a groundedness report."
- Feature study with REA: "Using REA, analyze [authorized open-source app path] and explain how it implements [feature]. Show the evidence and the limits of what you could infer. Do not analyze anything I do not have the right to examine."

## 10. Risks specific to this plan

| Risk | Mitigation |
|---|---|
| Scope explosion ("much bigger than Bloomberg") | Ship the Phase 7 demo first. Bloomberg has thousands of engineers, you win on a narrow, excellent slice |
| Legal exposure from reverse engineering a proprietary terminal | Do not analyze Bloomberg software or traffic. Use public docs and authorized targets only |
| LLM hallucination in financial answers | Read-only tools, citation enforcer, eval suite as a CI gate |
| Look-ahead leakage inflating results | Causality tests as release blockers |
| AGPL contamination | ADR before integrating OpenBB code, default to borrowing patterns |
| Data licensing blocks launch | Treat free data as demo-only, plan a licensed vendor |
| Regulatory | Research-only, no execution, no personalized advice |

## 11. Definition of done for v1

- Phases 0 to 7 gates passed.
- README states data sources, model versions, validation results and limitations.
- A 3-minute demo video of the GUIDE_2 scenario plus one natural-language research session ending in an exported memo.
- Agent eval report committed to the repo.
- No live execution path in the codebase.
