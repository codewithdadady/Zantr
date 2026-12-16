from datetime import date

import pytest

from zantr.pipeline.dates import (
    choose_publication_date,
    date_from_name,
    find_dates,
    resolve_event_date,
    trading_day,
)
from zantr.pipeline.quantities import (
    parse_exposure,
    parse_money,
    parse_percent,
    parse_price,
    parse_quantity,
    parse_return,
)

TODAY = date(2026, 12, 13)


@pytest.mark.parametrize("text,iso,precision", [
    ("Sunday, March 13, 2005", "2005-03-13", "day"),
    ("March 13th 2005", "2005-03-13", "day"),
    ("13 March 2005", "2005-03-13", "day"),
    ("Sept. 4, 1999", "1999-09-04", "day"),
    ("For the week of 3/13/05", "2005-03-13", "day"),
    ("2005-03-13", "2005-03-13", "day"),
    ("March 2005 letter", "2005-03-01", "month"),
])
def test_find_dates(text, iso, precision):
    hit = find_dates(text, today=TODAY)[0]
    assert (hit.iso, hit.precision) == (iso, precision)


def test_wrong_weekday_is_noticed():
    assert find_dates("Monday, March 13, 2005", today=TODAY)[0].weekday_ok is False
    assert find_dates("Sunday, March 13, 2005", today=TODAY)[0].weekday_ok is True


def test_impossible_dates_are_ignored():
    assert find_dates("February 31, 2005", today=TODAY) == []
    assert find_dates("ratio 1-2-3 and 45/8/900", today=TODAY) == []


@pytest.mark.parametrize("name,iso,precision", [
    ("zanger_2005-03-13.pdf", "2005-03-13", "day"),
    ("20050313.pdf", "2005-03-13", "day"),
    ("031305.pdf", "2005-03-13", "day"),
    ("03-13-05 newsletter.html", "2005-03-13", "day"),
    ("Newsletter March 13, 2005.pdf", "2005-03-13", "day"),
    ("13Mar2005.txt", "2005-03-13", "day"),
    ("2005 March.pdf", "2005-03-01", "month"),
    ("2005", "2005-01-01", "year"),
    ("issue-412.pdf", None, None),
    ("IMG_0231.jpg", None, None),
])
def test_names(name, iso, precision):
    hit = date_from_name(name, today=TODAY)
    assert (hit and hit.iso, hit and hit.precision) == (iso, precision)


def _hits(*pairs):
    out = []
    for where, text in pairs:
        out += find_dates(text, where=where, today=TODAY) if where == "masthead" else [date_from_name(text, where=where, today=TODAY)]
    return out


def test_masthead_beats_filename_and_conflict_is_flagged():
    d = choose_publication_date(_hits(("masthead", "Sunday, March 13, 2005"), ("filename", "2005-06-01.pdf")))
    assert (d.iso, d.basis, d.conflict) == ("2005-03-13", "masthead", True)
    assert len(d.candidates) == 2


def test_agreeing_sources_are_not_a_conflict():
    d = choose_publication_date(_hits(("masthead", "March 13, 2005"), ("filename", "03-13-05.pdf"), ("folder", "2005")))
    assert (d.iso, d.conflict) == ("2005-03-13", False)


def test_ambiguous_order_is_settled_by_a_second_source():
    d = choose_publication_date(_hits(("masthead", "04/03/2005"), ("filename", "2005-03-04.pdf")))
    assert (d.iso, d.conflict) == ("2005-03-04", False)
    d = choose_publication_date(_hits(("masthead", "04/03/2005")))
    assert d.iso == "2005-04-03" and "also possible" in d.notes[0]


def test_no_date_stays_unknown():
    d = choose_publication_date([])
    assert (d.iso, d.precision) == (None, "unknown")


@pytest.mark.parametrize("text,iso,precision", [
    ("on Friday", "2005-03-11", "day"),
    ("last Tuesday", "2005-03-08", "day"),
    ("today", "2005-03-11", "approximate"),                 # the market was closed
    ("March 3rd", "2005-03-03", "day"),
    ("on 12/28", "2004-12-28", "day"),
    ("back in November", "2004-11-01", "month"),
    ("last week", "2005-03-07", "approximate"),             # he writes on Sunday about the week that has just ended
    ("Thursday of last week", "2005-03-10", "day"),
    ("tomorrow", "2005-03-14", "approximate"),
    ("last night", "2005-03-12", "day"),
    ("8 trading days ago", "2005-03-03", "approximate"),
    ("in just 10 weeks", "2004-12-31", "approximate"),        # a Sunday, so the Friday before
    ("at the open", "2005-03-11", "approximate"),
    ("three weeks ago", "2005-02-20", "approximate"),
    ("a few days ago", "2005-03-13", "approximate"),
    ("Sunday", "2005-03-13", "approximate"),
    ("", None, "unknown"),
    ("when it broke out", None, "unknown"),
])
def test_event_dates(text, iso, precision):
    d = resolve_event_date(text, "2005-03-13")          # a Sunday
    assert (d.iso, d.precision) == (iso, precision)


@pytest.mark.parametrize("text,iso,precision", [
    ("Monday", "2005-03-14", "day"),
    ("on Wednesday morning", "2005-03-16", "day"),
    ("last Friday", "2005-03-11", "day"),                    # what lies behind him stays behind him
    ("tomorrow", "2005-03-14", "approximate"),
])
def test_what_he_announces_lies_ahead(text, iso, precision):
    d = resolve_event_date(text, "2005-03-13", ahead=True)
    assert (d.iso, d.precision) == (iso, precision)


@pytest.mark.parametrize("text", ["1999", "back in 1999", "in 1999 at that time"])
def test_a_year_alone_is_a_date_too(text):
    d = resolve_event_date(text, "2001-10-14")
    assert (d.iso, d.precision) == ("1999-01-01", "year")


def test_a_holiday_is_no_trading_day():
    assert trading_day(date(2017, 4, 16)) == date(2017, 4, 13)            # Easter Sunday: the Friday before was Good Friday
    assert trading_day(date(2001, 9, 14)) == date(2001, 9, 10) and trading_day(date(2005, 3, 9)) == date(2005, 3, 9)


def test_earlier_in_the_week_is_the_week_he_writes_about():
    assert [resolve_event_date("earlier in the week", d).iso for d in ("2024-02-19", "2024-02-18", "2024-02-21")] == ["2024-02-12", "2024-02-12", "2024-02-19"]       # a Monday looks back at the week before
    assert resolve_event_date("earlier this week", "2024-02-21").precision == "approximate"


def test_last_week_in_a_letter_of_wednesday_is_the_week_before():
    assert [resolve_event_date(w, "2005-03-16").iso for w in ("last week", "Monday of last week", "Monday")] == ["2005-03-07", "2005-03-07", "2005-03-14"]


def test_relative_event_date_needs_a_day_precise_issue():
    assert resolve_event_date("on Friday", "2005-03-01", "month").iso is None


@pytest.mark.parametrize("text,low,high,approx", [
    ("$45.50", 45.5, 45.5, False),
    ("45 1/8", 45.125, 45.125, False),
    ("45-1/2", 45.5, 45.5, False),
    ("45 and 3/8", 45.375, 45.375, False),
    ("1,245.50", 1245.5, 1245.5, False),
    ("$45 to $46", 45, 46, False),
    ("45-46", 45, 46, False),
    ("45.20-45.80", 45.2, 45.8, False),
    ("118-20", 118, 120, False),
    ("around $45", 45, 45, True),
    ("the 45 area", 45, 45, True),
    ("mid 40s", None, None, True),
    ("", None, None, False),
    ("broke out", None, None, False),
    ("45, 52 and 60", None, None, False),
    ("7/8", 0.875, 0.875, False),
])
def test_prices(text, low, high, approx):
    p = parse_price(text)
    assert (p.low, p.high, p.approx) == (low, high, approx)


def test_percentages_returns_and_money():
    assert parse_percent("25-30%") == (25, 30)
    assert parse_percent("up 45% or 50% from the low") == (None, None)
    assert parse_return("a 120% gain") == 120
    assert parse_return("took an 8% loss") == -8
    assert parse_return("8%", "loss") == -8
    assert parse_return("25-30%") is None
    assert parse_money("$1.2 million") == 1_200_000
    assert parse_money("lost $35,000") == -35_000
    assert parse_money("$250K") == 250_000
    assert parse_money("from $10 to $20") is None


@pytest.mark.parametrize("text,value,unit", [
    ("5,000 shares", 5000, "shares"),
    ("10k shares", 10000, "shares"),
    ("half", 50, "pct_of_position"),
    ("sold 1/3 of it", pytest.approx(33.333, abs=0.01), "pct_of_position"),
    ("25% of my account", 25, "pct_of_portfolio"),
    ("the rest", None, "unknown"),
    ("", None, "unknown"),
])
def test_quantities(text, value, unit):
    assert parse_quantity(text) == (value, unit)


@pytest.mark.parametrize("text,low,high", [
    ("75% cash", 25, 25),
    ("100% in cash", 0, 0),
    ("all cash", 0, 0),
    ("50% invested", 50, 50),
    ("180% margined long", 180, 180),
    ("fully invested", 100, 100),
    ("mostly cash", None, None),
    ("up 20% this year", None, None),
    ("20% invested and 80% in cash", 20, 20),                  # the two parts of a whole
    ("15% biotechs, 20% REITs and the rest in cash", 35, 35),
    ("70% - 80% cash", 20, 30),
])
def test_exposure(text, low, high):
    assert parse_exposure(text) == (low, high)
