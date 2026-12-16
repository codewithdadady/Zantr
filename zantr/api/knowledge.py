"""His method, mind, market views, cash rules, lessons, stocks, and how all of it changed over the years."""

from __future__ import annotations

import math
import re
import sqlite3
from collections import Counter, defaultdict
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from .. import db
from ..analytics import performance
from ..pipeline import principles
from ..util import loads
from .common import (
    Conn,
    Limit,
    Offset,
    Period,
    Span,
    cites,
    cites_by_id,
    found,
    marks,
    page_of,
    period,
    records,
)
from .trades import QUESTIONS, brief

router = APIRouter()
MAIN_CITE = "(SELECT id FROM citation WHERE record_id=r.id ORDER BY passage_id IS NULL, field IS NOT NULL, id LIMIT 1)"
SAME_WORDS = "lower(replace(replace(c.quote, char(10), ' '), char(8217), char(39)))"
TOPIC_KINDS = ("setup", "method", "indicator", "regime", "market_topic", "psychology", "cash", "lesson", "decision", "sector", "industry", "theme")


# ───────────────────────────── topics ─────────────────────────────

def _topics(conn: sqlite3.Connection, span: Period, kinds: list[str]) -> list[dict]:
    """Every topic with evidence. Issues count once, and wording matches are kept apart from records that were read."""
    inside, args = span.sql("i.publication_date")
    ids = marks(kinds)
    out: dict[str, dict] = {r["id"]: {**r, "issues": 0, "records": 0, "wording": 0, "trades": 0, "wins": 0, "losses": 0, "first": None, "last": None, "years": {}} for r in db.rows(conn, f"SELECT id, kind, name, origin, sort FROM term WHERE kind IN ({ids})", kinds)}
    for r in conn.execute(f"SELECT rt.term_id t, COUNT(DISTINCT r.id) n, COUNT(DISTINCT i.edition_group) g, MIN(i.publication_date) a, MAX(i.publication_date) b FROM record_term rt JOIN term t ON t.id=rt.term_id JOIN record r ON r.id=rt.record_id JOIN issue i ON i.id=r.issue_id WHERE r.status='active' AND t.kind IN ({ids}){inside} GROUP BY 1", [*kinds, *args]):
        out[r["t"]].update(records=r["n"], issues=r["g"], first=r["a"], last=r["b"])
    for r in conn.execute(f"SELECT t.id t, COUNT(DISTINCT i.edition_group) g FROM passage_tag x JOIN term t ON t.id=x.term_id JOIN passage p ON p.id=x.passage_id JOIN issue i ON i.id=p.issue_id WHERE p.boilerplate=0 AND t.kind IN ({ids}){inside} GROUP BY 1", [*kinds, *args]):
        out[r["t"]]["wording"] = r["g"]
    for r in conn.execute(f"SELECT rt.term_id t, substr(i.publication_date,1,4) y, COUNT(DISTINCT i.edition_group) g FROM record_term rt JOIN term t ON t.id=rt.term_id JOIN record r ON r.id=rt.record_id JOIN issue i ON i.id=r.issue_id WHERE r.status='active' AND i.publication_date IS NOT NULL AND t.kind IN ({ids}){inside} GROUP BY 1,2", [*kinds, *args]):
        out[r["t"]]["years"][r["y"]] = r["g"]
    named = [k for k, t in out.items() if t["wording"]]             # the years in which he uses the words, also where no note was made of it
    for r in conn.execute(f"SELECT x.term_id t, substr(i.publication_date,1,4) y, COUNT(DISTINCT i.edition_group) g FROM passage_tag x JOIN passage p ON p.id=x.passage_id JOIN issue i ON i.id=p.issue_id WHERE p.boilerplate=0 AND i.publication_date IS NOT NULL AND x.term_id IN ({marks(named)}){inside} GROUP BY 1,2", [*named, *args]):
        out[r["t"]]["years"][r["y"]] = max(r["g"], out[r["t"]]["years"].get(r["y"], 0))
    when, more = span.sql("COALESCE(e.entry_date, e.first_seen_on)")
    for r in conn.execute(f"SELECT et.term_id t, COUNT(DISTINCT e.id) n, COUNT(DISTINCT CASE e.outcome WHEN 'win' THEN e.id END) w, COUNT(DISTINCT CASE e.outcome WHEN 'loss' THEN e.id END) l FROM episode_term et JOIN term t ON t.id=et.term_id JOIN episode e ON e.id=et.episode_id "
                          f"WHERE t.kind IN ({ids}) AND (t.kind != 'regime' OR et.basis='market_context'){when} GROUP BY 1", [*kinds, *more]):
        out[r["t"]].update(trades=r["n"], wins=r["w"], losses=r["l"])
    return sorted(out.values(), key=lambda t: (-t["issues"], -t["wording"], t["sort"], t["name"]))


@router.get("/topics")
def topics(conn: Conn, span: Span, kind: Annotated[str, Query()] = "setup,method,indicator") -> dict:
    kinds = [k for k in kind.split(",") if k in TOPIC_KINDS]
    if not kinds:
        raise HTTPException(422, "Unknown kind of topic")
    rows = _topics(conn, span, kinds)
    lead = _lead_quotes(conn, [t["id"] for t in rows if t["records"]], span)
    return {"items": [{**t, "lead": lead.get(t["id"])} for t in rows if t["records"] or t["wording"]], "not_found": [{"id": t["id"], "name": t["name"], "kind": t["kind"]} for t in rows if not t["records"] and not t["wording"]],
            "issues": db.scalar(conn, f"SELECT COUNT(DISTINCT edition_group) FROM issue i WHERE 1=1{span.sql('i.publication_date')[0]}", span.sql("i.publication_date")[1])}


def _lead_quotes(conn: sqlite3.Connection, term_ids: list[str], span: Period) -> dict[str, dict]:
    """For each topic, the passage that says most: core notes before others, definitions and rules before remarks."""
    inside, args = span.sql("r.published_on")
    best: dict[str, tuple] = {}
    rows = conn.execute(f"SELECT rt.term_id t, r.id, r.published_on, n.kind, json_extract(n.detail,'$.importance') imp, length(n.statement) size, rt.basis FROM record_term rt JOIN record r ON r.id=rt.record_id JOIN note n ON n.record_id=r.id WHERE r.status='active' AND n.speaker='dan' AND rt.term_id IN ({marks(term_ids)}){inside}", [*term_ids, *args])
    rank = {"definition": 0, "rule": 1, "criteria": 1, "advice": 2, "warning": 2, "lesson": 2, "trigger": 2, "stop": 2}
    for r in rows:
        key = ({"core": 0, "useful": 1}.get(r["imp"], 2), rank.get(r["kind"], 3), r["basis"] != "his_term", -(r["size"] or 0), r["published_on"] or "")
        if r["t"] not in best or key < best[r["t"]][0]:
            best[r["t"]] = (key, r["id"])
    evidence = cites(conn, [v[1] for v in best.values()])
    return {t: {"record_id": rid, **evidence[rid][0]} for t, (_, rid) in best.items() if evidence.get(rid)}


FACETS = [("definition", "What he means by it"), ("criteria", "What he looks for"), ("trigger", "When he acts"), ("stop", "Where he puts the stop"), ("sizing", "How much he buys"), ("management", "How he handles it"), ("rule", "His rules"), ("tip", "Tips"),
          ("failure_sign", "What tells him it failed"), ("warning", "What he warns about"), ("exception", "Exceptions"), ("reentry", "What brings him back"), ("advice", "His advice"), ("lesson", "Lessons"), ("action", "What he did"), ("rationale", "His reasoning"),
          ("experience", "His own experience"), ("reflection", "Looking back"), ("rant", "Rants"), ("opinion", "Opinions"), ("quotation", "Other people he quotes"), ("observation", "Observations")]


@router.get("/topics/{term_id}")
def topic(conn: Conn, span: Span, term_id: str) -> dict:
    t = found(db.one(conn, "SELECT * FROM term WHERE id=?", (term_id,)), "topic")
    numbers = next(x for x in _topics(conn, span, [t["kind"]]) if x["id"] == term_id)
    inside, args = span.sql("r.published_on")
    rows = db.rows(conn, f"SELECT r.id, n.kind, n.speaker FROM record r JOIN record_term rt ON rt.record_id=r.id JOIN note n ON n.record_id=r.id WHERE rt.term_id=? AND r.status='active'{inside} ORDER BY COALESCE(json_extract(n.detail,'$.importance')='core',0) DESC, COALESCE(r.published_on,'9999'), r.id", [term_id, *args])
    shown = {r["id"]: r for r in records(conn, [r["id"] for r in rows][:400])}
    groups = []
    for kind, label in FACETS:
        members = [shown[r["id"]] for r in rows if r["id"] in shown and (r["kind"] == kind or (kind == "quotation" and r["speaker"] == "other"))and not (kind != "quotation" and r["speaker"] == "other")]
        if members:
            groups.append({"kind": kind, "label": label, "total": len(members), "items": _distinct(members)})
    market_ids = [r["id"] for r in conn.execute(f"SELECT r.id FROM record r JOIN record_term rt ON rt.record_id=r.id WHERE rt.term_id=? AND r.status='active' AND r.type='market_note'{inside} ORDER BY r.published_on DESC LIMIT 12", [term_id, *args])]
    idea_ids = [r["id"] for r in conn.execute(f"SELECT r.id FROM record r JOIN record_term rt ON rt.record_id=r.id JOIN trade_report x ON x.record_id=r.id WHERE rt.term_id=? AND r.status='active' AND x.classification NOT IN ('executed','retrospective'){inside} ORDER BY r.published_on DESC LIMIT 12", [term_id, *args])]
    out = {**t, **{k: numbers[k] for k in ("issues", "records", "wording", "trades", "wins", "losses", "first", "last", "years")}, "groups": groups, "market": records(conn, market_ids), "ideas": records(conn, idea_ids),
           "missing": [label for kind, label in FACETS[:9] if not any(g["kind"] == kind for g in groups)] if t["kind"] in ("setup", "method", "indicator") else []}
    if t["kind"] in ("setup", "sector", "industry", "regime"):
        f = performance.Filters(start=span.start, end=span.end, **{t["kind"]: term_id})
        trades = performance.load(conn, f)
        stats = performance.stats(trades, f)
        out["performance"] = {"counts": performance.counts(conn, trades, f), "stats": {k: stats[k] for k in ("win_rate", "average_win_pct", "average_loss_pct", "expectancy_pct", "expectancy_r", "median_holding")}}
        out["examples"] = {o: [brief(x) for x in trades if x.row["outcome"] == o][:12] for o in ("win", "loss", "breakeven", "unknown")}
    if t["kind"] in ("method", "psychology", "cash", "indicator", "decision", "market_topic"):
        linked = [r["e"] for r in conn.execute("SELECT DISTINCT g.dst_id e FROM edge g JOIN record_term rt ON rt.record_id=g.src_id WHERE g.rel='illustrated_by' AND rt.term_id=? LIMIT 12", (term_id,))]
        everyone = {x.id: x for x in performance.load(conn)} if linked else {}
        out["linked_trades"] = [brief(everyone[e]) for e in linked if e in everyone]
    out["rules"] = [_principle_row(conn, p) for p in db.rows(conn, "SELECT p.*, t.name topic FROM principle p LEFT JOIN term t ON t.id=p.category_id WHERE p.category_id=?", (term_id,))]
    out["related"] = db.rows(conn, "SELECT t.id, t.name, t.kind, COUNT(DISTINCT a.record_id) n FROM record_term a JOIN record_term b ON b.record_id=a.record_id AND b.term_id != a.term_id JOIN term t ON t.id=b.term_id JOIN record r ON r.id=a.record_id "
                                   "WHERE a.term_id=? AND r.status='active' AND t.kind NOT IN ('sector','industry') GROUP BY t.id ORDER BY n DESC LIMIT 10", (term_id,))
    summary = db.one(conn, "SELECT body, model, stale, created_at FROM synthesis WHERE subject_type='term' AND subject_id=?", (term_id,))
    if summary:
        out["summary"] = {**loads(summary["body"]), "model": summary["model"], "stale": bool(summary["stale"]), "created_at": summary["created_at"]}
    out["charts"] = db.rows(conn, "SELECT DISTINCT a.id, a.issue_id, i.publication_date date, p.text caption, c.symbol FROM chart_asset a JOIN issue i ON i.id=a.issue_id LEFT JOIN passage p ON p.id=a.caption_id LEFT JOIN company c ON c.id=a.company_id "
                                  "WHERE a.kind='chart' AND a.company_id IN (SELECT e.company_id FROM episode_term et JOIN episode e ON e.id=et.episode_id WHERE et.term_id=? AND i.publication_date BETWEEN date(COALESCE(e.entry_date,e.first_seen_on),'-60 days') AND COALESCE(e.exit_date,e.last_seen_on)) ORDER BY date LIMIT 9", (term_id,))
    out["study"] = {r["kind"]: r["n"] for r in conn.execute("SELECT kind, COUNT(*) n FROM learning_item WHERE status='active' AND topic_id=? GROUP BY 1", (term_id,))}
    return out


def _distinct(items: list[dict]) -> list[dict]:
    """The same sentence printed in several issues is one entry with all its dates."""
    seen: dict[str, dict] = {}
    for i in items:
        quote = (i["cites"][0]["quote"] if i["cites"] else i["statement"]).strip().lower()
        key = re.sub(r"\W+", " ", quote)
        if key in seen:
            seen[key]["also"].append({"date": i["date"], "issue_id": i["issue_id"], "record_id": i["id"], "passage_id": i["cites"][0]["passage_id"] if i["cites"] else None})
        else:
            seen[key] = {**i, "also": []}
    return list(seen.values())


# ───────────────────────────── notes of any kind ─────────────────────────────

IMPORTANCE = "CASE json_extract(n.detail,'$.importance') WHEN 'core' THEN 0 WHEN 'useful' THEN 1 ELSE 2 END"


@router.get("/notes")
def note_list(conn: Conn, span: Span, domain: str = "", kind: str = "", term: str | None = None, category: str | None = None, speaker: str | None = None, tense: str | None = None, importance: str | None = None, symbol: str | None = None,
              personal: bool = False, mistake: bool = False, q: str = "", sort: str = "importance", distinct: bool = True, offset: Offset = 0, limit: Limit = 30) -> dict:
    where, args = span.sql("r.published_on")
    for column, value in (("n.domain", domain), ("n.kind", kind)):
        if value:
            values = value.split(",")
            where += f" AND {column} IN ({marks(values)})"
            args += values
    for t in (term, category):
        if t:
            where += " AND r.id IN (SELECT record_id FROM record_term WHERE term_id=?)"
            args.append(t)
    for column, value in (("n.speaker", speaker), ("n.tense", tense), ("json_extract(n.detail,'$.importance')", importance)):
        if value:
            where += f" AND {column}=?"
            args.append(value)
    if symbol:
        where += " AND r.id IN (SELECT rc.record_id FROM record_company rc JOIN company k ON k.id=rc.company_id WHERE k.symbol=?)"
        args.append(symbol.upper())
    if personal:
        where += " AND json_extract(n.detail,'$.personal_experience')=1"
    if mistake:
        where += " AND json_extract(n.detail,'$.admits_mistake')=1"
    if q.strip():
        from ..search.find import _fts, parse
        expr = _fts(parse(q), any_word=False)
        if expr:
            where += " AND r.id IN (SELECT record_id FROM record_fts WHERE record_fts MATCH ?)"
            args.append(expr)
    # One sentence printed in several issues is one entry; the first time he wrote it stands for the rest. It is the same sentence when
    # it begins at the same place of the same paragraph (then the quotations may differ in length), or when the quotations are equal
    # (then the paragraphs may differ, as they do when a scan runs two of them together).
    base = f"""SELECT MIN(COALESCE(d,'9999') || '|' || id) first, g, COUNT(*) times, MIN(rank) rank FROM (
        SELECT id, d, rank, MIN(words) OVER (PARTITION BY place) g FROM (
            SELECT r.id id, r.published_on d, {IMPORTANCE} rank, COALESCE(p.norm_hash || ':' || c.char_start, r.id) place, COALESCE({SAME_WORDS}, r.id) words
            FROM note n JOIN record r ON r.id=n.record_id LEFT JOIN citation c ON c.id={MAIN_CITE} LEFT JOIN passage p ON p.id=c.passage_id WHERE r.status='active'{where})) GROUP BY g""" if distinct else \
        f"SELECT COALESCE(r.published_on,'9999') || '|' || r.id first, r.id g, 1 times, {IMPORTANCE} rank FROM note n JOIN record r ON r.id=n.record_id WHERE r.status='active'{where}"
    order = {"importance": "rank, times DESC, first", "recurrence": "times DESC, rank, first", "newest": "first DESC", "oldest": "first"}.get(sort, "rank, times DESC, first")
    total = db.scalar(conn, f"SELECT COUNT(*) FROM ({base})", args)
    picked = db.rows(conn, f"{base} ORDER BY {order} LIMIT ? OFFSET ?", [*args, limit, offset])
    ids = [p["first"].split("|", 1)[1] for p in picked]
    times = {i: p["times"] for i, p in zip(ids, picked, strict=True)}
    facets = {"kinds": Counter(), "domains": Counter()}
    for r in conn.execute(f"SELECT n.kind, n.domain, COUNT(*) n FROM note n JOIN record r ON r.id=n.record_id WHERE r.status='active'{where} GROUP BY 1,2", args):
        facets["kinds"][r["kind"]] += r["n"]
        facets["domains"][r["domain"]] += r["n"]
    return {"total": total, "offset": offset, "limit": limit, "items": [{**r, "times": times[r["id"]]} for r in records(conn, ids)], "facets": {k: dict(v.most_common()) for k, v in facets.items()}}


# ───────────────────────────── rules and lessons ─────────────────────────────

def _principle_row(conn: sqlite3.Connection, p: dict) -> dict:
    f = principles.facts(conn, p["id"])
    lead = next((m for m in f["members"] if m["quote"] and (p["basis"] != "his_words" or m["quote"] == p["statement"])), f["members"][0] if f["members"] else None)
    return {"id": p["id"], "statement": p["statement"], "basis": p["basis"], "made_by": p["made_by"], "topic_id": p["category_id"], "topic": p.get("topic"), "issues": f["issues"], "first": f["first"], "last": f["last"], "years": f["years"], "trades": len(f["trades"]),
            "relations": f["relations"], "importance": f["importance"], "importance_reason": f["importance_reason"], "support": f["support"], "repeats": len(f["repeats"]), "lead": {k: lead[k] for k in ("id", "quote", "passage_id", "issue_id", "published_on")} if lead else None}


@router.get("/principles")
def principle_list(conn: Conn, span: Span, sort: str = "recurrence", topic: str | None = None, q: str = "", offset: Offset = 0, limit: Limit = 40) -> dict:
    rows = [_principle_row(conn, p) for p in db.rows(conn, "SELECT p.*, t.name topic FROM principle p LEFT JOIN term t ON t.id=p.category_id")]
    if span.start or span.end:
        rows = [r for r in rows if r["first"] and (not span.end or r["first"] <= span.end) and (not span.start or r["last"] >= span.start)]
    topics_seen = Counter((r["topic_id"], r["topic"]) for r in rows if r["topic_id"])
    if topic:
        rows = [r for r in rows if r["topic_id"] == topic]
    if q.strip():
        rows = [r for r in rows if all(w in r["statement"].lower() for w in q.lower().split())]
    keys = {"recurrence": lambda r: (-r["issues"], r["first"] or ""), "support": lambda r: (-r["support"], -r["issues"]), "importance": lambda r: ({"core": 0, "useful": 1}.get(r["importance"], 2), -r["issues"]), "oldest": lambda r: r["first"] or "9999", "longest": lambda r: -len(r["years"])}
    rows.sort(key=keys.get(sort, keys["recurrence"]))
    return {"total": len(rows), "offset": offset, "limit": limit, "items": rows[offset:offset + limit], "topics": [{"id": i, "name": n, "n": c} for (i, n), c in topics_seen.most_common()],
            "how": {"recurrence": "Distinct issues that say it. One issue counts once, and copies of an edition count as one.", "support": "Issues that say it, plus two for every documented trade that illustrates it, minus statements that contradict it.",
                    "importance": "A judgement made when the note was read: core means it decides whether, when or how much he trades. The reason is shown with each rule.", "warning": "Saying something often shows that he believed it. It does not show that it works."}}


@router.get("/principles/{principle_id}")
def principle(conn: Conn, principle_id: str) -> dict:
    p = found(db.one(conn, "SELECT p.*, t.name topic FROM principle p LEFT JOIN term t ON t.id=p.category_id WHERE p.id=?", (principle_id,)), "rule")
    f = principles.facts(conn, principle_id)
    shown = {r["id"]: r for r in records(conn, [m["id"] for m in f["members"]])}
    members = [{**shown[m["id"]], "relation": m["relation"]} for m in f["members"] if m["id"] in shown]
    everyone = {t.id: t for t in performance.load(conn)} if f["trades"] else {}
    wording, last = [], None
    for m in members:                                                  # each time the wording changes
        quote = m["cites"][0]["quote"] if m["cites"] else m["statement"]
        key = re.sub(r"\W+", " ", quote.lower()).strip()
        if key not in {w["key"] for w in wording}:
            wording.append({"key": key, "quote": quote, "date": m["date"], "record_id": m["id"], "changed": last is not None})
        last = key
    return {**_principle_row(conn, p), "members": members, "repeat_issues": f["repeats"], "trade_examples": [brief(everyone[t["id"]]) for t in f["trades"] if t["id"] in everyone], "wording": [{k: v for k, v in w.items() if k != "key"} for w in wording]}


@router.get("/lessons")
def lesson_shelves(conn: Conn, span: Span) -> dict:
    """The library's shelves: every lesson category with what is on it."""
    rows = _topics(conn, span, ["lesson"])
    lead = _lead_quotes(conn, [t["id"] for t in rows if t["records"]], span)
    return {"items": [{**t, "lead": lead.get(t["id"])} for t in rows if t["records"]], "empty": [{"id": t["id"], "name": t["name"]} for t in rows if not t["records"]]}


# ───────────────────────────── decisions ─────────────────────────────

def _together(items: list[dict]) -> list[dict]:
    """One sentence about three stocks is one reason with three names, not three times the same."""
    out: list[dict] = []
    for r in items:
        same = next((o for o in out[-12:] if (o["question"], o["answer"], o["date"]) == (r["question"], r["answer"], r["date"]) and o["issue_id"] == r["issue_id"]), None)
        if same is None:
            out.append({**r, "others": []})
        elif r["symbol"] not in (same["symbol"], *(x["symbol"] for x in same["others"])):
            same["others"].append({"symbol": r["symbol"], "trade_id": r["trade_id"], "outcome": r["outcome"]})
    return out


@router.get("/decisions")
def decisions(conn: Conn, span: Span, question: str | None = None, symbol: str | None = None, basis: str | None = None, q: str = "", order: str = "desc", offset: Offset = 0, limit: Limit = 30) -> dict:
    """Reasons he gave for single decisions, each beside the trade it belongs to."""
    where, args = span.sql("r.published_on")
    if symbol:
        where += " AND t.symbol_text=?"
        args.append(symbol.upper())
    if basis:
        where += " AND w.basis=?"
        args.append(basis)
    if q.strip():
        for word in q.split()[:8]:
            where += " AND (w.answer LIKE ? OR c.quote LIKE ?)"
            args += [f"%{word}%"] * 2
    base = f"FROM trade_reason w JOIN trade_report t ON t.record_id=w.report_id JOIN record r ON r.id=w.report_id LEFT JOIN citation c ON c.id=w.citation_id WHERE r.status='active'{where}"
    counts = {r["question"]: r["n"] for r in conn.execute(f"SELECT w.question, COUNT(*) n {base} GROUP BY 1", args)}
    if question:
        base += " AND w.question=?"
        args.append(question)
    total = db.scalar(conn, f"SELECT COUNT(*) {base}", args)
    rows = db.rows(conn, f"SELECT w.id, w.question, w.answer, w.basis, w.citation_id, w.report_id, t.symbol_text symbol, t.classification, r.published_on date, r.issue_id, (SELECT episode_id FROM episode_report er WHERE er.report_id=w.report_id LIMIT 1) trade_id {base} ORDER BY r.published_on {'ASC' if order == 'asc' else 'DESC'}, w.id LIMIT ? OFFSET ?", [*args, limit, offset])
    where_from = cites_by_id(conn, [r["citation_id"] for r in rows])
    outcome = {r["id"]: r["outcome"] for r in conn.execute(f"SELECT id, outcome FROM episode WHERE id IN ({marks(rows)})", [r["trade_id"] for r in rows])}
    return {"total": total, "offset": offset, "limit": limit, "questions": [{"id": k, "label": v, "n": counts.get(k, 0)} for k, v in QUESTIONS.items()], "items": _together([{**r, "label": QUESTIONS[r["question"]], "cite": where_from.get(r["citation_id"]), "outcome": outcome.get(r["trade_id"])} for r in rows])}


# ───────────────────────────── the market ─────────────────────────────

STANCES = ("bullish", "bearish", "neutral", "mixed", "unknown")


MANY = 700                                         # more single readings than this cannot be told apart on a screen


def _by_month(conn: sqlite3.Connection, inside: str, args: list) -> list[dict]:
    """One line per month for a long period: how many of his readings were bullish or bearish, and what he said was invested."""
    return db.rows(conn, f"""SELECT substr(r.published_on,1,7) month, COUNT(*) n, SUM(m.stance='bullish') bull, SUM(m.stance='bearish') bear, SUM(m.exposure_low IS NOT NULL) stated, AVG(m.exposure_low) low, AVG(m.exposure_high) high, SUM(m.advises_cash) cash
        FROM market_note m JOIN record r ON r.id=m.record_id WHERE r.status='active' AND m.tense='contemporaneous' AND r.published_on IS NOT NULL{inside} GROUP BY 1 ORDER BY 1""", args)


@router.get("/market")
def market(conn: Conn, span: Span, tense: str | None = None, stance: str | None = None, regime: str | None = None, topic: str | None = None, posture: str | None = None, cash: bool = False, q: str = "", order: str = "desc", offset: Offset = 0, limit: Limit = 25) -> dict:
    where, args = span.sql("r.published_on")
    for column, value in (("m.tense", tense), ("m.stance", stance), ("m.posture", posture)):
        if value:
            where += f" AND {column}=?"
            args.append(value)
    for t in (regime, topic):
        if t:
            where += " AND r.id IN (SELECT record_id FROM record_term WHERE term_id=?)"
            args.append(t)
    if cash:
        where += " AND m.advises_cash=1"
    if q.strip():
        from ..search.find import _fts, parse
        expr = _fts(parse(q), any_word=False)
        if expr:
            where += " AND r.id IN (SELECT record_id FROM record_fts WHERE record_fts MATCH ?)"
            args.append(expr)
    base = f"SELECT r.id, r.published_on FROM market_note m JOIN record r ON r.id=m.record_id WHERE r.status='active'{where}"
    total, ids = page_of(conn, base, args, offset=offset, limit=limit, order=f"published_on {'ASC' if order == 'asc' else 'DESC'}, id")
    inside, more = span.sql("r.published_on")
    readings = db.rows(conn, f"SELECT r.id, r.published_on date, m.stance, m.posture, m.exposure_low low, m.exposure_high high, m.exposure_text text, m.advises_cash cash, r.issue_id, (SELECT group_concat(t.name, '|') FROM record_term rt JOIN term t ON t.id=rt.term_id WHERE rt.record_id=r.id AND t.kind='regime') regimes "
                             f"FROM market_note m JOIN record r ON r.id=m.record_id WHERE r.status='active' AND m.tense='contemporaneous' AND r.published_on IS NOT NULL{inside} ORDER BY r.published_on, r.id", more)
    level, l_args = span.sql("r.published_on")
    oscillator = db.rows(conn, f"SELECT r.published_on date, r.value, r.issue_id, r.passage_id, r.char_start a, r.char_end b FROM reading r JOIN issue i ON i.id=r.issue_id WHERE r.name='oscillator' AND i.id=i.edition_group AND r.published_on IS NOT NULL{level} ORDER BY r.published_on", l_args)
    when, w_args = span.sql("COALESCE(entry_date, first_seen_on)")
    trades = db.rows(conn, f"SELECT id, symbol, outcome, COALESCE(entry_date, first_seen_on) date, exit_date FROM episode WHERE 1=1{when} ORDER BY date", w_args)
    return {"total": total, "offset": offset, "limit": limit, "items": records(conn, ids), "readings": [{**r, "regimes": (r["regimes"] or "").split("|") if r["regimes"] else []} for r in readings] if len(readings) <= MANY else [], "months": _by_month(conn, inside, more) if len(readings) > MANY else [], "trades": trades, "oscillator": oscillator,
            "topics": [t for t in _topics(conn, span, ["regime", "market_topic"]) if t["records"]], "counts": {r["stance"]: r["n"] for r in conn.execute(f"SELECT m.stance, COUNT(*) n FROM market_note m JOIN record r ON r.id=m.record_id WHERE r.status='active'{inside} GROUP BY 1", more)},
            "tenses": {r["tense"]: r["n"] for r in conn.execute(f"SELECT m.tense, COUNT(*) n FROM market_note m JOIN record r ON r.id=m.record_id WHERE r.status='active'{inside} GROUP BY 1", more)}}


# ───────────────────────────── cash and survival ─────────────────────────────

@router.get("/cash")
def cash(conn: Conn, span: Span) -> dict:
    """What he advised, what he did, what worried him and what brought him back, kept apart."""
    inside, args = span.sql("r.published_on")
    groups = {}
    for key, kinds in (("advice", ("advice", "rule", "tip", "lesson")), ("actions", ("action", "experience")), ("warnings", ("warning", "rant", "failure_sign")), ("reentry", ("reentry", "trigger", "criteria")), ("views", ("opinion", "reflection", "observation", "definition", "rationale"))):
        ids = [r["id"] for r in conn.execute(f"SELECT r.id FROM note n JOIN record r ON r.id=n.record_id WHERE r.status='active' AND n.domain='cash' AND n.speaker != 'other' AND n.kind IN ({marks(kinds)}){inside} ORDER BY {IMPORTANCE}, r.published_on", [*kinds, *args])]
        groups[key] = {"total": len(ids), "items": _distinct(records(conn, ids[:150]))}
    exposures = db.rows(conn, f"SELECT r.id, r.published_on date, r.issue_id, m.exposure_low low, m.exposure_high high, m.exposure_text text, m.exposure_move move, m.stance, m.posture, m.advises_cash cash FROM market_note m JOIN record r ON r.id=m.record_id WHERE r.status='active' AND m.tense='contemporaneous' AND r.published_on IS NOT NULL{inside} ORDER BY r.published_on", args)
    # Signals he names, counted once per issue.
    signals: dict[str, set] = defaultdict(set)
    for r in conn.execute(f"SELECT s.value v, i.edition_group g FROM note n JOIN record r ON r.id=n.record_id JOIN issue i ON i.id=r.issue_id, json_each(n.detail, '$.signals') s WHERE r.status='active' AND n.domain='cash' AND n.kind != 'reentry'{inside}", args):
        signals[r["v"].strip().lower()].add(r["g"])
    when, w_args = span.sql("COALESCE(e.entry_date, e.first_seen_on)")
    by_market = performance.breakdown(performance.load(conn, performance.Filters(start=span.start, end=span.end)), "regime")
    failed = db.rows(conn, f"SELECT e.id, e.symbol, COALESCE(e.entry_date, e.first_seen_on) date, e.exit_date FROM episode e WHERE e.outcome='loss'{when} ORDER BY date", w_args)
    unknown = sum(x["low"] is None for x in exposures)
    return {"groups": groups, "exposures": exposures if len(exposures) <= MANY else [], "months": _by_month(conn, inside, args) if len(exposures) > MANY else [], "signals": sorted(({"signal": k, "issues": len(v)} for k, v in signals.items()), key=lambda s: -s["issues"])[:20], "by_market": by_market, "losses": failed,
            "known": len(exposures) - unknown, "unknown": unknown, "topics": [t for t in _topics(conn, span, ["cash"]) if t["records"] or t["wording"]],
            "note": "A week without a stated exposure is shown as unknown. It does not mean he was in cash, and it does not mean he was invested."}


# ───────────────────────────── evolution ─────────────────────────────

CHANGE = re.compile(r"\b(?:I used to|used to be|no longer|I(?:'ve| have) (?:changed|learned|stopped|started|come to)|these days|nowadays|not any ?more|I now|I have since|over the years I)\b", re.I)


def _profile(conn: sqlite3.Connection, span: Period) -> dict:
    inside, args = span.sql("i.publication_date")
    cover = db.one(conn, f"SELECT COUNT(DISTINCT i.edition_group) issues, COALESCE(SUM(CASE WHEN i.id=i.edition_group THEN i.word_count END),0) words, MIN(i.publication_date) first, MAX(i.publication_date) last, COUNT(DISTINCT substr(i.publication_date,1,7)) months FROM issue i WHERE 1=1{inside}", args)
    months = None
    if span.start and span.end:
        months = (int(span.end[:4]) - int(span.start[:4])) * 12 + int(span.end[5:7]) - int(span.start[5:7]) + 1
    f = performance.Filters(start=span.start, end=span.end)
    trades = performance.load(conn, f)
    stats = performance.stats(trades, f)
    stance = {r["stance"]: r["n"] for r in conn.execute(f"SELECT m.stance, COUNT(DISTINCT i.edition_group) n FROM market_note m JOIN record r ON r.id=m.record_id JOIN issue i ON i.id=r.issue_id WHERE r.status='active' AND m.tense='contemporaneous'{inside} GROUP BY 1", args)}
    exposure = [r["low"] for r in conn.execute(f"SELECT m.exposure_low low FROM market_note m JOIN record r ON r.id=m.record_id JOIN issue i ON i.id=r.issue_id WHERE r.status='active' AND m.exposure_low IS NOT NULL AND m.tense='contemporaneous'{inside}", args)]
    return {"start": span.start, "end": span.end, **cover, "months_in_period": months, "counts": performance.counts(conn, trades, f), "stats": {k: stats[k] for k in ("win_rate", "average_win_pct", "average_loss_pct", "expectancy_pct", "expectancy_r", "median_holding", "average_initial_risk")}, "stance": stance,
            "exposure": {"n": len(exposure), "median": sorted(exposure)[len(exposure) // 2] if exposure else None}}


def _verdict(a: int, na: int, b: int, nb: int, said_so: bool) -> tuple[str, str]:
    if said_so:
        return "documented", "He says himself that his view changed."
    if min(na, nb) < 8 or a + b < 4:
        return "insufficient", f"Too little to compare: {na} and {nb} issues, {a} and {b} of them on this topic."
    pa, pb, pool = a / na, b / nb, (a + b) / (na + nb)
    z = abs(pa - pb) / math.sqrt(max(1e-9, pool * (1 - pool) * (1 / na + 1 / nb)))
    if z >= 1.96 and abs(pa - pb) >= 0.1:
        return "apparent", "He writes about it clearly more often in one period. The market of the time could be the reason."
    return "similar", "No clear difference between the two periods."


@router.get("/evolution")
def evolution(conn: Conn, a_start: str, a_end: str, b_start: str, b_end: str) -> dict:
    a, b = period(a_start, a_end), period(b_start, b_end)
    left, right = _profile(conn, a), _profile(conn, b)
    kinds = ["setup", "method", "indicator", "psychology", "cash"]
    ta, tb = {t["id"]: t for t in _topics(conn, a, kinds)}, {t["id"]: t for t in _topics(conn, b, kinds)}
    rows = []
    for tid, x in ta.items():
        y = tb[tid]
        if not x["issues"] and not y["issues"]:
            continue
        rows.append({"id": tid, "name": x["name"], "kind": x["kind"], "a": x["issues"], "b": y["issues"], "share_a": x["issues"] / left["issues"] * 100 if left["issues"] else None, "share_b": y["issues"] / right["issues"] * 100 if right["issues"] else None})
    later = b if (b.start or "") >= (a.start or "") else a
    inside, args = later.sql("r.published_on")
    own: dict[str, str] = {}
    for r in conn.execute(f"SELECT rt.term_id t, c.quote, r.id FROM record_term rt JOIN record r ON r.id=rt.record_id JOIN note n ON n.record_id=r.id JOIN citation c ON c.record_id=r.id WHERE r.status='active' AND n.speaker='dan'{inside}", args):
        if CHANGE.search(r["quote"]):
            own.setdefault(r["t"], r["id"])
    for r in rows:
        r["verdict"], r["why"] = _verdict(r["a"], left["issues"], r["b"], right["issues"], r["id"] in own)
        r["own_words"] = own.get(r["id"])
    weight = {"documented": 0, "apparent": 1, "similar": 2, "insufficient": 3}
    rows.sort(key=lambda r: (weight[r["verdict"]], -abs((r["share_a"] or 0) - (r["share_b"] or 0)), -(r["a"] + r["b"])))
    top = [r["id"] for r in rows[:14]]
    qa, qb = _lead_quotes(conn, top, a), _lead_quotes(conn, top, b)
    for r in rows[:14]:
        r["quote_a"], r["quote_b"] = qa.get(r["id"]), qb.get(r["id"])
    return {"a": left, "b": right, "topics": rows, "own_words": {i: records(conn, [i])[0] for i in set(own.values())},
            "note": "Shares are the part of each period's issues that discuss a topic, so a period with more issues does not look busier. Missing months are listed, because a gap in the archive is not a change of mind."}


@router.get("/timeline")
def timeline(conn: Conn, span: Span) -> dict:
    """One row per year: what is in the archive, what he traded, how he saw the market, what he wrote about."""
    inside, args = span.sql("i.publication_date")
    years: dict[str, dict] = {}
    for r in db.rows(conn, f"SELECT substr(i.publication_date,1,4) year, COUNT(DISTINCT i.edition_group) issues, COUNT(DISTINCT substr(i.publication_date,1,7)) months, SUM(i.id=i.edition_group AND i.status NOT IN ('extracted','unreadable')) unread FROM issue i WHERE i.publication_date IS NOT NULL{inside} GROUP BY 1 ORDER BY 1", args):
        years[r["year"]] = {**r, "trades": 0, "win": 0, "loss": 0, "breakeven": 0, "unknown": 0, "ideas": 0, "stances": {}, "stocks": [], "topics": [], "quote": None, "cash_issues": 0}
    when, w_args = span.sql("COALESCE(entry_date, first_seen_on)")
    for r in conn.execute(f"SELECT substr(COALESCE(entry_date, first_seen_on),1,4) y, outcome, COUNT(*) n FROM episode WHERE COALESCE(entry_date, first_seen_on) IS NOT NULL{when} GROUP BY 1,2", w_args):
        if r["y"] in years:
            years[r["y"]][r["outcome"]] += r["n"]
            years[r["y"]]["trades"] += r["n"]
    for r in conn.execute(f"SELECT substr(i.publication_date,1,4) y, COUNT(*) n FROM trade_report t JOIN record r ON r.id=t.record_id JOIN issue i ON i.id=r.issue_id WHERE r.status='active' AND t.classification NOT IN ('executed','retrospective') AND i.publication_date IS NOT NULL{inside} GROUP BY 1", args):
        years[r["y"]]["ideas"] = r["n"]
    for r in conn.execute(f"SELECT substr(i.publication_date,1,4) y, m.stance, COUNT(DISTINCT i.edition_group) n, SUM(m.advises_cash) c FROM market_note m JOIN record r ON r.id=m.record_id JOIN issue i ON i.id=r.issue_id WHERE r.status='active' AND m.tense='contemporaneous' AND i.publication_date IS NOT NULL{inside} GROUP BY 1,2", args):
        years[r["y"]]["stances"][r["stance"]] = r["n"]
        years[r["y"]]["cash_issues"] += r["c"] or 0
    for r in conn.execute(f"SELECT substr(i.publication_date,1,4) y, k.id, k.symbol, COUNT(DISTINCT i.edition_group) n FROM record_company rc JOIN company k ON k.id=rc.company_id JOIN record r ON r.id=rc.record_id JOIN issue i ON i.id=r.issue_id WHERE r.status='active' AND i.publication_date IS NOT NULL{inside} GROUP BY 1,2 ORDER BY n DESC", args):
        if len(years[r["y"]]["stocks"]) < 5:
            years[r["y"]]["stocks"].append({"id": r["id"], "symbol": r["symbol"], "n": r["n"]})
    for r in conn.execute(f"SELECT substr(i.publication_date,1,4) y, t.id, t.name, t.kind, COUNT(DISTINCT i.edition_group) n FROM record_term rt JOIN term t ON t.id=rt.term_id JOIN record r ON r.id=rt.record_id JOIN issue i ON i.id=r.issue_id WHERE r.status='active' AND t.kind IN ('setup','method','psychology','cash') AND i.publication_date IS NOT NULL{inside} GROUP BY 1,2 ORDER BY n DESC", args):
        if len(years[r["y"]]["topics"]) < 5:
            years[r["y"]]["topics"].append({"id": r["id"], "name": r["name"], "kind": r["kind"], "n": r["n"]})
    used: set[str] = set()
    for r in conn.execute(f"SELECT substr(i.publication_date,1,4) y, r.id, p.norm_hash h FROM note n JOIN record r ON r.id=n.record_id JOIN issue i ON i.id=r.issue_id JOIN citation c ON c.record_id=r.id JOIN passage p ON p.id=c.passage_id JOIN page g ON g.id=p.page_id WHERE r.status='active' AND n.speaker='dan' AND g.text_method != 'ocr' AND i.publication_date IS NOT NULL AND length(c.quote) BETWEEN 40 AND 260{inside} ORDER BY {IMPORTANCE}, n.kind='rant' DESC, r.id", args):
        if years[r["y"]]["quote"] is None and r["h"] not in used:
            used.add(r["h"])
            years[r["y"]]["quote"] = r["id"]
    quotes = {q["id"]: q for q in records(conn, [y["quote"] for y in years.values() if y["quote"]])}
    all_years = range(int(min(years)), int(max(years)) + 1) if years else []
    written = {r[0]: r[1] for r in conn.execute("SELECT subject_id, json_extract(body,'$.headline') FROM synthesis WHERE subject_type='year'")}
    kinds = ["setup", "method", "psychology", "cash", "indicator"]
    found_topics = _topics(conn, span, kinds)
    heat = [t for t in found_topics if t["issues"]][:24] or [t for t in found_topics if t["wording"]][:24]
    return {"years": [{**years[str(y)], "quote": quotes.get(years[str(y)]["quote"]), "headline": written.get(str(y))} if str(y) in years else {"year": str(y), "issues": 0} for y in all_years], "heat": [{"id": t["id"], "name": t["name"], "kind": t["kind"], "years": t["years"]} for t in heat], "heat_by": "records" if any(t["issues"] for t in heat) else "wording"}


# ───────────────────────────── stocks, sectors, leadership ─────────────────────────────

@router.get("/stocks")
def stock_list(conn: Conn, span: Span, q: str = "", sector: str | None = None, traded: bool = False, sort: str = "shown", offset: Offset = 0, limit: Limit = 50) -> dict:
    inside, args = span.sql("r.published_on")
    when, w_args = span.sql("COALESCE(e.entry_date, e.first_seen_on)")
    rows = {r["id"]: {**r, "issues": 0, "mentions": 0, "ideas": 0, "reports": 0, "trades": 0, "wins": 0, "losses": 0, "unknown": 0, "best": None, "first": None, "last": None, "sectors": [], "charts": 0, "shown": 0} for r in db.rows(conn, "SELECT id, symbol, name, exchange, identity FROM company")}
    for r in conn.execute(f"SELECT rc.company_id k, COUNT(DISTINCT r.issue_id) g, SUM(r.type='mention') m, SUM(r.type='trade_report' AND t.classification NOT IN ('executed','retrospective')) i, SUM(r.type='trade_report' AND t.classification IN ('executed','retrospective')) x, MIN(r.published_on) a, MAX(r.published_on) b "
                          f"FROM record_company rc JOIN record r ON r.id=rc.record_id LEFT JOIN trade_report t ON t.record_id=r.id WHERE r.status='active' AND r.type != 'trade_event'{inside} GROUP BY 1", args):
        rows[r["k"]].update(issues=r["g"], mentions=r["m"] or 0, ideas=r["i"] or 0, reports=r["x"] or 0, first=r["a"], last=r["b"])
    for r in conn.execute(f"SELECT e.company_id k, COUNT(*) n, SUM(e.outcome='win') w, SUM(e.outcome='loss') l, SUM(e.outcome='unknown') u, MAX(m.value) best FROM episode e LEFT JOIN episode_metric m ON m.episode_id=e.id AND m.metric='return_pct' WHERE e.company_id IS NOT NULL{when} GROUP BY 1", w_args):
        rows[r["k"]].update(trades=r["n"], wins=r["w"], losses=r["l"], unknown=r["u"], best=r["best"])
    for r in conn.execute("SELECT g.src_id k, t.id, t.name FROM edge g JOIN term t ON t.id=g.dst_id WHERE g.src_type='company' AND g.rel='in_sector' ORDER BY g.weight DESC"):
        rows[r["k"]]["sectors"].append({"id": r["id"], "name": r["name"]})
    for r in conn.execute("SELECT company_id k, COUNT(*) n FROM chart_asset WHERE company_id IS NOT NULL AND kind='chart' GROUP BY 1"):
        rows[r["k"]]["charts"] = r["n"]
    dated, d_args = span.sql("i.publication_date")
    for r in conn.execute(f"SELECT s.company_id k, COUNT(DISTINCT s.issue_id) n, MIN(i.publication_date) a, MAX(i.publication_date) b FROM shown_chart s JOIN issue i ON i.id=s.issue_id WHERE s.company_id IS NOT NULL AND i.id=i.edition_group{dated} GROUP BY 1", d_args):
        row = rows[r["k"]]
        row.update(shown=r["n"], first=min(filter(None, (row["first"], r["a"])), default=None), last=max(filter(None, (row["last"], r["b"])), default=None))
    items = [r for r in rows.values() if r["issues"] or r["trades"] or r["shown"]]
    if q.strip():
        low = q.strip().lower()
        items = [r for r in items if low in r["symbol"].lower() or low in (r["name"] or "").lower()]
    if sector:
        items = [r for r in items if any(s["id"] == sector for s in r["sectors"])]
    if traded:
        items = [r for r in items if r["trades"]]
    keys = {"shown": lambda r: (-r["shown"], -r["issues"], r["symbol"]), "mentions": lambda r: (-r["issues"], -r["shown"], r["symbol"]), "trades": lambda r: (-r["trades"], -r["issues"]), "best": lambda r: -(r["best"] if r["best"] is not None else -1e9), "first": lambda r: r["first"] or "9999", "last": lambda r: r["last"] or "", "symbol": lambda r: r["symbol"]}
    items.sort(key=keys.get(sort, keys["mentions"]), reverse=sort == "last")
    return {"total": len(items), "offset": offset, "limit": limit, "items": items[offset:offset + limit], "in_text": symbols_in_text(conn, span) if not any(r["issues"] for r in rows.values()) else []}


def symbols_in_text(conn: sqlite3.Connection, span: Period, limit: int = 60) -> list[dict]:
    """Ticker symbols that stand in the text. Offered while no issue has been read for meaning, because naming a stock is all that is known then."""
    inside, args = span.sql("i.publication_date")
    return db.rows(conn, f"SELECT s.symbol, COUNT(DISTINCT i.edition_group) issues, MIN(i.publication_date) first, MAX(i.publication_date) last FROM passage_symbol s JOIN passage p ON p.id=s.passage_id JOIN issue i ON i.id=p.issue_id WHERE 1=1{inside} GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT ?", [*args, limit])


@router.get("/leaders")
def leaders(conn: Conn, span: Span, top: int = 8) -> dict:
    """The stocks whose charts he printed most often, year by year. What he shows is what he watches; it is not what he bought."""
    inside, args = span.sql("i.publication_date")
    letters = {r["y"]: r["n"] for r in conn.execute(f"SELECT substr(i.publication_date,1,4) y, COUNT(*) n FROM issue i WHERE i.id=i.edition_group AND i.status != 'unreadable' AND i.publication_date IS NOT NULL{inside} GROUP BY 1", args)}
    years: dict[str, list[dict]] = defaultdict(list)
    for r in db.rows(conn, f"SELECT * FROM (SELECT substr(i.publication_date,1,4) y, s.company_id id, c.symbol, c.name, COUNT(DISTINCT i.id) n, ROW_NUMBER() OVER (PARTITION BY substr(i.publication_date,1,4) ORDER BY COUNT(DISTINCT i.id) DESC, c.symbol) place "
                           f"FROM shown_chart s JOIN issue i ON i.id=s.issue_id JOIN company c ON c.id=s.company_id WHERE i.id=i.edition_group{inside} GROUP BY 1, 2) WHERE place <= ? ORDER BY y, place", [*args, max(1, min(top, 25))]):
        years[r.pop("y")].append(r)
    total = db.one(conn, f"SELECT COUNT(*) charts, COUNT(DISTINCT s.company_id) stocks FROM shown_chart s JOIN issue i ON i.id=s.issue_id WHERE i.id=i.edition_group AND s.is_index=0{inside}", args)
    return {"years": [{"year": y, "letters": letters.get(y, 0), "stocks": v} for y, v in sorted(years.items())], **total}


@router.get("/stocks/{company_id}")
def stock(conn: Conn, company_id: str) -> dict:
    c = found(db.one(conn, "SELECT * FROM company WHERE id=?", (company_id,)), "stock")
    ids = [r["id"] for r in conn.execute("SELECT r.id FROM record_company rc JOIN record r ON r.id=rc.record_id WHERE rc.company_id=? AND r.status='active' AND r.type != 'trade_event' ORDER BY COALESCE(r.published_on,'9999'), r.id LIMIT 600", (company_id,))]
    trades = performance.load(conn, performance.Filters(company=company_id))
    symbols = [r["alias"] for r in conn.execute("SELECT alias FROM company_alias WHERE company_id=? AND kind='symbol' ORDER BY alias != ?, alias", (company_id, c["symbol"]))]
    marks = ",".join("?" * len(symbols))
    same = db.rows(conn, f"SELECT DISTINCT c.id, c.name, a.alias symbol, c.valid_from, c.valid_to FROM company_alias a JOIN company c ON c.id=a.company_id WHERE a.kind='symbol' AND a.alias IN ({marks}) AND c.id != ?", [*symbols, company_id])
    series = db.rows(conn, f"SELECT id, symbol, source, adjustment, first_date, last_date, bars FROM price_series WHERE company_id=? OR (company_id IS NULL AND symbol IN ({marks}))", [company_id, *symbols])
    shown = db.rows(conn, "SELECT s.id, s.symbol, s.is_index, s.company_id, s.drawn_on, s.issue_id, i.publication_date date FROM shown_chart s JOIN issue i ON i.id=s.issue_id WHERE s.company_id=? AND i.id=i.edition_group ORDER BY i.publication_date, s.ordinal", (company_id,))
    return {**c, "shown": shown, "aliases": db.rows(conn, "SELECT alias, kind FROM company_alias WHERE company_id=? ORDER BY kind, alias", (company_id,)), "records": records(conn, ids), "trades": [brief(t) for t in trades], "same_symbol": same, "series": series,
            "actions": db.rows(conn, f"SELECT date, kind, ratio, new_symbol, source FROM corporate_action WHERE company_id=? OR (company_id IS NULL AND symbol IN ({marks})) ORDER BY date", [company_id, *symbols]),
            "sectors": db.rows(conn, "SELECT t.id, t.name, g.weight n FROM edge g JOIN term t ON t.id=g.dst_id WHERE g.src_type='company' AND g.src_id=? AND g.rel='in_sector' ORDER BY g.weight DESC", (company_id,)),
            "setups": db.rows(conn, "SELECT t.id, t.name, COUNT(DISTINCT rt.record_id) n FROM record_term rt JOIN term t ON t.id=rt.term_id JOIN record_company rc ON rc.record_id=rt.record_id WHERE rc.company_id=? AND t.kind='setup' GROUP BY t.id ORDER BY n DESC", (company_id,)),
            "charts": db.rows(conn, "SELECT a.id, a.issue_id, i.publication_date date, p.text caption FROM chart_asset a JOIN issue i ON i.id=a.issue_id LEFT JOIN passage p ON p.id=a.caption_id WHERE a.company_id=? AND a.kind='chart' ORDER BY date", (company_id,)),
            "wording": db.scalar(conn, f"SELECT COUNT(DISTINCT p.issue_id) FROM passage_symbol s JOIN passage p ON p.id=s.passage_id WHERE s.symbol IN ({marks})", symbols) if symbols else 0}


@router.get("/sectors")
def sectors(conn: Conn, span: Span) -> dict:
    """Mentions, ideas and real trades are three separate columns on purpose."""
    rows = {t["id"]: {**t, "ideas": 0, "leadership": 0, "upside": 0, "stocks": []} for t in _topics(conn, span, ["sector", "industry", "theme"])}
    inside, args = span.sql("r.published_on")
    for r in conn.execute(f"SELECT rt.term_id t, SUM(x.record_id IS NOT NULL AND x.classification NOT IN ('executed','retrospective')) ideas, SUM((n.domain='sector' AND n.kind IN ('leadership','strength','emerging_theme')) OR m.kind='leadership') lead, SUM(m.kind='upside_view') up "
                          f"FROM record_term rt JOIN record r ON r.id=rt.record_id LEFT JOIN trade_report x ON x.record_id=r.id LEFT JOIN note n ON n.record_id=r.id LEFT JOIN mention m ON m.record_id=r.id WHERE r.status='active'{inside} GROUP BY 1", args):
        if r["t"] in rows:
            rows[r["t"]].update(ideas=r["ideas"] or 0, leadership=r["lead"] or 0, upside=r["up"] or 0)
    for r in conn.execute("SELECT g.dst_id t, k.id, k.symbol, g.weight n FROM edge g JOIN company k ON k.id=g.src_id WHERE g.rel='in_sector' ORDER BY g.weight DESC"):
        if r["t"] in rows and len(rows[r["t"]]["stocks"]) < 6:
            rows[r["t"]]["stocks"].append({"id": r["id"], "symbol": r["symbol"], "n": r["n"]})
    f = performance.Filters(start=span.start, end=span.end)
    results = {g["key"]: g for g in performance.breakdown(performance.load(conn, f), "sector")["rows"]}
    # One sentence often says two things ("leads its group and could double") and then stands behind two records. Here it is shown once.
    leaders = [r["id"] for r in conn.execute(f"""SELECT r.id, MIN(m.kind IS NOT 'upside_view') FROM record r LEFT JOIN mention m ON m.record_id=r.id LEFT JOIN note n ON n.record_id=r.id LEFT JOIN citation c ON c.id={MAIN_CITE}
        WHERE r.status='active' AND (m.kind IN ('leadership','upside_view') OR n.domain='sector'){inside} GROUP BY r.issue_id, COALESCE({SAME_WORDS}, r.id) ORDER BY r.published_on DESC, r.id LIMIT 40""", args)]
    years = sorted({y for t in rows.values() for y in t["years"]})
    return {"items": [{**t, "result": results.get(t["id"])} for t in rows.values() if t["records"] or t["wording"]], "leadership": records(conn, leaders), "years": years}

