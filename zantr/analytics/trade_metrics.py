"""Numbers for a single episode.

Every function returns a Metric. `value` is set only when the documents pin it down; otherwise `reason` says in plain
words what is missing. A range stays a range (`low`, `high`). Nothing here reads text: inputs are the checked, parsed
events from reconciliation, so each number can be traced back to the events listed in `detail`.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date

from .. import db
from ..market import nyse, prices
from ..pipeline import review
from ..pipeline.quantities import parse_percent
from ..util import dumps, loads

BREAKEVEN = 0.05                                    # a calculated return inside +/-0.05 % counts as breakeven
AGREE = 1.5                                         # percentage points between a calculated and a stated return


@dataclass
class Metric:
    name: str
    unit: str
    value: float | None = None
    low: float | None = None
    high: float | None = None
    inputs: str = "none"                            # disclosed | derived | reconstructed | mixed | none
    reason: str | None = None
    detail: dict = field(default_factory=dict)

    @property
    def known(self) -> bool:
        return self.value is not None


def _exact(e: dict) -> bool:
    return e["price_low"] is not None and e["price_low"] == e["price_high"]


def _approximate(e: dict) -> bool:
    """A price he gave, but not as the price he paid or got: 'around 45', or a stop level that was hit."""
    return bool(e["price_approx"]) or e["price_kind"] in ("trigger", "pivot", "limit", "stop", "target", "quote")


def change(direction: str, entry: float, exit_: float) -> float:
    """Percent result on the entry price. Long: (exit - entry) / entry. Short: (entry - exit) / entry."""
    move = (exit_ - entry) / entry * 100
    return move if direction == "long" else -move


# ───────────────────────────── stock splits ─────────────────────────────

def on_entry_basis(conn: sqlite3.Connection, ep: dict, events: list[dict]) -> tuple[list[dict], str | None, str | None]:
    """Prices printed before and after a split cannot be compared. With a recorded split, later prices and share
    counts are restated on the shares he first bought. Returns (events, note, reason nothing can be calculated)."""
    entry = next((e for e in events if e["type"] in ("entry", "reentry") and e["executed"] == "yes"), None)
    if entry is None or entry["date_precision"] not in ("day", "approximate") or ep["company_id"] is None:
        return events, None, None
    splits = db.rows(conn, "SELECT date, ratio, source FROM corporate_action WHERE company_id=? AND kind IN ('split','reverse_split') AND date>? AND date<=? ORDER BY date",
                     (ep["company_id"], entry["event_date"], ep["exit_date"] or ep["last_seen_on"] or entry["event_date"]))
    if not splits:
        return events, None, None
    out = []

    def clear(e: dict) -> bool:                     # an approximate day will do when no split is near it
        return e["date_precision"] == "day" or (e["date_precision"] == "approximate" and all(abs((date.fromisoformat(e["event_date"]) - date.fromisoformat(s["date"])).days) > 7 for s in splits))

    for e in events:
        when = e["event_date"] if e["event_date"] and clear(e) else None
        if when is None and e["price_low"] is not None and e["executed"] == "yes":
            return events, None, f"the stock split on {splits[0]['date']}, and it is not clear which side of it every price is on"
        factor = 1.0
        for s in splits:
            if when and when >= s["date"]:
                factor *= s["ratio"]
        out.append({**e, **({k: e[k] * factor for k in ("price_low", "price_high") if e[k] is not None}),
                    "quantity": e["quantity"] / factor if e["quantity"] and e["quantity_unit"] == "shares" else e["quantity"]} if factor != 1 else e)
    note = "; ".join(f"restated for the {s['ratio']:g}-for-1 split of {s['date']} ({s['source']})" for s in splits)
    return out, note, None


# ───────────────────────────── realised return ─────────────────────────────

def position_return(ep: dict, events: list[dict], reports: list[dict]) -> tuple[Metric, list[tuple[float, dict]]]:
    """Realised percent return of a closed position, plus the exit weights it used.

    Order of preference: share-weighted cash flows, then one entry with known fractions sold, then a return he states
    himself. Anything else is not calculated.
    """
    m = Metric("return_pct", "percent")
    if ep["state"] != "closed":
        m.reason = {"open_at_last_evidence": "still open when last mentioned", "partially_exited": "only part of the position is known to be sold"}.get(ep["state"], "no exit is documented")
        return m, []
    entries = [e for e in events if e["executed"] == "yes" and e["type"] in ("entry", "reentry", "add")]
    exits = [e for e in events if e["executed"] == "yes" and e["type"] in ("partial_exit", "exit", "stop_hit")]
    used = [e["id"] for e in entries + exits]
    direction = ep["direction"]
    stated = _stated_return(reports)
    weights: list[tuple[float, dict]] = []

    if direction == "unknown":
        m.reason = "it is not clear whether he was long or short"
    elif not entries or entries[0]["type"] == "add" or entries[0]["price_low"] is None:
        m.reason = "the entry price is not documented"
    elif not exits or exits[-1]["type"] == "partial_exit" or any(e["price_low"] is None for e in exits):
        m.reason = "the exit price is not documented" if len(exits) <= 1 else "not every sale has a documented price"
    elif any(e["conflict"] for e in entries + exits):
        m.reason = "issues disagree about the price"
    elif any(e["price_low"] <= 0 for e in entries + exits):
        m.reason = "a documented price is zero or negative"
    else:
        shares = all(e["quantity"] and e["quantity_unit"] == "shares" for e in entries + exits)
        exact = all(_exact(e) for e in entries + exits)
        bought, sold = (sum(e["quantity"] or 0 for e in side) for side in (entries, exits))
        if len(entries) == 1 and len(exits) == 1:
            weights = [(1.0, exits[0])]
        elif shares and abs(bought - sold) < 0.5:
            if exact:
                paid = sum(e["price_low"] * e["quantity"] for e in entries)
                got = sum(e["price_low"] * e["quantity"] for e in exits)
                m.value = (got - paid) / paid * 100 if direction == "long" else (paid - got) / paid * 100
                weights = [(e["quantity"] / sold, e) for e in exits]
                m.detail["basis"] = "cash flows: shares and prices are documented for every purchase and sale"
            else:
                m.reason = "a price is only given as a range, with several purchases or sales"
        elif shares:
            m.reason = f"the shares do not add up: {bought:,.0f} in, {sold:,.0f} out"
        elif len(entries) > 1:
            m.reason = "he added to the position, but the sizes are not documented"
        else:
            parts = [e for e in exits if e["type"] == "partial_exit"]
            if len(parts) == 1 and len(exits) == 2 and parts[0]["quantity_unit"] == "pct_of_position" and 0 < (parts[0]["quantity"] or 0) < 100:
                share = parts[0]["quantity"] / 100
                weights = [(share, parts[0]), (1 - share, exits[-1])]
            else:
                m.reason = "he sold in parts, but how much each time is not documented"
        if weights and m.value is None:
            e = entries[0]
            if exact:
                m.value = sum(w * change(direction, e["price_low"], x["price_low"]) for w, x in weights)
                m.detail["basis"] = "one entry, one exit" if len(weights) == 1 else "one entry, two exits weighted by the stated fraction sold"
            else:
                ends = [sum(w * change(direction, e[a], x[b]) for w, x in weights) for a in ("price_low", "price_high") for b in ("price_low", "price_high")]
                m.low, m.high = min(ends), max(ends)
                m.reason = "a price is only given as a range"
        if m.value is not None or m.low is not None:
            m.inputs = "derived"
            m.detail["events"] = used
            if any(_approximate(e) for e in entries + exits):
                m.detail["approximate"] = True
    if m.value is None and m.low is None and stated is not None:
        m.value, m.inputs, m.reason = stated["pct"], "disclosed", None
        m.detail = {"basis": "the return he states", "report": stated["report"], "text": stated["text"]}
        weights = []
    elif m.value is not None and stated is not None:
        m.detail["stated"] = stated
        if abs(stated["pct"] - m.value) > AGREE:
            m.detail["disagrees"] = True
    return m, weights


def _stated_return(reports: list[dict]) -> dict | None:
    """A return he gives for the closed position. Two different figures cancel each other out."""
    found = [{"pct": r["return_pct"], "text": r["return_text"], "report": r["record_id"]} for r in reports if r["return_pct"] is not None and r["reported_state"] == "closed"]
    if not found or max(f["pct"] for f in found) - min(f["pct"] for f in found) > AGREE:
        return None
    return found[-1]


# ───────────────────────────── risk and R ─────────────────────────────

def initial_risk(ep: dict, events: list[dict]) -> Metric:
    """Distance from the first entry to the first stop, in percent of the entry. Later stops never change it."""
    m = Metric("initial_risk_pct", "percent")
    entry = next((e for e in events if e["executed"] == "yes" and e["type"] in ("entry", "reentry")), None)
    stop = next((e for e in events if e["type"] == "initial_stop"), None)
    if stop is None:
        m.reason = "no initial stop is documented"
        return m
    if stop["conflict"]:
        m.reason = "issues disagree about the initial stop"
        return m
    if stop["price_low"] is None:
        low, high = parse_percent(stop["price_text"])
        if low and low == high and 0 < abs(low) < 100:
            m.value, m.inputs = abs(low), "disclosed"
            m.detail = {"basis": "he states the stop as a percentage", "events": [stop["id"]]}
        else:
            m.reason = "the initial stop has no usable price"
        return m
    if entry is None or entry["price_low"] is None:
        m.reason = "the entry price is not documented"
    elif not (_exact(entry) and _exact(stop)):
        m.reason = "the entry or the stop is only given as a range"
    elif entry["conflict"]:
        m.reason = "issues disagree about the entry price"
    elif ep["direction"] == "unknown":
        m.reason = "it is not clear whether he was long or short"
    else:
        e, s = entry["price_low"], stop["price_low"]
        distance = e - s if ep["direction"] == "long" else s - e
        if distance <= 0:
            m.reason = "the stop is on the wrong side of the entry"
            m.detail["invalid"] = True
        else:
            m.value, m.inputs = distance / e * 100, "derived"
            m.detail = {"per_share": distance, "entry": e, "stop": s, "events": [entry["id"], stop["id"]]}
            if _approximate(entry) or stop["price_approx"]:
                m.detail["approximate"] = True
    return m


def _average(m: Metric, side: list[dict], word: str, shares_of: list[tuple[float, dict]], sizes: str) -> Metric:
    """The price per share over one side of a trade. Several prices are only averaged when their sizes are documented."""
    if any(e["price_low"] is None for e in side):
        m.reason = f"the {word} price is not documented" if len(side) == 1 else f"not every {word} has a documented price"
    elif any(e["conflict"] for e in side):
        m.reason = "issues disagree about the price"
    else:
        counted = all(e["quantity"] and e["quantity_unit"] == "shares" for e in side)
        total = sum(e["quantity"] or 0 for e in side)
        parts = [(1.0, side[0])] if len(side) == 1 else [(e["quantity"] / total, e) for e in side] if counted else shares_of
        if not parts:
            m.reason = sizes
            return m
        low, high = (sum(w * e[k] for w, e in parts) for k in ("price_low", "price_high"))
        if low == high:
            m.value = low
        else:
            m.low, m.high, m.reason = low, high, "a price is only given as a range"
        m.inputs = "disclosed" if len(side) == 1 else "derived"
        m.detail = {"events": [e["id"] for e in side], **({} if len(side) == 1 else {"basis": f"weighted by the documented size of each {word}"})}
        if any(_approximate(e) for e in side):
            m.detail["approximate"] = True
    return m


def prices_per_share(ep: dict, events: list[dict], weights: list[tuple[float, dict]], risk: Metric) -> list[Metric]:
    """What he paid, what he got and what he risked, per share."""
    paid, got, risked = Metric("avg_entry", "price"), Metric("avg_exit", "price"), Metric("risk_per_share", "price")
    entries = [e for e in events if e["executed"] == "yes" and e["type"] in ("entry", "reentry", "add")]
    exits = [e for e in events if e["executed"] == "yes" and e["type"] in ("partial_exit", "exit", "stop_hit")]
    if not entries or entries[0]["type"] == "add":
        paid.reason = "the first purchase is not documented"
    else:
        _average(paid, entries, "purchase", [], "he added to the position, but the sizes are not documented")
    if ep["state"] != "closed":
        got.reason = {"open_at_last_evidence": "still open when last mentioned", "partially_exited": "only part of the position is known to be sold"}.get(ep["state"], "no exit is documented")
    elif not exits or exits[-1]["type"] == "partial_exit":
        got.reason = "the final sale is not documented"
    else:
        _average(got, exits, "sale", weights if len(weights) == len(exits) else [], "he sold in parts, but how much each time is not documented")
    if "per_share" in risk.detail:
        risked.value, risked.inputs, risked.detail = risk.detail["per_share"], "derived", {"events": risk.detail["events"], "basis": "first purchase price against the first stop"}
    else:
        risked.reason = "he gives the stop in percent, not as a price" if risk.known else risk.reason
    return [paid, got, risked]


def r_multiple(ret: Metric, risk: Metric, ep: dict, events: list[dict], weights: list[tuple[float, dict]]) -> Metric:
    """Realised result divided by the original risk. Both are percentages of the entry price, so the units cancel."""
    m = Metric("r_multiple", "R")
    if not ret.known:
        m.reason = ret.reason if ret.low is None else "a price is only given as a range"
    elif not risk.known:
        m.reason = risk.reason
    elif weights and len([e for e in events if e["executed"] == "yes" and e["type"] in ("entry", "reentry", "add")]) > 1:
        # Scaled position: money made against the risk taken on the first purchase.
        first = next(e for e in events if e["executed"] == "yes" and e["type"] in ("entry", "reentry"))
        per_share = risk.detail.get("per_share")
        bought = sum(e["price_low"] * e["quantity"] for e in events if e["executed"] == "yes" and e["type"] in ("entry", "reentry", "add"))
        if per_share:
            m.value = ret.value / 100 * bought / (first["quantity"] * per_share)
            m.detail["basis"] = "profit divided by the risk on the first purchase; later purchases are not added to the risk"
    else:
        m.value = ret.value / risk.value
        m.detail["basis"] = "return divided by entry-to-stop distance, both in percent of the entry"
    if m.known:
        m.inputs = "derived" if ret.inputs == risk.inputs == "derived" else "disclosed" if ret.inputs == risk.inputs == "disclosed" else "mixed"
        m.detail["approximate"] = bool(ret.detail.get("approximate") or risk.detail.get("approximate"))
    return m


def planned_reward_to_risk(ep: dict, events: list[dict], risk: Metric) -> Metric:
    """What he was aiming for, from a target stated in advance. Not a result."""
    m = Metric("planned_rr", "ratio")
    entry = next((e for e in events if e["type"] in ("entry", "reentry") and e["executed"] == "yes"), None)
    targets = [e for e in events if e["type"] == "target" and e["price_low"] is not None]
    if not targets:
        m.reason = "no target is documented"
    elif not risk.known or "per_share" not in risk.detail:
        m.reason = risk.reason or "the stop has no price"
    else:
        left = next((e["event_date"] for e in events if e["type"] in ("exit", "stop_hit") and e["executed"] == "yes" and e["event_date"]), None)
        first = targets[0]
        if left and first["first_published_on"] and first["first_published_on"] > left:
            m.reason = "the target was only published after the exit"
        elif not _exact(first):
            m.reason = "the target is only given as a range"
        else:
            reward = first["price_low"] - entry["price_low"] if ep["direction"] == "long" else entry["price_low"] - first["price_low"]
            if reward <= 0:
                m.reason = "the target is on the wrong side of the entry"
            else:
                m.value, m.inputs = reward / risk.detail["per_share"], "derived"
                m.detail = {"target": first["price_low"], "events": [first["id"], *risk.detail["events"]]}
    return m


# ───────────────────────────── money, time ─────────────────────────────

def money(ep: dict, events: list[dict], reports: list[dict]) -> list[Metric]:
    gross, net, worst = Metric("pnl_gross_usd", "usd"), Metric("pnl_net_usd", "usd"), Metric("planned_loss_usd", "usd")
    entries = [e for e in events if e["executed"] == "yes" and e["type"] in ("entry", "reentry", "add")]
    exits = [e for e in events if e["executed"] == "yes" and e["type"] in ("partial_exit", "exit", "stop_hit")]
    counted = entries and exits and all(_exact(e) and e["quantity_unit"] == "shares" and e["quantity"] and not e["conflict"] for e in entries + exits)
    # "$265 in gains" on one stock is the gain per share. Only a sum he calls a total, or one too large for a share, is money.
    amounts = {(r["profit_usd"], r["profit_text"]) for r in reports if r["profit_usd"] is not None and r["reported_state"] == "closed"}
    stated = {v for v, words in amounts if abs(v) >= 2000 or re.search(r"\btotal\b|\bin all\b", words or "", re.I)}
    # One sale without a number of shares closes the whole position, so as many were sold as he had bought.
    whole = len(exits) == 1 and exits[0]["type"] != "partial_exit" and exits[0]["quantity"] is None and entries and all(_exact(e) and not e["conflict"] for e in entries + exits) and all(e["quantity_unit"] == "shares" and e["quantity"] for e in entries)
    if ep["state"] != "closed":
        gross.reason = "the position is not known to be closed"
    elif whole and ep["direction"] != "unknown":
        paid, got = sum(e["price_low"] * e["quantity"] for e in entries), exits[0]["price_low"] * sum(e["quantity"] for e in entries)
        gross.value, gross.inputs = (got - paid if ep["direction"] == "long" else paid - got), "derived"
        gross.detail = {"events": [e["id"] for e in entries + exits], "basis": "the shares he bought, all sold at once"}
        if any(_approximate(e) for e in entries + exits):
            gross.detail["approximate"] = True
    elif counted and ep["direction"] != "unknown" and abs(sum(e["quantity"] for e in entries) - sum(e["quantity"] for e in exits)) < 0.5:
        paid, got = (sum(e["price_low"] * e["quantity"] for e in side) for side in (entries, exits))
        gross.value, gross.inputs = (got - paid if ep["direction"] == "long" else paid - got), "derived"
        gross.detail = {"events": [e["id"] for e in entries + exits]}
        if any(_approximate(e) for e in entries + exits):
            gross.detail["approximate"] = True
    elif len(stated) == 1:
        gross.value, gross.inputs = stated.pop(), "disclosed"
        gross.detail = {"basis": "the amount he states; whether fees are included is not known"}
    elif amounts and not stated:
        gross.reason = f"he states the result per share ({sorted(w for _, w in amounts if w)[-1]}), not as a sum of money"
    else:
        gross.reason = "share counts or prices are missing"
    fees = {r["fees_usd"] for r in reports if r["fees_usd"] is not None}
    if gross.known and gross.inputs == "derived" and len(fees) == 1:
        net.value, net.inputs = gross.value - fees.pop(), "mixed"
    else:
        net.reason = "fees are not documented" if gross.known else gross.reason
    risk = initial_risk(ep, events)
    first = entries[0] if entries else None
    if risk.known and "per_share" in risk.detail and first and first["quantity_unit"] == "shares" and first["quantity"]:
        worst.value, worst.inputs = risk.detail["per_share"] * first["quantity"], "derived"
        worst.detail = {"basis": "shares first bought times entry-to-stop distance; gaps and slippage can make a real loss larger", "events": risk.detail["events"]}
    else:
        worst.reason = risk.reason or "the first purchase has no share count"
    return [gross, net, worst]


def holding(ep: dict) -> list[Metric]:
    days, sessions = Metric("holding_days", "calendar days"), Metric("holding_sessions", "trading days")
    if ep["state"] != "closed":
        reason = "the position is not known to be closed"
    elif ep["entry_precision"] not in ("day", "approximate") or ep["exit_precision"] not in ("day", "approximate"):
        reason = "the entry or exit date is missing or too vague"
    else:
        a, b = date.fromisoformat(ep["entry_date"]), date.fromisoformat(ep["exit_date"])
        about = "approximate" in (ep["entry_precision"], ep["exit_precision"])
        if b < a:
            reason = "the exit date is before the entry date"
        elif about and (b - a).days < 4:
            reason = "both days are only known from the letters that report them, and they are too close together to count"
        else:
            if about:                               # a few days more or less: one of the two is the date of the letter that tells it
                days.detail["approximate"] = sessions.detail["approximate"] = True
            days.value, sessions.value = float((b - a).days), float(nyse.sessions_between(a, b))
            days.inputs = sessions.inputs = "derived"
            return [days, sessions]
    days.reason = sessions.reason = reason
    return [days, sessions]


# ───────────────────────────── price history ─────────────────────────────

def excursions(conn: sqlite3.Connection, ep: dict, events: list[dict], risk: Metric) -> list[Metric]:
    """Best and worst price while he held it, from imported daily bars. Bars cannot show the order within a day."""
    out = {n: Metric(n, u) for n, u in (("mfe_pct", "percent"), ("mae_pct", "percent"), ("mfe_r", "R"), ("mae_r", "R"), ("after_exit_pct", "percent"))}

    def fail(reason: str) -> list[Metric]:
        for m in out.values():
            m.reason = reason
        return list(out.values())

    entry = next((e for e in events if e["type"] in ("entry", "reentry") and e["executed"] == "yes"), None)
    if ep["entry_precision"] != "day" or entry is None or entry["price_low"] is None or not _exact(entry):
        return fail("the entry date or price is not exact enough")
    if ep["state"] != "closed" or ep["exit_precision"] != "day":
        return fail("the exit date is not documented to the day")
    if ep["direction"] == "unknown":
        return fail("it is not clear whether he was long or short")
    window = prices.window(conn, ep["company_id"], ep["symbol"], ep["entry_date"], ep["exit_date"], before=0, after=60)
    if window is None:
        return fail("no price history has been imported for this stock and period")
    if window.series["adjustment"] == "unadjusted" and db.scalar(conn, "SELECT 1 FROM corporate_action WHERE (company_id=? OR symbol=?) AND kind IN ('split','reverse_split') AND date>? AND date<=?",
                                                                 (ep["company_id"], window.series["symbol"], ep["entry_date"], window.bars[-1]["date"])):
        return fail("the stock split in this period and the imported prices are not adjusted for it")
    check = prices.fits(conn, window, entry["price_low"], ep["entry_date"])
    if not check.ok:
        return fail(f"the imported prices do not match his entry: {check.reason}")
    e = entry["price_low"] / check.factor
    held = [b for b in window.bars if ep["entry_date"] < b["date"] <= ep["exit_date"]]
    sign = 1 if ep["direction"] == "long" else -1
    if held:
        high, low = max(b["high"] for b in held), min(b["low"] for b in held)
        best, worst = (high, low) if sign == 1 else (low, high)
        out["mfe_pct"].value, out["mae_pct"].value = max(0.0, sign * (best - e) / e * 100), min(0.0, sign * (worst - e) / e * 100)
        if risk.known:
            out["mfe_r"].value, out["mae_r"].value = out["mfe_pct"].value / risk.value, out["mae_pct"].value / risk.value
        else:
            out["mfe_r"].reason = out["mae_r"].reason = risk.reason
    else:
        for n in ("mfe_pct", "mae_pct", "mfe_r", "mae_r"):
            out[n].reason = "bought and sold within one bar; daily prices cannot show what happened in between"
    later = [b for b in window.bars if b["date"] > ep["exit_date"]]
    leaving = [x for x in events if x["type"] in ("exit", "stop_hit") and x["executed"] == "yes" and _exact(x)]
    if later and leaving:
        x = leaving[-1]["price_low"] / check.factor
        out["after_exit_pct"].value = sign * (later[-1]["close"] - x) / x * 100
        out["after_exit_pct"].detail = {"sessions": len(later), "to": later[-1]["date"]}
    else:
        out["after_exit_pct"].reason = "no price history after the exit"
    for m in out.values():
        if m.known:
            m.inputs = "reconstructed"
            m.detail.update(series=window.series["id"], source=window.series["source"], adjustment=window.series["adjustment"],
                            note="daily bars from the day after entry to the exit day; order within a day is unknown")
    return list(out.values())


def behaviour(conn: sqlite3.Connection, ep: dict, events: list[dict], mfe: Metric) -> list[Metric]:
    done = Counter(e["type"] for e in events if e["executed"] == "yes")
    out = [Metric("adds_known", "count", float(done["add"]), inputs="disclosed"), Metric("partials_known", "count", float(done["partial_exit"]), inputs="disclosed"),
           Metric("stop_executed", "yes/no", inputs="none", reason="he does not say whether a stop was hit"), Metric("target_reached", "yes/no", reason="no target is documented")]
    if done["stop_hit"]:
        out[2] = Metric("stop_executed", "yes/no", 1.0, inputs="disclosed")
    elif done["exit"]:
        out[2] = Metric("stop_executed", "yes/no", 0.0, inputs="disclosed", detail={"basis": "he reports selling, not being stopped out"})
    targets = [e for e in events if e["type"] == "target" and e["price_low"] is not None]
    if any(e["type"] == "target_hit" for e in events):
        out[3] = Metric("target_reached", "yes/no", 1.0, inputs="disclosed")
    elif targets:
        entry = next((e for e in events if e["type"] in ("entry", "reentry") and e["executed"] == "yes" and _exact(e)), None)
        if mfe.known and entry and ep["direction"] != "unknown":
            needed = change(ep["direction"], entry["price_low"], targets[0]["price_low"])
            out[3] = Metric("target_reached", "yes/no", float(mfe.value >= needed), inputs="reconstructed", detail={"basis": "from imported daily prices"})
        else:
            out[3].reason = "he does not say, and there is no price history to check"
    return out


# ───────────────────────────── outcome and quality ─────────────────────────────

def outcome(ep: dict, ret: Metric, reports: list[dict]) -> tuple[str, str, str | None]:
    """(outcome, basis, conflict message). A win or loss needs a closed position and evidence for the direction."""
    if ep["state"] != "closed":
        return "unknown", "none", None
    said = {r["reported_outcome"] for r in reports if r["reported_outcome"] != "unknown" and r["reported_state"] in ("closed", "unknown")}
    calculated = None
    if ret.known and ret.detail.get("approximate") and abs(ret.value) < 2:
        pass                                        # "around 45" cannot tell a small win from a small loss
    elif ret.known:
        calculated = "breakeven" if abs(ret.value) < BREAKEVEN else "win" if ret.value > 0 else "loss"
        basis = "reported" if ret.inputs == "disclosed" else "calculated"
    elif ret.low is not None and (ret.low > BREAKEVEN or ret.high < -BREAKEVEN):
        calculated, basis = ("win" if ret.low > 0 else "loss"), "calculated_range"
    if len(said) > 1:
        return "unknown", "conflict", f"issues call this trade both {' and '.join(sorted(said))}"
    word = next(iter(said), None)
    if calculated and word and calculated != word and not (("breakeven" in (calculated, word)) and ret.known and abs(ret.value) < 1.0):
        return "unknown", "conflict", f"the documented prices give a {calculated}, but he calls it a {word}"
    if word == "breakeven":
        return "breakeven", "reported", None
    if calculated:
        return calculated, basis, None
    return (word, "reported", None) if word else ("unknown", "none", None)


def describe_gaps(ep: dict, events: list[dict], metrics: dict[str, Metric]) -> tuple[str, list[str]]:
    done = [e for e in events if e["executed"] == "yes"]
    entry = next((e for e in done if e["type"] in ("entry", "reentry")), None)
    gaps = []
    if entry is None:
        gaps.append("The entry is not documented.")
    else:
        if entry["price_low"] is None:
            gaps.append("The entry price is not documented.")
        elif not _exact(entry):
            gaps.append("The entry price is only given as a range.")
        if ep["entry_precision"] != "day":
            gaps.append("The entry date is missing or approximate.")
    if not any(e["type"] == "initial_stop" for e in events):
        gaps.append("No initial stop is documented.")
    if ep["state"] == "closed" and not any(e["type"] in ("exit", "stop_hit") and e["price_low"] is not None for e in done):
        gaps.append("The exit price is not documented.")
    if ep["state"] == "open_at_last_evidence":
        gaps.append("No exit was ever reported. The outcome is unknown.")
    if any(e["type"] == "add" and not e["quantity"] for e in done):
        gaps.append("He added shares, but not how many.")
    if any(e["conflict"] for e in events):
        gaps.append("Issues disagree about at least one detail.")
    if metrics["initial_risk_pct"].detail.get("invalid"):
        gaps.append("The documented stop is on the wrong side of the entry.")
    full = metrics["return_pct"].known and metrics["r_multiple"].known and metrics["holding_days"].known and not metrics["return_pct"].detail.get("approximate")
    usable = metrics["return_pct"].known or metrics["return_pct"].low is not None or ep["outcome"] != "unknown"
    return "full" if full else "usable" if usable else "thin", gaps


def implausible(ep: dict, ret: Metric, events: list[dict]) -> str | None:
    """He cuts losses within a few per cent. A loss of 40 % and more worked out from two prices usually means that the stock was split in
    between, or that a price was misprinted. Such a pair is shown and asked about, not counted."""
    if not ret.known or ret.inputs == "disclosed" or ep["direction"] == "short" or ret.value > -30:
        return None
    entry = next((e["price_low"] for e in events if e["type"] in ("entry", "reentry") and e["price_low"]), None)
    stop = next((e["price_low"] for e in events if e["type"] in ("initial_stop", "stop_move") and e["price_low"]), None)
    planned = (entry - stop) / entry * 100 if entry and stop and stop < entry else None
    if ret.value <= -40 or (planned is not None and planned < 18 and -ret.value > 2 * planned):
        return f"The two prices do not fit together ({ret.value:.0f} %). A stock split may lie between them, or one is misprinted"
    return None


def compute(conn: sqlite3.Connection, ep: dict, events: list[dict], reports: list[dict]) -> tuple[dict[str, Metric], str | None]:
    printed = {e["id"]: e["price_low"] for e in events}
    events, split_note, blocked = on_entry_basis(conn, ep, events)
    if blocked:
        events = [{**e, "price_low": None, "price_high": None} if e["executed"] == "yes" and e["date_precision"] != "day" else e for e in events]
    ret, weights = position_return(ep, events, reports)
    if blocked and not ret.known:
        ret.reason = blocked
    if split_note and ret.inputs == "derived":
        ret.inputs = "mixed"
        ret.detail["split"] = split_note
    risk = initial_risk(ep, events)
    judged = outcome(ep, ret, reports)
    doubt = None if judged[2] else implausible(ep, ret, events)           # when his own words contradict the prices, that is the question to ask
    if doubt:
        ret = Metric(ret.name, ret.unit, reason=doubt, detail={"doubt": doubt})
    per_share = prices_per_share(ep, events, weights, risk)
    restated = {e["id"] for e in events if split_note and e["price_low"] != printed[e["id"]]}
    for m in per_share[:2]:
        if restated & set(m.detail.get("events", ())):
            m.inputs, m.detail["split"] = "mixed", split_note
    found = [ret, risk, r_multiple(ret, risk, ep, events, weights), planned_reward_to_risk(ep, events, risk), *per_share, *money(ep, events, reports), *holding(ep)]
    path = excursions(conn, ep, events, risk)
    found += path + behaviour(conn, ep, events, path[0])
    ep["outcome"], ep["outcome_basis"], problem = outcome(ep, ret, reports) if doubt else judged
    return {m.name: m for m in found}, problem


def run(conn: sqlite3.Connection) -> dict:
    events, reports = defaultdict(list), defaultdict(list)
    for e in db.rows(conn, "SELECT * FROM episode_event ORDER BY episode_id, seq"):
        events[e["episode_id"]].append(e)
    for r in db.rows(conn, "SELECT er.episode_id, t.*, r.published_on FROM episode_report er JOIN trade_report t ON t.record_id=er.report_id JOIN record r ON r.id=t.record_id ORDER BY COALESCE(r.published_on,'9999')"):
        reports[r["episode_id"]].append(r)
    counts: Counter = Counter()
    keep: set[str] = set()
    with db.transaction(conn):
        for ep in db.rows(conn, "SELECT * FROM episode"):
            metrics, problem = compute(conn, ep, events[ep["id"]], reports[ep["id"]])
            quality, gaps = describe_gaps(ep, events[ep["id"]], metrics)
            if problem:
                gaps.append(problem[0].upper() + problem[1:] + ".")
                keep.add(review.raise_item(conn, "conflict", "high", "episode", ep["id"], f"{ep['symbol']}: {problem}", key="outcome"))
            if metrics["return_pct"].detail.get("doubt"):
                gaps.append(metrics["return_pct"].detail["doubt"] + ".")
                keep.add(review.raise_item(conn, "conflict", "medium", "episode", ep["id"], f"{ep['symbol']}: {metrics['return_pct'].detail['doubt'][0].lower() + metrics['return_pct'].detail['doubt'][1:]}. Was there a split?", key="doubt"))
            if metrics["return_pct"].detail.get("disagrees"):
                said = metrics["return_pct"].detail["stated"]["text"]
                gaps.append(f"The return calculated from his prices differs from the one he states ({said}).")
                keep.add(review.raise_item(conn, "conflict", "medium", "episode", ep["id"], f"{ep['symbol']}: his prices give {metrics['return_pct'].value:.1f} %, but he states {said}", key="return"))
            conn.execute("UPDATE episode SET outcome=?, outcome_basis=?, quality=?, issues=? WHERE id=?", (ep["outcome"], ep["outcome_basis"], quality, dumps(gaps), ep["id"]))
            conn.execute("DELETE FROM episode_metric WHERE episode_id=?", (ep["id"],))
            conn.executemany("INSERT INTO episode_metric(episode_id, metric, value, low, high, unit, inputs, reason, detail) VALUES (?,?,?,?,?,?,?,?,?)",
                             [(ep["id"], m.name, m.value, m.low, m.high, m.unit, m.inputs, m.reason, dumps(m.detail)) for m in metrics.values()])
            counts[f"outcome_{ep['outcome']}"] += 1
            counts["with_return"] += metrics["return_pct"].known
            counts["with_r"] += metrics["r_multiple"].known
        _market_context(conn)
        stale = [r["id"] for r in conn.execute("SELECT r.id FROM review_item r WHERE r.kind='conflict' AND r.subject_type='episode' AND r.status='open' AND NOT EXISTS (SELECT 1 FROM episode e WHERE e.id=r.subject_id)")]
        conn.executemany("UPDATE review_item SET status='resolved', resolution='the trade was rebuilt' WHERE id=?", [(i,) for i in stale])
    return dict(counts)


CONTEXT_DAYS = 30


def decided_on(conn: sqlite3.Connection, ep: dict) -> str | None:
    """The last day that is certainly not later than the result: the purchase day, else the issue that first reports the
    purchase, if the sale was still to come."""
    if ep["entry_date"] and ep["entry_precision"] == "day":
        return ep["entry_date"]
    told = db.one(conn, "SELECT MIN(CASE WHEN type IN ('entry','reentry') THEN first_published_on END) bought, MIN(CASE WHEN type IN ('exit','stop_hit','partial_exit') THEN COALESCE(event_date, first_published_on) END) sold "
                        "FROM episode_event WHERE episode_id=? AND executed='yes'", (ep["id"],))
    return told["bought"] if told and told["bought"] and (not told["sold"] or told["bought"] < told["sold"]) else None


def _market_context(conn: sqlite3.Connection) -> None:
    """Label each trade with the market he described at the time: his latest contemporary reading from the 30 days up to
    the entry. Nothing written later is used, so the label holds no hindsight. A purchase that is never reported, or only
    together with the sale, gets no label."""
    conn.execute("DELETE FROM episode_term WHERE basis='market_context'")
    notes = db.rows(conn, "SELECT r.id, r.published_on, rt.term_id FROM record r JOIN market_note m ON m.record_id=r.id JOIN record_term rt ON rt.record_id=r.id JOIN term t ON t.id=rt.term_id "
                          "WHERE r.status='active' AND m.tense='contemporaneous' AND t.kind='regime' AND r.published_on IS NOT NULL ORDER BY r.published_on")
    for ep in db.rows(conn, "SELECT id, entry_date, entry_precision FROM episode"):
        when = decided_on(conn, ep)
        if not when:
            continue
        before = [n for n in notes if n["published_on"] <= when and (date.fromisoformat(when) - date.fromisoformat(n["published_on"])).days <= CONTEXT_DAYS]
        if before:
            latest = before[-1]["published_on"]
            for n in before:
                if n["published_on"] == latest:
                    conn.execute("INSERT OR IGNORE INTO episode_term(episode_id, term_id, basis, source_record_id) VALUES (?,?,'market_context',?)", (ep["id"], n["term_id"], n["id"]))


def load(conn: sqlite3.Connection, episode_id: str) -> dict[str, dict]:
    return {m["metric"]: {**m, "detail": loads(m["detail"], {})} for m in db.rows(conn, "SELECT * FROM episode_metric WHERE episode_id=?", (episode_id,))}
