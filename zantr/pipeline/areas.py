"""His buy areas. From 2004 on, and above all from 2013 to 2025, he seldom writes "I bought at". He names the price above which a stock
is a buy, his "technical buy area" (TBA) or "buy point", and later reports how far it has run from there: "META surged another $25 from
my recent TBA". Both are read here by rule. A reported move says how his pick did. It is no proof of a purchase, and he mostly names
the ones that worked."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

from .. import db
from ..evidence import sentences
from ..util import stable_id
from .names import Names, learn

AREA = re.compile(r"\b(?:technical|trading)\s+buy\s+(?:area|point|zone)s?\s*\(\s*TBA(?:['’]?s)?\s*\)|\btechnical\s+buys?(?!\s+(?:area|point|zone|pivot|rating|of\b))(?:\s+signal)?\b|\bT\.?B\.?A\b\.?(?:['’]?s)?(?:\s+(?:buy\s+)?area)?|\bchat\s?room\s+(?:buy|note|pick|alert|selection|call)s?\b|\b(?:technical\s+|trading\s+)?buy\s*(?:area|point|zone|pivot)s?\b", re.I)
GLOSSARY = re.compile(r"^\W*TBA\W*(?:=|means|stands|is\s+(?:a\s+|my\s+)?(?:short|technical))", re.I)
_N = r"\d{1,4}(?:,\d{3})?(?:\.\d{1,2})?"
MONEY = re.compile(rf"\$\s?(?P<n>{_N})(?P<plus>\+)?(?!\d|\s*(?:million|billion|mil\b|bil\b|m\b|b\b|k\b|%))|(?<![\d$.,-])(?P<pct>\d{{1,4}}(?:\.\d+)?)\s?(?:%|percent)(?=\s+(?:gain|higher|move|in\b|from|since|above|up|run|rally|profit))", re.I)
_PRICE = rf"\$\s?(?P<lo>{_N})(?:\s*(?:-|–|—|to|and)\s*\$?\s?(?P<hi>{_N}))?"
PRICE_BEFORE = re.compile(rf"{_PRICE}(?:\s*(?:area|level|range))?\s+(?:(?:recent|original|prior|previous|initial|first|last|new|old|chat room|current|short|sell|short sell)\s+)*$", re.I)
PRICE_AFTER = re.compile(rf"^\W{{0,3}}(?:\([^)]{{0,30}}\)\s*)?(?:(?:for|on|in)\s+(?:this|the|that)\s+(?:stock|one|name|etf|issue)\s*|(?:for|on)\s+(?:it|me|us)\s*|(?:at any rate|now|tonight|here|today|listed|noted|shown|price|area)\s*,?\s*)*(?:would be|will be|should be|is now|is|are|was|were|of|at|around|near|over|above|:|=|comes? in at|sits? at)?(?:\s*(?:now|at|around|about|near|right at|just (?:over|above|under)|over|above|a move (?:over|above|through)|all[- ]time new highs at|new highs at|roughly|approximately))*\s*{_PRICE}", re.I)
_FILL = r"(?:\s*(?:points?|dollars?|per share|a share|higher|more|up|now|so far|today|yesterday|total|already|alone|or so|plus|each|and counting|on good volume|on strong volume|on heavy volume|this (?:week|month|morning)|last (?:week|month)|on (?:mon|tues|wednes|thurs|fri)day|at (?:one|its) (?:point|high|best)|in\s+(?:total\s+|additional\s+|nice\s+|solid\s+)?(?:gains?|profits?)|(?:total |nice |solid |strong |net )?(?:gains?|profits?|move|rally|run|advance|pop|jump|gainer)|(?:in|over|within)\s+(?:just\s+|only\s+|about\s+|under\s+|less than\s+|a little over\s+|the (?:last|past)\s+)*(?:a|an|one|two|three|four|five|six|seven|eight|nine|ten|\d+)(?:\s*(?:-|to|or)\s*(?:two|three|four|five|six|\d+))?\s*(?:few\s+|couple\s+(?:of\s+)?|short\s+)?(?:trading\s+)?(?:days?|weeks?|months?|sessions?)(?:\s+time)?|,|and))*"
_LINK = r"\s*(?:from|since|above|over|past|off|beyond|of|after|versus|than)\s+(?:(?:clearing|breaking(?:\s+out)?(?:\s+(?:of|from|through|above|over))?|hitting|triggering|crossing|moving (?:over|above|through)|its break(?:out)? (?:from|over|above)|the break (?:of|over))\s+)?"
BETWEEN = re.compile(rf"^{_FILL}{_LINK}(?:(?!\$)[\w'’.,&-]+\s+){{0,8}}$", re.I)
GAIN_AFTER = re.compile(rf"\bfor\s+(?:a|an|over|nearly|almost|another)\s+(?:[\w-]+\s+){{0,4}}?(?:\$\s?(?P<n>{_N})|(?P<pct>\d{{1,3}}(?:\.\d+)?)\s?%)\+?\s*(?:[\w-]+\s+){{0,3}}?(?:gain|move|profit|run|pop|advance|rally)s?\b|\b(?:and\s+)?(?:is|it's|it’s|was|are)\s+(?:now\s+|already\s+|still\s+)?up\s+(?:over\s+|nearly\s+|almost\s+|about\s+|around\s+|another\s+|an?\s+[\w-]+\s+)?(?:\$\s?(?P<n2>{_N})|(?P<pct2>\d{{1,3}}(?:\.\d+)?)\s?%)", re.I)
TO = re.compile(rf"^\s*(?:all the way\s+)?to\s+(?:over\s+|nearly\s+|almost\s+|about\s+|around\s+|as high as\s+|a high of\s+)?\$\s?(?P<to>{_N})", re.I)
NOW = re.compile(rf"\b(?:clos\w+|settl\w+|finish\w+|trad\w+|now|high)\b[^.$]{{0,50}}?\bat\s+(?:over\s+|nearly\s+|about\s+)?\$\s?(?P<now>{_N})|\b(?:rocketed|soared|ran|surged|moved|climbed|went|rallied|jumped|shot up|run)\s+(?:up\s+)?(?:all the way\s+)?to\s+(?:over\s+|nearly\s+|about\s+)?\$\s?(?P<now2>{_N})", re.I)
DOWN = re.compile(r"\b(?:down|dropped|fell|fallen|lost|losing|slipped|sank|plunged|tumbled|declined|below|under|pulled back|gave (?:back|up))\s+(?:(?:over|about|nearly|almost|another|around|as much as|more than|a|an|just|only|by|to|some|well)\s+)*$", re.I)
SHORT = re.compile(r"\bshort(?:s|ed|ing)?[ -](?:sell|sale|sold|side|position|trade|area|tba|selection|candidate|idea)s?\b|\bsell[ -]short\b|\bshorted\b|\bon the short side\b", re.I)
CLOSED = re.compile(r"\b(?:closed (?:out|several|our|my|these|this|it|some|the (?!day|week|session|month|year))\b|closing out|checked out|sold (?:my|our|this|it|all|some|out)|reduc\w+|exit\w*|took (?:some )?profits?|taking (?:some )?profits?|lock\w* in|stopped out|cash\w* in|book\w*)\b", re.I)
LATER = re.compile(r"\b(?:in|within|over)\s+(?:just\s+|only\s+|about\s+|under\s+|less than\s+|a little over\s+|the (?:last|past)\s+)*(?:a|an|one|two|three|four|five|six|seven|eight|nine|ten|\d+)(?:\s*(?:-|to|or)\s*(?:two|three|four|five|six|\d+))?\s*(?:few\s+|couple\s+(?:of\s+)?|short\s+)?(?:trading\s+)?(?:days?|weeks?|months?|sessions?)\b|\b(?:a|an|just|one|two|three|four|five|six|\d+)\s+(?:few\s+|couple\s+(?:of\s+)?|one\s+|two\s+|three\s+|four\s+)?(?:days?|weeks?|months?)\s+ago\b|\blast\s+(?:week|month|mon\w*|tues\w*|wednes\w*|thurs\w*|fri\w*|sun\w*)\b", re.I)
THIS = re.compile(r"\b(?:this|the|that|our|my)\s+(?:next\s+|recent\s+|new\s+|same\s+|leading\s+|hot\s+)?(?:stock|one|issue|name|etf|company|selection)\b|^\W*(?:it|which|the|next|stops?|buy|tba|technical|trading|new)\b|\b(?:it|it['’]s|which)\b", re.I)


@dataclass
class Area:
    start: int                                      # the sentence, inside the paragraph
    end: int
    symbol: str
    low: float | None = None                        # the buy area itself, when he writes it
    high: float | None = None
    gain: float | None = None                       # dollars a share from there, as he says; a loss is negative
    percent: float | None = None
    reached: float | None = None                    # the price it had come to
    short: bool = False
    closed: bool = False                            # he says in the same sentence that it was sold or reduced
    span: str = ""


def _n(text: str | None) -> float | None:
    return float(text.replace(",", "")) if text else None


def areas(text: str, names: Names, day: str | None, charts: list[str]) -> list[Area]:
    """Every buy area with a price or a result in one paragraph. `charts` are the stocks whose charts follow this paragraph."""
    out: list[Area] = []
    before: list[str] = []                          # stocks of the sentence before
    for a, b in sentences(text):
        part = text[a:b]
        stocks = names.find(part, day)
        hits = [] if GLOSSARY.search(part) else [m for m in AREA.finditer(part)]
        done = 0
        for i, m in enumerate(hits):
            nxt = hits[i + 1].start() if i + 1 < len(hits) else len(part)
            left, right = part[done:m.start()], part[m.end():nxt]
            found = Area(a, b, "")
            # "the buy point on Nvidia is $150": the stock comes after the words
            about = next((s for s in stocks if m.end() <= s[0] <= m.end() + 9 and re.fullmatch(r"\s*(?:on|for|in)\s+", part[m.end():s[0]])), None)
            at = m.start()                          # where the words about the area begin
            if p := PRICE_BEFORE.search(left):
                found.low, found.high, at = _n(p["lo"]), _n(p["hi"]), done + p.start()
            elif p := PRICE_AFTER.search(right := right if about is None else part[about[1]:nxt]):
                found.low, found.high = _n(p["lo"]), _n(p["hi"])
                if t := TO.search(right[p.end():]):
                    found.reached = _n(t["to"])
            money = [g for g in MONEY.finditer(part, done, at) if BETWEEN.search(part[g.end():at]) and not re.search(r"stopped out|checked out", part[g.end():at], re.I)]
            where = at
            if money:
                g = money[-1]
                where = g.start()
                value = _n(g["n"]) if g["n"] else None
                fell = bool(DOWN.search(part[max(0, g.start() - 45):g.start()])) and not re.match(r"[^$]{0,25}\b(?:gains?|profits?)\b", part[g.end():at], re.I)
                found.gain, found.percent = (value, None) if value is not None else (None, _n(g["pct"]))
                if fell:
                    found.gain, found.percent = -found.gain if found.gain else found.gain, -found.percent if found.percent else found.percent
            elif g := GAIN_AFTER.search(right):
                found.gain, found.percent = _n(g["n"] or g["n2"]), _n(g["pct"] or g["pct2"])
            # "from my buy area of $222 to $240" is a way travelled, "a buy point of $97 to $101" a range
            if found.low and found.high and found.high > found.low and ((found.gain and abs(found.high - found.low - found.gain) <= max(1.5, 0.15 * found.gain)) or (found.high > 1.04 * found.low and re.search(r"\b(?:from|since)\s+(?:\w+\s+){0,3}$", part[done:at]))):
                found.reached, found.high = found.high, None
            if found.reached is None and found.low and (t := NOW.search(right)):
                found.reached = _n(t["now"] or t["now2"])
            named = [about] if about else [s for s in stocks if done <= s[0] and s[1] <= where]
            if named:
                found.symbol = named[-1][2]
            elif i and done and out and out[-1].start == a and not [s for s in stocks if s[0] < where]:
                found.symbol = out[-1].symbol
            elif not stocks or stocks[0][0] > where:
                if THIS.search(part[:where] or part):
                    found.symbol = charts[0] if len(set(charts)) == 1 else before[0] if len(set(before)) == 1 else ""
            near = part[max(0, where - 90):m.end() + 30]
            found.short = bool(SHORT.search(near))
            if found.short and found.gain is not None:
                found.gain = abs(found.gain)
            own = part[(named[-1][0] if named and named[-1][1] <= where else max(0, where - 70)):m.end()]
            found.closed = bool(CLOSED.search(own) or CLOSED.search(part[max(0, (named[-1][0] if named else where) - 45):where]))
            found.span = (t[0] if (t := LATER.search(part, where, min(len(part), m.end() + 60))) else "")
            done = m.end()
            if not found.symbol or (found.low is None and found.gain is None and found.percent is None):
                continue
            if found.gain is not None and found.low and abs(found.gain) >= 3 * found.low:
                continue                            # the two figures cannot belong together
            out.append(found)
        before = [s[2] for s in stocks] or before
    return out


def run(conn: sqlite3.Connection, names: Names | None = None) -> dict:
    """Read again from scratch each time: it takes about a second for 25 years."""
    names = names or learn(conn)
    charts: dict[str, list[str]] = {}
    for r in conn.execute("SELECT passage_id, symbol FROM shown_chart WHERE is_index=0 AND passage_id IS NOT NULL ORDER BY issue_id, ordinal"):
        charts.setdefault(r["passage_id"], []).append(r["symbol"])
    rows = []
    for p in conn.execute("SELECT p.id, p.issue_id, p.text, i.publication_date day FROM passage p JOIN issue i ON i.id=p.issue_id WHERE i.id=i.edition_group AND p.kind NOT IN ('chart_label','table')").fetchall():
        if not AREA.search(p["text"]):
            continue
        for n, a in enumerate(areas(p["text"], names, p["day"], charts.get(p["id"], []))):
            rows.append((stable_id("bya", p["id"], str(a.start), a.symbol, str(n)), p["issue_id"], p["id"], a.start, a.end, p["day"], a.symbol, a.low, a.high, a.gain, a.percent, a.reached, a.short, a.closed, a.span))
    with db.transaction(conn):
        conn.execute("DELETE FROM buy_area")
        conn.executemany("INSERT INTO buy_area(id, issue_id, passage_id, char_start, char_end, published_on, symbol, low, high, gain, percent, reached, short, closed, span) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        # the same stock as the chart with this symbol that was printed nearest in time
        conn.execute("""UPDATE buy_area SET company_id=COALESCE(
            (SELECT s.company_id FROM shown_chart s JOIN issue i ON i.id=s.issue_id WHERE s.symbol=buy_area.symbol AND s.company_id IS NOT NULL ORDER BY ABS(julianday(i.publication_date)-julianday(buy_area.published_on)) LIMIT 1),
            (SELECT a.company_id FROM company_alias a WHERE a.alias=buy_area.symbol AND a.kind='symbol' LIMIT 1))""")
    return {"buy_areas": len(rows), "buy_area_results": sum(r[9] is not None or r[10] is not None for r in rows)}
