export type Bar = {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
};

export type Provenance = {
  source: string;
  source_ref: string | null;
  as_of: string;
  fetched_at: string;
  model_version: string | null;
  quality: string[];
  limitations: string[];
};

export type Evidence = {
  id: string;
  kind: string;
  data: Record<string, unknown>;
  provenance: Provenance;
};

export type Envelope<T> = {
  ok: boolean;
  data: T;
  evidence: Evidence[];
  evidence_ids: string[];
};

export type Instrument = {
  symbol: string;
  name: string;
  sector: string;
  is_index: boolean;
};

export type BarsPayload = {
  symbol: string;
  interval: string;
  currency: string;
  adjust: string;
  as_of: string | null;
  actions_applied: string[];
  count: number;
  start: string;
  end: string;
  bars: Bar[];
};

export type Technical = {
  sma_20: number | null;
  sma_50: number | null;
  rsi_14: number | null;
  macd: number | null;
  macd_signal: number | null;
  macd_histogram: number | null;
  atr_14: number | null;
  atr_14_pct: number | null;
  bollinger_percent_b: number | null;
  bollinger_bandwidth: number | null;
  momentum_20d: number | null;
  volume_z_20: number | null;
};

export type QuotePayload = {
  symbol: string;
  name: string;
  sector: string;
  currency: string;
  date: string;
  last: number;
  open: number;
  high: number;
  low: number;
  volume: number;
  return_1d: number | null;
  return_20d: number | null;
  vol_20d_annualised: number | null;
  max_drawdown_1y: number | null;
  technical?: Technical;
  bars_used: number;
};

export type IntradayBar = {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
};

export type IntradayPayload = {
  symbol: string;
  period: string;
  interval: string;
  currency: string;
  count: number;
  start: string;
  end: string;
  bars: IntradayBar[];
};

export type LiveQuotePayload = {
  symbol: string;
  name: string;
  sector: string;
  currency: string;
  exchange: string;
  last: number;
  open: number | null;
  high: number | null;
  low: number | null;
  volume: number;
  previous_close: number | null;
  change: number | null;
  change_pct: number | null;
  timestamp: string;
  age_seconds: number;
  is_live: boolean;
  market_state: string;
  source: string;
  refresh_seconds: number;
};

export type QuotesPayload = Envelope<QuotePayload[]> & { missing?: string[] };

export type RegimeState = {
  state_id: number;
  label: string;
  mean_log_return: number;
  mean_vol_20: number;
};

export type RegimePayload = {
  instrument: string;
  as_of: string;
  model_id: string;
  inference_mode: string;
  state_id: number;
  state_label: string;
  probabilities: Record<string, number>;
  transition_probabilities: Record<string, number>;
  states: RegimeState[];
  feature_snapshot: Record<string, number>;
  training_window: { start: string; end: string };
};

export type ArticleSummary = {
  title: string;
  publisher: string;
  url: string;
  published_at: string;
  label: string;
  directional: number;
};

export type SentimentPayload = {
  symbol: string;
  start: string | null;
  end: string | null;
  score: number | null;
  article_count: number;
  effective_n: number | null;
  dispersion: number | null;
  label_counts: Record<string, number>;
  uncertain_share: number | null;
  model_version: string;
  top_articles: ArticleSummary[];
  coverage_note: string | null;
};

export type MemoPayload = {
  symbol: string;
  as_of: string;
  status: string;
  markdown: string;
  evidence_ids: string[];
  disagreements: string[];
};

export type RiskPayload = {
  name: string;
  as_of: string;
  investable_value: number;
  cash_weight: number;
  weights: Record<string, number>;
  sector_exposure: Record<string, number>;
  concentration_hhi: number;
  top5_share: number;
  ann_return: number | null;
  ann_volatility: number | null;
  sharpe: number | null;
  max_drawdown: number | null;
  var_95_daily: number | null;
  cvar_95_daily: number | null;
  beta_vs_benchmark: number | null;
  benchmark: string;
  stress_scenarios: Record<string, number>;
  holdings: { symbol: string; market_value: number; quantity: number; sector: string }[];
};

export type BacktestMetrics = {
  total_return: number;
  cagr: number;
  ann_volatility: number;
  sharpe: number;
  max_drawdown: number;
  exposure: number;
  turnover: number;
  trades: number;
  hit_rate: number | null;
  final_equity: number;
  sessions: number;
};

export type WalkForwardFold = {
  fold: number;
  train: string;
  test: string;
  selected_params: Record<string, number>;
  train_sharpe: number;
  test_total_return: number;
  test_sharpe: number;
};

export type WalkForwardPayload = {
  folds: WalkForwardFold[];
  oos_mean_return: number;
  oos_positive_folds: number;
  n_folds: number;
  verdict: "positive_oos" | "failed_oos" | "inconclusive";
};

export type BacktestPayload = {
  strategy: string;
  params: Record<string, number>;
  symbol: string;
  window: { start: string; end: string };
  metrics: BacktestMetrics;
  dates: string[];
  equity: number[];
  config: { initial_capital: number; cost_bps: number; slippage_bps: number; execution: string };
  limitations: string[];
  verdict: string;
  walk_forward?: WalkForwardPayload;
};

export type Claim = { text: string; evidence_ids: string[]; kind: string };

export type AgentPayload = {
  answer: string;
  refused: boolean;
  refusal_reason: string | null;
  claims: Claim[];
  tool_calls: { tool: string; args: Record<string, unknown> }[];
  citation_report: {
    ok: boolean;
    checked_claims: number;
    resolved_ids: number;
    failures: { claim_index: number; reason: string; detail: string }[];
  };
  evidence: Evidence[];
};

const BASE = "/api/backend";

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { cache: "no-store" });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.detail?.message ?? body?.error ?? `request failed (${res.status})`);
  }
  return res.json();
}

export function fetchBars(symbol: string, start: string, end: string) {
  return get<Envelope<BarsPayload>>(
    `/market/bars?symbol=${encodeURIComponent(symbol)}&start=${start}&end=${end}`,
  );
}

export function fetchQuote(symbol: string) {
  return get<Envelope<QuotePayload>>(`/market/quote/${encodeURIComponent(symbol)}`);
}

export function fetchInstruments(limit = 100) {
  return get<Envelope<Instrument[]>>(`/instruments?q=&limit=${limit}`);
}

export function fetchQuotes(symbols: string[]) {
  return get<QuotesPayload>(
    `/market/quotes?symbols=${encodeURIComponent(symbols.join(","))}`,
  );
}

export function fetchLiveQuote(symbol: string) {
  return get<Envelope<LiveQuotePayload>>(`/market/live/${encodeURIComponent(symbol)}`);
}

export function fetchIntraday(symbol: string, period = "1d", interval = "5m") {
  return get<Envelope<IntradayPayload>>(
    `/market/intraday?symbol=${encodeURIComponent(symbol)}&period=${period}&interval=${interval}`,
  );
}

export function fetchRegime(symbol: string) {
  return get<Envelope<RegimePayload>>(`/regimes/${encodeURIComponent(symbol)}`);
}

export function fetchSentiment(symbol: string) {
  return get<Envelope<SentimentPayload>>(`/sentiment/${encodeURIComponent(symbol)}`);
}

export function fetchMemo(symbol: string) {
  return get<Envelope<MemoPayload>>(`/research/memo/${encodeURIComponent(symbol)}`);
}

export async function postBacktest(
  symbol: string,
  start: string,
  end: string,
  options: { strategy?: string; walkForward?: boolean; costBps?: number } = {},
): Promise<Envelope<BacktestPayload>> {
  const res = await fetch(`${BASE}/backtests`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      symbol,
      start,
      end,
      strategy: options.strategy ?? "sma_crossover",
      walk_forward: options.walkForward ?? true,
      cost_bps: options.costBps ?? 10,
    }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.detail?.message ?? `backtest failed (${res.status})`);
  }
  return res.json();
}

export async function postPortfolio(holdings: string): Promise<Envelope<RiskPayload>> {
  const res = await fetch(`${BASE}/portfolios/risk`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ holdings }),
  });
  if (!res.ok) throw new Error(`portfolio request failed (${res.status})`);
  return res.json();
}

export async function ask(question: string): Promise<Envelope<AgentPayload>> {
  const res = await fetch(`${BASE}/assistant/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
  if (!res.ok) throw new Error(`assistant request failed (${res.status})`);
  return res.json();
}

export function isoDaysAgo(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() - days);
  return d.toISOString().slice(0, 10);
}

export function periodToDays(period: string | undefined): number {
  if (!period) return 365;
  const m = /^(\d+)\s*(d|w|m|y)$/i.exec(period.trim());
  if (!m) return 365;
  const n = Number(m[1]);
  const unit = m[2].toLowerCase();
  if (unit === "d") return n;
  if (unit === "w") return n * 7;
  if (unit === "m") return n * 30;
  return n * 365;
}
