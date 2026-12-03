"""Skeaberg Terminal — Streamlit research dashboard.

This is the deployable app for Streamlit Community Cloud. It imports the same
services as the FastAPI/Next.js terminal: one implementation of every market fact,
one evidence envelope, one set of limitations.

Local checkout: uses the official NSE EOD store when present.
Streamlit Cloud: no data/ directory is committed, so it defaults to Yahoo history
and the live overlay. No synthetic prices are shown.
"""

from __future__ import annotations

import hmac
import html
import os
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
IST = ZoneInfo("Asia/Kolkata")

# Decide the source before importing settings/services.
if not (DATA_DIR / "processed" / "bars").exists() and not (
    DATA_DIR / "processed" / "bars_yfinance"
).exists():
    os.environ.setdefault("SKEABERG_PROVIDER", "yfinance")
try:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "processed").mkdir(exist_ok=True)
    probe = DATA_DIR / "processed" / ".write-test"
    probe.write_text("ok")
    probe.unlink()
except OSError:
    DATA_DIR = Path("/tmp/skeaberg-data")
    (DATA_DIR / "reference").mkdir(parents=True, exist_ok=True)
    for ref in (ROOT / "data" / "reference").glob("*"):
        shutil.copy2(ref, DATA_DIR / "reference" / ref.name)
os.environ.setdefault("SKEABERG_DATA_DIR", str(DATA_DIR))

st.set_page_config(
    page_title="Skeaberg Terminal",
    layout="wide",
    initial_sidebar_state="collapsed",
)

CSS = (ROOT / "assets" / "skeaberg.css").read_text()
st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)

VIEWS = {
    "Markets": "markets",
    "Snapshot": "snapshot",
    "Regime": "regime",
    "News": "news",
    "Portfolio": "portfolio",
    "Backtest": "backtest",
    "Memo": "memo",
}


# --------------------------------------------------------------------------- data
@st.cache_resource(show_spinner=False)
def service():
    from backend.services.market import MarketService

    return MarketService()


@st.cache_data(ttl=3600, show_spinner=False)
def universe_rows():
    from backend.data import universe

    return [
        {
            "symbol": entry.symbol,
            "name": entry.name,
            "sector": entry.sector,
            "is_index": entry.is_index,
        }
        for entry in universe.UNIVERSE
    ]


@st.cache_data(ttl=300, show_spinner=False)
def quotes(symbols: tuple[str, ...]):
    evidence, missing = service().quotes(list(symbols))
    return {e.data["symbol"]: e.data for e in evidence}, missing


@st.cache_data(ttl=300, show_spinner=False)
def single_quote(symbol: str):
    return service().quote(symbol).data


@st.cache_data(ttl=600, show_spinner=False)
def bars(symbol: str, days: int):
    end = date.today()
    return service().bars(
        symbol, end - timedelta(days=days), end, adjust="adjusted"
    ).data


@st.cache_data(ttl=30, show_spinner=False)
def live_quote(symbol: str):
    try:
        return service().live_quote(symbol).data, None
    except Exception as exc:  # noqa: BLE001 - rendered as an empty/error state
        return None, str(exc)


@st.cache_data(ttl=900, show_spinner=False)
def regime(symbol: str):
    from backend.regime.service import RegimeService

    try:
        return RegimeService(service()).infer(symbol).data, None
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)


@st.cache_data(ttl=300, show_spinner=False)
def sentiment(symbol: str):
    from backend.sentiment.service import NewsService

    try:
        return NewsService().sentiment(symbol).data, None
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)


@st.cache_data(ttl=300, show_spinner=False)
def memo(symbol: str):
    from backend.evidence.envelope import envelope  # noqa: F401
    from backend.tools.catalog import call_tool

    try:
        return call_tool("get_research_memo", {"symbol": symbol}, service())["data"], None
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)


@st.cache_data(ttl=300, show_spinner=False)
def backtest(symbol: str, strategy: str, cost_bps: float, slippage_bps: float, years: int):
    from backend.tools.catalog import call_tool

    end = date.today()
    start = end - timedelta(days=365 * years)
    try:
        return (
            call_tool(
                "run_backtest",
                {
                    "symbol": symbol,
                    "strategy": strategy,
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "cost_bps": cost_bps,
                    "slippage_bps": slippage_bps,
                    "walk_forward": True,
                    "folds": 3,
                },
                service(),
            )["data"],
            None,
        )
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)


@st.cache_data(ttl=300, show_spinner=False)
def portfolio_risk(holdings_csv: str, cash: float, benchmark: str):
    from backend.tools.catalog import call_tool

    try:
        return (
            call_tool(
                "get_portfolio_risk",
                {
                    "holdings": holdings_csv,
                    "cash": cash,
                    "benchmark": benchmark,
                    "as_of": date.today().isoformat(),
                },
                service(),
            )["data"],
            None,
        )
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)


def warm_quotes(symbols: tuple[str, ...]) -> tuple[int, list[str]]:
    """Fetch history for symbols with no local series. Explicit, never silent."""
    svc = service()
    progress = st.progress(0.0, text="Loading market history")
    loaded = 0
    failed: list[str] = []
    for index, symbol in enumerate(symbols, 1):
        try:
            svc.quote(symbol)
            loaded += 1
        except Exception:  # noqa: BLE001 - report per symbol, keep going
            failed.append(symbol)
        progress.progress(index / len(symbols), text=f"Loaded {index} of {len(symbols)}")
    progress.empty()
    st.cache_data.clear()
    return loaded, failed


def ingest_feeds() -> tuple[int, int]:
    from backend.sentiment.service import NewsService
    from scripts.ingest_news import FEEDS_FILE, load_feeds

    news = NewsService()
    feeds = load_feeds(FEEDS_FILE)
    added = duplicates = 0
    progress = st.progress(0.0, text="Reading permitted RSS feeds")
    for index, (publisher, url) in enumerate(feeds, 1):
        try:
            result = news.ingest_url(url, publisher)
            added += result["new"]
            duplicates += result["duplicates"]
        except Exception:  # noqa: BLE001 - a dead feed must not stop the run
            pass
        progress.progress(index / max(len(feeds), 1), text=f"Feed {index} of {len(feeds)}")
    progress.empty()
    st.cache_data.clear()
    return added, duplicates


# ------------------------------------------------------------------------ display
def esc(value) -> str:
    return html.escape("" if value is None else str(value))


def num(value, digits: int = 2) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "—"
    try:
        return f"{float(value):,.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def pct(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "—"
    try:
        return f"{float(value) * 100:+.2f}%"
    except (TypeError, ValueError):
        return "—"


def pct_abs(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "—"
    try:
        return f"{float(value) * 100:.2f}%"
    except (TypeError, ValueError):
        return "—"


def link(view: str, symbol: str | None = None) -> str:
    params = {"view": view}
    if symbol:
        params["symbol"] = symbol
    return "?" + urlencode(params)


def reading(label: str, value: str, note: str = "", tone: str = "") -> str:
    return (
        f'<div class="sk-reading"><span class="sk-reading-label">{esc(label)}</span>'
        f'<span class="sk-reading-value {tone}">{esc(value)}</span>'
        f'<span class="sk-reading-note">{esc(note)}</span></div>'
    )


def readings(items: list[tuple[str, str, str, str]]) -> str:
    return '<div class="sk-readings">' + "".join(
        reading(label, value, note, tone) for label, value, note, tone in items
    ) + "</div>"


def bars_html(items: list[tuple[str, float | None, bool]]) -> str:
    rows = []
    for label, value, current in items:
        width = 0.0 if value is None else max(0.0, min(1.0, float(value))) * 100
        rows.append(
            f'<div class="sk-bar-row"><span class="sk-bar-label">{esc(label)}</span>'
            f'<div class="sk-bar-track"><div class="sk-bar-fill{" current" if current else ""}" '
            f'style="width:{width:.1f}%"></div></div>'
            f'<span class="sk-bar-value">{pct_abs(value) if value is not None else "—"}</span></div>'
        )
    return '<div class="sk-bars">' + "".join(rows) + "</div>"


def line_chart(labels: list[str], values: list[float], aria: str, digits: int = 0) -> str:
    if len(values) < 2:
        return ""
    width, height = 960, 260
    left, right, top, bottom = 58, 18, 18, 30
    low, high = min(values), max(values)
    if low == high:
        low -= 1
        high += 1
    pad = (high - low) * 0.08
    low -= pad
    high += pad

    def x(index: int) -> float:
        return left + index * (width - left - right) / (len(values) - 1)

    def y(value: float) -> float:
        return top + (high - value) * (height - top - bottom) / (high - low)

    path = " ".join(
        f"{'M' if i == 0 else 'L'}{x(i):.2f},{y(v):.2f}" for i, v in enumerate(values)
    )
    grid = []
    for step in range(5):
        value = high - (high - low) * step / 4
        ypos = y(value)
        grid.append(
            f'<line class="sk-chart-grid" x1="{left}" y1="{ypos:.2f}" x2="{width - right}" y2="{ypos:.2f}" />'
            f'<text class="sk-chart-label" x="{left - 8}" y="{ypos + 3:.2f}" text-anchor="end">{value:,.{digits}f}</text>'
        )
    xlabels = []
    marks = [0, len(values) // 2, len(values) - 1]
    for index in marks:
        anchor = "start" if index == 0 else "end" if index == len(values) - 1 else "middle"
        xpos = x(index)
        xlabels.append(
            f'<text class="sk-chart-label" x="{xpos:.2f}" y="{height - 6}" text-anchor="{anchor}">{esc(labels[index])}</text>'
        )
    return (
        f'<svg class="sk-chart" viewBox="0 0 {width} {height}" role="img" aria-label="{esc(aria)}">'
        + "".join(grid)
        + f'<path class="sk-chart-line" d="{path}" />'
        + f'<line class="sk-chart-axis" x1="{left}" y1="{height - bottom}" x2="{width - right}" y2="{height - bottom}" />'
        + "".join(xlabels)
        + "</svg>"
    )


def topbar() -> None:
    from backend.core.config import settings

    now = datetime.now(IST).strftime("%H:%M IST")
    source = settings().provider
    live = settings().live_provider
    source_label = {
        "nse_bhavcopy": "NSE bhavcopy",
        "yfinance": "Yahoo history",
        "synthetic": "Synthetic",
    }.get(source, source.replace("_", " "))
    live_label = {
        "yfinance": "Yahoo live",
        "indian_stock_api": "Indian Stock API",
        "none": "Live off",
    }.get(live, live.replace("_", " "))
    st.markdown(
        '<div class="sk-topbar">'
        f'<a class="sk-brand" href="{link("markets")}">Skeaberg<span> / terminal</span></a>'
        '<div class="sk-topbar-meta">'
        f'<span>{esc(source_label)}</span>'
        f'<span class="sk-source">{esc(live_label)}</span>'
        "</div>"
        f'<span class="sk-clock">{now}</span>'
        "</div>",
        unsafe_allow_html=True,
    )


def empty_state(title: str, body: str, action: str | None = None) -> bool:
    st.markdown(
        f'<div class="sk-empty"><h3>{esc(title)}</h3><p>{esc(body)}</p></div>',
        unsafe_allow_html=True,
    )
    return st.button(action, type="primary") if action else False


def symbol_picker(default: str = "NIFTY50") -> tuple[str, list[dict]]:
    rows = universe_rows()
    symbols = [row["symbol"] for row in rows]
    by_symbol = {row["symbol"]: row for row in rows}
    current = st.query_params.get("symbol", default)
    if current not in symbols:
        current = default if default in symbols else symbols[0]
    selected = st.selectbox(
        "Instrument",
        symbols,
        index=symbols.index(current),
        key=f"symbol-{current}",
        format_func=lambda value: f"{value}  {by_symbol[value]['name']}",
    )
    if selected != current:
        st.query_params["symbol"] = selected
        st.rerun()
    return selected, rows


# -------------------------------------------------------------------------- views
def view_markets() -> None:
    rows = universe_rows()
    symbols = tuple(row["symbol"] for row in rows)
    with st.spinner("Reading market table"):
        quote_map, missing = quotes(symbols)

    st.markdown(
        '<div class="sk-view-head"><div><h1>Market</h1>'
        "<p>NSE/BSE instruments, last close, one-session move and twenty-day volatility.</p></div></div>",
        unsafe_allow_html=True,
    )

    if not quote_map:
        if empty_state(
            "No local prices yet",
            "This deployment has no stored EOD series. Load history from the configured provider; "
            "the app will not show synthetic prices.",
            "Load market history",
        ):
            with st.spinner("Fetching history"):
                loaded, failed = warm_quotes(symbols)
            st.toast(f"Loaded {loaded} instruments. {len(failed)} unavailable.")
            st.rerun()
        st.stop()

    nifty = quote_map.get("NIFTY50")
    advancers = sum(1 for q in quote_map.values() if (q.get("return_1d") or 0) > 0)
    decliners = sum(1 for q in quote_map.values() if (q.get("return_1d") or 0) < 0)
    if nifty:
        st.markdown(
            '<div class="sk-tape">'
            '<div class="sk-tape-reading">'
            '<span class="sk-tape-label">NIFTY 50</span>'
            f'<span class="sk-tape-value">{num(nifty["last"])}</span>'
            f'<span class="sk-tape-change {"up" if (nifty.get("return_1d") or 0) >= 0 else "down"}">'
            f'{pct(nifty.get("return_1d"))} on the session</span>'
            "</div>"
            '<div class="sk-tape-side">'
            f'<div class="sk-stat"><span class="sk-stat-label">Advancers</span><span class="sk-stat-value">{advancers}</span></div>'
            f'<div class="sk-stat"><span class="sk-stat-label">Decliners</span><span class="sk-stat-value">{decliners}</span></div>'
            "</div></div>",
            unsafe_allow_html=True,
        )

    left, right = st.columns([2, 1])
    with left:
        query = st.text_input(
            "Filter instruments",
            value=st.query_params.get("q", ""),
            placeholder="Symbol, company or sector",
        )
        if query != st.query_params.get("q", ""):
            st.query_params["q"] = query
    with right:
        sectors = sorted({row["sector"] for row in rows})
        sector = st.selectbox("Sector", ["All sectors", *sectors])

    filtered = []
    q = query.strip().lower()
    for row in rows:
        if sector != "All sectors" and row["sector"] != sector:
            continue
        if q and q not in row["symbol"].lower() and q not in row["name"].lower() and q not in row["sector"].lower():
            continue
        filtered.append(row)
    filtered.sort(key=lambda row: row["symbol"])

    body = []
    for row in filtered:
        quote = quote_map.get(row["symbol"])
        change = quote.get("return_1d") if quote else None
        tone = "up" if (change or 0) >= 0 else "down"
        body.append(
            "<tr>"
            f'<td class="symbol"><a href="{link("snapshot", row["symbol"])}">{esc(row["symbol"])}</a></td>'
            f'<td class="company">{esc(row["name"])}</td>'
            f'<td class="sector" data-label="Sector">{esc(row["sector"])}</td>'
            f'<td class="num" data-label="Last">{num(quote["last"]) if quote else "—"}</td>'
            f'<td class="num {tone if quote else ""}" data-label="1 day">{pct(change) if quote else "—"}</td>'
            f'<td class="num" data-label="20 days">{pct(quote.get("return_20d")) if quote else "—"}</td>'
            f'<td class="num" data-label="Volatility">{pct_abs(quote.get("vol_20d_annualised")) if quote else "—"}</td>'
            "</tr>"
        )
    st.markdown(
        '<table class="sk-table sk-table--market"><thead><tr>'
        "<th>Symbol</th><th>Company</th><th>Sector</th><th class=\"num\">Last</th>"
        "<th class=\"num\">1 day</th><th class=\"num\">20 days</th><th class=\"num\">Volatility</th>"
        "</tr></thead><tbody>"
        + "".join(body)
        + "</tbody></table>",
        unsafe_allow_html=True,
    )
    if missing:
        st.markdown(
            f'<p class="sk-note">No local series: {esc(", ".join(missing[:8]))}'
            f'{"…" if len(missing) > 8 else ""}. '
            "Use Snapshot to fetch one instrument on demand.</p>",
            unsafe_allow_html=True,
        )
        if len(missing) > 3 and st.button(f"Load the remaining {len(missing)} instruments"):
            with st.spinner("Fetching history"):
                loaded, failed = warm_quotes(tuple(missing))
            st.toast(f"Loaded {loaded} instruments. {len(failed)} unavailable.")
            st.rerun()
    st.markdown(
        '<p class="sk-note">Prices are end-of-day evidence records, not live ticks. '
        "Use Snapshot for the live overlay and its timestamp.</p>",
        unsafe_allow_html=True,
    )


def view_snapshot() -> None:
    symbol, _ = symbol_picker()
    windows = {"6 months": 180, "1 year": 365, "2 years": 730}
    window = st.selectbox("Window", list(windows), index=1)
    days = windows[window]
    try:
        data = bars(symbol, days)
    except Exception as exc:  # noqa: BLE001
        st.markdown(f'<div class="sk-error">{esc(exc)}</div>', unsafe_allow_html=True)
        return
    try:
        quote = single_quote(symbol)
    except Exception:  # noqa: BLE001
        quote = None
    live, live_error = live_quote(symbol)

    st.markdown(
        f'<div class="sk-view-head"><div><h1>{esc(symbol)}</h1>'
        f'<p>{esc(data.get("start", ""))} to {esc(data.get("end", ""))}. Adjusted price series.</p>'
        "</div></div>",
        unsafe_allow_html=True,
    )

    if live:
        label = "Last trade" if not live.get("is_live") else "Live"
        last = num(live["last"])
        change = pct(live.get("change_pct"))
        note = f"{label} at {live.get('timestamp', '')[:16].replace('T', ' ')} IST"
        tone = "up" if (live.get("change_pct") or 0) >= 0 else "down"
    elif quote:
        last = num(quote["last"])
        change = pct(quote.get("return_1d"))
        note = f"EOD close {quote.get('date', '')}"
        tone = "up" if (quote.get("return_1d") or 0) >= 0 else "down"
    else:
        last, change, note, tone = "—", "—", "No quote available", ""

    st.markdown(
        '<div class="sk-tape"><div class="sk-tape-reading">'
        f'<span class="sk-tape-label">Last price</span><span class="sk-tape-value">{last}</span>'
        f'<span class="sk-tape-change {tone}">{change}</span>'
        f'<span class="sk-reading-note">{esc(note)}</span></div>'
        "</div>",
        unsafe_allow_html=True,
    )

    items = [
        ("1 day", pct(quote.get("return_1d")) if quote else "—", "EOD session change", "up" if (quote or {}).get("return_1d", 0) >= 0 else "down"),
        ("20 days", pct(quote.get("return_20d")) if quote else "—", "EOD trailing month", "up" if (quote or {}).get("return_20d", 0) >= 0 else "down"),
        ("Volatility", pct_abs(quote.get("vol_20d_annualised")) if quote else "—", "20d annualised", ""),
        ("Drawdown", pct(quote.get("max_drawdown_1y")) if quote else "—", "trailing year", "down"),
    ]
    if quote and quote.get("technical"):
        tech = quote["technical"]
        items += [
            ("RSI", num(tech.get("rsi_14"), 1), "14 sessions", ""),
            ("ATR", pct_abs(tech.get("atr_14_pct")), "14 sessions, share of close", ""),
            ("MACD", num(tech.get("macd_histogram"), 2), "histogram", ""),
            ("Bollinger", num(tech.get("bollinger_percent_b"), 2), "%B, 20 sessions", ""),
        ]
    st.markdown(readings(items), unsafe_allow_html=True)

    chart = line_chart(
        [bar["date"] for bar in data.get("bars", [])],
        [bar["close"] for bar in data.get("bars", [])],
        f"{symbol} adjusted close over {window}",
    )
    st.markdown(chart, unsafe_allow_html=True)

    with st.expander("Data record"):
        st.write(
            {
                "symbol": data.get("symbol"),
                "start": data.get("start"),
                "end": data.get("end"),
                "count": data.get("count"),
                "adjust": data.get("adjust"),
                "actions_applied": data.get("actions_applied"),
            }
        )
        if live_error:
            st.caption(f"Live overlay unavailable: {live_error}")
        st.caption(
            "Adjusted bars are derived from raw evidence for display. "
            "Live data is an unofficial overlay and may be delayed; it is not exchange-grade."
        )


def view_regime() -> None:
    symbol, _ = symbol_picker(default="NIFTY50")
    data, error = regime(symbol)
    if error or not data:
        empty_state("No regime evidence", error or "No model could be produced for this instrument.")
        return

    probs = data.get("probabilities", {})
    current = str(data.get("state_id"))
    top = max(probs.values()) if probs else None
    st.markdown(
        f'<div class="sk-view-head"><div><h1>{esc(symbol)} regime</h1>'
        f'<p>{esc(data.get("as_of", ""))}. Filtered forward posterior, not a forecast.</p></div></div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="sk-tape"><div class="sk-tape-reading">'
        f'<span class="sk-tape-label">Current state</span>'
        f'<span class="sk-tape-value">{esc(data.get("state_label", "—"))}</span>'
        f'<span class="sk-tape-change">{pct_abs(top)} filtered probability</span>'
        f'<span class="sk-reading-note">Model {esc(data.get("model_id", ""))}</span>'
        "</div></div>",
        unsafe_allow_html=True,
    )

    ordered = sorted(probs.items(), key=lambda item: item[0])
    st.markdown(
        bars_html(
            [
                (
                    data.get("states", [{}])[int(key)].get("label", f"State {key}")
                    if int(key) < len(data.get("states", []))
                    else f"State {key}",
                    value,
                    key == current,
                )
                for key, value in ordered
            ]
        ),
        unsafe_allow_html=True,
    )

    st.markdown("### Transition row")
    transition = data.get("transition_probabilities", {})
    st.markdown(
        bars_html([(f"To state {key}", value, key == current) for key, value in sorted(transition.items())]),
        unsafe_allow_html=True,
    )

    st.markdown("### State profile")
    rows = [
        (
            state.get("label", ""),
            num(state.get("mean_log_return"), 4),
            pct_abs(state.get("mean_vol_20")),
        )
        for state in data.get("states", [])
    ]
    st.markdown(
        '<table class="sk-table"><thead><tr><th>Label</th>'
        '<th class="num">Mean log return</th><th class="num">Mean volatility</th>'
        "</tr></thead><tbody>"
        + "".join(
            f'<tr><td>{esc(label)}</td><td class="num">{ret}</td><td class="num">{vol}</td></tr>'
            for label, ret, vol in rows
        )
        + "</tbody></table>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<p class="sk-note">Training window {esc(data.get("training_window", {}).get("start", ""))} '
        f'to {esc(data.get("training_window", {}).get("end", ""))}. '
        "State ids are arbitrary and can permute when the model is refitted.</p>",
        unsafe_allow_html=True,
    )


def view_news() -> None:
    symbol, _ = symbol_picker()
    data, error = sentiment(symbol)
    if error:
        st.markdown(f'<div class="sk-error">{esc(error)}</div>', unsafe_allow_html=True)
        return
    if not data or not data.get("article_count"):
        if empty_state(
            "No articles linked yet",
            "The news pipeline has not ingested a story for this instrument. "
            "Fetch the permitted feeds in config/feeds.txt; nothing is invented.",
            "Fetch configured feeds",
        ):
            with st.spinner("Ingesting permitted RSS feeds"):
                added, duplicates = ingest_feeds()
            st.toast(f"{added} new articles, {duplicates} duplicates.")
            st.rerun()
        return

    score = data.get("score") or 0.0
    st.markdown(
        f'<div class="sk-view-head"><div><h1>{esc(symbol)} news</h1>'
        f'<p>{esc(data.get("start", ""))} to {esc(data.get("end", ""))}. '
        f'Scorer {esc(data.get("model_version", ""))}.</p></div></div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        readings(
            [
                ("Sentiment", f"{score:+.2f}", "weighted, -1 to +1", "up" if score >= 0 else "down"),
                ("Articles", str(data.get("article_count", 0)), "in the window", ""),
                ("Effective sample", num(data.get("effective_n"), 2), "after weighting", ""),
                ("Uncertain", pct_abs(data.get("uncertain_share")), "share of classifications", ""),
            ]
        ),
        unsafe_allow_html=True,
    )
    rows = []
    for article in data.get("top_articles", []):
        rows.append(
            "<tr>"
            f'<td><a href="{esc(article.get("url", "#"))}" target="_blank" rel="noopener">{esc(article.get("title", ""))}</a></td>'
            f'<td>{esc(article.get("publisher", ""))}</td>'
            f'<td>{esc(str(article.get("published_at", ""))[:10])}</td>'
            f'<td>{esc(article.get("label", ""))}</td>'
            f'<td class="num">{num(article.get("directional"), 3)}</td>'
            "</tr>"
        )
    st.markdown(
        '<table class="sk-table"><thead><tr><th>Headline</th><th>Publisher</th>'
        '<th>Published</th><th>Label</th><th class="num">Directional</th>'
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>",
        unsafe_allow_html=True,
    )
    st.markdown(
        '<p class="sk-note">Sentiment is evidence, not expected return. '
        "The aggregate carries an effective sample and dispersion so agreement is not mistaken for confidence.</p>",
        unsafe_allow_html=True,
    )


def view_portfolio() -> None:
    sample = "symbol,quantity,avg_cost\nRELIANCE,50,2400\nHDFCBANK,80,1500\nINFY,60,1600\nITC,200,420\n"
    st.markdown(
        '<div class="sk-view-head"><div><h1>Portfolio</h1>'
        "<p>Concentration, beta, drawdown, historical VaR and stress assumptions. "
        "Sample quantities, real market prices.</p></div></div>",
        unsafe_allow_html=True,
    )
    with st.form("portfolio-form"):
        holdings = st.text_area("Holdings CSV", value=st.session_state.get("holdings", sample), height=165)
        left, mid, right = st.columns(3)
        cash = left.number_input("Cash (INR)", min_value=0.0, value=0.0, step=1000.0)
        benchmark = mid.selectbox("Benchmark", ["NIFTY50", "NIFTYBANK", "NIFTYIT"])
        right.markdown("<div style='height:1.65rem'></div>", unsafe_allow_html=True)
        submitted = st.form_submit_button("Analyse portfolio", type="primary")
    if submitted:
        st.session_state["holdings"] = holdings

    data, error = portfolio_risk(holdings, cash, benchmark)
    if error or not data:
        st.markdown(f'<div class="sk-error">{esc(error or "No portfolio result")}</div>', unsafe_allow_html=True)
        return
    st.markdown(
        readings(
            [
                ("Value", num(data.get("investable_value"), 0), "holdings plus cash", ""),
                ("Volatility", pct_abs(data.get("ann_volatility")), "annualised", ""),
                ("Sharpe", num(data.get("sharpe")), "zero risk-free", ""),
                ("Drawdown", pct(data.get("max_drawdown")), "maximum", "down"),
                ("VaR 95", pct_abs(data.get("var_95_daily")), "historical, daily", "down"),
                ("CVaR 95", pct_abs(data.get("cvar_95_daily")), "tail mean, daily", "down"),
                ("Beta", num(data.get("beta_vs_benchmark")), f"vs {data.get('benchmark')}", ""),
                ("Top five", pct_abs(data.get("top5_share")), "share of value", ""),
            ]
        ),
        unsafe_allow_html=True,
    )
    st.markdown("### Sector exposure")
    st.markdown(
        bars_html(
            [(sector, value, False) for sector, value in data.get("sector_exposure", {}).items()]
        ),
        unsafe_allow_html=True,
    )
    st.markdown("### Holdings")
    rows = [
        (
            item.get("symbol", ""),
            num(item.get("quantity"), 0),
            num(item.get("price")),
            num(item.get("market_value"), 0),
            item.get("sector", ""),
        )
        for item in data.get("holdings", [])
    ]
    st.markdown(
        '<table class="sk-table"><thead><tr><th>Symbol</th><th class="num">Quantity</th>'
        '<th class="num">Price</th><th class="num">Value</th><th>Sector</th>'
        "</tr></thead><tbody>"
        + "".join(
            f'<tr><td class="symbol">{esc(row[0])}</td><td class="num">{row[1]}</td>'
            f'<td class="num">{row[2]}</td><td class="num">{row[3]}</td><td>{esc(row[4])}</td></tr>'
            for row in rows
        )
        + "</tbody></table>",
        unsafe_allow_html=True,
    )
    st.markdown("### Stress assumptions")
    st.markdown(
        '<table class="sk-table"><thead><tr><th>Scenario</th><th class="num">P&amp;L</th></tr></thead><tbody>'
        + "".join(
            f'<tr><td>{esc(name)}</td><td class="num">{num(value, 0)}</td></tr>'
            for name, value in data.get("stress_scenarios", {}).items()
        )
        + "</tbody></table>",
        unsafe_allow_html=True,
    )
    st.markdown(
        '<p class="sk-note">Weights are held constant (daily rebalance). VaR is historical and daily; '
        "it is not a maximum loss. Stress scenarios are assumptions, not forecasts.</p>",
        unsafe_allow_html=True,
    )


def view_backtest() -> None:
    rows = universe_rows()
    symbols = [row["symbol"] for row in rows]
    st.markdown(
        '<div class="sk-view-head"><div><h1>Backtest</h1>'
        "<p>Close signal, next-open fill, costs and slippage, anchored walk-forward. "
        "A single run is not evidence.</p></div></div>",
        unsafe_allow_html=True,
    )
    with st.form("backtest-form"):
        left, mid, right, last = st.columns(4)
        symbol = left.selectbox("Instrument", symbols, index=symbols.index("NIFTY50"))
        strategy = mid.selectbox("Strategy", ["sma_crossover", "momentum", "random"])
        years = right.selectbox("Window", [1, 2], index=1)
        cost = last.number_input("Costs (bps)", min_value=0.0, value=10.0, step=1.0)
        submitted = st.form_submit_button("Run walk-forward", type="primary")
    if not submitted and not st.session_state.get("bt_run"):
        empty_state(
            "No run yet",
            "Choose an instrument and strategy, then run the cost-aware walk-forward. "
            "A negative or inconclusive result is a valid research outcome.",
            None,
        )
        return
    if submitted:
        st.session_state["bt_run"] = True

    data, error = backtest(symbol, strategy, cost, 5.0, years)
    if error or not data:
        st.markdown(f'<div class="sk-error">{esc(error or "No backtest result")}</div>', unsafe_allow_html=True)
        return
    metrics = data.get("metrics", {})
    st.markdown(
        readings(
            [
                ("Verdict", str(data.get("verdict", "single_run")), "walk-forward", "down" if data.get("verdict") == "failed_oos" else ""),
                ("Total return", pct(metrics.get("total_return")), "net of costs", "up" if (metrics.get("total_return") or 0) >= 0 else "down"),
                ("Sharpe", num(metrics.get("sharpe")), "single run", ""),
                ("Drawdown", pct(metrics.get("max_drawdown")), "maximum", "down"),
                ("Trades", str(metrics.get("trades", 0)), "fills", ""),
            ]
        ),
        unsafe_allow_html=True,
    )
    chart = line_chart(
        [str(value) for value in data.get("dates", [])],
        [float(value) for value in data.get("equity", [])],
        f"{symbol} equity curve",
    )
    st.markdown(chart, unsafe_allow_html=True)

    folds = data.get("walk_forward", {}).get("folds", [])
    if folds:
        st.markdown("### Fold results")
        st.markdown(
            '<table class="sk-table"><thead><tr><th>Fold</th><th>Test window</th>'
            '<th class="num">Test return</th><th class="num">Test Sharpe</th>'
            "</tr></thead><tbody>"
            + "".join(
                f'<tr><td class="num">{row.get("fold")}</td><td>{esc(row.get("test"))}</td>'
                f'<td class="num">{pct(row.get("test_total_return"))}</td>'
                f'<td class="num">{num(row.get("test_sharpe"))}</td></tr>'
                for row in folds
            )
            + "</tbody></table>",
            unsafe_allow_html=True,
        )
    st.markdown(
        '<p class="sk-note">Costs and slippage are charged on the traded fraction. '
        "No taxes or exchange charges. The universe is current-constituent, so historical studies carry survivorship bias.</p>",
        unsafe_allow_html=True,
    )


def view_memo() -> None:
    symbol, _ = symbol_picker()
    data, error = memo(symbol)
    if error or not data:
        st.markdown(f'<div class="sk-error">{esc(error or "No memo")}</div>', unsafe_allow_html=True)
        return
    st.markdown(
        f'<div class="sk-view-head"><div><h1>{esc(symbol)} memo</h1>'
        f'<p>Status {esc(data.get("status", ""))}. Template-generated from evidence records.</p></div></div>',
        unsafe_allow_html=True,
    )
    left, right = st.columns([1, 1])
    left.download_button(
        "Download markdown",
        data.get("markdown", ""),
        file_name=f"{symbol}-memo-{data.get('as_of')}.md",
    )
    try:
        from backend.research.pdf import memo_to_pdf

        pdf = memo_to_pdf(data.get("markdown", ""))
        right.download_button(
            "Download PDF",
            pdf,
            file_name=f"{symbol}-memo-{data.get('as_of')}.pdf",
            mime="application/pdf",
        )
    except Exception as exc:  # noqa: BLE001
        right.caption(f"PDF unavailable: {exc}")

    st.markdown(data.get("markdown", ""))
    with st.expander("Evidence and limitations"):
        st.write(
            {
                "evidence_ids": data.get("evidence_ids", []),
                "disagreements": data.get("disagreements", []),
                "missing_evidence": data.get("missing_evidence", []),
            }
        )


# --------------------------------------------------------------------------- main
def main() -> None:
    password = ""
    try:
        password = st.secrets.get("password", "")
    except Exception:  # noqa: BLE001 - no secrets file in local checkouts
        password = ""
    if password and not st.session_state.get("auth_ok"):
        st.markdown(
            '<div class="sk-topbar"><span class="sk-brand">Skeaberg<span> / terminal</span></span></div>',
            unsafe_allow_html=True,
        )
        entered = st.text_input("Access code", type="password")
        if st.button("Enter", type="primary"):
            if hmac.compare_digest(entered, password):
                st.session_state["auth_ok"] = True
                st.rerun()
            else:
                st.error("That code does not match.")
        st.stop()

    topbar()
    current = st.query_params.get("view", "markets")
    if current not in VIEWS.values():
        current = "markets"
    default_label = next(label for label, key in VIEWS.items() if key == current)
    selected = st.segmented_control(
        "View",
        list(VIEWS),
        default=default_label,
        label_visibility="collapsed",
        key=f"nav-{current}",
    )
    if selected and VIEWS[selected] != current:
        st.query_params["view"] = VIEWS[selected]
        st.rerun()

    render = {
        "markets": view_markets,
        "snapshot": view_snapshot,
        "regime": view_regime,
        "news": view_news,
        "portfolio": view_portfolio,
        "backtest": view_backtest,
        "memo": view_memo,
    }[current]
    render()


if __name__ == "__main__":
    main()
