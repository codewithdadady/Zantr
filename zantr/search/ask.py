"""Ask Dan Zanger Archive.

1. plan      read the question with fixed rules: periods, stocks, topics, and whether it needs counting
2. gather    original passages by words and meaning, plus results from the tested analytics code
3. compose   the AI writes short blocks, each citing what it rests on
4. check     every citation must exist, every quotation must be on the page, every number must be in a cited item;
             a block that fails is removed and the reader is told
Without AI, steps 1 and 2 still run and the evidence itself is shown.
"""

from __future__ import annotations

import re
import sqlite3
from calendar import monthrange
from collections import Counter
from dataclasses import asdict, dataclass, field

from pydantic import ValidationError

from .. import db
from ..ai import prompts, provider
from ..ai.schemas import Strict, json_schema
from ..analytics import performance
from ..config import Settings
from ..evidence import _tokens, locate
from ..taxonomy import patterns
from ..util import loads, normalise
from . import find

MAX_EVIDENCE = 36


class Block(Strict):
    kind: str
    text: str
    cites: list[str]


class Answer(Strict):
    blocks: list[Block]
    follow_ups: list[str]


KINDS = ("finding", "quote", "pattern", "inference", "disagreement", "gap")


@dataclass
class Plan:
    question: str
    periods: list[tuple[str, str]] = field(default_factory=list)          # ISO start and end
    compare: bool = False
    symbols: list[str] = field(default_factory=list)
    terms: list[str] = field(default_factory=list)
    asked: list[str] = field(default_factory=list)                        # topics the question only paraphrases
    wants: list[str] = field(default_factory=list)                        # which calculated results to add
    follow_up: bool = False


# ───────────────────────────── 1. plan ─────────────────────────────

_YEAR = r"(?:19[89]\d|20[0-4]\d)"
# How people ask about a topic, which is rarely how he writes about it. These words lead to the records about the topic.
_ASKED: list[tuple[str, tuple[str, ...]]] = [
    (r"(?:start|begin|resume)\w* (?:trading|buying|again)|(?:trad|buy)\w* again|(?:get|go|come|jump|step)\w* back|re-?ent(?:er|ry)\w*|back (?:in(?:to)?|to) (?:the )?market|return\w* to (?:the )?(?:market|trading)|more aggressive", ("cash:getting-back-in",)),
    (r"in cash|raise\w* cash|hold\w* cash|all[- ]cash", ("cash:sitting-in-cash", "cash:cash-as-a-position")),
    (r"stay\w* out|sit\w* out|sideline\w*|not (?:to )?trade|avoid\w* (?:the )?market|stop\w* trading|do\w* nothing|inactiv\w*", ("cash:when-not-to-trade", "cash:sitting-in-cash", "decision:not-trading")),
    (r"reduc\w* (?:his )?(?:exposure|positions?|risk)|pull\w* back (?:his )?(?:exposure|risk)|cut\w* (?:his )?exposure", ("cash:reducing-exposure", "method:portfolio-exposure")),
    (r"surviv\w*|bear markets?|protect\w* (?:his |your |my )?(?:capital|money|account)", ("cash:surviving-bear-markets", "cash:protecting-capital", "lesson:how-to-survive")),
    (r"(?:find|pick|choos|select|identif|spot|discover)\w* (?:\w+ ){0,4}(?:stocks?|leaders?|winners?)|what attracts|\d{3}\s?% (?:winner|gain|move)", ("method:stock-selection", "decision:discovering-stocks", "decision:spotting-leaders", "decision:what-attracts-him", "lesson:stock-selection")),
    (r"fundamentals?|earnings|sales growth", ("method:fundamentals",)),
    (r"when (?:does|did|to|should) (?:he |i |you )?(?:buy|enter)|entr(?:y|ies)|enter\w*|buy point|timing (?:of )?(?:his )?(?:buys|purchases)", ("method:entries", "decision:entry-timing", "lesson:entries")),
    (r"stop[- ]?loss\w*|\bstops?\b(?! trading)|invalidat\w*", ("method:stop-losses", "decision:stop-placement", "lesson:risk-management")),
    (r"position siz\w*|how (?:much|large|big) (?:does|did|is|are|a)|size (?:of )?(?:his )?positions?", ("method:position-sizing", "decision:position-size", "lesson:position-sizing")),
    (r"risk(?:s|ed|ing)?\b", ("method:risk-management", "lesson:risk-management")),
    (r"add\w* to (?:\w+ ){0,3}(?:winn\w+|positions?|trades?|stocks?)|pyramid\w*|scal\w+ in", ("method:adding-to-winners", "decision:adding-to-winners")),
    (r"tak\w* (?:\w+ )?profits?|profit[- ]taking|sell\w* into strength|partial", ("method:profit-taking", "decision:taking-partial-profits", "lesson:exits")),
    (r"when (?:does|did|to|should) (?:he |i |you )?(?:sell|exit)|exit\w*|get\w* out|sell\w* rules?", ("method:exits", "decision:exiting-completely", "lesson:exits")),
    (r"cut\w* loss\w*|cut\w* (?:\w+ )?losers?|small loss\w*|accept\w* loss\w*", ("decision:cutting-losers", "psychology:accepting-losses")),
    (r"fail\w* break\w*|break\w*outs? (?:that )?fail", ("decision:failed-breakouts", "market_topic:breakout-failures")),
    (r"chart[- ]reading|read\w* (?:\w+ ){0,2}charts?|stud\w+ (?:\w+ ){0,3}charts?", ("method:studying-charts", "lesson:how-to-study-charts", "lesson:chart-reading")),
    (r"improv\w*|get\w* better|beginners?|learn\w* to trade", ("lesson:how-to-improve", "lesson:learning-from-past-trades")),
    (r"consistent\w*", ("lesson:becoming-consistently-profitable", "psychology:consistency")),
    (r"mistakes?", ("lesson:mistakes-to-avoid", "psychology:learning-from-mistakes")),
    (r"losing streaks?|draw-?downs?|string of loss\w*", ("psychology:losing-streaks", "psychology:accepting-losses")),
    (r"emotion\w*|mindset|psycholog\w*|mental\w*", ("psychology:emotional-control", "psychology:discipline", "psychology:patience")),
    (r"fomo|chas(?:e|ing)\b|miss(?:ing|ed) (?:out|a move|the move)", ("psychology:fear-of-missing-out",)),
    (r"uncertain\w*|ambig\w*|not sure", ("psychology:uncertainty", "decision:uncertainty")),
]
_RESULTS = r"results?|perform\w*|returns?|win rate|profit factor|expectancy|best|worst|most profitable|did (?:well|best|worst)|worked best"


_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_PARTS = {"spring": (3, 6), "summer": (6, 9), "fall": (9, 12), "autumn": (9, 12), "early": (1, 4), "beginning of": (1, 3), "start of": (1, 3), "mid": (5, 8), "late": (9, 12), "end of": (10, 12),
          "first half of": (1, 6), "second half of": (7, 12), "first quarter of": (1, 3), "second quarter of": (4, 6), "third quarter of": (7, 9), "fourth quarter of": (10, 12), "last quarter of": (10, 12)}
_PART = re.compile(rf"\b(?:(?P<part>{'|'.join(sorted(_PARTS, key=len, reverse=True))}|winter|{'|'.join(_MONTHS)})(?:\s+(?:of|in)|\s*-)?(?:\s+the)?\s+(?P<y>{_YEAR}))\b")


def _part_of_year(m: re.Match) -> tuple[str, str]:
    """"The spring of 2000", "March 2001", "late 2007": the months meant, not the whole year."""
    y, part = int(m["y"]), m["part"]
    if part == "winter":                                # the winter of 2001 runs into 2002; he may also mean its first months
        return f"{y}-01-01", f"{y + 1}-03-31"
    a, b = _PARTS.get(part) or (_MONTHS.index(part) + 1,) * 2
    return f"{y}-{a:02d}-01", f"{y}-{b:02d}-{monthrange(y, b)[1]}"


def plan(conn: sqlite3.Connection, question: str, previous: Plan | None = None) -> Plan:
    q = question.strip()
    low = q.lower()
    p = Plan(q)
    for m in re.finditer(rf"\b(?:between|from)\s+({_YEAR})\s+(?:and|to|until|-)\s+({_YEAR})\b|\b({_YEAR})\s*[-–]\s*({_YEAR})\b", low):
        a, b = (m[1], m[2]) if m[1] else (m[3], m[4])
        p.periods.append((f"{min(a, b)}-01-01", f"{max(a, b)}-12-31"))
    if not p.periods:
        p.periods = list(dict.fromkeys(_part_of_year(m) for m in _PART.finditer(low)))
    used = {y for s, e in p.periods for y in (s[:4], e[:4])}
    for m in re.finditer(rf"\b({_YEAR})s?\b", low):
        if m[1] in used:
            continue
        if m.group(0).endswith("s") and m[1].endswith("0"):
            p.periods.append((f"{m[1]}-01-01", f"{int(m[1]) + 9}-12-31"))
        else:
            p.periods.append((f"{m[1]}-01-01", f"{m[1]}-12-31"))
    p.compare = len(p.periods) >= 2 and bool(re.search(r"\b(compar\w+|versus|vs\.?|differ\w*|chang\w+|than|between|evol\w+)\b", low))
    known = {r["symbol"]: r["symbol"] for r in conn.execute("SELECT DISTINCT alias symbol FROM company_alias WHERE kind='symbol' UNION SELECT DISTINCT symbol FROM passage_symbol")}
    p.symbols = list(dict.fromkeys(s for s in re.findall(r"\$?\b([A-Z]{1,5})\b", q) if s in known and (len(s) > 1 or f"${s}" in q)))
    for r in conn.execute("SELECT a.alias, c.symbol FROM company_alias a JOIN company c ON c.id=a.company_id WHERE a.kind='name' AND length(a.alias) >= 4 AND c.symbol != ''"):
        if re.search(rf"(?<!\w){re.escape(r['alias'].lower())}(?!\w)", low) and r["symbol"] not in p.symbols:
            p.symbols.append(r["symbol"])
    p.terms = [tid for tid, pattern in patterns() if pattern.search(q)]
    for t in conn.execute("SELECT id, name FROM term WHERE origin='archive' AND length(name) >= 5"):
        if t["name"].lower() in low:
            p.terms.append(t["id"])
    real = {r["id"] for r in conn.execute("SELECT id FROM term")}
    p.asked = [tid for pattern, ids in _ASKED if re.search(rf"\b(?:{pattern})", low) for tid in ids if tid in real and tid not in p.terms]

    trades = bool(re.search(r"\b(trades?|positions?|losers?|winners?|losses|wins|examples?)\b", low))
    counting = bool(re.search(r"\b(how many|how often|all (?:the |his |of his )?(?:documented |known )?\w*\s?(?:trades|winners|losers|positions)|list|show me|every|which trades|percentage|average|number of)\b", low))
    ranked = bool(re.search(r"\b(?:biggest|best|largest|top|greatest|most profitable|worst|most successful|highest)\b", low))
    trades = trades or (ranked and bool(re.search(r"\b(?:loss|win|gain|profit)s?\b", low)))
    if trades and (counting or ranked) and re.search(r"\blos(?:ing|ers?|ses|s|t)\b|went wrong|mistake|\bworst\b", low):
        p.wants.append("losers")
    if trades and (counting or ranked) and re.search(r"\bwin(?:ning|ners?|s)?\b|\bbest\b|\bgains?\b|\bprofit\w*|biggest trades?|largest trades?|most successful", low):
        p.wants.append("winners")
    if re.search(r"fail\w* break|break\w*outs? (?:that )?fail", low):
        p.wants.append("failed_breakouts")
    if trades and counting and not p.wants:
        p.wants.append("trades")
    if re.search(_RESULTS, low) or re.search(r"how many .*trades", low):
        for word, by in (("environment|regime|bull|bear|market condition|choppy", "regime"), ("setup|pattern|base", "setup"), ("sector|industr|group", "sector"), (r"\byears?\b|each year|over time", "year"), ("holding|how long", "holding")):
            if re.search(word, low):
                p.wants.append(f"by_{by}")
        if re.search(r"trad|result|perform|win rate|profit|expectancy|return", low) and "statistics" not in p.wants:
            p.wants.append("statistics")
    if previous and not (p.symbols or p.terms or p.periods) or (previous and re.match(r"(?i)\s*(and|what about|how about|why|when|also|then|so|what else)\b", q) and len(q.split()) <= 12):
        p.follow_up = True
        p.symbols = p.symbols or previous.symbols
        p.terms, p.asked = p.terms or previous.terms, p.asked or ([] if p.terms else previous.asked)
        p.periods = p.periods or previous.periods
        p.wants = p.wants or (previous.wants if len(q.split()) <= 6 else [])
    return p


# ───────────────────────────── 2. gather ─────────────────────────────

_GENERAL = re.compile(r"(?i)\b(philosoph\w*|approach\w*|styles?|method\w*|strateg\w*|systems?|rules?|principles?|lessons?|advice|wisdom|mindset|teach\w*|chang\w+|evol\w+)\b")


# Questions about a kind of statement rather than a word. What was read from the letters carries the kind, so "where does he warn"
# finds his warnings whatever words they use. Each entry: how it is asked, then which notes, market notes and stock remarks belong to it.
_KINDS: list[tuple[str, str]] = [
    (r"\bwarn\w*|\bdanger\w*|\bcareful\b|red flags?|\bthreat\w*|\bbad markets?\b", "SELECT record_id FROM note WHERE speaker='dan' AND kind IN ('warning','rant','failure_sign') UNION SELECT record_id FROM market_note WHERE advises_cash=1 OR stance='bearish'"),
    (r"\b[1-9]\d{2,3}\s?%|\bdoubl\w+|\btripl\w+|\bupside\b|\bbig(?:gest)? (?:winners?|moves?)\b|\bpotential\b|multi-?bagger", "SELECT record_id FROM mention WHERE kind IN ('upside_view','leadership') UNION SELECT record_id FROM record_term WHERE term_id='method:stock-selection'"),
    (r"\bimprov\w*|\bskills?\b|get better|\bpracti[cs]\w*|\bstud(?:y|ying|ies)\b|\bbeginners?\b|\bhomework\b|\blearn\w*", "SELECT record_id FROM note WHERE speaker='dan' AND domain='lesson' AND kind IN ('advice','tip','lesson','rule') UNION SELECT record_id FROM record_term WHERE term_id IN (SELECT id FROM term WHERE kind='lesson' AND (name LIKE '%improve%' OR name LIKE '%chart%'))"),
    (r"\bcash\b|\binvested\b|\bexposure\b|\bsidelines?\b|\bmargin\b", "SELECT record_id FROM market_note WHERE exposure_low IS NOT NULL OR posture IN ('all_cash','mostly_cash','aggressive')"),
    (r"\bmistakes?\b|\bregret\w*|\badmit\w*|\bblame\w*", "SELECT record_id FROM note WHERE json_extract(detail,'$.admits_mistake')=1"),
    (r"\brants?\b|\bangry\b|\bfrustrat\w*|\bopinions?\b", "SELECT record_id FROM note WHERE speaker='dan' AND kind IN ('rant','opinion')"),
]


def _of_kind(conn: sqlite3.Connection, question: str, a: str | None, b: str | None) -> list[dict]:
    """The most repeated statements of the kinds a question asks for, one passage each."""
    out: list[dict] = []
    for pattern, which in _KINDS:
        if re.search(pattern, question, re.I):
            out += db.rows(conn, f"""{find._SELECT} WHERE p.id IN (SELECT pid FROM (SELECT MIN(c.passage_id) pid, COUNT(DISTINCT r.issue_id) k FROM record r JOIN citation c ON c.record_id=r.id AND c.field IS NULL
                WHERE r.status='active' AND r.id IN ({which}) {'AND r.published_on>=?' if a else ''} {'AND r.published_on<=?' if b else ''} GROUP BY lower(c.quote) ORDER BY k DESC, r.published_on LIMIT 14)) ORDER BY i.publication_date""", [*([a] if a else []), *([b] if b else [])])
    return out


def _bare(question: str) -> str:
    """The question without years and without the words that only address the archive."""
    text = re.sub(rf"\b{_YEAR}s?\b|\b(dan|zanger|zanger's|dan's|newsletters?|archive|show|me|all|documented|what|does|did|how|his|he|about|say|said|compare|versus|vs|which|find|original|passages?|examples?)\b", " ", question, flags=re.I)
    return re.sub(r"[^\w\s'%$.-]", " ", text)


def _behind(conn: sqlite3.Connection, calculated: list[dict]) -> list[dict]:
    """What he wrote about the trades at the top of a ranked list: the purchase, the stops and the sale, with his reasons."""
    ids = [r["id"] for c in calculated if c["view"] == "trades" for r in c["data"]["rows"][:4]]
    out: list[dict] = []
    for i in ids:
        out += db.rows(conn, f"""{find._SELECT} WHERE p.id IN (SELECT c.passage_id FROM episode_event v JOIN episode_event_source s ON s.episode_event_id=v.id JOIN citation c ON c.record_id=s.event_record_id
            WHERE v.episode_id=? AND v.type IN ('entry','reentry','exit','stop_hit','partial_exit'))
            ORDER BY i.publication_date, p.ordinal LIMIT 4""", (i,))
        out += db.rows(conn, f"""{find._SELECT} WHERE p.id IN (SELECT c.passage_id FROM episode_event v JOIN episode_event_source s ON s.episode_event_id=v.id JOIN citation c ON c.record_id=s.event_record_id
            WHERE v.episode_id=? AND v.type IN ('stop_move','target','initial_stop') UNION SELECT c.passage_id FROM trade_reason w JOIN episode_report er ON er.report_id=w.report_id JOIN citation c ON c.id=w.citation_id WHERE er.episode_id=?)
            ORDER BY i.publication_date, p.ordinal LIMIT 6""", (i, i))
    return out


def _evidence(conn: sqlite3.Connection, p: Plan, filters: dict, previous: Plan | None, calculated: list[dict] = ()) -> list[dict]:
    """Passages from every requested period, spread over issues so one issue cannot fill the answer."""
    text = f"{previous.question} {p.question}" if p.follow_up and previous else p.question
    text = _bare(text)
    start, end = filters.get("start"), filters.get("end")
    spans = p.periods if p.periods else [(start, end)]
    about = find.subject(conn, text)
    topics = list(dict.fromkeys([*p.terms, *p.asked]))[:8]
    each = MAX_EVIDENCE // max(1, min(len(spans), 4))
    general = not topics and (_GENERAL.search(p.question) or not about.weights)
    out: list[dict] = []
    seen: set[str] = set()
    wording: Counter = Counter()

    def take(hits: list[dict], room: int, period: int) -> int:
        per_issue: Counter = Counter()
        n = 0
        for h in hits:
            if n >= room:
                break
            if h["id"] in seen or per_issue[h["edition_group"]] >= 3 or h["kind"] == "heading" and len(h["text"].split()) < 6:
                continue
            if wording[h["norm_hash"]] >= 2 or wording[h["edition_group"], h["norm_hash"]]:      # a sentence he reprints is shown twice at most
                continue
            wording.update([h["norm_hash"], (h["edition_group"], h["norm_hash"])])
            seen.add(h["id"])
            per_issue[h["edition_group"]] += 1
            out.append({**h, "period": period})
            n += 1
        return n

    if "winners" in p.wants or "losers" in p.wants:
        take(_behind(conn, list(calculated)), 16, 0)
    for n, (a, b) in enumerate(spans[:4]):
        symbol = (filters.get("symbol") or (p.symbols[0] if len(p.symbols) == 1 else None))
        where = find.Where(start=a, end=b, symbol=symbol, term=filters.get("term"))
        hits = find.passages(conn, text, where, limit=each * 2)["hits"] if text.strip() else []
        most = each // 2 if topics else each * 2 // 3      # the rest is kept for what was read about the topics themselves
        if symbol is None and hits:                 # sharing one common word with the question is not being about it
            share = find.matched_share(conn, about, [h["id"] for h in hits])
            hits = [h for h in hits if share[h["id"]] >= (0.4 if topics else 0.3) or (not topics and "meaning" in h["found_by"])]
        room = each - take(hits, most, n)
        room -= take(_of_kind(conn, p.question, a, b), max(0, min(14, room)), n)
        if general:                                 # his method as a whole: what he calls essential, most repeated first
            rows = db.rows(conn, f"""{find._SELECT} WHERE p.id IN (SELECT pid FROM (SELECT MIN(c.passage_id) pid, COUNT(DISTINCT r.issue_id) k FROM note t JOIN record r ON r.id=t.record_id JOIN citation c ON c.record_id=r.id AND c.field IS NULL
                WHERE r.status='active' AND t.speaker='dan' AND t.domain IN ('methodology','psychology','cash','lesson','decision') AND json_extract(t.detail,'$.importance')='core' {'AND r.published_on>=?' if a else ''} {'AND r.published_on<=?' if b else ''}
                GROUP BY t.statement ORDER BY k DESC LIMIT 14))""", [*([a] if a else []), *([b] if b else [])])
            room -= take(rows, max(0, room), n)
        per_topic = max(3, min(14, room // max(1, len(topics))))
        for tid in topics:                          # passages the extraction linked to the topic, whatever words they use
            rows = db.rows(conn, f"{find._SELECT} WHERE p.id IN (SELECT c.passage_id FROM citation c JOIN record r ON r.id=c.record_id JOIN record_term rt ON rt.record_id=r.id WHERE rt.term_id=? AND r.status='active' "
                                 f"{'AND r.published_on>=?' if a else ''} {'AND r.published_on<=?' if b else ''}) ORDER BY i.publication_date LIMIT 400", [tid, *([a] if a else []), *([b] if b else [])])
            first: dict[str, dict] = {}
            for r in rows:                          # every different statement before any repetition, and the repetitions spread over time
                first.setdefault(r["norm_hash"], r)
            rest = [r for r in rows if first[r["norm_hash"]] is not r]
            different = list(first.values())
            order = different[::max(1, len(different) // per_topic)] + different + rest[::max(1, len(rest) // per_topic)]
            room -= take(order, max(0, min(per_topic, room)), n)
        if symbol is None and p.symbols:
            for s in p.symbols[:4]:
                room -= take(find.passages(conn, text, find.Where(start=a, end=b, symbol=s), limit=12)["hits"], max(0, min(8, room)), n)
    out.sort(key=lambda h: (h["period"], h["publication_date"] or "9999", h["ordinal"]))
    return [{"key": f"E{i}", "passage_id": h["id"], "issue_id": h["issue_id"], "issue_title": h["issue_title"], "date": h["publication_date"], "precision": h["date_precision"], "page": h["page"], "section": h["section"],
             "text": h["text"], "scanned": h["text_method"] == "ocr", "period": h["period"]} for i, h in enumerate(out, start=1)]


def _fmt(v: float | None, unit: str) -> str:
    if v is None:
        return "not available"
    return {"percent": f"{v:+.1f}%", "R": f"{v:+.2f}R", "usd": f"${v:,.0f}", "ratio": f"{v:.2f}"}.get(unit, f"{v:.1f} {unit}")


def _narrowing(conn: sqlite3.Connection, p: Plan, filters: dict) -> dict[str, tuple[str, str]]:
    """Topics a trade can carry (setup, sector, industry, market) that the question or the reader names. Two of one kind
    would have to be joined with "or", which is a comparison, so those are left to the grouped results."""
    ids = [filters["term"]] if filters.get("term") else p.terms
    by_kind: dict[str, list[tuple[str, str]]] = {}
    for tid in ids:
        t = db.one(conn, "SELECT id, kind, name FROM term WHERE id=?", (tid,))
        if t and t["kind"] in ("setup", "sector", "industry", "regime"):
            by_kind.setdefault(t["kind"], []).append((t["id"], t["name"]))
    return {k: v[0] for k, v in by_kind.items() if len(v) == 1}


def _calculated(conn: sqlite3.Connection, p: Plan, filters: dict) -> list[dict]:
    """Exact results from the database. The text is what the AI may cite; the data is what the page draws."""
    out: list[dict] = []
    narrow = _narrowing(conn, p, filters) if p.wants else {}

    def add(title: str, text: str, view: str, data: dict) -> None:
        out.append({"key": f"S{len(out) + 1}", "title": title, "text": text, "view": view, "data": data})

    spans = p.periods or [(filters.get("start"), filters.get("end"))]
    for a, b in spans[:4]:
        base = {"start": a, "end": b, "date_basis": "first_report", "symbol": filters.get("symbol") or (p.symbols[0] if len(p.symbols) == 1 else None)}
        years = f" ({a[:4]}{'' if a[:4] == b[:4] else '-' + b[:4]})" if a and b else ""
        for want in p.wants:
            only = {k: v for k, v in narrow.items() if want != f"by_{k}" and not (want == "failed_breakouts" and k == "setup")}
            f = performance.Filters.parse({**base, **{k: tid for k, (tid, _) in only.items()}})
            label = (": " + ", ".join(filter(None, [base["symbol"], *(name for _, name in only.values())])) if base["symbol"] or only else "") + years
            if want in ("losers", "winners", "trades", "failed_breakouts"):
                if want == "failed_breakouts":
                    f.setup, f.outcome = "setup:breakout", "loss"
                elif want != "trades":
                    f.outcome = "loss" if want == "losers" else "win"
                trades = performance.load(conn, f)
                if want == "winners":
                    trades.sort(key=lambda t: -(t.value("return_pct") or -1e9))
                elif want == "losers":
                    trades.sort(key=lambda t: t.value("return_pct") if t.value("return_pct") is not None else 1e9)
                title = {"losers": "Documented losing trades", "winners": "Documented winning trades", "trades": "Documented trades", "failed_breakouts": "Breakout trades that ended in a loss"}[want] + label
                wrong = {r["episode_id"]: r["answer"] for r in conn.execute("SELECT er.episode_id, w.answer FROM trade_reason w JOIN episode_report er ON er.report_id=w.report_id WHERE w.question IN ('went_wrong','exit') ORDER BY w.question='exit' DESC")}
                rows = [{"id": t.id, "symbol": t.row["symbol"], "company": t.row["company"], "direction": t.row["direction"], "entry": t.row["entry_date"], "exit": t.row["exit_date"], "first_seen": t.row["first_seen_on"], "outcome": t.row["outcome"],
                         "return_pct": t.value("return_pct"), "r": t.value("r_multiple"), "why": wrong.get(t.id)} for t in trades]
                lines = [f"{r['symbol']} ({r['entry'] or 'entry date unknown'} to {r['exit'] or 'exit date unknown'}): {_fmt(r['return_pct'], 'percent')}" + (f", {_fmt(r['r'], 'R')}" if r["r"] is not None else "") + (f". {r['why']}" if r["why"] else "") for r in rows[:40]]
                add(title, f"{title}: {len(rows)} in the whole archive database" + (", first 40 listed" if len(rows) > 40 else "") + ". Trades he never published are not included.\n" + "\n".join(lines), "trades", {"rows": rows})
            elif want.startswith("by_"):
                trades = performance.load(conn, f)
                g = performance.breakdown(trades, want[3:], f)
                title = f"Results by {({'regime': 'market environment'}).get(want[3:], want[3:])}{label}"
                lines = [f"{r['name']}: {r['trades']} trades, {r['decided']} with a known outcome, win rate {'not available' if r['win_rate'] is None else format(r['win_rate'], '.0f') + '%'}, average return {_fmt(r['average_return'], 'percent')} (n={r['with_return']}), average {_fmt(r['average_r'], 'R')} (n={r['with_r']})" for r in g["rows"]]
                add(title, f"{title}, documented trades only. {g['note'] or ''} Small groups prove little.\n" + "\n".join(lines), "groups", {k: v for k, v in g.items()})
            elif want == "statistics":
                trades = performance.load(conn, f)
                c, s = performance.counts(conn, trades, f), performance.stats(trades, f)
                pick = ["win_rate", "average_win_pct", "average_loss_pct", "payoff_pct", "expectancy_pct", "expectancy_r", "profit_factor_r", "median_pct", "largest_win_pct", "largest_loss_pct", "average_holding"]
                lines = [f"{s[k]['label']}: {_fmt(s[k]['value'], s[k]['unit']).lstrip('+') if k == 'win_rate' else _fmt(s[k]['value'], s[k]['unit'])} (n={s[k]['n']})" for k in pick]
                add(f"Statistics of documented trades{label}", f"{c['episodes']} documented trades, {c['outcome_known']} with a known outcome: {c['wins']} wins, {c['losses']} losses, {c['breakevens']} breakevens. {performance.BIAS}\n" + "\n".join(lines), "stats",
                    {"counts": c, "stats": {k: s[k] for k in pick}})
    return out


def gather(conn: sqlite3.Connection, question: str, *, filters: dict | None = None, previous: Plan | None = None) -> dict:
    filters = {k: v for k, v in (filters or {}).items() if v}
    p = plan(conn, question, previous)
    term = db.one(conn, "SELECT id, name FROM term WHERE id=?", (filters["term"],)) if filters.get("term") else None
    limits = {"start": filters.get("start"), "end": filters.get("end"), "symbol": filters.get("symbol"), "term": dict(term) if term else None, "outside": False}
    asked = p.periods
    if filters.get("start") or filters.get("end"):
        p.periods = [(max(a, filters.get("start") or a), min(b, filters.get("end") or b)) for a, b in p.periods if a <= (filters.get("end") or a) and b >= (filters.get("start") or b)]
    if asked and not p.periods:                         # the question is about 2005, the reader allows only 2010 to 2020: that is no reason to answer about 2010
        return {"plan": asdict(p), "evidence": [], "calculated": [], "coverage": [], "unheard": [], "limits": {**limits, "outside": True}}
    calculated = _calculated(conn, p, filters)
    evidence = _evidence(conn, p, filters, previous, calculated)
    coverage = []
    for a, b in p.periods:
        n = db.scalar(conn, "SELECT COUNT(DISTINCT edition_group) FROM issue WHERE publication_date BETWEEN ? AND ?", (a, b))
        coverage.append({"start": a, "end": b, "issues": n})
    return {"plan": asdict(p), "evidence": evidence, "calculated": calculated, "coverage": coverage, "unheard": find.subject(conn, _bare(question)).unheard, "limits": limits}


# ───────────────────────────── 3. compose and 4. check ─────────────────────────────

def _pack(found: dict, question: str, earlier: list[dict]) -> str:
    lines = []
    if earlier:
        lines.append("Earlier in this conversation (for context only, not evidence):")
        lines += [f"Question: {e['question']}\nAnswer in short: {e['answer'][:600]}" for e in earlier[-3:]]
    for c in found["coverage"]:
        lines.append(f"The archive holds {c['issues']} issues dated {c['start']} to {c['end']}.")
    if found.get("unheard"):
        lines.append(f"Words of the question that appear nowhere in the archive: {', '.join(found['unheard'])}.")
    for e in found["evidence"]:
        lines.append(f"[{e['key']}] Issue of {e['date'] or 'unknown date'}, page {e['page']}" + (" (read from a scan)" if e["scanned"] else "") + f"\n{e['text']}")
    for s in found["calculated"]:
        lines.append(f"[{s['key']}] Calculated by code from the archive database: {s['text']}")
    if not found["evidence"] and not found["calculated"]:
        lines.append("No evidence was found.")
    return "\n\n".join(lines) + f"\n\nQuestion: {question}"


_QUOTED = re.compile(r"[“\"]([^“”\"]{3,})[”\"]")


def check(data: dict, found: dict) -> dict:
    """Keep only what can be verified. Returns the blocks and how many were removed, with reasons."""
    items = {e["key"]: e for e in found["evidence"]} | {s["key"]: s for s in found["calculated"]}
    kept, removed = [], Counter()
    question_numbers = _tokens(found["plan"]["question"])
    for raw in data.get("blocks") or []:
        try:
            b = Block.model_validate(raw)
        except ValidationError:
            removed["malformed"] += 1
            continue
        kind = b.kind if b.kind in KINDS else "inference"
        cites = [c for c in dict.fromkeys(c.strip("[] ") for c in b.cites) if c in items]
        text = re.sub(r"\s*\[(?:[ES]\d+(?:,\s*)?)+\]", "", b.text).strip()
        if not text:
            continue
        if kind == "gap":
            kept.append({"kind": kind, "text": text, "cites": cites})
            continue
        if not cites:
            removed["no valid source"] += 1
            continue
        source = " ".join(f"{items[c].get('date') or ''} {(items[c].get('date') or '').replace('-', ' ')} {items[c]['text']}" for c in cites)
        if kind == "quote":
            e = next((items[c] for c in cites if c.startswith("E")), None)
            hit = locate(text, [{"id": e["passage_id"], "text": e["text"]}], e["passage_id"]) if e else None
            if hit is None or hit.matched == "close":
                removed["quotation not on the page"] += 1
                continue
            kept.append({"kind": kind, "text": hit.text, "cites": [e["key"]], "start": hit.start, "end": hit.end})
            continue
        if any(len(q.split()) >= 3 and normalise(q).strip(" .,;") not in normalise(source) for q in _QUOTED.findall(text)):
            removed["quotation not on the page"] += 1
            continue
        if not _tokens(text) <= _tokens(source) | question_numbers | {str(int(t)) for t in _tokens(source) if t.isdigit()}:
            removed["number not in its source"] += 1
            continue
        kept.append({"kind": kind, "text": text, "cites": cites})
    return {"blocks": kept, "removed": dict(removed), "follow_ups": [f.strip() for f in (data.get("follow_ups") or []) if isinstance(f, str) and f.strip()][:3]}


def compose(settings: Settings, found: dict, question: str, earlier: list[dict] | None = None) -> dict:
    """Ask the AI to write the answer. Raises provider.AiError when it cannot."""
    if not found["evidence"] and not found["calculated"]:       # nothing to write from, so nothing is sent anywhere
        return {"blocks": [{"kind": "gap", "text": "The archive has nothing on this.", "cites": []}], "removed": {}, "follow_ups": [], "model": ""}
    ai = provider.get(settings)
    if not (state := ai.answering())["ready"]:
        raise provider.AiUnavailable(state["reason"])
    answer = ai.complete(system=prompts.ASK, content=[provider.text(_pack(found, question, earlier or []))], schema=json_schema(Answer), max_tokens=8000, tag="ask")
    result = check(answer.data, found)
    result["model"] = answer.model
    if not result["blocks"]:
        result["blocks"] = [{"kind": "gap", "text": "The archive search did not turn up evidence that answers this question. The passages below are the closest matches.", "cites": []}]
    return result


def earlier_turns(conn: sqlite3.Connection, thread_id: str) -> tuple[list[dict], Plan | None]:
    turns, last = [], None
    question = None
    for m in db.rows(conn, "SELECT role, body FROM ask_message WHERE thread_id=? ORDER BY created_at, rowid", (thread_id,)):
        body = loads(m["body"], {})
        if m["role"] == "reader":
            question = body["text"]
        elif question:
            turns.append({"question": question, "answer": " ".join(b["text"] for b in (body.get("answer") or {}).get("blocks", []))})
            raw = (body.get("found") or {}).get("plan")
            if raw:
                last = Plan(**{**raw, "periods": [tuple(x) for x in raw["periods"]]})
    return turns, last
