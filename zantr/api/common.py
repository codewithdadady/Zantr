"""Pieces every endpoint shares: one database connection per request, the global period, citations and paging."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Query, Request

from .. import db
from ..config import Settings
from ..util import loads


def settings(request: Request) -> Settings:
    return request.app.state.settings


def read_db(request: Request) -> Iterator[sqlite3.Connection]:
    conn = db.connect(request.app.state.settings.db_path, readonly=True)
    try:
        yield conn
    finally:
        conn.close()


def write_db(request: Request) -> Iterator[sqlite3.Connection]:
    conn = db.connect(request.app.state.settings.db_path)
    try:
        yield conn
    finally:
        conn.close()


@dataclass
class Period:
    """The stretch of the archive chosen on the year ruler. Both ends are included."""
    start: str | None
    end: str | None

    def sql(self, column: str) -> tuple[str, list[str]]:
        parts, args = [], []
        if self.start:
            parts.append(f"{column} >= ?")
            args.append(self.start)
        if self.end:
            parts.append(f"{column} <= ?")
            args.append(self.end)
        return "".join(f" AND {p}" for p in parts), args


def _iso(value: str | None, last: bool) -> str | None:
    if not value:
        return None
    try:
        if len(value) == 4:
            return f"{int(value):04d}-{'12-31' if last else '01-01'}"
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise HTTPException(422, f"“{value}” is not a date. Use 2005 or 2005-03-13.") from None


def period(start: str | None = None, end: str | None = None) -> Period:
    return Period(_iso(start, False), _iso(end, True))


Conn = Annotated[sqlite3.Connection, Depends(read_db)]
Writer = Annotated[sqlite3.Connection, Depends(write_db)]
Config = Annotated[Settings, Depends(settings)]
Span = Annotated[Period, Depends(period)]
Offset = Annotated[int, Query(ge=0)]
Limit = Annotated[int, Query(ge=1, le=200)]


def found(value: Any, what: str) -> Any:
    if value is None:
        raise HTTPException(404, f"This {what} is not in the archive. It may have been replaced when an issue was read again.")
    return value


def marks(items: Iterable[Any]) -> str:
    return ",".join("?" * len(list(items)))


# ───────────────────────────── evidence ─────────────────────────────

_CITE = """SELECT c.id, c.record_id, c.field, c.quote, c.char_start, c.char_end, c.matched, c.role, c.passage_id, c.chart_id, g.number page, g.printed_number printed,
    g.text_method='ocr' scanned, s.title section, i.id issue_id, i.publication_date date, i.date_precision, i.title issue_title
    FROM citation c LEFT JOIN passage p ON p.id=c.passage_id LEFT JOIN chart_asset a ON a.id=c.chart_id LEFT JOIN page g ON g.id=COALESCE(p.page_id, a.page_id)
    LEFT JOIN section s ON s.id=p.section_id LEFT JOIN issue i ON i.id=COALESCE(p.issue_id, a.issue_id)"""


def cites(conn: sqlite3.Connection, record_ids: Iterable[str]) -> dict[str, list[dict]]:
    """Where each record comes from: the exact words, the issue, the page and the place on it."""
    ids = list(dict.fromkeys(i for i in record_ids if i))
    out: dict[str, list[dict]] = defaultdict(list)
    for n in range(0, len(ids), 500):
        part = ids[n:n + 500]
        for r in db.rows(conn, f"{_CITE} WHERE c.record_id IN ({marks(part)}) ORDER BY c.field IS NOT NULL, i.publication_date, c.id", part):
            out[r["record_id"]].append(r)
    return out


def proofs(conn: sqlite3.Connection, events: Iterable[dict]) -> dict[str, dict]:
    """The sentence behind an event that no report tells of, in the form of a citation: "The model is now 100% in cash"."""
    out = {}
    for e in events:
        p = e.get("proof_passage") and db.one(conn, """SELECT p.text, p.id passage_id, g.number page, g.printed_number printed, g.text_method='ocr' scanned, s.title section, i.id issue_id, i.publication_date date, i.date_precision, i.title issue_title
            FROM passage p JOIN page g ON g.id=p.page_id JOIN issue i ON i.id=p.issue_id LEFT JOIN section s ON s.id=p.section_id WHERE p.id=?""", (e["proof_passage"],))
        if p:
            text, quote = p.pop("text"), e["proof_quote"] or ""
            at = text.find(quote)
            out[e["id"]] = {**p, "id": f"proof-{e['id']}", "record_id": None, "field": None, "quote": quote or text, "char_start": max(at, 0), "char_end": max(at, 0) + len(quote or text), "matched": "exact", "role": "supports", "chart_id": None}
    return out


def cites_by_id(conn: sqlite3.Connection, citation_ids: Iterable[str]) -> dict[str, dict]:
    ids = list(dict.fromkeys(i for i in citation_ids if i))
    out = {}
    for n in range(0, len(ids), 500):
        part = ids[n:n + 500]
        out.update({r["id"]: r for r in db.rows(conn, f"{_CITE} WHERE c.id IN ({marks(part)})", part)})
    return out


def labels(conn: sqlite3.Connection, record_ids: list[str]) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    """Topics and stocks attached to records."""
    topics, stocks = defaultdict(list), defaultdict(list)
    for n in range(0, len(record_ids), 500):
        part = record_ids[n:n + 500]
        for t in conn.execute(f"SELECT rt.record_id, rt.basis, t.id, t.name, t.kind FROM record_term rt JOIN term t ON t.id=rt.term_id WHERE rt.record_id IN ({marks(part)}) ORDER BY t.kind, t.sort, t.name", part):
            topics[t["record_id"]].append({"id": t["id"], "name": t["name"], "kind": t["kind"], "basis": t["basis"]})
        for s in conn.execute(f"SELECT rc.record_id, k.id, k.symbol, k.name FROM record_company rc JOIN company k ON k.id=rc.company_id WHERE rc.record_id IN ({marks(part)}) ORDER BY k.symbol", part):
            stocks[s["record_id"]].append({"id": s["id"], "symbol": s["symbol"], "name": s["name"]})
    return topics, stocks


_LISTS = ("indicators", "indexes")


def records(conn: sqlite3.Connection, ids: list[str]) -> list[dict]:
    """Any mix of records, ready to show, in the order asked for."""
    if not ids:
        return []
    base: dict[str, dict] = {}
    for n in range(0, len(ids), 500):
        part = ids[n:n + 500]
        for r in db.rows(conn, f"SELECT r.id, r.type, r.headline, r.issue_id, r.evidence_type, r.confidence, r.verification, r.ambiguity, r.status, r.held_reason, r.published_on date, i.date_precision "
                               f"FROM record r JOIN issue i ON i.id=r.issue_id WHERE r.id IN ({marks(part)})", part):
            base[r["id"]] = r
        for table in ("note", "market_note", "mention", "trade_report"):
            for r in db.rows(conn, f"SELECT * FROM {table} WHERE record_id IN ({marks(part)})", part):
                rid = r.pop("record_id")
                for k in _LISTS:
                    if k in r:
                        r[k] = loads(r[k], [])
                if "detail" in r:
                    r["detail"] = loads(r["detail"], {})
                base[rid].update(r)
    evidence = cites(conn, ids)
    topics, stocks = labels(conn, ids)
    return [{**base[i], "cites": evidence.get(i, []), "topics": topics.get(i, []), "stocks": stocks.get(i, [])} for i in ids if i in base]


def page_of(conn: sqlite3.Connection, sql: str, args: list, *, offset: int, limit: int, order: str) -> tuple[int, list[str]]:
    """Total and one page of ids for a query that selects a column called id."""
    total = db.scalar(conn, f"SELECT COUNT(*) FROM ({sql})", args)
    return total, [r["id"] for r in conn.execute(f"SELECT id FROM ({sql}) ORDER BY {order} LIMIT ? OFFSET ?", [*args, limit, offset])]
