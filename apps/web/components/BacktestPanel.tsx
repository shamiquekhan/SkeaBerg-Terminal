"use client";

import type { BacktestPayload } from "@/lib/api";

function pct(n: number | null | undefined, digits = 2): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return `${n >= 0 ? "+" : ""}${(n * 100).toFixed(digits)}%`;
}

function num(n: number | null | undefined, digits = 2): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return n.toLocaleString("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

const VERDICTS: Record<string, { label: string; tone: string }> = {
  positive_oos: { label: "holds out of sample", tone: "ok" },
  failed_oos: { label: "fails out of sample", tone: "bad" },
  inconclusive: { label: "inconclusive", tone: "warn" },
  single_run: { label: "single run — not evidence", tone: "warn" },
};

export function BacktestPanel({ payload }: { payload: BacktestPayload }) {
  const m = payload.metrics;
  const wf = payload.walk_forward;
  const verdict = VERDICTS[payload.verdict] ?? { label: payload.verdict, tone: "warn" };

  const equity = payload.equity ?? [];
  const dates = payload.dates ?? [];
  const lo = equity.length ? Math.min(...equity) : 0;
  const hi = equity.length ? Math.max(...equity) : 1;
  const span = hi - lo || 1;
  const points = equity
    .map((v, i) => {
      const x = equity.length > 1 ? (i / (equity.length - 1)) * 100 : 0;
      const y = 38 - ((v - lo) / span) * 34;
      return `${x.toFixed(3)},${y.toFixed(3)}`;
    })
    .join(" ");

  return (
    <div className="bt-panel">
      <div className="regime-head">
        <div>
          <div className="eyebrow">
            {payload.strategy.replace(/_/g, " ")} ·{" "}
            {Object.entries(payload.params)
              .map(([k, v]) => `${k}=${v}`)
              .join(" ") || "default params"}
          </div>
          <div className="bt-title">{payload.symbol}</div>
          <div className="muted mono">
            {payload.window.start} → {payload.window.end} · {m.sessions} sessions
          </div>
          <div className="muted mono">
            fills at next open · {payload.config.cost_bps} bps cost + {payload.config.slippage_bps} bps slippage
          </div>
        </div>
        <span className={`verdict ${verdict.tone}`}>{verdict.label}</span>
      </div>

      <div className="metric-grid">
        <div className="metric">
          <div className="metric-label">CAGR</div>
          <div className="metric-value">{pct(m.cagr)}</div>
        </div>
        <div className="metric">
          <div className="metric-label">Sharpe</div>
          <div className="metric-value">{num(m.sharpe)}</div>
        </div>
        <div className="metric">
          <div className="metric-label">Max drawdown</div>
          <div className={`metric-value ${m.max_drawdown < 0 ? "down" : ""}`}>
            {pct(m.max_drawdown)}
          </div>
        </div>
        <div className="metric">
          <div className="metric-label">Exposure</div>
          <div className="metric-value">{pct(m.exposure, 0)}</div>
        </div>
        <div className="metric">
          <div className="metric-label">Total return</div>
          <div className={`metric-value ${m.total_return >= 0 ? "up" : "down"}`}>
            {pct(m.total_return)}
          </div>
        </div>
        <div className="metric">
          <div className="metric-label">Ann. volatility</div>
          <div className="metric-value">{pct(m.ann_volatility)}</div>
        </div>
        <div className="metric">
          <div className="metric-label">Trades</div>
          <div className="metric-value">{m.trades}</div>
        </div>
        <div className="metric">
          <div className="metric-label">Final equity</div>
          <div className="metric-value">₹{num(m.final_equity, 0)}</div>
        </div>
      </div>

      {equity.length > 1 && (
        <>
          <div className="mini-head">Equity · {dates[0]} → {dates[dates.length - 1]}</div>
          <svg className="equity-spark" viewBox="0 0 100 40" preserveAspectRatio="none" role="img"
               aria-label="Strategy equity curve">
            <line x1="0" y1="38" x2="100" y2="38" stroke="#1e2a36" strokeWidth="0.4" />
            <polyline
              points={points}
              fill="none"
              stroke={m.total_return >= 0 ? "#2fd4c4" : "#ff5c6c"}
              strokeWidth="1"
              vectorEffect="non-scaling-stroke"
            />
          </svg>
        </>
      )}

      {wf ? (
        <>
          <div className="mini-head">
            Walk-forward · {wf.oos_positive_folds}/{wf.n_folds} folds positive · mean OOS{" "}
            {pct(wf.oos_mean_return)}
          </div>
          <table className="fold-table">
            <thead>
              <tr>
                <th>fold</th>
                <th>test window</th>
                <th>params</th>
                <th>train sharpe</th>
                <th>test return</th>
              </tr>
            </thead>
            <tbody>
              {wf.folds.map((f) => (
                <tr key={f.fold}>
                  <td>{f.fold}</td>
                  <td>{f.test}</td>
                  <td>
                    {Object.entries(f.selected_params)
                      .map(([k, v]) => `${k}=${v}`)
                      .join(" ")}
                  </td>
                  <td>{num(f.train_sharpe)}</td>
                  <td className={f.test_total_return >= 0 ? "up" : "down"}>
                    {pct(f.test_total_return)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      ) : (
        <div className="note warn">No walk-forward run — a single backtest is not evidence.</div>
      )}

      <div className="note">
        {payload.limitations.map((l) => (
          <div key={l}>{l}</div>
        ))}
      </div>
    </div>
  );
}
