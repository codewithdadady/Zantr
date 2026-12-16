"""What can be read without AI because he always writes it the same way: his oscillator, lists of stocks with prices, and the
line on overall market conditions. Records made here carry the pass name "rules" and the same evidence as all others."""

from __future__ import annotations

import re
import sqlite3

from .. import VERSIONS, db
from ..evidence import sentences
from ..taxonomy import NOT_SYMBOLS, is_index
from ..util import stable_id

# ───────────────────────────── the oscillator ─────────────────────────────

_TOOL = re.compile(r"oscill?ator|mcclellan|short[- ]term (?:trading|timing) (?:tool|indicator)", re.I)
_OTHER = re.compile(r"trend index|summation|\btick\b|stochastic|\bvix\b|volatility index", re.I)
_LEVEL = re.compile(r"(?P<sign>\bplus|\bminus|\bnegative|\bpositive|(?<![\w.])[+\-–—])\s?(?P<n>\d{1,3}(?:\.\d{1,2})?)(?![\d%]|\s*(?:points?|percent|days?|weeks?|years?|minutes?|hours?)\b)", re.I)
_GIVEN = re.compile(r"(?:\b(?:at|of|to|is|was|stands|sits|reads|reading)|\bdown|\bup)(?:\s+(?:an?|around|about|roughly|only|just|still|near|nearly|over))?(?:\s+(?:whopping|staggering|neutral|reasonable|modest|more|mere|meager|record|lofty|extreme))*\s*$", re.I)
_LIMIT = re.compile(r"\b(?:below|above|under|beyond|than|until|from|the|nears?|reach(?:es|ed)?|like|by|hits?|between|or|and|begins? at|starts? at|start around|past|toward|towards|prior|over)\s*$", re.I)
_TODAY = re.compile(r"\b(?:clos\w+|finish\w+|ended|stands?|sits?|now|tonight|today|currently|friday|pegged|registered|came in)\b", re.I)
_RULE = re.compile(r"\b(?:usually|often|typically|when|whenever|could|might|may|should|would|last time|next|record lows? set|if|most of the time|begins?|starts?)\b", re.I)


def oscillator(text: str) -> tuple[float, str, int, int] | None:
    """The level he reports for the day, with its sentence. Rules of thumb ("below minus 60 usually brings a rally") are not readings."""
    best, best_score, about = None, 0.0, False
    for a, b in sentences(text):
        part = text[a:b]
        named = bool(_TOOL.search(part))
        about = about or named                             # "My oscillator turned up today. It closed at plus 12."
        if not about or (_OTHER.search(part) and not named):
            continue
        for m in _LEVEL.finditer(part):
            left, after = part[max(0, m.start() - 70):m.start()], part[m.end():m.end() + 22]
            score = 2.0 * bool(_GIVEN.search(left[-40:])) + 1.5 * bool(_TODAY.search(left)) + 2.5 * bool(re.match(r"\W{0,2}(?:today|tonight|on friday)", after, re.I)) + 0.5 * named
            score -= 4 * bool(_LIMIT.search(left[-16:])) + 2 * bool(_RULE.search(left[-45:])) + 3 * bool(re.match(r"\W{0,2}(?:yesterday|area|zone|level|range|or (?:lower|higher|more|less|so)|on (?:thursday|monday|tuesday|wednesday))", after, re.I))
            score -= 1.5 * bool(re.match(r"\W{0,2}(?:mid-?day|intra-?day|during the day|early)", after, re.I))
            score -= 4 * bool(re.match(r"[^.]{0,40}\b(?:ago|was hit|were seen|in (?:19|20)\d\d|last (?:year|month|summer|fall|winter|spring|january|february|march|april|may|june|july|august|september|october|november|december))\b", part[m.end():m.end() + 60], re.I))
            value = float(m["n"]) * (-1 if m["sign"].lower() in ("minus", "negative", "-", "–", "—") else 1)
            if score > best_score and abs(value) <= 160:
                best, best_score = (value, m[0], a, b), score
    return best if best_score >= 2 else None


# ───────────────────────────── stocks with prices ─────────────────────────────

_PRICED = re.compile(r"(?<![\w$.&/-])(?P<s>[A-Z]{1,5})\)?,?\s+(?:(?:is|now|right|only|buy|pivot|trigger|as it)\s+)?(?:(?:at|around|near|over|above|through|past|on a move (?:over|above|through))\s+)?(?:about\s+|around\s+)?(?P<p>\$\s?\d{1,4}(?:[.,]\d+)?(?:\s\d{1,2}/\d{1,2})?)(?![\d%]|\s*(?:million|billion|mil|bil|per|each|a share)\b)")
_SELL = re.compile(r"\b(?:stop(?:s|ped)?|sold|sell|short|down|lost|loss|target|bought|added|portfolio|earn\w*|revenue|per share)\b", re.I)


def priced(text: str) -> list[tuple[str, str]]:
    """"FNSR at $39, MANU at $54, MMC at $109": three or more in one sentence are his list of levels to watch."""
    found = [(m["s"], m["p"].strip()) for m in _PRICED.finditer(text) if m["s"] not in NOT_SYMBOLS and not is_index(m["s"])]
    return list(dict(found).items()) if len(found) >= 3 and not _SELL.search(text) else []


# ───────────────────────────── overall market conditions ─────────────────────────────

_HEADER = re.compile(r"^\W*overall market conditions?\s*:?\s*(?P<v>[A-Za-z][^\n]{4,160})$", re.I)


def _entries(conn: sqlite3.Connection, issue: dict, passages: list[dict]) -> tuple[dict, tuple | None]:
    reports, market, level = [], [], None
    for p in passages:
        if m := _HEADER.match(p["text"].strip()):
            says, low = m["v"].strip(), m["v"].lower()
            chop = "chop" in low
            careful = re.search(r"caution|careful|defens|danger", low)
            market.append({"headline": f"Overall market conditions: {says}", "tense": "contemporaneous", "period_text": "", "stance": "bearish" if "extreme caution" in low or "bear" in low else "bullish" if re.search(r"strong|bull|favou?rable|positive", low) else "mixed",
                           "what": says, "assessment": "", "indicators": [], "indexes": [], "price_volume": "", "posture": "defensive" if careful else "unknown", "exposure_text": "", "exposure_move": "unknown", "advises_cash": False,
                           "forecast": "", "trigger_text": "", "later": "", "regimes": [{"name": "Sideways or choppy market", "his_term": True}] if chop else [], "topics": [], "confidence": "high", "evidence": [{"passage": p["id"], "quote": p["text"].strip()}]})
        if level is None and (hit := oscillator(p["text"])):
            level = (p["id"], *hit)
        for a, b in sentences(p["text"]):
            quote = p["text"][a:b]
            for symbol, price in priced(quote):
                reports.append({"headline": f"{symbol} at {price}, on his list of levels to watch", "symbol": symbol, "company": "", "exchange": "", "direction": "unknown", "classification": "watchlist", "state": "unknown", "outcome": "unknown",
                                "return_text": "", "profit_text": "", "fees_text": "", "capital_text": "", "risk_text": "", "setups": [], "sector": "", "industry": "", "themes": [], "ambiguity": "", "confidence": "high", "account": "readers",
                                "evidence": [{"passage": p["id"], "quote": quote}], "reasons": [],
                                "events": [{"type": "planned_entry", "executed": "no", "date_text": "", "price_text": price, "price_kind": "unknown", "quantity_text": "", "rationale": "", "passage": p["id"], "quote": quote}]})
    return {"reports": reports, "market_notes": market}, level


def run(conn: sqlite3.Connection) -> dict:
    from ..ai.records import Writer
    from .runner import is_done, mark
    made = levels = 0
    for issue in db.rows(conn, "SELECT * FROM issue WHERE id=edition_group AND word_count > 0"):
        if is_done(conn, "rules", issue["id"], VERSIONS["rules"], issue["text_hash"] or ""):
            continue
        passages = db.rows(conn, "SELECT id, kind, text FROM passage WHERE issue_id=? AND kind NOT IN ('chart_label','table') ORDER BY ordinal", (issue["id"],))
        data, level = _entries(conn, issue, passages)
        with db.transaction(conn):
            writer = Writer(conn, issue, "rules", passages)
            writer.add(data, {p["id"]: p["id"] for p in passages}, None)
            writer.finish()
            conn.execute("DELETE FROM reading WHERE issue_id=?", (issue["id"],))
            if level:
                pid, value, text, a, b = level
                conn.execute("INSERT INTO reading(id, issue_id, passage_id, name, value, value_text, char_start, char_end, published_on) VALUES (?,?,?,'oscillator',?,?,?,?,?)",
                             (stable_id("rdg", issue["id"], "oscillator"), issue["id"], pid, value, text, a, b, issue["publication_date"]))
                levels += 1
            mark(conn, "rules", issue["id"], VERSIONS["rules"], issue["text_hash"] or "")
        made += writer.counts["accepted"]
    return {"records_by_rule": made, "oscillator_readings": db.scalar(conn, "SELECT COUNT(*) FROM reading")}
