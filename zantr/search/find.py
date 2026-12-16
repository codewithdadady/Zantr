"""Searching without AI: exact phrases, words, meaning and structured filters over the original text and the records."""

from __future__ import annotations

import math
import re
import sqlite3
from dataclasses import dataclass

from .. import db
from ..util import normalise
from .index import meaning
from .text import STOP, subject_words

RRF = 60                                            # rank fusion constant: rewards passages that several methods agree on


@dataclass
class Where:
    start: str | None = None
    end: str | None = None
    symbol: str | None = None
    term: str | None = None
    kind: str | None = None
    issue: str | None = None

    def sql(self) -> tuple[str, list]:
        parts, args = ["p.kind != 'chart_label'"], []
        if self.start:
            parts.append("i.publication_date >= ?")
            args.append(self.start)
        if self.end:
            parts.append("i.publication_date <= ?")
            args.append(self.end)
        if self.symbol:
            parts.append("(p.id IN (SELECT passage_id FROM passage_symbol WHERE symbol=?) OR p.id IN (SELECT c.passage_id FROM citation c JOIN record_company rc ON rc.record_id=c.record_id JOIN company_alias k ON k.company_id=rc.company_id WHERE k.kind='symbol' AND k.alias=?))")
            args += [self.symbol.upper()] * 2
        if self.term:
            parts.append("(p.id IN (SELECT passage_id FROM passage_tag WHERE term_id=?) OR p.id IN (SELECT c.passage_id FROM citation c JOIN record_term rt ON rt.record_id=c.record_id WHERE rt.term_id=?))")
            args += [self.term] * 2
        if self.kind:
            parts.append("p.kind = ?")
            args.append(self.kind)
        if self.issue:
            parts.append("p.issue_id = ?")
            args.append(self.issue)
        return " AND ".join(parts), args


_TERM = re.compile(r'(-?)"([^"]+)"|(-?)([^\s"]+)')


def parse(query: str) -> dict:
    """"exact words" stay together, -word leaves passages out, everything else is an ordinary word."""
    phrases, words, without = [], [], []
    for m in _TERM.finditer(query):
        minus, text = (m[1], m[2]) if m[2] is not None else (m[3], m[4])
        clean = re.sub(r"[^\w\s'.%$/&-]", " ", text).strip(" .'-")
        if not clean:
            continue
        (without if minus else phrases if m[2] is not None else words).append(clean)
    return {"phrases": phrases, "words": words, "without": without}


def _fts(parts: dict, *, any_word: bool) -> str:
    q = lambda s: '"' + s.replace('"', "") + '"'               # noqa: E731
    must = [q(p) for p in parts["phrases"]]
    said = parts["words"]
    if any_word:                                        # a passage that shares only "on" and "his" with the question is no match
        said = [w for w in said if normalise(w) not in STOP] or (said if not parts["phrases"] else [])
    words = [q(w) for w in said]
    if words:
        must.append("(" + (" OR " if any_word else " AND ").join(words) + ")")
    expr = " AND ".join(must)
    return f"({expr})" + "".join(f" NOT {q(w)}" for w in parts["without"]) if expr else ""


_SELECT = """SELECT p.id, p.text, p.kind, p.ordinal, p.boilerplate, p.norm_hash, p.issue_id, g.number page, g.printed_number, g.text_method, s.title section, i.title issue_title, i.publication_date, i.date_precision, i.edition_group
    FROM passage p JOIN issue i ON i.id=p.issue_id JOIN page g ON g.id=p.page_id LEFT JOIN section s ON s.id=p.section_id"""


def _keyword(conn: sqlite3.Connection, parts: dict, where: Where, limit: int) -> tuple[list[str], bool]:
    cond, args = where.sql()
    for any_word in (False, True):
        expr = _fts(parts, any_word=any_word)
        if not expr:
            return [], False
        ids = [r["id"] for r in conn.execute(
            f"SELECT p.id FROM passage_fts f JOIN passage p ON p.rid=f.rowid JOIN issue i ON i.id=p.issue_id WHERE passage_fts MATCH ? AND {cond} ORDER BY bm25(passage_fts) LIMIT ?", (expr, *args, limit))]
        if len(ids) >= 3 or len(parts["words"]) < 2:
            return ids, any_word
    return ids, True


@dataclass
class Subject:
    """What a question is about, weighed: a rare word tells more than a common one, and a word the archive never uses most of all."""
    weights: dict[str, float]
    unheard: list[str]

    @property
    def total(self) -> float:
        return sum(self.weights.values()) or 1.0

    @property
    def heard(self) -> float:
        """The share of the question the archive has any word for, from 0 to 1."""
        return 1 - sum(self.weights[w] for w in self.unheard) / self.total if self.weights else 0.0


def subject(conn: sqlite3.Connection, question: str) -> Subject:
    total = db.scalar(conn, "SELECT COUNT(*) FROM passage") or 0
    weights, unheard = {}, []
    for w in subject_words(question)[:24]:
        n = db.scalar(conn, "SELECT COUNT(*) FROM passage_fts WHERE passage_fts MATCH ?", ('"' + w.replace('"', "") + '"',)) or 0
        weights[w] = math.log((1 + total) / (1 + n)) + 1
        if not n:
            unheard.append(w)
    return Subject(weights, unheard)


def matched_share(conn: sqlite3.Connection, about: Subject, ids: list[str]) -> dict[str, float]:
    """For each passage, how much of the question's subject it mentions."""
    out = dict.fromkeys(ids, 0.0)
    for w, weight in about.weights.items():
        if w in about.unheard:
            continue
        for chunk in _batches(ids):
            for r in conn.execute(f"SELECT p.id FROM passage_fts f JOIN passage p ON p.rid=f.rowid WHERE passage_fts MATCH ? AND p.id IN ({','.join('?' * len(chunk))})", ('"' + w.replace('"', "") + '"', *chunk)):
                out[r["id"]] += weight / about.total
    return out


def highlights(text: str, parts: dict) -> list[list[int]]:
    """Where the searched words sit in the original text."""
    spans = []
    for p in parts["phrases"]:
        spans += [[m.start(), m.end()] for m in re.finditer(re.sub(r"\s+", r"\\s+", re.escape(p).replace(r"\ ", " ")), text, re.I)]
    for w in parts["words"]:
        if len(w) > 1:
            stem = w if len(w) < 5 else re.sub(r"(?:ing|ed|es|s)$", "", w, flags=re.I)
            spans += [[m.start(), m.end()] for m in re.finditer(rf"(?<!\w){re.escape(stem)}\w{{0,4}}", text, re.I)]
    spans.sort()
    merged: list[list[int]] = []
    for s in spans:
        if merged and s[0] <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], s[1])
        else:
            merged.append(s)
    return merged


def passages(conn: sqlite3.Connection, query: str, where: Where | None = None, *, mode: str = "all", limit: int = 20, offset: int = 0, order: str = "best") -> dict:
    """mode: all (words and meaning), words, exact. Copies of one edition are shown once."""
    where = where or Where()
    parts = parse(query)
    if mode == "exact":
        parts = {"phrases": [" ".join(query.replace('"', " ").split())], "words": [], "without": []}
    cond, args = where.sql()
    scores: dict[str, float] = {}
    how: dict[str, set[str]] = {}
    loose = False
    if query.strip():
        found, loose = _keyword(conn, parts, where, 400)
        for n, pid in enumerate(found):
            scores[pid] = scores.get(pid, 0) + 1 / (RRF + n)
            how.setdefault(pid, set()).add("words")
        # Meaning is only a fair guide when the archive has words for a fair part of what is asked.
        model = meaning(conn) if mode == "all" and not parts["phrases"] and subject(conn, query).heard >= 0.3 else None
        if model:
            near = model.nearest(query, limit=300)
            allowed = {r["id"] for r in conn.execute(f"SELECT p.id FROM passage p JOIN issue i ON i.id=p.issue_id WHERE {cond}", args)} if near else set()
            for n, (pid, _) in enumerate(x for x in near if x[0] in allowed):
                scores[pid] = scores.get(pid, 0) + 1 / (RRF + n)
                how.setdefault(pid, set()).add("meaning")
        ids = sorted(scores, key=lambda p: -scores[p])
        rows = {r["id"]: r for chunk in _batches(ids) for r in db.rows(conn, f"{_SELECT} WHERE p.id IN ({','.join('?' * len(chunk))})", chunk)}
        hits = [rows[i] for i in ids if i in rows]
    else:
        hits = db.rows(conn, f"{_SELECT} WHERE {cond} AND p.kind != 'heading' ORDER BY i.publication_date, p.ordinal", args)
    if mode == "exact":
        needle = normalise(parts["phrases"][0])
        hits = [h for h in hits if needle in normalise(h["text"])]
    unique, seen = [], {}
    for h in hits:
        key = (h["edition_group"], h["norm_hash"])
        if key in seen:
            continue
        if h["boilerplate"]:                        # house text: one hit stands for all its repeats
            if h["norm_hash"] in seen:
                seen[h["norm_hash"]]["repeats"] += 1
                continue
            seen[h["norm_hash"]] = h
        seen[key] = h
        h["repeats"] = 0
        unique.append(h)
    if order in ("oldest", "newest"):
        unique.sort(key=lambda h: (h["publication_date"] or "9999", h["ordinal"]), reverse=order == "newest")
    page = unique[offset:offset + limit]
    for h in page:
        h["found_by"] = sorted(how.get(h["id"], ()))
        h["highlights"] = highlights(h["text"], parts) if query.strip() else []
    years: dict[str, int] = {}
    for h in unique:
        y = (h["publication_date"] or "undated")[:4] if h["publication_date"] else "undated"
        years[y] = years.get(y, 0) + 1
    return {"query": query, "mode": mode, "total": len(unique), "issues": len({h["edition_group"] for h in unique}), "years": dict(sorted(years.items())), "loosened": loose, "meaning_available": meaning(conn) is not None, "unheard": subject(conn, query).unheard if query.strip() else [],
            "hits": page, "offset": offset, "limit": limit}


def _batches(items: list[str], size: int = 800):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def records(conn: sqlite3.Connection, query: str, *, start: str | None = None, end: str | None = None, types: tuple[str, ...] = (), limit: int = 30) -> list[dict]:
    parts = parse(query)
    out: list[dict] = []
    for any_word in (False, True):
        expr = _fts(parts, any_word=any_word)
        if not expr:
            return []
        sql = ("SELECT r.id, r.type, r.headline, r.published_on, r.issue_id, r.evidence_type FROM record_fts f JOIN record r ON r.id=f.record_id WHERE record_fts MATCH ?"
               + (" AND r.published_on>=?" if start else "") + (" AND r.published_on<=?" if end else "") + (f" AND r.type IN ({','.join('?' * len(types))})" if types else "") + " ORDER BY bm25(record_fts) LIMIT ?")
        out = db.rows(conn, sql, [expr, *([start] if start else []), *([end] if end else []), *types, limit])
        if len(out) >= 3:
            break
    return out
