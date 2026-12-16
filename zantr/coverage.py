"""What the archive holds, what has been read, and where the holes are. Every figure is counted, none is assumed."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import date

from . import db
from .ai import extract, provider
from .config import Settings
from .pipeline import ocr
from .search.index import meaning_status
from .util import loads


def files(conn: sqlite3.Connection) -> dict:
    by_status = {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) n FROM source_file GROUP BY status")}
    return {"total": sum(by_status.values()), "by_status": by_status, "by_format": {r["format"]: r["n"] for r in conn.execute("SELECT format, COUNT(*) n FROM source_file GROUP BY format ORDER BY n DESC")}}


def issues(conn: sqlite3.Connection) -> dict:
    r = db.one(conn, """SELECT COUNT(*) copies, COUNT(DISTINCT edition_group) distinct_issues, MIN(publication_date) first, MAX(publication_date) last, COALESCE(SUM(page_count),0) pages, COALESCE(SUM(word_count),0) words,
        COALESCE(SUM(date_precision='unknown'),0) undated, COALESCE(SUM(date_precision IN ('month','year')),0) imprecise, COALESCE(SUM(date_conflict),0) date_conflicts FROM issue""")
    r["by_status"] = {x["status"]: x["n"] for x in conn.execute("SELECT status, COUNT(*) n FROM issue WHERE id=edition_group GROUP BY status")}
    r["by_method"] = {x["text_method"]: x["n"] for x in conn.execute("SELECT text_method, COUNT(*) n FROM issue GROUP BY text_method")}
    r["pages_by_status"] = {x["status"]: x["n"] for x in conn.execute("SELECT status, COUNT(*) n FROM page GROUP BY status")}
    r["charts"] = {x["kind"]: x["n"] for x in conn.execute("SELECT kind, COUNT(*) n FROM chart_asset GROUP BY kind")}
    return r


def calendar(conn: sqlite3.Connection) -> dict:
    """Issues per month between the first and last one. A month without any is a gap, not a quiet month."""
    grid: dict[int, list[int]] = defaultdict(lambda: [0] * 12)
    loose: dict[int, int] = defaultdict(int)
    for r in conn.execute("SELECT publication_date d, date_precision p FROM issue WHERE id=edition_group AND publication_date IS NOT NULL"):
        y, m = int(r["d"][:4]), int(r["d"][5:7])
        if r["p"] == "year":
            loose[y] += 1
        else:
            grid[y][m - 1] += 1
    if not grid and not loose:
        return {"years": [], "gaps": []}
    years = range(min([*grid, *loose]), max([*grid, *loose]) + 1)
    first = min((y, m) for y in grid for m in range(12) if grid[y][m]) if grid else (years[0], 0)
    last = max((y, m) for y in grid for m in range(12) if grid[y][m]) if grid else (years[-1], 11)
    out = [{"year": y, "months": [grid[y][m] if first <= (y, m) <= last else None for m in range(12)], "year_only": loose[y], "total": sum(grid[y]) + loose[y]} for y in years]
    gaps, run = [], None
    for y in years:
        for m in range(12):
            empty = first <= (y, m) <= last and not grid[y][m]
            if empty and run is None:
                run = [f"{y}-{m + 1:02d}", f"{y}-{m + 1:02d}", 1]
            elif empty:
                run[1], run[2] = f"{y}-{m + 1:02d}", run[2] + 1
            elif run:
                gaps.append({"from": run[0], "to": run[1], "months": run[2]})
                run = None
    return {"years": out, "gaps": gaps}


def reading(conn: sqlite3.Connection) -> dict:
    """How much of the text has been turned into records."""
    r = db.one(conn, """SELECT COUNT(*) passages, COALESCE(SUM(cited),0) cited, COALESCE(SUM(NOT cited AND routine),0) routine, COALESCE(SUM(NOT cited AND NOT routine AND read),0) unclassified, COALESCE(SUM(NOT cited AND NOT routine AND NOT read),0) unread FROM (
        SELECT p.routine, EXISTS(SELECT 1 FROM citation c JOIN record x ON x.id=c.record_id WHERE c.passage_id=p.id AND x.status='active') cited, i.status IN ('extracted') read
        FROM passage p JOIN issue i ON i.id=p.issue_id WHERE p.kind NOT IN ('chart_label','heading') AND p.boilerplate=0 AND i.id=i.edition_group)""")
    r["records"] = {x["type"]: x["n"] for x in conn.execute("SELECT type, COUNT(*) n FROM record WHERE status='active' GROUP BY type")}
    r["held"] = db.scalar(conn, "SELECT COUNT(*) FROM record WHERE status='held'")
    r["verification"] = {x["verification"]: x["n"] for x in conn.execute("SELECT verification, COUNT(*) n FROM record WHERE status='active' GROUP BY verification")}
    r["failed_requests"] = db.rows(conn, "SELECT c.unit_id, c.error, c.attempts, i.publication_date, i.title FROM checkpoint c JOIN issue i ON i.id=substr(c.unit_id, 1, instr(c.unit_id, ':')-1) WHERE c.stage='extract' AND c.status='failed' LIMIT 100")
    return r


FIELDS = [("Entry price", "EXISTS(SELECT 1 FROM episode_event v WHERE v.episode_id=e.id AND v.type IN ('entry','reentry') AND v.executed='yes' AND v.price_low IS NOT NULL)"),
          ("Entry date, to the day", "e.entry_precision='day'"), ("Initial stop", "EXISTS(SELECT 1 FROM episode_event v WHERE v.episode_id=e.id AND v.type='initial_stop')"),
          ("Exit price", "EXISTS(SELECT 1 FROM episode_event v WHERE v.episode_id=e.id AND v.type IN ('exit','stop_hit') AND v.executed='yes' AND v.price_low IS NOT NULL)"),
          ("Exit date, to the day", "e.exit_precision='day'"), ("Known outcome", "e.outcome!='unknown'"), ("Measured return", "EXISTS(SELECT 1 FROM episode_metric m WHERE m.episode_id=e.id AND m.metric='return_pct' AND m.value IS NOT NULL)"),
          ("Measured R", "EXISTS(SELECT 1 FROM episode_metric m WHERE m.episode_id=e.id AND m.metric='r_multiple' AND m.value IS NOT NULL)"), ("Position size", "EXISTS(SELECT 1 FROM episode_event v WHERE v.episode_id=e.id AND v.quantity IS NOT NULL AND v.quantity_unit IN ('shares','pct_of_portfolio','usd'))"),
          ("Setup", "EXISTS(SELECT 1 FROM episode_term t JOIN term k ON k.id=t.term_id WHERE t.episode_id=e.id AND k.kind='setup')"), ("Sector", "EXISTS(SELECT 1 FROM episode_term t JOIN term k ON k.id=t.term_id WHERE t.episode_id=e.id AND k.kind='sector')"),
          ("Market at entry", "EXISTS(SELECT 1 FROM episode_term t WHERE t.episode_id=e.id AND t.basis='market_context')")]


def trade_fields(conn: sqlite3.Connection) -> dict:
    total = db.scalar(conn, "SELECT COUNT(*) FROM episode")
    return {"total": total, "fields": [{"label": label, "known": db.scalar(conn, f"SELECT COALESCE(SUM({sql}),0) FROM episode e")} for label, sql in FIELDS]}


def funnel(conn: sqlite3.Connection) -> list[dict]:
    """From the letters found in the files to the letters understood. The files are counted apart, because one file can hold several letters."""
    q = lambda sql: db.scalar(conn, sql) or 0                  # noqa: E731
    return [
        {"label": "Distinct issues", "value": q("SELECT COUNT(DISTINCT edition_group) FROM issue")},
        {"label": "Issues with readable text", "value": q("SELECT COUNT(DISTINCT edition_group) FROM issue WHERE status!='unreadable'")},
        {"label": "Issues read for meaning", "value": q("SELECT COUNT(*) FROM issue WHERE id=edition_group AND status='extracted'")},
    ]


def trade_funnel(conn: sqlite3.Connection) -> list[dict]:
    q = lambda where: db.scalar(conn, f"SELECT COUNT(*) FROM episode e WHERE {where}") or 0      # noqa: E731
    has = "EXISTS(SELECT 1 FROM episode_metric m WHERE m.episode_id=e.id AND m.metric='{}' AND m.value IS NOT NULL)"
    return [{"label": "Documented trades", "value": q("1")}, {"label": "Known to be closed", "value": q("state='closed'")}, {"label": "Known outcome", "value": q("outcome!='unknown'")},
            {"label": "Measured return", "value": q("outcome!='unknown' AND " + has.format("return_pct"))}, {"label": "Measured in R", "value": q("outcome!='unknown' AND " + has.format("r_multiple"))}]


def integrations(conn: sqlite3.Connection, settings: Settings) -> list[dict]:
    ai = provider.get(settings)
    state = ai.status()
    waiting = len(extract.pending(conn, extract.core(settings)))
    bars = db.one(conn, "SELECT COUNT(*) series, COALESCE(SUM(bars),0) bars FROM price_series")
    return [
        {"key": "ocr", "name": "Scan reading", "ready": ocr.available(), "detail": f"Tesseract, {', '.join(ocr.languages()) or 'no languages'}. Runs on this computer." if ocr.available() else "Tesseract is not installed, so scanned pages cannot be read. Install it with: brew install tesseract"},
        {"key": "ai", "name": "AI reading and answers", "ready": state["ready"], "provider": ai.name, "model": ai.model or None, "sends_data": ai.sends_data_out, "waiting_issues": waiting,
         "detail": (f"{ai.name} with {ai.model}." + (" Newsletter text is sent to Anthropic." if ai.sends_data_out else "")) if state["ready"] else state["reason"]},
        {"key": "prices", "name": "Price history", "ready": bars["series"] > 0, "detail": f"{bars['series']} stocks, {bars['bars']:,} daily bars." if bars["series"] else "No price history imported. Charts cannot be rebuilt until you add daily price files."},
        {"key": "meaning", "name": "Search by meaning", "ready": meaning_status(conn), "detail": "Learned from the archive on this computer." if meaning_status(conn) else "Needs at least 40 passages of text."},
    ]


def summary(conn: sqlite3.Connection, settings: Settings) -> dict:
    last = db.one(conn, "SELECT * FROM run ORDER BY started_at DESC LIMIT 1")
    if last:
        last["counts"], last["versions"] = loads(last["counts"], {}), loads(last["versions"], {})
    return {"workspace": settings.workspace, "synthetic": settings.is_synthetic, "files": files(conn), "issues": issues(conn), "calendar": calendar(conn), "reading": reading(conn), "trade_fields": trade_fields(conn),
            "funnel": funnel(conn), "trade_funnel": trade_funnel(conn), "integrations": integrations(conn, settings), "last_run": last, "today": date.today().isoformat(),
            "review": {r["severity"]: r["n"] for r in conn.execute("SELECT severity, COUNT(*) n FROM review_item WHERE status='open' GROUP BY severity")}}
