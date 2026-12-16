"""Corrections made by a person.

A correction never edits the source or the original extraction. It is a separate row that is applied on top, so it
survives reprocessing, can be undone, and shows what changed, when and why.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from .. import db
from ..util import dumps, loads, now, stable_id
from . import review
from .dates import resolve_event_date
from .quantities import parse_exposure, parse_money, parse_price, parse_quantity, parse_return

# What may be corrected, and the fields that are worked out from it.
EDITABLE: dict[str, set[str]] = {
    "trade_report": {"symbol_text", "company_text", "direction", "classification", "reported_state", "reported_outcome", "return_text", "profit_text", "fees_text", "capital_text", "risk_text"},
    "trade_event": {"type", "executed", "date_text", "event_date", "date_precision", "price_text", "price_kind", "quantity_text", "quantity_unit", "rationale"},
    "mention": {"symbol_text", "company_text", "kind", "stance", "statement", "level_text", "upside_text"},
    "market_note": {"tense", "period_text", "stance", "what", "assessment", "price_volume", "posture", "exposure_text", "exposure_move", "advises_cash", "forecast", "trigger_text", "later"},
    "note": {"domain", "kind", "statement", "speaker", "speaker_name", "tense", "context", "qualifiers", "exceptions"},
    "record": {"headline", "ambiguity", "status", "verification"},
    "issue": {"publication_date", "date_precision", "title", "issue_number"},
}


class CorrectionError(ValueError):
    pass


def _table_for(conn: sqlite3.Connection, target_type: str, target_id: str, field: str) -> tuple[str, str]:
    if target_type == "record":
        rtype = db.scalar(conn, "SELECT type FROM record WHERE id=?", (target_id,))
        if rtype is None:
            raise CorrectionError("that record no longer exists")
        if field in EDITABLE["record"]:
            return "record", "id"
        if field in EDITABLE[rtype]:
            return rtype, "record_id"
    elif target_type == "issue" and field in EDITABLE[target_type]:
        return target_type, "id"
    raise CorrectionError(f"{field} cannot be corrected here")


def _derived(conn: sqlite3.Connection, table: str, key: str, target_id: str, field: str, value: Any) -> None:
    """Keep parsed numbers and dates in step with the wording they come from."""
    def put(**cols: Any) -> None:
        conn.execute(f"UPDATE {table} SET {', '.join(f'{c}=?' for c in cols)} WHERE {key}=?", (*cols.values(), target_id))

    if table == "trade_event":
        if field == "price_text":
            p = parse_price(value)
            put(price_low=p.low, price_high=p.high, price_approx=int(p.approx))
        elif field == "quantity_text":
            q, unit = parse_quantity(value)
            put(quantity=q, quantity_unit=unit)
        elif field == "date_text":
            issue = db.one(conn, "SELECT i.publication_date d, i.date_precision p FROM record r JOIN issue i ON i.id=r.issue_id WHERE r.id=?", (target_id,))
            d = resolve_event_date(value, issue["d"], issue["p"])
            put(event_date=d.iso, date_precision=d.precision)
        elif field == "event_date" and value:
            put(date_precision="day")
    elif table == "trade_report" and field in ("return_text", "profit_text", "reported_outcome", "fees_text"):
        r = db.one(conn, "SELECT return_text, profit_text, fees_text, reported_outcome o FROM trade_report WHERE record_id=?", (target_id,))
        put(return_pct=parse_return(r["return_text"], r["o"]), profit_usd=parse_money(r["profit_text"], r["o"]), fees_usd=parse_money(r["fees_text"]))
    elif table == "trade_report" and field in ("symbol_text", "company_text") and value:
        told = loads(db.scalar(conn, "SELECT raw FROM record WHERE id=?", (target_id,)), {}).get("classification")          # now that the stock is known, it is a trade
        conn.execute("UPDATE trade_report SET classification=? WHERE record_id=? AND classification='unnamed'", (told or "retrospective", target_id))
    elif table == "market_note" and field == "exposure_text":
        low, high = parse_exposure(value)
        put(exposure_low=low, exposure_high=high)
    elif table == "issue" and field == "publication_date":
        put(date_basis="manual", date_conflict=0, date_precision="day" if value else "unknown")
        conn.execute("UPDATE record SET published_on=? WHERE issue_id=?", (value, target_id))


def _set(conn: sqlite3.Connection, target_type: str, target_id: str, field: str, value: Any) -> Any:
    table, key = _table_for(conn, target_type, target_id, field)
    old = db.scalar(conn, f"SELECT {field} FROM {table} WHERE {key}=?", (target_id,))
    try:
        conn.execute(f"UPDATE {table} SET {field}=? WHERE {key}=?", (value, target_id))
    except sqlite3.IntegrityError as exc:
        raise CorrectionError(f"{value!r} is not a valid value for {field}") from exc
    _derived(conn, table, key, target_id, field, value)
    return old


def make(conn: sqlite3.Connection, target_type: str, target_id: str, field: str, value: Any, reason: str) -> dict:
    """Apply one correction and log it. The caller rebuilds what depends on it."""
    if not reason.strip():
        raise CorrectionError("say why, so the change can be understood later")
    with db.transaction(conn):
        old = _set(conn, target_type, target_id, field, value)
        row = {"id": stable_id("cor", target_type, target_id, field, now(), dumps(value)), "target_type": target_type, "target_id": target_id,
               "field": field, "old_value": dumps(old), "new_value": dumps(value), "reason": reason.strip(), "created_at": now()}
        db.upsert(conn, "correction", row)
        if target_type == "record" and field not in ("verification", "status"):
            conn.execute("UPDATE record SET verification='person_verified', updated_at=? WHERE id=?", (now(), target_id))
        if target_type == "issue" and field == "publication_date":
            review.clear(conn, "date", "issue", target_id)
            _refresh_flags(conn, target_id)
    return row


def undo(conn: sqlite3.Connection, correction_id: str) -> None:
    row = db.one(conn, "SELECT * FROM correction WHERE id=? AND undone_at IS NULL", (correction_id,))
    if row is None:
        raise CorrectionError("that correction was already undone")
    with db.transaction(conn):
        conn.execute("UPDATE correction SET undone_at=? WHERE id=?", (now(), correction_id))
        later = db.one(conn, "SELECT new_value FROM correction WHERE target_type=? AND target_id=? AND field=? AND undone_at IS NULL ORDER BY created_at DESC LIMIT 1",
                       (row["target_type"], row["target_id"], row["field"]))
        _set(conn, row["target_type"], row["target_id"], row["field"], loads(later["new_value"] if later else row["old_value"]))


def _active(conn: sqlite3.Connection, target_type: str, target_id: str) -> list[dict]:
    return db.rows(conn, "SELECT * FROM correction WHERE target_type=? AND target_id=? AND undone_at IS NULL ORDER BY created_at, id", (target_type, target_id))


def apply_to_issue(conn: sqlite3.Connection, issue_id: str) -> None:
    for c in _active(conn, "issue", issue_id):
        _set(conn, "issue", issue_id, c["field"], loads(c["new_value"]))
        _refresh_flags(conn, issue_id)


def apply_to_record(conn: sqlite3.Connection, record_id: str) -> None:
    mine = _active(conn, "record", record_id)
    if any(c["field"] not in ("verification", "status") for c in mine):          # whoever corrects an entry has looked at it
        conn.execute("UPDATE record SET verification='person_verified', updated_at=? WHERE id=?", (now(), record_id))
    for c in mine:
        try:
            _set(conn, "record", record_id, c["field"], loads(c["new_value"]))
        except CorrectionError as exc:
            review.raise_item(conn, "correction_orphaned", "medium", "record", record_id, f"A correction no longer fits this record: {exc}", {"correction": c["id"]}, key=c["id"])


def report_orphans(conn: sqlite3.Connection) -> int:
    """Corrections whose record disappeared, because a later extraction read the passage differently."""
    rows = db.rows(conn, "SELECT c.* FROM correction c LEFT JOIN record r ON r.id=c.target_id WHERE c.target_type='record' AND c.undone_at IS NULL AND r.id IS NULL")
    for c in rows:
        review.raise_item(conn, "correction_orphaned", "medium", "record", c["target_id"],
                          f"The record behind a correction of '{c['field']}' no longer exists. Check the new version.", {"correction": c["id"], "new_value": loads(c["new_value"])}, key=c["id"])
    return len(rows)


def _refresh_flags(conn: sqlite3.Connection, issue_id: str) -> None:
    flags = [f for f in loads(db.scalar(conn, "SELECT flags FROM issue WHERE id=?", (issue_id,)), []) if not f.startswith(("date_", "weekday_"))]
    conn.execute("UPDATE issue SET flags=? WHERE id=?", (dumps(flags), issue_id))


# ───────────────────────────── taking decisions to another computer ─────────────────────────────

DECISIONS = {"correction": ("id",), "link_decision": ("report_id", "other_report_id"), "company_decision": ("symbol", "name", "issue_id"), "copy_decision": ("issue_a", "issue_b"), "left_out": ("file_id", "text_hash"), "review_item": ("id",),
             "learning_state": ("item_id",), "learning_attempt": ("item_id", "at"), "ask_thread": ("id",), "ask_message": ("id",)}


def export(conn: sqlite3.Connection) -> dict[str, list[dict]]:
    """Everything a person added: corrections, answers to open questions, practice progress, saved questions. Ids are
    worked out from the content of the files, so they fit the same archive on another computer."""
    settled = f" WHERE status != 'open' AND COALESCE(resolution,'') != '{review.GONE}'"
    files = db.rows(conn, "SELECT id, path, filename, container_id, format, size_bytes, sha256, headers FROM source_file WHERE status != 'duplicate' ORDER BY length(path) - length(replace(path,'!/',' ')), path")
    return {"files": files} | {t: db.rows(conn, f"SELECT * FROM {t}{settled if t == 'review_item' else ''}") for t in DECISIONS}


def restore(conn: sqlite3.Connection, data: dict[str, list[dict]]) -> dict[str, int]:
    """Adds saved decisions and applies them to what is already here. Running it twice changes nothing."""
    counts = dict.fromkeys(DECISIONS, 0)
    with db.transaction(conn):
        # The names of the letters may differ here. Listed as missing for now, each one is found again by its content on the next run.
        there = {v for r in conn.execute("SELECT id, path FROM source_file") for v in r}
        for f in data.get("files", []):
            if f["id"] not in there and f["path"] not in there and (not f["container_id"] or f["container_id"] in there):
                db.upsert(conn, "source_file", {**f, "status": "missing", "status_reason": "not found in this archive folder yet", "first_seen_at": now(), "last_seen_at": now()})
                there |= {f["id"], f["path"]}
        for table, key in DECISIONS.items():
            for row in data.get(table, []):
                if table == "learning_attempt":
                    if db.scalar(conn, "SELECT 1 FROM learning_attempt WHERE item_id=? AND at=?", (row["item_id"], row["at"])):
                        continue
                    row = {k: v for k, v in row.items() if k != "id"}
                    conn.execute(f"INSERT INTO learning_attempt({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
                else:
                    db.upsert(conn, table, row, key=key)
                counts[table] += 1
        for kind, target in {(r["target_type"], r["target_id"]) for r in data.get("correction", []) if r["undone_at"] is None}:
            if kind not in ("issue", "record") or not db.scalar(conn, f"SELECT 1 FROM {kind} WHERE id=?", (target,)):
                continue                            # applied when the issue is read
            if kind == "issue":
                apply_to_issue(conn, target)
            else:
                apply_to_record(conn, target)
    return counts
