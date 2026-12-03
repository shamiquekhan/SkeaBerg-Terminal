"""Optional live adapter for the free Indian-Stock-Market-API.

That project (``0xramm/Indian-Stock-Market-API``, MIT) exposes
``GET /stock?symbol=RELIANCE.NS&res=num`` on a Cloudflare Worker. It is a thin
wrapper over Yahoo Finance, so it is a *convenience* alternative to the direct
``yfinance`` provider, not an exchange-grade feed.

Set ``SKEABERG_LIVE_PROVIDER=indian_stock_api`` and ``SKEABERG_LIVE_API_URL`` to your
deployed worker base URL to use it. Indices (``^NSEI``) are not supported by that
API; the adapter refuses them rather than guessing.
"""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from backend.core.http import read_url

IST = ZoneInfo("Asia/Kolkata")


class IndianStockApiError(RuntimeError):
    pass


class IndianStockApiProvider:
    name = "indian_stock_api"

    def __init__(self, base_url: str, timeout: float = 20) -> None:
        base = (base_url or "").strip().rstrip("/")
        if not base:
            raise ValueError(
                "SKEABERG_LIVE_API_URL is required for the indian_stock_api live provider"
            )
        self.base_url = base
        self.timeout = timeout

    def _fetch(self, symbol: str) -> dict:
        if symbol.upper() in {"NIFTY50", "NIFTYBANK", "NIFTYIT", "SENSEX"}:
            raise IndianStockApiError(
                "Indian-Stock-Market-API covers listed equities, not indices; "
                "use SKEABERG_LIVE_PROVIDER=yfinance for indices"
            )
        ticker = symbol.upper() if "." in symbol else f"{symbol.upper()}.NS"
        url = f"{self.base_url}/stock?symbol={ticker}&res=num"
        try:
            payload = json.loads(read_url(url, timeout=self.timeout))
        except Exception as exc:  # noqa: BLE001 - network/JSON errors become one type
            raise IndianStockApiError(f"live API failed for {ticker}: {exc}") from exc
        if payload.get("status") != "success" or "data" not in payload:
            raise IndianStockApiError(str(payload.get("message") or "live API returned no data"))
        return payload["data"]

    def get_live_quote(self, symbol: str) -> dict:
        data = self._fetch(symbol)
        try:
            last = float(data["last_price"])
            previous_close = float(data.get("previous_close") or last)
            change = float(data.get("change") or (last - previous_close))
            change_pct = float(data.get("percent_change") or 0.0) / 100.0
        except (TypeError, ValueError) as exc:
            raise IndianStockApiError(f"live API returned non-numeric prices for {symbol}") from exc

        stamp = datetime.now(IST)
        raw_stamp = str(data.get("timestamp") or "").strip()
        if raw_stamp:
            try:
                parsed = datetime.fromisoformat(raw_stamp.replace(" ", "T"))
                stamp = parsed.replace(tzinfo=IST) if parsed.tzinfo is None else parsed.astimezone(IST)
            except ValueError:
                pass

        return {
            "symbol": symbol.upper(),
            "last": round(last, 4),
            "open": round(float(data.get("open") or last), 4),
            "high": round(float(data.get("day_high") or last), 4),
            "low": round(float(data.get("day_low") or last), 4),
            "volume": int(float(data.get("volume") or 0)),
            "previous_close": round(previous_close, 4),
            "change": round(change, 4),
            "change_pct": round(change_pct, 6),
            "currency": str(data.get("currency") or "INR"),
            "exchange": "NSE",
            "timestamp": stamp,
            "provider": self.name,
            "market_state": "unknown",
            "company_name": data.get("company_name"),
            "sector": data.get("sector"),
            "industry": data.get("industry"),
            "market_cap": data.get("market_cap"),
            "pe_ratio": data.get("pe_ratio"),
            "dividend_yield": data.get("dividend_yield"),
        }
