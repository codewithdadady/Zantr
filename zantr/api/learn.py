"""Study material. The answer, and every price after the cutoff, leave the server only after the learner has replied."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import db
from ..learn import schedule
from ..util import loads
from .common import Conn, Limit, Writer, cites_by_id, found

router = APIRouter(prefix="/learn")
KINDS = ("flashcard", "quiz", "scenario", "chart")


@router.get("")
def home(conn: Conn) -> dict:
    today = date.today().isoformat()
    topics: dict[str, dict] = {}
    for r in conn.execute("SELECT i.topic, i.topic_id, i.kind, COUNT(*) n, SUM(s.item_id IS NOT NULL) seen, SUM(s.due_on <= ?) due, SUM(COALESCE(s.interval_days,0) >= 7) known, SUM(COALESCE(s.lapses,0) >= 2 AND s.interval_days < 7) hard "
                          "FROM learning_item i LEFT JOIN learning_state s ON s.item_id=i.id WHERE i.status='active' GROUP BY 1,2,3", (today,)):
        t = topics.setdefault(r["topic"], {"topic": r["topic"], "kinds": {}, "total": 0, "seen": 0, "due": 0, "known": 0, "hard": 0})
        t["kinds"][r["kind"]] = t["kinds"].get(r["kind"], 0) + r["n"]
        t["total"] += r["n"]
        for k in ("seen", "due", "known", "hard"):
            t[k] += r[k] or 0
    rows = sorted(topics.values(), key=lambda t: (-t["total"], t["topic"]))
    totals = {k: {"total": 0, "seen": 0, "due": 0, "known": 0} for k in KINDS}
    for r in conn.execute("SELECT i.kind, COUNT(*) n, SUM(s.item_id IS NOT NULL) seen, SUM(s.due_on <= ?) due, SUM(COALESCE(s.interval_days,0) >= 7) known FROM learning_item i LEFT JOIN learning_state s ON s.item_id=i.id WHERE i.status='active' GROUP BY 1", (today,)):
        totals[r["kind"]] = {"total": r["n"], "seen": r["seen"] or 0, "due": r["due"] or 0, "known": r["known"] or 0}
    days = db.rows(conn, "SELECT substr(at,1,10) day, COUNT(*) n, SUM(correct) correct, SUM(correct IS NOT NULL) graded FROM learning_attempt GROUP BY 1 ORDER BY 1 DESC LIMIT 60")
    missing = []
    if not totals["chart"]["total"]:
        missing.append({"kind": "chart", "why": "Chart exercises need daily price history for the stocks he traded."})
    if not totals["scenario"]["total"]:
        missing.append({"kind": "scenario", "why": "Scenarios need trades with documented decisions and the dates they were made."})
    return {"topics": rows, "totals": totals, "days": days[::-1], "missing": missing, "hard": db.scalar(conn, "SELECT COUNT(*) FROM learning_state s JOIN learning_item i ON i.id=s.item_id WHERE i.status='active' AND s.lapses>=2 AND s.interval_days<7")}


def _question(conn: sqlite3.Connection, item: dict) -> dict:
    """What the learner may see before replying. The source is named only where it gives nothing away."""
    state = db.one(conn, "SELECT seen, correct, interval_days, due_on, lapses FROM learning_state WHERE item_id=?", (item["id"],))
    return {"id": item["id"], "kind": item["kind"], "topic": item["topic"], "topic_id": item["topic_id"], "prompt": loads(item["prompt"]), "cutoff": item["cutoff_date"], "state": state}


@router.get("/next")
def next_items(conn: Conn, kind: str = "", topic: str | None = None, mode: str = "mixed", skip: str = "", limit: Limit = 10) -> dict:
    """mode: mixed (due first, then new), due, new, hard, all."""
    today = date.today().isoformat()
    where, args = "i.status='active'", []
    if kind:
        kinds = [k for k in kind.split(",") if k in KINDS]
        where += f" AND i.kind IN ({','.join('?' * len(kinds))})"
        args += kinds
    if topic:
        where += " AND (i.topic_id=? OR i.topic=?)"
        args += [topic, topic]
    seen = [s for s in skip.split(",") if s][:200]
    if seen:
        where += f" AND i.id NOT IN ({','.join('?' * len(seen))})"
        args += seen
    extra = {"due": " AND s.due_on <= ?", "new": " AND s.item_id IS NULL", "hard": " AND s.lapses >= 2 AND s.interval_days < 7", "mixed": " AND (s.item_id IS NULL OR s.due_on <= ?)"}.get(mode, "")
    if "?" in extra:
        args.append(today)
    # A fixed shuffle by id keeps topics mixed without changing order between two visits.
    base = f"FROM learning_item i LEFT JOIN learning_state s ON s.item_id=i.id WHERE {where}{extra}"
    rows = db.rows(conn, f"SELECT i.* {base} ORDER BY (s.item_id IS NULL), s.due_on, substr(i.id, -5) LIMIT ?", [*args, limit])
    return {"items": [_question(conn, r) for r in rows], "left": db.scalar(conn, f"SELECT COUNT(*) {base}", args)}


@router.get("/items/{item_id}")
def one_item(conn: Conn, item_id: str) -> dict:
    return _question(conn, found(db.one(conn, "SELECT * FROM learning_item WHERE id=?", (item_id,)), "study item"))


def _bars(conn: sqlite3.Connection, item: dict, *, revealed: bool) -> list[list]:
    p, a = loads(item["prompt"]), loads(item["answer"])
    if item["kind"] != "chart":
        return []
    end = a["to"] if revealed else min(p["cutoff"], item["cutoff_date"])
    return [[b["date"], b["open"], b["high"], b["low"], b["close"], b["volume"]] for b in conn.execute("SELECT * FROM price_bar WHERE series_id=? AND date BETWEEN ? AND ? ORDER BY date", (p["series_id"], p["from"], end))]


@router.get("/items/{item_id}/bars")
def bars(conn: Conn, item_id: str) -> dict:
    """Prices up to the cutoff and not one day further."""
    item = found(db.one(conn, "SELECT * FROM learning_item WHERE id=? AND kind='chart'", (item_id,)), "chart exercise")
    return {"bars": _bars(conn, item, revealed=False), "cutoff": item["cutoff_date"]}


class Reply(BaseModel):
    response: Any = None
    grade: int | None = Field(None, ge=0, le=3)


@router.post("/items/{item_id}/answer")
def answer(conn: Writer, item_id: str, reply: Reply) -> dict:
    """Reveals the answer. A quiz is marked here; everything else is graded by the learner."""
    item = found(db.one(conn, "SELECT * FROM learning_item WHERE id=?", (item_id,)), "study item")
    a = loads(item["answer"])
    correct = None
    if item["kind"] == "quiz":
        if not isinstance(reply.response, str) or reply.response not in loads(item["prompt"])["options"]:
            raise HTTPException(422, "Choose one of the options.")
        correct = reply.response == a["correct"]
        state = schedule.save(conn, item_id, reply.response, correct=correct, grade=reply.grade if reply.grade is not None and correct else 2 if correct else 0)
    elif reply.grade is not None:
        state = schedule.save(conn, item_id, reply.response, correct=None if item["kind"] != "flashcard" else reply.grade > 0, grade=reply.grade)
    else:
        state = None                                   # looked at the answer, not graded yet
    ids = [a.get("citation_id"), *[w.get("citation_id") for w in a.get("why", [])]]
    return {"id": item_id, "kind": item["kind"], "answer": a, "correct": correct, "state": state, "cites": cites_by_id(conn, ids), "bars": _bars(conn, item, revealed=True)}


@router.get("/history")
def history(conn: Conn, limit: Limit = 60) -> dict:
    rows = db.rows(conn, "SELECT a.at, a.response, a.correct, a.grade, i.id, i.kind, i.topic, i.prompt FROM learning_attempt a JOIN learning_item i ON i.id=a.item_id ORDER BY a.id DESC LIMIT ?", (limit,))
    return {"items": [{**r, "response": loads(r["response"]), "prompt": loads(r["prompt"])} for r in rows]}
