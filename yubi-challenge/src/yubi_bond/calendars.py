"""Business-day calendars and adjustment conventions."""
from __future__ import annotations

from datetime import date, timedelta
from enum import Enum

from .errors import BondError


class BDC(str, Enum):
    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"

    @classmethod
    def parse(cls, s: str) -> "BDC":
        try:
            return cls(str(s).strip().upper().replace(" ", "_"))
        except ValueError:
            raise BondError(f"unknown business-day convention '{s}'. Options: {[m.value for m in cls]}")


# Fixed-date Indian national holidays only (lunar/festival dates change yearly and must
# be supplied by the caller as an explicit list in production).
_IN_FIXED = {(1, 26), (8, 15), (10, 2), (12, 25)}


def is_business_day(d: date, calendar: str) -> bool:
    if calendar == "NONE":
        return True
    if d.weekday() >= 5:
        return False
    if calendar == "IN-FIXED" and (d.month, d.day) in _IN_FIXED:
        return False
    return True


def adjust(d: date, bdc: BDC, calendar: str) -> date:
    if bdc is BDC.UNADJUSTED or is_business_day(d, calendar):
        return d
    step = timedelta(days=-1 if bdc is BDC.PRECEDING else 1)
    x = d
    while not is_business_day(x, calendar):
        x += step
    if bdc is BDC.MODIFIED_FOLLOWING and x.month != d.month:
        x = d
        while not is_business_day(x, calendar):
            x -= timedelta(days=1)
    return x


CALENDARS = ("NONE", "WEEKENDS", "IN-FIXED")
