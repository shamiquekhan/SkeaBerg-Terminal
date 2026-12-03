"""Validation must reject unusable batches, not repair them."""

from datetime import date

import pandas as pd
import pytest

from backend.data.calendar import TradingCalendar
from backend.data.validation import DataQualityError, assert_clean, validate_bars


def frame(dates, closes=None, volumes=None):
    closes = closes or [100.0] * len(dates)
    return pd.DataFrame(
        {
            "symbol": ["TEST"] * len(dates),
            "date": dates,
            "open": closes,
            "high": [c * 1.01 for c in closes],
            "low": [c * 0.99 for c in closes],
            "close": closes,
            "volume": volumes or [1000] * len(dates),
        }
    )


MON_WED = [date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 3)]


def test_clean_batch_passes():
    report = validate_bars(frame(MON_WED), "TEST", today=date(2024, 2, 1))
    assert report.ok
    assert report.codes == []


def test_duplicate_dates_are_critical():
    report = validate_bars(frame([MON_WED[0], MON_WED[0], MON_WED[1]]), "TEST", today=date(2024, 2, 1))
    assert not report.ok
    assert "DUPLICATE_BAR" in report.codes
    with pytest.raises(DataQualityError):
        assert_clean(report)


def test_impossible_ohlc_is_critical():
    df = frame(MON_WED)
    df.loc[1, "high"] = df.loc[1, "low"] * 0.5
    report = validate_bars(df, "TEST", today=date(2024, 2, 1))
    assert "OHLC_INCONSISTENT" in report.codes
    assert not report.ok


def test_non_positive_price_is_critical():
    report = validate_bars(frame(MON_WED, closes=[100.0, 0.0, 100.0]), "TEST", today=date(2024, 2, 1))
    assert "ZERO_OR_NEGATIVE_PRICE" in report.codes
    assert not report.ok


def test_unsorted_bars_are_critical():
    report = validate_bars(frame([MON_WED[2], MON_WED[0], MON_WED[1]]), "TEST", today=date(2024, 2, 1))
    assert "UNVERIFIED_TIMESTAMP" in report.codes
    assert not report.ok


def test_timezone_aware_timestamps_are_critical():
    df = frame(pd.date_range("2024-01-01", periods=3, freq="D", tz="Asia/Kolkata"))
    report = validate_bars(df, "TEST", today=date(2024, 2, 1))
    assert "UNVERIFIED_TIMESTAMP" in report.codes
    assert not report.ok


def test_missing_sessions_are_a_warning_not_a_rejection():
    df = frame([date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 5)])
    report = validate_bars(df, "TEST", today=date(2024, 2, 1))
    assert "MISSING_SESSION" in report.codes
    assert report.ok, "a gap should be flagged, not fatal"
    assert "no holiday calendar loaded" in report.warnings[0].detail


def test_holiday_calendar_suppresses_false_gaps():
    df = frame([date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 5)])
    cal = TradingCalendar(holidays={date(2024, 1, 3), date(2024, 1, 4)})
    report = validate_bars(df, "TEST", calendar=cal, today=date(2024, 2, 1))
    assert "MISSING_SESSION" not in report.codes
    assert report.holiday_list_loaded is True


def test_zero_volume_is_a_warning():
    report = validate_bars(frame(MON_WED, volumes=[1000, 0, 1000]), "TEST", today=date(2024, 2, 1))
    assert "VOLUME_MISSING" in report.codes
    assert report.ok


def test_unexplained_jump_is_flagged_without_an_action():
    df = frame(MON_WED, closes=[100.0, 100.0, 50.0])
    report = validate_bars(df, "TEST", actions=[], today=date(2024, 2, 1))
    assert "CORPORATE_ACTION_UNRESOLVED" in report.codes


def test_recorded_action_explains_the_jump():
    from backend.domain.corporate_actions import CorporateAction

    df = frame(MON_WED, closes=[100.0, 100.0, 50.0])
    action = CorporateAction("TEST", MON_WED[2], "split", ratio=2.0)
    report = validate_bars(df, "TEST", actions=[action], today=date(2024, 2, 1))
    assert "CORPORATE_ACTION_UNRESOLVED" not in report.codes
