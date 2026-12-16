"""From checked AI answers to database records.

Rules applied to every item:
  * the quote must be on the page, otherwise the item is held back and never shown;
  * every figure must be printed in the text it cites, otherwise that figure is dropped and noted;
  * ids come from the evidence, so reading an issue again updates records instead of adding copies;
  * records a person has checked or corrected are never replaced.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter
from datetime import date
from typing import Any

from pydantic import ValidationError
from rapidfuzz import fuzz

from .. import db, taxonomy
from ..evidence import Located, locate, wording_present
from ..pipeline import review
from ..pipeline.companies import clean_symbol, core
from ..pipeline.corrections import apply_to_record
from ..pipeline.dates import resolve_event_date
from ..pipeline.quantities import parse_exposure, parse_money, parse_price, parse_quantity, parse_return
from ..util import dumps, normalise, now, slugify, stable_id
from . import schemas

_ANNOUNCED = re.compile(r"\b(?:will|going to|plan(?:ning)? to|would|should)\b|[’']ll\b", re.I)
CONFIDENCE = {"high": 0.9, "medium": 0.6, "low": 0.3}


class Writer:
    """Saves everything one pass found in one issue."""

    def __init__(self, conn: sqlite3.Connection, issue: dict, pass_name: str, passages: list[dict]) -> None:
        self.conn, self.issue, self.pass_name, self.passages = conn, issue, pass_name, passages
        self.text = {p["id"]: p["text"] for p in passages}
        self.seen: set[str] = set()
        self.counts: Counter = Counter()
        self.extraction_id: str | None = None
        self.ids: dict[str, str] = {}
        self.printed: set[str] | None = None         # words in capitals, and the symbols in brackets and under charts; read when first needed
        self.shown: set[str] = set()

    # ── shared pieces ──

    def _ticker(self, symbol: str, company: str = "") -> str:
        """The symbol, when it is one. Asked for a symbol, a reader sometimes answers MARKET or LEADERS for "I sold most of my positions".
        A real one stands in the letter or under its charts, or it belongs to a company he names, or to one he shows in another letter."""
        s = clean_symbol(symbol)
        if not s:
            return ""
        if self.printed is None:
            whole = " ".join(self.text.values())
            self.printed = set(re.findall(r"(?<![A-Za-z])[A-Z][A-Z0-9&]{0,7}(?:\.[A-Z]{1,2})?(?![A-Za-z])", whole))
            self.shown = {r[0] for r in self.conn.execute("SELECT symbol FROM shown_chart WHERE issue_id=?", (self.issue["id"],))} | set(re.findall(r"\(([A-Z][A-Z0-9.]{0,6})\)", whole))
        if s in self.shown:
            return s
        if s in taxonomy.NO_STOCK or (s in taxonomy.NOT_SYMBOLS and s not in self.printed):
            return ""
        known = (s in self.printed and s not in taxonomy.NOT_SYMBOLS) or core(company) or self.conn.execute("SELECT 1 FROM shown_chart WHERE symbol=? LIMIT 1", (s,)).fetchone() or self.conn.execute("SELECT 1 FROM passage WHERE text LIKE ? LIMIT 1", (f"%({s})%",)).fetchone()
        return s if known else ""

    def _find(self, passage: str, quote: str) -> Located | None:
        return locate(quote, self.passages, self.ids.get(passage.strip().strip("[]")))

    def _record_id(self, rtype: str, *parts: Any) -> str:
        base = stable_id("rec", self.issue["id"], rtype, *parts)
        rid, n = base, 1
        while rid in self.seen:
            n += 1
            rid = stable_id("rec", base, n)
        self.seen.add(rid)
        return rid

    def _save_record(self, rid: str, rtype: str, headline: str, evidence_type: str, confidence: str, raw: Any,
                     cites: list[tuple[str | None, Located]], *, ambiguity: str = "", held: str | None = None) -> bool:
        old = db.one(self.conn, "SELECT created_at, verification, status FROM record WHERE id=?", (rid,))
        kept = old and old["verification"] in ("person_verified", "disputed")
        matched = cites and all(c.matched != "close" for _, c in cites)
        status = "held" if held else "active"
        db.upsert(self.conn, "record", {
            "id": rid, "type": rtype, "issue_id": self.issue["id"], "pass": self.pass_name,
            "headline": (headline.strip() or rtype.replace("_", " "))[:240], "evidence_type": evidence_type,
            "confidence": CONFIDENCE.get(confidence), "verification": old["verification"] if kept else ("quote_matched" if matched else "unverified"),
            "status": old["status"] if kept and old["status"] != "superseded" else status, "held_reason": held, "ambiguity": ambiguity.strip() or None,
            "extraction_id": self.extraction_id, "raw": dumps(raw), "published_on": self.issue["publication_date"],
            "created_at": old["created_at"] if old else now(), "updated_at": now()})
        self.conn.execute("DELETE FROM citation WHERE record_id=?", (rid,))
        for field, c in cites:
            cid = stable_id("cit", rid, field, c.passage_id, c.start)
            self.conn.execute("INSERT OR IGNORE INTO citation(id, record_id, field, passage_id, quote, char_start, char_end, matched) VALUES (?,?,?,?,?,?,?,?)",
                              (cid, rid, field, c.passage_id, c.text, c.start, c.end, c.matched))
        self.counts["held" if held else "accepted"] += 1
        return not held

    def _evidence(self, items: list[schemas.Evidence]) -> list[tuple[str | None, Located]]:
        found = [self._find(e.passage, e.quote) for e in items]
        return [(None, f) for f in found if f]

    def _terms(self, rid: str, labels: list[tuple[str, str, bool]]) -> None:
        """labels: (kind, name, his_term)"""
        self.conn.execute("DELETE FROM record_term WHERE record_id=?", (rid,))
        for kind, name, his in labels:
            if name.strip():
                tid = match_term(self.conn, kind, name)
                self.conn.execute("INSERT OR IGNORE INTO record_term(record_id, term_id, basis) VALUES (?,?,?)", (rid, tid, "his_term" if his else "classified"))

    def _figure(self, value: str, cites: list[Located], label: str, problems: list[str]) -> str | None:
        """A figure survives only if it is printed in a cited passage."""
        value = value.strip()
        if not value:
            return None
        if any(wording_present(value, self.text[c.passage_id]) for c in cites):
            return value[:200]
        problems.append(f"{label} “{value[:60]}” is not in the cited text and was dropped")
        self.counts["figures_dropped"] += 1
        return None

    def finish(self, *, replaces: tuple[str, ...] = ()) -> None:
        """Retire what this pass said before and no longer says, and everything from the passes it replaces. A person's work stays."""
        names = (self.pass_name, *replaces)
        rows = db.rows(self.conn, f"SELECT id, verification FROM record WHERE issue_id=? AND pass IN ({','.join('?' * len(names))}) AND status IN ('active','held')", (self.issue["id"], *names))
        for r in rows:
            if r["id"] in self.seen or r["verification"] in ("person_verified", "disputed"):
                continue
            self.conn.execute("UPDATE record SET status='superseded', updated_at=? WHERE id=?", (now(), r["id"]))
            self.counts["superseded"] += 1
        for rid in self.seen:
            apply_to_record(self.conn, rid)

    # ── one chunk of one pass ──

    def add(self, data: dict, ids: dict[str, str], extraction_id: str) -> None:
        self.ids, self.extraction_id = ids, extraction_id
        handlers = {"reports": (schemas.TradeReport, self.report), "mentions": (schemas.Mention, self.mention),
                    "market_notes": (schemas.MarketNote, self.market), "sector_notes": (schemas.SectorNote, self.sector),
                    "performance_claims": (schemas.Claim, self.claim), "notes": (schemas.Note, self.note),
                    "passages": (schemas.LeftoverPassage, self.leftover)}
        for key, (model, save) in handlers.items():
            for item in data.get(key) or []:
                try:
                    parsed = model.model_validate(item)
                except ValidationError as exc:
                    self.counts["malformed"] += 1
                    review.raise_item(self.conn, "extraction_failed", "low", "issue", self.issue["id"],
                                      f"One {key.rstrip('s').replace('_', ' ')} could not be used: {exc.errors()[0]['msg']}", {"item": item}, key=stable_id("x", dumps(item)))
                    continue
                save(parsed, item)

    def report(self, r: schemas.TradeReport, raw: dict) -> None:
        cites = self._evidence(r.evidence)
        located = [c for _, c in cites]
        anchor = located[0] if located else None
        rid = self._record_id("trade_report", r.symbol.upper() or normalise(r.company), anchor.passage_id if anchor else None, r.classification)
        problems: list[str] = []
        ret, profit, fees = (self._figure(v, located, n, problems) for v, n in ((r.return_text, "return"), (r.profit_text, "profit"), (r.fees_text, "fees")))
        capital, risk = (self._figure(v, located, n, problems) for v, n in ((r.capital_text, "capital"), (r.risk_text, "risk")))
        held = None if cites else "its quote was not found on the page"
        ok = self._save_record(rid, "trade_report", r.headline, "reported", r.confidence, raw, cites, ambiguity="; ".join(filter(None, [r.ambiguity.strip(), *problems])), held=held)
        cap_value, cap_unit = parse_quantity(capital)
        symbol = self._ticker(r.symbol, r.company) if cites else clean_symbol(r.symbol)
        nameless = r.classification in ("executed", "retrospective") and not symbol and not core(r.company)      # "a big winner I had in 1998" cannot be followed as a trade
        db.upsert(self.conn, "trade_report", {
            "record_id": rid, "symbol_text": symbol, "company_text": r.company.strip() or None,
            "direction": r.direction, "classification": "unnamed" if nameless else r.classification, "reported_state": r.state, "reported_outcome": r.outcome,
            "return_text": ret, "return_pct": parse_return(ret, r.outcome), "profit_text": profit, "profit_usd": parse_money(profit, r.outcome),
            "fees_text": fees, "fees_usd": parse_money(fees), "capital_text": capital,
            "capital_pct": cap_value if cap_unit == "pct_of_portfolio" else None, "risk_text": risk, "account": r.account}, key="record_id")
        self._terms(rid, [("setup", s.name, s.his_term) for s in r.setups] + [("sector", r.sector, False), ("industry", r.industry, False)] + [("theme", t, False) for t in r.themes])
        if not ok:
            self._flag_quote(rid, r.headline)
        self.conn.execute("DELETE FROM record WHERE id IN (SELECT record_id FROM trade_event WHERE report_id=?) AND verification NOT IN ('person_verified','disputed')", (rid,))
        self.conn.execute("DELETE FROM trade_reason WHERE report_id=?", (rid,))
        for n, e in enumerate(r.events):
            self._event(rid, n, e, r, ok)
        for n, x in enumerate(r.reasons):
            hit = self._find(x.passage, x.quote)
            if not hit or not x.answer.strip():
                self.counts["reasons_dropped"] += 1
                continue
            cid = stable_id("cit", rid, f"reason:{x.question}", hit.passage_id, hit.start)
            self.conn.execute("INSERT OR IGNORE INTO citation(id, record_id, field, passage_id, quote, char_start, char_end, matched) VALUES (?,?,?,?,?,?,?,?)",
                              (cid, rid, f"reason:{x.question}", hit.passage_id, hit.text, hit.start, hit.end, hit.matched))
            basis = "interpretation" if x.question == "learner_lesson" else x.basis
            self.conn.execute("INSERT INTO trade_reason(id, report_id, question, answer, basis, citation_id) VALUES (?,?,?,?,?,?)",
                              (stable_id("why", rid, n, x.question), rid, x.question, x.answer.strip(), basis, cid))

    def _event(self, report_id: str, n: int, e: schemas.TradeEvent, r: schemas.TradeReport, report_ok: bool) -> None:
        hit = self._find(e.passage, e.quote)
        located = [hit] if hit else []
        problems: list[str] = []
        price, quantity = self._figure(e.price_text, located, "price", problems), self._figure(e.quantity_text, located, "size", problems)
        date_text = self._figure(e.date_text, located, "date", problems)
        rid = self._record_id("trade_event", report_id, e.type, price or "", date_text or "", hit.passage_id if hit else n)
        executed = e.executed
        if e.type in ("planned_entry", "target", "initial_stop", "stop_move") and executed == "yes":
            executed = "no" if e.type == "planned_entry" else "unknown"      # a level is not a transaction
        kind = e.price_kind
        if kind == "fill" and (executed != "yes" or e.type in ("planned_entry", "target", "initial_stop", "stop_move", "hold", "commentary")):
            kind = "unknown"                                                 # a fill needs a stated transaction
        held = "its quote was not found on the page" if not hit else None if report_ok else "the trade it belongs to is held back"
        label = {"entry": "Entry", "add": "Added", "exit": "Exit", "partial_exit": "Partial exit", "planned_entry": "Planned buy point", "initial_stop": "Initial stop",
                 "stop_move": "Stop moved", "stop_hit": "Stop hit", "target": "Target", "target_hit": "Target reached", "reentry": "Re-entry", "hold": "Still holding",
                 "order_cancelled": "Order cancelled", "commentary": "Comment"}[e.type]
        self._save_record(rid, "trade_event", f"{label}{' at ' + price if price else ''}", "reported", r.confidence, e.model_dump(), [(None, h) for h in located],
                          ambiguity="; ".join(problems), held=held)
        p = parse_price(price)
        amount, unit = parse_quantity(quantity)
        weekend = (self.issue["publication_date"] or "") and date.fromisoformat(self.issue["publication_date"]).weekday() >= 5
        ahead = executed != "yes" and bool(_ANNOUNCED.search(e.quote) or (weekend and re.search(r"\bmonday\b", date_text or "", re.I)))          # on a Sunday, "buy point is Monday" is the next day
        when = resolve_event_date(date_text, self.issue["publication_date"], self.issue["date_precision"], ahead=ahead)
        db.upsert(self.conn, "trade_event", {
            "record_id": rid, "report_id": report_id, "seq": n, "type": e.type, "executed": executed, "date_text": date_text, "event_date": when.iso,
            "date_precision": when.precision, "price_text": price, "price_low": p.low, "price_high": p.high, "price_approx": int(p.approx), "price_kind": kind,
            "quantity_text": quantity, "quantity": amount, "quantity_unit": unit, "rationale": e.rationale.strip() or None}, key="record_id")

    def mention(self, m: schemas.Mention, raw: dict) -> None:
        cites = self._evidence(m.evidence)
        located = [c for _, c in cites]
        rid = self._record_id("mention", m.symbol.upper() or normalise(m.company), m.kind, located[0].passage_id if located else normalise(m.statement))
        problems: list[str] = []
        level, upside = self._figure(m.level_text, located, "level", problems), self._figure(m.upside_text, located, "upside", problems)
        ok = self._save_record(rid, "mention", m.headline, "paraphrase", m.confidence, raw, cites, ambiguity="; ".join(problems), held=None if cites else "its quote was not found on the page")
        db.upsert(self.conn, "mention", {"record_id": rid, "symbol_text": self._ticker(m.symbol, m.company), "company_text": m.company.strip() or None, "kind": m.kind, "stance": m.stance,
                                         "statement": m.statement.strip() or m.headline, "level_text": level, "upside_text": upside}, key="record_id")
        self._terms(rid, [("setup", s.name, s.his_term) for s in m.setups] + [("sector", m.sector, False)] + [("theme", t, False) for t in m.themes])
        if not ok:
            self._flag_quote(rid, m.headline)

    def market(self, m: schemas.MarketNote, raw: dict) -> None:
        cites = self._evidence(m.evidence)
        located = [c for _, c in cites]
        rid = self._record_id("market_note", m.tense, located[0].passage_id if located else None, located[0].start if located else normalise(m.what))
        problems: list[str] = []
        exposure = self._figure(m.exposure_text, located, "exposure", problems)
        low, high = parse_exposure(exposure)
        ok = self._save_record(rid, "market_note", m.headline, "paraphrase", m.confidence, raw, cites, ambiguity="; ".join(problems), held=None if cites else "its quote was not found on the page")
        blank = lambda v: v.strip() or None                  # noqa: E731
        db.upsert(self.conn, "market_note", {
            "record_id": rid, "tense": m.tense, "period_text": blank(m.period_text), "stance": m.stance, "what": m.what.strip() or m.headline, "assessment": blank(m.assessment),
            "indicators": dumps([i for i in m.indicators if i.strip()]), "indexes": dumps([i for i in m.indexes if i.strip()]), "price_volume": blank(m.price_volume),
            "posture": m.posture, "exposure_text": exposure, "exposure_low": low, "exposure_high": high, "exposure_move": m.exposure_move,
            "advises_cash": int(m.advises_cash), "forecast": blank(m.forecast), "trigger_text": blank(m.trigger_text), "later": blank(m.later)}, key="record_id")
        self._terms(rid, [("regime", t.name, t.his_term) for t in m.regimes] + [("market_topic", t.name, t.his_term) for t in m.topics])
        if not ok:
            self._flag_quote(rid, m.headline)

    def _note(self, domain: str, kind: str, headline: str, statement: str, speaker: str, speaker_name: str, tense: str, confidence: str, raw: dict,
              cites: list, terms: list[tuple[str, str, bool]], detail: dict, *, context: str = "", qualifiers: str = "",
              exceptions: str = "", evidence_type: str = "paraphrase", problems: list[str] = ()) -> None:
        located = [c for _, c in cites]
        rid = self._record_id("note", domain, kind, located[0].passage_id if located else None, located[0].start if located else normalise(statement))
        ok = self._save_record(rid, "note", headline, evidence_type, confidence, raw, cites, ambiguity="; ".join(problems), held=None if cites else "its quote was not found on the page")
        db.upsert(self.conn, "note", {
            "record_id": rid, "domain": domain, "kind": kind, "statement": statement.strip() or headline, "speaker": speaker, "speaker_name": speaker_name.strip() or None,
            "tense": tense, "context": context.strip() or None, "qualifiers": qualifiers.strip() or None, "exceptions": exceptions.strip() or None,
            "detail": dumps({k: v for k, v in detail.items() if v not in ("", [], None, False)})}, key="record_id")
        self._terms(rid, terms)
        if not ok:
            self._flag_quote(rid, headline)

    def sector(self, s: schemas.SectorNote, raw: dict) -> None:
        cites = self._evidence(s.evidence)
        self._note("sector", s.kind, s.headline, s.statement, "dan", "", s.tense, s.confidence, raw, cites,
                   [("sector", x, False) for x in s.sectors] + [("theme", x, False) for x in s.themes], {"stance": s.stance})

    def claim(self, c: schemas.Claim, raw: dict) -> None:
        cites = self._evidence(c.evidence)
        problems: list[str] = []
        figures = self._figure(c.figures_text, [x for _, x in cites], "figure", problems)
        self._note("aggregate_claim", "performance_claim", c.headline, c.statement, c.speaker, c.speaker_name, "retrospective", c.confidence, raw, cites, [],
                   {"figures_text": figures, "period_text": c.period_text.strip()}, evidence_type="reported", problems=problems)

    def note(self, n: schemas.Note, raw: dict) -> None:
        cites = self._evidence(n.evidence)
        located = [x for _, x in cites]
        problems: list[str] = []
        exposure = self._figure(n.exposure_text, located, "exposure", problems)
        low, high = parse_exposure(exposure)
        default = {"methodology": "method", "decision": "decision", "psychology": "psychology", "cash": "cash"}.get(n.domain, "lesson")
        detail = {"situation": n.situation.strip(), "inputs": [i for i in n.inputs if i.strip()], "alternatives": n.alternatives.strip(), "rationale": n.rationale.strip(),
                  "action": n.action.strip(), "invalidation": n.invalidation.strip(), "consequence": n.consequence.strip(), "signals": [s for s in n.signals if s.strip()],
                  "exposure_text": exposure, "exposure_low": low, "exposure_high": high, "personal_experience": n.personal_experience, "admits_mistake": n.admits_mistake,
                  "importance": n.importance, "importance_reason": n.importance_reason.strip()}
        self._note(n.domain, n.kind, n.headline, n.statement, n.speaker, n.speaker_name, n.tense, n.confidence, raw, cites,
                   [(default, t.name, t.his_term) for t in n.topics] + [("lesson", c, False) for c in n.lesson_categories], detail, context=n.context, qualifiers=n.qualifiers, exceptions=n.exceptions, problems=problems)

    def leftover(self, p: schemas.LeftoverPassage, raw: dict) -> None:
        pid = self.ids.get(p.passage.strip().strip("[]"))
        if pid is None:
            return
        if p.verdict == "routine":
            self.conn.execute("UPDATE passage SET routine=1 WHERE id=?", (pid,))
            self.counts["routine"] += 1
            return
        hit = self._find(p.passage, p.quote)
        self._note("other", "observation", p.headline, p.statement, p.speaker, "", "general", "medium", raw, [(None, hit)] if hit else [],
                   [("lesson", p.topic, False)], {})

    def _flag_quote(self, rid: str, headline: str) -> None:
        review.raise_item(self.conn, "quote", "medium", "record", rid, f"Held back because its quote is not on the page: {headline[:120]}", key="unmatched")


# ───────────────────────────── topics ─────────────────────────────

_SEARCH_ORDER = {
    "setup": ("setup", "indicator", "method"), "method": ("method", "setup", "indicator"), "decision": ("decision", "method", "setup"),
    "psychology": ("psychology", "cash"), "cash": ("cash", "method", "psychology"), "lesson": ("lesson", "method", "psychology", "cash", "setup", "indicator"),
    "regime": ("regime",), "market_topic": ("market_topic", "regime", "indicator"), "sector": ("sector",), "industry": ("industry", "sector"), "theme": ("theme", "sector"),
}
_compiled = {tid: pattern for tid, pattern in taxonomy.patterns()}


def match_term(conn: sqlite3.Connection, kind: str, name: str) -> str:
    """Use an existing topic when the name means the same thing; otherwise the archive adds a new one."""
    name = " ".join(name.split()).strip(" .,;:")[:80]
    slug = slugify(name)
    for k in _SEARCH_ORDER[kind]:
        known = db.rows(conn, "SELECT id, name, slug FROM term WHERE kind=?", (k,))
        for t in known:
            if t["slug"] == slug or t["slug"] == slug.removesuffix("s") or t["slug"] + "s" == slug:
                return t["id"]
        for t in known:
            if (p := _compiled.get(t["id"])) and p.fullmatch(name):
                return t["id"]
        for t in known:
            if len(name) > 6 and fuzz.ratio(t["name"].lower(), name.lower()) >= 92:
                return t["id"]
    return taxonomy.ensure(conn, kind, name)

