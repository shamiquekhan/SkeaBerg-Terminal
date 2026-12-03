"""Regime service.

Produces the contract in GUIDE_2 SS8.6: a probability distribution over states,
the transition row for the current state, the model id and the inference mode.

The service never refits silently during inference. A model is fitted once,
versioned and stored; inference filters forward with that fixed model. That is
what makes a historical regime display reproducible.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from backend.core.config import settings
from backend.evidence.envelope import Evidence, Provenance
from backend.regime.features import FEATURE_NAMES, build_features, to_matrix
from backend.regime.hmm import (
    MODEL_VERSION,
    RegimeModel,
    fit_gaussian_hmm,
    forward_filter,
    standardise,
)
from backend.regime.labeling import label_states
from backend.services.market import MarketService

IST = ZoneInfo("Asia/Kolkata")


class RegimeUnavailable(RuntimeError):
    pass


class RegimeService:
    def __init__(self, market: MarketService, model_dir: Path | str | None = None) -> None:
        self.market = market
        self.model_dir = (
            Path(model_dir) if model_dir is not None else settings().data_dir / "models" / "regime"
        )
        self.model_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ store
    def _path(self, symbol: str) -> Path:
        return self.model_dir / f"{symbol.upper()}.json"

    def load(self, symbol: str) -> RegimeModel | None:
        path = self._path(symbol)
        if not path.exists():
            return None
        return RegimeModel.from_dict(json.loads(path.read_text()))

    def save(self, model: RegimeModel) -> None:
        self._path(model.symbol).write_text(json.dumps(model.to_dict(), indent=2))

    def _available_start(self, symbol: str, requested: date) -> date:
        """Never trigger a multi-year backfill just to fit a model."""
        first = self.market.coverage(symbol)["first"]
        return max(requested, date.fromisoformat(first)) if first else requested

    # -------------------------------------------------------------------- fit
    def fit(
        self,
        symbol: str,
        start: date,
        end: date,
        *,
        n_states: int = 4,
        seed: int = 7,
    ) -> RegimeModel:
        frames = self._bars_frame(symbol, start, end)
        features = build_features(frames)
        if len(features) < 120:
            raise RegimeUnavailable(
                f"not enough history to fit a regime model: {len(features)} usable rows"
            )

        x = to_matrix(features)
        mean = x.mean(axis=0)
        scale = x.std(axis=0)
        scale[scale == 0] = 1.0
        x_scaled = standardise(x, mean, scale)

        means, variances, transmat, startprob = fit_gaussian_hmm(
            x_scaled, n_states=n_states, seed=seed
        )

        model = RegimeModel(
            symbol=symbol.upper(),
            n_states=n_states,
            means=means.tolist(),
            variances=variances.tolist(),
            transmat=transmat.tolist(),
            startprob=startprob.tolist(),
            scaler_mean=mean.tolist(),
            scaler_scale=scale.tolist(),
            feature_names=list(FEATURE_NAMES),
            training_start=str(features["date"].iloc[0]),
            training_end=str(features["date"].iloc[-1]),
            n_observations=int(len(features)),
            seed=seed,
            model_id=f"hmm-{symbol.lower()}-{n_states}s-{features['date'].iloc[-1]}-s{seed}",
        )
        self.save(model)
        return model

    # ------------------------------------------------------------------ infer
    def infer(self, symbol: str, as_of: date | None = None, *, auto_fit: bool = True) -> Evidence:
        symbol = symbol.upper()
        model = self.load(symbol)

        cutoff = as_of or date.today()
        if model is None:
            if not auto_fit:
                raise RegimeUnavailable(f"no regime model for {symbol}; fit one first")
            # Fitting on data up to today and inferring today is legitimate.
            # Doing it for a *past* as-of would train on the future, so it is refused.
            if as_of is not None:
                raise RegimeUnavailable(
                    f"no model for {symbol} that was trained before {as_of}; fit one with an earlier end date"
                )
            model = self.fit(symbol, self._available_start(symbol, date(2015, 1, 1)), cutoff)

        if as_of is not None and date.fromisoformat(model.training_end) > as_of:
            raise RegimeUnavailable(
                f"model {model.model_id} was trained through {model.training_end}, after as_of={as_of}"
            )

        start = date.fromisoformat(model.training_start)
        # Include a warm-up window so rolling features exist at the first predicted row.
        bars = self._bars_frame(symbol, start, cutoff)
        features = build_features(bars)
        if features.empty:
            raise RegimeUnavailable(f"no usable features for {symbol} up to {cutoff}")

        x = to_matrix(features)
        x_scaled = standardise(
            x, np.asarray(model.scaler_mean), np.asarray(model.scaler_scale)
        )
        probs = forward_filter(
            x_scaled,
            np.asarray(model.means),
            np.asarray(model.variances),
            np.asarray(model.transmat),
            np.asarray(model.startprob),
        )

        current = probs[-1]
        state_id = int(np.argmax(current))
        labels = label_states(
            np.asarray(model.means), np.asarray(model.scaler_mean), np.asarray(model.scaler_scale)
        )
        as_of_date = features["date"].iloc[-1]

        data = {
            "instrument": symbol,
            "as_of": str(as_of_date),
            "model_id": model.model_id,
            "model_version": model.model_version,
            "inference_mode": "causal_filter",
            "state_id": state_id,
            "state_label": labels[state_id],
            "probabilities": {str(k): round(float(p), 6) for k, p in enumerate(current)},
            "transition_probabilities": {
                str(k): round(float(p), 6)
                for k, p in enumerate(np.asarray(model.transmat)[state_id])
            },
            "states": [
                {
                    "state_id": k,
                    "label": labels[k],
                    "mean_log_return": round(
                        float(np.asarray(model.means)[k][FEATURE_NAMES.index("log_return")]), 6
                    ),
                    "mean_vol_20": round(
                        float(np.asarray(model.means)[k][FEATURE_NAMES.index("vol_20")]), 6
                    ),
                }
                for k in range(model.n_states)
            ],
            "feature_snapshot": {
                name: round(float(features[name].iloc[-1]), 6) for name in FEATURE_NAMES
            },
            "training_window": {"start": model.training_start, "end": model.training_end},
            "observation_count": model.n_observations,
        }

        provenance = Provenance(
            source=f"regime:{model.model_version}",
            source_ref=f"data/models/regime/{symbol}.json",
            as_of=datetime.combine(as_of_date, time(18, 30), tzinfo=IST),
            model_version=model.model_id,
            quality=["VALID"],
            limitations=[
                "state labels are descriptive summaries of the training window, not forecasts",
                "filtered (forward) posteriors, so no future information is used",
                "regime ids are arbitrary and can permute when the model is refitted",
                "a regime model can be useful as risk context even with no trading edge",
            ],
        )
        key = f"regime:{symbol}:{data['as_of']}:{model.model_id}"
        return Evidence.mint(kind="regime", data=data, provenance=provenance, key=key)

    # ------------------------------------------------------------- evaluation
    def compare_models(self, symbol: str, n_states: int = 4, seed: int = 7) -> dict[str, Any]:
        """HMM vs GMM on the same features (GUIDE_2 SS8.2 requires the comparator)."""
        from backend.regime.gmm import compare

        model = self.load(symbol)
        start = date.fromisoformat(model.training_start) if model else date(2019, 1, 1)
        bars = self._bars_frame(symbol, start, date.today())
        features = build_features(bars)
        x = to_matrix(features)
        mean, scale = x.mean(axis=0), x.std(axis=0)
        scale[scale == 0] = 1.0
        return compare(standardise(x, mean, scale), n_states=n_states, seed=seed)

    def conditional_statistics(self, symbol: str, as_of: date | None = None) -> dict[str, Any]:
        """Per-state realised return/volatility, so the labels can be sanity-checked."""
        model = self.load(symbol)
        if model is None:
            raise RegimeUnavailable(f"no regime model for {symbol}")
        bars = self._bars_frame(symbol, date.fromisoformat(model.training_start), as_of or date.today())
        features = build_features(bars)
        x = to_matrix(features)
        probs = forward_filter(
            standardise(x, np.asarray(model.scaler_mean), np.asarray(model.scaler_scale)),
            np.asarray(model.means),
            np.asarray(model.variances),
            np.asarray(model.transmat),
            np.asarray(model.startprob),
        )
        states = probs.argmax(axis=1)
        out: dict[str, Any] = {}
        for k in range(model.n_states):
            mask = states == k
            if not mask.any():
                out[str(k)] = {"observations": 0}
                continue
            out[str(k)] = {
                "observations": int(mask.sum()),
                "share": round(float(mask.mean()), 4),
                "median_log_return": round(float(np.median(x[mask, 0])), 6),
                "median_vol_20": round(float(np.median(x[mask, 2])), 6),
            }
        return out

    # ------------------------------------------------------------------ utils
    def _bars_frame(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        evidence = self.market.bars(symbol, start, end)
        df = pd.DataFrame(evidence.data["bars"])
        # The API serialises dates as ISO strings; features and provenance need dates.
        df["date"] = pd.to_datetime(df["date"]).dt.date
        return df


def model_metadata(model: RegimeModel) -> dict[str, Any]:
    return {
        "model_id": model.model_id,
        "symbol": model.symbol,
        "n_states": model.n_states,
        "training_window": {"start": model.training_start, "end": model.training_end},
        "observations": model.n_observations,
        "version": MODEL_VERSION,
    }
