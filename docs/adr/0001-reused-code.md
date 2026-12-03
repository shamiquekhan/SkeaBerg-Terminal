# ADR 0001 — Vendored third-party code

**Status:** accepted
**Date:** 2026-12-03
**Deciders:** project owner
**Related:** `SKEABERG_TERMINAL_BUILD_GUIDE.md` §1.6 (legal boundaries), §4.2 (stack)

## Context

Phase 0 requires every reused repository to be pinned at an exact commit with a
recorded licence and an explicit decision. All clones are `--depth 1
--single-branch` into `third_party/`, which keeps the working tree reproducible
without importing years of unrelated history.

The licence column below was read from **the files in each clone**, not from
GitHub's metadata or from the guides. Two of the guides' assumptions were wrong
(see Findings).

## Inventory

### Core product repositories

| Repo | Branch | Commit | Licence (verified) | Role | Decision |
|---|---|---|---|---|---|
| `market-regime-detection` | main | `cd5c72274b4bc0b0a34a574e164714b1accb8141` | MIT | Regime engine (HMM/GMM) | **Depend** — wrap behind `RegimeService`, fix causality first |
| `financial-sentiment-radar` | main | `fbf19f560407e41ad88a3c2cb8098b3d420ab188` | **none** | FinBERT inference, chunking | **Depend after licensing** — no grant exists today |
| `ai-investment-advisor` | main | `e1200c87f848bc5ea79ffb607b26ce4e1bf76327` | **none** | Provider fallbacks, advisor workflow | **Read only** — rebuild scoring as evidence aggregation |
| `nifty50-ai` | main | `f95562a7718e3ac440e4eca6fc08f5c1dd107dea` | MIT | Universe handling, FinBERT-India, alerts | **Selective** — adapters and tests only, do not merge |
| `sensex-heston` | main | `cc9ac9800075939dca165163fc7f1cebb5b9498b` | MIT | Heston calibration | **Park** — Phase 8, separate data problem |

### Data layer

| Repo | Branch | Commit | Licence (verified) | Role | Decision |
|---|---|---|---|---|---|
| `openbb` | develop | `97d575ea360144bafb71e986040f27f9df5d6cef` | **Apache-2.0** (v5.0.0) | Provider framework, REST + MCP | **Depend** — this is the data-plane base |

### Quant libraries

| Repo | Branch | Commit | Licence (verified) | Role | Decision |
|---|---|---|---|---|---|
| `qlib` | main | `54355232463878d2eebb91fe0ee5fa7fa1f5976c` | MIT | Research workflow reference | **Read only** — do not adopt conventions wholesale |
| `quantstats` | main | `d1a214fb906e76f974f45cdccf923b601c67a756` | Apache-2.0 | Performance tear sheets | **Depend later** — reporting only |
| `skfolio` | main | `c2333a11dc5654476aeb43f79c9ceb3c5ea1a409` | BSD-3-Clause | Portfolio optimisation | **Candidate** — pick this *or* Riskfolio, not both |
| `pyportfolioopt` | main | `a6638d2e06dae6f444fd022cfd4b3c528902a85b` | MIT | Mean-variance / HRP | **Candidate** — same rule |
| `riskfolio-lib` | master | `344b899eb72e5636330647f08e3c5d88a8f71a84` | BSD-3-Clause | Risk measures, allocation | **Candidate** — same rule |
| `quantlib` | master | `b6efb790ce7bd324b5af1d7173110dab9a575344` | QuantLib licence (BSD-style + notice) | Derivatives pricing | **Park** — Heston extension only |
| `backtesting-py` | master | `ca2e2611621e472542ba90f7243a1fa06a7d7108` | **AGPL-3.0** | Event-driven backtests | **Do not depend** — see Findings |
| `vectorbt` | master | `16eae937db92ce990db544af5ac9434b1b1f4226` | **Apache-2.0 + Commons Clause** | Fast sweeps | **Do not depend** — see Findings |

### Reference only

| Repo | Branch | Commit | Licence (verified) | Role | Decision |
|---|---|---|---|---|---|
| `fincept-terminal` | main | `914134de5fd227fe66969c4591ac9ca7e461cdf4` | **AGPL-3.0** | Study MCP tool catalog, agent-panel wiring | **Read only** — never copy a line into a served product |
| `finbert-benchmark` | main | `8d06e98f8acfec4adbbb9c170b88d3d09c6a6146` | **none** | Headline dataset + model comparison workflow | **Read only** — dataset provenance unverified |

## Findings that change the plan

1. **`backtesting.py` is AGPL-3.0.** GUIDE_2 §3.4 listed it as a lightweight
   candidate without flagging the licence. AGPL's network clause attaches to a
   hosted terminal. Recommendation: write a ~150-line own event-driven engine
   (`backend/backtest/`) using next-open fills, costs and walk-forward. That is
   less work than it sounds and removes the licence question entirely.
2. **`vectorbt` carries the Commons Clause.** It is Apache-2.0 *plus* a
   condition forbidding selling the software. Fine for private research, not
   fine for a product. Do not ship it.
3. **OpenBB is Apache-2.0 at v5.0.0 — confirmed from `LICENSE`.** The guide's
   claim is correct and the earlier AGPL concern is resolved. Note the default
   branch is `develop` and the repository is now under `openbq-org/OpenBB`.
4. **Two core repos have no licence file at all**
   (`financial-sentiment-radar`, `ai-investment-advisor`). Absence of a licence
   is not permission: default copyright applies. If these are yours, add an MIT
   `LICENSE` to each repository before integrating. If they are not yours,
   reimplement the behaviour from the descriptions rather than copying code.
5. **`riskfolio-lib` reported as `NOASSERTION` by GitHub is BSD-3-Clause.**
   The "All rights reserved" line is the standard BSD preamble, not a
   restriction.
6. **`FinBERT` itself is not a cloned repo.** `ProsusAI/finbert` is a Hugging
   Face model pulled by `transformers` at runtime. Pin the model revision in
   code, and check the model card's terms separately from this repository's
   licence — a permissive repo licence does not license the weights.

## Consequences

- Only `openbb` and `market-regime-detection` are on the dependency path today.
  Everything else is vendored for reading and for later evaluation.
- The backtest engine will be first-party. This is a small scope increase that
  buys licence freedom and full control of fill semantics.
- `third_party/` is git-ignored. Reproducibility comes from this ADR's SHAs, not
  from committing ~883 MB of upstream code. A fresh checkout restores it with
  the script in §Restore.
- No code is copied from `fincept-terminal`. It is a reference for structure.

## Restore

```bash
mkdir -p third_party/{core,libs,reference}
git clone --depth 1 -b main https://github.com/shamiquekhan/Market-Regime-Detection-System third_party/core/market-regime-detection
# ...repeat per row above, then verify:
git -C third_party/core/market-regime-detection rev-parse HEAD
```

## Review trigger

Re-check every licence at the commit before promoting a repo from "read only" to
"depend", and again before any public launch.
