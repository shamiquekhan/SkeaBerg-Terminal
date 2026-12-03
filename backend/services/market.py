"""Market service.

The single implementation of every market fact. The HTTP API, the MCP server and
the agent all call these methods; none of them may compute a price themselves
(guide SS4.1). If a number is not minted here, it cannot appear on screen.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import pandas as pd

from backend.core.config import settings
from backend.data import universe
from backend.data.adjustments import adjust_bars
from backend.data.calendar import TradingCalendar
from backend.data.corporate_actions_store import CorporateActionStore
from backend.data.providers.base import MarketDataProvider
from backend.data.providers.indian_stock_api import IndianStockApiError, IndianStockApiProvider
from backend.data.providers.nse_bhavcopy import NseBhavcopyProvider
from backend.data.providers.synthetic import SyntheticProvider
from backend.data.providers.yfinance import LiveDataError, YFinanceProvider
from backend.data.storage import BarStore, root_for_provider
from backend.data.validation import ValidationReport, assert_clean, validate_bars
from backend.evidence.envelope import Evidence, Provenance, QualityFlag, utcnow
from backend.features import indicators as tech
from backend.features import returns as feat

IST = ZoneInfo("Asia/Kolkata")
STALE_AFTER_DAYS = 5


class UnknownInstrument(KeyError):
    pass


class LiveDataUnavailable(RuntimeError):
    pass


class MarketService:
    def __init__(
        self,
        provider: MarketDataProvider | None = None,
        store: BarStore | None = None,
        actions: CorporateActionStore | None = None,
        calendar: TradingCalendar | None = None,
        live_provider: object | None = None,
    ) -> None:
        self._provider = provider
        self._provider_name = provider.name if provider else settings().provider
        self.store = store or BarStore(root_for_provider(self._provider_name))
        self.actions = actions or CorporateActionStore()
        self.calendar = calendar or TradingCalendar.from_csv(
            settings().data_dir / "reference" / "holidays.csv"
        )
        self._live_provider = live_provider
        self._live_provider_name = (
            getattr(live_provider, "name", settings().live_provider)
            if live_provider is not None
            else settings().live_provider
        )

    # ------------------------------------------------------------------ infra
    @property
    def provider(self) -> MarketDataProvider:
        if self._provider is None:
            if self._provider_name == "nse_bhavcopy":
                self._provider = NseBhavcopyProvider()
            elif self._provider_name == "synthetic":
                self._provider = SyntheticProvider()
            elif self._provider_name == "yfinance":
                self._provider = YFinanceProvider()
            else:
                raise ValueError(f"unknown provider: {self._provider_name}")
        return self._provider

    @property
    def live_provider(self):
        """Live overlay, or ``None`` when explicitly disabled."""
        if self._live_provider is not None:
            return self._live_provider
        name = (self._live_provider_name or "none").lower()
        if name in {"", "none", "off", "disabled"}:
            return None
        if name == "yfinance":
            self._live_provider = YFinanceProvider()
        elif name == "indian_stock_api":
            self._live_provider = IndianStockApiProvider(settings().live_api_url)
        else:
            raise ValueError(f"unknown live provider: {name}")
        return self._live_provider

    def _entry(self, symbol: str) -> universe.UniverseEntry:
        entry = universe.get(symbol)
        if entry is None:
            raise UnknownInstrument(f"{symbol} is not in the instrument master")
        return entry

    def _load(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        """Store first, provider second, written back to the store.

        A non-empty cache is not enough: it must actually *cover* the requested
        window. Treating any hit as a hit silently returns stale history when a
        later ``as_of`` asks for newer data (this is the bug that breaks
        point-in-time queries, so the coverage check is explicit).
        """
        tolerance = timedelta(days=7)  # weekends, holidays, short gaps
        cached = self.store.read(symbol, start, end)
        if not cached.empty:
            covers_start = cached["date"].iloc[0] <= start + tolerance
            covers_end = cached["date"].iloc[-1] >= end - tolerance
            if covers_start and covers_end:
                return cached

        fetched = self.provider.get_daily_bars(symbol, start, end)
        if fetched.empty:
            return cached

        # Reject a corrupt batch instead of storing and repairing it.
        report = validate_bars(
            fetched,
            symbol,
            calendar=self.calendar,
            actions=self.actions.load(),
        )
        assert_clean(report)

        self.store.write(fetched)
        return self.store.read(symbol, start, end)

    # -------------------------------------------------------------- quality
    def _quality(
        self,
        df: pd.DataFrame,
        symbol: str | None = None,
        actions: list | None = None,
    ) -> list[QualityFlag]:
        """Envelope-level flags, derived from the same validator used for storage.

        Must use the service's calendar: validating with an empty holiday list
        marks every exchange holiday as a missing session, which turns real bars
        into a false quality warning on every quote.
        """
        if df.empty:
            return ["MISSING_SESSION"]
        sym = symbol or (str(df["symbol"].iloc[0]) if "symbol" in df.columns else "")
        report = validate_bars(df, sym, calendar=self.calendar, actions=actions)
        codes = [c for c in report.codes if c != "VALID"]
        return sorted(set(codes)) or ["VALID"]

    # ------------------------------------------------------------ public API
    def instrument(self, symbol: str) -> Evidence:
        e = self._entry(symbol)
        from backend.data.universe import SNAPSHOT_DATE, UNIVERSE_LIMITATION

        data = {
            "symbol": e.symbol,
            "name": e.name,
            "sector": e.sector,
            "exchange": "INDEX" if e.is_index else "NSE",
            "currency": "INR",
            "instrument_type": "index" if e.is_index else "equity",
            "universe_snapshot": SNAPSHOT_DATE,
        }
        prov = Provenance(
            source="instrument_master",
            source_ref=f"backend/data/universe.py@{SNAPSHOT_DATE}",
            as_of=datetime.fromisoformat(f"{SNAPSHOT_DATE}T00:00:00+05:30"),
            limitations=[UNIVERSE_LIMITATION],
        )
        return Evidence.mint(kind="instrument", data=data, provenance=prov, key=f"inst:{e.symbol}")

    def bars(
        self,
        symbol: str,
        start: date,
        end: date,
        *,
        adjust: Literal["raw", "adjusted"] = "raw",
        as_of: date | None = None,
    ) -> Evidence:
        entry = self._entry(symbol)
        raw = self._load(entry.symbol, start, end)
        if as_of is not None:
            # Nothing after as_of may be visible, not even in a chart.
            raw = raw[raw["date"] <= as_of]
        if raw.empty:
            raise LookupError(f"no bars for {entry.symbol} between {start} and {end}")

        quality = self._quality(raw, entry.symbol, self.actions.for_symbol(entry.symbol))
        first_date, last_date = raw["date"].iloc[0], raw["date"].iloc[-1]

        df = raw
        actions_applied: list[str] = []
        provider_adjusted = bool(getattr(self.provider, "prices_are_split_adjusted", False))
        if adjust == "adjusted":
            if provider_adjusted:
                actions_applied = []
            else:
                actions = self.actions.for_symbol(entry.symbol, as_of=as_of)
                actions_applied = [
                    f"{a.ex_date}:{a.action_type}"
                    for a in actions
                    if a.price_factor is not None and first_date < a.ex_date and (as_of is None or a.ex_date <= as_of)
                ]
                df = adjust_bars(raw, actions, as_of=as_of)

        limitations = ["daily frequency only; no intraday data in this build"]
        if adjust == "raw":
            limitations.append(
                "provider history is split-adjusted even in raw mode; it is not exchange-raw"
                if provider_adjusted
                else "prices are not adjusted for splits, bonuses or dividends"
            )
        elif as_of is not None:
            limitations.append(
                f"point-in-time adjusted using only actions with ex_date <= {as_of}; dividend effects excluded"
            )
        else:
            limitations.append(
                "provider history is already split-adjusted; local corporate-action factors were not applied"
                if provider_adjusted
                else "back-adjusted for display using all recorded splits/bonuses; cash dividends excluded, so this is a price-return series"
            )
        if self._provider_name == "synthetic":
            limitations.insert(0, "SYNTHETIC DATA -- not real market prices")

        prov = Provenance(
            source=self._provider_name,
            source_ref=f"bars/{entry.symbol}.parquet",
            as_of=datetime.combine(last_date, datetime.min.time(), tzinfo=IST).replace(hour=18, minute=30),
            quality=quality,
            limitations=limitations,
        )
        data = {
            "symbol": entry.symbol,
            "interval": "1d",
            "currency": "INR",
            "adjust": adjust,
            "as_of": str(as_of) if as_of else None,
            "actions_applied": actions_applied,
            "count": int(len(df)),
            "start": str(df["date"].iloc[0]),
            "end": str(last_date),
            "bars": [
                {
                    "date": str(r.date),
                    "open": float(r.open),
                    "high": float(r.high),
                    "low": float(r.low),
                    "close": float(r.close),
                    "volume": int(r.volume),
                }
                for r in df.itertuples(index=False)
            ],
        }
        key = f"bars:{entry.symbol}:{data['start']}:{data['end']}:{data['count']}:{adjust}:{as_of}"
        return Evidence.mint(kind="bar_series", data=data, provenance=prov, key=key)

    def quality(self, symbol: str, start: date | None = None, end: date | None = None) -> dict:
        """Full validation report for an instrument's stored series."""
        entry = self._entry(symbol)
        df = self.store.read(entry.symbol, start, end)
        report: ValidationReport = validate_bars(
            df,
            entry.symbol,
            calendar=self.calendar,
            actions=self.actions.for_symbol(entry.symbol),
        )
        return {
            "symbol": entry.symbol,
            "rows": report.rows,
            "ok": report.ok,
            "flags": report.codes,
            "critical": [i.model_dump() for i in report.critical],
            "warnings": [i.model_dump() for i in report.warnings],
            "calendar": report.calendar,
            "holiday_list_loaded": report.holiday_list_loaded,
            "corporate_actions": len(self.actions.for_symbol(entry.symbol)),
        }

    def _quote_evidence(self, entry, df: pd.DataFrame) -> Evidence:
        """Mint a quote from an already-loaded daily frame."""
        last = df.iloc[-1]
        close = df["close"]
        quality = self._quality(df)
        limitations = ["end-of-day last close; not a live quote"]

        age_days = (date.today() - last["date"]).days
        if age_days > STALE_AFTER_DAYS:
            quality = sorted(set(quality) | {"STALE_SOURCE"})
            limitations.append(f"last bar is {age_days} calendar days old")
        if self._provider_name == "synthetic":
            limitations.insert(0, "SYNTHETIC DATA -- not real market prices")

        prov = Provenance(
            source=self._provider_name,
            source_ref=f"bars/{entry.symbol}.parquet",
            as_of=datetime.combine(last["date"], datetime.min.time(), tzinfo=IST).replace(
                hour=18, minute=30
            ),
            quality=quality,
            limitations=limitations,
        )
        data = {
            "symbol": entry.symbol,
            "name": entry.name,
            "sector": entry.sector,
            "currency": "INR",
            "date": str(last["date"]),
            "last": float(last["close"]),
            "open": float(last["open"]),
            "high": float(last["high"]),
            "low": float(last["low"]),
            "volume": int(last["volume"]),
            "return_1d": feat.trailing_return(close, 1),
            "return_20d": feat.trailing_return(close, 20),
            "vol_20d_annualised": feat.annualised_vol(close, 20),
            "max_drawdown_1y": feat.max_drawdown(close.tail(252)),
            "technical": tech.snapshot(df),
            "bars_used": int(len(df)),
        }
        key = f"quote:{entry.symbol}:{data['date']}"
        return Evidence.mint(kind="quote", data=data, provenance=prov, key=key)

    def quote(self, symbol: str, as_of: date | None = None) -> Evidence:
        """Last observation available at ``as_of`` (point-in-time when supplied)."""
        entry = self._entry(symbol)
        end = as_of or date.today()
        start = end - timedelta(days=400)
        df = self._load(entry.symbol, start, end)
        if df.empty:
            raise LookupError(f"no observation for {entry.symbol} on or before {end}")
        return self._quote_evidence(entry, df)

    def quotes(
        self, symbols: list[str], as_of: date | None = None
    ) -> tuple[list[Evidence], list[str]]:
        """Batch quotes from the local store only.

        The MARKET table must never fan out into 50 provider downloads: it reads
        what is already stored and reports symbols with no local series as
        missing. The single-symbol :meth:`quote` may still fetch/backfill.
        """
        end = as_of or date.today()
        start = end - timedelta(days=400)
        evidence: list[Evidence] = []
        missing: list[str] = []
        for symbol in dict.fromkeys(s.upper() for s in symbols):
            try:
                entry = self._entry(symbol)
            except UnknownInstrument:
                missing.append(symbol)
                continue
            df = self.store.read(entry.symbol, start, end)
            if df.empty:
                missing.append(symbol)
                continue
            evidence.append(self._quote_evidence(entry, df))
        return evidence, missing

    def live_quote(self, symbol: str) -> Evidence:
        """Last trade from the live overlay, with its timestamp and freshness.

        This is deliberately separate from :meth:`quote`: the EOD series is the
        official history, while this is an unofficial live overlay. It never
        falls back to synthetic data.
        """
        entry = self._entry(symbol)
        provider = self.live_provider
        if provider is None:
            raise LiveDataUnavailable(
                "live provider is disabled; set SKEABERG_LIVE_PROVIDER=yfinance "
                "or SKEABERG_LIVE_PROVIDER=indian_stock_api"
            )

        try:
            raw = provider.get_live_quote(entry.symbol)
        except (LiveDataError, IndianStockApiError) as exc:
            raise LiveDataUnavailable(str(exc)) from exc

        stamp = raw.get("timestamp")
        if not isinstance(stamp, datetime):
            raise LiveDataUnavailable(f"{provider.name} returned no usable timestamp")
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=IST)
        stamp = stamp.astimezone(IST)
        age_seconds = max(0, int((datetime.now(IST) - stamp).total_seconds()))
        stale_after = settings().live_stale_seconds
        is_live = age_seconds <= stale_after

        try:
            last = float(raw["last"])
        except (KeyError, TypeError, ValueError) as exc:
            raise LiveDataUnavailable(f"{provider.name} returned no last price") from exc

        data = {
            "symbol": entry.symbol,
            "name": raw.get("company_name") or entry.name,
            "sector": raw.get("sector") or entry.sector,
            "currency": raw.get("currency", "INR"),
            "exchange": raw.get("exchange", "NSE"),
            "last": round(last, 4),
            "open": raw.get("open"),
            "high": raw.get("high"),
            "low": raw.get("low"),
            "volume": int(raw.get("volume") or 0),
            "previous_close": raw.get("previous_close"),
            "change": raw.get("change"),
            "change_pct": raw.get("change_pct"),
            "timestamp": stamp.isoformat(),
            "age_seconds": age_seconds,
            "is_live": is_live,
            "market_state": raw.get("market_state", "unknown"),
            "source": provider.name,
            "refresh_seconds": settings().live_refresh_seconds,
        }

        limitations = [
            f"live overlay from {provider.name}; it is an unofficial feed and may be delayed",
            "not exchange-grade; personal research use only, redistribution needs a licence",
        ]
        if not is_live:
            limitations.insert(
                0,
                f"last update is {age_seconds} seconds old; the market may be closed",
            )

        prov = Provenance(
            source=f"live:{provider.name}",
            source_ref=f"live/{provider.name}/{entry.symbol}",
            as_of=stamp,
            quality=["VALID"] if is_live else ["STALE_SOURCE"],
            limitations=limitations,
        )
        key = f"live:{entry.symbol}:{stamp.isoformat()}:{data['last']}"
        return Evidence.mint(kind="quote", data=data, provenance=prov, key=key)

    def intraday(
        self,
        symbol: str,
        *,
        period: str = "1d",
        interval: str = "1m",
    ) -> Evidence:
        """Intraday bars from the live provider. Not stored; always derived."""
        entry = self._entry(symbol)
        provider = self.live_provider
        if provider is None or not hasattr(provider, "get_intraday_bars"):
            raise LiveDataUnavailable(
                "the configured live provider has no intraday feed; use yfinance"
            )

        try:
            frame = provider.get_intraday_bars(entry.symbol, period=period, interval=interval)
        except (LiveDataError, IndianStockApiError, ValueError) as exc:
            raise LiveDataUnavailable(str(exc)) from exc
        if frame is None or frame.empty:
            raise LookupError(f"no intraday bars for {entry.symbol}")

        stamps = pd.to_datetime(frame["timestamp"])
        last = stamps.iloc[-1]
        if last.tzinfo is None:
            last = last.tz_localize(IST)
        last_dt = last.to_pydatetime().astimezone(IST)
        age_seconds = max(0, int((datetime.now(IST) - last_dt).total_seconds()))

        data = {
            "symbol": entry.symbol,
            "period": period,
            "interval": interval,
            "currency": "INR",
            "count": int(len(frame)),
            "start": str(stamps.iloc[0]),
            "end": str(stamps.iloc[-1]),
            "bars": [
                {
                    "timestamp": pd.Timestamp(row.timestamp).isoformat(),
                    "open": float(row.open),
                    "high": float(row.high),
                    "low": float(row.low),
                    "close": float(row.close),
                    "volume": int(row.volume),
                }
                for row in frame.itertuples(index=False)
            ],
        }

        prov = Provenance(
            source=f"live:{provider.name}",
            source_ref=f"live/{provider.name}/{entry.symbol}/{interval}",
            as_of=last_dt,
            quality=["VALID"] if age_seconds <= settings().live_stale_seconds else ["STALE_SOURCE"],
            limitations=[
                "intraday bars are an unofficial live overlay; they may be delayed",
                "not exchange-grade; personal research use only",
                "intraday bars are not written to the Parquet store",
            ],
        )
        key = f"intraday:{entry.symbol}:{interval}:{data['start']}:{data['count']}"
        return Evidence.mint(kind="bar_series", data=data, provenance=prov, key=key)

    def search(self, query: str, limit: int = 20) -> list[dict]:
        return [
            {"symbol": e.symbol, "name": e.name, "sector": e.sector, "is_index": e.is_index}
            for e in universe.search(query, limit)
        ]

    def coverage(self, symbol: str) -> dict:
        first, last, count = self.store.coverage(symbol.upper())
        return {
            "symbol": symbol.upper(),
            "first": str(first) if first else None,
            "last": str(last) if last else None,
            "bars": count,
            "provider": self._provider_name,
            "fetched_at": utcnow().isoformat(),
        }
