"""The original issues: lists, the reader, page pictures, charts and the files themselves."""

from __future__ import annotations

import mimetypes
import sqlite3
from collections import defaultdict
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse

from .. import db, pictures
from ..pipeline.inventory import file_path
from ..util import loads
from .common import Config, Conn, Limit, Offset, Span, found, marks, page_of, records

router = APIRouter()
PRIVATE_PICTURE = {"Cache-Control": "private, max-age=86400"}


@router.get("/issues")
def issue_list(conn: Conn, span: Span, q: str = "", status: str | None = None, method: str | None = None, fmt: Annotated[str | None, Query(alias="format")] = None, symbol: str | None = None, term: str | None = None,
               dated: str | None = None, order: str = "desc", copies: bool = False, offset: Offset = 0, limit: Limit = 40) -> dict:
    where, args = span.sql("i.publication_date")
    if not copies:
        where += " AND i.id=i.edition_group"
    for column, value in (("i.status", status), ("i.text_method", method), ("f.format", fmt)):
        if value:
            where += f" AND {column}=?"
            args.append(value)
    if dated == "no":
        where += " AND i.publication_date IS NULL"
    elif dated == "conflict":
        where += " AND i.date_conflict=1"
    if symbol:
        where += " AND i.id IN (SELECT p.issue_id FROM passage p JOIN passage_symbol s ON s.passage_id=p.id WHERE s.symbol=?)"
        args.append(symbol.upper())
    if term:
        where += " AND (i.id IN (SELECT p.issue_id FROM passage p JOIN passage_tag t ON t.passage_id=p.id WHERE t.term_id=?) OR i.id IN (SELECT r.issue_id FROM record r JOIN record_term rt ON rt.record_id=r.id WHERE rt.term_id=? AND r.status='active'))"
        args += [term, term]
    if q.strip():
        from ..search.find import _fts, parse
        expr = _fts(parse(q), any_word=False)
        if expr:
            where += " AND (i.id IN (SELECT p.issue_id FROM passage_fts x JOIN passage p ON p.rid=x.rowid WHERE passage_fts MATCH ?) OR i.title LIKE ? OR f.filename LIKE ?)"
            args += [expr, f"%{q.strip()}%", f"%{q.strip()}%"]
    base = f"SELECT i.id, i.publication_date FROM issue i JOIN source_file f ON f.id=i.file_id WHERE 1=1{where}"
    total, ids = page_of(conn, base, args, offset=offset, limit=limit, order=f"publication_date IS NULL, publication_date {'ASC' if order == 'asc' else 'DESC'}, id")
    return {"total": total, "offset": offset, "limit": limit, "items": cards(conn, ids)}


def cards(conn: sqlite3.Connection, ids: list[str]) -> list[dict]:
    rows = {r["id"]: r for r in db.rows(conn, f"SELECT i.id, i.title, i.gist, (SELECT COUNT(*) FROM shown_chart s WHERE s.issue_id=i.id) shown, i.issue_number, i.publication_date date, i.date_precision, i.date_conflict, i.page_count, i.word_count, i.text_method, i.ocr_confidence, i.status, i.flags, i.edition_group, f.format, f.filename, "
                                              f"(SELECT id FROM page g WHERE g.issue_id=i.id ORDER BY number LIMIT 1) first_page, (SELECT COUNT(*) FROM chart_asset a WHERE a.issue_id=i.id AND a.kind='chart') charts "
                                              f"FROM issue i JOIN source_file f ON f.id=i.file_id WHERE i.id IN ({marks(ids)})", ids)}
    counts: dict[str, dict] = defaultdict(dict)
    for r in conn.execute(f"SELECT issue_id, type, COUNT(*) n FROM record WHERE status='active' AND issue_id IN ({marks(ids)}) GROUP BY 1,2", ids):
        counts[r["issue_id"]][r["type"]] = r["n"]
    lead = {r["issue_id"]: r["text"] for r in conn.execute(f"SELECT issue_id, text, MIN(ordinal) FROM passage WHERE issue_id IN ({marks(ids)}) AND boilerplate=0 AND kind='paragraph' AND word_count>=8 GROUP BY issue_id", ids)}
    return [{**rows[i], "flags": loads(rows[i]["flags"], []), "records": counts[i], "opening": (lead.get(i) or "")[:260] or None, "has_picture": rows[i]["format"] in ("pdf", "image")} for i in ids if i in rows]


@router.get("/issues/{issue_id}")
def issue_detail(conn: Conn, issue_id: str) -> dict:
    i = found(db.one(conn, "SELECT i.*, f.format, f.filename, f.path, f.sha256, f.size_bytes FROM issue i JOIN source_file f ON f.id=i.file_id WHERE i.id=?", (issue_id,)), "issue")
    pages = db.rows(conn, "SELECT id, file_id, number, printed_number, width, height, text_method, ocr_confidence, status, note FROM page WHERE issue_id=? ORDER BY number", (issue_id,))
    by_page = defaultdict(list)
    for p in db.rows(conn, "SELECT id, page_id, ordinal, kind, text, bbox, boilerplate, routine FROM passage WHERE issue_id=? ORDER BY ordinal", (issue_id,)):
        by_page[p.pop("page_id")].append({**p, "bbox": loads(p["bbox"])})
    charts = db.rows(conn, "SELECT a.id, a.page_id, a.ordinal, a.bbox, a.width, a.height, a.kind, p.text caption, c.symbol, c.id company_id FROM chart_asset a LEFT JOIN passage p ON p.id=a.caption_id LEFT JOIN company c ON c.id=a.company_id WHERE a.issue_id=? AND a.kind != 'logo' ORDER BY a.ordinal", (issue_id,))
    for c in charts:
        c["bbox"] = loads(c["bbox"])
    shown = defaultdict(list)
    for s in db.rows(conn, "SELECT s.id, s.passage_id, s.symbol, s.is_index, s.company_id, s.drawn_on, p.page_id FROM shown_chart s LEFT JOIN passage p ON p.id=s.passage_id WHERE s.issue_id=? ORDER BY s.ordinal", (issue_id,)):
        shown[s.pop("page_id") or pages[0]["id"]].append(s)
    has_picture = i["format"] in ("pdf", "image")
    files = db.rows(conn, "SELECT f.id, f.filename FROM page p JOIN source_file f ON f.id=p.file_id WHERE p.issue_id=? GROUP BY f.id ORDER BY MIN(p.number)", (issue_id,))
    for p in pages:
        p.update(passages=by_page[p["id"]], has_picture=has_picture, charts=[c for c in charts if c["page_id"] == p["id"]], shown=shown[p["id"]])
    ids = [r["id"] for r in conn.execute("SELECT r.id FROM record r LEFT JOIN citation c ON c.record_id=r.id LEFT JOIN passage p ON p.id=c.passage_id WHERE r.issue_id=? AND r.status='active' AND r.type != 'trade_event' GROUP BY r.id ORDER BY MIN(COALESCE(p.ordinal, 99999)), r.id", (issue_id,))]
    trades = db.rows(conn, "SELECT DISTINCT e.id, e.symbol, e.direction, e.state, e.outcome, e.entry_date, e.first_seen_on, er.report_id FROM episode e JOIN episode_report er ON er.episode_id=e.id JOIN record r ON r.id=er.report_id WHERE r.issue_id=?", (issue_id,))
    d = i["publication_date"]
    near = lambda op, way: db.one(conn, f"SELECT id, publication_date date, date_precision FROM issue WHERE id=edition_group AND id != ? AND (publication_date, id) {op} (?, ?) ORDER BY publication_date {way}, id {way} LIMIT 1", (issue_id, d, issue_id)) if d else None      # noqa: E731
    copies = db.rows(conn, "SELECT i.id, i.publication_date date, f.filename, f.format FROM issue i JOIN source_file f ON f.id=i.file_id WHERE i.edition_group=? AND i.id != ?", (i["edition_group"], issue_id))
    overlaps = db.rows(conn, "SELECT o.*, i.publication_date date, f.filename, i.id other FROM issue_overlap o JOIN issue i ON i.id=CASE WHEN o.issue_a=? THEN o.issue_b ELSE o.issue_a END JOIN source_file f ON f.id=i.file_id WHERE ? IN (o.issue_a, o.issue_b)", (issue_id, issue_id))
    reading = db.rows(conn, "SELECT substr(unit_id, instr(unit_id, ':')+1) pass, status, error, attempts, updated_at FROM checkpoint WHERE stage='extract' AND unit_id LIKE ? || ':%'", (issue_id,))
    return {**{k: v for k, v in i.items() if k not in ("flags", "date_candidates", "file_id", "text_hash")}, "date": d, "flags": loads(i["flags"], []), "date_evidence": loads(i["date_candidates"], {}), "pages": pages, "charts": charts, "records": records(conn, ids), "trades": trades,
            "previous": near("<", "DESC"), "next": near(">", "ASC"), "copies": copies, "overlaps": overlaps, "reading": reading, "has_picture": has_picture, "file_id": i["file_id"], "files": files,
            "review": db.rows(conn, "SELECT id, kind, severity, message FROM review_item WHERE status='open' AND (subject_id=? OR subject_id IN (SELECT id FROM record WHERE issue_id=?))", (issue_id, issue_id)),
            "held": db.rows(conn, "SELECT id, type, headline, held_reason FROM record WHERE issue_id=? AND status='held' AND type != 'trade_event'", (issue_id,))}


@router.get("/passages/{passage_id}")
def passage(conn: Conn, passage_id: str) -> dict:
    """A citation with the paragraphs around it, for a quick look without leaving the page."""
    p = found(db.one(conn, "SELECT p.id, p.text, p.ordinal, p.kind, p.issue_id, p.page_id, p.bbox, g.number page, g.width, g.height, g.text_method='ocr' scanned, i.publication_date date, i.date_precision, i.title, i.file_id, f.filename, f.format IN ('pdf','image') has_picture "
                          "FROM passage p JOIN page g ON g.id=p.page_id JOIN issue i ON i.id=p.issue_id JOIN source_file f ON f.id=i.file_id WHERE p.id=?", (passage_id,)), "passage")
    around = db.rows(conn, "SELECT id, text, kind, ordinal FROM passage WHERE issue_id=? AND ordinal BETWEEN ? AND ? AND kind != 'chart_label' ORDER BY ordinal", (p["issue_id"], p["ordinal"] - 2, p["ordinal"] + 2))
    return {**p, "bbox": loads(p["bbox"]), "around": around}


@router.get("/pages/{page_id}.webp")
def page_picture(conn: Conn, cfg: Config, page_id: str, w: Annotated[int, Query(ge=120, le=2400)] = 1100) -> Response:
    width = next(s for s in (320, 720, 1100, 1700, 2400) if s >= w)
    try:
        return Response(pictures.page_webp(conn, cfg, page_id, width=width), media_type="image/webp", headers=PRIVATE_PICTURE)
    except pictures.NoPicture as exc:
        raise HTTPException(404, str(exc)) from None


@router.get("/charts/{chart_id}.png")
def chart_picture(conn: Conn, cfg: Config, chart_id: str, w: Annotated[int, Query(ge=120, le=2400)] = 1600) -> Response:
    size = next(s for s in (480, 1000, 1600, 2400) if s >= w)
    try:
        return Response(pictures.chart_png(conn, cfg, chart_id, max_side=size), media_type="image/png", headers=PRIVATE_PICTURE)
    except pictures.NoPicture as exc:
        raise HTTPException(404, str(exc)) from None


@router.get("/files/{file_id}")
def original(conn: Conn, cfg: Config, file_id: str) -> FileResponse:
    """The untouched original. Only PDFs and pictures open in the browser; HTML and e-mail are downloaded, never run."""
    row = found(db.one(conn, "SELECT * FROM source_file WHERE id=?", (file_id,)), "file")
    path = file_path(cfg, row)
    if not path.is_file():
        raise HTTPException(404, "The original file is no longer in the archive folder.")
    kind = mimetypes.guess_type(row["filename"])[0] or "application/octet-stream"
    safe = row["format"] == "pdf" or kind in ("image/png", "image/jpeg", "image/gif", "image/webp", "image/tiff")
    return FileResponse(path, media_type="application/pdf" if row["format"] == "pdf" else kind if safe else "application/octet-stream", filename=row["filename"], content_disposition_type="inline" if safe else "attachment",
                        headers={"Cache-Control": "private, no-store"})


@router.get("/charts")
def chart_list(conn: Conn, span: Span, symbol: str | None = None, q: str = "", captioned: bool = False, order: str = "desc", offset: Offset = 0, limit: Limit = 36) -> dict:
    """Charts exactly as he printed them."""
    where, args = span.sql("i.publication_date")
    if symbol:
        where += " AND (c.symbol=? OR p.text LIKE ?)"
        args += [symbol.upper(), f"%{symbol.upper()}%"]
    if q.strip():
        where += " AND (p.text LIKE ? OR a.label_text LIKE ?)"
        args += [f"%{q.strip()}%"] * 2
    if captioned:
        where += " AND p.id IS NOT NULL"
    base = f"SELECT a.id, i.publication_date FROM chart_asset a JOIN issue i ON i.id=a.issue_id LEFT JOIN passage p ON p.id=a.caption_id LEFT JOIN company c ON c.id=a.company_id WHERE a.kind='chart' AND i.id=i.edition_group{where}"
    total, ids = page_of(conn, base, args, offset=offset, limit=limit, order=f"publication_date {'ASC' if order == 'asc' else 'DESC'}, id")
    rows = {r["id"]: r for r in db.rows(conn, f"SELECT a.id, a.issue_id, a.width, a.height, i.publication_date date, i.date_precision, g.number page, p.text caption, p.id caption_id, c.symbol, c.id company_id, c.name company FROM chart_asset a JOIN issue i ON i.id=a.issue_id JOIN page g ON g.id=a.page_id "
                                              f"LEFT JOIN passage p ON p.id=a.caption_id LEFT JOIN company c ON c.id=a.company_id WHERE a.id IN ({marks(ids)})", ids)}
    symbols = [r["symbol"] for r in conn.execute("SELECT DISTINCT c.symbol FROM chart_asset a JOIN company c ON c.id=a.company_id WHERE a.kind='chart' AND c.symbol != '' ORDER BY 1")]
    return {"total": total, "offset": offset, "limit": limit, "items": [rows[i] for i in ids], "symbols": symbols, "rebuilt": db.scalar(conn, "SELECT COUNT(DISTINCT episode_id) FROM episode_metric WHERE metric='mfe_pct' AND value IS NOT NULL")}
