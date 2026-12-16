"""Stage 5: from per-issue reports to position episodes.

An episode is one position, however many issues mention it. The rules are deliberately cautious:
  * only reports of real trades build episodes; watchlist ideas, plans and hypotheticals never do;
  * a later update joins an episode only when the facts fit it and nothing else;
  * anything doubtful becomes its own episode plus a link candidate for a person to decide;
  * a stock that simply stops being mentioned stays "open at last evidence", unless he writes what the model portfolio holds and it is not
    among it (holdings.py).
Episodes are rebuilt from scratch every time, but keep their ids, and decisions a person made are applied first.
"""

from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

from .. import db
from ..util import dumps, stable_id
from . import holdings, review
from .dates import trading_day
from .names import Names, learn
from .subject import about

Log = Callable[..., None]

IN = ("entry", "reentry", "add")
OUT = ("exit", "stop_hit")
ORDER = {t: n for n, t in enumerate(("planned_entry", "entry", "reentry", "initial_stop", "target", "add", "stop_move", "hold", "target_hit", "partial_exit", "stop_hit", "exit", "order_cancelled", "commentary"))}
# He often names only the pattern: "I bought it as it cleared its flat base". That is a purchase on a breakout, so the trade
# also gets the label Breakout, marked as ours and not his word. Buying ahead of a breakout is not one.
_LEVEL = r"(?:base|handle|flag|pennant|triangle|wedge|channel|pivot|resistance|highs?|bottom|pattern|trend ?line|consolidation|range|buy point)"
BREAKOUT = re.compile(rf"\bbreak(?:s|ing)?[- ]?outs?\b|\bbr(?:eak|oke|eaks|eaking|oken)[- ](?:out|through|above|over)\b|\bclear(?:s|ed|ing)?\b[^.;,]{{0,40}}\b{_LEVEL}\b|\b(?:through|above|past|out of|over) (?:its|the|a|an|that|this)\b[^.;,]{{0,30}}\b{_LEVEL}\b", re.I)
EARLY = re.compile(r"\b(?:before|ahead of|in front of|prior to|anticipat\w*|waiting for|in case|if|once|until)\b[^.;]{0,40}\b(?:break|broke|clear|through|above|pivot)", re.I)
OWNERS = ("model portfolio", "himself", "chat room")
LINK = 2.0                                          # score needed to join an episode without asking
MAYBE = 0.5                                         # score from which a person is asked


@dataclass
class Leg:
    """One report, or one part of a report that closes a position and opens another."""
    report: dict
    events: list[dict]
    index: int = 0
    only: bool = True

    @property
    def published(self) -> str | None:
        return self.report["published_on"]

    def done(self, *types: str) -> list[dict]:
        return [e for e in self.events if e["type"] in types and e["executed"] == "yes"]

    @property
    def closes(self) -> bool:
        return bool(self.done(*OUT)) or (self.only and self.report["reported_state"] == "closed")

    @property
    def continues(self) -> bool:
        return bool(self.done("add", "partial_exit")) or any(e["type"] in ("hold", "stop_move") for e in self.events) or self.report["reported_state"] in ("open", "partial")


@dataclass(frozen=True)
class Proof:
    """The sentence from which an event follows that no report tells of."""
    day: str
    passage_id: str | None
    sentence: str | None


@dataclass
class Episode:
    key: str
    legs: list[Leg] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    linked_by: dict[str, tuple[str, str]] = field(default_factory=dict)      # report id -> (rule|person, reason)

    def events(self, *types: str) -> list[dict]:
        return [e for leg in self.legs for e in leg.done(*types)]

    @property
    def direction(self) -> str:
        return next((leg.report["direction"] for leg in self.legs if leg.report["direction"] != "unknown"), "unknown")

    @property
    def closed(self) -> bool:
        return any(leg.closes for leg in self.legs)

    @property
    def symbols(self) -> set[str]:
        return {s for leg in self.legs for s in (leg.report["symbol_text"], leg.report.get("company_symbol")) if s}

    @property
    def closed_on(self) -> str | None:
        dates = [e["event_date"] for e in self.events(*OUT) if e["event_date"]]
        return max(dates) if dates else max((leg.published for leg in self.legs if leg.closes and leg.published), default=None)

    @property
    def last_seen(self) -> str | None:
        return max((leg.published for leg in self.legs if leg.published), default=None)

    @property
    def first_seen(self) -> str | None:
        return min((leg.published for leg in self.legs if leg.published), default=None)


# ───────────────────────────── comparing facts ─────────────────────────────

def account(ep: Episode) -> str | None:
    """Whose position it is, as far as the reports say."""
    named = [leg.report.get("account") for leg in ep.legs if leg.report.get("account") in OWNERS]
    return max(set(named), key=lambda a: (named.count(a), a)) if named else None


def _days(a: str | None, b: str | None) -> int | None:
    return None if not a or not b else (date.fromisoformat(a) - date.fromisoformat(b)).days


def same_price(a: dict, b: dict, tolerance: float = 0.005) -> bool | None:
    if a["price_low"] is None or b["price_low"] is None:
        return None
    slack = tolerance * max(a["price_high"], b["price_high"])
    return a["price_low"] - slack <= b["price_high"] and b["price_low"] - slack <= a["price_high"]


def same_date(a: dict, b: dict) -> bool | None:
    """None when either date is missing or too vague to compare."""
    if not a["event_date"] or not b["event_date"]:
        return None
    pa, pb = a["date_precision"], b["date_precision"]
    gap = abs(_days(a["event_date"], b["event_date"]))
    if pa == pb == "day":
        return gap == 0
    if "month" in (pa, pb):
        return a["event_date"][:7] == b["event_date"][:7]
    if "year" in (pa, pb):
        return a["event_date"][:4] == b["event_date"][:4]
    return True if gap <= 10 else False if gap > 21 else None


def _same_event(a: dict, b: dict) -> tuple[bool, bool]:
    """(same event, values disagree)"""
    d, p = same_date(a, b), same_price(a, b)
    if d is False and not (p and abs(_days(a["event_date"], b["event_date"])) <= 4):
        return False, False
    if p is False:
        return (d is True), (d is True)
    return (d is True or p is True), False


def _near_price(a: dict, b: dict) -> bool:
    return same_price(a, b, 0.03) is not False


def score(ep: Episode, leg: Leg) -> tuple[float, list[str]]:
    """How well a report fits an existing episode. Reasons are kept so a person can see why."""
    a, b = ep.direction, leg.report["direction"]
    if "unknown" not in (a, b) and a != b:
        return -9, ["one is long, the other short"]
    points, why = 0.0, []
    entry_old, entry_new = ep.events("entry", "reentry")[:1], leg.done("entry", "reentry")[:1]
    exit_old, exit_new = ep.events(*OUT)[-1:], leg.done(*OUT)[-1:]
    since_close = _days(leg.published, ep.closed_on) if ep.closed else None
    gap = _days(leg.published, ep.last_seen)
    once = account(ep) == leg.report.get("account") == "model portfolio"          # the portfolio holds a stock once, and he tells of it nearly every day

    if entry_old and entry_new:
        same, differs = _same_event(entry_old[0], entry_new[0])
        if same:
            points += 2.5 if differs else 3
            why.append("same entry date, different price" if differs else "same entry")
        elif once and not ep.closed and gap is not None and gap <= 10 and _near_price(entry_old[0], entry_new[0]):
            points += 3
            why.append("same entry, told again: the portfolio holds a stock once")
        elif same_date(entry_old[0], entry_new[0]) is False or same_price(entry_old[0], entry_new[0]) is False:
            return -3, ["the entries differ"]
        elif not ep.closed and gap is not None and gap <= 45:
            points += 1
            why.append("both report an entry, but the details cannot be compared")
    elif entry_new and not entry_old:
        started = entry_new[0]["event_date"]
        if started and ep.first_seen and started <= ep.first_seen:
            points += 2.5
            why.append("the entry date fits a position already being followed")
        elif started and ep.first_seen:
            return -2, ["this entry is later than the first report of that position"]
        elif gap is not None and gap <= 45 and not ep.closed:
            points += 1
            why.append("an entry without a date, close in time")
    if exit_old and exit_new:
        same, differs = _same_event(exit_old[0], exit_new[0])
        if same:
            points += 3
            why.append("same exit")
        elif once and not entry_new and since_close is not None and 0 <= since_close <= 7 and _near_price(exit_old[0], exit_new[0]):
            points += 3
            why.append("same exit, told again with another figure")
        elif same_date(exit_old[0], exit_new[0]) is False or same_price(exit_old[0], exit_new[0]) is False:
            return -3, ["the exits differ"]
    if ep.closed and not exit_new and leg.continues and not entry_new and (since_close is None or since_close > 0):
        return -3, ["that position was already closed"]
    if not entry_new:
        if not ep.closed and gap is not None:
            if gap <= 60:
                points += 2
                why.append(f"an update {gap} days after the last report of an open position")
            elif gap <= 180:
                points += 1
                why.append(f"an update {gap} days after the last report of an open position")
            else:
                why.append(f"{gap} days without any mention")
                points += 0.5 if gap <= 400 else -1
        elif ep.closed and (leg.closes or leg.report["classification"] == "retrospective") and since_close is not None and 0 <= since_close <= 400:
            points += 1.5 if since_close <= 60 else 0.5
            why.append("looks back at a position that had been closed")
            if exit_old and any(same_price(exit_old[0], e) for e in leg.events):
                points += 1.5
                why.append("he names the price at which it was sold")
            elif exit_old and exit_new and exit_old[0]["price_low"] is None and exit_new[0]["price_low"] is not None and not exit_new[0]["event_date"] and since_close <= 30 and leg.report.get("account") == account(ep) and not any(e["type"] in ("initial_stop", "stop_move") for o in ep.legs for e in o.events):
                points += 1
                why.append("he adds the price of that sale")
            elif since_close <= (60 if leg.report.get("account") == account(ep) else 5) and not any(e["price_low"] is not None or e["event_date"] for e in leg.events):
                points += 0.5
                why.append("and tells nothing new about it")
    # He writes "I sold" about the model portfolio as well, so only a purchase tells two accounts apart.
    mine, theirs = leg.report.get("account"), account(ep)
    one = entry_old and entry_new and same_price(entry_old[0], entry_new[0])            # only the same price makes one purchase of two accounts
    if entry_new and mine in OWNERS and theirs and mine != theirs and not one and "same exit" not in why:
        return -1, [f"one is a position of: {theirs}, the other of: {mine}"]
    return points, why


# ───────────────────────────── building episodes ─────────────────────────────

def split_legs(report: dict, events: list[dict]) -> list[Leg]:
    """Closing a position and buying again later in the same report are two positions."""
    groups: list[list[dict]] = [[]]
    closed = False
    for e in events:
        if closed and e["executed"] == "yes" and e["type"] in ("entry", "reentry"):
            groups.append([])
            closed = False
        groups[-1].append(e)
        if e["executed"] == "yes" and e["type"] in OUT:
            closed = True
    return [Leg(report, g, i, len(groups) == 1) for i, g in enumerate(groups)]


def gone(ep: Episode, leg: Leg, counts: list[holdings.Count]) -> holdings.Count | None:
    """The statement from which follows that a position of the model portfolio had ended before this report: a KLAC sold in January is not
    the KLAC of November when the portfolio was all in cash in December. He may tell of the sale itself a few days late."""
    if ep.closed or account(ep) != "model portfolio":
        return None
    c = holdings.ended(counts, ep.symbols, ep.last_seen, leg.published)
    sold = leg.done(*OUT, "partial_exit") if c and not leg.done("entry", "reentry") else []
    return None if sold and _days(leg.published, c.day) <= 10 and all((e["event_date"] or "") <= c.day for e in sold) else c


def top_fits(ranked: list[tuple[float, list[str], Episode]], bought: str | None) -> list[tuple[float, list[str], Episode]]:
    """The closed positions without a known purchase that a purchase of this day could have started."""
    return [r for r in ranked if bought and r[0] >= LINK and r[2].closed and r[2].first_seen and bought <= r[2].first_seen and not r[2].events("entry", "reentry")]


HIS_OWN = holdings.Count("", "", "", frozenset())


def build(legs: list[Leg], decisions: dict[tuple[str, str], str], counts: list[holdings.Count] = (), plans: list[tuple[str, dict]] = ()) -> tuple[list[Episode], list[tuple[Leg, Episode, float, list[str]]]]:
    """All legs of one stock, oldest first."""
    episodes: list[Episode] = []
    doubts: list[tuple[Leg, Episode, float, list[str]]] = []

    def decided(leg: Leg, ep: Episode) -> str | None:
        seen = {decisions.get(tuple(sorted((leg.report["record_id"], other.report["record_id"])))) for other in ep.legs}
        return "same" if "same" in seen else "different" if "different" in seen else None

    for leg in legs:
        rid = leg.report["record_id"]
        target, how = None, ("rule", "first report of this position")
        ranked = []
        over = {id(ep): c for ep in episodes if (c := gone(ep, leg, counts))}
        still_open = [ep for ep in episodes if not ep.closed and id(ep) not in over]
        sells = leg.done(*OUT, "partial_exit") and not leg.done("entry", "reentry")
        planned = leg.report.get("account") == "model portfolio" and not leg.done("entry", "reentry") and any(e["account"] == "model portfolio" and leg.published and d < leg.published and _days(leg.published, d) <= PLAN_LASTS for d, e in plans)
        for ep in episodes:
            if planned and not ep.closed and {o.report.get("account") for o in ep.legs} == {"himself"}:
                over[id(ep)] = over.get(id(ep)) or HIS_OWN          # he held some himself, and the portfolio bought its own a little later
        for ep in episodes:
            said = decided(leg, ep)
            if said == "same" and leg.only:
                target, how = ep, ("person", "linked by a person")
                break
            if said != "different" and not (leg.index and any(o.report["record_id"] == rid for o in ep.legs)):
                points, why = score(ep, leg) if id(ep) not in over else (-3, ["that is his own position, and the portfolio bought its own later" if over[id(ep)] is HIS_OWN else f"that position had ended: on {over[id(ep)].day} {over[id(ep)].words}"])
                if points > 0 and sells and still_open == [ep] and ep.events("entry", "reentry"):
                    points += 1                     # enough within half a year; after a longer silence a person decides
                    why = [*why, "he can only sell what he held, and this is the only open position in this stock"]
                ranked.append((points, why, ep))
        if target is None and ranked:
            # One account holds a stock once at a time. When several positions were left open, because he never wrote how they ended, a
            # remark without any detail is about the one he wrote about last.
            mine = leg.report.get("account")
            plain = not leg.done("entry", "reentry")
            ranked.sort(key=lambda r: (-r[0], not (mine in OWNERS and account(r[2]) == mine), r[2].closed))
            top = [r for r in ranked if ranked[0][0] - r[0] < 1 and not r[2].closed]
            if plain and len(top) > 1 and ranked[0] in top:
                same = [r for r in top if mine in OWNERS and account(r[2]) == mine] or top
                best = max(same, key=lambda r: (r[2].last_seen or "", r[0]))
                best = (best[0], [*best[1], "the open position in this stock he wrote about last"], best[2])
                ranked = [best, *(r for r in ranked if r[2] is not best[2])]
                clear = True
            else:
                best = ranked[0]
                bought = next((e["event_date"] for e in leg.done("entry", "reentry") if e["event_date"]), None)
                fits = [r for r in top_fits(ranked, bought)]
                if len(fits) > 1:                   # a purchase told later belongs to the first sale after it
                    best = min(fits, key=lambda r: r[2].first_seen or "9999")
                    ranked = [best, *(r for r in ranked if r[2] is not best[2] and r not in fits)]
                # a position that is still open comes before one that was closed, unless he is looking back
                rivals = [r for r in ranked[1:] if not (plain and r[2].closed and not best[2].closed and leg.report["classification"] != "retrospective")]
                clear = not rivals or best[0] - rivals[0][0] >= 1
            if best[0] >= LINK and clear:
                target, how = best[2], ("rule", "; ".join(best[1]))
            else:
                doubts += [(leg, ep, points, why) for points, why, ep in ranked[:3] if points >= MAYBE]
        if target is None:
            target = Episode(key="")
            episodes.append(target)
        target.legs.append(leg)
        target.linked_by.setdefault(rid, how)
    return episodes, doubts


_CORRECTS = re.compile(r"\btypo\b|\bshould have been\b|\bcorrection\b|\bby mistake\b", re.I)


def _when(m: dict) -> str:
    """Where a step stands in the story: on its day, or on the day of the letter. What he tells long afterwards goes back to its own time."""
    told = m["first_published_on"]
    if m["event_date"] and (m["date_precision"] == "day" or not told or _days(told, m["event_date"]) > 10):
        return m["event_date"]
    return told or "9999"


def merge_events(ep: Episode) -> list[dict]:
    """One row per real-world event. Repeats are folded together; disagreements are kept and marked."""
    merged: list[dict] = []
    once = account(ep) == "model portfolio"
    for leg in ep.legs:
        for e in leg.events:
            published = leg.published
            home = None
            if e["type"] == "initial_stop" and any(m["type"] == "initial_stop" and same_price(m, e) is False and m["first_published_on"] != published for m in merged):
                e = {**e, "type": "stop_move"}       # a later letter names another stop: he has moved it
            for m in merged:
                kinds = {m["type"], e["type"]}
                alike = m["type"] == e["type"] or kinds <= {"entry", "reentry"} or (kinds <= {"exit", "stop_hit"} and "yes" == m["executed"] == e["executed"])
                if not alike or e["type"] in ("hold", "commentary"):
                    continue
                same, differs = _same_event(m, e)
                nothing_to_compare = same_date(m, e) is None and same_price(m, e) is None
                once_only = e["type"] in ("entry", "reentry", "exit", "stop_hit", "initial_stop")
                if e["type"] == "initial_stop" and same_price(m, e) is False:
                    same, differs = True, True       # there is only one first stop, and this letter names two
                if not same and once and once_only and abs(_days(published, m["first_published_on"]) or 0) <= 10 and _near_price(m, e):
                    same, differs = True, same_price(m, e) is False
                    if differs and _CORRECTS.search(e.get("quote") or ""):
                        differs = False              # "I made a typo, it should have been $140"
                        m.update({k: e[k] for k in ("price_low", "price_high", "price_text", "price_approx", "price_kind", "event_date", "date_precision", "date_text", "quote")} | {"first_published_on": published})
                if same or (nothing_to_compare and (once_only or (_days(published, m["first_published_on"]) or 0) <= 7)):
                    home = m
                    if differs:
                        m["conflict"] = 1
                        m["differing"].append({"event": e["record_id"], "price": e["price_text"], "date": e["event_date"]})
                    break
            if home is None:
                merged.append({**e, "first_published_on": published, "sources": [e["record_id"]], "conflict": 0, "differing": []})
                continue
            home["sources"].append(e["record_id"])
            # Fill gaps from the later report, and prefer a precise value over a vague one. Never overwrite a fact.
            if home["price_low"] is None or (home["price_approx"] and not e["price_approx"] and e["price_low"] is not None and not home["conflict"]):
                for k in ("price_low", "price_high", "price_text", "price_approx", "price_kind"):
                    home[k] = e[k]
            elif home["price_kind"] != "fill" and e["price_kind"] == "fill" and same_price(home, e):
                home["price_kind"] = "fill"
            if home["date_precision"] != "day" and e["date_precision"] == "day":
                home["event_date"], home["date_precision"], home["date_text"] = e["event_date"], "day", e["date_text"]
            for k in ("quantity", "quantity_text", "rationale"):
                home[k] = home[k] if home[k] is not None else e[k]
            if home["quantity_unit"] == "unknown":
                home["quantity_unit"] = e["quantity_unit"]
            if e["type"] == "stop_hit":
                home["type"] = "stop_hit"
    sold = next((m for m in merged if m["type"] in OUT and m["executed"] == "yes"), None)
    if sold:                                        # "I'm still happy with my stop at $679", a month after it took him out, is no further step
        merged = [m for m in merged if not (m["type"] in ("initial_stop", "stop_move") and (m["first_published_on"] or "") > (sold["first_published_on"] or "9999") and same_price(m, sold))]
    merged.sort(key=lambda m: (_when(m), ORDER[m["type"]], m["seq"]))
    first = next((m["event_date"] for m in merged if m["type"] in ("entry", "reentry") and m["executed"] == "yes" and m["date_precision"] == "day"), None)
    for m in merged:                                # "last week" is kept as that week's Monday; when he bought on its Tuesday, it names no day
        if first and m["type"] in (*OUT, "partial_exit") and m["date_precision"] != "day" and m["event_date"] and m["event_date"] < first:
            m["event_date"], m["date_precision"] = None, "unknown"
    # "1000 more at $38.70" as the first thing he tells about a position is, for this archive, its purchase
    if not any(m["type"] in ("entry", "reentry") and m["executed"] == "yes" for m in merged):
        first_add = next((m for m in merged if m["type"] == "add" and m["executed"] == "yes"), None)
        if first_add and first_add["first_published_on"] == ep.first_seen:
            first_add["type"] = "entry"
    _told_on(ep, merged)
    state = None
    for m in merged:
        if m["executed"] == "yes":
            state = {"entry": "open", "reentry": "open", "add": "open", "partial_exit": "partially_exited", "exit": "closed", "stop_hit": "closed"}.get(m["type"], state)
        m["state_after"] = state
    return merged


_LONG_AGO = re.compile(r"\bmy original (?:buy|purchase|entry)\b|\bback in\b|\blast (?:year|month|summer|fall|winter|spring)\b|\b(?:weeks?|months?|years?) ago\b|\bin just (?:\w+ ){1,2}(?:days?|weeks?|months?)\b", re.I)


def _told_on(ep: Episode, merged: list[dict]) -> None:
    """He writes on almost every trading day. "It goes into the model portfolio at $74" without a day happened on that day or just
    before it, so the letter's own date stands in, marked as approximate. Not for what he looks back on, and not for a purchase he
    tells of after he had already written about the position."""
    looks_back = {e["record_id"] for leg in ep.legs for e in leg.events if leg.report["classification"] != "executed"}
    for m in merged:
        if m["event_date"] or m["executed"] != "yes" or m["type"] not in (*IN, *OUT, "partial_exit") or not m["first_published_on"] or m["record_id"] in looks_back:
            continue
        if m["type"] in ("entry", "reentry") and ((ep.first_seen and ep.first_seen < m["first_published_on"]) or _LONG_AGO.search(m.get("quote") or "")):
            continue
        m["event_date"], m["date_precision"] = trading_day(date.fromisoformat(m["first_published_on"])).isoformat(), "approximate"


_MOVED = re.compile(r"\brais\w*|\btighten\w*|\blift\w*|\blower\w*|\bhigher\b|\bmov(?:e|ed|ing) (?:up|the|my|our|it)\b|\bnew stops?\b|\bwill now\b(?! be set\b)|\bremain\w*|\bkeep\b|\bstays?\b", re.I)


def _split(conn: sqlite3.Connection, company_id: str | None, after: str | None, until: str | None) -> float:
    """How many shares one share became between two days."""
    out = 1.0
    for r in conn.execute("SELECT ratio FROM corporate_action WHERE company_id=? AND kind IN ('split','reverse_split') AND date>? AND date<=?", (company_id, after or "9999", until or "")):
        out *= r[0] or 1
    return out


def _first_stop(ep: Episode, merged: list[dict], share: Callable[[str | None, str | None], float] = lambda a, b: 1.0) -> None:
    """"Stops on FDRY are at $112", a day after the purchase at $122, is the first stop, whatever a reader called it. Not when he says that he
    raised it, when it comes long after the purchase, or when it protects a gain instead of limiting the loss."""
    bought = next((m for m in merged if m["type"] in ("entry", "reentry") and m["executed"] == "yes"), None)
    stops = [m for m in merged if m["type"] in ("initial_stop", "stop_move") and m["price_low"] is not None]
    for m in stops[1:]:
        if (m["first_published_on"] or "") > (stops[0]["first_published_on"] or ""):
            m["type"] = "stop_move"                 # another letter had named one before
    for m in merged:
        if m["type"] == "initial_stop" and m["price_low"] is not None and bought and bought["price_low"] is not None and (bought.get("proof") or (m["first_published_on"] or "") > (bought["first_published_on"] or "")) and (m["price_low"] >= bought["price_high"] if ep.direction != "short" else m["price_high"] <= bought["price_low"]):
            m["type"] = "stop_move"                 # it protects a gain, so it is not the first one
    if any(m["type"] == "initial_stop" for m in merged):
        return
    stop = next((m for m in merged if m["type"] == "stop_move" and m["price_low"] is not None), None)
    since = _days(stop["first_published_on"], bought["first_published_on"] if bought else ep.first_seen) if stop else None
    if stop is None or since is None or not 0 <= since <= 10 or _MOVED.search(stop.get("quote") or ""):
        return
    if bought and bought["price_low"] is not None:
        ratio = stop["price_low"] * share(bought["event_date"], (date.fromisoformat(stop["first_published_on"]) + timedelta(days=1)).isoformat()) / bought["price_high"]          # "CHKP, which splits tomorrow 2 for 1, at $115"
        if not (0.6 <= ratio < 1 if ep.direction != "short" else 1 < ratio <= 1.5):
            return
    stop["type"] = "initial_stop"


STOPPED = re.compile(r"\b(?:stopped|checked|taken|kicked|knocked) (?:us )?out\b|\b(?:hit|hits|broke|breaking|touched|triggered|took out) (?:my|our|the|its|his) (?:\w+ )?stops?\b|\bstops? (?:was|were|got) (?:hit|taken|triggered)\b", re.I)
PLAN_LASTS = 14                                     # days for which "I will add it when it hits $71.25" explains "it was added today"


def imply_prices(merged: list[dict], plans: list[tuple[str, dict]], symbol: str = "") -> None:
    """Prices he leaves to the reader. "We were checked out of CMTN today", a day after "stops on CMTN at $95", was a sale near $95, and
    "GNSS was added today", a day after "I will add GNSS when it hits $71.25", a purchase near $71.25. Such a price is marked: it
    counts as approximate and says where it comes from. A pair of prices that cannot belong together, as after a split, is left open."""
    def single(e: dict) -> bool:
        return e["price_low"] is not None and e["price_low"] == e["price_high"]

    def take(m: dict, source: dict, kind: str, words: str) -> None:
        m.update(price_low=source["price_low"], price_high=source["price_high"], price_text=source["price_text"], price_approx=1, price_kind=kind, implied=words)

    bought = next((m for m in merged if m["type"] in ("entry", "reentry") and m["executed"] == "yes"), None)
    if bought and bought["price_low"] is None:
        day = bought["event_date"] if bought["date_precision"] == "day" else bought["first_published_on"]
        own = [(m["first_published_on"], m) for m in merged if m["type"] == "planned_entry"]
        told = bought["first_published_on"] or day
        near = [(d, e) for d, e in [*plans, *own] if single(e) and day and d and (d < told or (d == told and e.get("quote") == bought.get("quote"))) and (_days(day, d) or 0) <= PLAN_LASTS]
        last = max((d for d, _ in near), default=None)
        prices = {e["price_low"] for d, e in near if d == last}
        sold = [m for m in merged if m["type"] in (*OUT, "partial_exit") and single(m)]
        first_stop = next((m["price_low"] for m in merged if m["type"] == "initial_stop" and single(m)), 0)      # a first stop lies below the purchase
        if len(prices) == 1 and first_stop < min(prices) and all(0.6 <= m["price_low"] / min(prices) <= 4 for m in sold):
            take(bought, next(e for d, e in near if d == last), "trigger", "the price at which he had said he would buy")
    for n, m in enumerate(merged):
        said = STOPPED.search(m.get("quote") or "")
        if m["executed"] != "yes" or m["price_low"] is not None or not (m["type"] == "stop_hit" or (m["type"] == "exit" and said and not m.get("proof") and about(m["quote"], said, symbol))):
            continue
        raised = bool(re.search(r"\b(?:higher|raised|tighter) stops?\b", m.get("quote") or "", re.I))
        if not raised and re.search(r"\b(?:new|lower) stops\b|\bwith (?:a )?(?:new|lower) stop\b|\be-?mail|\bat the open\b|\btomorrow\b", m.get("quote") or "", re.I):
            continue                                # another level than the one he printed, or sold at the open; no telling at what price
        stops = [s for s in merged[:n] if s["type"] in ("initial_stop", "stop_move") and s["price_low"] is not None]
        paid = bought["price_low"] if bought and single(bought) else None
        if raised and stops and paid and stops[-1]["price_low"] < paid:
            continue                                # sold above the last stop he printed, so whether at a gain is open
        if stops and single(stops[-1]) and (not paid or 0.75 <= stops[-1]["price_low"] / paid <= 6):
            take(m, stops[-1], "stop", "the last stop he had printed; he writes that it was raised before the sale" if raised else "the stop he had set")


def _as_announced(merged: list[dict], plans: list[tuple[str, dict]]) -> None:
    """"NXTL hit its buy point", a day after "I will add NXTL 3000 shares at $14.50", was a purchase of 3000 shares."""
    bought = next((m for m in merged if m["type"] in ("entry", "reentry") and m["executed"] == "yes"), None)
    if not bought or bought["quantity"] is not None or bought["quantity_text"]:
        return
    told = bought["first_published_on"] or ""
    near = [(d, e) for d, e in plans if e["account"] == "model portfolio" and e["quantity"] and e["quantity_unit"] == "shares" and d < told and _days(told, d) <= PLAN_LASTS]
    if near and len({e["quantity"] for d, e in near if d == max(n[0] for n in near)}) == 1:
        plan = max(near, key=lambda n: n[0])[1]
        bought.update(quantity=plan["quantity"], quantity_unit="shares", quantity_text=f"{plan['quantity_text']}, as announced")


def _state(ep: Episode, events: list[dict]) -> str:
    if any(e["type"] in OUT and e["executed"] == "yes" for e in events) or any(leg.only and leg.report["reported_state"] == "closed" for leg in ep.legs):
        return "closed"
    if any(e["type"] == "partial_exit" and e["executed"] == "yes" for e in events) or any(leg.report["reported_state"] == "partial" for leg in ep.legs):
        return "partially_exited"
    if any(e["type"] in IN and e["executed"] == "yes" for e in events) or any(e["type"] == "hold" for e in events) or any(leg.report["reported_state"] == "open" for leg in ep.legs):
        return "open_at_last_evidence"
    return "unknown"


def _misprints(conn: sqlite3.Connection, reports: list[dict]) -> None:
    """"BCRD" and "PLXW" stand in one letter each, in weeks in which BRCD and PXLW were in the portfolio. They are his typing errors."""
    real = [r for r in reports if r["classification"] in ("executed", "retrospective") and r["published_on"]]
    for r in real:
        s = r["symbol_text"]
        if r["company_name"] or len(s) < 4 or sum(x["symbol_text"] == s for x in reports) > 2 or db.scalar(conn, "SELECT 1 FROM shown_chart WHERE symbol=? LIMIT 1", (s,)):
            continue
        meant = {x["company_id"] for x in real if x["company_name"] and x["account"] == r["account"] and x["symbol_text"] != s and sorted(x["symbol_text"]) == sorted(s) and abs(_days(x["published_on"], r["published_on"])) <= 30}
        if len(meant) == 1:
            r["company_id"] = meant.pop()


def run(conn: sqlite3.Connection, log: Log, printed: Names | None = None) -> dict:
    reports = db.rows(conn, """
        SELECT t.*, r.published_on, r.issue_id, r.id rid, k.symbol company_symbol, k.name company_name FROM trade_report t LEFT JOIN company k ON k.id=t.company_id JOIN record r ON r.id=t.record_id
        WHERE r.status='active' ORDER BY COALESCE(r.published_on,'9999'), r.issue_id, t.account!='model portfolio', r.rowid""")
    events: dict[str, list[dict]] = defaultdict(list)
    for e in db.rows(conn, "SELECT e.*, (SELECT quote FROM citation c WHERE c.record_id=e.record_id LIMIT 1) quote, (SELECT passage_id FROM citation c WHERE c.record_id=e.record_id LIMIT 1) passage FROM trade_event e JOIN record r ON r.id=e.record_id WHERE r.status='active' ORDER BY e.report_id, e.seq"):
        events[e["report_id"]].append(e)
    _misprints(conn, reports)
    review.clear(conn, "conflict", "episode")       # what still disagrees is raised again below and by the measuring of results
    stock_taking = holdings.counts(conn, printed or learn(conn)) if any(r["account"] == "model portfolio" for r in reports) else []
    decisions = {tuple(sorted((d["report_id"], d["other_report_id"]))): d["decision"] for d in db.rows(conn, "SELECT * FROM link_decision")}
    remembered: dict[str, set[str]] = defaultdict(set)
    for r in db.rows(conn, "SELECT report_id, episode_id FROM episode_report"):
        remembered[r["report_id"]].add(r["episode_id"])

    by_stock: dict[str, list[Leg]] = defaultdict(list)
    ideas: dict[str, list[dict]] = defaultdict(list)
    for r in reports:
        key = r["company_id"] or f"symbol:{r['symbol_text']}"
        if r["classification"] in ("executed", "retrospective"):
            by_stock[key] += split_legs(r, events[r["record_id"]])
        else:
            ideas[key].append(r)

    counts = {"trade_reports": sum(len({leg.report["record_id"] for leg in v}) for v in by_stock.values()), "ideas": sum(map(len, ideas.values())), "episodes": 0, "link_candidates": 0}
    used: set[str] = set()
    keep_links: set[str] = set()
    asked: set[str] = set()
    with db.transaction(conn):
        conn.execute("DELETE FROM episode")
        for key, legs in by_stock.items():
            ids: dict[int, str] = {}
            plans = [(i["published_on"], {**e, "account": i["account"]}) for i in ideas.get(key, []) for e in events[i["record_id"]] if e["type"] == "planned_entry" and i["published_on"]]
            unclear = [(i["published_on"], e) for i in ideas.get(key, []) for e in events[i["record_id"]] if i["classification"] == "ambiguous" and i["account"] == "model portfolio" and i["published_on"]]
            episodes, doubts = build(legs, decisions, stock_taking, plans)
            for ep in episodes:
                ids[id(ep)] = _store(conn, key, ep, remembered, used, plans, stock_taking, unclear)
                counts["episodes"] += 1
            for leg, ep, points, why in doubts:
                own = next(e for e in episodes if leg in e.legs)
                if own is ep:
                    continue
                counts["link_candidates"] += 1
                _candidate(conn, leg.report["record_id"], ids[id(ep)], "same_position", points, why)
                if _matters(leg, own, ep) and leg.report["record_id"] not in asked:
                    asked.add(leg.report["record_id"])
                    keep_links.add(_ask_about_link(conn, leg.report, ep, ids[id(ep)], points, why))
            for idea in ideas.get(key, []):
                for ep in episodes:
                    start = min((e["event_date"] for e in ep.events("entry", "reentry") if e["event_date"]), default=ep.first_seen)
                    gap = _days(start, idea["published_on"])
                    if gap is not None and 0 <= gap <= 45 and idea["classification"] != "hypothetical":
                        _candidate(conn, idea["record_id"], ids[id(ep)], "idea_before_trade", round(1 - gap / 60, 2), [f"he named the stock {gap} days before the trade"])
                    near = gap is None or -45 <= gap <= 400         # days from the remark to the start of the position
                    if idea["classification"] == "ambiguous" and near and decisions.get(tuple(sorted((idea["record_id"], ep.legs[0].report["record_id"])))) is None:
                        points, why = score(ep, Leg(idea, events[idea["record_id"]]))
                        if points >= 1:
                            counts["link_candidates"] += 1
                            _candidate(conn, idea["record_id"], ids[id(ep)], "same_position", points, [*why, "the wording does not prove he held it"])
                            if idea["record_id"] not in asked and any(e["price_low"] is not None and e["type"] in (*IN, *OUT, "partial_exit") for e in events[idea["record_id"]]):
                                asked.add(idea["record_id"])
                                keep_links.add(_ask_about_link(conn, idea, ep, ids[id(ep)], points, why))
        review.clear(conn, "link", "trade_report", keep=keep_links)
    with db.transaction(conn):                      # whose position it was: what most of its reports say
        conn.execute("""UPDATE episode SET account=COALESCE((SELECT t.account FROM episode_report er JOIN trade_report t ON t.record_id=er.report_id WHERE er.episode_id=episode.id
            AND t.account NOT IN ('unknown','readers') GROUP BY t.account ORDER BY COUNT(*) DESC, t.account LIMIT 1), 'unknown')""")
    return counts


def _matters(leg: Leg, own: Episode, other: Episode) -> bool:
    """Would joining the two give a result that neither has alone? One must bring the price paid, the other the price got."""
    def priced(ep: Episode, kinds: tuple[str, ...]) -> bool:
        return any(e["price_low"] is not None for e in ep.events(*kinds))
    return (priced(own, ("entry", "reentry")) and not priced(own, OUT) and priced(other, OUT)) or (priced(own, OUT) and not priced(own, ("entry", "reentry")) and priced(other, ("entry", "reentry")))


def _ask_about_link(conn: sqlite3.Connection, report: dict, ep: Episode, episode_id: str, points: float, why: list[str]) -> str:
    first = ep.legs[0].report
    return review.raise_item(conn, "link", "medium", "trade_report", report["record_id"],
                             f"{report['symbol_text'] or report['company_text']}: is the report of {report['published_on'] or 'unknown date'} the same position as the one first reported on {first['published_on'] or 'unknown date'}?",
                             {"episode": episode_id, "other_report": first["record_id"], "score": points, "reasons": why}, key=first["record_id"])


def _candidate(conn: sqlite3.Connection, report_id: str, episode_id: str, kind: str, points: float, why: list[str]) -> None:
    conn.execute("INSERT OR REPLACE INTO link_candidate(id, report_id, episode_id, kind, score, reasons) VALUES (?,?,?,?,?,?)",
                 (stable_id("lnk", report_id, episode_id, kind), report_id, episode_id, kind, points, dumps(why)))


def _by_plan(ep: Episode, merged: list[dict], plans: list[tuple[str, dict]]) -> None:
    """A purchase he never described. "I will add 200 shares of NSOL to the model portfolio when it hits $271", and from the next letter on
    NSOL is a model stock: it was bought near $271 between the two letters."""
    if account(ep) != "model portfolio" or any(m["type"] in IN and m["executed"] == "yes" for m in merged) or not ep.first_seen:
        return
    near = [(d, e) for d, e in plans if e["account"] == "model portfolio" and d < ep.first_seen and _days(ep.first_seen, d) <= PLAN_LASTS and e["price_low"] is not None and e["price_low"] == e["price_high"]]
    if not near or len({e["price_low"] for d, e in near if d == max(n[0] for n in near)}) != 1:
        return
    d, plan = max(near, key=lambda n: n[0])
    gone = any(m["type"] in OUT and m["event_date"] and m["event_date"] <= ep.first_seen for m in merged)        # the first he writes of it is its sale
    soon = date.fromisoformat(d) + timedelta(days=1)          # "tomorrow I will add": the next trading day, unless he writes of it as bought even earlier
    while soon.weekday() >= 5:
        soon += timedelta(days=1)
    merged.insert(0, {**plan, "type": "entry", "executed": "yes", "event_date": None if gone else min(soon.isoformat(), ep.first_seen), "date_precision": "unknown" if gone else "approximate", "date_text": None, "price_approx": 1, "price_kind": "trigger", "first_published_on": ep.first_seen, "state_after": "open", "conflict": 0, "differing": [], "sources": [],
                      "implied": f"he does not describe the purchase, but had announced it on {date.fromisoformat(d):%-d %B %Y} at this price, and writes of it as a model stock from here on", "proof": Proof(d, plan.get("passage"), plan.get("quote"))})


def _never_told(ep: Episode, merged: list[dict], counts: list[holdings.Count], unclear: list[tuple[str, dict]] = ()) -> None:
    """The end of a position he never described. "The model is now 100% in cash" proves it, though not the price; when "all of the stocks hit
    their stops", the stop he had set is the price. So it is when he writes "we did this model stock at $114", and $114 was the stop."""
    if ep.closed or account(ep) != "model portfolio" or (c := holdings.ended(counts, ep.symbols, ep.last_seen)) is None:
        return
    level = next((m for m in reversed(merged) if m["type"] in ("initial_stop", "stop_move") and m["price_low"] is not None), None)
    if level and (hint := next(((d, e) for d, e in unclear if ep.last_seen <= d <= c.day and e["price_low"] is not None and same_price(e, level)), None)):
        d, e = hint
        merged.append({**e, "type": "stop_hit", "executed": "yes", "event_date": d, "date_precision": "approximate", "price_approx": 1, "price_kind": "stop", "first_published_on": d, "state_after": "closed", "conflict": 0, "differing": [], "sources": [],
                       "implied": f"his words leave it open, but this was his stop, and on {date.fromisoformat(c.day):%-d %B %Y} {c.words}", "proof": Proof(d, e.get("passage"), e.get("quote"))})
        return
    close = _days(c.day, ep.last_seen) <= 14
    stopped = c.stopped and close and any(m["type"] in ("initial_stop", "stop_move") and m["price_low"] is not None for m in merged)
    merged.append({"type": "stop_hit" if stopped else "exit", "executed": "yes", "event_date": c.day if close else None, "date_precision": "approximate" if close else "unknown", "date_text": None, "price_low": None, "price_high": None, "price_text": None,
                   "price_approx": 0, "price_kind": "unknown", "quantity": None, "quantity_unit": "unknown", "quantity_text": None, "rationale": None, "first_published_on": c.day, "state_after": "closed", "conflict": 0, "differing": [], "sources": [],
                   "record_id": None, "seq": 999, "quote": c.sentence, "implied": f"he does not describe the sale, but on {date.fromisoformat(c.day):%-d %B %Y} {c.words}", "proof": c})


def _store(conn: sqlite3.Connection, key: str, ep: Episode, remembered: dict[str, set[str]], used: set[str], plans: list[tuple[str, dict]] = (), counts: list[holdings.Count] = (), unclear: list[tuple[str, dict]] = ()) -> str:
    members = list(dict.fromkeys(leg.report["record_id"] for leg in ep.legs))
    votes: dict[str, int] = defaultdict(int)
    for m in members:
        for old in remembered.get(m, ()):
            votes[old] += 1
    episode_id = next((e for e, _ in sorted(votes.items(), key=lambda v: (-v[1], v[0])) if e not in used), None) or stable_id("ep", key, members[0], ep.legs[0].index)
    while episode_id in used:
        episode_id = stable_id("ep", episode_id, "next")
    used.add(episode_id)

    merged = merge_events(ep)
    _by_plan(ep, merged, list(plans))
    _never_told(ep, merged, counts, unclear)
    if ep.direction != "short":
        imply_prices(merged, list(plans), " ".join(sorted(ep.symbols)))
    if account(ep) == "model portfolio":
        _as_announced(merged, list(plans))
    _first_stop(ep, merged, lambda a, b: _split(conn, ep.legs[0].report["company_id"], a, b))
    entry = next((e for e in merged if e["type"] in ("entry", "reentry") and e["executed"] == "yes"), None)
    leaving = [e for e in merged if e["type"] in OUT and e["executed"] == "yes"]
    last = leaving[-1] if leaving else None
    report = ep.legs[0].report
    symbol = next((s for leg in ep.legs if (s := leg.report["symbol_text"])), None) or db.scalar(conn, "SELECT NULLIF(symbol,'') FROM company WHERE id=?", (report["company_id"],)) or report["company_text"] or "?"
    conn.execute(
        "INSERT INTO episode(id, company_id, symbol, direction, classification, state, outcome, outcome_basis, entry_date, entry_precision, exit_date, exit_precision, "
        "first_issue_id, last_issue_id, first_seen_on, last_seen_on, quality) VALUES (?,?,?,?,?,?,'unknown','none',?,?,?,?,?,?,?,?,'thin')",
        (episode_id, report["company_id"], symbol, ep.direction,
         "executed" if any(leg.report["classification"] == "executed" for leg in ep.legs) else "retrospective", _state(ep, merged),
         entry["event_date"] if entry else None, entry["date_precision"] if entry else "unknown", last["event_date"] if last else None, last["date_precision"] if last else "unknown",
         report["issue_id"], ep.legs[-1].report["issue_id"], ep.first_seen, ep.last_seen))
    for m in members:
        by, why = ep.linked_by[m]
        conn.execute("INSERT INTO episode_report(report_id, episode_id, linked_by, reason) VALUES (?,?,?,?)", (m, episode_id, by, why))
    for n, e in enumerate(merged):
        proof = e.get("proof")
        eid = stable_id("ev", episode_id, e["sources"][0] if e["sources"] else f"{e['type']}:{proof.day}")
        conn.execute(
            "INSERT INTO episode_event(id, episode_id, seq, type, executed, event_date, date_precision, price_low, price_high, price_text, price_approx, price_kind, quantity, quantity_unit, quantity_text, rationale, first_published_on, state_after, conflict, implied, proof_passage, proof_quote) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (eid, episode_id, n, e["type"], e["executed"], e["event_date"], e["date_precision"], e["price_low"], e["price_high"], e["price_text"], e["price_approx"], e["price_kind"],
             e["quantity"], e["quantity_unit"], e["quantity_text"], e["rationale"], e["first_published_on"], e["state_after"], e["conflict"], e.get("implied"), proof and proof.passage_id, proof and proof.sentence))
        conn.executemany("INSERT OR IGNORE INTO episode_event_source(episode_event_id, event_record_id) VALUES (?,?)", [(eid, s) for s in e["sources"]])
        if e["conflict"]:
            review.raise_item(conn, "conflict", "high", "episode", episode_id,
                              f"{symbol}: issues disagree about the {e['type'].replace('_', ' ')} ({e['price_text'] or 'no price'} against " + ", ".join(str(d["price"] or d["date"]) for d in e["differing"]) + ")",
                              {"event": eid, "values": e["differing"]}, key=e["sources"][0])
    for m in members:
        for t in db.rows(conn, "SELECT term_id, basis FROM record_term WHERE record_id=?", (m,)):
            conn.execute("INSERT OR IGNORE INTO episode_term(episode_id, term_id, basis, source_record_id) VALUES (?,?,?,?)", (episode_id, t["term_id"], t["basis"], m))
    _label_breakout(conn, episode_id, ep, merged)
    return episode_id


def _label_breakout(conn: sqlite3.Connection, episode_id: str, ep: Episode, merged: list[dict]) -> None:
    if ep.direction == "short" or db.scalar(conn, "SELECT 1 FROM episode_term WHERE episode_id=? AND term_id='setup:breakout'", (episode_id,)):
        return
    for e in merged:
        if e["type"] not in ("entry", "reentry") or e["executed"] != "yes" or not e["sources"]:
            continue
        said = [(e["sources"][0], e["rationale"] or "")] + [(s, q["quote"]) for s in e["sources"] for q in conn.execute("SELECT quote FROM citation WHERE record_id=?", (s,))]
        hit = next((s for s, text in said if BREAKOUT.search(text) and not EARLY.search(text)), None)
        if hit:
            conn.execute("INSERT OR IGNORE INTO episode_term(episode_id, term_id, basis, source_record_id) SELECT ?, id, 'classified', ? FROM term WHERE id='setup:breakout'", (episode_id, hit))
            return
