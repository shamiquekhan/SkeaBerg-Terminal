# Security and operations review

**Status:** local research build. Not hardened for public multi-user deployment.
This is a review of what exists, not a claim of production readiness.

## Threat model

| Asset | Threat | Current control |
|---|---|---|
| NSE/free-source data | redistribution | labelled as research/personal use; no public resale path; licences in README |
| SEC 6-K fundamentals | company-authored exhibit reuse | INFY only, research/personal use; source record carries rights review note; no public-redisplay claim |
| `.env` / provider keys | secret leakage | `.env` is git-ignored; only `.env.example` is committed |
| Portfolio uploads | malformed/hostile CSV | strict parser: required columns, numeric quantity, positive quantity, known instrument |
| News article text | prompt injection | agent never executes article text; only structured fields are used |
| Agent output | hallucinated numbers | structured claims + citation checker; refusal for advice/forecasts |
| Bar store | corrupt batch | validation rejects critical defects before write; warnings travel with data |
| Backtest claims | look-ahead | next-open fill, causal filter, leakage tests |
| Live market feed | bad/delayed data presented as current | explicit `timestamp`, `is_live`, `STALE_SOURCE`, source limitation |
| Broker/live trading | regulatory and financial risk | no order-placement code path exists by construction |

## What is implemented

- Optional API-key auth (`SKEABERG_API_KEY`) for every `/api/v1` route except health.
- In-process per-client sliding-window rate limiting with `429`/`Retry-After`.
- JSONL structured request/tool audit logs with request ids; no secrets or
  portfolio contents are logged.
- TLS can be terminated by Caddy (example) or uvicorn with a local certificate.
- Dockerfiles and `docker-compose.yml`; backups via `scripts/backup.py`.
- Read-only tools. `READ_ONLY_TOOLS` is the whole catalog; there is no write tool.
- No arbitrary SQL, shell, Python evaluation or unrestricted network fetch exposed
  to the agent or MCP client.
- CORS restricted to the local web origins (`localhost:3000`,
  `127.0.0.1:3000`).
- Structured error mapping: tool failures become `{code, message}`, never
  tracebacks.
- Deterministic evidence ids and a citation checker that rejects uncited claims
  and untraceable numbers.
- Fundamentals symbols are validated against a path-safe pattern before a dataset
  filename is built; a path-like symbol is an explicit unavailable error.
- News dedup by canonical URL and title similarity; publisher, URL, published and
  fetched timestamps retained.
- Live overlay is labelled unofficial, carries a source timestamp and an explicit
  `is_live`/`STALE_SOURCE` state, and has no synthetic fallback. It is read-only.
- Dependency choices recorded in `docs/adr/0001-reused-code.md`; `backtesting.py`
  (AGPL) and `vectorbt` (Commons Clause) are not used.
- Tests pin the synthetic provider and a temporary data directory, so CI never
  hits the network or mixes synthetic bars into the real store.

## Gaps before any public multi-user deployment

- [ ] Auth is one shared API key, not per-user accounts/RBAC.
- [ ] Rate limiting is per-process and in-memory; use Redis or the reverse proxy
      when running more than one worker/host.
- [ ] No dependency vulnerability scan in CI (`pip-audit`/Dependabot).
- [ ] No secret manager; `.env` is plaintext on the host.
- [ ] No database/object-store backups or restore test (the store is local files;
      `scripts/backup.py` covers the local state).
- [ ] No upload size/type limits beyond the CSV parser.
- [ ] Live quotes depend on unofficial Yahoo/Indian-Stock-Market-API feeds with no
      SLA; no cache/rate-limit budget is enforced around them.
- [ ] No formal privacy review (news URLs and portfolio holdings are user data).
- [ ] No licensed-data path for public redisplay of NSE prices (guide §6.4).
- [ ] No reviewed terms for public display of company-authored SEC exhibit
      content; the source register treats it as research/personal use only.

## Operating notes

- Keep the API bound to `127.0.0.1` unless a reverse proxy with auth is in front.
- Treat `data/` as reproducible research data, not as a backup. Raw archives can
  be re-fetched; models are refittable.
- The agent is read-only; any future write tool must require explicit user
  confirmation and an audit record.
- No part of this repository may be used to place orders. The research-only
  posture is a product and legal position, not a temporary limitation.

## Review trigger

Re-run this review before exposing the API beyond localhost, before adding a
write tool, before adding broker connectivity, and before any public launch that
redisplays exchange data.
