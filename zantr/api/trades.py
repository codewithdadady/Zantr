"""Trades, ideas, statistics, winners against losers, and case studies."""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import mean, median
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Request

from .. import db
from ..analytics import performance, trade_metrics
from ..market import prices
from ..util import loads
from .common import Conn, Limit, Offset, Span, cites, cites_by_id, found, marks, page_of, proofs, records

router = APIRouter()
MISSING_LAST = "9999"

QUESTIONS = {
    "interest": "Why this stock?", "evidence": "What was the evidence?", "fundamentals": "What about the business?", "market_context": "What was the market doing?", "sector_context": "What was the group doing?",
    "entry": "Why buy then?", "stop": "Why that stop?", "size": "Why that size?", "confirmation": "What confirmed it?", "warning": "What worried him?", "hold": "Why hold?", "add": "Why add?", "reduce": "Why sell part?",
    "stop_change": "Why move the stop?", "exit": "Why get out?", "went_right": "What went right?", "went_wrong": "What went wrong?", "his_lesson": "What did he take from it?", "learner_lesson": "What can you take from it?",
}


def filters(request: Request, span: Span) -> performance.Filters:
    raw = dict(request.query_params)
    raw.update(start=span.start, end=span.end)
    if raw.get("date_basis") not in ("entry", "exit", "first_report"):
        raw.pop("date_basis", None)
    return performance.Filters.parse(raw)


def brief(t: performance.Trade) -> dict:
    """One line of a trade list."""
    r = t.row

    def metric(name: str) -> dict:
        m = t.metrics.get(name) or {}
        return {"value": m.get("value"), "low": m.get("low"), "high": m.get("high"), "inputs": m.get("inputs", "none"), "reason": m.get("reason"), "approximate": bool((m.get("detail") or {}).get("approximate"))}

    return {
        **{k: r[k] for k in ("id", "symbol", "company", "company_id", "direction", "classification", "state", "outcome", "outcome_basis", "entry_date", "entry_precision", "exit_date", "exit_precision", "first_seen_on", "last_seen_on", "quality")},
        "gaps": loads(r["issues"], []), "return": metric("return_pct"), "r": metric("r_multiple"), "holding_days": t.value("holding_days"),
        "setups": his_words(t.terms.get("setup", [])), "sectors": his_words(t.terms.get("sector", [])), "market": t.terms.get("regime", []),
    }


def his_words(terms: list[dict]) -> list[dict]:
    """What he calls it. Our own label is only shown where he gives no name, and is marked by its basis."""
    own = [t for t in terms if t.get("basis") == "his_term"]
    return list({t["id"]: t for t in own or terms}.values())


_SORTS = {
    "entry": lambda t: t.row["entry_date"] or t.row["first_seen_on"], "exit": lambda t: t.row["exit_date"], "return": lambda t: t.value("return_pct"), "r": lambda t: t.value("r_multiple"),
    "holding": lambda t: t.value("holding_days"), "symbol": lambda t: t.row["symbol"], "quality": lambda t: {"full": 0, "usable": 1, "thin": 2}[t.row["quality"]],
}


def _sorted(trades: list[performance.Trade], sort: str, descending: bool) -> list[performance.Trade]:
    """Trades without the sorted value always come last, whichever way the list runs."""
    key = _SORTS.get(sort, _SORTS["entry"])
    known = sorted((t for t in trades if key(t) is not None), key=lambda t: (key(t), t.id), reverse=descending)
    return known + [t for t in trades if key(t) is None]


@router.get("/trades")
def trade_list(conn: Conn, span: Span, request: Request, sort: str = "entry", order: str = "desc", offset: Offset = 0, limit: Limit = 50, ids: str | None = None) -> dict:
    f = filters(request, span)
    trades = performance.load(conn, f)
    if ids:
        wanted = set(ids.split(","))
        trades = [t for t in trades if t.id in wanted]
    facets: dict[str, Counter] = {k: Counter() for k in ("setup", "sector", "regime", "outcome", "state", "direction", "quality", "classification", "account", "holding")}
    names: dict[str, str] = {}
    for t in trades:
        for kind in ("setup", "sector", "regime"):
            for x in {x["id"]: x for x in t.terms.get(kind, [])}.values():
                facets[kind][x["id"]] += 1
                names[x["id"]] = x["name"]
        for k in ("outcome", "state", "direction", "quality", "classification", "account"):
            facets[k][t.row[k]] += 1
        b = performance.bucket(t.value("holding_days"))
        if b:
            facets["holding"][b] += 1
    ordered = _sorted(trades, sort, order != "asc")
    return {"total": len(trades), "offset": offset, "limit": limit, "items": [brief(t) for t in ordered[offset:offset + limit]], "filters": f.active(),
            "facets": {k: [{"id": i, "name": names.get(i, i), "n": n} for i, n in c.most_common()] for k, c in facets.items()}, "counts": performance.counts(conn, trades, f)}


@router.get("/ideas")
def ideas(conn: Conn, span: Span, classification: str | None = None, symbol: str | None = None, setup: str | None = None, order: str = "desc", offset: Offset = 0, limit: Limit = 50) -> dict:
    """Watchlists, plans, advice and examples. None of these is a trade."""
    where, args = span.sql("r.published_on")
    if symbol:
        where += " AND t.symbol_text=?"
        args.append(symbol.upper())
    if setup:
        where += " AND r.id IN (SELECT record_id FROM record_term WHERE term_id=?)"
        args.append(setup)
    base = f"SELECT r.id, r.published_on FROM trade_report t JOIN record r ON r.id=t.record_id WHERE r.status='active' AND t.classification NOT IN ('executed','retrospective'){where}"
    kinds = {r["c"]: r["n"] for r in conn.execute(f"SELECT t.classification c, COUNT(*) n FROM trade_report t JOIN record r ON r.id=t.record_id WHERE r.id IN (SELECT id FROM ({base})) GROUP BY 1", args)}
    if classification:
        base += " AND t.classification=?"
        args.append(classification)
    total, page = page_of(conn, base, args, offset=offset, limit=limit, order=f"published_on {'ASC' if order == 'asc' else 'DESC'}, id")
    items = records(conn, page)
    events = defaultdict(list)
    for e in db.rows(conn, f"SELECT report_id, type, price_text, price_kind, date_text FROM trade_event WHERE report_id IN ({marks(page)}) ORDER BY seq", page):
        events[e["report_id"]].append(e)
    later = {r["report_id"]: r["episode_id"] for r in conn.execute(f"SELECT report_id, episode_id FROM link_candidate WHERE kind='idea_before_trade' AND report_id IN ({marks(page)}) ORDER BY score", page)}
    return {"total": total, "offset": offset, "limit": limit, "kinds": kinds, "items": [{**i, "levels": events[i["id"]], "later_trade": later.get(i["id"])} for i in items]}


# ───────────────────────────── one trade ─────────────────────────────

def _price_chart(conn: sqlite3.Connection, ep: dict, events: list[dict], *, before: int, after: int) -> dict:
    """Daily bars with his documented prices on them, or a plain reason why there is no chart."""
    start, end = ep["entry_date"] or ep["first_seen_on"], ep["exit_date"] or ep["last_seen_on"]
    if not start:
        return {"available": False, "reason": "No date is documented for this trade, so there is no stretch of prices to show."}
    if (date.fromisoformat(end) - date.fromisoformat(start)).days > 1500:
        end = (date.fromisoformat(start) + timedelta(days=1500)).isoformat()
    w = prices.window(conn, ep["company_id"], ep["symbol"], start, end, before=before, after=after) or prices.window(conn, ep["company_id"], ep["symbol"], start, start, before=before, after=after)
    if w is None or not w.bars:
        return {"available": False, "reason": f"No price history for {ep['symbol']} covers these dates. Import a CSV file with daily prices to rebuild this chart."}
    entry = next((e for e in events if e["type"] in ("entry", "reentry") and e["executed"] == "yes" and e["price_low"] is not None and e["price_low"] == e["price_high"] and e["date_precision"] == "day"), None)
    fit = prices.fits(conn, w, entry["price_low"], entry["event_date"]) if entry else None
    notes = []
    if fit is None:
        notes.append("His exact purchase price and day are not both documented, so the price history could not be checked against them.")
    elif not fit.ok:
        notes.append(f"His prices are not drawn on this chart, because they do not match the imported history: {fit.reason}.")
    splits = db.rows(conn, "SELECT date, kind, ratio, source FROM corporate_action WHERE (company_id=? OR symbol=?) AND kind IN ('split','reverse_split') AND date BETWEEN ? AND ?", (ep["company_id"], w.series["symbol"], w.bars[0]["date"], w.bars[-1]["date"]))
    markers = []
    if fit is None or fit.ok:
        for e in events:
            day = e["event_date"] if e["date_precision"] == "day" else None
            if e["price_low"] is None:
                continue
            when = day or e["first_published_on"]
            factor = prices.split_factor(conn, w.series, when) if when else 1.0
            markers.append({"event": e["id"], "type": e["type"], "executed": e["executed"], "date": day, "published_on": e["first_published_on"], "printed": e["price_text"], "low": e["price_low"] / factor, "high": e["price_high"] / factor, "approximate": bool(e["price_approx"])})
        if any(m["low"] != m["high"] for m in markers):
            notes.append("Where he gave a range, both ends are drawn.")
    inside = [d for d in prices.calendar_gaps(conn, w.series["id"]) if w.bars[0]["date"] <= d <= w.bars[-1]["date"]]
    if inside:
        notes.append(f"{len(inside)} trading days are missing from this price history. The gaps are left open.")
    return {"available": True, "bars": [[b["date"], b["open"], b["high"], b["low"], b["close"], b["volume"]] for b in w.bars], "markers": markers, "matched": None if fit is None else fit.ok, "notes": notes, "splits": splits,
            "source": w.series["source"], "adjustment": w.series["adjustment"], "timeframe": w.series["timeframe"], "symbol": w.series["symbol"]}


@router.get("/trades/{episode_id}")
def trade_detail(conn: Conn, episode_id: str) -> dict:
    ep = found(db.one(conn, "SELECT e.*, c.name company, c.exchange, c.identity FROM episode e LEFT JOIN company c ON c.id=e.company_id WHERE e.id=?", (episode_id,)), "trade")
    events = db.rows(conn, "SELECT * FROM episode_event WHERE episode_id=? ORDER BY seq", (episode_id,))
    sources = defaultdict(list)
    for s in db.rows(conn, f"SELECT s.episode_event_id, s.event_record_id FROM episode_event_source s WHERE s.episode_event_id IN ({marks(events)})", [e["id"] for e in events]):
        sources[s["episode_event_id"]].append(s["event_record_id"])
    evidence, proof = cites(conn, [r for v in sources.values() for r in v]), proofs(conn, events)
    for e in events:
        e["cites"] = sorted((c for r in sources[e["id"]] for c in evidence.get(r, [])), key=lambda c: c["date"] or MISSING_LAST) or [c for c in [proof.get(e["id"])] if c]
        e["records"] = sources[e["id"]]

    reports = db.rows(conn, "SELECT er.report_id, er.linked_by, er.reason, r.published_on FROM episode_report er JOIN record r ON r.id=er.report_id WHERE er.episode_id=? ORDER BY COALESCE(r.published_on,'9999'), r.id", (episode_id,))
    shown = {r["id"]: r for r in records(conn, [r["report_id"] for r in reports])}
    reasons = db.rows(conn, f"SELECT w.id, w.question, w.answer, w.basis, w.citation_id, r.published_on date FROM trade_reason w JOIN record r ON r.id=w.report_id WHERE w.report_id IN ({marks(reports)}) ORDER BY r.published_on", [r["report_id"] for r in reports])
    where = cites_by_id(conn, [w["citation_id"] for w in reasons])
    by_question: dict[str, list[dict]] = defaultdict(list)
    for w in reasons:
        if not any(x["answer"] == w["answer"] for x in by_question[w["question"]]):
            by_question[w["question"]].append({**w, "cite": where.get(w["citation_id"])})

    start, end = ep["entry_date"] or ep["first_seen_on"], ep["exit_date"] or ep["last_seen_on"]
    known = trade_metrics.decided_on(conn, ep)          # nothing after this day may be shown as known at the time
    before_ids = [r["id"] for r in conn.execute("SELECT r.id FROM record r JOIN market_note m ON m.record_id=r.id WHERE r.status='active' AND m.tense != 'retrospective' AND r.published_on <= ? AND r.published_on >= date(?, '-45 days') ORDER BY r.published_on DESC LIMIT 4", (known, known))] if known else []
    during_ids = [r["id"] for r in conn.execute("SELECT r.id FROM record r JOIN market_note m ON m.record_id=r.id WHERE r.status='active' AND m.tense != 'retrospective' AND r.published_on > ? AND r.published_on <= ? ORDER BY r.published_on LIMIT 6", (known or start, end))] if start and end else []
    later_ids = [r["id"] for r in conn.execute("SELECT r.id FROM record r JOIN market_note m ON m.record_id=r.id WHERE r.status='active' AND r.published_on > ? AND r.published_on <= date(?, '+60 days') ORDER BY r.published_on LIMIT 3", (end, end))] if end else []
    idea_ids = [r["id"] for r in conn.execute("SELECT r.id FROM trade_report t JOIN record r ON r.id=t.record_id WHERE r.status='active' AND t.company_id=? AND t.classification NOT IN ('executed','retrospective') AND r.published_on <= ? AND r.published_on >= date(?, '-200 days') ORDER BY r.published_on DESC LIMIT 5", (ep["company_id"], start, start))] if start and ep["company_id"] else []
    terms = db.rows(conn, "SELECT DISTINCT t.id, t.name, t.kind, et.basis FROM episode_term et JOIN term t ON t.id=et.term_id WHERE et.episode_id=? ORDER BY t.kind, t.name", (episode_id,))
    note_ids = [r["src_id"] for r in conn.execute("SELECT src_id FROM edge WHERE rel='illustrated_by' AND dst_type='episode' AND dst_id=? LIMIT 12", (episode_id,))]
    setups = [t["id"] for t in terms if t["kind"] in ("setup", "method")]
    rules = db.rows(conn, f"SELECT p.id, p.statement, p.basis, t.name topic, (SELECT COUNT(*) FROM principle_member m WHERE m.principle_id=p.id) n FROM principle p JOIN term t ON t.id=p.category_id WHERE p.category_id IN ({marks(setups)}) "
                          "OR p.category_id IN (SELECT term_id FROM record_term WHERE record_id IN (SELECT src_id FROM edge WHERE rel='illustrated_by' AND dst_id=?)) ORDER BY n DESC LIMIT 6", [*setups, episode_id])
    others = db.rows(conn, "SELECT id, symbol, direction, outcome, state, entry_date, first_seen_on FROM episode WHERE company_id=? AND id != ? ORDER BY COALESCE(entry_date, first_seen_on)", (ep["company_id"], episode_id)) if ep["company_id"] else []
    pictures = db.rows(conn, f"SELECT DISTINCT a.id, a.issue_id, i.publication_date date, a.width, a.height, g.number page, p.text caption FROM chart_asset a JOIN issue i ON i.id=a.issue_id JOIN page g ON g.id=a.page_id LEFT JOIN passage p ON p.id=a.caption_id "
                             f"WHERE a.kind='chart' AND (a.company_id=? OR (a.company_id IS NULL AND a.issue_id IN ({marks(reports)}) AND p.text LIKE ?)) AND i.publication_date BETWEEN date(?, '-120 days') AND date(?, '+120 days') ORDER BY date LIMIT 12",
                       [ep["company_id"], *[shown[r["report_id"]]["issue_id"] for r in reports], f"%{ep['symbol']}%", start or "0000", end or MISSING_LAST])
    study = db.rows(conn, "SELECT id, kind, topic FROM learning_item WHERE status='active' AND source_type='episode' AND source_id=?", (episode_id,))
    doubts = db.rows(conn, "SELECT l.id, l.report_id, l.kind, l.score, l.reasons, r.published_on date, r.headline FROM link_candidate l JOIN record r ON r.id=l.report_id WHERE l.episode_id=? AND l.kind='same_position'", (episode_id,))
    metrics = trade_metrics.load(conn, episode_id)
    return {
        **{k: v for k, v in ep.items() if k != "issues"}, "gaps": loads(ep["issues"], []), "events": events, "metrics": metrics,
        "reports": [{**r, **{k: shown[r["report_id"]].get(k) for k in ("issue_id", "headline", "date", "date_precision", "classification", "reported_state", "reported_outcome", "return_text", "profit_text", "ambiguity", "confidence", "verification", "cites")}} for r in reports if r["report_id"] in shown],
        "reasons": [{"question": q, "label": label, "answers": by_question.get(q, [])} for q, label in QUESTIONS.items()],
        "known_until": known, "market": {"before": records(conn, before_ids), "during": records(conn, during_ids), "after": records(conn, later_ids)}, "ideas": records(conn, idea_ids), "terms": terms, "notes": records(conn, note_ids), "rules": rules, "others": others,
        "pictures": pictures, "study": study, "doubts": [{**d, "reasons": loads(d["reasons"], [])} for d in doubts], "chart": _price_chart(conn, ep, events, before=110, after=60),
        "review": db.rows(conn, "SELECT id, kind, severity, message FROM review_item WHERE status='open' AND ((subject_type='episode' AND subject_id=?) OR subject_id IN (SELECT report_id FROM episode_report WHERE episode_id=?))", (episode_id, episode_id)),
    }


# ───────────────────────────── statistics ─────────────────────────────

@router.get("/performance")
def performance_page(conn: Conn, span: Span, request: Request) -> dict:
    f = filters(request, span)
    raw = {**f.active(), "date_basis": f.date_basis}
    return {**performance.report(conn, raw), "sources": _sources(performance.load(conn, f), f)}


def _sources(trades: list[performance.Trade], f: performance.Filters) -> list[dict]:
    """The published model portfolio shows gains and losses alike. What he tells of his own trades later is mostly what had worked. One win rate
    over both would mean little, so each is shown for itself."""
    out = []
    for key, label, note in (("model", "Model portfolio, 2000 to July 2003", "Published trade by trade, so gains and losses are both here. It is not his own account."),
                             ("told", "His own and his chat room's trades", "Told now and then, mostly when they had worked. Its share of wins says little.")):
        mine = [t for t in trades if (t.row["account"] == "model portfolio") == (key == "model")]
        usable = performance.has("return_pct", f)                  # None when the result counts, otherwise why it does not
        result, measured = Counter(t.row["outcome"] for t in mine), [t.value("return_pct") for t in mine if t.row["outcome"] != "unknown" and usable(t) is None]
        if mine:
            out.append({"id": key, "label": label, "note": note, "n": len(mine), "wins": result["win"], "losses": result["loss"], "breakevens": result["breakeven"], "unknown": result["unknown"],
                        "measured": len(measured), "average": mean(measured) if measured else None, "ids": [t.id for t in mine if t.row["outcome"] != "unknown"]})
    return out


def _yes_no(trades: list[performance.Trade], test, known=lambda t: True) -> dict:
    pool = [t for t in trades if known(t)]
    hit = [t.id for t in pool if test(t)]
    return {"n": len(pool), "missing": len(trades) - len(pool), "count": len(hit), "percent": len(hit) / len(pool) * 100 if pool else None, "ids": hit}


def _numbers(trades: list[performance.Trade], name: str) -> dict:
    v = [(t.value(name), t.id) for t in trades if t.value(name) is not None]
    nums = [x for x, _ in v]
    return {"n": len(v), "missing": len(trades) - len(v), "median": median(nums) if v else None, "mean": mean(nums) if v else None, "low": min(nums) if v else None, "high": max(nums) if v else None, "points": [{"id": i, "value": x} for x, i in sorted(v)]}


@router.get("/areas")
def buy_areas(conn: Conn, span: Span, company: str = "", sort: str = "new", priced: bool = False, offset: Offset = 0, limit: Limit = 40) -> dict:
    """How far his picks ran from the buy areas he named, as he reports it. His own words, mostly about winners: no success rate."""
    inside, args = span.sql("b.published_on")
    if company:
        inside, args = inside + " AND b.company_id=?", [*args, company]
    moved = "COALESCE(b.gain, CASE WHEN b.reached IS NOT NULL AND b.low IS NOT NULL THEN (b.reached-COALESCE(b.high, b.low))*(1-2*b.short) END)"
    result = f"({moved} IS NOT NULL OR b.percent IS NOT NULL)"
    years = db.rows(conn, f"""SELECT substr(b.published_on,1,4) year, SUM({result}) results, SUM({moved}>0 OR b.percent>0) up, SUM({moved}<0 OR b.percent<0) down, SUM(NOT {result}) announced
        FROM buy_area b WHERE b.published_on IS NOT NULL{inside} GROUP BY 1 ORDER BY 1""", args)
    only = f" AND {result}" + (" AND b.low IS NOT NULL" if priced else "")
    order = {"old": "b.published_on, b.char_start", "dollars": f"{moved} DESC", "percent": f"COALESCE(b.percent, 100*{moved}/COALESCE(b.high, b.low)) DESC"}.get(sort, "b.published_on DESC, b.char_start")
    items = db.rows(conn, f"""SELECT b.id, b.published_on date, b.symbol, b.company_id, c.name, b.low, b.high, b.gain, b.percent, b.reached, b.short, b.closed, b.span, b.issue_id, b.passage_id,
            substr(p.text, b.char_start+1, b.char_end-b.char_start) quote, CASE WHEN b.gain IS NULL AND b.percent IS NULL THEN {moved} END worked_out, CASE WHEN b.percent IS NULL AND b.low IS NOT NULL THEN ROUND(100*{moved}/COALESCE(b.high, b.low), 1) END share
        FROM buy_area b JOIN passage p ON p.id=b.passage_id LEFT JOIN company c ON c.id=b.company_id WHERE 1=1{inside}{only} ORDER BY {order}, b.id LIMIT ? OFFSET ?""", [*args, limit, offset])
    count = db.one(conn, f"SELECT COUNT(*) total, COUNT(DISTINCT b.symbol) stocks, SUM({moved}>0 OR b.percent>0) up, SUM({moved}<0 OR b.percent<0) down FROM buy_area b WHERE 1=1{inside}{only}", args)
    return {**count, "up": count["up"] or 0, "down": count["down"] or 0, "years": years, "items": items}


@router.get("/compare")
def compare(conn: Conn, span: Span, request: Request) -> dict:
    """Winners next to losers, one feature at a time, each with the number of trades that document it."""
    f = filters(request, span)
    f.outcome = None
    trades = performance.load(conn, f)
    sides = {"win": [t for t in trades if t.row["outcome"] == "win"], "loss": [t for t in trades if t.row["outcome"] == "loss"]}
    ids = [t.id for ts in sides.values() for t in ts]
    said: dict[str, str] = defaultdict(str)
    moved = set()
    for n in range(0, len(ids), 500):
        part = ids[n:n + 500]
        for r in conn.execute(f"SELECT er.episode_id, w.answer FROM trade_reason w JOIN episode_report er ON er.report_id=w.report_id WHERE w.question IN ('entry','evidence','confirmation','interest') AND er.episode_id IN ({marks(part)})", part):
            said[r["episode_id"]] += " " + r["answer"].lower()
        moved |= {r["episode_id"] for r in conn.execute(f"SELECT DISTINCT episode_id FROM episode_event WHERE type='stop_move' AND episode_id IN ({marks(part)})", part)}
    features: list[dict] = []

    def shares(key: str, label: str, kind: str) -> None:
        names = {x["id"]: x["name"] for t in trades for x in t.terms.get(kind, [])}
        known = lambda t: bool(t.terms.get(kind))                    # noqa: E731
        rows = [{"id": i, "name": n, **{s: _yes_no(ts, lambda t, i=i: any(x["id"] == i for x in t.terms.get(kind, [])), known) for s, ts in sides.items()}} for i, n in names.items()]
        rows = [r for r in rows if r["win"]["count"] + r["loss"]["count"]]
        rows.sort(key=lambda r: -(r["win"]["count"] + r["loss"]["count"]))
        features.append({"key": key, "label": label, "type": "shares", "rows": rows, "known": {s: sum(known(t) for t in ts) for s, ts in sides.items()}})

    shares("setup", "Setup", "setup")
    shares("regime", "Market at entry", "regime")
    shares("sector", "Sector", "sector")
    for key, label, unit, name in (("holding", "Days held", "days", "holding_days"), ("risk", "Distance to the first stop", "percent", "initial_risk_pct"), ("planned", "Planned reward-to-risk", "ratio", "planned_rr"),
                                   ("best", "Best point while open", "R", "mfe_r"), ("worst", "Worst point while open", "R", "mae_r")):
        features.append({"key": key, "label": label, "type": "numbers", "unit": unit, **{s: _numbers(ts, name) for s, ts in sides.items()}})
    for key, label, test, known, basis in (
            ("volume", "Names volume as a reason to buy", lambda t: "volume" in said[t.id], lambda t: bool(said[t.id]), "trades where he gave any reason for buying"),
            ("stop", "States a first stop", lambda t: t.value("initial_risk_pct") is not None, lambda t: True, "all trades"),
            ("adds", "Adds to the position", lambda t: (t.value("adds_known") or 0) > 0, lambda t: True, "all trades"),
            ("partials", "Sells part before the end", lambda t: (t.value("partials_known") or 0) > 0, lambda t: True, "all trades"),
            ("moved", "Moves the stop", lambda t: t.id in moved, lambda t: True, "all trades"),
            ("stopped", "Ends at the stop", lambda t: t.value("stop_executed") == 1, lambda t: True, "all trades")):
        features.append({"key": key, "label": label, "type": "share", "basis": basis, **{s: _yes_no(ts, test, known) for s, ts in sides.items()}})
    return {"counts": {"win": len(sides["win"]), "loss": len(sides["loss"]), "unknown": sum(t.row["outcome"] == "unknown" for t in trades), "breakeven": sum(t.row["outcome"] == "breakeven" for t in trades)}, "features": features, "filters": f.active(),
            "trades": {s: [brief(t) for t in _sorted(ts, "return", s == "win")] for s, ts in sides.items()},
            "note": "A silence is not a no: when an issue does not mention an add or a stop, he may simply not have written about it. Differences here are observations about documented trades, not causes."}


# ───────────────────────────── case studies ─────────────────────────────

def _labels(t: performance.Trade, biggest: str | None, worst: str | None, reasons: set[str]) -> list[str]:
    out = []
    ret, after = t.value("return_pct"), t.value("after_exit_pct")
    if t.id == biggest:
        out.append("Largest measured winner")
    if t.id == worst:
        out.append("Largest measured loss")
    if t.row["outcome"] == "loss" and any(x["id"] == "setup:breakout" or "breakout" in x["name"].lower() for x in t.terms.get("setup", [])) or (t.row["outcome"] == "loss" and "went_wrong" in reasons):
        out.append("What went wrong is documented")
    if t.value("stop_executed") == 1:
        out.append("Stopped out")
    if (t.value("partials_known") or 0) > 0:
        out.append("Sold in parts")
    if (t.value("adds_known") or 0) > 0:
        out.append("Added on the way")
    if after is not None and after >= 20 and ret is not None:
        out.append("Kept rising after he sold" if t.row["direction"] == "long" else "Kept falling after he covered")
    if t.row["outcome"] == "breakeven":
        out.append("Breakeven")
    if "his_lesson" in reasons:
        out.append("He drew a lesson himself")
    return out


@router.get("/cases")
def cases(conn: Conn, span: Span, request: Request, kind: str | None = None, offset: Offset = 0, limit: Limit = 24) -> dict:
    """Trades with enough documentation to learn from, the best documented first. Size of the gain does not count."""
    trades = performance.load(conn, filters(request, span))
    reasons: dict[str, set[str]] = defaultdict(set)
    for r in conn.execute("SELECT er.episode_id, w.question FROM trade_reason w JOIN episode_report er ON er.report_id=w.report_id"):
        reasons[r["episode_id"]].add(r["question"])
    n_events = {r["episode_id"]: r["n"] for r in conn.execute("SELECT episode_id, COUNT(*) n FROM episode_event GROUP BY 1")}
    measured = [t for t in trades if t.value("return_pct") is not None and t.decided]
    best = max(measured, key=lambda t: t.value("return_pct"), default=None)
    worst = min(measured, key=lambda t: t.value("return_pct"), default=None)
    rows = []
    for t in trades:
        why = {"his or the archive's reasons": min(6, len(reasons[t.id])), "documented steps": min(6, n_events.get(t.id, 0)), "a known result": 3 if t.decided else 0, "a measured R": 2 if t.value("r_multiple") is not None else 0,
               "price history": 2 if t.value("mfe_pct") is not None else 0, "what went wrong or right": 2 if reasons[t.id] & {"went_wrong", "went_right", "his_lesson"} else 0}
        score = sum(why.values())
        if score < 7:
            continue
        tags = _labels(t, best.id if best else None, worst.id if worst else None, reasons[t.id])
        rows.append((score, {**brief(t), "labels": tags, "score": score, "score_parts": why, "answered": sorted(reasons[t.id])}))
    kinds = {"winners": lambda c: c["outcome"] == "win", "losers": lambda c: c["outcome"] == "loss", "breakeven": lambda c: c["outcome"] == "breakeven", "stopped": lambda c: "Stopped out" in c["labels"],
             "scaled": lambda c: {"Sold in parts", "Added on the way"} & set(c["labels"]), "early": lambda c: any(x.startswith("Kept ") for x in c["labels"]), "open": lambda c: c["outcome"] == "unknown"}
    counts = {k: sum(bool(test(c)) for _, c in rows) for k, test in kinds.items()}
    if kind:
        if kind not in kinds:
            raise HTTPException(422, "Unknown kind of case")
        rows = [r for r in rows if kinds[kind](r[1])]
    rows.sort(key=lambda r: (-r[0], r[1]["entry_date"] or MISSING_LAST, r[1]["id"]))
    return {"total": len(rows), "offset": offset, "limit": limit, "kinds": counts, "items": [c for _, c in rows[offset:offset + limit]], "left_out": len(trades) - sum(1 for _ in rows) if not kind else None,
            "how": "Cases are ordered by how well the trade is documented: reasons, steps, a known result, a measured R and price history. The size of the gain plays no part."}


@router.get("/metrics")
def definitions() -> dict[str, Any]:
    return {"bias": performance.BIAS, "questions": QUESTIONS}


__all__: Annotated[list[str], "public"] = ["router", "brief", "filters"]
