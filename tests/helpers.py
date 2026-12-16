"""A tiny in-memory archive. Every stock, price and sentence in these tests is invented."""

from __future__ import annotations

from dataclasses import replace

from zantr import config, db, taxonomy
from zantr.ai.records import Writer
from zantr.analytics import performance, trade_metrics
from zantr.pipeline import companies, reconcile
from zantr.pipeline.layout import Block, ParsedDocument, ParsedPage
from zantr.pipeline.parse import store_file
from zantr.util import now, stable_id


def workspace(data, letters):
    """An isolated synthetic workspace inside a temporary folder."""
    return replace(config.load("pytest"), data_dir=data, archive_dir=letters, ai_provider="fixture", password=None)


def open_db(settings):
    conn = db.connect(settings.db_path)
    db.initialise(conn)
    return conn


def event(type_, quote, price="", *, executed=None, kind="unknown", date="", size="", why="", passage="P1"):
    if executed is None:
        executed = "no" if type_ in ("planned_entry", "target", "initial_stop", "stop_move", "hold", "commentary") else "yes"
    if kind == "unknown" and executed == "yes" and type_ in ("entry", "add", "exit", "partial_exit", "reentry", "stop_hit"):
        kind = "fill"
    return {"type": type_, "executed": executed, "date_text": date, "price_text": price, "price_kind": kind, "quantity_text": size, "rationale": why, "passage": passage, "quote": quote}


def report(symbol, quote, events=(), *, classification="executed", direction="long", state="open", outcome="unknown", ret="", profit="", fees="", setups=(), sector="", company="", reasons=(), ambiguity="", account="unknown"):
    return {"account": account, "headline": f"{symbol} position", "symbol": symbol, "company": company, "exchange": "", "direction": direction, "classification": classification, "state": state, "outcome": outcome,
            "return_text": ret, "profit_text": profit, "fees_text": fees, "capital_text": "", "risk_text": "", "setups": [{"name": s, "his_term": True} for s in setups], "sector": sector,
            "industry": "", "themes": [], "ambiguity": ambiguity, "confidence": "high", "evidence": [{"passage": "P1", "quote": quote}], "events": list(events), "reasons": list(reasons)}


def market(quote, *, regimes=(), stance="bearish", tense="contemporaneous", exposure="", cash=False, what="market comment"):
    return {"headline": what, "tense": tense, "period_text": "", "stance": stance, "what": what, "assessment": "", "indicators": [], "indexes": [], "price_volume": "", "posture": "unknown",
            "exposure_text": exposure, "exposure_move": "unknown", "advises_cash": cash, "forecast": "", "trigger_text": "", "later": "", "regimes": [{"name": r, "his_term": True} for r in regimes],
            "topics": [], "confidence": "high", "evidence": [{"passage": "P1", "quote": quote}]}


class Archive:
    def __init__(self, tmp_path):
        self.conn = db.connect(tmp_path / "test.db")
        db.initialise(self.conn)
        taxonomy.seed(self.conn)
        self.n = 0

    def issue(self, date, *paragraphs, name=None):
        """One plain-text issue, stored through the real parser."""
        self.n += 1
        name = name or f"{date or 'undated'}-{self.n}.txt"
        fid = stable_id("file", name)
        db.upsert(self.conn, "source_file", {"id": fid, "path": name, "filename": name, "format": "text", "size_bytes": 1, "sha256": f"{self.n}", "status": "inventoried", "first_seen_at": now(), "last_seen_at": now()})
        doc = ParsedDocument([ParsedPage(0, None, None, [Block(p) for p in paragraphs])])
        return store_file(self.conn, None, db.one(self.conn, "SELECT * FROM source_file WHERE id=?", (fid,)), [doc])[0]

    def write(self, issue_id, pass_name="trades", **data):
        issue = db.one(self.conn, "SELECT * FROM issue WHERE id=?", (issue_id,))
        passages = db.rows(self.conn, "SELECT id, kind, text, word_count FROM passage WHERE issue_id=? ORDER BY ordinal", (issue_id,))
        w = Writer(self.conn, issue, pass_name, passages)
        w.add(data, {f"P{i}": p["id"] for i, p in enumerate(passages, start=1)}, None)
        w.finish()
        return w

    def read(self, date, text, *reports, **more):
        issue = self.issue(date, text)
        self.write(issue, reports=list(reports), **more)
        return issue

    def rebuild(self):
        companies.run(self.conn)
        reconcile.run(self.conn, lambda *a, **k: None)
        trade_metrics.run(self.conn)
        return self.episodes()

    def episodes(self):
        return db.rows(self.conn, "SELECT * FROM episode ORDER BY COALESCE(entry_date, first_seen_on), id")

    def metric(self, episode, name):
        return trade_metrics.load(self.conn, episode["id"])[name]

    def stats(self, **f):
        filters = performance.Filters.parse(f)
        return performance.stats(performance.load(self.conn, filters), filters)
