# Deployment

This is a single-user research terminal by default. Everything below is optional
hardening; none of it adds an order-placement path.

## Environment

| Variable | Default | Meaning |
|---|---|---|
| `SKEABERG_PROVIDER` | `nse_bhavcopy` | EOD history: `nse_bhavcopy` or `yfinance`; `synthetic` only for tests |
| `SKEABERG_LIVE_PROVIDER` | `yfinance` | live overlay: `yfinance`, `indian_stock_api`, `none` |
| `SKEABERG_LIVE_API_URL` | — | base URL for the optional Indian-Stock-Market-API worker |
| `SKEABERG_SENTIMENT_SCORER` | `lexicon` | `lexicon` or `finbert` |
| `SKEABERG_API_KEY` | empty | when set, `/api/v1/*` except health requires `X-API-Key` or Bearer |
| `SKEABERG_RATE_LIMIT_PER_MINUTE` | `240` | in-process sliding window per client; `0` disables |
| `SKEABERG_LOG_FILE` | empty | JSONL audit log path, rotated at 10 MB; empty = stderr only |
| `SKEABERG_LOG_JSON` | `true` | one JSON object per log line |
| `SKEABERG_API_HOST` | `127.0.0.1` | bind address |
| `SKEABERG_API_PORT` | `8000` | bind port |

## FinBERT

```bash
pip install -e ".[finbert]"   # torch + transformers
make finbert                  # download and verify the pinned weights
SKEABERG_SENTIMENT_SCORER=finbert make rescore   # replace stored lexicon scores
```

The model revision is pinned in `SKEABERG_FINBERT_REVISION`; the weights are
**CC-BY-NC-SA-4.0** (non-commercial). Do not ship them in a commercial product
without checking the model card and terms.

## Local TLS

```bash
make cert
make api API_SSL_CERTFILE=certs/dev-cert.pem API_SSL_KEYFILE=certs/dev-key.pem
# https://127.0.0.1:8000
```

`certs/` is git-ignored. For a public host, terminate TLS with a reverse proxy
(for example Caddy) instead of shipping a self-signed certificate. See
`deploy/Caddyfile.example`.

## Docker Compose

```bash
cp .env.example .env
# edit SKEABERG_API_KEY, SKEABERG_SENTIMENT_SCORER, etc.
SKEABERG_BOOTSTRAP=true docker compose up --build
# web: http://localhost:3000
# api: http://localhost:8000
```

`SKEABERG_BOOTSTRAP=true` runs the NSE bhavcopy/corporate-action backfill on first
start; later starts can omit it and use the `./data` bind mount. `./logs` receives
the rotated JSONL audit log. The web container proxies `/api/backend/*` to the API
server-side, so `SKEABERG_API_KEY` is never exposed to the browser.

The API image builds FinBERT packages by default (`INSTALL_FINBERT=true`).
Weights are not downloaded during the image build; set `PRELOAD_FINBERT=true`
(or run `docker compose run --rm api python -m scripts.fetch_finbert`) and mount
the Hugging Face cache if the build host can reach the model hub. For a smaller
image, build with `INSTALL_FINBERT=false` and set
`SKEABERG_SENTIMENT_SCORER=lexicon`; FinBERT selected without the extra fails loudly
by design. Existing stored FinBERT scores are readable without the weights; the
weights are needed only to score new/rescored articles.

For a public deployment put Caddy in front of the `web` service. The example
Caddyfile also exposes `/api/v1/*` directly for MCP/agent clients; those clients
must send the API key.

## Auth

```bash
SKEABERG_API_KEY="$(openssl rand -hex 32)" make api
curl -H "X-API-Key: $SKEABERG_API_KEY" localhost:8000/api/v1/market/quote/RELIANCE
```

Health is intentionally public for orchestrators:
`GET /api/v1/health`. Everything else under `/api/v1` is protected when a key is
configured. The key is compared in constant time. For the web app, pass the same
key in the web server environment (`SKEABERG_API_KEY=...`); the Next.js route adds it
server-side.

## Rate limiting

The limiter is in-process and per client IP (`X-Forwarded-For` first hop, else the
socket address). It returns `429` with `Retry-After`. For multiple workers or
multiple hosts, move the limiter to Redis or the reverse proxy; the current
implementation is deliberately single-process.

## Audit logs

When `SKEABERG_LOG_FILE` is set, each line is JSON:

```json
{"ts":"2026-12-03T...","level":"INFO","logger":"skeaberg.api","message":"request","request_id":"...","method":"GET","path":"/api/v1/market/quote/RELIANCE","status":200,"duration_ms":12.4,"client":"127.0.0.1","user_agent":"curl/8"}
```

Tool calls are logged separately (`logger:"skeaberg.tools"`, `tool`, `status`,
`duration_ms`, optional `error`). Arguments are deliberately **not** logged:
portfolio holdings and news text may be private. Responses contain
`X-Request-ID` so a client can correlate a report with the audit line.

## Backups

```bash
make backup
.venv/bin/python -m scripts.backup --restore artifacts/backups/skeaberg-YYYYmmdd-HHMMSS.tar.gz
```

In Docker the state lives in the `./data` bind mount; back that up together with
the audit log directory if you need a legal/audit trail.

## Pre-launch checklist

- [ ] `SKEABERG_API_KEY` set (32+ random bytes) and rotated.
- [ ] TLS terminated by Caddy/ALB/ingress, not plain HTTP.
- [ ] Rate limiting enabled and shared if more than one worker/host.
- [ ] Audit log shipped off-host and retention defined.
- [ ] `make test`, `make lint`, `make eval`, `make quality` green.
- [ ] Live data remains labelled unofficial; no public NSE redistribution.
- [ ] No order-placement code path exists.
