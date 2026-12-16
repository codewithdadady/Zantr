"""Search, the knowledge graph and Ask Dan Zanger Archive."""

from __future__ import annotations

import os
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from .. import db
from ..ai import provider
from ..graph import build as graph
from ..search import ask, find
from ..util import dumps, loads, normalise, now, stable_id
from .common import Config, Conn, Limit, Offset, Span, Writer, cites_by_id, found, marks, records

router = APIRouter()


@router.get("/search")
def search(conn: Conn, span: Span, q: str = "", mode: str = "all", symbol: str | None = None, term: str | None = None, kind: str | None = None, issue: str | None = None, order: str = "best", offset: Offset = 0, limit: Limit = 20) -> dict:
    if len(q) > 600:
        raise HTTPException(422, "That search is too long.")
    if mode not in ("all", "words", "exact"):
        raise HTTPException(422, "Unknown kind of search")
    where = find.Where(span.start, span.end, symbol, term, kind, issue)
    out = find.passages(conn, q, where, mode=mode, limit=limit, offset=offset, order=order)
    ids = [h["id"] for h in out["hits"]]
    linked: dict[str, list[dict]] = {}
    for r in conn.execute(f"SELECT DISTINCT c.passage_id p, r.id, r.type, r.headline FROM citation c JOIN record r ON r.id=c.record_id WHERE r.status='active' AND r.type != 'trade_event' AND c.passage_id IN ({marks(ids)})", ids):
        linked.setdefault(r["p"], []).append({"id": r["id"], "type": r["type"], "headline": r["headline"]})
    for h in out["hits"]:
        h["records"] = linked.get(h["id"], [])[:4]
        h.pop("norm_hash", None)
    out["things"] = suggest(conn, q)["items"][:8] if q.strip() and offset == 0 else []
    matches = records(conn, [r["id"] for r in find.records(conn, q, start=span.start, end=span.end, types=("trade_report", "mention", "market_note", "note"), limit=30)]) if q.strip() and offset == 0 else []
    once: dict[str, dict] = {}
    for m in matches:
        once.setdefault(normalise(m["cites"][0]["quote"] if m["cites"] else m["headline"]), m)
    out["found_records"] = list(once.values())[:6]
    return out


@router.get("/suggest")
def suggest(conn: Conn, q: str = "") -> dict:
    """Jump straight to a stock, a topic or an issue by name or date."""
    text = q.strip()
    if not text:
        return {"items": []}
    like, start = f"%{text}%", f"{text}%"
    items = [{"type": "stock", "id": r["id"], "label": r["symbol"] or r["name"], "detail": r["name"] if r["symbol"] else None} for r in conn.execute("SELECT id, symbol, name FROM company WHERE symbol LIKE ? OR name LIKE ? ORDER BY symbol=? DESC, length(symbol) LIMIT 6", (start, like, text.upper()))]
    items += [{"type": "topic", "id": r["id"], "label": r["name"], "detail": r["kind"]} for r in conn.execute("SELECT t.id, t.name, t.kind FROM term t WHERE t.name LIKE ? AND (EXISTS(SELECT 1 FROM record_term x WHERE x.term_id=t.id) OR EXISTS(SELECT 1 FROM passage_tag y WHERE y.term_id=t.id)) ORDER BY t.name LIKE ? DESC, length(t.name) LIMIT 6", (like, start))]
    if text[:1].isdigit():
        items += [{"type": "issue", "id": r["id"], "label": r["publication_date"], "detail": r["title"]} for r in conn.execute("SELECT id, publication_date, title FROM issue WHERE publication_date LIKE ? AND id=edition_group ORDER BY publication_date LIMIT 6", (start,))]
    return {"items": items}


# ───────────────────────────── knowledge graph ─────────────────────────────

NODE_TYPES = ("issue", "company", "term", "episode", "principle", "chart", "note", "market_note", "mention", "trade_report")


@router.get("/graph")
def neighbourhood(conn: Conn, type: str, id: str, types: str = "", relations: str = "", bases: str = "", limit: Annotated[int, Query(ge=6, le=90)] = 36) -> dict:
    if type not in NODE_TYPES:
        raise HTTPException(422, "Unknown kind of thing")
    pick = lambda text: {x for x in text.split(",") if x} or None                      # noqa: E731
    out = found(graph.neighbourhood(conn, type, id, limit=limit, types=pick(types), relations=pick(relations), bases=pick(bases)), "item")
    evidence = cites_by_id(conn, [x["citation_id"] for x in out["links"]])
    for x in out["links"]:
        x["cite"] = evidence.get(x.pop("citation_id"))
    return out


@router.get("/graph/start")
def graph_start(conn: Conn) -> dict:
    """Good places to begin: the best connected setups, rules, stocks, markets and trades."""
    out = []
    for title, kind, extra in (("Setups", "term", "AND t.kind='setup'"), ("Markets", "term", "AND t.kind='regime'"), ("Cash and mind", "term", "AND t.kind IN ('cash','psychology')")):
        rows = db.rows(conn, f"SELECT g.dst_id id, t.name label, COUNT(*) n FROM edge g JOIN term t ON t.id=g.dst_id WHERE g.dst_type='term' {extra} GROUP BY 1 ORDER BY n DESC LIMIT 6")
        out.append({"title": title, "items": [{"type": kind, **r} for r in rows]})
    out.append({"title": "Stocks", "items": [{"type": "company", **r} for r in db.rows(conn, "SELECT g.dst_id id, c.symbol label, COUNT(*) n FROM edge g JOIN company c ON c.id=g.dst_id WHERE g.dst_type='company' GROUP BY 1 ORDER BY n DESC LIMIT 6")]})
    out.append({"title": "Rules", "items": [{"type": "principle", **r} for r in db.rows(conn, "SELECT p.id, p.statement label, COUNT(*) n FROM principle p JOIN principle_member m ON m.principle_id=p.id GROUP BY 1 ORDER BY n DESC LIMIT 4")]})
    out.append({"title": "Trades", "items": [{"type": "episode", **r} for r in db.rows(conn, "SELECT e.id, e.symbol || ' ' || COALESCE(substr(e.entry_date,1,4), substr(e.first_seen_on,1,4), '') label, COUNT(*) n FROM edge g JOIN episode e ON e.id=g.src_id AND g.src_type='episode' GROUP BY 1 ORDER BY n DESC LIMIT 6")]})
    return {"groups": [g for g in out if g["items"]], "connections": db.scalar(conn, "SELECT COUNT(*) FROM edge"), "by_basis": {r["basis"]: r["n"] for r in conn.execute("SELECT basis, COUNT(*) n FROM edge GROUP BY 1")}, "relations": graph.RELATIONS}


@router.get("/records/{record_id}")
def record(conn: Conn, record_id: str) -> dict:
    """One extracted record with its history: what was read, what a person changed, and what it feeds."""
    r = found(next(iter(records(conn, [record_id])), None), "record")
    full = db.one(conn, "SELECT r.raw, r.pass, r.created_at, r.updated_at, r.held_reason, x.model, x.provider, x.prompt_version FROM record r LEFT JOIN extraction x ON x.id=r.extraction_id WHERE r.id=?", (record_id,))
    events = db.rows(conn, "SELECT v.*, q.status, q.held_reason FROM trade_event v JOIN record q ON q.id=v.record_id WHERE v.report_id=? ORDER BY v.seq", (record_id,)) if r["type"] == "trade_report" else [db.one(conn, "SELECT * FROM trade_event WHERE record_id=?", (record_id,))] if r["type"] == "trade_event" else []
    used = db.rows(conn, "SELECT DISTINCT e.id, e.symbol, e.entry_date, e.first_seen_on, e.outcome FROM episode e WHERE e.id IN (SELECT episode_id FROM episode_report WHERE report_id=?) OR e.id IN (SELECT v.episode_id FROM episode_event v JOIN episode_event_source s ON s.episode_event_id=v.id WHERE s.event_record_id=?)", (record_id, record_id))
    return {**r, **full, "raw": loads(full["raw"]), "events": events, "trades": used, "corrections": db.rows(conn, "SELECT * FROM correction WHERE target_type='record' AND target_id=? ORDER BY created_at DESC", (record_id,)),
            "rules": db.rows(conn, "SELECT p.id, p.statement, m.relation FROM principle_member m JOIN principle p ON p.id=m.principle_id WHERE m.record_id=?", (record_id,))}


# ───────────────────────────── Ask ─────────────────────────────

class Question(BaseModel):
    question: str = Field(min_length=3, max_length=1200)
    thread_id: str | None = None
    filters: dict[str, str | None] = {}


def _filters(raw: dict) -> dict:
    from .common import _iso
    out = {k: v for k, v in raw.items() if k in ("start", "end", "symbol", "term") and v}
    if "start" in out:
        out["start"] = _iso(out["start"], False)
    if "end" in out:
        out["end"] = _iso(out["end"], True)
    return out


@router.post("/ask")
def gather(conn: Writer, cfg: Config, body: Question) -> dict:
    """Step one, always available: read the question and collect evidence and exact counts. No AI is involved."""
    thread = body.thread_id and db.one(conn, "SELECT * FROM ask_thread WHERE id=?", (body.thread_id,))
    _, previous = ask.earlier_turns(conn, thread["id"]) if thread else ([], None)
    found_ = ask.gather(conn, body.question, filters=_filters(body.filters), previous=previous)
    status = provider.get(cfg).answering()
    with db.transaction(conn):
        if not thread:
            thread = {"id": stable_id("thr", now(), body.question, os.urandom(8).hex()), "title": body.question.strip()[:120], "created_at": now(), "updated_at": now()}
            db.upsert(conn, "ask_thread", thread)
        conn.execute("UPDATE ask_thread SET updated_at=? WHERE id=?", (now(), thread["id"]))
        stamp = stable_id("msg", thread["id"], now(), body.question, os.urandom(8).hex())
        conn.execute("INSERT INTO ask_message(id, thread_id, role, body, created_at) VALUES (?,?,?,?,?)", (f"{stamp}q", thread["id"], "reader", dumps({"text": body.question, "filters": body.filters}), now()))
        conn.execute("INSERT INTO ask_message(id, thread_id, role, body, created_at) VALUES (?,?,?,?,?)", (f"{stamp}a", thread["id"], "archive", dumps({"found": found_, "answer": None}), now()))
    return {"thread_id": thread["id"], "message_id": f"{stamp}a", "found": found_, "ai": {**status, "sends_data": provider.get(cfg).sends_data_out}}


@router.post("/ask/{message_id}/compose")
def compose(conn: Writer, cfg: Config, message_id: str) -> dict:
    """Step two, only with AI: write the answer from that evidence, then drop every sentence that cannot be verified."""
    m = found(db.one(conn, "SELECT * FROM ask_message WHERE id=? AND role='archive'", (message_id,)), "question")
    body = loads(m["body"])
    if body.get("answer"):
        return body["answer"]
    earlier, _ = ask.earlier_turns(conn, m["thread_id"])
    question = db.one(conn, "SELECT body FROM ask_message WHERE id=?", (message_id[:-1] + "q",))
    text = loads(question["body"])["text"]
    try:
        answer = ask.compose(cfg, body["found"], text, [e for e in earlier if e["question"] != text and e["answer"]])
    except provider.AiUnavailable as exc:
        raise HTTPException(503, str(exc)) from None
    except provider.AiError as exc:
        raise HTTPException(502, f"The answer could not be written: {exc}. The evidence below still stands.") from None
    conn.execute("UPDATE ask_message SET body=? WHERE id=?", (dumps({**body, "answer": answer}), message_id))
    return answer


@router.get("/ask/threads")
def threads(conn: Conn, limit: Limit = 40) -> dict:
    return {"items": db.rows(conn, "SELECT t.*, (SELECT COUNT(*) FROM ask_message m WHERE m.thread_id=t.id AND m.role='reader') questions FROM ask_thread t ORDER BY updated_at DESC LIMIT ?", (limit,))}


@router.get("/ask/threads/{thread_id}")
def thread(conn: Conn, thread_id: str) -> dict:
    t = found(db.one(conn, "SELECT * FROM ask_thread WHERE id=?", (thread_id,)), "conversation")
    rows = db.rows(conn, "SELECT id, role, body, created_at FROM ask_message WHERE thread_id=? ORDER BY rowid", (thread_id,))
    return {**t, "messages": [{**r, "body": loads(r["body"])} for r in rows]}


@router.post("/ask/threads/{thread_id}/delete")
def delete_thread(conn: Writer, thread_id: str) -> dict:
    conn.execute("DELETE FROM ask_thread WHERE id=?", (thread_id,))
    return {"deleted": thread_id}
