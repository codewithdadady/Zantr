"""Stage 2c: what can only be seen across issues - repeated editions, boilerplate, logos - plus wording tags and
stock symbols found by pattern. All deterministic; no AI involved."""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date

from .. import db
from ..taxonomy import INDEX_SYMBOLS, NOT_SYMBOLS, patterns
from ..util import digest, words
from . import review
from .corrections import apply_to_record

Log = Callable[..., None]
SKETCH = 96


# ───────────────────────────── copies and overlapping editions ─────────────────────────────

def _shingles(text: str) -> set[int]:
    w = words(text)
    return {int(digest(*w[i:i + 5])[:12], 16) for i in range(max(0, len(w) - 4))}


def _clearly_apart(a: dict, b: dict) -> bool:
    """Both dates are known to the day and more than ten days apart: he reused text, it is not the same issue twice."""
    if a["date_precision"] != "day" or b["date_precision"] != "day" or not a["publication_date"] or not b["publication_date"]:
        return False
    return abs((date.fromisoformat(a["publication_date"]) - date.fromisoformat(b["publication_date"])).days) > 10


def find_editions(conn: sqlite3.Connection, log: Log) -> dict:
    issues = db.rows(conn, "SELECT id, publication_date, date_precision, text_hash, word_count FROM issue WHERE word_count >= 40 ORDER BY id")
    sketches: dict[str, list[int]] = {}
    sets: dict[str, set[int]] = {}
    index: dict[int, list[str]] = defaultdict(list)
    for issue in issues:
        text = " ".join(r["text"] for r in conn.execute("SELECT text FROM passage WHERE issue_id=? AND kind != 'chart_label' AND boilerplate=0 ORDER BY ordinal", (issue["id"],)))
        s = _shingles(text)
        sets[issue["id"]] = s
        sketches[issue["id"]] = sorted(s)[:SKETCH]
        for v in sketches[issue["id"]]:
            index[v].append(issue["id"])
    shared: Counter = Counter()
    for members in index.values():
        if 2 <= len(members) <= 60:
            for i, a in enumerate(members):
                for b in members[i + 1:]:
                    shared[(a, b) if a < b else (b, a)] += 1
    by_id = {i["id"]: i for i in issues}
    pairs: dict[tuple[str, str], tuple[str, float]] = {}
    by_hash: dict[str, list[str]] = defaultdict(list)
    for i in issues:
        by_hash[i["text_hash"]].append(i["id"])
    for members in by_hash.values():
        for b in members[1:]:
            pairs[(members[0], b) if members[0] < b else (b, members[0])] = ("same_text", 1.0)
    for (a, b), n in shared.items():
        if (a, b) in pairs or n < SKETCH * 0.12:
            continue
        sim = len(sets[a] & sets[b]) / max(1, len(sets[a] | sets[b]))
        if sim >= 0.85 or (sim >= 0.35 and not _clearly_apart(by_id[a], by_id[b])):
            pairs[(a, b)] = ("near_copy" if sim >= 0.85 else "overlap", round(sim, 3))

    decided = {(r["issue_a"], r["issue_b"]): r["decision"] for r in db.rows(conn, "SELECT * FROM copy_decision")}
    for pair in decided:
        if pair[0] in by_id and pair[1] in by_id:
            pairs.setdefault(pair, ("overlap", round(len(sets[pair[0]] & sets[pair[1]]) / max(1, len(sets[pair[0]] | sets[pair[1]])), 3)))
    keep: set[str] = set()
    with db.transaction(conn):
        conn.execute("DELETE FROM issue_overlap")
        for (a, b), (kind, sim) in pairs.items():
            da, db_ = by_id[a]["publication_date"], by_id[b]["publication_date"]
            same_day = da is not None and da == db_
            close = da is None or db_ is None or abs((date.fromisoformat(da) - date.fromisoformat(db_)).days) <= 1
            # Same words and no disagreement about the date: one issue saved twice. Anything less is left for a person.
            decision = decided.get((a, b)) or ("same_edition" if (kind == "same_text" and close) or (kind == "near_copy" and same_day) else "pending")
            conn.execute("INSERT INTO issue_overlap(issue_a, issue_b, kind, similarity, decision) VALUES (?,?,?,?,?)", (a, b, kind, sim, decision))
            if decision == "pending":
                what = {"same_text": "have identical text but different dates", "near_copy": "are almost identical", "overlap": "share long stretches of text"}[kind]
                keep.add(review.raise_item(conn, "duplicate", "medium", "issue", a, f"Two issues {what} ({sim:.0%} alike). Are they the same edition?", {"other": b, "similarity": sim}, key=b))
        review.clear(conn, "duplicate", "issue", keep=keep)
        groups = _join_copies(conn)
    return {"issue_pairs_alike": len(pairs), "distinct_issues": groups}


def _join_copies(conn: sqlite3.Connection) -> int:
    """Copies share one group, named after the copy that counts: one a person has worked on, else one that was already read,
    else one whose file is still there. What was read from the others is set aside, so nothing is counted twice, and it comes
    back when the issues are separated again."""
    parent = {r["id"]: r["id"] for r in conn.execute("SELECT id FROM issue")}

    def root(x: str) -> str:
        while parent[x] != x:
            x = parent[x]
        return x

    for r in db.rows(conn, "SELECT issue_a, issue_b FROM issue_overlap WHERE decision='same_edition'"):
        a, b = root(r["issue_a"]), root(r["issue_b"])
        if a != b:
            parent[max(a, b)] = min(a, b)
    members: dict[str, list[str]] = defaultdict(list)
    for i in parent:
        members[root(i)].append(i)
    checked = {r["issue_id"] for r in conn.execute("SELECT DISTINCT issue_id FROM record WHERE verification IN ('person_verified','disputed') OR status='rejected'")}
    read = {r["unit_id"].split(":")[0] for r in conn.execute("SELECT unit_id FROM checkpoint WHERE stage='extract' AND status='done'")}
    gone = {r["id"] for r in conn.execute("SELECT i.id FROM issue i JOIN source_file f ON f.id=i.file_id WHERE f.status='missing'")}
    # Saved under two dates: the copy whose date is also the date of its charts is the right one.
    fits = {r["id"] for r in conn.execute("SELECT i.id FROM issue i, json_each(i.date_candidates, '$.dates') d WHERE json_extract(d.value, '$.where')='charts' AND json_extract(d.value, '$.iso')=i.publication_date")}
    for group in members.values():
        counts = min(group, key=lambda i: (i not in checked, i not in fits, i not in read, i in gone, i))
        conn.executemany("UPDATE issue SET edition_group=? WHERE id=? AND edition_group != ?", [(counts, i, counts) for i in group])
    conn.execute("UPDATE record SET status='copy' WHERE status IN ('active','held') AND issue_id IN (SELECT id FROM issue WHERE id != edition_group)")
    back = [r["id"] for r in conn.execute("SELECT id FROM record WHERE status='copy' AND issue_id IN (SELECT id FROM issue WHERE id = edition_group)")]
    for rid in back:
        conn.execute("UPDATE record SET status=CASE WHEN held_reason IS NULL THEN 'active' ELSE 'held' END WHERE id=?", (rid,))
        apply_to_record(conn, rid)
    conn.execute("UPDATE issue SET status=(SELECT g.status FROM issue g WHERE g.id=issue.edition_group) WHERE id != edition_group AND status != 'unreadable'")
    unread = [(r["id"],) for r in conn.execute("SELECT id FROM issue WHERE id=edition_group AND status IN ('extracted','partial','extracting')") if r["id"] not in read]
    conn.executemany("UPDATE issue SET status='parsed' WHERE id=?", unread)                 # it only shared the reading of its copy
    return len(members)


# Wording that belongs to its week: a position, an exposure, a reading of the market. "I am 80% in cash" printed in
# twenty issues says twenty different things, so such a line is never house text, however often it repeats.
_OF_ITS_WEEK = re.compile(
    r"\b(?:I|we|I've|we've|my|our)\b[^.]*\b(?:bought|buying|sold|selling|shorted|covered|added|trimmed|hold|holding|own|stopped out|raised|lowered|cash|invested|exposure|margin|sidelines?)\b"
    r"|\b(?:the|this|sample) (?:stock )?market (?:is|was|has|remains|looks|continues|needs|keeps)\b|\b\d+\s?(?:%|percent) (?:in )?(?:cash|invested|long|short)\b|\b(?:all|mostly|fully) (?:in )?(?:cash|invested)\b",
    re.I)


def _of_its_week(text: str) -> bool:
    return bool(_OF_ITS_WEEK.search(text)) or any(p.search(text) for tid, p in patterns() if tid.startswith("regime:"))


def mark_repeats(conn: sqlite3.Connection) -> dict:
    """A passage printed word for word in many issues is masthead or house text. It stays searchable and countable."""
    total = db.scalar(conn, "SELECT COUNT(DISTINCT edition_group) FROM issue") or 0
    limit = max(5, int(total * 0.15))
    repeated = db.rows(conn, "SELECT p.norm_hash, MIN(p.text) text FROM passage p JOIN issue i ON i.id=p.issue_id "
                             "WHERE p.kind != 'chart_label' GROUP BY p.norm_hash HAVING COUNT(DISTINCT i.edition_group) >= ?", (limit,))
    house = [(r["norm_hash"],) for r in repeated if not _of_its_week(r["text"])]
    with db.transaction(conn):
        conn.execute("UPDATE passage SET boilerplate=0 WHERE boilerplate=1")
        conn.executemany("UPDATE passage SET boilerplate=1 WHERE norm_hash=?", house)
        conn.execute("UPDATE issue SET title=NULL WHERE title IN (SELECT title FROM issue GROUP BY title HAVING COUNT(*) >= ?)", (max(20, limit),))      # the name of the web page, not of the letter
        conn.execute("UPDATE chart_asset SET kind='logo' WHERE sha256 IN (SELECT c.sha256 FROM chart_asset c JOIN issue i ON i.id=c.issue_id "
                     "GROUP BY c.sha256 HAVING COUNT(DISTINCT i.edition_group) >= ?)", (limit,))
    return {"repeated_passages": db.scalar(conn, "SELECT COUNT(*) FROM passage WHERE boilerplate=1")}


# ───────────────────────────── wording tags ─────────────────────────────

def tag_passages(conn: sqlite3.Connection, issue_ids: list[str]) -> dict:
    compiled = patterns()
    n = 0
    for issue_id in issue_ids:
        with db.transaction(conn):
            conn.execute("DELETE FROM passage_tag WHERE passage_id IN (SELECT id FROM passage WHERE issue_id=?)", (issue_id,))
            found = []
            for p in conn.execute("SELECT id, text FROM passage WHERE issue_id=? AND kind != 'chart_label'", (issue_id,)):
                for tid, pattern in compiled:
                    found += [(p["id"], tid, m.group(0), m.start(), m.end()) for m in pattern.finditer(p["text"]) if m.group(0).strip()]
            conn.executemany("INSERT OR IGNORE INTO passage_tag(passage_id, term_id, matched, char_start, char_end) VALUES (?,?,?,?,?)", found)
            n += len(found)
    return {"wording_tags": n}


# ───────────────────────────── stock symbols by pattern ─────────────────────────────

_EXCHANGE = re.compile(r"\b(?:NASDAQ|NasdaqNM|NYSE|AMEX|OTC(?:BB)?)(?: Arca)?\s*[:\-]\s*([A-Z]{1,5}(?:\.[A-Z])?)\b")
_CASHTAG = re.compile(r"(?<![\w$])\$([A-Z]{1,5})\b")
_BRACKET = re.compile(r"((?:[A-Z][\w&.'’-]*[ ,]+(?:of |and |& |the )?){1,5})\(\s*([A-Z]{1,5}(?:\.[A-Z])?)\s*\)")
_ROW = re.compile(r"^([A-Z]{1,5})(?: \| )(?=.*\d)", re.M)


def _strong(text: str, kind: str, shown: set[str] | frozenset = frozenset()) -> list[tuple[str, str | None, int, int]]:
    out = []
    for pattern in (_EXCHANGE, _CASHTAG):
        out += [(m[1], None, m.start(1), m.end(1)) for m in pattern.finditer(text)]
    for m in _BRACKET.finditer(text):
        name = re.sub(r"^(?:The|A|An|In|On|At|For|But|And|With|Like|As|Both|Buy|Sell|Sold|Bought|Shares of|Look at)\s+", "", m[1]).strip(" ,")
        out.append((m[2], name or None, m.start(2), m.end(2)))
    if kind == "table":
        out += [(m[1], None, m.start(1), m.end(1)) for m in _ROW.finditer(text)]
    return [o for o in out if o[0] not in NOT_SYMBOLS or o[0] in shown]


def find_symbols(conn: sqlite3.Connection) -> dict:
    """Two passes: collect symbols printed in an unmistakable way, then find the same capitals elsewhere."""
    passages = db.rows(conn, "SELECT id, issue_id, text, kind FROM passage WHERE kind != 'chart_label'")
    shown: dict[str, set[str]] = defaultdict(set)       # what he charts in a letter is a stock in that letter, even when it is called NOW or MA
    for r in conn.execute("SELECT issue_id, symbol FROM shown_chart WHERE is_index=0"):
        shown[r["issue_id"]].add(r["symbol"])
    strong: dict[str, list] = {}
    seen: Counter = Counter()
    for p in passages:
        hits = _strong(p["text"], p["kind"], shown.get(p["issue_id"], frozenset()))
        strong[p["id"]] = hits
        seen.update(h[0] for h in hits)
    known = {s for s, n in seen.items() if len(s) >= 3 or n >= 3} - INDEX_SYMBOLS
    bare = re.compile(r"(?<![\w$.&/-])(" + "|".join(sorted(map(re.escape, known), key=len, reverse=True)) + r")(?![\w&-]|\.[A-Za-z])") if known else None
    rows = []
    for p in passages:
        taken = set()
        for symbol, name, a, b in strong[p["id"]]:
            rows.append((p["id"], symbol, name, a, b))
            taken.add(a)
        letters = [c for c in p["text"] if c.isalpha()]
        shouting = letters and sum(c.isupper() for c in letters) / len(letters) > 0.6 and p["kind"] != "table"
        own = [s for s in shown.get(p["issue_id"], ()) if len(s) >= 3 and s not in known and s in p["text"]]
        if own and not shouting:
            rows += [(p["id"], m[1], None, m.start(1), m.end(1)) for m in re.finditer(r"(?<![\w$.&/-])(" + "|".join(map(re.escape, own)) + r")(?![\w&-]|\.[A-Za-z])", p["text"]) if m.start(1) not in taken]
        if bare and not shouting:
            rows += [(p["id"], m[1], None, m.start(1), m.end(1)) for m in bare.finditer(p["text"]) if m.start(1) not in taken]
    with db.transaction(conn):
        conn.execute("DELETE FROM passage_symbol")
        conn.executemany("INSERT OR IGNORE INTO passage_symbol(passage_id, symbol, name, char_start, char_end) VALUES (?,?,?,?,?)", rows)
    return {"symbols_found": len({r[1] for r in rows}), "symbol_mentions": len(rows)}


def link_charts(conn: sqlite3.Connection) -> dict:
    """A chart belongs to a stock when its caption prints exactly one known symbol."""
    n = 0
    charts = db.rows(conn, "SELECT a.id, a.caption_id, i.publication_date d FROM chart_asset a JOIN issue i ON i.id=a.issue_id WHERE a.company_id IS NULL AND a.caption_id IS NOT NULL AND a.kind='chart'")
    for c in charts:
        symbols = {r["symbol"] for r in conn.execute("SELECT DISTINCT symbol FROM passage_symbol WHERE passage_id=?", (c["caption_id"],))}
        if len(symbols) != 1:
            continue
        owners = db.rows(conn, "SELECT c.id, c.valid_from, c.valid_to FROM company_alias a JOIN company c ON c.id=a.company_id WHERE a.kind='symbol' AND a.alias=?", (symbols.pop(),))
        if len(owners) > 1 and c["d"]:                  # a reused symbol: take the company that used it then
            owners = [o for o in owners if (o["valid_from"] or "") <= c["d"] <= (o["valid_to"] or "9999")]
        if len(owners) == 1:
            conn.execute("UPDATE chart_asset SET company_id=? WHERE id=?", (owners[0]["id"], c["id"]))
            n += 1
    return {"charts_linked": n}
