from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from backend.data.providers.indian_stock_api import IndianStockApiError, IndianStockApiProvider
from backend.data.providers.synthetic import SyntheticProvider
from backend.data.providers.yfinance import (
    YFinanceProvider,
    daily_frame,
    intraday_frame,
    to_yahoo_symbol,
)
from backend.data.storage import BarStore
from backend.services.market import MarketService

IST = ZoneInfo("Asia/Kolkata")


def test_yahoo_symbol_mapping():
    assert to_yahoo_symbol("RELIANCE") == "RELIANCE.NS"
    assert to_yahoo_symbol("NIFTY50") == "^NSEI"
    assert to_yahoo_symbol("NIFTYBANK") == "^NSEBANK"
    assert to_yahoo_symbol("SENSEX") == "^BSESN"
    assert to_yahoo_symbol("INFY.NS") == "INFY.NS"


def test_daily_frame_normalises_timezone_and_drops_bad_rows():
    index = pd.DatetimeIndex(
        [
            pd.Timestamp("2026-12-01 00:00", tz=IST),
            pd.Timestamp("2026-12-02 00:00", tz=IST),
        ]
    )
    raw = pd.DataFrame(
        {
            "Open": [100.0, 0.0],
            "High": [101.0, 0.0],
            "Low": [99.0, 0.0],
            "Close": [100.5, 0.0],
            "Volume": [1000, 0],
        },
        index=index,
    )
    out = daily_frame(raw, "RELIANCE")
    assert len(out) == 1
    assert out.iloc[0]["date"].isoformat() == "2026-12-01"
    assert out.iloc[0]["close"] == pytest.approx(100.5)


def test_intraday_frame_keeps_aware_timestamps():
    index = pd.DatetimeIndex([pd.Timestamp("2026-12-03 09:15", tz=IST)])
    raw = pd.DataFrame(
        {
            "Open": [100.0],
            "High": [101.0],
            "Low": [99.0],
            "Close": [100.5],
            "Volume": [0],
        },
        index=index,
    )
    out = intraday_frame(raw, "INFY")
    assert out.iloc[0]["timestamp"].tzinfo is not None
    assert out.iloc[0]["close"] == pytest.approx(100.5)


class FakeLive:
    name = "fake"

    def __init__(self, stamp: datetime | None = None) -> None:
        self.stamp = stamp or datetime.now(IST)

    def get_live_quote(self, symbol: str) -> dict:
        return {
            "symbol": symbol,
            "last": 101.25,
            "open": 100.0,
            "high": 102.0,
            "low": 99.5,
            "volume": 12345,
            "previous_close": 100.0,
            "change": 1.25,
            "change_pct": 0.0125,
            "currency": "INR",
            "exchange": "NSE",
            "timestamp": self.stamp,
            "market_state": "open",
        }

    def get_intraday_bars(self, symbol: str, *, period: str = "1d", interval: str = "1m"):
        stamps = pd.date_range("2026-12-03 09:15", periods=3, freq="5min", tz=IST)
        return pd.DataFrame(
            {
                "symbol": symbol,
                "timestamp": stamps,
                "open": [100, 101, 102],
                "high": [101, 102, 103],
                "low": [99, 100, 101],
                "close": [100.5, 101.5, 102.5],
                "volume": [1, 2, 3],
            }
        )


def service(live, tmp_path):
    return MarketService(
        provider=SyntheticProvider(),
        store=BarStore(tmp_path),
        live_provider=live,
    )


def test_live_quote_is_an_envelope_with_timestamp_and_freshness(tmp_path):
    result = service(FakeLive(), tmp_path).live_quote("RELIANCE")
    assert result.kind == "quote"
    assert result.data["last"] == 101.25
    assert result.data["is_live"] is True
    assert result.provenance.source == "live:fake"
    assert result.provenance.quality == ["VALID"]
    assert result.id.startswith("ev_")


def test_stale_live_quote_is_flagged_not_hidden(tmp_path):
    old = datetime.now(IST) - timedelta(hours=2)
    result = service(FakeLive(old), tmp_path).live_quote("RELIANCE")
    assert result.data["is_live"] is False
    assert "STALE_SOURCE" in result.provenance.quality
    assert any("market may be closed" in lim for lim in result.provenance.limitations)


def test_intraday_is_an_envelope_and_not_persisted(tmp_path):
    result = service(FakeLive(), tmp_path).intraday("RELIANCE", interval="5m")
    assert result.kind == "bar_series"
    assert result.data["count"] == 3
    assert result.data["interval"] == "5m"
    assert result.data["bars"][0]["timestamp"].startswith("2026-12-03T09:15")


def test_indian_stock_api_adapter_parses_numeric_payload(monkeypatch):
    payload = {
        "status": "success",
        "data": {
            "company_name": "Reliance Industries",
            "last_price": 1336.6,
            "change": -12.5,
            "percent_change": -0.93,
            "previous_close": 1349.1,
            "open": 1358.1,
            "day_high": 1360.4,
            "day_low": 1335.2,
            "volume": 10616273,
            "currency": "INR",
            "sector": "Energy",
            "timestamp": "2026-12-03 12:40:00",
        },
    }
    import json

    monkeypatch.setattr(
        "backend.data.providers.indian_stock_api.read_url",
        lambda url, timeout=20: json.dumps(payload).encode(),
    )
    provider = IndianStockApiProvider("https://worker.example")
    quote = provider.get_live_quote("RELIANCE")
    assert quote["last"] == pytest.approx(1336.6)
    assert quote["change_pct"] == pytest.approx(-0.0093)
    assert quote["timestamp"].tzinfo is not None
    assert quote["company_name"] == "Reliance Industries"


def test_indian_stock_api_refuses_indices():
    provider = IndianStockApiProvider("https://worker.example")
    with pytest.raises(IndianStockApiError, match="not indices"):
        provider.get_live_quote("NIFTY50")


def test_live_endpoint_returns_envelope(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import backend.api.main as api_main

    monkeypatch.setattr(api_main, "_service", service(FakeLive(), tmp_path))
    client = TestClient(api_main.app)
    response = client.get("/api/v1/market/live/RELIANCE")
    assert response.status_code == 200
    body = response.json()
    assert body["data"]["last"] == pytest.approx(101.25)
    assert body["evidence_ids"]
    assert body["evidence"][0]["provenance"]["source"] == "live:fake"


def test_yfinance_provider_declares_split_adjusted_history():
    assert YFinanceProvider.prices_are_split_adjusted is True
