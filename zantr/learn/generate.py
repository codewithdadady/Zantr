"""Stage 6c: study material made from documented evidence.

Nothing is invented. A card blanks out words in a real quotation; a quiz asks what a passage says; a scenario stops a
documented trade before a documented decision. Anything ambiguous, low-confidence or contradictory is left out.
The prompt never contains anything dated after its cutoff. The answer is stored apart and only sent after a reply.
"""

from __future__ import annotations

import random
import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import date, timedelta

from rapidfuzz import fuzz

from .. import db
from ..analytics import trade_metrics
from ..taxonomy import patterns
from ..util import dumps, loads, normalise, stable_id

CARD_KINDS = {"rule", "tip", "warning", "lesson", "advice", "criteria", "trigger", "stop", "sizing", "management", "failure_sign", "exception", "reentry", "definition", "reflection", "opinion"}
_FIGURE = re.compile(r"(?<![\w.])\$?\d+(?:\.\d+)?(?:\s?%| percent|[- ]?(?:day|week|month|point)s?)?(?![\w%])", re.I)
_compiled = dict(patterns())
BLANK = "_____"


def _items(conn: sqlite3.Connection):
    seen: set[str] = set()

    def add(kind: str, topic_id: str | None, topic: str, prompt: dict, answer: dict, source_type: str, source_id: str, *, cutoff: str | None = None, key: str = "", same_as: str | None = None) -> None:
        """`same_as` is the wording an item is made from: a sentence printed in twenty issues gives one item, not twenty."""
        iid = stable_id("lrn", kind, normalise(same_as), key) if same_as else stable_id("lrn", kind, source_type, source_id, key)
        if iid in seen:
            return
        seen.add(iid)
        db.upsert(conn, "learning_item", {"id": iid, "kind": kind, "topic_id": topic_id, "topic": topic, "prompt": dumps(prompt), "answer": dumps(answer), "cutoff_date": cutoff,
                                          "made_by": "template", "source_type": source_type, "source_id": source_id, "status": "active"})
    return seen, add


def run(conn: sqlite3.Connection) -> dict:
    with db.transaction(conn):
        seen, add = _items(conn)
        _cards(conn, add)
        _turns(conn, add)
        _quizzes(conn, add)
        _judgement(conn, add)
        _trades(conn, add)
        _charts(conn, add)
        # Progress is kept by item id; an item whose source changed or vanished is retired, not deleted.
        for r in conn.execute("SELECT id FROM learning_item WHERE status='active' AND made_by='template'").fetchall():
            if r["id"] not in seen:
                conn.execute("UPDATE learning_item SET status='retired' WHERE id=?", (r["id"],))
    return {f"{r['kind']}_items": r["n"] for r in conn.execute("SELECT kind, COUNT(*) n FROM learning_item WHERE status='active' GROUP BY kind")}


def _shuffled(options: list[str], seed: str) -> list[str]:
    """The same order every time for one item, so a re-run does not change a question someone has seen."""
    out = sorted(set(options))
    random.Random(seed).shuffle(out)
    return out


# ───────────────────────────── flashcards ─────────────────────────────

def _notes(conn: sqlite3.Connection) -> list[dict]:
    rows = db.rows(conn, """
        SELECT r.id, r.headline, r.published_on, r.issue_id, r.confidence, r.ambiguity, n.*, c.quote, c.id citation_id, c.matched FROM note n JOIN record r ON r.id=n.record_id
        JOIN citation c ON c.id=(SELECT id FROM citation WHERE record_id=r.id AND passage_id IS NOT NULL ORDER BY field IS NOT NULL, id LIMIT 1)
        JOIN passage p ON p.id=c.passage_id JOIN page g ON g.id=p.page_id
        WHERE r.status='active' AND n.speaker='dan' AND n.domain IN ('methodology','decision','psychology','cash','lesson')
          AND NOT (g.text_method='ocr' AND COALESCE(g.ocr_confidence, 0) < 90) ORDER BY COALESCE(r.published_on,'9999'), r.id""")
    topics = defaultdict(list)
    for t in conn.execute("SELECT rt.record_id, t.id, t.name, t.kind FROM record_term rt JOIN term t ON t.id=rt.term_id ORDER BY (t.kind='lesson'), t.sort"):
        topics[t["record_id"]].append(dict(t))
    for r in rows:
        r["topics"] = topics[r["id"]]
    return rows


def blank_out(quote: str, topics: list[dict]) -> tuple[str, str] | None:
    """Hide the most telling part of a quotation: a figure if there is one, otherwise the name of its topic."""
    if len(quote.split()) < 6 or len(quote) > 420:
        return None
    figures = [m for m in _FIGURE.finditer(quote) if not re.fullmatch(r"(?:19|20)\d{2}", m.group(0))]
    if len(figures) == 1:
        m = figures[0]
        return quote[:m.start()] + BLANK + quote[m.end():], m.group(0)
    for t in topics:
        p = _compiled.get(t["id"])
        found = list(p.finditer(quote)) if p else []
        if found and len(found[0].group(0)) >= 4:
            hidden = quote
            for m in reversed([m for m in found if m.group(0).lower() == found[0].group(0).lower()]):      # one blank, one answer
                hidden = hidden[:m.start()] + BLANK + hidden[m.end():]
            return hidden, found[0].group(0)
    return None


def _cards(conn: sqlite3.Connection, add) -> None:
    for n in _notes(conn):
        if n["matched"] == "close" or (n["confidence"] or 0) < 0.5:
            continue
        topic = n["topics"][0] if n["topics"] else None
        name, tid = (topic["name"], topic["id"]) if topic else (n["domain"].capitalize(), None)
        back = {"quote": n["quote"], "explanation": n["statement"], "context": n["context"], "qualifiers": n["qualifiers"], "exceptions": n["exceptions"], "issue_id": n["issue_id"], "published_on": n["published_on"],
                "citation_id": n["citation_id"], "record_id": n["id"]}
        if n["kind"] in CARD_KINDS and (hidden := blank_out(n["quote"], n["topics"])):
            add("flashcard", tid, name, {"style": "blank", "text": hidden[0], "published_on": n["published_on"]}, {**back, "answer": hidden[1]}, "note", n["id"], key="blank", same_as=n["quote"])
        detail = loads(n["detail"], {})
        if n["domain"] == "decision" and detail.get("situation") and (detail.get("action") or detail.get("rationale")):
            add("flashcard", tid, name, {"style": "question", "text": f"{detail['situation'].rstrip('.')}. What did he do, and why?", "published_on": n["published_on"]},
                {**back, "answer": ". ".join(x.rstrip(".") for x in (detail.get("action"), detail.get("rationale")) if x) + "."}, "note", n["id"], key="decision", same_as=n["quote"])
        elif n["kind"] in CARD_KINDS:
            month = date.fromisoformat(n["published_on"]).strftime("%B %Y") if n["published_on"] else "an undated issue"
            about = {"criteria": "What did he look for", "trigger": "What was his trigger", "stop": "What did he say about the stop", "sizing": "How did he size it", "failure_sign": "What did he call a sign of failure",
                     "warning": "What did he warn about", "reentry": "What would bring him back"}.get(n["kind"], "What did he say")
            add("flashcard", tid, name, {"style": "question", "text": f"{name}, {month}. {about}?", "published_on": n["published_on"]}, {**back, "answer": n["statement"]}, "note", n["id"], key="recall", same_as=n["quote"])


# ───────────────────────────── quizzes ─────────────────────────────

CLASS_NAMES = {"executed": "A trade he says he made", "watchlist": "A stock to watch, not a trade", "planned": "A plan that waits for a trigger", "recommendation": "Advice to readers, with no trade of his own", "hypothetical": "A teaching example"}
CLASS_WHY = {"executed": "He says he bought or sold it himself.", "watchlist": "He names levels or likes the chart, but never says he bought.", "planned": "He says what he will do if something happens. Nothing has happened yet.",
             "recommendation": "He tells readers what to do without saying he did it.", "hypothetical": "It is an example, not something he did."}


def _quizzes(conn: sqlite3.Connection, add) -> None:
    for r in db.rows(conn, """
            SELECT r.id, r.published_on, r.issue_id, t.classification, t.symbol_text, c.quote, c.id citation_id FROM trade_report t JOIN record r ON r.id=t.record_id
            JOIN citation c ON c.id=(SELECT id FROM citation WHERE record_id=r.id AND field IS NULL ORDER BY id LIMIT 1)
            WHERE r.status='active' AND r.ambiguity IS NULL AND r.confidence >= 0.8 AND t.classification IN ('executed','watchlist','planned','recommendation','hypothetical') AND c.matched != 'close'"""):
        if len(r["quote"].split()) < 6:
            continue
        add("quiz", None, "Telling trades from ideas", {"question": "What does this passage document?", "quote": r["quote"], "published_on": r["published_on"], "options": list(CLASS_NAMES.values())},
            {"correct": CLASS_NAMES[r["classification"]], "explanation": CLASS_WHY[r["classification"]] + " A buy point or a rising price is never proof of a trade.", "issue_id": r["issue_id"], "citation_id": r["citation_id"], "record_id": r["id"]},
            "trade_report", r["id"], key="class", same_as=r["quote"])

    for kind, topic, question in (("setup", "Recognising setups", "Which setup does he name here?"), ("regime", "Reading the market", "How does he describe the market here?")):
        names = {t["id"]: t["name"] for t in db.rows(conn, "SELECT DISTINCT t.id, t.name FROM term t JOIN record_term rt ON rt.term_id=t.id JOIN record r ON r.id=rt.record_id WHERE t.kind=? AND r.status='active'", (kind,))}
        if len(names) < 3:
            continue                                # too few real alternatives for a fair question
        for r in db.rows(conn, """
                SELECT r.id, r.type, r.published_on, r.issue_id, t.id term_id, t.name, c.quote, c.id citation_id, (SELECT group_concat(term_id) FROM record_term x WHERE x.record_id=r.id) all_terms
                FROM record r JOIN record_term rt ON rt.record_id=r.id JOIN term t ON t.id=rt.term_id JOIN citation c ON c.id=(SELECT id FROM citation WHERE record_id=r.id AND passage_id IS NOT NULL ORDER BY field IS NOT NULL, id LIMIT 1)
                WHERE r.status='active' AND rt.basis='his_term' AND t.kind=? AND r.confidence >= 0.8 AND c.matched != 'close'""", (kind,)):
            pattern = _compiled.get(r["term_id"]) or re.compile(re.escape(r["name"]), re.I)
            if not pattern.search(r["quote"]) or len(r["quote"].split()) < 7:
                continue
            hidden = pattern.sub(BLANK, r["quote"])
            others = [n for i, n in names.items() if i != "setup:breakout" and i not in (r["all_terms"] or "") and not (_compiled.get(i) and _compiled[i].search(r["quote"]))]
            if len(others) < 2:
                continue
            options = _shuffled([r["name"], *_shuffled(others, r["id"])[:3]], r["id"])
            add("quiz", r["term_id"], topic, {"question": question, "quote": hidden, "published_on": r["published_on"], "options": options},
                {"correct": r["name"], "explanation": f"His own word was “{pattern.search(r['quote']).group(0)}”.", "quote": r["quote"], "issue_id": r["issue_id"], "citation_id": r["citation_id"], "record_id": r["id"]},
                r["type"], r["id"], key=r["term_id"], same_as=r["quote"])


def _unlike(right: Iterable[str], others: Iterable[str], seed: str, n: int = 3) -> list[str]:
    """Wrong answers nobody could defend: worded differently from everything that is right, and from each other."""
    right, out = [normalise(x) for x in right], []
    for o in _shuffled(list(others), seed):
        if all(fuzz.token_set_ratio(normalise(o), x) < 60 for x in (*right, *(normalise(x) for x in out))):
            out.append(o)
            if len(out) == n:
                break
    return out


CALM = ("criteria", "trigger", "stop", "sizing", "management", "definition", "tip")
_ALARM = re.compile(r"\b(?:not|never|no|avoid|fail\w*|don.t|warn\w*|danger\w*|los\w+|weak\w*|careful\w*|stop trading|get out|too (?:late|far|extended))\b", re.I)


def _judgement(conn: sqlite3.Connection, add) -> None:
    """Questions about understanding: what warns him, what he does in a situation, what went wrong. Right and wrong
    answers are all taken from what he documented. A question without enough clearly different answers is not asked."""
    notes = [n for n in _notes(conn) if n["matched"] != "close" and (n["confidence"] or 0) >= 0.8 and not n["ambiguity"]]

    def source(n: dict) -> dict:
        return {"issue_id": n["issue_id"], "citation_id": n["citation_id"], "record_id": n["id"]}

    calm = {n["quote"] for n in notes if n["kind"] in CALM and 5 < len(n["quote"].split()) and len(n["quote"]) <= 170 and not _ALARM.search(n["quote"])}
    for n in notes:
        if n["kind"] in ("failure_sign", "warning") and len(n["quote"]) <= 170 and len(wrong := _unlike([n["quote"]], calm, n["id"])) >= 2:
            add("quiz", None, "Warning signs", {"question": "Which of these is a warning?", "note": "All of them are his own sentences. One says when to be careful.", "options": _shuffled([n["quote"], *wrong], n["id"])},
                {"correct": n["quote"], "explanation": n["statement"], **source(n)}, "note", n["id"], key="sign", same_as=n["quote"])

    # Signs he names for staying out or for coming back. The two point in opposite directions, so the wrong answers are plainly wrong.
    for n in notes:
        signals = loads(n["detail"], {}).get("signals") or []
        topics = {t["id"] for t in n["topics"]}
        back = n["kind"] == "reentry" or "cash:getting-back-in" in topics
        out = bool(topics & {"cash:sitting-in-cash", "cash:cash-as-a-position", "cash:when-not-to-trade", "cash:reducing-exposure", "cash:protecting-capital"})
        if n["domain"] != "cash" or not signals or back == out:
            continue
        right, wrong = ("Start buying again", ["Sell everything", "Stay out and wait", "Sell short"]) if back else ("Step back and wait", ["Buy again, carefully", "Add to what he holds", "Buy the next dip"])
        add("quiz", None, "When a rule applies", {"question": "What do these signs tell him?", "situation": "He sees " + " and ".join(x.rstrip(".") for x in signals[:3]), "options": _shuffled([right, *wrong], n["id"])},
            {"correct": right, "explanation": n["statement"], **source(n)}, "note", n["id"], key="then", same_as=n["quote"])
    cases = []
    for n in notes:
        d = loads(n["detail"], {})
        if d.get("situation") and d.get("action") and fuzz.token_set_ratio(normalise(d["situation"]), normalise(d["action"])) < 50:      # an answer that repeats the question gives itself away
            cases.append((n, d["situation"].rstrip("."), d["action"]))
    for n, sees, does in cases:
        same = [x for _, s, x in cases if fuzz.token_set_ratio(normalise(s), normalise(sees)) >= 60]      # every answer he gave to this situation is right
        if len(wrong := _unlike(same, {x for _, _, x in cases}, f"{n['id']}then")) >= 2:
            add("quiz", None, "When a rule applies", {"question": "What did he do?", "situation": sees, "options": _shuffled([does, *wrong], n["id"])},
                {"correct": does, "explanation": n["statement"], **source(n)}, "note", n["id"], key="did", same_as=n["quote"])

    said = defaultdict(lambda: defaultdict(list))
    for w in db.rows(conn, "SELECT er.episode_id, w.question, w.answer, w.citation_id, r.id, r.issue_id FROM trade_reason w JOIN episode_report er ON er.report_id=w.report_id JOIN record r ON r.id=w.report_id "
                           "WHERE r.status='active' AND w.basis != 'interpretation' AND w.question IN ('went_wrong','his_lesson','exit','warning') AND w.citation_id IS NOT NULL ORDER BY r.published_on, w.id"):
        said[w["episode_id"]][w["question"]].append(w)
    lessons = {n["statement"] for n in notes if n["kind"] == "lesson"}
    asked: Counter = Counter()
    for ep in db.rows(conn, "SELECT e.id, e.symbol, e.entry_date, e.exit_date, e.first_seen_on FROM episode e WHERE e.outcome='loss' ORDER BY COALESCE(e.entry_date, e.first_seen_on), e.id"):
        own = said[ep["id"]]
        for question, text, pool in (("went_wrong", "What does he say went wrong?", ("went_wrong", "exit")), ("his_lesson", "What does he take from it?", ("his_lesson",))):
            if not own[question]:
                continue
            w = own[question][-1]
            others = {x["answer"] for e, kinds in said.items() if e != ep["id"] for k in pool for x in kinds[k]} | (lessons if question == "his_lesson" else set())
            wrong = _unlike([x["answer"] for kind in own.values() for x in kind], others, f"{ep['id']}{question}")
            if len(wrong) < 2 or asked[w["answer"]] >= 3:             # he often gives the same reason; three questions about one reason are enough
                continue
            asked[w["answer"]] += 1
            when = " to ".join(d for d in (ep["entry_date"], ep["exit_date"]) if d) or f"first named {ep['first_seen_on']}"
            add("quiz", None, "Learning from mistakes", {"question": text, "situation": f"{ep['symbol']} ended in a loss", "dates": when, "options": _shuffled([w["answer"], *wrong], ep["id"])},
                {"correct": w["answer"], "explanation": "That is his own account. The other answers belong to other trades.", "issue_id": w["issue_id"], "citation_id": w["citation_id"], "episode_id": ep["id"]}, "episode", ep["id"], key=question)


def _turns(conn: sqlite3.Connection, add) -> None:
    """One card for each time his view of the market turned. The weeks in which he repeats himself give no card."""
    last = None
    for m in db.rows(conn, """
            SELECT r.id, r.published_on, r.issue_id, r.confidence, m.what, m.assessment, m.stance, m.exposure_text, c.quote, c.id citation_id FROM market_note m JOIN record r ON r.id=m.record_id
            JOIN citation c ON c.id=(SELECT id FROM citation WHERE record_id=r.id AND passage_id IS NOT NULL ORDER BY field IS NOT NULL, id LIMIT 1)
            WHERE r.status='active' AND m.tense='contemporaneous' AND m.stance IN ('bullish','bearish','neutral') AND r.published_on IS NOT NULL AND m.forecast IS NULL ORDER BY r.published_on, r.id"""):
        if last and m["stance"] != last and (m["confidence"] or 0) >= 0.8:
            month = date.fromisoformat(m["published_on"]).strftime("%B %Y")
            seen = ". ".join(x.strip().rstrip(".") for x in (m["what"], m["assessment"], f"Share invested: {m['exposure_text']}" if m["exposure_text"] else None) if x) + "."
            add("flashcard", None, "When the market turns", {"style": "question", "text": f"{month}. His view goes from {last} to {m['stance']}. What does he see?", "published_on": m["published_on"]},
                {"answer": seen, "quote": m["quote"], "explanation": "", "context": None, "qualifiers": None, "exceptions": None, "issue_id": m["issue_id"], "published_on": m["published_on"], "citation_id": m["citation_id"], "record_id": m["id"]},
                "market_note", m["id"], key="turn", same_as=f"{last} {m['stance']} {m['quote']}")
        last = m["stance"]


# ───────────────────────────── trades: arithmetic and decisions ─────────────────────────────

OPTIONS = {"entry": ["Enter", "Wait for a better price", "Stay in cash"], "open": ["Hold", "Add", "Take part of it off", "Exit completely", "Move the stop"]}
DID = {"entry": "Enter", "reentry": "Enter", "add": "Add", "partial_exit": "Take part of it off", "exit": "Exit completely", "stop_move": "Move the stop"}


def _money(v: float) -> str:
    return f"{v:g}" if abs(v - round(v, 3)) < 1e-9 else f"{v:.2f}"


def _trades(conn: sqlite3.Connection, add) -> None:
    reasons = defaultdict(list)
    for w in db.rows(conn, "SELECT er.episode_id, w.question, w.answer, w.basis, w.citation_id, r.published_on, r.issue_id FROM trade_reason w JOIN episode_report er ON er.report_id=w.report_id JOIN record r ON r.id=w.report_id"):
        reasons[w["episode_id"]].append(w)
    for ep in db.rows(conn, "SELECT e.*, c.name company FROM episode e LEFT JOIN company c ON c.id=e.company_id"):
        events = db.rows(conn, "SELECT * FROM episode_event WHERE episode_id=? ORDER BY seq", (ep["id"],))
        metrics = trade_metrics.load(conn, ep["id"])
        cites = {r["episode_event_id"]: dict(r) for r in conn.execute(
            "SELECT s.episode_event_id, c.id citation_id, c.quote, r.issue_id, r.published_on FROM episode_event_source s JOIN record r ON r.id=s.event_record_id JOIN citation c ON c.record_id=r.id WHERE s.episode_event_id IN (SELECT id FROM episode_event WHERE episode_id=?) ORDER BY r.published_on DESC", (ep["id"],))}
        _arithmetic(add, ep, metrics, cites, events)
        _scenarios(conn, add, ep, events, metrics, cites, reasons[ep["id"]])


def _arithmetic(add, ep: dict, metrics: dict, cites: dict, events: list[dict]) -> None:
    r, risk = metrics["r_multiple"], metrics["initial_risk_pct"]
    if r["value"] is None or "per_share" not in risk["detail"] or r["detail"].get("approximate") or metrics["return_pct"]["detail"].get("basis") != "one entry, one exit" or metrics["return_pct"]["detail"].get("split"):
        return
    entry, stop = risk["detail"]["entry"], risk["detail"]["stop"]
    left = next(e for e in reversed(events) if e["type"] in ("exit", "stop_hit") and e["executed"] == "yes")
    right = f"{r['value']:+.1f}R"
    wrong = {f"{v:+.1f}R" for v in (r["value"] * 2, r["value"] / 2, -r["value"], r["value"] + 1, metrics["return_pct"]["value"] / 10)} - {right}
    cite = cites.get(left["id"]) or {}
    add("quiz", None, "Risk and R", {"question": f"He {'bought' if ep['direction'] == 'long' else 'sold short'} {ep['symbol']} at {_money(entry)} with a first stop at {_money(stop)} and closed it at {_money(left['price_low'])}. What was the result in R?",
                                     "note": "A calculation exercise. The three prices are documented; the wrong answers are generated.", "published_on": ep["last_seen_on"], "options": _shuffled([right, *sorted(wrong)[:3]], ep["id"])},
        {"correct": right, "explanation": f"The risk was {_money(risk['detail']['per_share'])} a share, the result {_money(abs(left['price_low'] - entry))}. Divide the result by the original risk. A stop moved later does not change the divisor.",
         "issue_id": cite.get("issue_id"), "citation_id": cite.get("citation_id"), "episode_id": ep["id"]}, "episode", ep["id"], key="r")


def _scenarios(conn: sqlite3.Connection, add, ep: dict, events: list[dict], metrics: dict, cites: dict, reasons: list[dict]) -> None:
    """Stop the clock the day before a documented decision."""
    for n, e in enumerate(events):
        if e["executed"] != "yes" and e["type"] != "stop_move" or e["type"] not in DID or e["date_precision"] != "day":
            continue
        cutoff = (date.fromisoformat(e["event_date"]) - timedelta(days=1)).isoformat()
        known = [p for p in events[:n] if (p["event_date"] or "9999") <= cutoff and p["date_precision"] == "day" and p["executed"] != "unknown"] + \
                [p for p in events if p["type"] in ("planned_entry", "initial_stop", "target") and (p["first_published_on"] or "9999") <= cutoff]
        context = db.rows(conn, "SELECT r.headline, r.published_on, m.what, m.assessment, m.stance FROM market_note m JOIN record r ON r.id=m.record_id WHERE r.status='active' AND m.tense='contemporaneous' AND r.published_on<=? AND r.published_on>=? ORDER BY r.published_on DESC LIMIT 3",
                          (cutoff, (date.fromisoformat(cutoff) - timedelta(days=30)).isoformat()))
        ideas = db.rows(conn, "SELECT r.headline, r.published_on, t.classification FROM trade_report t JOIN record r ON r.id=t.record_id WHERE r.status='active' AND t.company_id=? AND t.classification NOT IN ('executed','retrospective') AND r.published_on<=? ORDER BY r.published_on DESC LIMIT 3",
                        (ep["company_id"], cutoff))
        entering = e["type"] in ("entry", "reentry")
        if not (known or context or ideas) or (not entering and not any(p["type"] in ("entry", "reentry") for p in known)):
            continue                                # too little was known beforehand to judge anything
        why = {"entry": "entry", "reentry": "entry", "add": "add", "partial_exit": "reduce", "exit": "exit", "stop_move": "stop_change"}[e["type"]]
        cite = cites.get(e["id"]) or {}
        later = [x for x in events[n + 1:]]
        said = [w for w in reasons if w["question"] == why]
        add("scenario", None, "Entering" if entering else "Managing a position",
            {"symbol": ep["symbol"], "company": ep["company"], "direction": ep["direction"], "cutoff": cutoff, "options": OPTIONS["entry" if entering else "open"],
             "known": [{"type": p["type"], "date": p["event_date"] if p["date_precision"] == "day" else None, "price": p["price_text"], "executed": p["executed"]} for p in sorted({p["id"]: p for p in known}.values(), key=lambda p: p["seq"])],
             "market": context, "ideas": ideas},
            {"did": DID[e["type"]], "event": {"type": e["type"], "date": e["event_date"], "price": e["price_text"], "rationale": e["rationale"]}, "why": [{"answer": w["answer"], "basis": w["basis"], "citation_id": w["citation_id"]} for w in said],
             "later": [{"type": x["type"], "date": x["event_date"], "price": x["price_text"]} for x in later], "state": ep["state"], "outcome": ep["outcome"], "return_pct": metrics["return_pct"]["value"], "r": metrics["r_multiple"]["value"],
             "citation_id": cite.get("citation_id"), "quote": cite.get("quote"), "issue_id": cite.get("issue_id"), "episode_id": ep["id"],
             "note": "What he did is one answer, not the only good one. A profit does not prove a decision was right, and a loss does not prove it was wrong."},
            "episode", ep["id"], cutoff=cutoff, key=f"{e['type']}:{e['event_date']}")


# ───────────────────────────── chart reading ─────────────────────────────

def _charts(conn: sqlite3.Connection, add) -> None:
    from ..market import prices
    for ep in db.rows(conn, "SELECT e.*, c.name company FROM episode e LEFT JOIN company c ON c.id=e.company_id WHERE e.entry_precision='day' AND e.direction != 'unknown'"):
        events = db.rows(conn, "SELECT * FROM episode_event WHERE episode_id=? ORDER BY seq", (ep["id"],))
        entry = next((e for e in events if e["type"] in ("entry", "reentry") and e["executed"] == "yes" and e["price_low"] is not None and e["price_low"] == e["price_high"]), None)
        cutoff = (date.fromisoformat(ep["entry_date"]) - timedelta(days=1)).isoformat()
        w = prices.window(conn, ep["company_id"], ep["symbol"], ep["entry_date"], ep["entry_date"], before=120, after=60)
        if entry is None or w is None or sum(b["date"] <= cutoff for b in w.bars) < 30:
            continue
        fit = prices.fits(conn, w, entry["price_low"], ep["entry_date"])
        if not fit.ok:
            continue
        setups = [t["name"] for t in conn.execute("SELECT t.name FROM episode_term et JOIN term t ON t.id=et.term_id WHERE et.episode_id=? AND t.kind='setup' AND et.basis='his_term'", (ep["id"],))]     # his own words only: the answer says what he calls it
        stop = next((e for e in events if e["type"] == "initial_stop" and e["price_low"] is not None), None)
        add("chart", None, "Reading charts", {"series_id": w.series["id"], "from": w.bars[0]["date"], "cutoff": cutoff, "direction": ep["direction"], "source": w.series["source"], "adjustment": w.series["adjustment"],
                                              "tasks": ["Mark where you would buy.", "Mark where you would put the first stop.", "Say what you see."]},
            {"symbol": ep["symbol"], "company": ep["company"], "entry": {"date": ep["entry_date"], "price": entry["price_low"] / fit.factor, "printed": entry["price_text"]},
             "stop": {"price": stop["price_low"] / fit.factor, "printed": stop["price_text"]} if stop else None, "setups": setups, "to": w.bars[-1]["date"], "outcome": ep["outcome"], "episode_id": ep["id"]},
            "episode", ep["id"], cutoff=cutoff, key="chart")
