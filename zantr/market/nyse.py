"""New York trading days, worked out by rule. Used to count sessions and to notice impossible trade dates."""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache

# Unscheduled full-day closures since 1990.
SPECIAL = {date(1994, 4, 27), date(2001, 9, 11), date(2001, 9, 12), date(2001, 9, 13), date(2001, 9, 14), date(2004, 6, 11), date(2007, 1, 2),
           date(2012, 10, 29), date(2012, 10, 30), date(2018, 12, 5), date(2025, 1, 9)}


def _nth(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _easter(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


def _observed(d: date) -> date | None:
    if d.weekday() == 5:
        return None if (d.month, d.day) == (1, 1) else d - timedelta(days=1)   # a Saturday New Year's Day is not made up
    return d + timedelta(days=1) if d.weekday() == 6 else d


@lru_cache
def holidays(year: int) -> frozenset[date]:
    memorial = date(year, 5, 31)
    days = [_observed(date(year, 1, 1)), _nth(year, 2, 0, 3), _easter(year) - timedelta(days=2), memorial - timedelta(days=memorial.weekday()),
            _observed(date(year, 7, 4)), _nth(year, 9, 0, 1), _nth(year, 11, 3, 4), _observed(date(year, 12, 25))]
    if year >= 1998:
        days.append(_nth(year, 1, 0, 3))
    if year >= 2022:
        days.append(_observed(date(year, 6, 19)))
    return frozenset(d for d in days if d) | frozenset(d for d in SPECIAL if d.year == year)


def is_open(d: date) -> bool:
    return d.weekday() < 5 and d not in holidays(d.year)


def sessions_between(start: date, end: date) -> int:
    """Trading days after `start`, up to and including `end`. Bought and sold the same day is 0."""
    n, d = 0, start + timedelta(days=1)
    while d <= end:
        n += is_open(d)
        d += timedelta(days=1)
    return n
