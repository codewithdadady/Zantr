"""Synthetic newsletters for testing. NOT Dan Zanger.

The author, the stocks, the prices and every opinion here are invented. The files go into the separate 'fixture'
workspace with its own folder and database, every issue says on its face that it is synthetic, and the site shows a
permanent banner there. The real archive refuses the canned answers this module writes.
"""

from __future__ import annotations

import csv
import io
import random
import shutil
import zipfile
from dataclasses import dataclass, field
from datetime import date, timedelta
from email.message import EmailMessage
from xml.sax.saxutils import escape

import pymupdf
from PIL import Image

from .config import Settings
from .market import nyse
from .util import dumps

NOTICE = "SYNTHETIC TEST FIXTURE. The author, the stocks and every number in this letter are invented."
COMPANIES = {
    "ZZTA": ("Fictional Widgets", "Software"), "ZZTB": ("Imaginary Labs", "Biotechnology"), "ZZTC": ("Pretend Chips", "Semiconductors"), "ZZTD": ("Madeup Motors", "Transportation"),
    "ZZTE": ("Notreal Energy", "Energy"), "ZZTF": ("Sample Solar", "Solar and alternative energy"), "ZZTG": ("Placeholder Net", "Internet"), "ZZTH": ("Mock Metals", "Steel, metals and mining"),
    "ZZTM": ("Paper Pipelines", "Energy"), "ZZTN": ("Unreal Estates", "Homebuilders and housing"), "ZZTO": ("Cardboard Cloud", "Software"), "ZZTP": ("Plaster Pharma", "Biotechnology"), "ZZTQ": ("Quasi Quarries", "Steel, metals and mining"),
    "ZZTI": ("Dummy Devices", "Semiconductors"), "ZZTJ": ("Invented Foods", "Retail and restaurants"), "ZZTK": ("Phantom Phones", "Telecommunications"), "ZZTL": ("Example Homes", "Homebuilders and housing"),
}
SPECIAL = {"ZZTM", "ZZTN", "ZZTO", "ZZTP", "ZZTQ"}         # trades written by hand below, with answers worked out by hand
# A symbol that two companies use one after the other, and a company that changes its symbol. Both leave a question for a person.
WHO = [(date(2001, 6, 1), "ZZTR", "Rehearsal Records"), (date(2002, 6, 1), "ZZTS", "Stand-in Stores"), (date(2004, 6, 1), "ZZTV", "Stand-in Stores"), (date(2005, 6, 1), "ZZTR", "Papier Robotics")]
SETUPS = ["flat base", "cup and handle", "high tight flag", "ascending triangle", "double bottom", "channel breakout"]

# (domain, kind, topics, lesson categories, sentence, plain restatement, extra fields)
NOTES: list[tuple] = [
    ("methodology", "criteria", ["Volume"], ["Breakouts"], "I want volume to run at least 50% above normal on the day a sample stock leaves its base.", "Breakouts should come with volume at least half again above normal.", {"importance": "core", "importance_reason": "It is the test he applies to every breakout."}),
    ("methodology", "failure_sign", ["Breakout"], ["Breakouts", "Exits"], "If a sample stock falls back into its base within 3 days, the breakout has failed and I leave.", "A return into the base within three days counts as a failed breakout.", {"importance": "core", "importance_reason": "It defines when he is wrong."}),
    ("methodology", "trigger", ["Entries"], ["Entries"], "My invented rule is to buy within 5% of the pivot and never to chase above that.", "Buy no more than 5% above the pivot.", {"qualifiers": "Only within 5% of the pivot.", "importance": "core", "importance_reason": "It sets the entry window."}),
    ("methodology", "stop", ["Stop losses"], ["Risk management"], "The first stop belongs just under the low of the breakout day, not at a round number.", "Put the first stop under the low of the breakout day.", {"importance": "core", "importance_reason": "It fixes the risk of every trade."}),
    ("methodology", "definition", ["Flat base"], ["Chart reading"], "A flat base in this sample letter is five weeks or more of sideways trading in a narrow range.", "A flat base is at least five weeks of narrow, sideways trading.", {"importance": "useful"}),
    ("methodology", "definition", ["Cup and handle"], ["Chart reading"], "The handle of a cup and handle should drift down on quiet volume before the sample stock moves.", "The handle drifts lower on light volume.", {"importance": "useful"}),
    ("methodology", "sizing", ["Position sizing"], ["Position sizing"], "I keep any one invented stock to 25% of the account until it has proved itself.", "Cap a new position at a quarter of the account.", {"importance": "useful"}),
    ("methodology", "management", ["Adding to winners"], ["Portfolio management"], "I only add to a position that is already showing a profit.", "Add only to winning positions.", {"importance": "core", "importance_reason": "It decides when risk may grow."}),
    ("psychology", "lesson", ["Accepting losses"], ["Psychology", "Mistakes to avoid"], "A small loss is the cost of doing business, and a large one is a decision I put off.", "Small losses are normal; large ones come from delay.", {"importance": "core", "importance_reason": "He returns to it after every losing spell."}),
    ("psychology", "experience", ["Overtrading"], ["Psychology", "Mistakes to avoid"], "I overtraded the sample market last month and gave back half of my gains.", "He overtraded and lost half of a month's gains.", {"personal_experience": True, "admits_mistake": True, "tense": "retrospective", "importance": "useful"}),
    ("psychology", "advice", ["Patience"], ["How to improve"], "Patience pays more than brilliance, so wait for the right sample chart.", "Waiting for a good chart matters more than being clever.", {"importance": "useful"}),
    ("psychology", "warning", ["Fear of missing out"], ["Mistakes to avoid"], "Do not chase a stock because you missed the move; another one will set up.", "Missing a move is no reason to chase it.", {"importance": "useful"}),
    ("cash", "advice", ["Sitting in cash"], ["How to survive", "Market timing"], "When breakouts fail one after another, sitting in cash is the best trade there is.", "Go to cash when breakouts keep failing.", {"signals": ["breakouts failing one after another"], "importance": "core", "importance_reason": "It is his rule for bad markets."}),
    ("cash", "rant", ["When not to trade"], ["How to survive"], "I cannot say this loudly enough: stop trading a sample market that keeps taking your money!", "Stop trading when the market keeps producing losses.", {"importance": "useful"}),
    ("cash", "reentry", ["Getting back in"], ["Market timing"], "I will step back in once I see ten fresh bases and leaders holding their breakouts.", "He returns when many stocks have new bases and leaders hold their breakouts.", {"signals": ["ten fresh bases", "leaders holding breakouts"], "importance": "core", "importance_reason": "It says what ends a period in cash."}),
    ("cash", "action", ["Reducing exposure"], ["Risk management"], "I cut my exposure and I am 75% in cash this week.", "He reduced exposure to about a quarter invested.", {"tense": "contemporaneous", "exposure_text": "75% in cash", "importance": "useful"}),
    ("lesson", "tip", ["Studying charts"], ["How to study charts", "How to improve"], "Print the charts of the year's biggest invented winners and study them every evening.", "Study printed charts of the biggest winners daily.", {"importance": "core", "importance_reason": "He names it as the way to improve."}),
    ("lesson", "rule", ["Profit taking"], ["Exits"], "Sell part of the position into strength after a run of 20% or more in two weeks.", "Take partial profits after a fast 20% run.", {"importance": "core", "importance_reason": "It is his selling rule for fast moves."}),
    ("lesson", "quotation", ["Discipline"], ["Psychology"], "As my invented colleague Pat Example says, discipline beats opinion.", "A colleague's saying: discipline matters more than opinion.", {"speaker": "other", "speaker_name": "Pat Example", "importance": "minor"}),
    ("decision", "rationale", ["Failed breakouts"], ["Exits"], "The stock slipped back under its pivot on heavy selling, so I sold at once instead of hoping.", "He sold as soon as the stock fell back under its pivot.", {"situation": "A stock he had just bought slipped back under its pivot on heavy selling", "inputs": ["price back under the pivot", "heavy selling"], "alternatives": "holding and hoping", "action": "He sold at once", "rationale": "a failed breakout rarely repairs itself quickly", "importance": "useful"}),
    ("decision", "rationale", ["Not trading"], ["Market timing"], "Nothing on my screens was set up, so I did nothing at all this week.", "With no setups available he made no trades.", {"situation": "No stock on his screens was set up", "inputs": ["no valid bases"], "action": "He did nothing", "rationale": "no setup means no trade", "tense": "contemporaneous", "importance": "useful"}),
]
VARIANTS = {2: "I look for volume at least 60% above normal when a sample stock leaves its base.", 14: "When breakouts keep failing, cash is the best position in this sample letter."}
MARKETS = {
    "bull": ("The sample market is in a strong bull market and leaders are breaking out on volume.", "Bull market", "bullish", "aggressive", "I am fully invested.", "increase", False),
    "bear": ("This is a bear market and breakouts in the sample market fail within days.", "Bear market", "bearish", "mostly_cash", "I am 80% in cash.", "decrease", True),
    "chop": ("The sample market is choppy and trendless, with no follow-through in either direction.", "Sideways or choppy market", "neutral", "defensive", "I am 30% invested.", "decrease", True),
    "correction": ("The market is in a correction and distribution days are piling up.", "Correction", "bearish", "defensive", "I am 50% invested.", "decrease", True),
}


@dataclass
class Draft:
    day: date
    paragraphs: list[str] = field(default_factory=list)
    reports: list[dict] = field(default_factory=list)
    mentions: list[dict] = field(default_factory=list)
    market: list[dict] = field(default_factory=list)
    sector: list[dict] = field(default_factory=list)
    claims: list[dict] = field(default_factory=list)
    notes: list[dict] = field(default_factory=list)
    chart: tuple[str, list[tuple]] | None = None
    table: list[list[str]] | None = None


def _label(*names: str, his: bool = True) -> list[dict]:
    return [{"name": n, "his_term": his} for n in names]


def _cite(quote: str) -> dict:
    return {"passage": "P1", "quote": quote}


def _event(kind: str, quote: str, *, price: str = "", executed: str = "yes", price_kind: str = "fill", when: str = "", size: str = "", why: str = "") -> dict:
    return {"type": kind, "executed": executed, "date_text": when, "price_text": price, "price_kind": price_kind, "quantity_text": size, "rationale": why, **_cite(quote)}


def _headline(symbol: str, classification: str, events: list[dict], direction: str) -> str:
    """What a careful reader would write over the report."""
    does = {"entry": "Shorts" if direction == "short" else "Buys", "exit": "Covers" if direction == "short" else "Sells", "stop_hit": "Is stopped out of", "partial_exit": "Sells part of", "add": "Adds to", "hold": "Still holds", "planned_entry": "Watches"}
    for e in events:
        if e["type"] in does:
            return f"{does[e['type']]} {symbol}{' at ' if e['price_text'] and e['type'] != 'planned_entry' else ' for ' if e['price_text'] else ''}{e['price_text']}"
    return f"Looks back at {symbol}" if classification == "retrospective" else f"Names {symbol}"


def _report(symbol: str, quote: str, events: list[dict], *, classification: str = "executed", state: str = "open", outcome: str = "unknown", setup: str = "", direction: str = "long", reasons: list[dict] = (), ret: str = "", ambiguity: str = "") -> dict:
    name, sector = COMPANIES[symbol]
    return {"headline": _headline(symbol, classification, events, direction), "symbol": symbol, "company": name, "exchange": "", "direction": direction, "classification": classification, "state": state, "outcome": outcome, "return_text": ret, "profit_text": "", "fees_text": "",
            "capital_text": "", "risk_text": "", "setups": _label(setup) if setup else [], "sector": sector, "industry": "", "themes": [], "ambiguity": ambiguity, "confidence": "high", "evidence": [_cite(quote)], "events": events, "reasons": list(reasons)}


def _reason(question: str, answer: str, quote: str, basis: str = "reported") -> dict:
    return {"question": question, "answer": answer, "basis": basis, **_cite(quote)}


def _day(d: date) -> str:
    return f"{d:%B} {d.day}"


def _session(d: date) -> date:
    while not nyse.is_open(d):
        d += timedelta(days=1)
    return d


def _phase(d: date) -> str:
    if d.year in (2001, 2002, 2008):
        return "bear"
    if d.year in (2004, 2011, 2015) or (d.year == 2018 and d.month > 9):
        return "chop"
    if d.year == 2020 and d.month in (2, 3, 4):
        return "correction"
    return "bull"


def _write_story(rng: random.Random, issues: list[Draft], truth: list[dict]) -> dict[str, list[tuple]]:
    """Trades that run across issues, with the prices a chart can be drawn from. `truth` lists every trade that was made up."""
    anchors: dict[str, list[tuple[date, float]]] = {}
    busy: dict[str, date] = {}
    for i, issue in enumerate(issues):
        phase = _phase(issue.day)
        if rng.random() > (0.62 if phase == "bull" else 0.3) or i + 3 >= len(issues):
            continue
        free = [s for s in COMPANIES if s not in SPECIAL and busy.get(s, date.min) < issue.day]
        if not free:
            continue
        symbol, setup = rng.choice(free), rng.choice(SETUPS)
        name = COMPANIES[symbol][0]
        pivot = round(rng.uniform(14, 90), 2)
        idea = f"{name} ({symbol}) has built a {setup} with a buy point at {pivot:.2f}."
        issue.paragraphs.append(idea + " No position yet.")
        issue.reports.append(_report(symbol, idea, [_event("planned_entry", idea, price=f"{pivot:.2f}", executed="no", price_kind="pivot")], classification="watchlist", state="unknown", setup=setup))
        issue.chart = issue.chart or (symbol, [])
        issue.table = issue.table or [["Symbol", "Company", "Buy point"], [symbol, name, f"{pivot:.2f}"]]
        if rng.random() < 0.25:
            busy[symbol] = issue.day + timedelta(days=40)
            continue                                    # an idea that never became a trade

        bought = _session(issue.day + timedelta(days=rng.randint(1, 4)))
        entry = round(pivot * rng.uniform(1.001, 1.03), 2)
        stop = round(entry * rng.uniform(0.92, 0.96), 2)
        good = rng.random() < {"bull": 0.58, "chop": 0.3, "bear": 0.18, "correction": 0.25}[phase]
        out = issues[i + 1]
        if bought > out.day:
            continue
        q1 = f"I bought {symbol} at {entry:.2f} on {_day(bought)} as it cleared its {setup} on heavy volume."
        q2 = f"My first stop on {symbol} is {stop:.2f}, just under the low of that day."
        out.paragraphs.append(f"{q1} {q2}")
        events = [_event("entry", q1, price=f"{entry:.2f}", when=_day(bought), why=f"it cleared its {setup} on heavy volume"), _event("initial_stop", q2, price=f"{stop:.2f}", executed="unknown", price_kind="stop", why="just under the low of that day")]
        if rng.random() < 0.35:
            target = round(entry * 1.25, 2)
            q3 = f"I would be happy with {target:.2f} on {symbol}."
            out.paragraphs[-1] += " " + q3
            events.append(_event("target", q3, price=f"{target:.2f}", executed="no", price_kind="target"))
        out.reports.append(_report(symbol, q1, events, setup=setup, reasons=[_reason("entry", f"It cleared its {setup} on heavy volume.", q1), _reason("stop", "The stop sits just under the low of the breakout day.", q2), _reason("evidence", "Heavy volume on the breakout.", q1, "paraphrase")]))
        real = {"symbol": symbol, "bought": bought.isoformat(), "entry": entry, "stop": stop, "parts": [], "sold": None, "exit": None}
        truth.append(real)
        path = [(bought - timedelta(days=170), entry * 0.72), (bought - timedelta(days=45), pivot * 0.97), (bought - timedelta(days=3), pivot * 0.985), (bought, entry)]

        hold = rng.randint(2, 6) if good else rng.randint(1, 2)
        left = issues[min(i + 1 + hold, len(issues) - 1)]
        sold = _session(left.day - timedelta(days=rng.randint(3, 6)))
        while sold > left.day:
            sold -= timedelta(days=1)
        if sold <= bought or rng.random() < 0.1:
            busy[symbol] = date(2100, 1, 1) if rng.random() < 0.3 else issue.day + timedelta(days=400)
            path.append((_session(bought + timedelta(days=60)), entry * rng.uniform(0.9, 1.3)))
            anchors.setdefault(symbol, []).extend(path)
            continue                                    # never mentioned again: the outcome stays unknown
        price = round(entry * (rng.uniform(1.12, 2.1) if good else rng.uniform(0.9, 0.985)), 2)
        if good and hold >= 3 and rng.random() < 0.55:
            mid = issues[min(i + 2 + rng.randint(0, hold - 2), len(issues) - 1)]
            part_day = _session(mid.day - timedelta(days=3))
            if bought < part_day < sold and mid is not left:
                part = round(entry + (price - entry) * 0.6, 2)
                q = f"I sold half of my {symbol} at {part:.2f} on {_day(part_day)} after its fast run."
                new_stop = round(entry * 1.02, 2)
                q_stop = f"I raised the stop on the rest of {symbol} to {new_stop:.2f}."
                mid.paragraphs.append(f"{q} {q_stop}")
                mid.reports.append(_report(symbol, q, [_event("partial_exit", q, price=f"{part:.2f}", when=_day(part_day), size="half", why="after its fast run"), _event("stop_move", q_stop, price=f"{new_stop:.2f}", executed="unknown", price_kind="stop")],
                                           state="partial", reasons=[_reason("reduce", "The stock had run fast.", q)]))
                path.append((part_day, part))
                real["parts"].append({"date": part_day.isoformat(), "price": part, "share": 0.5})
        elif rng.random() < 0.5:
            mid = issues[i + 2]
            if bought < mid.day < sold and mid is not left:
                q = f"I am still holding {symbol} and it is acting well."
                mid.paragraphs.append(q)
                mid.reports.append(_report(symbol, q, [_event("hold", q, executed="unknown", price_kind="unknown")]))
        stopped = not good and rng.random() < 0.6
        if stopped:
            price = stop
            q = f"I was stopped out of {symbol} at {price:.2f} on {_day(sold)}."
            why = "The breakout failed and the stock fell back into its base."
        else:
            q = f"I sold {'the rest of my ' if path[-1][0] != bought else 'my '}{symbol} at {price:.2f} on {_day(sold)}."
            why = "The trend line broke on heavy volume." if good else "The stock would not move and better charts were waiting."
        left.paragraphs.append(f"{q} {why}")
        more = [_reason("exit", why, why)] + ([] if good else [_reason("went_wrong", why, why)]) + ([_reason("went_right", "He let the position run and sold when the trend line broke.", why, "interpretation")] if good else [])
        left.reports.append(_report(symbol, q, [_event("stop_hit" if stopped else "exit", q, price=f"{price:.2f}", when=_day(sold), why=why)], state="closed", outcome="win" if good else "loss", setup=setup, reasons=more))
        real.update(sold=sold.isoformat(), exit=price)
        if not good and rng.random() < 0.5:
            q = f"{symbol} taught me again that a failed breakout rarely repairs itself."
            left.paragraphs.append(q)
            left.notes.append({**_note("psychology", "lesson", ["Accepting losses"], ["Mistakes to avoid"], q, "A failed breakout rarely recovers, so waiting does not help."), "symbols": [symbol], "tense": "retrospective", "personal_experience": True, "admits_mistake": rng.random() < 0.5})
            left.reports[-1]["reasons"].append(_reason("his_lesson", "A failed breakout rarely repairs itself.", q))
        path += [(sold, price), (sold + timedelta(days=90), price * rng.uniform(0.75, 1.15))]
        anchors.setdefault(symbol, []).extend(path)
        busy[symbol] = sold + timedelta(days=200)
    return anchors


def _write_specials(issues: list[Draft], truth: list[dict], anchors: dict[str, list[tuple]]) -> None:
    """Cases that random stories do not produce. Every expected number is worked out by hand in the comment beside it."""
    if len(issues) < 62:
        return

    def d(n: int, back: int) -> date:
        day = issues[n].day - timedelta(days=back)
        while not nyse.is_open(day):
            day -= timedelta(days=1)
        return day

    # Share counts throughout: 1,000 at 30 and 500 at 33 cost 46,500; 750 at 40 and 750 at 45 bring 63,750.
    # Gain 17,250 = 37.0968 %. First risk 1,000 x 1.50 = 1,500, so 11.5R.
    b, a, p, e = d(40, 3), d(42, 4), d(45, 3), d(47, 2)
    q1, q2 = f"I bought 1,000 shares of ZZTM at 30.00 on {_day(b)} out of its flat base.", "My first stop on ZZTM is 28.50."
    issues[40].paragraphs.append(f"{q1} {q2}")
    issues[40].reports.append(_report("ZZTM", q1, [_event("entry", q1, price="30.00", when=_day(b), size="1,000 shares", why="out of its flat base"), _event("initial_stop", q2, price="28.50", executed="unknown", price_kind="stop")], setup="flat base",
                                      reasons=[_reason("entry", "It came out of its flat base.", q1), _reason("stop", "The stop was set when he bought.", q2, "paraphrase")]))
    q = f"I added 500 shares of ZZTM at 33.00 on {_day(a)} because it was already working."
    issues[42].paragraphs.append(q)
    issues[42].reports.append(_report("ZZTM", q, [_event("add", q, price="33.00", when=_day(a), size="500 shares", why="because it was already working")], reasons=[_reason("add", "The position was already working.", q)]))
    q = f"I sold 750 shares of ZZTM at 40.00 on {_day(p)} into strength."
    issues[45].paragraphs.append(q)
    issues[45].reports.append(_report("ZZTM", q, [_event("partial_exit", q, price="40.00", when=_day(p), size="750 shares", why="into strength")], state="partial", reasons=[_reason("reduce", "He sold into strength.", q)]))
    q, lesson = f"I sold the last 750 shares of ZZTM at 45.00 on {_day(e)}.", "ZZTM reminded me that adding only to a winner keeps the risk where it started."
    issues[47].paragraphs.append(f"{q} {lesson}")
    issues[47].reports.append(_report("ZZTM", q, [_event("exit", q, price="45.00", when=_day(e), size="750 shares")], state="closed", outcome="win", reasons=[_reason("his_lesson", "Adding only to a winner keeps the risk where it started.", lesson)]))
    issues[47].notes.append({**_note("methodology", "reflection", ["Adding to winners"], ["Portfolio management"], lesson, "Adding only to winners keeps the original risk unchanged."), "symbols": ["ZZTM"], "tense": "retrospective", "importance": "core", "importance_reason": "It ties a rule to a finished trade."})
    truth.append({"symbol": "ZZTM", "bought": b.isoformat(), "entry": 30.0, "stop": 28.5, "sold": e.isoformat(), "exit": 45.0, "parts": [], "return": 17250 / 46500 * 100, "r": 11.5, "usd": 17250})
    anchors["ZZTM"] = [(b - timedelta(days=170), 24.0), (b - timedelta(days=30), 29.4), (b, 30.0), (a, 33.0), (p, 40.0), (e, 45.0), (e + timedelta(days=90), 52.0)]

    # A short: (62 - 48) / 62 = 22.5806 %, risk 65 - 62 = 3, so 14 / 3 = 4.6667R.
    b, e = d(12, 3), d(14, 2)
    q1, q2 = f"I shorted ZZTN at 62.00 on {_day(b)} when it broke its trend line.", "I will cover ZZTN if it trades at 65.00."
    issues[12].paragraphs.append(f"{q1} {q2}")
    issues[12].reports.append(_report("ZZTN", q1, [_event("entry", q1, price="62.00", when=_day(b), why="it broke its trend line"), _event("initial_stop", q2, price="65.00", executed="unknown", price_kind="stop")], direction="short", reasons=[_reason("entry", "It broke its trend line.", q1)]))
    q = f"I covered my ZZTN short at 48.00 on {_day(e)}."
    issues[14].paragraphs.append(q)
    issues[14].reports.append(_report("ZZTN", q, [_event("exit", q, price="48.00", when=_day(e))], direction="short", state="closed", outcome="win"))
    truth.append({"symbol": "ZZTN", "bought": b.isoformat(), "entry": 62.0, "stop": 65.0, "sold": e.isoformat(), "exit": 48.0, "parts": [], "return": 14 / 62 * 100, "r": 14 / 3})
    anchors["ZZTN"] = [(b - timedelta(days=170), 70.0), (b - timedelta(days=20), 66.0), (b, 62.0), (e, 48.0), (e + timedelta(days=90), 41.0)]

    # In and out at the same price: 0 %, 0R.
    b, e = d(50, 4), d(51, 3)
    q1, q2 = f"I bought ZZTO at 25.00 on {_day(b)}.", "My first stop on ZZTO is 24.00."
    issues[50].paragraphs.append(f"{q1} {q2}")
    issues[50].reports.append(_report("ZZTO", q1, [_event("entry", q1, price="25.00", when=_day(b)), _event("initial_stop", q2, price="24.00", executed="unknown", price_kind="stop")]))
    q = f"I got out of ZZTO at 25.00 on {_day(e)} because nothing happened."
    issues[51].paragraphs.append(q)
    issues[51].reports.append(_report("ZZTO", q, [_event("exit", q, price="25.00", when=_day(e), why="because nothing happened")], state="closed", outcome="breakeven", reasons=[_reason("exit", "Nothing happened.", q)]))
    truth.append({"symbol": "ZZTO", "bought": b.isoformat(), "entry": 25.0, "stop": 24.0, "sold": e.isoformat(), "exit": 25.0, "parts": [], "return": 0.0, "r": 0.0})
    anchors["ZZTO"] = [(b - timedelta(days=170), 20.0), (b, 25.0), (e, 25.0), (e + timedelta(days=90), 22.0)]

    # A range stays a range: between (22 - 19) / 19 = 15.789 % and (22 - 18.5) / 18.5 = 18.919 %. A win either way.
    b, e = d(55, 3), d(58, 3)
    q = f"I bought ZZTP between 18.50 and 19.00 on {_day(b)}."
    issues[55].paragraphs.append(q)
    issues[55].reports.append(_report("ZZTP", q, [_event("entry", q, price="between 18.50 and 19.00", when=_day(b))]))
    q = f"I sold my ZZTP at 22.00 on {_day(e)}."
    issues[58].paragraphs.append(q)
    issues[58].reports.append(_report("ZZTP", q, [_event("exit", q, price="22.00", when=_day(e))], state="closed"))
    truth.append({"symbol": "ZZTP", "bought": b.isoformat(), "entry": None, "stop": None, "sold": e.isoformat(), "exit": 22.0, "parts": [], "low": 3 / 19 * 100, "high": 3.5 / 18.5 * 100})
    anchors["ZZTP"] = [(b - timedelta(days=170), 14.0), (b, 18.75), (e, 22.0), (e + timedelta(days=90), 25.0)]

    # A look back at a trade from before the archive begins. It is a trade he reports, but nothing about it can be measured.
    q = "Back in 1999 I made 180% in ZZTQ before the sample archive even started."
    issues[10].paragraphs.append(q)
    issues[10].reports.append({**_report("ZZTQ", q, [], classification="retrospective", state="closed", outcome="win"), "return_text": "180%"})
    # A teaching example is not a trade.
    q = "Suppose you buy a sample stock such as ZZTQ at 50 and put the stop at 47: you risk three points."
    issues[30].paragraphs.append(q)
    issues[30].reports.append(_report("ZZTQ", q, [_event("planned_entry", q, price="50", executed="no", price_kind="unknown")], classification="hypothetical", state="unknown"))


def _note(domain: str, kind: str, topics: list[str], cats: list[str], quote: str, plain: str) -> dict:
    return {"headline": plain.rstrip("."), "domain": domain, "kind": kind, "statement": plain, "speaker": "dan", "speaker_name": "", "tense": "general", "context": "", "qualifiers": "", "exceptions": "", "topics": _label(*topics), "lesson_categories": cats, "symbols": [],
            "situation": "", "inputs": [], "alternatives": "", "rationale": "", "action": "", "invalidation": "", "consequence": "", "signals": [], "exposure_text": "", "personal_experience": False, "admits_mistake": False, "importance": "useful", "importance_reason": "",
            "confidence": "high", "evidence": [_cite(quote)]}


def _write_commentary(rng: random.Random, issues: list[Draft]) -> None:
    for n, issue in enumerate(issues):
        text, regime, stance, posture, exposure, move, cash = MARKETS[_phase(issue.day)]
        shown = rng.random() < 0.7
        issue.paragraphs.insert(0, f"{text} {exposure}" if shown else text)
        issue.market.append({"headline": f"{regime} conditions", "tense": "contemporaneous", "period_text": "", "stance": stance, "what": text.rstrip("."), "assessment": "", "indicators": ["breakouts", "volume"], "indexes": ["the sample index"], "price_volume": "",
                             "posture": posture if shown else "unknown", "exposure_text": exposure.removeprefix("I am ").rstrip(".") if shown else "", "exposure_move": move if shown else "unknown", "advises_cash": cash, "forecast": "", "trigger_text": "", "later": "",
                             "regimes": _label(regime), "topics": _label("Market leadership" if stance == "bullish" else "Breakout failures", his=False), "confidence": "high", "evidence": [_cite(text), *([_cite(exposure)] if shown else [])]})
        if n % 9 == 4:
            q = "If the index holds above 1,200 for two weeks I expect a new leg higher."
            issue.paragraphs.append(q)
            issue.market.append({"headline": "Expects a new leg higher above 1,200", "tense": "forecast", "period_text": "the next two weeks", "stance": "bullish", "what": "The index is testing 1,200", "assessment": "", "indicators": [], "indexes": ["the sample index"],
                                 "price_volume": "", "posture": "unknown", "exposure_text": "", "exposure_move": "unknown", "advises_cash": False, "forecast": "a new leg higher", "trigger_text": "the index holds above 1,200 for two weeks", "later": "", "regimes": [], "topics": [],
                                 "confidence": "medium", "evidence": [_cite(q)]})
        for _ in range(rng.choice([1, 2, 2, 3])):
            k = rng.randrange(len(NOTES))
            domain, kind, topics, cats, sentence, plain, extra = NOTES[k]
            if any(x["evidence"][0]["quote"] == sentence for x in issue.notes) or (domain == "cash" and _phase(issue.day) == "bull" and rng.random() < 0.8):
                continue
            quote = VARIANTS[k] if k in VARIANTS and rng.random() < 0.3 else sentence
            issue.paragraphs.append(quote)
            issue.notes.append({"headline": plain.rstrip("."), "domain": domain, "kind": kind, "statement": plain, "speaker": extra.get("speaker", "dan"), "speaker_name": extra.get("speaker_name", ""), "tense": extra.get("tense", "general"),
                                "context": f"Written during {regime.lower()} conditions.", "qualifiers": extra.get("qualifiers", ""), "exceptions": "", "topics": _label(*topics), "lesson_categories": cats, "symbols": [], "situation": extra.get("situation", ""),
                                "inputs": extra.get("inputs", []), "alternatives": extra.get("alternatives", ""), "rationale": extra.get("rationale", ""), "action": extra.get("action", ""), "invalidation": "", "consequence": "", "signals": extra.get("signals", []),
                                "exposure_text": extra.get("exposure_text", ""), "personal_experience": extra.get("personal_experience", False), "admits_mistake": extra.get("admits_mistake", False), "importance": extra.get("importance", "minor"),
                                "importance_reason": extra.get("importance_reason", ""), "confidence": "high", "evidence": [_cite(quote)]})
        if n % 5 == 2:
            s = rng.choice(list(COMPANIES))
            sector = COMPANIES[s][1]
            q = f"{COMPANIES[s][0]} ({s}) is leading the {sector.lower()} group and I think it could double."
            issue.paragraphs.append(q)
            issue.mentions.append({"headline": f"{s} leads its group", "symbol": s, "company": COMPANIES[s][0], "exchange": "", "kind": "upside_view", "stance": "bullish", "statement": f"{s} leads its group and could double.", "level_text": "", "upside_text": "could double",
                                   "setups": [], "sector": sector, "themes": [], "confidence": "high", "evidence": [_cite(q)]})
            issue.sector.append({"headline": f"{sector} leads", "kind": "leadership", "stance": "bullish", "statement": f"The {sector.lower()} group is among the leaders.", "sectors": [sector], "themes": [], "symbols": [s], "tense": "contemporaneous", "confidence": "high", "evidence": [_cite(q)]})
        for start, s, name in WHO:
            if issue.day >= start and (n == 0 or issues[n - 1].day < start):
                q = f"{name} ({s}) is worth a look on the sample watchlist."
                issue.paragraphs.append(q)
                issue.mentions.append({"headline": f"{s} is worth a look", "symbol": s, "company": name, "exchange": "", "kind": "chart_comment", "stance": "neutral", "statement": f"{name} is worth a look.", "level_text": "", "upside_text": "",
                                       "setups": [], "sector": "", "themes": [], "confidence": "high", "evidence": [_cite(q)]})
        if issue.day.month == 12 and n % 2:
            q = f"My sample account closed {issue.day.year} up 34%."
            issue.paragraphs.append(q)
            issue.claims.append({"headline": f"Says the account gained in {issue.day.year}", "statement": f"He says his account closed {issue.day.year} with a gain.", "figures_text": "up 34%", "period_text": str(issue.day.year), "speaker": "dan", "speaker_name": "", "confidence": "high", "evidence": [_cite(q)]})


# ───────────────────────────── prices ─────────────────────────────

def _bars(rng: random.Random, anchors: list[tuple[date, float]]) -> list[tuple]:
    """Random days that pass through every price the letter mentions."""
    points: dict[date, float] = {}
    for d, p in sorted(anchors):
        points.setdefault(_session(d), p)
    days = sorted(points)
    out, previous = [], points[days[0]]
    for a, b in zip(days, days[1:], strict=False):
        span = [d for d in (a + timedelta(days=k) for k in range((b - a).days)) if nyse.is_open(d)]
        for k, d in enumerate(span):
            target = points[a] + (points[b] - points[a]) * k / max(1, len(span))
            close = points[d] if d in points else target * (1 + rng.gauss(0, 0.012))
            o = previous * (1 + rng.gauss(0, 0.004))
            high, low = max(o, close) * (1 + abs(rng.gauss(0, 0.008))), min(o, close) * (1 - abs(rng.gauss(0, 0.008)))
            out.append((d.isoformat(), round(o, 2), round(high + 0.01, 2), round(max(0.1, low - 0.01), 2), round(close, 2), int(rng.uniform(4e5, 9e5) * (2.4 if d in points else 1))))
            previous = close
    return out


# ───────────────────────────── files in many formats ─────────────────────────────

def _pdf(issue: Draft, bars: list[tuple]) -> pymupdf.Document:
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    y = 54.0

    def put(text: str, size: float, font: str = "helv", gap: float = 8) -> None:
        nonlocal page, y
        height = (len(text) * size * 0.5 / 500 + 1.3) * size * 1.35 + 4
        if y + height > 740:
            page = doc.new_page(width=612, height=792)
            y = 54.0
        left = page.insert_textbox(pymupdf.Rect(54, y, 558, y + height + 30), text, fontsize=size, fontname=font)
        y += height + 30 - max(0, left) + gap

    put("The Sample Letter", 22, "hebo")
    put(f"{issue.day:%A}, {_day(issue.day)}, {issue.day.year}", 11)
    put(NOTICE, 8.5, "heit")
    put("Market comment", 14, "hebo")
    put(issue.paragraphs[0], 10.5)
    put("Stocks and notes", 14, "hebo")
    for p in issue.paragraphs[1:]:
        put(p, 10.5)
    if bars:
        if y > 520:
            page = doc.new_page(width=612, height=792)
            y = 54.0
        _draw_chart(page, pymupdf.Rect(70, y + 6, 540, y + 206), bars)
        y += 216
        put(f"{issue.chart[0]} daily chart. Invented prices.", 9, "heit")
    for n, p in enumerate(doc, start=1):
        p.insert_text((300, 776), str(n), fontsize=8)
    return doc


def _draw_chart(page: pymupdf.Page, box: pymupdf.Rect, bars: list[tuple]) -> None:
    bars = bars[-70:]
    top, bottom = max(b[2] for b in bars), min(b[3] for b in bars)
    sy = lambda v: box.y1 - 16 - (v - bottom) / (top - bottom) * (box.height - 26)         # noqa: E731
    page.draw_rect(box, color=(0.5, 0.5, 0.5), width=0.7)
    for k in range(5):
        v = bottom + (top - bottom) * k / 4
        page.draw_line((box.x0, sy(v)), (box.x1 - 40, sy(v)), color=(0.85, 0.85, 0.85), width=0.4)
        page.insert_text((box.x1 - 36, sy(v) + 3), f"{v:.2f}", fontsize=7)
    step = (box.width - 48) / len(bars)
    for k, b in enumerate(bars):
        x = box.x0 + 4 + k * step
        colour = (0.1, 0.5, 0.3) if b[4] >= b[1] else (0.75, 0.25, 0.1)
        page.draw_line((x, sy(b[3])), (x, sy(b[2])), color=colour, width=0.8)
        page.draw_line((x, sy(b[4])), (x + step * 0.6, sy(b[4])), color=colour, width=0.8)
        if k % 18 == 0:
            page.insert_text((x, box.y1 - 4), f"{date.fromisoformat(b[0]):%b %d}", fontsize=7)


def _scan(doc: pymupdf.Document, rng: random.Random) -> bytes:
    out = pymupdf.open()
    for page in doc:
        pix = page.get_pixmap(dpi=170, colorspace=pymupdf.csGRAY)
        img = Image.frombytes("L", (pix.width, pix.height), pix.samples).rotate(rng.uniform(-0.4, 0.4), fillcolor=250, expand=False)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=70)
        new = out.new_page(width=page.rect.width, height=page.rect.height)
        new.insert_image(new.rect, stream=buf.getvalue())
    return out.tobytes()


def _html(issue: Draft) -> str:
    rows = "".join("<tr>" + "".join(f"<td>{escape(c)}</td>" for c in r) + "</tr>" for r in issue.table or [])
    body = "".join(f"<p>{escape(p)}</p>" for p in issue.paragraphs[1:])
    return (f"<html><head><title>The Sample Letter</title></head><body><table width=600><tr><td><h1>The Sample Letter</h1><p>{issue.day:%A}, {_day(issue.day)}, {issue.day.year}</p><p><i>{NOTICE}</i></p>"
            f"<h2>Market comment</h2><p>{escape(issue.paragraphs[0])}</p><h2>Stocks and notes</h2>{body}" + (f"<h2>Watch list</h2><table border=1>{rows}</table>" if rows else "") + "</td></tr></table></body></html>")


def _text(issue: Draft) -> str:
    return f"THE SAMPLE LETTER\n{issue.day:%A}, {_day(issue.day)}, {issue.day.year}\n\n{NOTICE}\n\nMARKET COMMENT\n\n{issue.paragraphs[0]}\n\nSTOCKS AND NOTES\n\n" + "\n\n".join(issue.paragraphs[1:]) + "\n"


def _docx(issue: Draft) -> bytes:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    para = lambda t, style="": f'<w:p>{f"<w:pPr><w:pStyle w:val=\"{style}\"/></w:pPr>" if style else ""}<w:r><w:t xml:space="preserve">{escape(t)}</w:t></w:r></w:p>'   # noqa: E731
    body = para("The Sample Letter", "Title") + para(f"{issue.day:%A}, {_day(issue.day)}, {issue.day.year}") + para(NOTICE) + para("Market comment", "Heading1") + para(issue.paragraphs[0]) + para("Stocks and notes", "Heading1") + "".join(para(p) for p in issue.paragraphs[1:])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8"?><w:document {ns}><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


def _email(issue: Draft) -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "fixture@example.invalid", "reader@example.invalid", f"The Sample Letter {issue.day:%m/%d/%y}"
    m["Date"] = f"{issue.day:%a}, {issue.day.day} {issue.day:%b %Y} 18:00:00 -0500"
    m.set_content(_text(issue))
    m.add_alternative(_html(issue), subtype="html")
    return m.as_bytes()


def schedule(scale: int) -> list[date]:
    days, d = [], date(2001, 1, 7)
    while d <= date(2020, 12, 27):
        quiet = date(2003, 6, 1) <= d <= date(2003, 12, 31) or date(2012, 3, 1) <= d <= date(2014, 10, 1)      # two real gaps
        if not quiet:
            days.append(d)
        d += timedelta(days=14 if d.year in (2005, 2007, 2020) else 42 // scale)
    return days


def build(settings: Settings, *, scale: int = 1, seed: int = 7, only: int | None = None) -> int:
    if not settings.is_synthetic:
        raise ValueError("synthetic newsletters never go into the real archive")
    rng = random.Random(seed)
    for folder in (settings.archive_dir, settings.data_dir / "answers", settings.data_dir / "prices"):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
    issues = [Draft(d) for d in schedule(scale)][:only]
    truth: list[dict] = []
    anchors = _write_story(rng, issues, truth)
    _write_specials(issues, truth, anchors)
    _write_commentary(rng, issues)
    bars = {s: _bars(rng, a) for s, a in anchors.items()}
    for s, rows in bars.items():
        with (settings.data_dir / "prices" / f"{s}.csv").open("w", newline="") as fh:
            csv.writer(fh).writerows([("Date", "Open", "High", "Low", "Close", "Volume"), *rows])

    packed: list[tuple[str, bytes]] = []
    for n, issue in enumerate(issues):
        folder = settings.archive_dir / str(issue.day.year)
        folder.mkdir(exist_ok=True)
        stem = f"sample-letter-{issue.day.isoformat()}"
        shown = [b for b in bars.get(issue.chart[0], []) if b[0] <= issue.day.isoformat()] if issue.chart else []
        shown = shown if len(shown) >= 40 else []
        style = ["pdf", "html", "pdf", "txt", "scan", "eml", "pdf", "docx", "zip"][n % 9]
        if style in ("pdf", "scan"):
            doc = _pdf(issue, shown)
            (folder / f"{stem}.pdf").write_bytes(_scan(doc, rng) if style == "scan" else doc.tobytes())
        elif style == "zip":
            packed.append((f"{stem}.txt", _text(issue).encode()))
        else:
            data = {"html": lambda i=issue: _html(i).encode(), "txt": lambda i=issue: _text(i).encode(), "eml": lambda i=issue: _email(i), "docx": lambda i=issue: _docx(i)}[style]()
            (folder / f"{stem}.{style}").write_bytes(data)
        answers = settings.data_dir / "answers"
        (answers / f"{stem}.trades.json").write_text(dumps({"reports": issue.reports, "mentions": issue.mentions}))
        (answers / f"{stem}.market.json").write_text(dumps({"market_notes": issue.market, "sector_notes": issue.sector, "performance_claims": issue.claims}))
        (answers / f"{stem}.notes.json").write_text(dumps({"notes": issue.notes}))
    (settings.data_dir / "truth.json").write_text(dumps(truth))
    if packed:
        with zipfile.ZipFile(settings.archive_dir / "more-letters.zip", "w") as z:
            for name, data in packed:
                z.writestr(name, data)
    # The awkward cases every real archive has.
    first = next(iter(sorted((settings.archive_dir / str(issues[0].day.year)).iterdir())))
    shutil.copy(first, settings.archive_dir / "copy of a letter.pdf")                                     # an exact duplicate
    if len(issues) > 3:
        (settings.archive_dir / "resaved.txt").write_text(_text(issues[1]))                                # the same issue in another format
    (settings.archive_dir / "undated.txt").write_text(f"THE SAMPLE LETTER\n\n{NOTICE}\n\nA page that lost its date. Patience is still the main thing.\n")
    (settings.archive_dir / "2006-03-12 letter.txt").write_text(f"THE SAMPLE LETTER\nSunday, March 19, 2006\n\n{NOTICE}\n\nThe file name and the masthead of this letter disagree about the date.\n")
    (settings.archive_dir / "broken.pdf").write_bytes(b"%PDF-1.4\nthis file was cut off")
    (settings.archive_dir / "notes.xyz").write_bytes(b"\x00\x01 not a newsletter")
    return len(issues)


def write_study(conn, data_dir) -> dict:
    """An invented study for the test workspace, so that its pages can be walked through. It cites invented letters and says nothing about anybody."""
    import json

    from . import db, study
    letters = study.Letters(conn)
    trade = next(e for e in db.rows(conn, "SELECT * FROM episode WHERE entry_date IS NOT NULL AND exit_date IS NOT NULL AND outcome='win' ORDER BY entry_date") if {e["first_seen_on"], e["last_seen_on"]} <= set(letters.issue))
    first, last = (f"{trade[k]}:{next(iter(letters.rows(trade[k])))}" for k in ("first_seen_on", "last_seen_on"))
    say = lambda text, ref: {"kind": "finding", "text": f"{text} This text is invented for a test.", "cites": [ref]}       # noqa: E731
    years = sorted({label[:4] for label in letters.issue})
    (data_dir / "study" / "cases").mkdir(parents=True, exist_ok=True)
    (data_dir / "study" / "years").mkdir(parents=True, exist_ok=True)
    (data_dir / "study" / "cases" / "01.json").write_text(json.dumps({"title": "An invented case", "kind": "winner", "trade": f"{trade['symbol']}@{trade['first_seen_on']}", "decision": trade["first_seen_on"], "question": "Would you buy?", "by": "The test data",
                                                                      "before": [say("This is what he knew.", first)], "then": [say("This is what he did.", first)], "after": [say("This is how it ended.", last)], "lesson": [say("This is what one takes from it.", last)]}))
    for y in years:
        labels = [x for x in sorted(letters.issue) if x.startswith(y)]
        ref = f"{labels[0]}:{next(iter(letters.rows(labels[0])))}"
        half = [("01-01", "06-30", "bullish", "normal"), ("07-01", "12-31", "bearish", "mostly_cash")]
        (data_dir / "study" / "years" / f"{y}.json").write_text(json.dumps({"year": y, "headline": "An invented year", "by": "The test data", "blocks": [say("Something stands out.", ref)] * 4, "leaders": [], "changed": [],
                                                                            "phases": [{"from": f"{y}-{a}", "to": f"{y}-{b}", "market": m, "stand": c, "text": "A stretch of the year.", "cites": [ref]} for a, b, m, c in half]}))
    parts = "".join(f"## {p}\n\nThis part is invented for a test [{first}].\n\n" for p in study.PARTS)
    (data_dir / "study" / "study.md").write_text(f"## {study.SHORT}\n\n" + "".join(f"- A short invented answer [{first}].\n" for _ in study.PARTS[:5]) + f"\n{parts}")
    return study.load(conn, data_dir)
