from datetime import date, timedelta

import pandas as pd
import pytest

from backend.data.corporate_actions_store import CorporateActionStore
from backend.data.providers.synthetic import SyntheticProvider
from backend.data.storage import BarStore
from backend.data.validation import DataQualityError
from backend.domain.corporate_actions import CorporateAction
from backend.services.market import MarketService, UnknownInstrument


@pytest.fixture()
def store(tmp_path):
    return BarStore(tmp_path)


@pytest.fixture()
def svc(store):
    return MarketService(provider=SyntheticProvider(), store=store)


def test_store_roundtrip_through_duckdb(store):
    df = SyntheticProvider().get_daily_bars("ITC", date(2024, 1, 1), date(2024, 3, 31))
    store.write(df)
    loaded = store.read("ITC", date(2024, 2, 1), date(2024, 2, 29))
    assert not loaded.empty
    assert loaded["date"].min() >= date(2024, 2, 1)
    assert loaded["date"].max() <= date(2024, 2, 29)
    assert list(loaded.columns) == ["symbol", "date", "open", "high", "low", "close", "volume"]


def test_upsert_deduplicates_on_date(store):
    df = SyntheticProvider().get_daily_bars("WIPRO", date(2024, 1, 1), date(2024, 1, 31))
    store.write(df)
    store.write(df)
    _, _, count = store.coverage("WIPRO")
    assert count == len(df)


def test_quote_carries_provenance_and_limitations(svc):
    ev = svc.quote("RELIANCE", as_of=date(2026, 12, 1))
    assert ev.kind == "quote"
    assert ev.provenance.source == "synthetic"
    assert any("SYNTHETIC" in lim for lim in ev.provenance.limitations)
    assert ev.data["last"] > 0
    assert ev.data["date"] <= "2026-12-01"


def test_quote_is_point_in_time(svc):
    early = svc.quote("INFY", as_of=date(2025, 6, 1))
    late = svc.quote("INFY", as_of=date(2026, 6, 1))
    assert early.data["date"] < late.data["date"]
    assert early.data["date"] <= "2025-06-01"


def test_stale_quote_is_flagged(svc):
    ev = svc.quote("RELIANCE", as_of=date(2020, 1, 2))
    assert "STALE_SOURCE" in ev.provenance.quality
    assert any("days old" in lim for lim in ev.provenance.limitations)


def test_bars_evidence_shape(svc):
    end = date(2026, 12, 1)
    ev = svc.bars("TCS", end - timedelta(days=90), end)
    assert ev.kind == "bar_series"
    assert ev.data["count"] == len(ev.data["bars"])
    assert ev.data["bars"][0]["high"] >= ev.data["bars"][0]["low"]


def test_unknown_instrument_is_rejected(svc):
    with pytest.raises(UnknownInstrument):
        svc.quote("NOTAREALTICKER")


def test_instrument_evidence_flags_survivorship_limitation(svc):
    ev = svc.instrument("NIFTY50")
    assert ev.data["instrument_type"] == "index"
    assert ev.data["currency"] == "INR"
    assert any("survivorship" in lim for lim in ev.provenance.limitations)


class CorruptProvider:
    name = "corrupt"

    def get_daily_bars(self, symbol, start, end):
        df = SyntheticProvider().get_daily_bars(symbol, date(2024, 1, 1), date(2024, 1, 10))
        return pd.concat([df, df.iloc[[0]]], ignore_index=True)  # duplicate the first bar


def test_corrupt_provider_batch_is_rejected(tmp_path):
    service = MarketService(provider=CorruptProvider(), store=BarStore(tmp_path))
    with pytest.raises(DataQualityError):
        service.bars("RELIANCE", date(2024, 1, 1), date(2024, 1, 10))


def test_adjusted_bars_apply_recorded_split(tmp_path):
    ca_path = tmp_path / "ca.csv"
    store = CorporateActionStore(ca_path)
    store.append(CorporateAction("RELIANCE", date(2026, 1, 15), "split", ratio=2.0, source="test"))

    service = MarketService(
        provider=SyntheticProvider(), store=BarStore(tmp_path / "bars"), actions=store
    )
    raw = service.bars("RELIANCE", date(2025, 6, 1), date(2026, 6, 1))
    adj = service.bars("RELIANCE", date(2025, 6, 1), date(2026, 6, 1), adjust="adjusted")

    assert raw.data["adjust"] == "raw"
    assert adj.data["actions_applied"] == ["2026-01-15:split"]
    before = [b for b in adj.data["bars"] if b["date"] < "2026-01-15"]
    raw_before = {b["date"]: b["close"] for b in raw.data["bars"]}
    assert before, "expected bars before the ex-date"
    assert before[0]["close"] == pytest.approx(raw_before[before[0]["date"]] / 2, rel=1e-4)
    assert raw.id != adj.id, "adjusted and raw series must not share an evidence id"


def test_adjusted_bars_respect_as_of_cutoff(tmp_path):
    ca_path = tmp_path / "ca.csv"
    store = CorporateActionStore(ca_path)
    store.append(CorporateAction("INFY", date(2026, 1, 15), "split", ratio=2.0, source="test"))

    service = MarketService(
        provider=SyntheticProvider(), store=BarStore(tmp_path / "bars"), actions=store
    )
    raw = service.bars("INFY", date(2025, 6, 1), date(2026, 6, 1))
    pit = service.bars(
        "INFY", date(2025, 6, 1), date(2026, 6, 1), adjust="adjusted", as_of=date(2025, 12, 31)
    )

    assert pit.data["actions_applied"] == [], "a 2026 split was not knowable in 2025"
    assert pit.data["bars"][0]["close"] == pytest.approx(raw.data["bars"][0]["close"], rel=1e-9)
    assert pit.data["end"] <= "2025-12-31"


def test_quality_report_shape(svc):
    svc.bars("TCS", date(2025, 1, 1), date(2025, 12, 31))
    report = svc.quality("TCS")
    assert report["symbol"] == "TCS"
    assert report["rows"] > 200
    assert report["ok"] is True
    assert "calendar" in report


def test_quality_flags_detect_bad_bars(svc):
    df = pd.DataFrame(
        {
            "symbol": ["X"] * 3,
            "date": [date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 3)],
            "open": [10.0, 10.0, 10.0],
            "high": [9.0, 11.0, 11.0],  # first row: high < low
            "low": [10.0, 9.0, 9.0],
            "close": [10.0, 10.0, 10.0],
            "volume": [100, 100, 0],
        }
    )
    flags = svc._quality(df)
    assert "OHLC_INCONSISTENT" in flags
    assert "VOLUME_MISSING" in flags
