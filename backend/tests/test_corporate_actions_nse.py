"""NSE corporate-action parsing.

These fixtures are the exact subject shapes NSE's corporate-actions endpoint
returns. A parser bug here would rewrite historical prices, so each ratio is
asserted explicitly rather than round-tripped through the same helper.
"""

from __future__ import annotations

from datetime import date

from backend.data.corporate_actions_nse import parse_actions, parse_subject


def test_bonus_ratios_are_share_ratios_not_new_for_old():
    assert parse_subject("Bonus 1:1") == ("bonus", 2.0, None)
    assert parse_subject("Bonus 1:2") == ("bonus", 1.5, None)
    assert parse_subject("Bonus 4:1") == ("bonus", 5.0, None)
    assert parse_subject("Bonus 3:1") == ("bonus", 4.0, None)


def test_face_value_split_uses_old_over_new():
    assert parse_subject(
        "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"
    ) == ("split", 5.0, None)
    assert parse_subject(
        "Face Value Split (Sub-Division) - From Rs 5/- Per Share To Re 1/- Per Share"
    ) == ("split", 5.0, None)
    assert parse_subject(
        "Face Value Split (Sub-Division) - From Rs 2/- Per Share To Re 1/- Per Share"
    ) == ("split", 2.0, None)


def test_dividend_amounts_are_parsed_and_summed():
    assert parse_subject("Dividend - Rs 19.50 Per Share") == ("dividend", None, 19.5)
    assert parse_subject("Interim Dividend - Re 1 Per Share") == ("dividend", None, 1.0)
    assert parse_subject(
        "Dividend - Rs 13 Per Share/Special Dividend - Rs 3 Per Share"
    ) == ("dividend", None, 16.0)
    assert parse_subject(
        "Interim Dividend Rs 11 Per Share/ Special Dividend Rs 46 Per Share"
    ) == ("dividend", None, 57.0)


def test_unhandled_events_are_ignored_not_guessed():
    for subject in [
        "Demerger",
        "Buy Back",
        "Annual General Meeting",
        "Rights 3:25 @ Premium Rs 1799/-",
        "",
    ]:
        assert parse_subject(subject) is None


def test_parse_actions_filters_series_and_universe_and_deduplicates():
    rows = [
        {
            "symbol": "HDFCBANK",
            "series": "EQ",
            "exDate": "26-Aug-2025",
            "subject": "Bonus 1:1",
        },
        {
            "symbol": "HDFCBANK",
            "series": "EQ",
            "exDate": "26-Aug-2025",
            "subject": "Bonus 1:1",
        },
        {
            "symbol": "HDFCBANK",
            "series": "GS",
            "exDate": "26-Aug-2025",
            "subject": "Bonus 1:1",
        },
        {
            "symbol": "NOTINUNIVERSE",
            "series": "EQ",
            "exDate": "26-Aug-2025",
            "subject": "Bonus 1:1",
        },
        {
            "symbol": "TCS",
            "series": "EQ",
            "exDate": "19-Jan-2024",
            "subject": "Dividend - Rs 27 Per Share",
        },
    ]

    actions = parse_actions(rows, symbols={"HDFCBANK", "TCS"})
    assert [(a.symbol, a.ex_date, a.action_type) for a in actions] == [
        ("HDFCBANK", date(2025, 8, 26), "bonus"),
        ("TCS", date(2024, 1, 19), "dividend"),
    ]
    assert actions[0].ratio == 2.0
    assert actions[1].amount == 27.0
    assert actions[0].source == "nse_corporate_actions"
