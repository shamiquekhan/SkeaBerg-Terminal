"""Trading calendar.

Missing-session detection is only meaningful against a real session calendar.
NSE closes on weekends *and* on a shifting list of holidays, so a business-day
calendar alone will flag every public holiday as a data defect.

This module therefore takes the holiday list from configurable input rather than
asserting one. When no list is loaded, callers must report the limitation -- a
missing-session flag is then a *hint*, not a defect. Fabricating a holiday list
would be worse than having none.
"""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path


class TradingCalendar:
    def __init__(self, holidays: set[date] | None = None, name: str = "NSE") -> None:
        self.holidays = holidays or set()
        self.name = name

    @classmethod
    def from_csv(cls, path: Path | str, name: str = "NSE") -> TradingCalendar:
        p = Path(path)
        if not p.exists():
            return cls(name=name)
        holidays: set[date] = set()
        with p.open(newline="") as fh:
            for row in csv.DictReader(fh):
                raw = (row.get("date") or row.get("Date") or "").strip()
                if raw:
                    holidays.add(date.fromisoformat(raw))
        return cls(holidays=holidays, name=name)

    @property
    def has_holiday_list(self) -> bool:
        return bool(self.holidays)

    def is_session(self, d: date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def sessions(self, start: date, end: date) -> list[date]:
        if start > end:
            return []
        return [d for d in _daterange(start, end) if self.is_session(d)]

    def expected_count(self, start: date, end: date) -> int:
        return len(self.sessions(start, end))


def _daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)
