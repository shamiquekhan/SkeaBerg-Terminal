"use client";

import type { RegimePayload } from "@/lib/api";

const fmtPct = (v: number) => `${(v * 100).toFixed(1)}%`;

export function RegimePanel({ regime }: { regime: RegimePayload }) {
  const probs = Object.entries(regime.probabilities).sort((a, b) => Number(a[0]) - Number(b[0]));
  const max = Math.max(...probs.map(([, p]) => p), 0.0001);

  return (
    <div className="panel-pad">
      <div className="regime-head">
        <div>
          <div className="eyebrow">Current regime · filtered</div>
          <div className="regime-label">{regime.state_label}</div>
          <div className="muted mono">
            {regime.instrument} · as of {regime.as_of} · {regime.inference_mode}
          </div>
        </div>
        <div className="regime-prob mono">{fmtPct(regime.probabilities[String(regime.state_id)] ?? 0)}</div>
      </div>

      <div className="bars">
        {probs.map(([id, p]) => {
          const state = regime.states.find((s) => String(s.state_id) === id);
          const isCurrent = Number(id) === regime.state_id;
          return (
            <div key={id} className={`bar-row ${isCurrent ? "current" : ""}`}>
              <span className="bar-key mono">S{id}</span>
              <div className="bar-track">
                <div className="bar-fill" style={{ width: `${(p / max) * 100}%` }} />
                <span className="bar-label">{state?.label}</span>
              </div>
              <span className="bar-val mono">{fmtPct(p)}</span>
            </div>
          );
        })}
      </div>

      <div className="split">
        <div>
          <h3 className="mini-head">Transition from current state</h3>
          <div className="kv-list">
            {Object.entries(regime.transition_probabilities).map(([k, v]) => (
              <div key={k} className="kv-row">
                <span>→ S{k}</span>
                <span className="mono">{fmtPct(v)}</span>
              </div>
            ))}
          </div>
        </div>
        <div>
          <h3 className="mini-head">Feature snapshot</h3>
          <div className="kv-list">
            {Object.entries(regime.feature_snapshot).map(([k, v]) => (
              <div key={k} className="kv-row">
                <span>{k}</span>
                <span className="mono">{v.toFixed(4)}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="note mono">
        {regime.model_id} · trained {regime.training_window.start} → {regime.training_window.end}
      </div>
    </div>
  );
}
