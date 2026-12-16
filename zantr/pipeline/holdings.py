"""What he says the model portfolio holds. "The model is 100% in cash", "QLGC the lone model stock" and "the model now has PXLW, BRCD, MCDT,
NEWP and VRTS" settle which positions had ended by that day, also when he never wrote of the sale itself. Only sentences that name everything
the portfolio holds are used; "all of the model stocks (WLP, UNH) are hanging tough" may forget one. The portfolio ran until 20 July 2003."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass

from ..evidence import sentences
from .names import Names

ENDED = "2003-07-31"
_MODEL = re.compile(r"\bmodel\b|\b(?:the|this|our) portfolio\b|\blone portfolio\b", re.I)
_CASH = re.compile(r"""\b(?:is|now|still|remains?|remained|stays?|stayed|continues|been|back|went|put|puts|again)\b[^.;,]{0,40}\bcash\b | \bno\s+stocks\s+in\s+(?:it|the\s+model)\b | \b(?:is|now)\s+(?:now\s+)?empty\b
    | \bclosed\s+out\s+on\s+the\s+last\s+trading\s+day\b | \bno\s+model\s+stocks\b | \ball\s+model\s+stocks\s+got\s+checked\s+out\b""", re.I | re.X)
_SOLD_OUT = re.compile(r"\b(?:last|final)\s+(?:(?:two|three|four|one)\s+)?model\s+(?:portfolio\s+)?stocks?\b[^.;]{0,70}\b(?:checked|stopped)\s+out\b|\bexit our final\b", re.I)
_OPEN = re.compile(r"\babout\s+\d|\d\s+to\s+\d+\s?%|\bif\b|\bwhen(?:ever)?\b|\bwill be\b|\bshould\b|\bcould\b|\bhistorically\b|\bmostly\b|\bnearly\b|\bplenty\b|\bextra\b|\benough\b|\bsome cash\b", re.I)
_EXCEPT = re.compile(r"\bexcept\b|\bapart from\b|\bother than\b|\bcash\s+for\s+(?:one|two|more|the most)\b", re.I)
_NUMBER = {w: n for n, w in enumerate(("one", "two", "three", "four", "five", "six", "seven", "eight"), start=1)}
_COUNTED = re.compile(rf"\b(?:now\s+(?:has|contains|holds)|now\s+have|there\s+are|grand\s+total\s+of)\s+(?:these\s+)?(?P<a>{'|'.join(_NUMBER)}|\d)\s+stocks\b|\b(?P<b>{'|'.join(_NUMBER)})\s+stocks\s+are\s+now\s+in\b", re.I)
_LISTED = re.compile(r"\bmodel(?:\s+portfolio)?\s+now\s+has\b|\bthe\s+model\s+stocks\s+are\b", re.I)
_ALL_OUT = re.compile(r"^\W*all\s+(?:of\s+(?:the|our|my)\s+)?stocks\s+(?:were|got)\s+(?:checked|stopped)\s+out\b", re.I)          # said under the heading of the model portfolio
_STOPPED = re.compile(r"\bstocks?\b[^.;]{0,20}\b(?:to\s+)?hit\s+(?:the|their|my)\s+(?:respective\s+)?stops?\b|\ball\s+(?:of\s+the\s+)?model\s+stocks\s+(?:were|got)\s+(?:stopped|checked)\s+out\b", re.I)


@dataclass(frozen=True)
class Count:
    day: str
    passage_id: str
    sentence: str
    holds: frozenset[str]                           # symbols; empty when all is in cash
    stopped: bool = False                           # "caused the model stocks to hit the stops": the rest left at their stops

    def without(self, symbols: Iterable[str]) -> bool:
        return not self.holds & set(symbols)

    @property
    def words(self) -> str:
        return "the model portfolio held nothing but cash" if not self.holds else f"{' and '.join(sorted(self.holds)) if len(self.holds) < 3 else f'{len(self.holds)} other stocks'} {'was' if len(self.holds) == 1 else 'were'} all the model portfolio held"


def _near(text: str, at: re.Match, named: list[tuple[int, int, str]]) -> str | None:
    """The stock that "the lone" belongs to: "BRCD the lone portfolio stock" or "our lone model stock CHKP"."""
    gaps = [(at.start() - b, s) for a, b, s in named if b <= at.start()] + [(a - at.end(), s) for a, b, s in named if a >= at.end()]
    gap, symbol = min(gaps, default=(99, None))
    return symbol if gap <= 60 else None


def _held(text: str, after: str, names: Names, day: str) -> list[str] | None:
    """Everything the portfolio holds according to this sentence, or None when it does not say."""
    named = names.find(text, day)
    both = list(dict.fromkeys(s for _, _, s in [*named, *names.find(after, day)]))
    if m := _COUNTED.search(text):
        n = m["a"] or m["b"]
        wanted = int(n) if n.isdigit() else _NUMBER[n.lower()]
        own = list(dict.fromkeys(s for _, _, s in named))
        return own if len(own) == wanted else both if len(both) == wanted else None
    if m := re.search(r"\btwo\s+lone\b", text, re.I):
        return both if len(both) == 2 else None
    if m := re.search(r"\bleaves?\b|\bleft\s+only\b|\bonly\s+one\s+stock\s+remains\b", text, re.I):
        rest = [(a, b, s) for a, b, s in named if a >= m.end()]
        if rest and re.search(r"\blone\b|\bonly\b|\bin the model\b", text, re.I):
            return list(dict.fromkeys(s for _, _, s in rest))
    if m := re.search(r"\blone\b", text, re.I):
        symbol = _near(text, m, named)
        return [symbol] if symbol else None
    if (m := _LISTED.search(text)) and len(rest := list(dict.fromkeys(s for a, _, s in named if a >= m.end()))) > 1:
        return rest
    return None


def counts(conn: sqlite3.Connection, names: Names) -> list[Count]:
    """Every such statement in order of date."""
    out: list[Count] = []
    letters: dict[str, list] = {}
    for p in conn.execute("SELECT p.id, p.text, i.id issue, i.publication_date day FROM passage p JOIN issue i ON i.id=p.issue_id WHERE i.id=i.edition_group AND i.publication_date<=? AND p.boilerplate=0 ORDER BY i.publication_date, i.id, p.ordinal", (ENDED,)):
        letters.setdefault(p["issue"], []).extend((p["day"], p["id"], p["text"][a:b]) for a, b in sentences(p["text"]))
    for rows in letters.values():
        stopped = any((_STOPPED.search(t) and _MODEL.search(t)) or _ALL_OUT.search(t) for _, _, t in rows)
        for n, (day, passage, text) in enumerate(rows):
            after = rows[n + 1][2] if n + 1 < len(rows) else ""
            if _ALL_OUT.search(text):
                out.append(Count(day, passage, text, frozenset(), stopped))
                continue
            if not _MODEL.search(text) and not re.search(r"\blone stock\b", text, re.I):
                continue
            cash = next((m for m in _CASH.finditer(text) if not _OPEN.search(text[:m.end()]) or re.search(r"\bempty as it is now\b|\bcash stance like it did last week\b", text, re.I)), None)
            if (cash and not _EXCEPT.search(text)) or _SOLD_OUT.search(text):
                out.append(Count(day, passage, text, frozenset(), stopped))
            elif held := _held(text, after, names, day):
                out.append(Count(day, passage, text, frozenset(held)))
    return out


def ended(all_counts: list[Count], symbols: Iterable[str], after: str | None, before: str | None = None) -> Count | None:
    """The first statement after a day (and before another) from which follows that the portfolio no longer held this stock."""
    symbols = set(symbols)
    return next((c for c in all_counts if after and c.day > after and (before is None or c.day < before) and c.without(symbols)), None)
