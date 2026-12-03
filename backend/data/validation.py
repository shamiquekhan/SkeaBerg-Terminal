"""Bar validation.

Principle: **never silently repair market data**. Either the batch is clean, or
it is stored with explicit quality flags, or -- for defects that make the series
unusable -- it is rejected.

``severity`` drives that decision:
  * CRITICAL -- the series cannot be trusted at all (duplicates, impossible OHLC,
    non-positive prices, wrong ordering). ``strict=True`` raises.
  * WARNING  -- the series is usable but caveated. Always surfaced, never hidden.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
from pydantic import BaseModel, Field

from backend.data.calendar import TradingCalendar
from backend.domain.corporate_actions import CorporateAction

# Index volume is often zero/missing in free feeds; it is not a data defect.
INDEX_SYMBOLS = {"NIFTY50", "NIFTYBANK", "NIFTYIT", "SENSEX"}


class Issue(BaseModel):
    code: str
    severity: str  # "CRITICAL" | "WARNING"
    detail: str
    date: str | None = None


class ValidationReport(BaseModel):
    symbol: str
    rows: int
    issues: list[Issue] = Field(default_factory=list)
    calendar: str = "NSE"
    holiday_list_loaded: bool = False

    @property
    def critical(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "CRITICAL"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "WARNING"]

    @property
    def ok(self) -> bool:
        return not self.critical

    @property
    def codes(self) -> list[str]:
        seen: list[str] = []
        for i in self.issues:
            if i.code not in seen:
                seen.append(i.code)
        return seen


class DataQualityError(ValueError):
    def __init__(self, report: ValidationReport) -> None:
        codes = ", ".join(sorted({i.code for i in report.critical}))
        super().__init__(f"{report.symbol}: rejected batch with critical defects: {codes}")
        self.report = report


def validate_bars(
    bars: pd.DataFrame,
    symbol: str,
    *,
    calendar: TradingCalendar | None = None,
    actions: list[CorporateAction] | None = None,
    jump_threshold: float = 0.35,
    today: date | None = None,
) -> ValidationReport:
    cal = calendar or TradingCalendar()
    report = ValidationReport(
        symbol=symbol.upper(),
        rows=len(bars),
        calendar=cal.name,
        holiday_list_loaded=cal.has_holiday_list,
    )
    if bars.empty:
        report.issues.append(Issue(code="MISSING_SESSION", severity="WARNING", detail="series is empty"))
        return report

    # -- ordering and duplication --------------------------------------------
    dates = bars["date"].tolist()
    if dates != sorted(dates):
        report.issues.append(
            Issue(code="UNVERIFIED_TIMESTAMP", severity="CRITICAL", detail="bars are not in ascending date order")
        )
    dupes = bars["date"][bars["date"].duplicated()].tolist()
    if dupes:
        report.issues.append(
            Issue(
                code="DUPLICATE_BAR",
                severity="CRITICAL",
                detail=f"{len(dupes)} duplicated date(s), first {dupes[0]}",
                date=str(dupes[0]),
            )
        )

    # -- timestamp shape ------------------------------------------------------
    # NOTE: pd.Timestamp subclasses datetime, so isinstance() alone would accept
    # timezone-aware timestamps as if they were exchange dates.
    for d in dates[:1]:
        if isinstance(d, pd.Timestamp) and d.tzinfo is not None:
            report.issues.append(
                Issue(
                    code="UNVERIFIED_TIMESTAMP",
                    severity="CRITICAL",
                    detail="daily bars must carry exchange trading dates, not timezone-aware timestamps",
                )
            )
        elif type(d) is not date:
            report.issues.append(
                Issue(
                    code="UNVERIFIED_TIMESTAMP",
                    severity="CRITICAL",
                    detail=f"date column is {type(d).__name__}, expected datetime.date",
                )
            )

    horizon = today or date.today()
    plain_dates = [d for d in dates if type(d) is date]
    if any(d > horizon for d in plain_dates):
        report.issues.append(
            Issue(code="UNVERIFIED_TIMESTAMP", severity="WARNING", detail="series contains dates in the future")
        )

    # -- price sanity ---------------------------------------------------------
    bad_ohlc = bars[(bars["high"] < bars["low"]) | (bars["high"] < bars[["open", "close"]].max(axis=1)) | (bars["low"] > bars[["open", "close"]].min(axis=1))]
    if not bad_ohlc.empty:
        report.issues.append(
            Issue(
                code="OHLC_INCONSISTENT",
                severity="CRITICAL",
                detail=f"{len(bad_ohlc)} row(s) violate high/low bounds, first {bad_ohlc['date'].iloc[0]}",
                date=str(bad_ohlc["date"].iloc[0]),
            )
        )

    non_positive = bars[(bars[["open", "high", "low", "close"]] <= 0).any(axis=1)]
    if not non_positive.empty:
        report.issues.append(
            Issue(
                code="ZERO_OR_NEGATIVE_PRICE",
                severity="CRITICAL",
                detail=f"{len(non_positive)} row(s) with non-positive price",
                date=str(non_positive["date"].iloc[0]),
            )
        )

    if report.symbol not in INDEX_SYMBOLS and (bars["volume"].fillna(0) <= 0).any():
        report.issues.append(
            Issue(code="VOLUME_MISSING", severity="WARNING", detail="some sessions report zero or missing volume")
        )

    # -- session continuity ---------------------------------------------------
    first, last = dates[0], dates[-1]
    expected = cal.expected_count(first, last)
    missing = expected - len(bars)
    if missing > 0:
        detail = f"{missing} expected session(s) absent between {first} and {last}"
        if not cal.has_holiday_list:
            detail += (
                "; no holiday calendar loaded, so exchange holidays may be counted as gaps"
            )
        report.issues.append(Issue(code="MISSING_SESSION", severity="WARNING", detail=detail))

    # -- unexplained jumps ----------------------------------------------------
    if actions is not None and len(bars) > 1:
        close = bars["close"].astype("float64")
        rets = close.pct_change()
        action_dates = {a.ex_date for a in actions if a.symbol.upper() == report.symbol}
        unexplained = [
            (bars["date"].iloc[i], float(r))
            for i, r in enumerate(rets)
            if i > 0 and pd.notna(r) and abs(r) > jump_threshold and bars["date"].iloc[i] not in action_dates
        ]
        if unexplained:
            d, r = unexplained[0]
            report.issues.append(
                Issue(
                    code="CORPORATE_ACTION_UNRESOLVED",
                    severity="WARNING",
                    detail=f"{len(unexplained)} move(s) beyond {jump_threshold:.0%} with no recorded action, first {r:+.1%}",
                    date=str(d),
                )
            )

    return report


def assert_clean(report: ValidationReport) -> ValidationReport:
    if not report.ok:
        raise DataQualityError(report)
    return report
