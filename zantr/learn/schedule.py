"""When to show a study item again. A small spaced-repetition rule: the interval grows when you know it, and starts
over when you do not. Grades: 0 again, 1 hard, 2 good, 3 easy."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from .. import db
from ..util import dumps, now

FIRST = {1: 1.0, 2: 1.0, 3: 4.0}
GROW = {1: 1.2, 2: 1.0, 3: 1.3}


def after(state: dict | None, grade: int, today: date) -> dict:
    """The new schedule. Pure, so it can be tested without a database."""
    s = {"seen": 0, "correct": 0, "ease": 2.5, "interval_days": 0.0, "lapses": 0, **({k: v for k, v in (state or {}).items() if k in ("seen", "correct", "ease", "interval_days", "lapses")})}
    s["seen"] += 1
    if grade <= 0:
        s.update(interval_days=0.0, lapses=s["lapses"] + 1, ease=max(1.3, s["ease"] - 0.2))
    else:
        s["correct"] += 1
        s["interval_days"] = FIRST[grade] if s["interval_days"] < 1 else round(min(365.0, s["interval_days"] * (GROW[grade] if grade == 1 else s["ease"] * GROW[grade])), 1)
        s["ease"] = min(3.0, max(1.3, s["ease"] + {1: -0.15, 2: 0.0, 3: 0.1}[grade]))
    s["due_on"] = (today + timedelta(days=round(s["interval_days"]))).isoformat()
    return s


def save(conn: sqlite3.Connection, item_id: str, response: str, *, correct: bool | None, grade: int, today: date | None = None) -> dict:
    state = after(db.one(conn, "SELECT * FROM learning_state WHERE item_id=?", (item_id,)), grade, today or date.today())
    with db.transaction(conn):
        db.upsert(conn, "learning_state", {"item_id": item_id, **state, "last_seen_at": now()}, key="item_id")
        conn.execute("INSERT INTO learning_attempt(item_id, at, response, correct, grade) VALUES (?,?,?,?,?)", (item_id, now(), dumps(response), None if correct is None else int(correct), grade))
    return state
