"""A second pair of eyes. Sentences in which he plainly says that a stock was bought or sold are found by rule, and compared with the
trades the AI recorded from the same letter. What has no counterpart is a possible miss."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

from ..evidence import sentences
from .names import Names, learn

_WE = r"\b(?:I|we)(?:['’]ve|\s+have|\s+had|\s+also|\s+just|\s+then|\s+did|\s+again|\s+already|\s+finally|\s+only)*\s+"
BOUGHT = re.compile(_WE + r"(?:bought|purchased|added|picked up|went long|jumped (?:on|into)|took a position)\b"
                    r"|\b(?:was|were|been|got|is now|are now)\s+(?:also\s+)?(?:added|purchased|bought)\b[^.]{0,60}\b(?:model|portfolio)\b"
                    r"|\b(?:goes|went|go)\s+in(?:to)?\s+the\s+(?:model|portfolio)\b|\badded\b[^.]{0,80}\bto\s+the\s+model\b", re.I)
SOLD = re.compile(_WE + r"(?:sold|unloaded|dumped|liquidated|covered|exited|got out of|checked out of|closed out)\b"
                  r"|\b(?:was|were|been|got|get|is|are)\s+(?:also\s+|now\s+)?(?:stopped|checked|taken|kicked|knocked)\s+out\b"
                  r"|\bhit\s+(?:the|my|our|its)\s+(?:\w+\s+)?stops?\b|\b(?:was|were)\s+sold\b[^.]{0,50}\b(?:model|portfolio)\b", re.I)
_NOT_YET = re.compile(r"\b(?:will|would|if|should|could|might|may|when|once|until|unless|wish|want(?:ed)? to|going to|plan\w* to|never|not|didn['’]t|don['’]t|before|had I|like to|love to|able to|who|whoever|anyone)\b", re.I)
_ASIDE = re.compile(r"\b(?:insiders?|analysts?|institutions?|funds?|company|companies|congress|people|traders|many|most|others?|they|he|she|investors?|buffet\w*|a chart|the chart|to (?:my|the|this) (?:list|charts?|site|watch))\b", re.I)


@dataclass
class Deed:
    passage_id: str
    issue_id: str
    day: str | None
    side: str                                       # bought | sold
    symbols: tuple[str, ...]
    sentence: str


def deeds(text: str, names: Names, day: str | None, charts: list[str]) -> list[tuple[str, tuple[str, ...], str]]:
    out, before = [], []
    for a, b in sentences(text):
        part = text[a:b]
        stocks = list(dict.fromkeys(s[2] for s in names.find(part, day)))
        for side, rule in (("bought", BOUGHT), ("sold", SOLD)):
            m = rule.search(part)
            if not m or _NOT_YET.search(part[max(0, m.start() - 45):m.start()] + " " + m[0][:24]) or (not stocks and _ASIDE.search(part[m.start():m.end() + 40])):
                continue
            about = stocks or (charts[:1] if len(set(charts)) == 1 else before[:1] if len(set(before)) == 1 else [])
            if about:
                out.append((side, tuple(about), part.strip()))
        before = stocks or before
    return out


def possible_misses(conn: sqlite3.Connection, names: Names | None = None) -> tuple[list[Deed], int]:
    """(what has no trade in the reading of its letter, how many such statements there are in all)"""
    names = names or learn(conn)
    charts: dict[str, list[str]] = {}
    for r in conn.execute("SELECT passage_id, symbol FROM shown_chart WHERE is_index=0 AND passage_id IS NOT NULL ORDER BY issue_id, ordinal"):
        charts.setdefault(r[0], []).append(r[1])
    known: dict[str, set[str]] = {}
    for r in conn.execute("SELECT r.issue_id, t.symbol_text, c.symbol FROM trade_report t JOIN record r ON r.id=t.record_id LEFT JOIN company c ON c.id=t.company_id WHERE r.status='active' AND t.classification IN ('executed','retrospective','ambiguous','unnamed')"):
        known.setdefault(r[0], set()).update(x for x in (r[1], r[2]) if x)
    missing, total = [], 0
    for p in conn.execute("SELECT p.id, p.issue_id, p.text, i.publication_date day FROM passage p JOIN issue i ON i.id=p.issue_id WHERE i.id=i.edition_group AND p.boilerplate=0 AND p.kind NOT IN ('chart_label','table') AND EXISTS (SELECT 1 FROM extraction e WHERE e.issue_id=i.id) ORDER BY i.publication_date, p.ordinal").fetchall():
        for side, symbols, sentence in deeds(p[2], names, p[3], charts.get(p[0], [])):
            total += 1
            if not set(symbols) & known.get(p[1], set()):
                missing.append(Deed(p[0], p[1], p[3], side, symbols, sentence))
    return missing, total
