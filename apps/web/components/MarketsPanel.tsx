"use client";

import { useMemo, useState } from "react";

import type { Instrument, QuotePayload } from "@/lib/api";

type Props = {
  instruments: Instrument[];
  quotes: Record<string, QuotePayload>;
  missing: string[];
  onSelect: (symbol: string) => void;
};

function fmt(n: number | null | undefined, digits = 2): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return n.toLocaleString("en-IN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function pct(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return `${n >= 0 ? "+" : ""}${(n * 100).toFixed(2)}%`;
}

export function MarketsPanel({ instruments, quotes, missing, onSelect }: Props) {
  const [query, setQuery] = useState("");

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return instruments
      .filter(
        (row) =>
          !q ||
          row.symbol.toLowerCase().includes(q) ||
          row.name.toLowerCase().includes(q) ||
          row.sector.toLowerCase().includes(q),
      )
      .sort((a, b) => a.symbol.localeCompare(b.symbol));
  }, [instruments, query]);

  const withQuotes = rows.filter((row) => quotes[row.symbol]).length;

  return (
    <div className="markets">
      <div className="markets-head">
        <div>
          <div className="eyebrow">Market</div>
          <div className="muted mono">
            {instruments.length} instruments · {withQuotes} with quotes
            {missing.length > 0 ? ` · ${missing.length} unavailable` : ""}
          </div>
        </div>
        <input
          className="markets-search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Filter symbol, name or sector…"
          aria-label="Filter instruments"
          spellCheck={false}
        />
      </div>

      <div className="markets-table-wrap">
        <table className="markets-table">
          <thead>
            <tr>
              <th>SYMBOL</th>
              <th>NAME</th>
              <th>SECTOR</th>
              <th className="num">LAST</th>
              <th className="num">1D</th>
              <th className="num">20D</th>
              <th className="num">VOL 20D</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const quote = quotes[row.symbol];
              const change = quote?.return_1d;
              return (
                <tr key={row.symbol} onClick={() => onSelect(row.symbol)}>
                  <td className="symbol-cell">
                    {row.symbol}
                    {row.is_index && <span className="tag">INDEX</span>}
                  </td>
                  <td className="name-cell">{row.name}</td>
                  <td className="sector-cell">{row.sector}</td>
                  <td className="num">{quote ? fmt(quote.last) : "—"}</td>
                  <td
                    className={`num ${
                      change === undefined || change === null
                        ? ""
                        : change >= 0
                          ? "up"
                          : "down"
                    }`}
                  >
                    {pct(change)}
                  </td>
                  <td className={`num ${(quote?.return_20d ?? 0) >= 0 ? "up" : "down"}`}>
                    {pct(quote?.return_20d)}
                  </td>
                  <td className="num">
                    {quote?.vol_20d_annualised
                      ? `${(quote.vol_20d_annualised * 100).toFixed(1)}%`
                      : "—"}
                  </td>
                </tr>
              );
            })}
            {rows.length === 0 && (
              <tr>
                <td colSpan={7} className="empty-cell">
                  No instruments match “{query}”.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
