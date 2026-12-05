import calendar
from functools import lru_cache
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional, Tuple

from .model import CENT, D, ONE, ZERO


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def money(value: Decimal) -> str:
    return format(cents(value), ",f")


def days360(start: date, end: date) -> int:
    d1 = min(start.day, 30)
    d2 = end.day
    if d2 == 31 and d1 == 30:
        d2 = 30
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + d2 - d1


def anniversary(start: date, years: int) -> date:
    year = start.year + years
    return date(year, start.month, min(start.day, calendar.monthrange(year, start.month)[1]))


def span(start: date, end: date, day_count: str) -> Tuple[Decimal, Decimal]:
    """Return (days, years) between two dates under a day count."""
    if day_count == "act365":
        days = D((end - start).days)
        return days, days / 365
    days = D(days360(start, end))
    return days, days / 360


def power(base: Decimal, exponent: Decimal) -> Decimal:
    if exponent == ZERO:
        return ONE
    return (exponent * base.ln()).exp()


@lru_cache(maxsize=200000)
def growth(start: date, end: date, rate: Decimal, accrual: str, day_count: str) -> Decimal:
    if end <= start:
        return ONE
    days, years = span(start, end, day_count)
    if accrual == "simple":
        return ONE + rate * years
    if accrual == "compound_exponent":
        return power(ONE + rate, years)
    if accrual == "compound_quarterly":
        return power(ONE + rate / 4, 4 * years)
    if accrual == "compound_daily":
        return power(ONE + rate / 365, days)
    whole = 0
    while whole < 1000:
        try:
            later = anniversary(start, whole + 1)
        except ValueError:
            break
        if later > end:
            break
        whole += 1
    rest = span(anniversary(start, whole), end, day_count)[1]
    return power(ONE + rate, D(whole)) * (ONE + rate * rest)


def irr_growth(start: date, end: date, rate: Decimal) -> Decimal:
    return growth(start, end, rate, "compound_exponent", "act365")
