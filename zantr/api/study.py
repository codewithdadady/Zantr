"""The written study: what he did, why, how, when and what can be learned, the portraits of the years, and cases to think through."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter

from .. import db
from ..analytics import performance
from ..util import loads
from .common import Conn, found, marks
from .trades import brief

router = APIRouter()


def _sources(conn: sqlite3.Connection, spans: dict[str, list]) -> dict[str, dict]:
    """Each "2003-04-13:5" as a citation the pages can open, with the words, the issue and the place on the page."""
    ids = list({s[0] for s in spans.values()})
    at: dict[str, dict] = {}
    for n in range(0, len(ids), 500):
        part = ids[n:n + 500]
        for p in db.rows(conn, f"""SELECT p.text, p.id passage_id, g.number page, g.printed_number printed, g.text_method='ocr' scanned, s.title section, i.id issue_id, i.publication_date date, i.date_precision, i.title issue_title
                FROM passage p JOIN page g ON g.id=p.page_id JOIN issue i ON i.id=p.issue_id LEFT JOIN section s ON s.id=p.section_id WHERE p.id IN ({marks(part)})""", part):
            at[p["passage_id"]] = p
    out = {}
    for ref, (pid, a, b) in spans.items():
        if pid in at:
            p = {k: v for k, v in at[pid].items() if k != "text"}
            out[ref] = {**p, "id": f"study-{ref}", "record_id": None, "field": None, "quote": at[pid]["text"][a:b], "char_start": a, "char_end": b, "matched": "exact", "role": "supports", "chart_id": None}
    return out


def _read(conn: sqlite3.Connection, kind: str, name: str) -> dict | None:
    r = db.one(conn, "SELECT body, model, created_at FROM synthesis WHERE subject_type=? AND subject_id=?", (kind, name))
    if r is None:
        return None
    body = loads(r["body"])
    return {**body, "sources": _sources(conn, body["sources"]), "by": r["model"], "loaded_at": r["created_at"]}


def _list(conn: sqlite3.Connection, kind: str) -> list[dict]:
    return [{"id": r["subject_id"], "by": r["model"], **loads(r["body"])} for r in db.rows(conn, "SELECT subject_id, model, body FROM synthesis WHERE subject_type=? ORDER BY subject_id", (kind,))]


def years(conn: sqlite3.Connection) -> list[dict]:
    return [{"year": y["year"], "headline": y["headline"], "by": y["by"], "phases": [{k: p[k] for k in ("from", "to", "market", "stand")} for p in y["phases"]]} for y in _list(conn, "year")]


def cases(conn: sqlite3.Connection) -> list[dict]:
    return [{k: c.get(k) for k in ("id", "title", "kind", "decision", "episode")} for c in sorted(_list(conn, "case"), key=lambda c: c["decision"])]


def short(conn: sqlite3.Connection) -> dict | None:
    """The five answers in a sentence or two each, with the places they rest on."""
    r = db.one(conn, "SELECT body, model FROM synthesis WHERE subject_type='study'")
    body = loads(r["body"]) if r else {}
    if not body.get("short"):
        return None
    cited = {c for a in body["short"] for piece in a["pieces"] for c in piece["cites"]}
    return {"answers": body["short"], "sources": _sources(conn, {k: v for k, v in body["sources"].items() if k in cited}), "by": r["model"]}


@router.get("/study/cases")
def case_list(conn: Conn) -> dict:
    return {"items": cases(conn)}


@router.get("/study")
def study(conn: Conn) -> dict:
    text = _read(conn, "study", "study")
    return {"study": text, "years": years(conn), "cases": cases(conn)}


@router.get("/study/years/{year}")
def portrait(conn: Conn, year: str) -> dict:
    body = found(_read(conn, "year", year), "portrait")
    every = [r[0] for r in conn.execute("SELECT subject_id FROM synthesis WHERE subject_type='year' ORDER BY subject_id")]
    n = every.index(year)
    trades = performance.load(conn, performance.Filters(start=f"{year}-01-01", end=f"{year}-12-31"))
    letters = db.scalar(conn, "SELECT COUNT(*) FROM issue WHERE id=edition_group AND substr(publication_date,1,4)=?", (year,))
    symbols = sorted({s for g in body["leaders"] for s in g["stocks"]})
    stocks = {r["symbol"]: r["id"] for r in conn.execute(f"SELECT symbol, id FROM company WHERE symbol IN ({marks(symbols)}) AND COALESCE(valid_from,'')<=? AND COALESCE(valid_to,'9999')>=?", (*symbols, f"{year}-12-31", f"{year}-01-01"))}
    return {**body, "letters": letters, "stocks": stocks, "trades": [brief(t) for t in trades], "before": every[n - 1] if n else None, "after": every[n + 1] if n + 1 < len(every) else None}


@router.get("/study/cases/{case_id}")
def case(conn: Conn, case_id: str) -> dict:
    body = found(_read(conn, "case", case_id), "case")
    every = [c["id"] for c in cases(conn)]
    n = every.index(case_id)
    return {**body, "id": case_id, "number": n + 1, "of": len(every), "before_id": every[n - 1] if n else None, "after_id": every[n + 1] if n + 1 < len(every) else None}
