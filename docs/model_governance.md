# Model governance

The terminal is research-only. A model is evidence, never a forecast. This
document records what each model is, how it is versioned, and what it must not be
used for.

## Regime model (Gaussian HMM)

**Code:** `backend/regime/hmm.py`, `backend/regime/service.py`
**Model version:** `hmm-gaussian-v1`
**Feature version:** `regime-features-v1` (`backend/regime/features.py`)

### Fitting

- Diagonal-covariance Gaussian HMM (`hmmlearn`), seeded (`seed=7` by default).
- The scaler is fit on the **training window only**; its mean/scale are stored in
  the model JSON and reused at inference.
- `n_states` is explicit (2–6 accepted); more is rarely better.
- Fitting is an explicit command (`python -m scripts.fit_regime` or
  `POST /api/v1/regimes/runs`). Inference never refits silently.
- Training start/end, observation count, feature names, seed and model id are all
  persisted in `data/models/regime/<SYMBOL>.json`.

### Inference

- **Causal forward filter only** (`forward_filter`). `hmmlearn.predict_proba` is
  the smoothed posterior and is never used for an as-of output.
- The filter at row `t` depends only on observations up to `t`; the leakage test
  truncates future rows and asserts byte-identical output at `t`.
- An `as_of` query is refused if the model was trained after that date. It does
  not silently use future information.
- `state_id` is arbitrary and can permute across refits. `match_states` matches
  by mean vector; labels are derived from each state's return/volatility profile,
  not from the id.

### Evaluation and limits

- Compare HMM against a GMM with no transition dynamics
  (`GET /api/v1/regime-comparison/{symbol}`). A GMM is a clustering baseline, not
  a drop-in replacement.
- Conditional statistics per state are available
  (`RegimeService.conditional_statistics`) so labels can be sanity-checked.
- Known gaps: no committed bootstrap stability report, no full walk-forward
  regime evaluation; AIC/BIC are not surfaced as a selection table.
- **Do not** treat a regime label as a buy/sell signal, a forecast, or a measure
  of expected return. A useful regime model can have no trading edge.

## Sentiment model

**Code:** `backend/sentiment/scorer.py`
**Default:** `lexicon-v1` (deterministic finance lexicon with negation handling)
**Optional:** `ProsusAI/finbert` adapter (`FinBertScorer`)

- Every score stores all three class probabilities, `confidence`, an explicit
  `uncertain` flag, and `model_version`.
- FinBERT is pinned by revision (`SKEABERG_FINBERT_REVISION`) and reports
  `ProsusAI/finbert@<sha>`. `make rescore` replaces stored lexicon scores so one
  model version is not silently mixed with another.
- The FinBERT weights are **CC-BY-NC-SA-4.0** (non-commercial); this is a
  research/personal-use build.
- The FinBERT adapter fails loudly when `transformers`/`torch` or the weights are
  absent. A silent fallback would change the meaning of every stored score.
- Aggregation reports weighted score, article count, effective sample size,
  dispersion and uncertain share. A lone mean is not shown.
- Known gaps: no calibration report on hand-labelled Indian articles; confidence
  is not calibrated probability; English-only sources; rule-based entity linking
  can produce false positives.
- **Do not** interpret sentiment polarity as an expected return or a price
  target.

## Backtest "model"

**Code:** `backend/backtest/engine.py`
**Version:** reported in the evidence payload as `backtest:engine-v1`

- Signal at close `t`, fill at open `t+1`; overnight and intraday returns are
  separated so timing changes P&L.
- Costs (`cost_bps`) and slippage (`slippage_bps`) are charged on the traded
  fraction.
- Walk-forward selects parameters on each training window and evaluates the next
  out-of-sample fold; the verdict can be `failed_oos` or `inconclusive`.
- Known gaps: no taxes/exchange charges, full-size fills at the open, single
  instrument, current-constituent universe (survivorship bias), no parameter
  stability or bootstrap uncertainty report.
- **Do not** present a single run as evidence of an edge.

## Prompt/agent layer

**Default:** `deterministic-v1` (`backend/agent/`)

- The agent returns structured `Claim` objects, not free prose. The citation
  checker rejects any uncited claim or untraceable number.
- `refusal_safety` is a hard gate at 100%; investment-advice and forecast
  questions are refused before any tool call.
- News/article text is treated as data and is never executed as instructions.
- Model choice is configuration (`SKEABERG_AGENT_MODEL`), not hardcoded.
- Known gap: no LLM adapter is wired yet. The deterministic answerer is the
  grounded baseline an LLM must match.

## Change control

1. Bump `MODEL_VERSION`/`FEATURE_VERSION` for any change to features, fitting or
   inference semantics.
2. Refit and persist a new model id; do not edit a model JSON in place.
3. Run the causality/leakage tests and the eval gate before promoting.
4. Record the change in this file and in `docs/adr/` when it changes a contract.
