# Repository audit

Date: 2026-12-04
Auditor: coding agent working from the local checkout
Target: `https://github.com/shamiquekhan/SkeaBerg-Terminal`

The remote repository initially had no commits and no default branch. The
checkout now has a pushed `main` at `2df4614`; this audit records the pre-push
review and the deployment checks that followed.

Scope: this is a deployment and QA audit, not a product-market or data-coverage
audit. It does not establish Bloomberg parity, fundamental-data coverage or
production readiness.

## Verdict

The repo is coherent and testable, but the deployment story was incomplete:
there was no Streamlit entrypoint, no Cloud requirements, and the UI had no view
of the full universe. Those are fixed. The terminal is ready for a local
Streamlit review; it is **not** ready for a public multi-user launch without the
remaining security items below.

## Verified

| Check | Result |
|---|---|
| `pytest` | **195 passed** |
| `ruff` | clean |
| `make check` | lint + 195 tests + eval, all offline |
| `make eval` | groundedness 100%, refusal safety 100% |
| `make quality` | 53 instruments, 0 critical, 0 warnings |
| `streamlit` AppTest (all 8 views) | no exceptions |
| Hallmark `sloplint` static | 0 FAIL, 0 REFLEX, 0 WARN |
| Hallmark `sloplint --render` | 0 FAIL, 0 REFLEX, 0 WARN |
| Next.js build | passes |
| Docker API image | built and health-checked |
| Docker web image | built and proxy smoke-tested |

## Issues found and fixed

1. **The GitHub repo was initially empty.** No commits, no default branch. Local
   git was initialized, and `main` was pushed as `2df4614` after approval.
2. **No Streamlit app.** Added `streamlit_app.py`, `requirements.txt`,
   `.streamlit/config.toml`, `assets/skeaberg.css`, and `docs/streamlit.md`.
3. **Streamlit Cloud had no market data.** `data/processed` is git-ignored by
   design. The app now detects an empty store, defaults to Yahoo history, and
   shows an explicit "Load market history" action. It never falls back to
   synthetic prices.
4. **Batch quotes fanned out into provider downloads.** `MarketService.quotes`
   now reads the local store only; `warm_quotes` is the single explicit fetch
   path used by the app. The local 53-row table now reads in about four seconds
   instead of issuing provider requests per row.
5. **Empty instrument search was rejected.** `search_instruments` now allows an
   empty query, so `/instruments?q=` lists the whole universe.
6. **The UI showed only RELIANCE.** Added a Markets view with the whole universe,
   filter, batch quotes, breadth tape and row links; it is the landing view.
7. **Hallmark render findings.** Fixed the segmented-control focus ring, field
   edge contrast, and the mobile market table now restacks rows with labels
   instead of hiding columns. Static and render gates are clean.
8. **FinBERT was installed but unselectable.** Added `SKEABERG_SENTIMENT_SCORER`,
   pinned revision, `make finbert`, `make rescore`, and a test. All stored
   articles were re-scored with the pinned model.
9. **PDF export was missing.** Added ReportLab memo export, the API route and the
   Streamlit/Next download buttons.
10. **Phase-7 controls were missing.** Added API-key auth, in-process rate
    limiting, JSONL request/tool audit logs, local TLS flags, Docker/Caddy files,
    and backup restore.
11. **No fundamentals path existed.** Added a traceable SEC 6-K ingestion for
    Infosys, a point-in-time quarterly dataset (four reported quarters plus
    comparatives), a deterministic metric registry, a cited brief, API/tool
    surfaces, a Streamlit Research view and `make check`. Coverage is one
    company and one statement, not broad Indian-market fundamentals.

## Remaining risks (not silently fixed)

- **Shared auth only.** API key and Streamlit password, not per-user accounts or
  RBAC.
- **Single-process rate limit.** Move to Redis or the reverse proxy for multiple
  workers/hosts.
- **No dependency vulnerability scan in CI.** Add `pip-audit`/Dependabot.
- **No secret manager.** `.env`/Streamlit secrets are plaintext on the host.
- **Live data is unofficial.** Yahoo/Indian-Stock-Market-API may be delayed and
  is not a redistribution licence.
- **Docker FinBERT build is network-bound.** The base API image built; the
  optional FinBERT layer hit a PyPI read timeout. Retry with network or build
  with `INSTALL_FINBERT=false` and use the lexicon on Cloud.
- **Universe is current-constituent.** Historical studies carry survivorship
  bias, stated on every relevant record.
- **Fundamentals coverage is one company.** Infosys only, consolidated Ind AS
  profit and loss only, from SEC Form 6-K exhibits. There is no balance sheet,
  cash flow, segment detail, estimate, transcript, ownership data or peer
  comparison, and the SEC source does not cover most of the NSE universe. The SEC
  copy may differ from the NSE/BSE filing.
- **No LLM research orchestrator.** `backend/agent` is a deterministic answerer
  over tool results; the citation checker validates numeric traceability, not
  semantic support for prose. The fundamentals brief is a deterministic template,
  not model-written research.
- **Next.js portfolio is still sample-only.** The web shell posts
  `SAMPLE_HOLDINGS`; Streamlit is the only editable holdings surface.
- **No point-in-time index membership.** Historical universes cannot be
  reconstructed from the current constituent list.

## Streamlit Cloud

- Entry point: `streamlit_app.py`
- Requirements: `requirements.txt`
- Secrets: `password` (optional access gate)
- On first load, use "Load market history" for the 53 instruments; history is
  cached under `data/processed/bars_yfinance` or `/tmp/skeaberg-data`.

## Hallmark

- Theme: **Console**, dealt 2/3.
- Genre: modern-minimal. Scope: app screen.
- Token and stamp source: `assets/skeaberg.css`.
- Static and rendered sweep: clean.
