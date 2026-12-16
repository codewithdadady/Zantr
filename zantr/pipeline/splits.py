"""Stock splits he announces with their day: "RMBS trades tomorrow at a 4 for 1 split". Without them a purchase at $219 and a sale at
$101 look like a loss, when it was a gain. Only splits whose day is clear from his words are taken."""

from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta

from .. import db
from ..evidence import sentences
from ..util import stable_id
from .names import Names, learn

_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "ten": 10, "twenty": 20}
_COUNT = r"\d{1,2}|" + "|".join(_WORDS)
RATIO = re.compile(rf"\b(?P<a>{_COUNT})\s*(?:-\s*)?(?:for|:)(?:\s*-)?\s*(?P<b>1|one|2|two)\b", re.I)
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_TOMORROW = re.compile(r"\b(?:trad\w+|split\w*|beg[iu]n\w*)\b[^.]{0,45}\btomorrow\b|\btomorrow['’]?s\b[^.]{0,20}\bsplit|\bsplits? tomorrow\b", re.I)
_OF_MONTH = re.compile(r"\b(?:trade\w*|split\w*|paid|payable|effective|due)\b[^.]{0,40}\bon (?:the )?(?P<d>\d{1,2})(?:st|nd|rd|th)? of (?:this|the) month\b", re.I)
_ON_DATE = re.compile(rf"\bon (?P<m>{'|'.join(_MONTHS)}) (?P<d>\d{{1,2}})(?:st|nd|rd|th)?\b", re.I)
_ON_DAY = re.compile(rf"\b(?:splits?|due and payable|due|payable|trades?)\b[^.]{{0,30}}\bon (?P<dow>{'|'.join(_DAYS[:5])})\b", re.I)
_DONE = re.compile(r"\b(?:split|did (?:its|their)|completed (?:its|their|a)|finally)\b[^.]{0,40}\b(?:today|this morning)\b|\btoday\b[^.]{0,25}\b(?:split (?:its|their)|did (?:its|their)|completed)\b", re.I)
_NEWS = re.compile(r"\b(?:announc\w*|news|report\w*|declar\w*|plans?|set(?:s|ting)? (?:a|another)|could|may|might|if|hear|rumou?r\w*|expect\w*)\b", re.I)


def _next_trading_day(d: date) -> date:
    d += timedelta(days=1)
    return d + timedelta(days=(7 - d.weekday()) % 7) if d.weekday() >= 5 else d


def when(text: str, published: date) -> date | None:
    """The first day with the new price, if his sentence says which day that is."""
    if _TOMORROW.search(text):
        return _next_trading_day(published)
    try:
        if m := _OF_MONTH.search(text):
            return published.replace(day=int(m["d"]))
        if (m := _ON_DATE.search(text)) and re.search(r"\bsplit", text, re.I):
            month = _MONTHS.index(m["m"].lower()) + 1
            return date(published.year + (month < published.month - 6), month, int(m["d"]))
    except ValueError:
        return None
    if (m := _ON_DAY.search(text)) and not _NEWS.search(text):
        ahead = (_DAYS.index(m["dow"].lower()) - published.weekday()) % 7
        return published + timedelta(days=ahead or 7)
    return published if _DONE.search(text) and not _NEWS.search(text) and published.weekday() < 5 else None


def found_in(text: str, published: date, names: Names, charts: list[str]) -> list[tuple[str, date, float, str]]:
    out, before = [], []
    for a, b in sentences(text):
        part = text[a:b]
        named = names.find(part, published.isoformat())
        stocks, ratio = [s[2] for s in named], RATIO.search(part)
        if ratio and re.search(r"\bsplit", part, re.I) and (day := when(part, published)):
            new, old = (_WORDS.get(ratio[k].lower()) or int(ratio[k]) for k in ("a", "b"))
            near = [s[2] for s in named if s[1] <= ratio.start() and ratio.start() - s[1] <= 60][-1:]             # the stock named just before the ratio
            mine = set(near) or set(stocks) or set(charts) or set(before)
            if len(mine) == 1 and 1 < new / old <= 20:
                out.append((mine.pop(), day, new / old, part.strip()))
        before = stocks or before
    return out


def run(conn: sqlite3.Connection, names: Names | None = None) -> dict:
    from .companies import _actions
    names = names or learn(conn)
    charts: dict[str, list[str]] = {}
    for r in conn.execute("SELECT passage_id, symbol FROM shown_chart WHERE is_index=0 AND passage_id IS NOT NULL ORDER BY issue_id, ordinal"):
        charts.setdefault(r["passage_id"], []).append(r["symbol"])
    rows: dict[tuple[str, str], tuple] = {}
    for p in conn.execute("SELECT p.id, p.text, i.publication_date day FROM passage p JOIN issue i ON i.id=p.issue_id WHERE i.id=i.edition_group AND i.publication_date IS NOT NULL AND p.text LIKE '%split%' ORDER BY i.publication_date").fetchall():
        for symbol, day, ratio, _ in found_in(p["text"], date.fromisoformat(p["day"]), names, charts.get(p["id"], [])):
            rows[symbol, day.isoformat()] = (stable_id("act", "split", symbol, day.isoformat()), symbol, day.isoformat(), "split", ratio, f"his letter of {p['day']}")
    with db.transaction(conn):
        conn.execute("DELETE FROM corporate_action WHERE kind='split' AND source LIKE 'his letter of %'")
        # a split that came with price data, or that a person entered, counts before one read from a letter
        known = [(r["symbol"], r["date"]) for r in conn.execute("SELECT symbol, date FROM corporate_action WHERE kind IN ('split','reverse_split')")]
        fresh = [r for r in rows.values() if not any(s == r[1] and abs((date.fromisoformat(d) - date.fromisoformat(r[2])).days) <= 5 for s, d in known)]
        conn.executemany("INSERT OR IGNORE INTO corporate_action(id, symbol, date, kind, ratio, source) VALUES (?,?,?,?,?,?)", fresh)
        _actions(conn)
    return {"splits_in_letters": len(fresh)}
