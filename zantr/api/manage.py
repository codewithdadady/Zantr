"""The front page, coverage, adding newsletters, runs, the review queue and corrections."""

from __future__ import annotations

import re
import shutil
import sqlite3
from datetime import date
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from .. import __version__, coverage, db, his_charts
from ..ai import extract, provider, second_look
from ..analytics import performance
from ..pipeline import companies, corrections
from ..pipeline.runner import STAGES
from ..util import loads, now
from .common import Config, Conn, Limit, Offset, Span, Writer, found, marks, records
from .jobs import COMMANDS, Busy
from .knowledge import _principle_row, _topics
from .study import short, years
from .trades import brief

router = APIRouter()


def _run_state(conn: sqlite3.Connection, request: Request) -> dict | None:
    r = db.one(conn, "SELECT * FROM run ORDER BY started_at DESC, rowid DESC LIMIT 1")
    if r is None:
        return None
    r["progress"], r["versions"] = loads(r.pop("counts"), {}), loads(r["versions"], {})
    r["started_here"] = request.app.state.jobs.running
    return r


@router.get("/state")
def state(conn: Conn, cfg: Config, request: Request) -> dict:
    """What every page needs: which archive this is, the year ruler, and whether a run is going on."""
    months = {r["m"]: r["n"] for r in conn.execute("SELECT substr(publication_date,1,7) m, COUNT(*) n FROM issue WHERE id=edition_group AND publication_date IS NOT NULL GROUP BY 1 ORDER BY 1")}
    run = _run_state(conn, request)
    ai = provider.get(cfg)
    review = {r["severity"]: r["n"] for r in conn.execute("SELECT severity, COUNT(*) n FROM review_item WHERE status='open' GROUP BY 1")}
    return {"workspace": cfg.workspace, "synthetic": cfg.is_synthetic, "version": __version__, "months": months, "first": min(months, default=None), "last": max(months, default=None), "gaps": coverage.calendar(conn)["gaps"],
            "issues": db.scalar(conn, "SELECT COUNT(DISTINCT edition_group) FROM issue"), "undated": db.scalar(conn, "SELECT COUNT(*) FROM issue WHERE publication_date IS NULL AND id=edition_group"),
            # Issues whose text is there but whose content is not in the database yet. While there are any, a missing trade is unknown, not absent.
            "unread": db.scalar(conn, "SELECT COUNT(*) FROM issue WHERE id=edition_group AND status NOT IN ('extracted','unreadable')"), "unreadable": db.scalar(conn, "SELECT COUNT(*) FROM issue WHERE id=edition_group AND status='unreadable'"), "files": db.scalar(conn, "SELECT COUNT(*) FROM source_file"),
            "trades": db.scalar(conn, "SELECT COUNT(*) FROM episode"), "records": db.scalar(conn, "SELECT COUNT(*) FROM record WHERE status='active'"), "due": db.scalar(conn, "SELECT COUNT(*) FROM learning_state s JOIN learning_item i ON i.id=s.item_id WHERE i.status='active' AND s.due_on <= ?", (date.today().isoformat(),)),
            "run": run and {k: run[k] for k in ("id", "command", "status", "started_at", "finished_at", "progress", "started_here")}, "review": review, "ai": {"provider": ai.name, "model": ai.model, **ai.status(), "answering": ai.answering(), "sends_data": ai.sends_data_out},
            "stages": [{"key": k, "label": v} for k, v in STAGES], "password": bool(cfg.password), "first_readings": extract.first_readings(conn), "his_charts": his_charts.allowed(conn), "shown_charts": db.scalar(conn, "SELECT COUNT(*) FROM shown_chart")}


@router.post("/his-charts")
def switch_his_charts(conn: Conn, on: bool) -> dict:
    """Whether the site may open his charts on chartpattern.com. Off until the reader switches it on."""
    his_charts.allow(conn, on)
    return {"his_charts": on}


@router.get("/shown/{chart_id}/picture")
def his_chart(conn: Conn, cfg: Config, chart_id: str) -> Response:
    row = found(db.one(conn, "SELECT id, url FROM shown_chart WHERE id=?", (chart_id,)), "chart")
    try:
        path = his_charts.picture(conn, cfg, row)
    except his_charts.NotShown as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(path, headers={"Cache-Control": "private, max-age=31536000, immutable"})


@router.get("/overview")
def overview(conn: Conn, cfg: Config, span: Span) -> dict:
    chosen = performance.Filters(start=span.start, end=span.end)
    trades = performance.load(conn, chosen)
    inside, args = span.sql("r.published_on")
    setups = sorted((t for t in _topics(conn, span, ["setup"]) if t["issues"] or t["wording"]), key=lambda t: -max(t["issues"], t["wording"]))[:8]
    rules = [_principle_row(conn, p) for p in db.rows(conn, "SELECT p.*, t.name topic, (SELECT COUNT(DISTINCT r.issue_id) FROM principle_member m JOIN record r ON r.id=m.record_id WHERE m.principle_id=p.id) n FROM principle p LEFT JOIN term t ON t.id=p.category_id ORDER BY n DESC LIMIT 5")]
    core = "json_extract(n.detail,'$.importance')='core'"
    survival = [r["id"] for r in conn.execute(f"SELECT MIN(r.id) id, COUNT(*) c FROM note n JOIN record r ON r.id=n.record_id WHERE r.status='active' AND n.domain='cash' AND n.speaker='dan' AND {core}{inside} GROUP BY n.statement ORDER BY c DESC LIMIT 3", args)]
    market = [r["id"] for r in conn.execute(f"SELECT r.id FROM market_note m JOIN record r ON r.id=m.record_id WHERE r.status='active' AND m.tense='contemporaneous'{inside} ORDER BY r.published_on DESC LIMIT 2", args)]
    quotes = [r["id"] for r in conn.execute("SELECT MIN(r.id) id FROM note n JOIN record r ON r.id=n.record_id JOIN citation c ON c.record_id=r.id JOIN passage p ON p.id=c.passage_id JOIN page g ON g.id=p.page_id WHERE r.status='active' AND n.speaker='dan' AND c.field IS NULL AND g.text_method!='ocr' "
                                            f"AND length(c.quote) BETWEEN 40 AND 220 AND n.domain IN ('psychology','cash','lesson','methodology') AND {core} GROUP BY p.norm_hash ORDER BY 1")]
    today = date.today()
    on_this_day = db.rows(conn, "SELECT id, publication_date date, title FROM issue WHERE id=edition_group AND date_precision='day' AND substr(publication_date,6) BETWEEN ? AND ? ORDER BY publication_date DESC LIMIT 6", (f"{today.month:02d}-{max(1, today.day - 3):02d}", f"{today.month:02d}-{min(31, today.day + 3):02d}"))
    measured = sorted((t for t in trades if t.decided and t.value("return_pct") is not None), key=lambda t: t.value("return_pct"))
    notable = {"gains": [brief(t) for t in measured[::-1] if t.value("return_pct") > 0][:3], "losses": [brief(t) for t in measured if t.value("return_pct") < 0][:3]}
    return {"coverage": {"files": coverage.files(conn), "issues": coverage.issues(conn), "reading": {k: v for k, v in coverage.reading(conn).items() if k != "failed_requests"}, "funnel": coverage.funnel(conn), "trade_funnel": coverage.trade_funnel(conn)},
            "integrations": coverage.integrations(conn, cfg), "counts": performance.counts(conn, trades, chosen), "fields": coverage.trade_fields(conn), "setups": setups, "rules": rules, "survival": records(conn, survival), "market": records(conn, market),
            "passage": next(iter(records(conn, [quotes[today.toordinal() % len(quotes)]])), None) if quotes else None, "on_this_day": on_this_day, "notable": notable, "outcomes": {r["y"]: {"win": r["w"], "loss": r["l"], "other": r["o"]} for r in conn.execute(
                "SELECT substr(COALESCE(entry_date, first_seen_on),1,4) y, SUM(outcome='win') w, SUM(outcome='loss') l, SUM(outcome IN ('unknown','breakeven')) o FROM episode WHERE COALESCE(entry_date, first_seen_on) IS NOT NULL GROUP BY 1 ORDER BY 1")},
            "study": {r["kind"]: r["n"] for r in conn.execute("SELECT kind, COUNT(*) n FROM learning_item WHERE status='active' GROUP BY 1")}, "short": short(conn), "portraits": years(conn)}


# ───────────────────────────── coverage and quality ─────────────────────────────

@router.get("/quality")
def quality(conn: Conn, cfg: Config) -> dict:
    out = coverage.summary(conn, cfg)
    out["free_space_gb"] = round(shutil.disk_usage(cfg.data_dir if cfg.data_dir.exists() else Path.home()).free / 1e9, 1)
    out["archive_dir"] = str(cfg.archive_dir)
    out["review_kinds"] = {r["kind"]: r["n"] for r in conn.execute("SELECT kind, COUNT(*) n FROM review_item WHERE status='open' GROUP BY 1 ORDER BY 2 DESC")}
    out["corrections"] = db.scalar(conn, "SELECT COUNT(*) FROM correction WHERE undone_at IS NULL")
    out["extractions"] = db.one(conn, "SELECT COUNT(*) calls, COALESCE(SUM(input_tokens),0) input_tokens, COALESCE(SUM(output_tokens),0) output_tokens, COUNT(DISTINCT model) models, group_concat(DISTINCT model) names FROM extraction")
    out["overlaps"] = {r["decision"]: r["n"] for r in conn.execute("SELECT decision, COUNT(*) n FROM issue_overlap GROUP BY 1")}
    out["second_look"] = _second_look(conn, cfg)
    return out


def _second_look(conn: sqlite3.Connection, cfg: Any) -> dict | None:
    """How two independent readings of the letters compared, and every place where the letter itself had to decide."""
    made = second_look.summary(cfg.data_dir)
    if made is None:
        return None
    issue = {r["d"]: r["id"] for r in conn.execute("SELECT publication_date d, MIN(id) id FROM issue WHERE id=edition_group AND word_count>0 GROUP BY 1")}
    decided = [{"date": i["ref"][:10], "issue_id": issue.get(i["ref"][:10]), "symbol": i.get("sym"), "what": second_look.in_words(i), "why": i["why"]} for i in sorted(second_look.items(cfg.data_dir), key=lambda i: i["ref"])]
    return {"compared": made, "decided": decided}


@router.get("/files")
def file_list(conn: Conn, status: str | None = None, q: str = "", offset: Offset = 0, limit: Limit = 50) -> dict:
    where, args = "1=1", []
    if status:
        where += " AND f.status=?"
        args.append(status)
    if q.strip():
        where += " AND f.path LIKE ?"
        args.append(f"%{q.strip()}%")
    rows = db.rows(conn, f"SELECT f.id, f.path, f.filename, f.format, f.size_bytes, f.status, f.status_reason, f.sha256, f.page_count, f.first_seen_at, d.path duplicate_of FROM source_file f LEFT JOIN source_file d ON d.id=f.duplicate_of WHERE {where} ORDER BY (f.status IN ('failed','unsupported','missing')) DESC, f.path LIMIT ? OFFSET ?", [*args, limit, offset])
    owned: dict[str, list[dict]] = {}
    for i in db.rows(conn, f"SELECT DISTINCT i.id, p.file_id, i.publication_date date, i.date_precision, i.status, i.ordinal FROM page p JOIN issue i ON i.id=p.issue_id WHERE p.file_id IN ({marks(rows)}) ORDER BY i.ordinal", [r["id"] for r in rows]):
        owned.setdefault(i["file_id"], []).append(i)
    return {"total": db.scalar(conn, f"SELECT COUNT(*) FROM source_file f WHERE {where}", args), "offset": offset, "limit": limit, "statuses": {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) n FROM source_file GROUP BY 1")}, "items": [{**r, "issues": owned.get(r["id"], [])} for r in rows]}


_BAD = re.compile(r'[\x00-\x1f/\\:*?"<>|]+')


@router.post("/upload")
def upload(cfg: Config, files: Annotated[list[UploadFile], File()]) -> dict:
    """Copies newsletters into the archive folder on this computer. Nothing is ever overwritten and nothing is sent anywhere."""
    folder = cfg.archive_dir / "added" / date.today().isoformat()
    saved, refused = [], []
    for f in files[:500]:
        name = _BAD.sub("_", Path(f.filename or "").name).strip(" .")[:180]
        if not name:
            refused.append({"name": f.filename or "", "why": "The file has no usable name."})
            continue
        if f.size is not None and f.size > shutil.disk_usage(cfg.archive_dir if cfg.archive_dir.exists() else Path.home()).free - 10**9:
            refused.append({"name": name, "why": "There is not enough free space on this disk."})
            continue
        folder.mkdir(parents=True, exist_ok=True)
        target, n = folder / name, 1
        while target.exists():
            n += 1
            target = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
        part = target.with_name(f".{target.name}.part")
        with part.open("xb") as out:
            shutil.copyfileobj(f.file, out, 1024 * 1024)
        part.rename(target)
        saved.append({"name": target.name, "size": target.stat().st_size})
    return {"saved": saved, "refused": refused, "folder": str(folder)}


class Start(BaseModel):
    kind: str


@router.post("/run")
def start(request: Request, body: Start) -> dict:
    if body.kind not in COMMANDS:
        raise HTTPException(422, "Unknown kind of run")
    try:
        request.app.state.jobs.start(body.kind)
    except Busy as exc:
        raise HTTPException(409, str(exc)) from None
    return {"started": body.kind}


@router.post("/run/stop")
def stop(request: Request) -> dict:
    return {"stopping": request.app.state.jobs.stop()}


@router.get("/runs")
def runs(conn: Conn, limit: Limit = 20) -> dict:
    rows = db.rows(conn, "SELECT * FROM run ORDER BY started_at DESC, rowid DESC LIMIT ?", (limit,))
    return {"items": [{**r, "counts": loads(r["counts"], {}), "versions": loads(r["versions"], {})} for r in rows], "stages": [{"key": k, "label": v} for k, v in STAGES]}


@router.get("/runs/{run_id}/log")
def run_log(conn: Conn, run_id: str, after: int = 0, level: str | None = None, limit: Limit = 120) -> dict:
    where, args = "run_id=? AND id>?", [run_id, after]
    if level:
        where += " AND level=?"
        args.append(level)
    rows = db.rows(conn, f"SELECT * FROM (SELECT * FROM run_log WHERE {where} ORDER BY id DESC LIMIT ?) ORDER BY id", [*args, limit])
    return {"items": [{**r, "context": loads(r["context"], {})} for r in rows], "total": db.scalar(conn, "SELECT COUNT(*) FROM run_log WHERE run_id=?", (run_id,))}


@router.get("/estimate")
def estimate(conn: Conn, cfg: Config) -> dict:
    return {**extract.estimate(conn, cfg), "selected": cfg.ai_model}


# ───────────────────────────── review ─────────────────────────────

@router.get("/review")
def review_list(conn: Conn, kind: str | None = None, severity: str | None = None, status: str = "open", offset: Offset = 0, limit: Limit = 25) -> dict:
    where, args = "v.status=?", [status]
    for column, value in (("v.kind", kind), ("v.severity", severity)):
        if value:
            where += f" AND {column}=?"
            args.append(value)
    rows = db.rows(conn, f"SELECT v.* FROM review_item v WHERE {where} ORDER BY CASE v.severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, v.kind, v.created_at, v.id LIMIT ? OFFSET ?", [*args, limit, offset])
    for r in rows:
        r["detail"] = loads(r["detail"], {})
        if r["kind"] == "link":
            r["pair"] = records(conn, [r["detail"]["other_report"], r["subject_id"]])
        elif r["kind"] == "identity":
            choices = r["detail"].get("choices", [])
            shown = {x["id"]: x for x in records(conn, [i for i in (r["detail"].get("example"), *(c["example"] for c in choices)) if i])}
            r["who"] = {"about": shown.get(r["detail"].get("example")), "issue": r["detail"].get("issue") or None, "choices": [{**c, "record": shown.get(c["example"])} for c in choices]}
        elif r["kind"] == "duplicate":
            r["pair"] = db.rows(conn, "SELECT i.id, i.publication_date date, i.date_precision, i.word_count, f.filename, f.format FROM issue i JOIN source_file f ON f.id=i.file_id WHERE i.id IN (?,?)", (r["subject_id"], r["detail"]["other"]))
        elif r["subject_type"] == "record":
            r["record"] = next(iter(records(conn, [r["subject_id"]])), None)
        elif r["subject_type"] == "issue":
            r["issue"] = db.one(conn, "SELECT i.id, i.publication_date date, i.date_precision, f.filename, f.id file_id, f.format FROM issue i JOIN source_file f ON f.id=i.file_id WHERE i.id=?", (r["subject_id"],))
        elif r["subject_type"] == "episode":
            r["trade"] = db.one(conn, "SELECT id, symbol, direction, entry_date, first_seen_on, outcome FROM episode WHERE id=?", (r["subject_id"],))
            r["events"] = db.rows(conn, "SELECT v.type, v.price_text, v.date_text, v.event_date, v.record_id, r.published_on date, r.issue_id, r.id FROM episode_event e JOIN episode_event_source s ON s.episode_event_id=e.id JOIN trade_event v ON v.record_id=s.event_record_id JOIN record r ON r.id=v.record_id WHERE e.id=? ORDER BY r.published_on", (r["detail"].get("event"),)) if r["detail"].get("event") else []
    return {"total": db.scalar(conn, f"SELECT COUNT(*) FROM review_item v WHERE {where}", args), "offset": offset, "limit": limit, "items": rows, "kinds": {r["kind"]: r["n"] for r in conn.execute("SELECT kind, COUNT(*) n FROM review_item WHERE status=? GROUP BY 1 ORDER BY 2 DESC", (status,))}}


class Decision(BaseModel):
    action: str
    choice: str | None = None                       # the company meant, for "Which company?"
    reason: str = Field("", max_length=1000)


@router.post("/review/{item_id}")
def decide(conn: Writer, request: Request, item_id: str, body: Decision) -> dict:
    """Settles one open question, or takes the answer back. Answers are kept for every later run."""
    item = found(db.one(conn, "SELECT * FROM review_item WHERE id=?", (item_id,)), "question")
    detail, kind = loads(item["detail"], {}), item["kind"]
    reports = sorted((item["subject_id"], detail.get("other_report") or ""))
    issues = sorted((item["subject_id"], detail.get("other") or ""))
    changed = 0
    with db.transaction(conn):
        if body.action == "reopen":
            if kind == "link":
                changed = conn.execute("DELETE FROM link_decision WHERE report_id=? AND other_report_id=?", reports).rowcount
            elif kind == "duplicate":
                changed = conn.execute("DELETE FROM copy_decision WHERE issue_a=? AND issue_b=?", issues).rowcount
            elif kind == "identity":
                changed = companies.forget(conn, detail["symbol"], detail["name"], detail["issue"])
        elif body.action in ("same", "different") and kind == "link":
            changed = 1
            db.upsert(conn, "link_decision", {"report_id": reports[0], "other_report_id": reports[1], "decision": body.action, "reason": body.reason or None, "decided_at": now()}, key=("report_id", "other_report_id"))
        elif body.action in ("same_edition", "separate") and kind == "duplicate":
            changed = 1
            db.upsert(conn, "copy_decision", {"issue_a": issues[0], "issue_b": issues[1], "decision": body.action, "decided_at": now()}, key=("issue_a", "issue_b"))
        elif body.action in ("company", "own_company") and kind == "identity":
            if body.action == "company" and body.choice not in {c["id"] for c in detail["choices"]}:
                raise HTTPException(422, "That company is not one of the choices.")
            changed = 1
            _company(conn, detail["symbol"], detail["name"], detail["issue"], body.choice if body.action == "company" else None)
        elif body.action not in ("dismiss", "resolve"):
            raise HTTPException(422, "That decision does not fit this question.")
        status = {"reopen": "open", "dismiss": "dismissed"}.get(body.action, "resolved")
        conn.execute("UPDATE review_item SET status=?, resolution=?, closed_at=? WHERE id=?", (status, None if status == "open" else body.reason or body.action.replace("_", " "), None if status == "open" else now(), item_id))
    run = request.app.state.jobs.soon("process-without-ai" if kind == "duplicate" else "rebuild") if changed else None      # which issues are copies is decided before the rest
    return {"id": item_id, "status": status, "rebuild": run}


def _company(conn: sqlite3.Connection, symbol: str, name: str, issue: str, same_as: str | None) -> None:
    try:
        companies.decide(conn, symbol, name, issue, same_as)
    except ValueError as exc:
        raise HTTPException(409, f"{str(exc)[:1].upper()}{str(exc)[1:]}. Load the page again.") from None


class Same(BaseModel):
    other: str


@router.post("/stocks/{company_id}/same")
def same_company(conn: Writer, request: Request, company_id: str, body: Same) -> dict:
    """Joins two stocks that are one company, for example after a change of name and symbol."""
    c = found(db.one(conn, "SELECT id, symbol, name FROM company WHERE id=?", (company_id,)), "stock")
    if body.other == company_id:
        raise HTTPException(422, "That is the same entry.")
    _company(conn, c["symbol"], c["name"] or "", "", body.other)
    return {"rebuild": request.app.state.jobs.rebuild_soon()}


class Forget(BaseModel):
    symbol: str
    name: str
    issue_id: str = ""


@router.post("/stocks/forget")
def forget_company(conn: Writer, request: Request, body: Forget) -> dict:
    companies.forget(conn, body.symbol, body.name, body.issue_id)
    return {"rebuild": request.app.state.jobs.rebuild_soon()}


@router.post("/issues/{issue_id}/leave-out")
def leave_out(conn: Writer, cfg: Config, request: Request, issue_id: str) -> dict:
    """For a document that is no newsletter. It stays in the list of files and can be taken back."""
    i = found(db.one(conn, "SELECT id, file_id, text_hash, title, publication_date FROM issue WHERE id=?", (issue_id,)), "issue")
    with db.transaction(conn):
        db.upsert(conn, "left_out", {"file_id": i["file_id"], "text_hash": i["text_hash"] or "", "title": i["title"], "published_on": i["publication_date"], "decided_at": now()}, key=("file_id", "text_hash"))
        conn.execute("UPDATE source_file SET status_reason='left out by you' WHERE id IN (SELECT file_id FROM page WHERE issue_id=?) AND (SELECT COUNT(*) FROM issue WHERE file_id=source_file.id AND id != ?)=0", (issue_id, issue_id))
        conn.execute("DELETE FROM review_item WHERE subject_id=? OR subject_id IN (SELECT id FROM record WHERE issue_id=?)", (issue_id, issue_id))
        conn.execute("DELETE FROM issue WHERE id=?", (issue_id,))
    shutil.rmtree(cfg.asset_dir / issue_id, ignore_errors=True)
    return {"rebuild": request.app.state.jobs.soon("process-without-ai")}


class TakeBack(BaseModel):
    file_id: str
    text_hash: str


@router.post("/issues/take-back")
def take_back(conn: Writer, request: Request, body: TakeBack) -> dict:
    with db.transaction(conn):
        conn.execute("DELETE FROM left_out WHERE file_id=? AND text_hash=?", (body.file_id, body.text_hash))
        conn.execute("DELETE FROM checkpoint WHERE stage='parse' AND unit_id=?", (body.file_id,))          # the next run reads the file again
    return {"rebuild": request.app.state.jobs.soon("process-without-ai")}


class Change(BaseModel):
    target_type: str
    target_id: str
    field: str
    value: Any = None
    reason: str = Field(min_length=1, max_length=1000)


@router.get("/corrections/fields")
def fields() -> dict:
    """What may be corrected, with the allowed values where a field has a fixed set."""
    from pathlib import Path as P
    sql = (P(corrections.__file__).parents[1] / "schema.sql").read_text()
    choices: dict[str, dict[str, list[str]]] = {}
    for table, names in corrections.EDITABLE.items():
        body = re.search(rf"CREATE TABLE IF NOT EXISTS {table} \((.*?)\n\);", sql, re.S)
        for name in names:
            m = re.search(rf"^\s+{name}\s[^\n]*?CHECK \({name} IN \((.*?)\)\)", body[1], re.M)
            choices.setdefault(table, {})[name] = re.findall(r"'([^']*)'", m[1]) if m else []
    return {"fields": {t: {k: v[k] for k in sorted(v)} for t, v in choices.items()}}


@router.post("/corrections")
def correct(conn: Writer, request: Request, body: Change) -> dict:
    try:
        row = corrections.make(conn, body.target_type, body.target_id, body.field, body.value, body.reason)
    except corrections.CorrectionError as exc:
        raise HTTPException(422, str(exc)[:1].upper() + str(exc)[1:] + ".") from None
    return {**row, "rebuild": request.app.state.jobs.rebuild_soon()}


@router.post("/corrections/{correction_id}/undo")
def undo(conn: Writer, request: Request, correction_id: str) -> dict:
    try:
        corrections.undo(conn, correction_id)
    except corrections.CorrectionError as exc:
        raise HTTPException(422, str(exc)[:1].upper() + str(exc)[1:] + ".") from None
    return {"id": correction_id, "rebuild": request.app.state.jobs.rebuild_soon()}


@router.get("/corrections")
def correction_list(conn: Conn, offset: Offset = 0, limit: Limit = 50) -> dict:
    rows = db.rows(conn, "SELECT c.*, r.headline, r.type, r.issue_id, i.publication_date date FROM correction c LEFT JOIN record r ON r.id=c.target_id AND c.target_type='record' LEFT JOIN issue i ON i.id=COALESCE(r.issue_id, CASE WHEN c.target_type='issue' THEN c.target_id END) ORDER BY c.created_at DESC, c.id LIMIT ? OFFSET ?", (limit, offset))
    return {"total": db.scalar(conn, "SELECT COUNT(*) FROM correction"), "offset": offset, "limit": limit, "items": [{**r, "old_value": loads(r["old_value"]), "new_value": loads(r["new_value"])} for r in rows],
            "left_out": db.rows(conn, "SELECT l.*, f.path FROM left_out l JOIN source_file f ON f.id=l.file_id ORDER BY l.decided_at DESC"),
            "companies": db.rows(conn, "SELECT d.*, i.publication_date date FROM company_decision d LEFT JOIN issue i ON i.id=d.issue_id ORDER BY d.decided_at DESC")}
