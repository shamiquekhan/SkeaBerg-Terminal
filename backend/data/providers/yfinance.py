"""Live quote and intraday provider backed by Yahoo Finance (``yfinance``).

This is a *live overlay* on top of the official NSE EOD history. It is not
exchange-grade: Yahoo data can be delayed, and it is not a redistribution
licence. The terminal labels the source and timestamp on every response.

``yfinance`` returns split-adjusted history even with ``auto_adjust=False`` (the
``Adj Close`` column additionally adjusts dividends), so this provider declares
``prices_are_split_adjusted = True``. The service uses that flag to avoid
double-applying the local corporate-action factors.

Import is lazy so the rest of the terminal still runs if the optional package is
missing; a missing live provider raises rather than silently returning mock data.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from backend.data.providers.base import BAR_COLUMNS, empty_bars

IST = ZoneInfo("Asia/Kolkata")

INDEX_TICKERS = {
    "NIFTY50": "^NSEI",
    "NIFTYBANK": "^NSEBANK",
    "NIFTYIT": "^CNXIT",
    "SENSEX": "^BSESN",
}
INTRADAY_COLUMNS = ["symbol", "timestamp", "open", "high", "low", "close", "volume"]


class LiveDataError(RuntimeError):
    pass


def to_yahoo_symbol(symbol: str) -> str:
    """Map a Skeaberg instrument to Yahoo's ticker convention."""
    symbol = symbol.strip().upper()
    if symbol in INDEX_TICKERS:
        return INDEX_TICKERS[symbol]
    if symbol.endswith(".NS") or symbol.endswith(".BO") or symbol.startswith("^"):
        return symbol
    return f"{symbol}.NS"


def _require_yfinance():
    try:
        import yfinance as yf
    except ImportError as exc:  # pragma: no cover - dependency is declared
        raise LiveDataError(
            "yfinance is not installed; run `pip install yfinance` or set "
            "SKEABERG_LIVE_PROVIDER=none"
        ) from exc
    return yf


def _history(symbol: str, **kwargs) -> pd.DataFrame:
    yf = _require_yfinance()
    try:
        frame = yf.Ticker(to_yahoo_symbol(symbol)).history(
            auto_adjust=False, actions=False, timeout=20, **kwargs
        )
    except Exception as exc:  # noqa: BLE001 - network/provider errors become one type
        raise LiveDataError(f"live feed failed for {symbol}: {exc}") from exc
    if frame is None or frame.empty:
        return pd.DataFrame()
    return frame


def daily_frame(raw: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """Normalise a Yahoo history frame to the daily bar contract."""
    if raw.empty:
        return empty_bars()
    frame = raw.reset_index()
    frame = frame.rename(columns={c: str(c).lower() for c in frame.columns})
    date_col = next((c for c in ("date", "datetime", "index") if c in frame.columns), None)
    if date_col is None:
        raise LiveDataError("Yahoo history has no date column")

    index = pd.to_datetime(frame[date_col])
    if index.dt.tz is not None:
        index = index.dt.tz_convert(IST)
    out = pd.DataFrame(
        {
            "symbol": symbol.upper(),
            "date": index.dt.date,
            "open": pd.to_numeric(frame["open"], errors="coerce"),
            "high": pd.to_numeric(frame["high"], errors="coerce"),
            "low": pd.to_numeric(frame["low"], errors="coerce"),
            "close": pd.to_numeric(frame["close"], errors="coerce"),
            "volume": pd.to_numeric(frame.get("volume", 0), errors="coerce").fillna(0),
        }
    )
    out = out.dropna(subset=["open", "high", "low", "close"])
    out = out[out["close"] > 0]
    if out.empty:
        return empty_bars()
    out["volume"] = out["volume"].astype("int64")
    return out.drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)[
        BAR_COLUMNS
    ]


def intraday_frame(raw: pd.DataFrame, symbol: str) -> pd.DataFrame:
    if raw.empty:
        return pd.DataFrame(columns=INTRADAY_COLUMNS)
    frame = raw.reset_index()
    frame = frame.rename(columns={c: str(c).lower() for c in frame.columns})
    stamp_col = next((c for c in ("datetime", "date", "index") if c in frame.columns), None)
    if stamp_col is None:
        raise LiveDataError("Yahoo intraday history has no timestamp column")
    stamps = pd.to_datetime(frame[stamp_col])
    if stamps.dt.tz is None:
        stamps = stamps.dt.tz_localize(IST)
    else:
        stamps = stamps.dt.tz_convert(IST)
    out = pd.DataFrame(
        {
            "symbol": symbol.upper(),
            "timestamp": stamps,
            "open": pd.to_numeric(frame["open"], errors="coerce"),
            "high": pd.to_numeric(frame["high"], errors="coerce"),
            "low": pd.to_numeric(frame["low"], errors="coerce"),
            "close": pd.to_numeric(frame["close"], errors="coerce"),
            "volume": pd.to_numeric(frame.get("volume", 0), errors="coerce").fillna(0),
        }
    )
    out = out.dropna(subset=["open", "high", "low", "close"])
    out = out[out["close"] > 0]
    if out.empty:
        return pd.DataFrame(columns=INTRADAY_COLUMNS)
    out["volume"] = out["volume"].astype("int64")
    return out.drop_duplicates(subset=["timestamp"], keep="last").sort_values("timestamp").reset_index(
        drop=True
    )[INTRADAY_COLUMNS]


class YFinanceProvider:
    name = "yfinance"
    prices_are_split_adjusted = True

    def get_daily_bars(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        if start > end:
            raise ValueError("start must be on or before end")
        raw = _history(
            symbol,
            start=start.isoformat(),
            end=(end + timedelta(days=1)).isoformat(),
            interval="1d",
        )
        return daily_frame(raw, symbol)

    def get_intraday_bars(
        self, symbol: str, *, period: str = "1d", interval: str = "1m"
    ) -> pd.DataFrame:
        if interval not in {"1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h"}:
            raise ValueError("unsupported intraday interval")
        if period not in {"1d", "5d", "1mo", "3mo"}:
            raise ValueError("unsupported intraday period")
        raw = _history(symbol, period=period, interval=interval)
        return intraday_frame(raw, symbol)

    def get_live_quote(self, symbol: str) -> dict:
        daily = _history(symbol, period="5d", interval="1d")
        intraday = _history(symbol, period="1d", interval="1m")
        daily_bars = daily_frame(daily, symbol)
        if daily_bars.empty:
            raise LiveDataError(f"no live data for {symbol}")

        last_daily = daily_bars.iloc[-1]
        last_date = last_daily["date"]
        previous_close = (
            float(daily_bars.iloc[-2]["close"])
            if len(daily_bars) > 1
            else float(last_daily["close"])
        )

        open_, high, low = float(last_daily["open"]), float(last_daily["high"]), float(last_daily["low"])
        volume = int(last_daily["volume"])
        last = float(last_daily["close"])
        stamp = datetime.combine(last_date, time(18, 30), tzinfo=IST)

        if not intraday.empty:
            bars = intraday_frame(intraday, symbol)
            if not bars.empty:
                last_bar = bars.iloc[-1]
                last = float(last_bar["close"])
                stamp = last_bar["timestamp"].to_pydatetime()
                # Today's daily row can be a partial session; prefer its OHLC
                # when it matches the intraday date, otherwise use the last bar.
                if last_date == stamp.date():
                    open_ = float(last_daily["open"])
                    high = max(float(last_daily["high"]), float(last_bar["high"]))
                    low = min(float(last_daily["low"]), float(last_bar["low"]))
                    volume = max(int(last_daily["volume"]), int(last_bar["volume"]))

        change = last - previous_close
        change_pct = (change / previous_close) if previous_close else 0.0
        return {
            "symbol": symbol.upper(),
            "last": round(last, 4),
            "open": round(open_, 4),
            "high": round(high, 4),
            "low": round(low, 4),
            "volume": volume,
            "previous_close": round(previous_close, 4),
            "change": round(change, 4),
            "change_pct": round(change_pct, 6),
            "currency": "INR",
            "exchange": "BSE" if symbol.upper() == "SENSEX" else "NSE",
            "timestamp": stamp,
            "provider": self.name,
            "market_state": "unknown",
        }
