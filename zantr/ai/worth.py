"""Which letters deserve the careful model first. Counted from his words: purchases and sales, the model portfolio, how much is in
cash, stops, and what he teaches. Letters that only comment on the market and show charts come after them."""

from __future__ import annotations

import re
import sqlite3

_DEED = re.compile(r"\b(?:I|we)(?:['’]ve|\s+have|\s+had|\s+also|\s+just|\s+then|\s+only)*\s+(?:bought|purchased|added|picked up|went long|went short|shorted|sold|covered|unloaded|dumped|closed (?!the day)|exited|liquidated|trimmed|reduced|raised|checked out|got out|stopped out|took|own(?:ed)?|hold|held|bailed|jumped)\b"
                   r"|\bstopped out\b|\bchecked out of\b|\b(?:added|sold|bought|went|goes|go|put|place\w*)\b[^.]{0,60}\b(?:model|portfolio)\b|\b(?:my|our)\s+(?:position|shares|holdings|account|portfolio|stop)s?\b", re.I)
_MODEL = re.compile(r"\bmodel\s+(?:portfolio|stocks?)\b|\bin the model\b|\bto the model\b", re.I)
_CASH = re.compile(r"\b\d{1,3}\s?%\s+(?:in\s+)?(?:cash|invested|margin|long|short)\b|\b(?:all|mostly|fully|totally|heav(?:y|ily)|high levels of|100%)\s+(?:in\s+)?(?:cash|invested)\b|\bton of cash\b|\bon margin\b|\bcash is (?:king|best|the best)\b", re.I)
_TEACH = re.compile(r"\b(?:lessons?|mistakes?|disciplin\w*|patien(?:ce|t)|emotions?|greed\w*|fear\w*|psycholog\w*|golden rules?|my rules?|never (?:buy|chase|hold|add|sell|short)|always (?:sell|buy|cut|use|set)|cut(?:ting)? (?:your |my )?loss\w*|risk management|over-?trad\w*|money management|when I (?:first|was|started)|years ago I|I(?:'ve| have) learned|teach\w*|seminar)\b", re.I)


def signals(text: str) -> int:
    """0 for a plain letter. From 2 on it is worth the careful reading first."""
    return min(6, 2 * len(_DEED.findall(text))) + min(4, 2 * len(_MODEL.findall(text))) + min(4, 2 * len(_CASH.findall(text))) + min(4, len(_TEACH.findall(text)))


def rich(conn: sqlite3.Connection) -> dict[str, int]:
    text: dict[str, list[str]] = {}
    for r in conn.execute("SELECT p.issue_id, p.text FROM passage p JOIN issue i ON i.id=p.issue_id WHERE i.id=i.edition_group AND p.kind NOT IN ('chart_label','table') AND p.boilerplate=0"):
        text.setdefault(r[0], []).append(r[1])
    return {k: signals("\n".join(v)) for k, v in text.items()}


MODEL_PORTFOLIO_UNTIL = "2003-08"                   # until then nearly every letter reports on it


def first(conn: sqlite3.Connection) -> set[str]:
    """The letters that deserve the careful model before all others."""
    days = {r[0]: r[1] or "9999" for r in conn.execute("SELECT id, publication_date FROM issue")}
    return {i for i, n in rich(conn).items() if n or days.get(i, "9999") < MODEL_PORTFOLIO_UNTIL}
