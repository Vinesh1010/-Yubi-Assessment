"""Term sheet + exact cash-flow schedule.

Money is held as exact Fractions *per 100 of original face*; the float fast path and
the Decimal reference path are both derived from them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from functools import lru_cache

from .calendars import BDC, CALENDARS, adjust
from .daycount import DayCount
from .errors import BondError
from .schedule import generate_schedule

FACE = Fraction(100)


def _d(x) -> date:
    if isinstance(x, date):
        return x
    try:
        return date.fromisoformat(str(x))
    except ValueError:
        raise BondError(f"invalid date '{x}' (use YYYY-MM-DD)")


def _frac(x, what: str) -> Fraction:
    try:
        return Fraction(str(x).strip())
    except (ValueError, ZeroDivisionError):
        raise BondError(f"invalid number for {what}: {x!r}")


@dataclass(frozen=True)
class Bond:
    issue: date
    maturity: date
    coupon_pct: Fraction                 # annual coupon in percent, e.g. 7.25
    freq: int = 2
    day_count: DayCount = DayCount.D30_360
    bdc: BDC = BDC.UNADJUSTED
    calendar: str = "NONE"
    eom: bool = False
    amortization: tuple[tuple[date, Fraction], ...] = ()   # (date, % of original face repaid)
    name: str = field(default="", compare=False)

    def __post_init__(self):
        if self.freq not in (1, 2, 4, 12):
            raise BondError("frequency must be 1, 2, 4 or 12")
        if self.maturity <= self.issue:
            raise BondError("maturity must be after issue date")
        if self.coupon_pct < 0 or self.coupon_pct > 100:
            raise BondError("coupon must be within 0-100%")
        if self.calendar not in CALENDARS:
            raise BondError(f"calendar must be one of {CALENDARS}")
        if sum((p for _, p in self.amortization), Fraction(0)) >= 100:
            raise BondError("amortisation must total < 100% (the remainder is repaid at maturity)")
        if any(p <= 0 for _, p in self.amortization):
            raise BondError("amortisation percentages must be positive")
        if self.amortization:                                   # fail at construction, not at first pricing
            interior = set(generate_schedule(self.issue, self.maturity, self.freq, self.eom)[1:-1])
            for ad, _ in self.amortization:
                if ad not in interior:
                    raise BondError(f"amortisation date {ad} is not an interior coupon date")

    @classmethod
    def from_dict(cls, d: dict) -> "Bond":
        try:
            am = tuple(sorted((_d(a["date"]), _frac(a["pct"], "amortization pct"))
                              for a in d.get("amortization", []) or []))
            return cls(
                issue=_d(d["issue_date"]), maturity=_d(d["maturity_date"]),
                coupon_pct=_frac(d.get("coupon", 0), "coupon"),
                freq=int(d.get("frequency", 2)),
                day_count=DayCount.parse(d.get("day_count", "30/360")),
                bdc=BDC.parse(d.get("bdc", "UNADJUSTED")),
                calendar=str(d.get("calendar", "NONE")).upper(),
                eom=bool(d.get("eom", False)), amortization=am, name=str(d.get("name", "")),
            )
        except KeyError as e:
            raise BondError(f"missing field {e.args[0]}")
        except (TypeError, ValueError) as e:
            if isinstance(e, BondError):
                raise
            raise BondError(f"bad term sheet: {e}")

    @property
    def rate(self) -> Fraction:
        return self.coupon_pct / 100


@dataclass(frozen=True)
class Period:
    ps: date            # notional period start (may precede issue for a stub)
    pe: date            # period end = coupon date (unadjusted)
    start: date         # actual accrual start = max(ps, issue)
    pay: date           # payment date after business-day adjustment
    outstanding: Fraction
    coupon: Fraction    # per 100 original face
    principal: Fraction


@lru_cache(maxsize=16384)
def build_periods(bond: Bond, after: date | None = None) -> tuple[Period, ...]:
    """Cash-flow periods. With ``after`` set, periods ending on/before it are skipped
    (outstanding notional is still tracked) - the hot path only needs live periods."""
    dates = generate_schedule(bond.issue, bond.maturity, bond.freq, bond.eom)
    amort = dict(bond.amortization)
    valid = set(dates[1:-1])
    for ad in amort:
        if ad not in valid:
            raise BondError(f"amortisation date {ad} is not an interior coupon date")
    out, periods = FACE, []
    for ps, pe in zip(dates, dates[1:]):
        if after is not None and pe <= after:
            if pe in amort:
                out -= FACE * amort[pe] / 100
            continue
        start = max(ps, bond.issue)
        yf = bond.day_count.year_fraction(start, pe, ref=(ps, pe), freq=bond.freq)
        coupon = out * bond.rate * yf
        principal = out if pe == bond.maturity else FACE * amort.get(pe, Fraction(0)) / 100
        periods.append(Period(ps, pe, start, adjust(pe, bond.bdc, bond.calendar), out, coupon, principal))
        out -= principal
    return tuple(periods)
