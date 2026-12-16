"""Stage 8: checks over the finished database. Problems are flagged for a person; nothing is corrected silently."""

from __future__ import annotations

import sqlite3
from datetime import date

from .. import db
from ..analytics import performance
from ..config import Settings
from ..market import nyse
from . import review
from .corrections import report_orphans


def run(conn: sqlite3.Connection, settings: Settings) -> dict:
    found = {"citations_broken": _citations(conn), "anomalies": _events(conn), "corrections_without_record": report_orphans(conn)}
    problems = _totals(conn)
    if problems:
        raise AssertionError("The numbers do not reconcile: " + "; ".join(problems))
    broken = conn.execute("PRAGMA foreign_key_check").fetchall()
    if broken:
        raise AssertionError(f"{len(broken)} links point at rows that do not exist")
    found["open_review_items"] = db.scalar(conn, "SELECT COUNT(*) FROM review_item WHERE status='open'")
    return found


def _citations(conn: sqlite3.Connection) -> int:
    """Every stored quote must still be exactly what the page says, and every shown record must have one."""
    bad = {r["record_id"] for r in conn.execute("SELECT c.record_id FROM citation c JOIN passage p ON p.id=c.passage_id WHERE substr(p.text, c.char_start+1, c.char_end-c.char_start) != c.quote")}
    bad |= {r["id"] for r in conn.execute("SELECT r.id FROM record r WHERE r.status='active' AND NOT EXISTS (SELECT 1 FROM citation c WHERE c.record_id=r.id)")}
    for rid in bad:
        conn.execute("UPDATE record SET status='held', held_reason='its quote does not match the page' WHERE id=? AND status='active'", (rid,))
        review.raise_item(conn, "quote", "high", "record", rid, "A stored quote does not match its page. The record is held back.", key="slice")
    review.clear_replaced(conn)
    return len(bad)


def _events(conn: sqlite3.Connection) -> int:
    keep: set[str] = set()

    def flag(episode: dict, event_id: str, message: str, severity: str = "medium") -> None:
        keep.add(review.raise_item(conn, "anomaly", severity, "episode", episode["id"], f"{episode['symbol']}: {message}", {"event": event_id}, key=f"{event_id}:{message[:40]}"))

    for ep in db.rows(conn, "SELECT * FROM episode"):
        events = db.rows(conn, "SELECT * FROM episode_event WHERE episode_id=? ORDER BY seq", (ep["id"],))
        entry = next((e for e in events if e["type"] in ("entry", "reentry") and e["executed"] == "yes"), None)
        for e in events:
            name = e["type"].replace("_", " ")
            if e["price_low"] is not None and e["price_low"] <= 0:
                flag(ep, e["id"], f"the {name} price is {e['price_text']}", "high")
            if e["date_precision"] == "day" and e["event_date"]:
                day = date.fromisoformat(e["event_date"])
                if e["first_published_on"] and e["event_date"] > e["first_published_on"] and e["executed"] == "yes":          # what he announces lies ahead
                    flag(ep, e["id"], f"the {name} is dated {e['event_date']}, after the issue that reports it ({e['first_published_on']})", "high")
                elif e["executed"] == "yes" and e["type"] in ("entry", "add", "partial_exit", "exit", "stop_hit", "reentry") and not nyse.is_open(day):
                    flag(ep, e["id"], f"the {name} is dated {day:%A} {e['event_date']}, when the US market was closed")
            if e["executed"] == "yes" and entry and e is not entry and e["type"] in ("add", "partial_exit", "exit", "stop_hit") and e["date_precision"] == entry["date_precision"] == "day" and e["event_date"] < entry["event_date"]:
                flag(ep, e["id"], f"the {name} comes before the entry", "high")
            if e["quantity_unit"] == "pct_of_position" and (e["quantity"] or 0) > 100:
                flag(ep, e["id"], f"the {name} size is more than the whole position ({e['quantity_text']})")
        if db.scalar(conn, "SELECT json_extract(detail, '$.invalid') FROM episode_metric WHERE episode_id=? AND metric='initial_risk_pct'", (ep["id"],)):
            flag(ep, "risk", "the initial stop is on the wrong side of the entry price")
        ret = db.scalar(conn, "SELECT value FROM episode_metric WHERE episode_id=? AND metric='return_pct' AND inputs!='disclosed'", (ep["id"],))
        if ret is not None and (ret < -70 or ret > 1000):
            flag(ep, "return", f"the calculated return is {ret:+.0f} %. A stock split or a misread price could explain it.")
    review.clear(conn, "anomaly", "episode", keep=keep)
    return len(keep)


def _totals(conn: sqlite3.Connection) -> list[str]:
    """Every way of counting the trades has to give the same total."""
    trades = performance.load(conn)
    out, c = [], performance.counts(conn, trades)
    if c["episodes"] != db.scalar(conn, "SELECT COUNT(*) FROM episode"):
        out.append("the trade list and the database differ")
    if c["wins"] + c["losses"] + c["breakevens"] + c["outcome_unknown"] != c["episodes"]:
        out.append("outcomes do not add up to the number of trades")
    if c["closed"] + c["open"] + c["partially_exited"] + c["state_unknown"] != c["episodes"]:
        out.append("states do not add up to the number of trades")
    for by in performance.GROUPS:
        g = performance.breakdown(trades, by)
        if len({i for r in g["rows"] for i in r["ids"]}) != len(trades):
            out.append(f"the groups by {by} miss a trade")
        if not g["overlapping"] and sum(r["trades"] for r in g["rows"]) != len(trades):
            out.append(f"the groups by {by} count a trade twice")
    for s in performance.stats(trades).values():
        if s["value"] is None and s["n"] and not s["note"]:
            out.append(f"{s['label']} has trades but no value and no explanation")
    return out
