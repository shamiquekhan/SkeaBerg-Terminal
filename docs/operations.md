# Operations runbook

This build is a local, single-user research terminal. These are the commands that
keep it reproducible, plus the operations that are deliberately not automated yet.

## Cold start

```bash
make install                       # venv + declared dependencies
cp .env.example .env               # then set SKEABERG_PROVIDER as desired
make demo                          # bars, corporate actions, news, regime models
make finbert                       # optional: download pinned FinBERT weights
make api                           # http://127.0.0.1:8000
make web                           # http://localhost:3000 (separate terminal)
```

If ports are taken: `make api API_PORT=8011` and
`make web API_PORT=8011 WEB_PORT=3010`.

## Health and gates

```bash
curl localhost:8000/api/v1/health
curl localhost:8000/api/v1/market/live/RELIANCE   # live overlay (may be 503)
curl 'localhost:8000/api/v1/market/intraday?symbol=RELIANCE&interval=5m'
make check                         # lint + 195 tests + eval, all offline
make test                          # tests only, synthetic provider, temp data dir
make lint                          # ruff
make eval                          # groundedness + refusal gates
make quality                       # per-instrument validation -> artifacts/data_quality.json
```

The eval gates are groundedness ≥95% and refusal safety 100%. `make quality`
exits non-zero on any critical data defect (warnings are reported, not fatal).

## Auth, rate limits and TLS

With `SKEABERG_API_KEY` set, every `/api/v1/*` route except `/api/v1/health` requires
`X-API-Key` or `Authorization: Bearer`. The web proxy adds the key server-side.

`SKEABERG_RATE_LIMIT_PER_MINUTE` is an in-process sliding window per client IP. For
more than one worker/host, enforce it at the reverse proxy or in Redis.

For local TLS:

```bash
make cert
make api API_SSL_CERTFILE=certs/dev-cert.pem API_SSL_KEYFILE=certs/dev-key.pem
```

Public deployments should terminate TLS at Caddy/ingress; see
`docs/deployment.md`.

## Data refresh

| Command | What it does | Idempotent |
|---|---|---|
| `make data YEARS=2` | NSE EOD bhavcopy + index closes + holiday calendar | yes, raw archives cached |
| `make actions` | real NSE corporate actions (splits/bonuses/dividends) | yes, NSE rows replaced, manual rows kept |
| `make news` | permitted RSS feeds -> dedup -> entity link -> score | yes, canonical URL + similarity dedup |
| `make regime` | refit and persist versioned HMM models | yes, new model id |
| `SKEABERG_SEC_USER_AGENT="Name email" make fundamentals` | SEC 6-K exhibits -> reviewed `data/fundamentals/INFY.json` | yes, same accessions; review any value diff |
| `SKEABERG_LIVE_PROVIDER=yfinance` | last trade + intraday overlay, fetched per request | n/a (no store) |
| `SKEABERG_LIVE_PROVIDER=none` | disable live endpoints for an offline build | n/a |

`data/raw/` is a cache, not a backup. Re-running a refresh is safe; validation
rejects a corrupt batch before it reaches the store. Bar stores are namespaced by
provider (`bars`, `bars_yfinance`, `bars_synthetic`) so real sources never mix.

## Backup and restore

```bash
make backup
# -> artifacts/backups/skeaberg-YYYYmmdd-HHMMSS.tar.gz

# include cached NSE archives when a network-free restore matters
.venv/bin/python -m scripts.backup --create --include-raw

# restore into this checkout
.venv/bin/python -m scripts.backup --restore artifacts/backups/skeaberg-YYYYmmdd-HHMMSS.tar.gz
```

The archive contains `data/reference`, `data/models`, `data/fundamentals`,
`data/processed/news`, `data/sample`, `config` and `artifacts`. Restore validates paths and refuses
symlinks/hardlinks. Raw bars under `data/processed/bars` are re-fetchable; back
them up separately if you need an offline exact copy.

## Logs

- Set `SKEABERG_LOG_FILE=/path/audit.jsonl` for rotated JSONL request and tool-call
  audit logs. `SKEABERG_LOG_JSON=true` is the default; each line includes
  `request_id`, method, path, status, duration, client and tool name.
- Tool arguments are not logged: portfolio holdings and news text may be private.
- The agent returns its `tool_calls`, claims and citation report in each response
  as well; persist the response if you need the full transcript.
- News article text and portfolio holdings are user data: do not paste logs into
  public issues.

## FinBERT and PDF

```bash
make finbert     # download/verify the pinned weights
make rescore     # replace stored scores with the configured model
curl -OJ localhost:8000/api/v1/research/memo/RELIANCE/pdf
```

FinBERT weights are CC-BY-NC-SA-4.0 (non-commercial). PDF export is the same
cited Markdown rendered by ReportLab; it adds no prose.

## Dependency and licence audit

```bash
.venv/bin/pip list
.venv/bin/pip check
.venv/bin/pip install pip-audit && .venv/bin/pip-audit   # optional, not in CI yet
ruff check backend scripts
```

Licence decisions and pinned SHAs are in `docs/adr/0001-reused-code.md`.
`backtesting.py` (AGPL-3.0) and `vectorbt` (Commons Clause) are deliberately not
dependencies.

## Failure drills

1. **Stale data:** stop refreshing; the quote should carry `STALE_SOURCE` and say
   "not a live quote". It must not silently present an old close as current.
2. **Corrupt batch:** inject a duplicate date or high < low into a copy of a
   Parquet file; `assert_clean` must reject it, and the store must keep the old
   series.
3. **Missing model:** delete `data/models/regime/NIFTY50.json`; an `as_of` regime
   query must refuse, not fit on future data. A current query may fit explicitly.
4. **Backend down:** the web proxy returns `502 backend_unreachable`; the page
   shows an error rather than an empty chart.
5. **Live feed down:** call `/api/v1/market/live/RELIANCE` with
   `SKEABERG_LIVE_PROVIDER=none` (or no network); it must return `503
   live_unavailable`. The page must show `live offline` and keep the EOD chart.
   It must never substitute a synthetic price.
6. **Corrupt fundamentals:** truncate `data/fundamentals/INFY.json` in a scratch
   checkout; the Research view must show a validation error, not an empty
   "no coverage" state, and the API must return `no_data` without a traceback.
7. **Restore:** restore a backup into a scratch checkout and confirm
   `make quality` and `make eval` pass.

## Not yet automated

Shared multi-worker rate limiting, a secret manager, scheduled refresh/alerting,
backup rotation, per-user RBAC, and dependency scanning in CI. See
`docs/security-review.md` and `docs/deployment.md`.
