"""The review queue. Ids are stable, so a problem a person closed stays closed. One that a run closed by itself
opens again when it comes back."""

from __future__ import annotations

import sqlite3

from ..util import dumps, now, stable_id

GONE = "no longer found by the latest run"

def raise_item(conn: sqlite3.Connection, kind: str, severity: str, subject_type: str, subject_id: str, message: str,
               detail: dict | None = None, *, key: str = "") -> str:
    item = stable_id("rev", kind, subject_type, subject_id, key or message)
    conn.execute(
        "INSERT INTO review_item(id, kind, severity, subject_type, subject_id, message, detail, created_at) VALUES (?,?,?,?,?,?,?,?) "
        "ON CONFLICT(id) DO UPDATE SET message=excluded.message, detail=excluded.detail, severity=excluded.severity, "
        "status=CASE WHEN review_item.resolution=? THEN 'open' ELSE review_item.status END, closed_at=CASE WHEN review_item.resolution=? THEN NULL ELSE review_item.closed_at END, "
        "resolution=CASE WHEN review_item.resolution=? THEN NULL ELSE review_item.resolution END",
        (item, kind, severity, subject_type, subject_id, message, dumps(detail or {}), now(), GONE, GONE, GONE))
    return item


def clear(conn: sqlite3.Connection, kind: str, subject_type: str, subject_id: str | None = None, *, keep: set[str] = frozenset()) -> None:
    """Close open items a fresh run no longer finds. Items a person closed are left alone."""
    where, args = "kind=? AND subject_type=? AND status='open'", [kind, subject_type]
    if subject_id is not None:
        where += " AND subject_id=?"
        args.append(subject_id)
    for row in conn.execute(f"SELECT id FROM review_item WHERE {where}", args).fetchall():
        if row["id"] not in keep:
            conn.execute("UPDATE review_item SET status='resolved', resolution=?, closed_at=? WHERE id=?", (GONE, now(), row["id"]))


def clear_replaced(conn: sqlite3.Connection) -> None:
    """Questions about a record that a newer reading has replaced answer themselves."""
    conn.execute("UPDATE review_item SET status='resolved', resolution=?, closed_at=? WHERE status='open' AND subject_type='record' "
                 "AND NOT EXISTS (SELECT 1 FROM record r WHERE r.id=review_item.subject_id AND r.status NOT IN ('superseded','copy'))", (GONE, now()))
