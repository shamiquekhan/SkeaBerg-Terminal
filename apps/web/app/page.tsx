"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { BacktestPanel } from "@/components/BacktestPanel";
import { MarketsPanel } from "@/components/MarketsPanel";
import { MemoPanel } from "@/components/MemoPanel";
import { NewsPanel } from "@/components/NewsPanel";
import { PriceChart, type ChartBar } from "@/components/PriceChart";
import { RegimePanel } from "@/components/RegimePanel";
import { RiskPanel } from "@/components/RiskPanel";
import {
  ask,
  fetchBars,
  fetchInstruments,
  fetchIntraday,
  fetchLiveQuote,
  fetchMemo,
  fetchQuote,
  fetchQuotes,
  fetchRegime,
  fetchSentiment,
  isoDaysAgo,
  periodToDays,
  postBacktest,
  postPortfolio,
  type AgentPayload,
  type BacktestPayload,
  type BarsPayload,
  type Evidence,
  type Instrument,
  type IntradayPayload,
  type LiveQuotePayload,
  type MemoPayload,
  type QuotePayload,
  type RegimePayload,
  type RiskPayload,
  type SentimentPayload,
} from "@/lib/api";

type View = "snapshot" | "backtest" | "regime" | "news" | "memo" | "risk" | "markets";
type Command = { symbol: string; view: View; days: number };

const WORKSPACE_KEY = "skeaberg.workspace.v3";
const SAMPLE_HOLDINGS =
  "symbol,quantity,avg_cost\nRELIANCE,50,2400\nHDFCBANK,80,1500\nINFY,60,1600\nITC,200,420\nTCS,20,3400\n";

const VIEW_WORDS: Record<string, View> = {
  chart: "snapshot",
  quote: "snapshot",
  snapshot: "snapshot",
  live: "snapshot",
  now: "snapshot",
  backtest: "backtest",
  strategy: "backtest",
  walkforward: "backtest",
  regime: "regime",
  news: "news",
  sentiment: "news",
  memo: "memo",
  risk: "risk",
  portfolio: "risk",
  markets: "markets",
  market: "markets",
  universe: "markets",
};

function parseCommand(input: string): Command | null {
  const parts = input.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return null;
  const head = parts[0].toUpperCase();
  if (head === "PORTFOLIO" || head === "RISK") {
    return { symbol: "PORTFOLIO", view: "risk", days: 0 };
  }
  if (!/^[A-Z0-9&-]{2,14}$/.test(head)) return null;
  const word = (parts[1] ?? "chart").toLowerCase();
  const view = VIEW_WORDS[word];
  if (!view) return null;
  return { symbol: head, view, days: periodToDays(parts[2]) };
}

function fmt(n: number | null | undefined, digits = 2): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return n.toLocaleString("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function pct(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return `${n >= 0 ? "+" : ""}${(n * 100).toFixed(2)}%`;
}

function istTime(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function Terminal() {
  const [input, setInput] = useState("");
  const [view, setView] = useState<View>("markets");
  const [symbol, setSymbol] = useState("RELIANCE");
  const [days, setDays] = useState(365);
  const [bars, setBars] = useState<BarsPayload | null>(null);
  const [quote, setQuote] = useState<QuotePayload | null>(null);
  const [live, setLive] = useState<LiveQuotePayload | null>(null);
  const [liveError, setLiveError] = useState<string | null>(null);
  const [intraday, setIntraday] = useState<IntradayPayload | null>(null);
  const [chartMode, setChartMode] = useState<"eod" | "1d">("eod");
  const [backtest, setBacktest] = useState<BacktestPayload | null>(null);
  const [regime, setRegime] = useState<RegimePayload | null>(null);
  const [sentiment, setSentiment] = useState<SentimentPayload | null>(null);
  const [memo, setMemo] = useState<MemoPayload | null>(null);
  const [risk, setRisk] = useState<RiskPayload | null>(null);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [marketQuotes, setMarketQuotes] = useState<Record<string, QuotePayload>>({});
  const [marketMissing, setMarketMissing] = useState<string[]>([]);
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [agent, setAgent] = useState<AgentPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [clock, setClock] = useState<string>("");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const tick = () =>
      setClock(
        new Date().toLocaleTimeString("en-IN", {
          timeZone: "Asia/Kolkata",
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
          hour12: false,
        }),
      );
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    // Poll the live overlay only for an instrument view. It is intentionally
    // separate from the EOD series: a failed live feed must not blank the chart.
    if (symbol === "PORTFOLIO") {
      setLive(null);
      setLiveError(null);
      return;
    }
    let cancelled = false;
    setLive(null);
    setLiveError(null);

    const refresh = async () => {
      try {
        const res = await fetchLiveQuote(symbol);
        if (!cancelled) {
          setLive(res.data);
          setLiveError(null);
        }
      } catch (e) {
        if (!cancelled) {
          setLiveError(e instanceof Error ? e.message : "live feed unavailable");
        }
      }
    };

    void refresh();
    const id = setInterval(() => {
      if (document.visibilityState === "visible") void refresh();
    }, 30_000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [symbol]);

  useEffect(() => {
    if (chartMode !== "1d" || symbol === "PORTFOLIO") {
      setIntraday(null);
      return;
    }
    let cancelled = false;
    const refresh = async () => {
      try {
        const res = await fetchIntraday(symbol, "1d", "5m");
        if (!cancelled) setIntraday(res.data);
      } catch {
        if (!cancelled) setIntraday(null);
      }
    };
    void refresh();
    const id = setInterval(() => {
      if (document.visibilityState === "visible") void refresh();
    }, 60_000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [symbol, chartMode]);

  const loadMarkets = useCallback(async () => {
    setLoading(true);
    setError(null);
    setAgent(null);
    setView("markets");
    try {
      const list = await fetchInstruments(100);
      setInstruments(list.data);
      const symbols = list.data.map((row) => row.symbol);
      const batch = await fetchQuotes(symbols);
      const bySymbol: Record<string, QuotePayload> = {};
      for (const quote of batch.data) {
        if (quote?.symbol) bySymbol[quote.symbol] = quote;
      }
      setMarketQuotes(bySymbol);
      setMarketMissing(batch.missing ?? []);
      setEvidence(batch.evidence ?? []);
      localStorage.setItem(
        WORKSPACE_KEY,
        JSON.stringify({ symbol: "MARKETS", view: "markets", days: 0 }),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "market list failed");
      setEvidence([]);
    } finally {
      setLoading(false);
    }
  }, []);

  const load = useCallback(async (sym: string, lookback: number, target: View) => {
    setLoading(true);
    setError(null);
    setAgent(null);
    setBacktest(null);

    if (target === "markets") {
      await loadMarkets();
      return;
    }

    setSymbol(sym);
    setView(target);

    try {
      if (target === "risk") {
        const res = await postPortfolio(SAMPLE_HOLDINGS);
        setRisk(res.data);
        setEvidence(res.evidence);
        setBars(null);
        setQuote(null);
        localStorage.setItem(WORKSPACE_KEY, JSON.stringify({ symbol: "PORTFOLIO", view: target, days: 0 }));
        return;
      }

      // Walk-forward needs enough history for warm-up and several folds.
      const window = target === "backtest" ? Math.max(lookback, 730) : lookback;
      const [barsRes, quoteRes] = await Promise.all([
        fetchBars(sym, isoDaysAgo(window), isoDaysAgo(0)),
        fetchQuote(sym),
      ]);
      setBars(barsRes.data);
      setQuote(quoteRes.data);
      const collected: Evidence[] = [barsRes.evidence[0], quoteRes.evidence[0]];

      if (target === "backtest") {
        const bt = await postBacktest(sym, isoDaysAgo(window), isoDaysAgo(0), {
          walkForward: true,
        });
        setBacktest(bt.data);
        collected.push(bt.evidence[0]);
      }
      if (target === "regime") {
        const r = await fetchRegime(sym);
        setRegime(r.data);
        collected.push(r.evidence[0]);
      }
      if (target === "news") {
        const s = await fetchSentiment(sym);
        setSentiment(s.data);
        collected.push(s.evidence[0]);
      }
      if (target === "memo") {
        const m = await fetchMemo(sym);
        setMemo(m.data);
        collected.push(m.evidence[0]);
      }

      setEvidence(collected);
      localStorage.setItem(WORKSPACE_KEY, JSON.stringify({ symbol: sym, view: target, days: lookback }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "request failed");
      setEvidence([]);
    } finally {
      setLoading(false);
    }
  }, [loadMarkets]);

  const submit = useCallback(
    async (raw: string) => {
      const text = raw.trim();
      if (!text) return;
      setInput("");
      const cmd = parseCommand(text);
      if (cmd) {
        await load(cmd.symbol, cmd.days, cmd.view);
        return;
      }
      setLoading(true);
      setError(null);
      try {
        const res = await ask(text);
        setAgent(res.data);
        setEvidence(res.data.evidence);
      } catch (e) {
        setError(e instanceof Error ? e.message : "assistant request failed");
      } finally {
        setLoading(false);
      }
    },
    [load],
  );

  useEffect(() => {
    // Deep links win over the last workspace: /?symbol=NIFTY50&view=regime&days=730
    const params = new URLSearchParams(window.location.search);
    const qSymbol = params.get("symbol")?.toUpperCase();
    const qView = params.get("view")?.toLowerCase();
    const qDays = Number(params.get("days"));
    if (!qSymbol && qView && VIEW_WORDS[qView] === "markets") {
      void loadMarkets();
      return;
    }
    if (qSymbol) {
      const view = qView && qView in VIEW_WORDS ? VIEW_WORDS[qView] : "snapshot";
      const days = Number.isFinite(qDays) && qDays > 0 ? qDays : 365;
      void load(qSymbol, days, view);
      return;
    }

    let savedSymbol = "NIFTY50";
    let savedDays = 365;
    let savedView: View = "markets";
    try {
      const saved = localStorage.getItem(WORKSPACE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved);
        if (typeof parsed.symbol === "string") savedSymbol = parsed.symbol;
        if (typeof parsed.days === "number") savedDays = parsed.days;
        if (typeof parsed.view === "string") savedView = parsed.view as View;
      }
    } catch {
      /* corrupt workspace: defaults */
    }
    void load(savedSymbol, savedDays, savedView);
  }, [load, loadMarkets]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "/" && document.activeElement !== inputRef.current) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (symbol === "PORTFOLIO") return;
    const url = new URL(window.location.href);
    if (view === "markets") {
      url.searchParams.set("view", "markets");
      url.searchParams.delete("symbol");
    } else {
      url.searchParams.set("symbol", symbol);
      url.searchParams.set("view", view);
    }
    window.history.replaceState(null, "", url);
  }, [symbol, view]);

  const prov = evidence[0]?.provenance;
  const isSynthetic = prov?.limitations.some((l) => l.includes("SYNTHETIC")) ?? false;
  const isStale = prov?.quality.includes("STALE_SOURCE") ?? false;
  const quality = Array.from(new Set(evidence.flatMap((e) => e.provenance.quality)));

  const tabs: { key: View; label: string }[] = [
    { key: "markets", label: "MARKETS" },
    { key: "snapshot", label: "SNAPSHOT" },
    { key: "backtest", label: "BACKTEST" },
    { key: "regime", label: "REGIME" },
    { key: "news", label: "NEWS" },
    { key: "memo", label: "MEMO" },
    { key: "risk", label: "RISK" },
  ];
  const shownLast = live?.last ?? quote?.last;
  const shownChange = live?.change_pct ?? quote?.return_1d;
  const dailyBars = useMemo<ChartBar[]>(
    () =>
      (bars?.bars ?? []).map((b) => ({
        time: b.date,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
        volume: b.volume,
      })),
    [bars],
  );
  const chartBars = useMemo<ChartBar[]>(
    () =>
      chartMode === "1d" && intraday
        ? intraday.bars.map((b) => ({
            time: Math.floor(new Date(b.timestamp).getTime() / 1000),
            open: b.open,
            high: b.high,
            low: b.low,
            close: b.close,
            volume: b.volume,
          }))
        : dailyBars,
    [chartMode, intraday, dailyBars],
  );

  return (
    <div className="app">
      <header className="header">
        <div className="brand">
          SKEABERG<span>://</span>TERMINAL
        </div>
        <span className="badge">{live?.source ?? prov?.source ?? "connecting"}</span>
        {isSynthetic && <span className="badge synthetic">synthetic data</span>}
        {isStale && <span className="badge stale">stale</span>}
        {live?.is_live && <span className="badge live">live</span>}
        {live && !live.is_live && <span className="badge stale">last trade</span>}
        {liveError && (
          <span className="badge stale" title={liveError}>
            live offline
          </span>
        )}
        {agent && (
          <span className={`badge ${agent.citation_report.ok ? "live" : "stale"}`}>
            {agent.citation_report.ok ? "grounded" : "unverified"}
          </span>
        )}
        <div className="spacer" />
        <span className="clock">{clock} IST</span>
      </header>

      <div className="cmd">
        <span className="prompt">›</span>
        <input
          ref={inputRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") void submit(input);
          }}
          placeholder="RELIANCE live · RELIANCE chart 1y · RELIANCE backtest 2y · NIFTY50 regime · INFY news · portfolio · or ask"
          spellCheck={false}
          autoComplete="off"
          aria-label="Command bar"
        />
        <span className="hint">/ focus · enter run</span>
        <button onClick={() => void submit(input)} disabled={loading}>
          {loading ? "RUNNING" : "RUN"}
        </button>
      </div>

      <nav className="tabs">
        {tabs.map((t) => (
          <button
            key={t.key}
            className={view === t.key ? "tab active" : "tab"}
            onClick={() => void load(symbol, days, t.key)}
            disabled={loading}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {error && <div className="error">{error}</div>}

      <main className="main">
        <section className="chart-pane">
          {view === "markets" && (
            <MarketsPanel
              instruments={instruments}
              quotes={marketQuotes}
              missing={marketMissing}
              onSelect={(next) => void load(next, 365, "snapshot")}
            />
          )}

          {view === "snapshot" && (
            <>
              <div className="pane-head">
                <span className="sym">{quote?.symbol ?? bars?.symbol ?? "—"}</span>
                <span className="sym-name">{quote?.name ?? ""}</span>
                <span className="sym-price">
                  {shownLast !== undefined ? `₹${fmt(shownLast)}` : "—"}
                  {shownChange !== null && shownChange !== undefined && (
                    <span
                      className={shownChange >= 0 ? "up" : "down"}
                      style={{ marginLeft: 8, fontSize: 12 }}
                    >
                      {pct(shownChange)}
                      {live ? (live.is_live ? " live" : " last trade") : ""}
                    </span>
                  )}
                </span>
                <div className="range-toggle">
                  <button
                    className={chartMode === "eod" ? "active" : ""}
                    onClick={() => setChartMode("eod")}
                  >
                    EOD
                  </button>
                  <button
                    className={chartMode === "1d" ? "active" : ""}
                    onClick={() => setChartMode("1d")}
                  >
                    1D
                  </button>
                </div>
              </div>
              {chartMode === "1d" && !intraday ? (
                <div className="empty">{loading ? "LOADING…" : "INTRADAY UNAVAILABLE"}</div>
              ) : chartBars.length > 0 ? (
                <PriceChart bars={chartBars} />
              ) : (
                <div className="empty">{loading ? "LOADING…" : "NO SERIES"}</div>
              )}
            </>
          )}

          {view === "backtest" && (
            <div className="bt-layout">
              <div className="bt-chart-col">
                <div className="pane-head">
                  <span className="sym">{quote?.symbol ?? bars?.symbol ?? "—"}</span>
                  <span className="sym-name">{quote?.name ?? ""}</span>
                  <span className="sym-price">{shownLast !== undefined ? `₹${fmt(shownLast)}` : "—"}</span>
                </div>
                {bars && bars.bars.length > 0 ? (
                  <PriceChart bars={dailyBars} />
                ) : (
                  <div className="empty">{loading ? "LOADING…" : "NO SERIES"}</div>
                )}
              </div>
              {backtest ? (
                <BacktestPanel payload={backtest} />
              ) : (
                <div className="empty">{loading ? "RUNNING WALK-FORWARD…" : "NO BACKTEST"}</div>
              )}
            </div>
          )}

          {view === "regime" && (regime ? <RegimePanel regime={regime} /> : <div className="empty">NO REGIME MODEL</div>)}
          {view === "news" && (sentiment ? <NewsPanel sentiment={sentiment} /> : <div className="empty">NO NEWS DATA</div>)}
          {view === "memo" && (memo ? <MemoPanel memo={memo} /> : <div className="empty">NO MEMO</div>)}
          {view === "risk" && (risk ? <RiskPanel risk={risk} /> : <div className="empty">NO PORTFOLIO</div>)}
        </section>

        <aside className="side">
          {agent ? (
            <div className="section">
              <h2>Agent · {agent.tool_calls.map((t) => t.tool).join(" → ") || "no tool"}</h2>
              {agent.refused ? (
                <div className="refusal">{agent.refusal_reason}</div>
              ) : (
                <div className="answer">{agent.answer}</div>
              )}
              <div className={`audit ${agent.citation_report.ok ? "good" : "bad"}`}>
                {agent.citation_report.ok
                  ? `✓ ${agent.citation_report.checked_claims} claims grounded · ${agent.citation_report.resolved_ids} citations resolved`
                  : `✗ ${agent.citation_report.failures.length} citation failure(s)`}
              </div>
            </div>
          ) : view === "markets" ? (
            <div className="section">
              <h2>Universe</h2>
              <div className="kv-list">
                <div className="kv-row">
                  <span>instruments</span>
                  <span className="mono">{instruments.length}</span>
                </div>
                <div className="kv-row">
                  <span>with quotes</span>
                  <span className="mono">{Object.keys(marketQuotes).length}</span>
                </div>
                <div className="kv-row">
                  <span>unavailable</span>
                  <span className="mono">{marketMissing.length}</span>
                </div>
              </div>
              <div className="caveat">
                Click a row to open its snapshot. Use the filter above the table.
              </div>
            </div>
          ) : view === "risk" && risk ? (
            <div className="section">
              <h2>Weights</h2>
              <div className="kv-list">
                {Object.entries(risk.weights).map(([sym, w]) => (
                  <div key={sym} className="kv-row">
                    <span>{sym}</span>
                    <span className="mono">{(w * 100).toFixed(2)}%</span>
                  </div>
                ))}
                <div className="kv-row">
                  <span>cash</span>
                  <span className="mono">{(risk.cash_weight * 100).toFixed(2)}%</span>
                </div>
              </div>
            </div>
          ) : (
            <div className="section">
              <h2>Snapshot</h2>
              <dl className="kv">
                <dt>{live?.is_live ? "live" : "last trade"}</dt>
                <dd>{live ? fmt(live.last) : liveError ? "offline" : "—"}</dd>
                <dt>live change</dt>
                <dd className={(live?.change_pct ?? 0) >= 0 ? "up" : "down"}>
                  {live?.change_pct !== null && live?.change_pct !== undefined
                    ? pct(live.change_pct)
                    : "—"}
                </dd>
                <dt>live at</dt>
                <dd>{live ? istTime(live.timestamp) : "—"}</dd>
                <dt>EOD close</dt>
                <dd>{fmt(quote?.last)}</dd>
                <dt>1 session</dt>
                <dd className={(quote?.return_1d ?? 0) >= 0 ? "up" : "down"}>{pct(quote?.return_1d)}</dd>
                <dt>20 sessions</dt>
                <dd className={(quote?.return_20d ?? 0) >= 0 ? "up" : "down"}>{pct(quote?.return_20d)}</dd>
                <dt>vol (20d, ann.)</dt>
                <dd>
                  {quote?.vol_20d_annualised ? `${(quote.vol_20d_annualised * 100).toFixed(2)}%` : "—"}
                </dd>
                <dt>max drawdown (1y)</dt>
                <dd>{quote?.max_drawdown_1y ? `${(quote.max_drawdown_1y * 100).toFixed(2)}%` : "—"}</dd>
                <dt>volume</dt>
                <dd>{quote ? quote.volume.toLocaleString("en-IN") : "—"}</dd>
                <dt>RSI (14)</dt>
                <dd>{quote?.technical?.rsi_14?.toFixed(1) ?? "—"}</dd>
                <dt>MACD hist</dt>
                <dd>{quote?.technical?.macd_histogram?.toFixed(2) ?? "—"}</dd>
                <dt>ATR (14)</dt>
                <dd>
                  {quote?.technical?.atr_14_pct !== null && quote?.technical?.atr_14_pct !== undefined
                    ? `${(quote.technical.atr_14_pct * 100).toFixed(2)}%`
                    : "—"}
                </dd>
                <dt>Bollinger %B</dt>
                <dd>{quote?.technical?.bollinger_percent_b?.toFixed(2) ?? "—"}</dd>
                <dt>volume z (20d)</dt>
                <dd>{quote?.technical?.volume_z_20?.toFixed(2) ?? "—"}</dd>
                <dt>sector</dt>
                <dd>{quote?.sector ?? "—"}</dd>
                <dt>bars</dt>
                <dd>{bars?.count ?? "—"}</dd>
              </dl>
            </div>
          )}

          <div className="section">
            <h2>Data quality</h2>
            <div className="flags">
              {quality.length === 0 && <span className="flag">no evidence</span>}
              {quality.map((q) => (
                <span
                  key={q}
                  className={`flag ${q === "VALID" ? "ok" : q === "STALE_SOURCE" ? "bad" : "warn"}`}
                >
                  {q}
                </span>
              ))}
            </div>
          </div>

          <div className="section">
            <h2>Limitations</h2>
            {(prov?.limitations ?? ["no provenance yet"]).map((l, i) => (
              <div className="caveat" key={i}>
                {l}
              </div>
            ))}
          </div>

          <div className="section">
            <h2>Try</h2>
            <div className="caveat">RELIANCE live</div>
            <div className="caveat">RELIANCE backtest 2y</div>
            <div className="caveat">INFY chart 6m</div>
            <div className="caveat">NIFTY50 regime</div>
            <div className="caveat">RELIANCE news</div>
            <div className="caveat">TCS memo</div>
            <div className="caveat">portfolio</div>
            <div className="caveat">how volatile has SBIN been lately</div>
          </div>
        </aside>
      </main>

      <footer className="evidence">
        <span>
          {evidence.length} record{evidence.length === 1 ? "" : "s"}
        </span>
        <span className="sep">|</span>
        {prov && <span>as_of {istTime(prov.as_of)}</span>}
        <span className="sep">|</span>
        <span>fetched {prov ? istTime(prov.fetched_at) : "—"}</span>
        <span className="sep">|</span>
        {evidence.map((e) => (
          <span key={e.id} className="id">
            {e.id}
          </span>
        ))}
      </footer>
    </div>
  );
}
