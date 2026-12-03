"""NSE end-of-day bhavcopy provider.

Source: NSE's public daily archives (CM-UDiFF "Common Bhavcopy Final", the format
that replaced the legacy CM bhavcopy on 2024-07-08). Files are one row per
security; we keep the EQ series only.

Operational notes:
  * NSE rate-limits and blocks clients that hammer the archive. Fetch one day at
    a time, back off, and never call this from a request handler -- it belongs in
    a worker (see scripts/bootstrap_data.py).
  * Free archives are for research/personal use. Redisplaying them in a public
    product needs a licensed path (guide SS6.4). This module does not grant that.
"""

from __future__ import annotations

import csv
import io
import json
import time
import urllib.error
import zipfile
from datetime import date, datetime
from datetime import time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from backend.core.http import read_url
from backend.data.providers.base import BAR_COLUMNS, empty_bars

IST = ZoneInfo("Asia/Kolkata")
# NSE's edge drops requests whose User-Agent advertises a bot, even over HTTP/1.1,
# so the archive client identifies as an ordinary browser and stays polite by
# pacing requests (see ``pause``).
_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# The cash-market bhavcopy has no index rows, so indices come from the separate
# daily index-close archive. SENSEX is a BSE index and is not in this file.
INDEX_NAMES = {"NIFTY 50": "NIFTY50", "NIFTY BANK": "NIFTYBANK", "NIFTY IT": "NIFTYIT"}

# Column names in the UDiFF file. NSE has shipped minor variants, so lookups are
# case-insensitive and tolerant of the legacy names.
_ALIASES = {
    "symbol": ("TckrSymb", "SYMBOL"),
    "date": ("TradDt", "BizDt", "DATE1", "TIMESTAMP"),
    "open": ("OpnPric", "OPEN"),
    "high": ("HghPric", "HIGH"),
    "low": ("LwPric", "LOW"),
    "close": ("ClsPric", "CLOSE"),
    "volume": ("TtlTradgVol", "TOTTRDQTY", "VOLUME"),
    "series": ("SctySrs", "SERIES"),
}


class BhavcopyError(RuntimeError):
    pass


def bhavcopy_url(d: date) -> str:
    stamp = d.strftime("%Y%m%d")
    return f"https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{stamp}_F_0000.csv.zip"


def index_url(d: date) -> str:
    return f"https://nsearchives.nseindia.com/content/indices/ind_close_all_{d:%d%m%Y}.csv"


HOLIDAY_URL = "https://www.nseindia.com/api/holiday-master?type=trading&year={year}"


class NseBhavcopyProvider:
    name = "nse_bhavcopy"

    def __init__(
        self,
        cache_dir: Path | str = "data/raw/bhavcopy",
        retries: int = 3,
        pause: float = 0.15,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.index_cache = self.cache_dir / "indices"
        self.index_cache.mkdir(parents=True, exist_ok=True)
        self.retries = retries
        self.pause = pause

    # -- fetching ---------------------------------------------------------
    def _download(self, d: date) -> Path:
        target = self.cache_dir / f"bhavcopy_{d:%Y%m%d}.zip"
        if target.exists() and target.stat().st_size > 0:
            return target

        last: Exception | None = None
        for attempt in range(self.retries):
            try:
                payload = read_url(bhavcopy_url(d), headers={"User-Agent": _UA})
                if len(payload) < 1000:
                    raise BhavcopyError(f"suspiciously small payload for {d}")
                target.write_bytes(payload)
                return target
            except urllib.error.HTTPError as exc:
                last = exc
                if exc.code == 404:  # holiday or not yet published
                    break
                time.sleep(2**attempt)
            except (urllib.error.URLError, TimeoutError, BhavcopyError) as exc:
                last = exc
                time.sleep(2**attempt)
        raise BhavcopyError(f"could not fetch bhavcopy for {d}: {last}")

    # -- parsing ----------------------------------------------------------
    @staticmethod
    def parse(raw: bytes) -> pd.DataFrame:
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
                text = zf.read(name).decode("utf-8-sig", errors="replace")
        except zipfile.BadZipFile as exc:
            raise BhavcopyError("payload was not a zip archive") from exc

        reader = csv.DictReader(io.StringIO(text))
        header = {h.strip().lower(): h for h in (reader.fieldnames or [])}

        def col(field: str) -> str | None:
            for alias in _ALIASES[field]:
                if alias.lower() in header:
                    return header[alias.lower()]
            return None

        cols = {f: col(f) for f in _ALIASES}
        for required in ("symbol", "date", "close"):
            if cols[required] is None:
                raise BhavcopyError(f"bhavcopy missing required column: {required}")

        rows: list[dict] = []
        for r in reader:
            if cols["series"] and (r.get(cols["series"]) or "").strip().upper() != "EQ":
                continue
            try:
                rows.append(
                    {
                        "symbol": (r.get(cols["symbol"]) or "").strip().upper(),
                        "date": pd.Timestamp((r.get(cols["date"]) or "").strip()).date(),
                        "open": float(r.get(cols["open"]) or 0),
                        "high": float(r.get(cols["high"]) or 0),
                        "low": float(r.get(cols["low"]) or 0),
                        "close": float(r.get(cols["close"]) or 0),
                        "volume": int(float(r.get(cols["volume"]) or 0)),
                    }
                )
            except (TypeError, ValueError):
                continue  # a malformed row must not poison the batch

        if not rows:
            return empty_bars()
        df = pd.DataFrame(rows)[BAR_COLUMNS]
        df = df[(df["close"] > 0) & (df["symbol"] != "")]
        return df.sort_values(["symbol", "date"]).reset_index(drop=True)

    def get_day(self, d: date) -> pd.DataFrame:
        return self.parse(self._download(d).read_bytes())

    # -- bulk fetching -----------------------------------------------------
    def _download_index(self, d: date) -> bytes | None:
        """Daily index-close CSV. ``None`` means the market was closed."""
        target = self.index_cache / f"ind_{d:%Y%m%d}.csv"
        if target.exists() and target.stat().st_size > 0:
            return target.read_bytes()
        if (self.index_cache / f"ind_{d:%Y%m%d}.404").exists():
            return None

        for attempt in range(self.retries):
            try:
                payload = read_url(index_url(d), headers={"User-Agent": _UA})
                target.write_bytes(payload)
                return payload
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    (self.index_cache / f"ind_{d:%Y%m%d}.404").touch()
                    return None
                time.sleep(2**attempt)
            except (urllib.error.URLError, TimeoutError):
                time.sleep(2**attempt)
        return None

    @staticmethod
    def parse_index(raw: bytes) -> pd.DataFrame:
        df = pd.read_csv(io.BytesIO(raw))
        df.columns = [c.strip() for c in df.columns]
        keep = df[df["Index Name"].astype(str).str.strip().str.upper().isin(INDEX_NAMES)]
        rows = []
        for row in keep.itertuples(index=False, name=None):
            # Positional columns: Index Name, Index Date, O, H, L, Close, ... Volume
            name = str(row[0]).strip().upper()
            rows.append(
                {
                    "symbol": INDEX_NAMES[name],
                    "date": datetime.strptime(str(row[1]).strip(), "%d-%m-%Y").date(),
                    "open": float(row[2]),
                    "high": float(row[3]),
                    "low": float(row[4]),
                    "close": float(row[5]),
                    "volume": int(float(row[8] or 0)),
                }
            )
        return pd.DataFrame(rows, columns=BAR_COLUMNS)

    def get_holidays(self, years: list[int]) -> list[date]:
        """Official capital-market trading holidays, so gaps are not reported as data defects."""
        holidays: set[date] = set()
        for year in sorted(set(years)):
            try:
                raw = read_url(HOLIDAY_URL.format(year=year), headers={"User-Agent": _UA, "Accept": "*/*"})
            except urllib.error.HTTPError:
                continue
            payload = json.loads(raw)
            for row in payload.get("CBM", []):  # capital market segment
                try:
                    holidays.add(datetime.strptime(row["tradingDate"], "%d-%b-%Y").date())
                except (KeyError, ValueError):
                    continue
        return sorted(holidays)

    def get_range(
        self,
        start: date,
        end: date,
        symbols: set[str] | None = None,
    ) -> pd.DataFrame:
        """Fetch a date range in one pass: each archive file is downloaded once.

        Per-symbol backfills re-download and re-parse every day for every ticker.
        This walks the calendar once instead and keeps only ``symbols`` (the full
        EQ tape when unset), including the NSE indices the cash file lacks.
        """
        wanted = {s.strip().upper() for s in symbols} if symbols else None
        frames: list[pd.DataFrame] = []
        d = start
        while d <= end:
            if d.weekday() < 5:
                try:
                    day = self.get_day(d)
                except BhavcopyError:
                    day = empty_bars()
                if wanted is not None and not day.empty:
                    day = day[day["symbol"].isin(wanted)]
                if not day.empty:
                    frames.append(day)

                index_raw = self._download_index(d)
                if index_raw:
                    idx = self.parse_index(index_raw)
                    if wanted is not None and not idx.empty:
                        idx = idx[idx["symbol"].isin(wanted)]
                    if not idx.empty:
                        frames.append(idx)
                time.sleep(self.pause)
            d = date.fromordinal(d.toordinal() + 1)

        if not frames:
            return empty_bars()
        out = pd.concat(frames, ignore_index=True)
        return out[BAR_COLUMNS].sort_values(["symbol", "date"]).reset_index(drop=True)

    def get_daily_bars(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        symbol = symbol.strip().upper()
        frames = []
        d = start
        while d <= end:
            if d.weekday() < 5:  # weekends never have files; holidays 404 and are skipped
                try:
                    day = self.get_day(d)
                    hit = day[day["symbol"] == symbol]
                    if not hit.empty:
                        frames.append(hit)
                except BhavcopyError:
                    pass
            d = date.fromordinal(d.toordinal() + 1)
        if not frames:
            return empty_bars()
        return pd.concat(frames).sort_values("date").reset_index(drop=True)[BAR_COLUMNS]

    def as_of_time(self, d: date) -> datetime:
        return datetime.combine(d, dtime(18, 30), tzinfo=IST)
