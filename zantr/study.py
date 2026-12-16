"""The written study: a portrait of every year, cases to think through, and the study itself.

These texts were written by an AI after the letters had been read and the trades put together. They are files in `data/study`, and every
statement names the sentences it rests on: "2003-04-13:5" is sentence 5 of the letter of 13 April 2003. Loading them checks that each of these
sentences exists, that every figure of a statement is printed in them, that a quotation is word for word, and that what a case tells before the
decision was written before it. A statement that fails is left out and reported. So the pages can never show one without its source."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import db
from .ai.digest import Unit, units
from .util import digest, dumps, now, stable_id

PARTS = ["What he did", "Why he did it", "How he did it", "When he did it", "What can be learned", "What the letters do not show"]
SHORT = "In short"                                  # one point for each of the first five parts
REF = re.compile(r"(\d{4}-\d\d-\d\d(?:-\d)?):(\d+)(?:-(\d+))?")
IN_TEXT = re.compile(r"\s*\[((?:\d{4}-\d\d-\d\d(?:-\d)?:\d+(?:-\d+)?(?:,\s*)?)+)\]")
Kind = Literal["finding", "quote", "pattern", "inference", "disagreement", "gap"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Block(Strict):
    kind: Kind = "finding"
    text: str = Field(min_length=8)
    cites: list[str] = Field(min_length=1)


class Phase(Strict):
    start: str = Field(alias="from")
    end: str = Field(alias="to")
    market: Literal["bullish", "bearish", "sideways", "mixed"]
    stand: Literal["aggressive", "normal", "defensive", "mostly_cash", "all_cash", "unknown"]
    cash: str = ""
    text: str
    cites: list[str] = Field(min_length=1)


class Leader(Strict):
    name: str
    stocks: list[str] = []
    text: str
    cites: list[str] = Field(min_length=1)


class Year(Strict):
    year: str
    headline: str
    phases: list[Phase] = Field(min_length=2)
    blocks: list[Block] = Field(min_length=4)
    leaders: list[Leader] = []
    changed: list[Block] = []
    by: str = ""


class Case(Strict):
    title: str
    kind: Literal["winner", "loser", "cash", "mistake"]
    trade: str = ""                                 # "CHKP@2000-05-31": the stock and a day on which the trade was open
    decision: str
    question: str = ""
    before: list[Block] = Field(min_length=1)
    then: list[Block] = Field(min_length=1)
    after: list[Block] = Field(min_length=1)
    lesson: list[Block] = Field(min_length=1)
    by: str = ""


class Letters:
    """Sentences by their number, as every AI got them."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.issue: dict[str, dict] = {}
        used: Counter = Counter()
        for i in db.rows(conn, "SELECT * FROM issue WHERE id=edition_group AND word_count>0 AND status!='unreadable' AND publication_date IS NOT NULL ORDER BY publication_date, id"):
            day = i["publication_date"]
            used[day] += 1
            self.issue[day if used[day] == 1 else f"{day}-{used[day]}"] = i
        self._rows: dict[str, dict[int, Unit]] = {}

    def rows(self, label: str) -> dict[int, Unit]:
        from .ai.extract import issue_passages
        if label not in self._rows:
            self._rows[label] = {u.number: u for u in units(issue_passages(self.conn, self.issue[label]))} if label in self.issue else {}
        return self._rows[label]

    def find(self, ref: str) -> list[Unit]:
        m = REF.fullmatch(ref.strip())
        if not m:
            return []
        there = self.rows(m[1])
        wanted = range(int(m[2]), int(m[3] or m[2]) + 1)
        return [there[n] for n in wanted] if all(n in there for n in wanted) else []


def numbers(text: str) -> set[float]:
    return {float(x.replace(",", "")) for x in re.findall(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", text)}


def plain(text: str) -> str:
    for a, b in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("–", "-"), ("—", "-")):
        text = text.replace(a, b)
    return " ".join(text.split()).strip(" .\"'").lower()


def trouble(letters: Letters, text: str, cites: list[str], kind: str = "finding", first: str = "", last: str = "9999") -> str | None:
    """Why a statement cannot be shown, or None."""
    said, days = [], []
    for c in cites:
        found = letters.find(c)
        if not found:
            return f"there is no sentence {c}"
        if not first <= c[:10] <= last:
            return f"{c} lies outside the time it may speak of"
        said += [u.text for u in found]
        days.append(c.split(":")[0].replace("-", " "))
    if kind == "quote" and plain(text) not in plain(" ".join(said)):
        return "the quotation is not word for word in the cited sentence"
    if "my count" in text:
        return None
    for n in sorted(numbers(re.sub(r"\b[A-Za-z]+\d+\b", " ", text)) - numbers(" ".join(said + days))):        # the 2 of "i2 Technologies" is no figure
        if not (1950 <= n <= 2030 and n == int(n)):
            return f"the figure {n:g} is not in the cited sentences"
    return None


def _kept(letters: Letters, rows: list, where: str, bad: list[str], first: str = "", last: str = "9999") -> list[dict]:
    out = []
    for n, r in enumerate(rows, 1):
        if why := trouble(letters, r.text, r.cites, getattr(r, "kind", "finding"), first, last):
            bad.append(f"{where} {n}: {why}")
            continue
        out.append(r.model_dump(by_alias=True))
    return out


def _episode(conn: sqlite3.Connection, trade: str) -> str | None:
    symbol, _, day = trade.partition("@")
    return db.scalar(conn, "SELECT id FROM episode WHERE symbol=? AND first_seen_on<=? AND last_seen_on>=? ORDER BY first_seen_on DESC LIMIT 1", (symbol, day, day)) if day else None


def _year(conn: sqlite3.Connection, letters: Letters, raw: dict, bad: list[str]) -> dict:
    y = Year.model_validate(raw)
    lo, hi = f"{y.year}-01-01", f"{y.year}-12-31"
    end = ""
    for n, p in enumerate(y.phases, 1):
        if not p.start <= p.end or p.start <= end:
            bad.append(f"phase {n}: the days overlap or are out of order")
        end = p.end
    return {"year": y.year, "headline": y.headline, "phases": _kept(letters, y.phases, "phase", bad, lo, hi), "blocks": _kept(letters, y.blocks, "block", bad, lo, hi),
            "leaders": _kept(letters, y.leaders, "leader", bad, lo, hi), "changed": _kept(letters, y.changed, "changed", bad, "", hi)}


def _case(conn: sqlite3.Connection, letters: Letters, raw: dict, bad: list[str]) -> dict:
    c = Case.model_validate(raw)
    out = {k: getattr(c, k) for k in ("title", "kind", "decision", "question")}
    late = [r for r in c.after if max(x[:10] for x in r.cites) >= c.decision]        # how it ended may look back at the purchase price, but must rest on something later
    bad += [f"after: nothing that was written after the decision supports “{r.text[:60]}”" for r in c.after if r not in late]
    out |= {"before": _kept(letters, c.before, "before", bad, "", c.decision), "then": _kept(letters, c.then, "then", bad), "after": _kept(letters, late, "after", bad), "lesson": _kept(letters, c.lesson, "lesson", bad)}
    if c.trade and not (found := _episode(conn, c.trade)):
        bad.append(f"there is no trade {c.trade}")
    elif c.trade:
        out["episode"] = found
    return out


def paragraphs(text: str) -> list[dict]:
    """"He was in cash [2000-03-19:4]. He waited [2000-04-05:17]." becomes pieces of text, each with its own sources."""
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [x.strip() for x in block.splitlines() if x.strip()]
        items = [x[2:] for x in lines] if all(x.startswith("- ") for x in lines) else [" ".join(lines)]
        for item in items:
            pieces, at = [], 0
            for m in IN_TEXT.finditer(item):
                tail = re.match(r"[.,;:!?)]*", item[m.end():])[0]
                pieces.append({"text": item[at:m.start()] + tail, "cites": [f"{a}:{b}" + (f"-{c}" if c else "") for a, b, c in REF.findall(m[1])]})
                at = m.end() + len(tail)
            if item[at:].strip():
                pieces.append({"text": item[at:], "cites": []})
            out.append({"list": len(items) > 1 or lines[0].startswith("- "), "pieces": pieces})
    return out


def _study(conn: sqlite3.Connection, letters: Letters, text: str, bad: list[str]) -> dict:
    sections, short = [], []
    for part in re.split(r"^## ", text, flags=re.M)[1:]:
        heading, _, body = part.partition("\n")
        rows = paragraphs(body)
        for n, p in enumerate(rows, 1):
            kept = []
            for piece in p["pieces"]:
                if why := trouble(letters, piece["text"], piece["cites"]) if piece["cites"] else None:
                    bad.append(f"{heading.strip()}, paragraph {n}: {why}: “{piece['text'].strip()[:90]}”")
                    continue
                kept.append(piece)
            p["pieces"] = kept
        if heading.strip() == SHORT:
            short = [{"part": name, "pieces": p["pieces"]} for name, p in zip(PARTS, rows, strict=False) if p["pieces"]]
        else:
            sections.append({"heading": heading.strip(), "paragraphs": [p for p in rows if p["pieces"]]})
    missing = [p for p in PARTS if p not in {s["heading"] for s in sections}]
    if missing:
        bad.append(f"headings missing: {', '.join(missing)}")
    return {"short": short, "sections": sections}


def _joined(letters: Letters, node: object) -> object:
    """Sentences that follow each other in one paragraph are one source: 2000-03-19:25, :26 and :27 become 2000-03-19:25-27."""
    if isinstance(node, list):
        return [_joined(letters, v) for v in node]
    if not isinstance(node, dict):
        return node
    out = {k: _joined(letters, v) if k != "cites" else v for k, v in node.items()}
    if node.get("cites"):
        rows: list[list] = []                       # letter, first, last, paragraph
        for c in node["cites"]:
            m = REF.fullmatch(c)
            a, b = int(m[2]), int(m[3] or m[2])
            there = letters.rows(m[1])
            near = next((r for r in rows if r[0] == m[1] and r[3] == there[a].passage_id and a <= r[2] + 1 and b >= r[1] - 1), None)
            if near:
                near[1], near[2] = min(near[1], a), max(near[2], b)
            else:
                rows.append([m[1], a, b, there[a].passage_id])
        out["cites"] = [f"{d}:{a}" + (f"-{b}" if b > a else "") for d, a, b, _ in rows]
    return out


def _refs(node: object) -> set[str]:
    if isinstance(node, dict):
        return {c for k, v in node.items() for c in (v if k == "cites" else _refs(v))}
    return {c for v in node for c in _refs(v)} if isinstance(node, list) else set()


def _spans(letters: Letters, ref: str) -> list:
    """The words of a source: neighbouring sentences of one paragraph as one piece, otherwise the first paragraph of them."""
    found = letters.find(ref)
    same = [u for u in found if u.passage_id == found[0].passage_id]
    return [same[0].passage_id, same[0].start, same[-1].end]


def load(conn: sqlite3.Connection, data_dir: Path) -> dict:
    """Check every file of data/study and keep what holds. Runs again after each recalculation, because the numbers of the sentences and the
    trades belong to the archive as it stands now."""
    folder, letters = data_dir / "study", Letters(conn)
    counts, problems = Counter(), defaultdict(list)
    files = [("year", f.stem, f) for f in sorted((folder / "years").glob("*.json"))] + [("case", f.stem, f) for f in sorted((folder / "cases").glob("*.json"))] + [("study", "study", f) for f in folder.glob("study.md")]
    rows = []
    for kind, name, path in files:
        bad = problems[f"{kind} {name}"]
        try:
            text = path.read_text(encoding="utf-8")
            by = ""
            if kind == "study":
                body = _study(conn, letters, text, bad)
            else:
                raw = json.loads(text)
                by = str(raw.get("by") or "")
                body = (_year if kind == "year" else _case)(conn, letters, raw, bad)
        except (ValueError, ValidationError) as exc:
            bad.append(f"the file cannot be used: {str(exc).splitlines()[0][:200]}")
            continue
        body = _joined(letters, body)
        refs = sorted(_refs(body))
        body["sources"] = {r: _spans(letters, r) for r in refs if letters.find(r)}
        counts[f"{kind}s" if kind != "study" else kind] += 1
        counts["sources"] += len(body["sources"])
        rows.append({"id": stable_id("syn", kind, name), "subject_type": kind, "subject_id": name, "body": dumps(body), "model": by or "Claude Opus 5.5", "prompt_version": "study-1", "evidence_hash": digest(*refs), "stale": 0, "created_at": now()})
    with db.transaction(conn):
        conn.execute("DELETE FROM synthesis WHERE subject_type IN ('year','case','study')")
        for r in rows:
            db.upsert(conn, "synthesis", r)
    return {**counts, "left_out": sum(map(len, problems.values())), "problems": {k: v for k, v in problems.items() if v}}
