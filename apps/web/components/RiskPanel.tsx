"use client";

import type { RiskPayload } from "@/lib/api";

const pct = (v: number | null) => (v === null ? "—" : `${(v * 100).toFixed(2)}%`);
const num = (v: number | null, d = 2) =>
  v === null ? "—" : v.toLocaleString("en-IN", { maximumFractionDigits: d, minimumFractionDigits: d });

export function RiskPanel({ risk }: { risk: RiskPayload }) {
  const sectors = Object.entries(risk.sector_exposure);
  const maxSector = Math.max(...sectors.map(([, v]) => v), 0.0001);

  return (
    <div className="panel-pad">
      <div className="regime-head">
        <div>
          <div className="eyebrow">Portfolio risk · {risk.name}</div>
          <div className="regime-label">₹{num(risk.investable_value, 0)}</div>
          <div className="muted mono">
            {risk.holdings.length} holdings · benchmark {risk.benchmark} · as of {risk.as_of}
          </div>
        </div>
        <div className="regime-prob mono">{pct(risk.max_drawdown)}</div>
      </div>

      <div className="metric-grid">
        <Metric label="ann. return" value={pct(risk.ann_return)} />
        <Metric label="ann. volatility" value={pct(risk.ann_volatility)} />
        <Metric label="sharpe" value={num(risk.sharpe)} />
        <Metric label="beta" value={num(risk.beta_vs_benchmark)} />
        <Metric label="VaR 95 (1d)" value={pct(risk.var_95_daily)} />
        <Metric label="CVaR 95 (1d)" value={pct(risk.cvar_95_daily)} />
        <Metric label="HHI" value={num(risk.concentration_hhi, 3)} />
        <Metric label="top-5 share" value={pct(risk.top5_share)} />
      </div>

      <h3 className="mini-head">Sector exposure</h3>
      <div className="bars">
        {sectors.map(([sector, w]) => (
          <div key={sector} className="bar-row wide">
            <span className="bar-key sector-key">{sector}</span>
            <div className="bar-track">
              <div className="bar-fill" style={{ width: `${(w / maxSector) * 100}%` }} />
            </div>
            <span className="bar-val mono">{pct(w)}</span>
          </div>
        ))}
      </div>

      <h3 className="mini-head">Stress scenarios</h3>
      <div className="kv-list">
        {Object.entries(risk.stress_scenarios).map(([name, pnl]) => (
          <div key={name} className="kv-row">
            <span>{name}</span>
            <span className="mono down">₹{num(pnl, 0)}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="metric">
      <div className="metric-label">{label}</div>
      <div className="metric-value mono">{value}</div>
    </div>
  );
}
