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
    fundamentals_src = ROOT / "data" / "fundamentals"
    if fundamentals_src.exists():
        shutil.copytree(fundamentals_src, DATA_DIR / "fundamentals", dirs_exist_ok=True)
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
    "Research": "research",
    "Regime": "regime",
    "News": "news",
    "Portfolio": "portfolio",
    "Backtest": "backtest",
    "Memo": "memo",
}

CHIP_TONE = {"positive": "ok", "negative": "bad", "neutral": "muted"}
VERDICTS = {
    "positive_oos": "Passed out of sample",
    "failed_oos": "Failed out of sample",
    "inconclusive": "Inconclusive",
    "single_run": "Single run only",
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


@st.cache_data(ttl=3600, show_spinner=False)
def fundamentals_coverage():
    from backend.fundamentals.service import FundamentalsService

    try:
        return FundamentalsService().covered(), None
    except Exception as exc:  # noqa: BLE001 - an invalid dataset is shown, not hidden
        return [], str(exc)


@st.cache_data(ttl=300, show_spinner=False)
def fundamental_brief(symbol: str):
    from backend.tools.catalog import call_tool

    try:
        return call_tool("get_fundamental_brief", {"symbol": symbol}, service())["data"], None
    except Exception as exc:  # noqa: BLE001 - rendered as an empty/error state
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


def missing(value) -> bool:
    return value is None or (isinstance(value, float) and pd.isna(value))


def num(value, digits: int = 2) -> str:
    if missing(value):
        return "—"
    try:
        return f"{float(value):,.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def pct(value) -> str:
    if missing(value):
        return "—"
    try:
        return f"{float(value) * 100:+.2f}%"
    except (TypeError, ValueError):
        return "—"


def pct_abs(value) -> str:
    if missing(value):
        return "—"
    try:
        return f"{float(value) * 100:.2f}%"
    except (TypeError, ValueError):
        return "—"


def money(value) -> str:
    """Indian-grouped rupees for values a person reads."""
    if missing(value):
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    sign = "-" if number < 0 else ""
    raw = f"{abs(number):.0f}"
    whole, _, fraction = raw.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    suffix = f".{fraction}" if fraction else ""
    return f"{sign}₹{whole}{suffix}"


def compact(value) -> str:
    if missing(value):
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    for unit, divisor in (("B", 1_000_000_000), ("M", 1_000_000), ("K", 1_000)):
        if abs(number) >= divisor:
            return f"{number / divisor:,.1f}{unit}"
    return f"{number:,.0f}"


def tone(value) -> str:
    if missing(value):
        return ""
    try:
        return "up" if float(value) >= 0 else "down"
    except (TypeError, ValueError):
        return ""


def date_text(value) -> str:
    if not value:
        return "—"
    try:
        return datetime.fromisoformat(str(value)[:10]).strftime("%d %b %Y")
    except ValueError:
        return str(value)


def short_date(value) -> str:
    try:
        return datetime.fromisoformat(str(value)[:10]).strftime("%d %b")
    except ValueError:
        return str(value)[:10]


def link(view: str, symbol: str | None = None) -> str:
    params = {"view": view}
    if symbol:
        params["symbol"] = symbol
    return "?" + urlencode(params)


def source_labels() -> tuple[str, str]:
    from backend.core.config import settings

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
    return source_label, live_label


def view_head(title: str, note: str, meta: list[str] | None = None) -> str:
    meta_html = "".join(f'<span class="sk-meta">{esc(item)}</span>' for item in (meta or []))
    return (
        '<div class="sk-view-head">'
        f'<div class="sk-view-title"><h1>{esc(title)}</h1><p>{esc(note)}</p></div>'
        f'<div class="sk-view-meta">{meta_html}</div>'
        "</div>"
    )


def section_head(title: str, note: str = "", meta: str = "") -> str:
    note_html = f"<p>{esc(note)}</p>" if note else ""
    meta_html = f'<span class="sk-section-meta">{esc(meta)}</span>' if meta else ""
    return (
        f'<div class="sk-section-head"><div><h2>{esc(title)}</h2>{note_html}</div>'
        f"{meta_html}</div>"
    )


def note(text: str) -> str:
    return f'<p class="sk-note">{esc(text)}</p>'


def callout(label: str, text: str, kind: str = "") -> str:
    return (
        f'<div class="sk-callout {kind}"><span class="sk-callout-label">{esc(label)}</span>'
        f"<span>{esc(text)}</span></div>"
    )


def reading(label: str, value: str, note_text: str = "", tone_class: str = "") -> str:
    return (
        f'<div class="sk-reading"><span class="sk-reading-label">{esc(label)}</span>'
        f'<span class="sk-reading-value {tone_class}">{esc(value)}</span>'
        f'<span class="sk-reading-note">{esc(note_text)}</span></div>'
    )


def readings(items: list[tuple[str, str, str, str]]) -> str:
    columns = {5: 5, 6: 3}.get(len(items), 4)
    return (
        f'<div class="sk-readings" style="--reading-cols:{columns}">'
        + "".join(
            reading(label, value, note_text, tone_class)
            for label, value, note_text, tone_class in items
        )
        + "</div>"
    )


def chip(label: str) -> str:
    key = str(label).lower()
    return f'<span class="sk-chip sk-chip--{CHIP_TONE.get(key, "muted")}">{esc(label)}</span>'


def stack_bar(segments: list[tuple[str, float, str]], aria: str) -> str:
    total = sum(max(0.0, float(value)) for _, value, _ in segments)
    if total <= 0:
        return ""
    parts = []
    for class_name, value, label in segments:
        width = max(0.0, float(value)) / total * 100
        if width <= 0:
            continue
        parts.append(
            f'<span class="{class_name}" style="width:{width:.2f}%" title="{esc(label)}"></span>'
        )
    return f'<div class="sk-stack" role="img" aria-label="{esc(aria)}">' + "".join(parts) + "</div>"


def pulse_rows(items: list[tuple[float, str, int]], scale: float) -> str:
    rows = []
    for value, label, count in items:
        width = 0.0 if scale <= 0 else min(50.0, abs(value) / scale * 50.0)
        left = 50.0 - width if value < 0 else 50.0
        rows.append(
            '<div class="sk-pulse-row">'
            f'<span class="sk-pulse-label">{esc(label)}'
            f'<span class="sk-pulse-count">{count}</span></span>'
            '<span class="sk-pulse-track">'
            '<span class="sk-pulse-zero"></span>'
            f'<span class="sk-pulse-fill {tone(value)}" style="left:{left:.2f}%;width:{width:.2f}%"></span>'
            "</span>"
            f'<span class="sk-pulse-value {tone(value)}">{pct(value)}</span>'
            "</div>"
        )
    return "".join(rows)


def bars_html(items: list[tuple[str, float | None, bool]], aria: str = "") -> str:
    rows = []
    for label, value, current in items:
        width = 0.0 if value is None else max(0.0, min(1.0, float(value))) * 100
        rows.append(
            f'<div class="sk-bar-row"><span class="sk-bar-label">{esc(label)}</span>'
            f'<div class="sk-bar-track"><div class="sk-bar-fill{" current" if current else ""}" '
            f'style="width:{width:.1f}%"></div></div>'
            f'<span class="sk-bar-value">{pct_abs(value) if value is not None else "—"}</span></div>'
        )
    label_attr = f' role="group" aria-label="{esc(aria)}"' if aria else ""
    return f'<div class="sk-bars"{label_attr}>' + "".join(rows) + "</div>"


def score_scale(score: float | None) -> str:
    if score is None:
        return ""
    position = max(0.0, min(100.0, (float(score) + 1.0) / 2.0 * 100.0))
    return (
        '<div class="sk-scale">'
        '<div class="sk-scale-track"><span class="sk-scale-zero"></span>'
        f'<span class="sk-scale-marker" style="left:{position:.1f}%"></span></div>'
        '<div class="sk-scale-labels"><span>negative</span><span>neutral</span>'
        "<span>positive</span></div></div>"
    )


def range_bar(low: float, high: float, last: float, aria: str) -> str:
    span = high - low
    position = 50.0 if span <= 0 else max(0.0, min(100.0, (last - low) / span * 100.0))
    return (
        '<div class="sk-range">'
        f'<div class="sk-range-head"><span>Window range</span><span class="num">{num(low)} to {num(high)}</span></div>'
        '<div class="sk-range-track">'
        f'<span class="sk-range-fill" style="width:{position:.1f}%"></span>'
        f'<span class="sk-range-marker" style="left:{position:.1f}%"></span>'
        "</div>"
        f'<div class="sk-range-labels"><span>{num(low)}</span><span>{num(high)}</span></div>'
        f'<span class="sk-sr">{esc(aria)}</span>'
        "</div>"
    )


def line_chart(
    labels: list[str],
    values: list[float],
    aria: str,
    digits: int = 0,
) -> str:
    if len(values) < 2:
        return ""
    width, height = 960, 300
    left, right, top, bottom = 64, 18, 20, 34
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
    area = f"{path} L{x(len(values) - 1):.2f},{height - bottom:.2f} L{x(0):.2f},{height - bottom:.2f} Z"
    grid = []
    for step in range(4):
        value = high - (high - low) * step / 3
        ypos = y(value)
        grid.append(
            f'<line class="sk-chart-grid" x1="{left}" y1="{ypos:.2f}" x2="{width - right}" y2="{ypos:.2f}" />'
            f'<text class="sk-chart-label" x="{left - 10}" y="{ypos + 4:.2f}" text-anchor="end">{num(value, digits)}</text>'
        )
    marks = sorted({0, len(values) // 3, (len(values) * 2) // 3, len(values) - 1})
    xlabels = []
    for index in marks:
        anchor = "start" if index == 0 else "end" if index == len(values) - 1 else "middle"
        xlabels.append(
            f'<text class="sk-chart-label" x="{x(index):.2f}" y="{height - 8}" text-anchor="{anchor}">'
            f"{esc(short_date(labels[index]))}</text>"
        )
    return (
        '<div class="sk-chart-block">'
        f'<svg class="sk-chart" viewBox="0 0 {width} {height}" role="img" aria-label="{esc(aria)}">'
        + "".join(grid)
        + f'<path class="sk-chart-area" d="{area}" />'
        + f'<path class="sk-chart-line" d="{path}" />'
        + f'<line class="sk-chart-axis" x1="{left}" y1="{height - bottom}" x2="{width - right}" y2="{height - bottom}" />'
        + f'<circle class="sk-chart-point" cx="{x(len(values) - 1):.2f}" cy="{y(values[-1]):.2f}" r="4" />'
        + "".join(xlabels)
        + "</svg></div>"
    )


def volume_chart(labels: list[str], volumes: list[float], aria: str) -> str:
    if len(volumes) < 2 or max(volumes) <= 0:
        return ""
    width, height = 960, 88
    left, right, top, bottom = 64, 18, 8, 18
    step = (width - left - right) / len(volumes)
    bar_width = max(1.0, step * 0.66)
    peak = max(volumes)
    bars = []
    for index, value in enumerate(volumes):
        bar_height = (height - top - bottom) * max(0.0, float(value)) / peak
        bars.append(
            f'<rect class="sk-volume-bar" x="{left + index * step + (step - bar_width) / 2:.2f}" '
            f'y="{height - bottom - bar_height:.2f}" width="{bar_width:.2f}" height="{bar_height:.2f}" />'
        )
    first, last = short_date(labels[0]), short_date(labels[-1])
    return (
        f'<svg class="sk-chart sk-volume-chart" viewBox="0 0 {width} {height}" role="img" aria-label="{esc(aria)}">'
        + "".join(bars)
        + f'<line class="sk-chart-axis" x1="{left}" y1="{height - bottom}" x2="{width - right}" y2="{height - bottom}" />'
        + f'<text class="sk-chart-label" x="{left}" y="{height - 2}" text-anchor="start">{esc(first)}</text>'
        + f'<text class="sk-chart-label" x="{width - right}" y="{height - 2}" text-anchor="end">{esc(last)}</text>'
        + "</svg>"
    )


def topbar() -> None:
    source_label, live_label = source_labels()
    now = datetime.now(IST).strftime("%H:%M IST")
    st.markdown(
        '<div class="sk-topbar">'
        f'<a class="sk-brand" href="{link("markets")}">Skeaberg<span> / terminal</span></a>'
        '<div class="sk-topbar-meta">'
        f"<span>{esc(source_label)}</span>"
        f'<span class="sk-source">{esc(live_label)}</span>'
        "</div>"
        f'<span class="sk-clock">{now}</span>'
        "</div>",
        unsafe_allow_html=True,
    )


def footer() -> None:
    source_label, live_label = source_labels()
    st.markdown(
        '<footer class="sk-footer">'
        '<div class="sk-footer-brand">'
        '<span class="sk-brand">Skeaberg<span> / terminal</span></span>'
        "<p>Evidence-first research for Indian equities.</p>"
        "</div>"
        '<div class="sk-footer-meta">'
        f"<span>Data: {esc(source_label)}</span>"
        f"<span>Live overlay: {esc(live_label)}</span>"
        "<span>End-of-day records, unofficial live overlay</span>"
        "<span>Research use, not investment advice</span>"
        "</div></footer>",
        unsafe_allow_html=True,
    )


def empty_state(title: str, body: str, action: str | None = None) -> bool:
    st.markdown(
        f'<div class="sk-empty"><h2>{esc(title)}</h2><p>{esc(body)}</p></div>',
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
        quote_map, missing_symbols = quotes(symbols)

    close_dates = [q.get("date") for q in quote_map.values() if q.get("date")]
    as_of = max(close_dates) if close_dates else ""
    st.markdown(
        view_head(
            "Markets",
            "NSE/BSE instruments, last close, one-session move and twenty-day volatility.",
            [f"{len(rows)} instruments", f"Close {date_text(as_of)}" if as_of else "No close"],
        ),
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
    stocks = [row for row in rows if not row["is_index"]]
    advancers = sum(
        1 for row in stocks if (quote_map.get(row["symbol"], {}).get("return_1d") or 0) > 0
    )
    decliners = sum(
        1 for row in stocks if (quote_map.get(row["symbol"], {}).get("return_1d") or 0) < 0
    )
    unchanged = max(0, len(stocks) - advancers - decliners)

    if nifty:
        change = nifty.get("return_1d")
        st.markdown(
            '<div class="sk-tape">'
            '<div class="sk-tape-primary">'
            '<span class="sk-tape-label">NIFTY 50 / last close</span>'
            f'<span class="sk-tape-value">{num(nifty.get("last"))}</span>'
            f'<span class="sk-tape-change {tone(change)}">{pct(change)}'
            '<span class="sk-tape-context"> on the session</span></span>'
            "</div>"
            '<div class="sk-tape-breadth">'
            '<div class="sk-breadth-head"><span>Breadth</span>'
            f'<span class="sk-breadth-count"><span class="up">{advancers}</span> up / '
            f'<span class="down">{decliners}</span> down</span></div>'
            + stack_bar(
                [
                    ("up", advancers, f"{advancers} advancers"),
                    ("muted", unchanged, f"{unchanged} unchanged"),
                    ("down", decliners, f"{decliners} decliners"),
                ],
                f"{advancers} advancers, {decliners} decliners, {unchanged} unchanged",
            )
            + '<div class="sk-breadth-scale"><span>Advancers</span><span>Decliners</span></div>'
            "</div>"
            '<div class="sk-tape-stats">'
            f'<div class="sk-stat"><span class="sk-stat-label">Open</span><span class="sk-stat-value">{num(nifty.get("open"))}</span></div>'
            f'<div class="sk-stat"><span class="sk-stat-label">High</span><span class="sk-stat-value">{num(nifty.get("high"))}</span></div>'
            f'<div class="sk-stat"><span class="sk-stat-label">Low</span><span class="sk-stat-value">{num(nifty.get("low"))}</span></div>'
            f'<div class="sk-stat"><span class="sk-stat-label">Volume</span><span class="sk-stat-value">{compact(nifty.get("volume"))}</span></div>'
            "</div></div>",
            unsafe_allow_html=True,
        )

    sectors: dict[str, list[float]] = {}
    for row in stocks:
        value = quote_map.get(row["symbol"], {}).get("return_1d")
        if value is not None:
            sectors.setdefault(row["sector"], []).append(float(value))
    pulse = sorted(
        (
            (sum(values) / len(values), sector, len(values))
            for sector, values in sectors.items()
            if values
        ),
        reverse=True,
    )
    if len(pulse) >= 4:
        scale = max(abs(item[0]) for item in pulse) or 0.01
        leaders = pulse[:4]
        laggards = list(reversed(pulse[-4:]))
        st.markdown(
            section_head(
                "Sector pulse",
                f"Average one-session move across {len(stocks)} stocks.",
                f"{len(pulse)} sectors",
            )
            + '<div class="sk-pulse-grid">'
            + '<div class="sk-pulse-col"><h3>Leaders</h3>'
            + pulse_rows(leaders, scale)
            + "</div>"
            + '<div class="sk-pulse-col"><h3>Laggards</h3>'
            + pulse_rows(laggards, scale)
            + "</div></div>",
            unsafe_allow_html=True,
        )

    left, right = st.columns([2.4, 1])
    with left:
        query = st.text_input(
            "Filter instruments",
            value=st.query_params.get("q", ""),
            placeholder="Symbol, company or sector",
        )
        if query != st.query_params.get("q", ""):
            st.query_params["q"] = query
    with right:
        sector_names = sorted({row["sector"] for row in rows})
        sector = st.selectbox("Sector", ["All sectors", *sector_names])

    filtered = []
    q = query.strip().lower()
    for row in rows:
        if sector != "All sectors" and row["sector"] != sector:
            continue
        if q and q not in row["symbol"].lower() and q not in row["name"].lower() and q not in row["sector"].lower():
            continue
        filtered.append(row)
    filtered.sort(key=lambda row: row["symbol"])

    st.markdown(
        f'<div class="sk-toolbar-note"><span>{len(filtered)} of {len(rows)} instruments</span>'
        "<span>Sorted by symbol</span></div>",
        unsafe_allow_html=True,
    )

    if not filtered:
        empty_state(
            "No instruments match",
            "Clear the filter or choose another sector to see the market table.",
        )
    else:
        body = []
        for row in filtered:
            quote = quote_map.get(row["symbol"])
            change = quote.get("return_1d") if quote else None
            change_tone = tone(change) if quote else ""
            body.append(
                "<tr>"
                f'<td class="symbol" data-label="Symbol"><a href="{link("snapshot", row["symbol"])}">{esc(row["symbol"])}</a></td>'
                f'<td class="company" data-label="Company" title="{esc(row["name"])}">{esc(row["name"])}</td>'
                f'<td class="sector" data-label="Sector">{esc(row["sector"])}</td>'
                f'<td class="num" data-label="Last">{num(quote["last"]) if quote else "—"}</td>'
                f'<td class="num {change_tone}" data-label="1 day">{pct(change) if quote else "—"}</td>'
                f'<td class="num" data-label="20 days">{pct(quote.get("return_20d")) if quote else "—"}</td>'
                f'<td class="num" data-label="Volatility">{pct_abs(quote.get("vol_20d_annualised")) if quote else "—"}</td>'
                "</tr>"
            )
        st.markdown(
            '<table class="sk-table sk-table--market">'
            '<caption class="sk-sr">NSE and BSE instruments with last close, one-day move, '
            "twenty-day move and twenty-day annualised volatility.</caption>"
            "<thead><tr>"
            '<th scope="col">Symbol</th><th scope="col">Company</th><th scope="col">Sector</th>'
            '<th scope="col" class="num">Last</th><th scope="col" class="num">1 day</th>'
            '<th scope="col" class="num">20 days</th><th scope="col" class="num">Volatility</th>'
            "</tr></thead><tbody>"
            + "".join(body)
            + "</tbody></table>",
            unsafe_allow_html=True,
        )

    if missing_symbols:
        st.markdown(
            callout(
                "No local series",
                f"{', '.join(missing_symbols[:8])}"
                f"{'…' if len(missing_symbols) > 8 else ''}. "
                "Use Snapshot to fetch one instrument on demand.",
            ),
            unsafe_allow_html=True,
        )
        if len(missing_symbols) > 3 and st.button(
            f"Load the remaining {len(missing_symbols)} instruments"
        ):
            with st.spinner("Fetching history"):
                loaded, failed = warm_quotes(tuple(missing_symbols))
            st.toast(f"Loaded {loaded} instruments. {len(failed)} unavailable.")
            st.rerun()

    st.markdown(
        note(
            "Prices are end-of-day evidence records, not live ticks. "
            "Use Snapshot for the live overlay and its timestamp."
        ),
        unsafe_allow_html=True,
    )


def view_snapshot() -> None:
    left, right = st.columns([3, 1])
    with left:
        symbol, rows = symbol_picker()
    with right:
        windows = {"6 months": 180, "1 year": 365, "2 years": 730}
        window = st.selectbox("Window", list(windows), index=1)
    row = next((item for item in rows if item["symbol"] == symbol), None)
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

    company = row["name"] if row else symbol
    sector = row["sector"] if row else ""
    st.markdown(
        view_head(
            symbol,
            f"{company}. {sector}. Adjusted close, {window}.",
            [f"{data.get('count', 0)} sessions", f"{date_text(data.get('start'))} to {date_text(data.get('end'))}"],
        ),
        unsafe_allow_html=True,
    )

    bar_rows = data.get("bars", [])
    if not bar_rows:
        empty_state(
            "No price history",
            "This instrument has no stored series for the selected window. "
            "Use Markets to load history, then return here.",
        )
        return

    closes = [float(bar["close"]) for bar in bar_rows]
    window_low, window_high = min(closes), max(closes)
    window_return = (closes[-1] / closes[0] - 1.0) if closes[0] else None

    if live:
        label = "Live overlay" if live.get("is_live") else "Last trade"
        last = num(live["last"])
        change = pct(live.get("change_pct"))
        note_text = f"{label} at {live.get('timestamp', '')[:16].replace('T', ' ')} IST"
        change_tone = tone(live.get("change_pct"))
    elif quote:
        last = num(quote["last"])
        change = pct(quote.get("return_1d"))
        note_text = f"EOD close {date_text(quote.get('date'))}"
        change_tone = tone(quote.get("return_1d"))
    else:
        last, change, note_text, change_tone = "—", "—", "No quote available", ""

    st.markdown(
        '<div class="sk-quote">'
        '<div class="sk-quote-main">'
        f'<span class="sk-tape-label">{esc(label if live else "Last price")}</span>'
        f'<span class="sk-tape-value">{last}</span>'
        f'<span class="sk-tape-change {change_tone}">{change}'
        '<span class="sk-tape-context"> on the session</span></span>'
        f'<span class="sk-reading-note">{esc(note_text)}</span>'
        "</div>"
        '<div class="sk-quote-side">'
        + range_bar(
            window_low,
            window_high,
            float(closes[-1]),
            f"Window low {num(window_low)}, high {num(window_high)}, last {num(closes[-1])}",
        )
        + '<div class="sk-quote-stats">'
        f'<div><span>Window return</span><span class="num {tone(window_return)}">{pct(window_return)}</span></div>'
        f'<div><span>Sessions</span><span class="num">{data.get("count", 0)}</span></div>'
        "</div></div></div>",
        unsafe_allow_html=True,
    )

    tech = (quote or {}).get("technical") or {}
    items = [
        ("1 day", pct(quote.get("return_1d")) if quote else "—", "EOD session change", tone((quote or {}).get("return_1d"))),
        ("20 days", pct(quote.get("return_20d")) if quote else "—", "EOD trailing month", tone((quote or {}).get("return_20d"))),
        ("Volatility", pct_abs(quote.get("vol_20d_annualised")) if quote else "—", "20d annualised", ""),
        ("Drawdown", pct(quote.get("max_drawdown_1y")) if quote else "—", "trailing year", "down"),
        ("RSI", num(tech.get("rsi_14"), 1), "14 sessions", ""),
        ("ATR", pct_abs(tech.get("atr_14_pct")), "14 sessions, share of close", ""),
        ("MACD", num(tech.get("macd_histogram"), 2), "histogram", tone(tech.get("macd_histogram"))),
        ("Bollinger", num(tech.get("bollinger_percent_b"), 2), "%B, 20 sessions", ""),
    ]
    st.markdown(readings(items), unsafe_allow_html=True)

    st.markdown(
        section_head("Adjusted close", f"{window}. Derived from raw evidence for display.", f"{data.get('count', 0)} sessions"),
        unsafe_allow_html=True,
    )
    st.markdown(
        line_chart(
            [bar["date"] for bar in bar_rows],
            closes,
            f"{symbol} adjusted close over {window}",
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="sk-chart-foot"><span>Volume</span><span>shares traded</span></div>'
        + volume_chart(
            [bar["date"] for bar in bar_rows],
            [float(bar.get("volume") or 0) for bar in bar_rows],
            f"{symbol} volume over {window}",
        ),
        unsafe_allow_html=True,
    )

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
        view_head(
            f"{symbol} regime",
            "Filtered forward posterior, not a forecast.",
            [date_text(data.get("as_of")), f"{data.get('observation_count', 0)} observations"],
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="sk-quote">'
        '<div class="sk-quote-main">'
        '<span class="sk-tape-label">Current state</span>'
        f'<span class="sk-tape-value sk-tape-value--text">{esc(data.get("state_label", "—"))}</span>'
        f'<span class="sk-tape-change">{pct_abs(top)} filtered probability</span>'
        f'<span class="sk-reading-note">Model {esc(data.get("model_id", ""))}</span>'
        "</div>"
        '<div class="sk-quote-side"><div class="sk-quote-stats">'
        f'<div><span>Training start</span><span class="num">{date_text(data.get("training_window", {}).get("start"))}</span></div>'
        f'<div><span>Training end</span><span class="num">{date_text(data.get("training_window", {}).get("end"))}</span></div>'
        "</div></div></div>",
        unsafe_allow_html=True,
    )

    features = data.get("feature_snapshot", {})
    if features:
        st.markdown(
            readings(
                [
                    ("1 day", pct(features.get("log_return")), "log return", tone(features.get("log_return"))),
                    ("Volatility 20", pct_abs(features.get("vol_20")), "annualised", ""),
                    ("Volatility 60", pct_abs(features.get("vol_60")), "annualised", ""),
                    ("Drawdown 20", pct(features.get("drawdown_20")), "from the 20d peak", "down"),
                    ("Momentum 20", pct(features.get("momentum_20")), "trailing month", tone(features.get("momentum_20"))),
                ]
            ),
            unsafe_allow_html=True,
        )

    ordered = sorted(probs.items(), key=lambda item: item[0])
    st.markdown(
        section_head("State probabilities", "Filtered posterior for the current session."),
        unsafe_allow_html=True,
    )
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
            ],
            "Probability of each hidden state",
        ),
        unsafe_allow_html=True,
    )

    st.markdown(
        section_head("Transition probabilities", "Probability of moving to each state next session."),
        unsafe_allow_html=True,
    )
    transition = data.get("transition_probabilities", {})
    st.markdown(
        bars_html(
            [(f"To state {key}", value, key == current) for key, value in sorted(transition.items())],
            "Probability of transitioning to each state",
        ),
        unsafe_allow_html=True,
    )

    st.markdown(
        section_head("State profile", "Mean feature values by hidden state."),
        unsafe_allow_html=True,
    )
    rows = [
        (
            state.get("label", ""),
            num(state.get("mean_log_return"), 2),
            num(state.get("mean_vol_20"), 2),
        )
        for state in data.get("states", [])
    ]
    st.markdown(
        '<table class="sk-table sk-table--stack"><caption class="sk-sr">Hidden state profile</caption>'
        "<thead><tr><th scope=\"col\">Label</th>"
        '<th scope="col" class="num">Mean log return (z)</th><th scope="col" class="num">Mean volatility (z)</th>'
        "</tr></thead><tbody>"
        + "".join(
            f'<tr><td data-label="Label">{esc(label)}</td>'
            f'<td class="num" data-label="Mean log return (z)">{ret}</td>'
            f'<td class="num" data-label="Mean volatility (z)">{vol}</td></tr>'
            for label, ret, vol in rows
        )
        + "</tbody></table>",
        unsafe_allow_html=True,
    )
    st.markdown(
        note(
            "State profile means are standardised feature means (z-scores), not percentage returns "
            "or volatility. Training window "
            f"{date_text(data.get('training_window', {}).get('start'))} to "
            f"{date_text(data.get('training_window', {}).get('end'))}. "
            "State ids are arbitrary and can permute when the model is refitted."
        ),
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

    score = data.get("score")
    counts = data.get("label_counts", {})
    st.markdown(
        view_head(
            f"{symbol} news",
            "Weighted FinBERT sentiment over the stored article window.",
            [f"{data.get('article_count', 0)} articles", f"{date_text(data.get('start'))} to {date_text(data.get('end'))}"],
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="sk-score">'
        '<div class="sk-score-main"><span class="sk-tape-label">Weighted sentiment</span>'
        f'<span class="sk-tape-value">{score:+.2f}</span>'
        '<span class="sk-reading-note">-1 negative to +1 positive</span></div>'
        + score_scale(score)
        + "</div>",
        unsafe_allow_html=True,
    )

    total_labels = sum(int(value or 0) for value in counts.values())
    if total_labels:
        st.markdown(
            '<div class="sk-labelbar">'
            + stack_bar(
                [
                    ("positive", counts.get("positive", 0), "positive"),
                    ("neutral", counts.get("neutral", 0), "neutral"),
                    ("negative", counts.get("negative", 0), "negative"),
                ],
                "Article label distribution",
            )
            + "</div>"
            '<div class="sk-label-legend">'
            f'<span>{chip("positive")} {counts.get("positive", 0)}</span>'
            f'<span>{chip("neutral")} {counts.get("neutral", 0)}</span>'
            f'<span>{chip("negative")} {counts.get("negative", 0)}</span>'
            "</div>",
            unsafe_allow_html=True,
        )

    st.markdown(
        readings(
            [
                ("Sentiment", f"{score:+.2f}", "weighted, -1 to +1", tone(score)),
                ("Articles", str(data.get("article_count", 0)), "in the window", ""),
                ("Effective sample", num(data.get("effective_n"), 2), "after weighting", ""),
                ("Uncertain", pct_abs(data.get("uncertain_share")), "share of classifications", ""),
            ]
        ),
        unsafe_allow_html=True,
    )

    st.markdown(
        section_head("Recent articles", "Five most recent scored headlines.", f"{total_labels} labels"),
        unsafe_allow_html=True,
    )
    rows = []
    for article in data.get("top_articles", []):
        rows.append(
            "<tr>"
            f'<td class="headline" data-label="Headline"><a href="{esc(article.get("url", "#"))}" target="_blank" rel="noopener">'
            f'{esc(article.get("title", ""))}</a></td>'
            f'<td data-label="Publisher">{esc(article.get("publisher", ""))}</td>'
            f'<td data-label="Published">{esc(str(article.get("published_at", ""))[:10])}</td>'
            f'<td data-label="Label">{chip(article.get("label", ""))}</td>'
            f'<td class="num" data-label="Directional">{num(article.get("directional"), 3)}</td>'
            "</tr>"
        )
    st.markdown(
        '<table class="sk-table sk-table--stack"><caption class="sk-sr">Most recent scored articles</caption>'
        "<thead><tr><th scope=\"col\">Headline</th><th scope=\"col\">Publisher</th>"
        '<th scope="col">Published</th><th scope="col">Label</th><th scope="col" class="num">Directional</th>'
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>",
        unsafe_allow_html=True,
    )
    st.markdown(
        note(
            "Sentiment is evidence, not expected return. The aggregate carries an effective sample "
            "and dispersion so agreement is not mistaken for confidence."
        ),
        unsafe_allow_html=True,
    )


def view_portfolio() -> None:
    sample = "symbol,quantity,avg_cost\nRELIANCE,50,2400\nHDFCBANK,80,1500\nINFY,60,1600\nITC,200,420\n"
    st.markdown(
        view_head(
            "Portfolio",
            "Concentration, beta, drawdown, historical VaR and stress assumptions. "
            "Sample quantities, real market prices.",
            ["Sample holdings", "INR"],
        ),
        unsafe_allow_html=True,
    )
    with st.form("portfolio-form", border=False):
        holdings = st.text_area(
            "Holdings CSV",
            value=st.session_state.get("holdings", sample),
            height=150,
            help="One row per holding: symbol, quantity, avg_cost.",
        )
        left, mid = st.columns([1, 1])
        cash = left.number_input("Cash (INR)", min_value=0.0, value=0.0, step=1000.0)
        benchmark = mid.selectbox("Benchmark", ["NIFTY50", "NIFTYBANK", "NIFTYIT"])
        submitted = st.form_submit_button("Analyse portfolio", type="primary")
    if submitted:
        st.session_state["holdings"] = holdings

    data, error = portfolio_risk(holdings, cash, benchmark)
    if error or not data:
        st.markdown(f'<div class="sk-error">{esc(error or "No portfolio result")}</div>', unsafe_allow_html=True)
        return
    holdings_rows = data.get("holdings", [])
    as_of = holdings_rows[0].get("as_of") if holdings_rows else None
    st.markdown(
        '<div class="sk-summary">'
        '<div class="sk-summary-main"><span class="sk-tape-label">Investable value</span>'
        f'<span class="sk-tape-value">{money(data.get("investable_value"))}</span>'
        f'<span class="sk-reading-note">{len(holdings_rows)} holdings, cash {money(data.get("cash"))}'
        f'{", as of " + date_text(as_of) if as_of else ""}</span></div>'
        '<div class="sk-summary-side">'
        f'<div><span>Annual return</span><span class="num {tone(data.get("ann_return"))}">{pct(data.get("ann_return"))}</span></div>'
        f'<div><span>Beta vs {esc(data.get("benchmark"))}</span><span class="num">{num(data.get("beta_vs_benchmark"))}</span></div>'
        f'<div><span>Top five share</span><span class="num">{pct_abs(data.get("top5_share"))}</span></div>'
        "</div></div>",
        unsafe_allow_html=True,
    )

    st.markdown(
        readings(
            [
                ("Volatility", pct_abs(data.get("ann_volatility")), "annualised", ""),
                ("Sharpe", num(data.get("sharpe")), "zero risk-free", ""),
                ("Drawdown", pct(data.get("max_drawdown")), "maximum", "down"),
                ("VaR 95", pct_abs(data.get("var_95_daily")), "historical, daily", "down"),
                ("CVaR 95", pct_abs(data.get("cvar_95_daily")), "tail mean, daily", "down"),
                ("Concentration", num(data.get("concentration_hhi"), 3), "HHI", ""),
            ]
        ),
        unsafe_allow_html=True,
    )

    st.markdown(
        section_head("Sector exposure", "Share of investable value."),
        unsafe_allow_html=True,
    )
    st.markdown(
        bars_html(
            [(sector, value, False) for sector, value in data.get("sector_exposure", {}).items()],
            "Sector exposure",
        ),
        unsafe_allow_html=True,
    )

    st.markdown(
        section_head("Holdings", "Market value, weight and profit or loss against cost basis."),
        unsafe_allow_html=True,
    )
    weights = data.get("weights", {})
    rows = []
    for item in holdings_rows:
        symbol = item.get("symbol", "")
        market_value = item.get("market_value")
        cost_basis = item.get("cost_basis")
        pnl = None
        if market_value is not None and cost_basis is not None:
            pnl = float(market_value) - float(cost_basis)
        avg_cost = None
        if cost_basis is not None and item.get("quantity"):
            avg_cost = float(cost_basis) / float(item["quantity"])
        rows.append(
            "<tr>"
            f'<td class="symbol" data-label="Symbol">{esc(symbol)}</td>'
            f'<td class="num" data-label="Quantity">{num(item.get("quantity"), 0)}</td>'
            f'<td class="num" data-label="Avg cost">{num(avg_cost)}</td>'
            f'<td class="num" data-label="Price">{num(item.get("price"))}</td>'
            f'<td class="num" data-label="Value">{money(market_value)}</td>'
            f'<td class="num" data-label="Weight">{pct_abs(weights.get(symbol))}</td>'
            f'<td class="num {tone(pnl)}" data-label="P&amp;L">{money(pnl)}</td>'
            "</tr>"
        )
    st.markdown(
        '<table class="sk-table sk-table--stack"><caption class="sk-sr">Portfolio holdings</caption>'
        "<thead><tr><th scope=\"col\">Symbol</th><th scope=\"col\" class=\"num\">Quantity</th>"
        '<th scope="col" class="num">Avg cost</th><th scope="col" class="num">Price</th>'
        '<th scope="col" class="num">Value</th><th scope="col" class="num">Weight</th>'
        '<th scope="col" class="num">P&amp;L</th>'
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>",
        unsafe_allow_html=True,
    )

    st.markdown(
        section_head("Stress assumptions", "Assumed shocks applied to current holdings."),
        unsafe_allow_html=True,
    )
    st.markdown(
        '<table class="sk-table"><caption class="sk-sr">Stress scenarios</caption>'
        '<thead><tr><th scope="col">Scenario</th><th scope="col" class="num">P&amp;L</th></tr></thead><tbody>'
        + "".join(
            f'<tr><td>{esc(name)}</td><td class="num {tone(value)}">{money(value)}</td></tr>'
            for name, value in data.get("stress_scenarios", {}).items()
        )
        + "</tbody></table>",
        unsafe_allow_html=True,
    )
    st.markdown(
        note(
            "Weights are held constant (daily rebalance). VaR is historical and daily; "
            "it is not a maximum loss. Stress scenarios are assumptions, not forecasts."
        ),
        unsafe_allow_html=True,
    )


def view_backtest() -> None:
    rows = universe_rows()
    symbols = [row["symbol"] for row in rows]
    st.markdown(
        view_head(
            "Backtest",
            "Close signal, next-open fill, costs and slippage, anchored walk-forward. "
            "A single run is not evidence.",
            ["Walk-forward", "3 folds"],
        ),
        unsafe_allow_html=True,
    )
    with st.form("backtest-form", border=False):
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
    walk = data.get("walk_forward", {})
    folds = walk.get("folds", [])
    verdict = data.get("verdict", "single_run")
    st.markdown(
        '<div class="sk-summary">'
        '<div class="sk-summary-main"><span class="sk-tape-label">Walk-forward verdict</span>'
        f'<span class="sk-summary-title">{esc(VERDICTS.get(verdict, verdict.replace("_", " ")))}</span>'
        f'<span class="sk-reading-note">{walk.get("oos_positive_folds", 0)} of {walk.get("n_folds", len(folds))} folds positive out of sample</span></div>'
        '<div class="sk-summary-side">'
        f'<div><span>Total return</span><span class="num {tone(metrics.get("total_return"))}">{pct(metrics.get("total_return"))}</span></div>'
        f'<div><span>CAGR</span><span class="num {tone(metrics.get("cagr"))}">{pct(metrics.get("cagr"))}</span></div>'
        f'<div><span>Exposure</span><span class="num">{pct_abs(metrics.get("exposure"))}</span></div>'
        "</div></div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        readings(
            [
                ("Sharpe", num(metrics.get("sharpe")), "single run", ""),
                ("Volatility", pct_abs(metrics.get("ann_volatility")), "annualised", ""),
                ("Drawdown", pct(metrics.get("max_drawdown")), "maximum", "down"),
                ("Trades", str(metrics.get("trades", 0)), "fills", ""),
                ("Hit rate", pct_abs(metrics.get("hit_rate")), "winning sessions", ""),
                ("Turnover", num(metrics.get("turnover"), 1), "traded notional", ""),
            ]
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        section_head(
            "Equity curve",
            "Initial capital is the backtest's own starting value, net of costs.",
            date_text(data.get("window", {}).get("start")) + " to " + date_text(data.get("window", {}).get("end")),
        ),
        unsafe_allow_html=True,
    )
    st.markdown(
        line_chart(
            [str(value) for value in data.get("dates", [])],
            [float(value) for value in data.get("equity", [])],
            f"{symbol} equity curve",
        ),
        unsafe_allow_html=True,
    )

    if folds:
        st.markdown(
            section_head("Fold results", "Anchored walk-forward, three folds."),
            unsafe_allow_html=True,
        )
        st.markdown(
            '<table class="sk-table sk-table--stack"><caption class="sk-sr">Walk-forward fold results</caption>'
            "<thead><tr><th scope=\"col\">Fold</th><th scope=\"col\">Test window</th>"
            '<th scope="col" class="num">Test return</th><th scope="col" class="num">Test Sharpe</th>'
            "</tr></thead><tbody>"
            + "".join(
                f'<tr><td class="num" data-label="Fold">{row.get("fold")}</td>'
                f'<td data-label="Test window">{esc(row.get("test"))}</td>'
                f'<td class="num" data-label="Test return">{pct(row.get("test_total_return"))}</td>'
                f'<td class="num" data-label="Test Sharpe">{num(row.get("test_sharpe"))}</td></tr>'
                for row in folds
            )
            + "</tbody></table>",
            unsafe_allow_html=True,
        )
    limitations = data.get("limitations", [])
    if limitations:
        with st.expander("Limitations"):
            st.markdown("\n".join(f"- {item}" for item in limitations))
    st.markdown(
        note(
            "Costs and slippage are charged on the traded fraction. No taxes or exchange charges. "
            "The universe is current-constituent, so historical studies carry survivorship bias."
        ),
        unsafe_allow_html=True,
    )


def view_research() -> None:
    covered, coverage_error = fundamentals_coverage()
    if coverage_error:
        st.markdown(
            view_head(
                "Research",
                "Traceable company fundamentals and a cited brief.",
                ["Coverage unavailable"],
            ),
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="sk-error">{esc(coverage_error)}</div>', unsafe_allow_html=True
        )
        return
    if not covered:
        st.markdown(
            view_head(
                "Research",
                "Traceable company fundamentals and a cited brief.",
                ["Coverage 0"],
            ),
            unsafe_allow_html=True,
        )
        empty_state(
            "No fundamentals dataset",
            "The terminal has market data but no company fundamentals. Add a permitted "
            "dataset under data/fundamentals/ and a source entry before expecting a brief.",
            "See docs/fundamentals.md",
        )
        return

    options = {row["symbol"]: row for row in covered}
    default = st.query_params.get("symbol", next(iter(options)))
    if default not in options:
        default = next(iter(options))
    symbol = st.selectbox(
        "Company",
        list(options),
        index=list(options).index(default),
        format_func=lambda key: f"{key} — {options[key]['company']}",
    )
    if st.query_params.get("symbol") != symbol:
        st.query_params["symbol"] = symbol

    data, error = fundamental_brief(symbol)
    if error or not data:
        st.markdown(
            f'<div class="sk-error">{esc(error or "No research brief")}</div>',
            unsafe_allow_html=True,
        )
        return

    latest = data.get("latest") or {}
    st.markdown(
        view_head(
            f"{symbol} research brief",
            f"{data.get('company', '')}. Four reported quarters, consolidated Ind AS, cited to the filing.",
            [
                f"Latest ingested {data.get('latest_label', '')}",
                f"{data.get('basis', '')} · {data.get('accounting_standard', '')}",
                f"Filed {date_text(latest.get('filed_at'))}",
            ],
        ),
        unsafe_allow_html=True,
    )

    left, right, _ = st.columns([1, 1, 3])
    left.download_button(
        "Download markdown",
        data.get("markdown", ""),
        file_name=f"{symbol}-research-brief-{data.get('as_of')}.md",
    )
    try:
        from backend.research.pdf import memo_to_pdf

        pdf = memo_to_pdf(data.get("markdown", ""))
        right.download_button(
            "Download PDF",
            pdf,
            file_name=f"{symbol}-research-brief-{data.get('as_of')}.pdf",
            mime="application/pdf",
        )
    except Exception as exc:  # noqa: BLE001
        right.caption(f"PDF unavailable: {exc}")

    items = [
        (
            "Revenue",
            f"₹{num(latest.get('revenue_from_operations'), 0)} cr",
            f"{pct(latest.get('revenue_yoy'))} YoY",
            tone(latest.get("revenue_yoy")),
        ),
        (
            "EBITDA margin",
            pct_abs(latest.get("ebitda_margin")),
            f"₹{num(latest.get('ebitda'), 0)} cr EBITDA",
            "",
        ),
        (
            "Net profit",
            f"₹{num(latest.get('profit_for_period'), 0)} cr",
            f"{pct(latest.get('net_profit_yoy'))} YoY",
            tone(latest.get("net_profit_yoy")),
        ),
        (
            "Basic EPS",
            f"₹{num(latest.get('basic_eps'), 2)}",
            f"{pct(latest.get('eps_yoy'))} YoY",
            tone(latest.get("eps_yoy")),
        ),
    ]
    st.markdown(readings(items), unsafe_allow_html=True)

    body, rail = st.columns([1.5, 1], gap="large")
    with body:
        st.markdown(
            section_head("Brief", "Deterministic template. Every numeric claim carries an evidence id."),
            unsafe_allow_html=True,
        )
        with st.container(key="research-doc"):
            st.markdown(data.get("markdown", ""))
    with rail:
        st.markdown(
            '<aside class="sk-memo-rail">'
            "<h2>Evidence at a glance</h2>"
            f'<div class="sk-rail-row"><span>Company</span><span>{esc(data.get("company"))}</span></div>'
            f'<div class="sk-rail-row"><span>Latest period</span><span>{esc(data.get("latest_label"))}</span></div>'
            f'<div class="sk-rail-row"><span>Filed</span><span>{date_text(latest.get("filed_at"))}</span></div>'
            f'<div class="sk-rail-row"><span>Basis</span><span>{esc(data.get("basis"))}</span></div>'
            f'<div class="sk-rail-row"><span>Evidence records</span><span>{len(data.get("evidence_ids", []))}</span></div>'
            '<div class="sk-rail-block"><h3>Limitations</h3>'
            + "".join(f"<p>{esc(item)}</p>" for item in data.get("limitations", []))
            + "</div>"
            '<div class="sk-rail-block"><h3>Sources</h3>'
            + "".join(
                f'<p><a href="{esc(source.get("url"))}" target="_blank" rel="noopener">'
                f'{esc(source.get("period_id"))}</a> · filed {date_text(source.get("filed_at"))}</p>'
                for source in data.get("sources", [])
            )
            + "</div></aside>",
            unsafe_allow_html=True,
        )

    with st.expander("Evidence records, formulas and filing metadata"):
        st.write(
            {
                "evidence_ids": data.get("evidence_ids", []),
                "latest": latest,
                "metric_definitions": data.get("metric_definitions", {}),
                "sources": data.get("sources", []),
            }
        )


def view_memo() -> None:
    symbol, _ = symbol_picker()
    data, error = memo(symbol)
    if error or not data:
        st.markdown(f'<div class="sk-error">{esc(error or "No memo")}</div>', unsafe_allow_html=True)
        return
    st.markdown(
        view_head(
            f"{symbol} memo",
            "Template-generated from evidence records.",
            [f"Status {data.get('status', '')}", date_text(data.get("as_of"))],
        ),
        unsafe_allow_html=True,
    )
    left, right, _ = st.columns([1, 1, 3])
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

    st.markdown(
        section_head("Memo", "The research note as stored, with its evidence links."),
        unsafe_allow_html=True,
    )
    evidence_ids = data.get("evidence_ids", [])
    disagreements = data.get("disagreements", [])
    missing_evidence = data.get("missing_evidence", [])
    status_text = str(data.get("status", "—")).replace("_", " ").title()
    body, rail = st.columns([1.5, 1], gap="large")
    with body:
        with st.container(key="memo-doc"):
            st.markdown(data.get("markdown", ""))
    with rail:
        st.markdown(
            '<aside class="sk-memo-rail">'
            "<h2>Evidence at a glance</h2>"
            f'<div class="sk-rail-row"><span>Status</span><span>{esc(status_text)}</span></div>'
            f'<div class="sk-rail-row"><span>As of</span><span>{date_text(data.get("as_of"))}</span></div>'
            f'<div class="sk-rail-row"><span>Evidence records</span><span>{len(evidence_ids)}</span></div>'
            f'<div class="sk-rail-row"><span>Disagreements</span><span>{len(disagreements)}</span></div>'
            f'<div class="sk-rail-row"><span>Missing evidence</span><span>{len(missing_evidence)}</span></div>'
            '<div class="sk-rail-block"><h3>Disagreements</h3>'
            + (
                "".join(f"<p>{esc(item)}</p>" for item in disagreements)
                or "<p>None flagged.</p>"
            )
            + "</div>"
            '<div class="sk-rail-block"><h3>Missing evidence</h3>'
            + (
                "".join(f"<p>{esc(item)}</p>" for item in missing_evidence)
                or "<p>None flagged.</p>"
            )
            + "</div></aside>",
            unsafe_allow_html=True,
        )
    with st.expander("Evidence records and limitations"):
        st.write(
            {
                "evidence_ids": evidence_ids,
                "disagreements": disagreements,
                "missing_evidence": missing_evidence,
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
        with st.container(key="auth"):
            st.markdown(
                '<div class="sk-auth">'
                '<span class="sk-brand">Skeaberg<span> / terminal</span></span>'
                "<h1>Research access</h1>"
                "<p>This deployment is private. Enter the access code to continue.</p>"
                "</div>",
                unsafe_allow_html=True,
            )
            entered = st.text_input("Access code", type="password", placeholder="Access code")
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
    with st.container(key="nav-bar"):
        selected = st.segmented_control(
            "View",
            list(VIEWS),
            default=default_label,
            label_visibility="collapsed",
            key=f"nav-{current}",
            width="stretch",
        )
    if selected and VIEWS[selected] != current:
        st.query_params["view"] = VIEWS[selected]
        st.rerun()

    render = {
        "markets": view_markets,
        "snapshot": view_snapshot,
        "research": view_research,
        "regime": view_regime,
        "news": view_news,
        "portfolio": view_portfolio,
        "backtest": view_backtest,
        "memo": view_memo,
    }[current]
    render()
    footer()


if __name__ == "__main__":
    main()
