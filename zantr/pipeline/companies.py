"""Stage 5a: who is who. Which company each printed symbol or name stands for.

Worked out again on every run, from what the issues print and in the order they were published. So the result does not
depend on the order of reading, and a corrected symbol or an answer from a person reaches every trade.
  * one symbol with one name, or with names that clearly mean the same, is one company;
  * the same symbol with a different name is another company, because symbols get reused;
  * a symbol without a name goes to the company that used it at that time, if that is clear;
  * a name without a symbol goes to the company it fits, if there is only one;
  * a recorded rename joins the old and the new symbol;
  * where this is not clear the stocks stay apart and a person is asked. The answer is kept by printed symbol and name,
    so it still holds when everything is read again.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache

from rapidfuzz import fuzz, process

from .. import db
from ..taxonomy import is_index
from ..util import loads, now, slugify, stable_id
from . import review

_FORMS = set("inc incorporated corp corporation co company companies ltd limited plc llc sa nv ag adr holding holdings group the technologies technology systems international intl com".split())


def clean_symbol(symbol: str) -> str:
    return re.sub(r"[^A-Z0-9.]", "", symbol.upper().split(":")[-1])[:8]


def _plain(name: str) -> list[str]:
    return re.sub(r"[^a-z0-9& ]", " ", name.lower().replace("'", "").replace("’", "")).split()


@lru_cache(maxsize=20000)
def core(name: str) -> str:
    """The part of a company name that tells it apart: "Amazon.com, Inc." and "Amazon" are both "amazon"."""
    plain = _plain(name)
    return " ".join(w for w in plain if w not in _FORMS) or " ".join(plain)


def _begins(p: str, q: str) -> bool:
    return min(len(p), len(q)) >= 3 and (p.startswith(q) or q.startswith(p))


def _like(p: str, q: str) -> bool:
    """One word, misread or shortened."""
    return p == q or _begins(p, q) or min(len(p), len(q)) >= 4 and fuzz.ratio(p, q) >= 80


# Companies that changed their name and kept the symbol, and names he types in several ways.
_KNOWN_AS = {"northern telecom": "nortel networks", "nortel": "nortel networks", "google": "alphabet", "facebook": "meta platforms", "i two": "i2", "miliunum pharmaceuticals": "millennium pharmaceuticals", "millenium pharmaceutical": "millennium pharmaceuticals",
             "millenium pharmaceuticals": "millennium pharmaceuticals", "3x fang eft": "3x fang etf"}


# He prints "Hewlett-Packard (HP)", whose symbol was HWP. HP is Helmerich & Payne, and his charts of HP stand among oil stocks.
MISPRINTED = {("HP", "hewlett packard"): "HWP"}


@lru_cache(maxsize=50000)
def same_name(a: str, b: str) -> bool:
    """For names printed with one symbol: every word of the shorter name is in the longer one, or it is its initials."""
    x, y = (_KNOWN_AS.get(core(n), core(n)).split() for n in (a, b))
    short, long = sorted((x, y), key=len)
    if short and all(any(_like(p, q) for q in long) for p in short):
        return True
    first = {"".join(w[0] for w in words) for words in (x, y, _plain(a), _plain(b)) if len(words) > 1}
    joined = ["".join(x), "".join(y)]
    return _begins(*joined) or any(len(j) >= 2 and j in first for j in joined)


@dataclass(eq=False)
class Group:
    """Everything printed about what is taken to be one company."""
    symbols: Counter = field(default_factory=Counter)
    names: Counter = field(default_factory=Counter)
    uses: list[dict] = field(default_factory=list)
    first: str | None = None
    last: str | None = None
    exchange: str | None = None
    confirmed: bool = False

    def take(self, use: dict) -> None:
        self.uses.append(use)
        self.symbols.update([use["symbol"]] if use["symbol"] else [])
        self.names.update([use["name"]] if use["name"] else [])
        self.exchange = self.exchange or use["exchange"]
        if day := use["day"]:
            self.first, self.last = min(self.first or day, day), max(self.last or day, day)

    def join(self, other: Group) -> None:
        for use in other.uses:
            self.take(use)
        self.confirmed |= other.confirmed

    def fits(self, name: str) -> bool:
        return any(same_name(n, name) for n in self.names)

    @property
    def symbol(self) -> str:
        return min(self.symbols, key=lambda s: (-self.symbols[s], s)) if self.symbols else ""

    @property
    def name(self) -> str:
        return max(self.names, key=lambda n: self.names[n]) if self.names else ""      # the most common one, the oldest among equals

    @property
    def label(self) -> str:
        return f"{self.name} ({self.symbol})" if self.name and self.symbol else self.name or self.symbol


def _away(g: Group, day: str) -> int:
    if not g.first:
        return 10**6
    if g.first <= day <= g.last:
        return 0
    return min(abs((date.fromisoformat(day) - date.fromisoformat(d)).days) for d in (g.first, g.last))


def in_use(groups: list[Group], day: str | None) -> Group | None:
    """The one company that was clearly in use on that day. None when that is not clear."""
    if not day or not groups:
        return None
    near = sorted(groups, key=lambda g: _away(g, day))
    if len(near) == 1:
        return near[0]
    a, b = _away(near[0], day), _away(near[1], day)
    return near[0] if a <= 366 and b > 3 * max(a, 30) else None


# ───────────────────────────── reading what is printed ─────────────────────────────

def _uses(conn: sqlite3.Connection) -> list[dict]:
    rows = db.rows(conn, """
        SELECT r.id record, r.type, r.issue_id issue, r.published_on day, COALESCE(t.symbol_text, m.symbol_text, '') symbol,
               COALESCE(t.company_text, m.company_text, '') name, json_extract(r.raw,'$.exchange') exchange
        FROM record r LEFT JOIN trade_report t ON t.record_id=r.id LEFT JOIN mention m ON m.record_id=r.id
        WHERE r.status='active' AND r.type IN ('trade_report','mention')""")
    for r in db.rows(conn, "SELECT id record, type, issue_id issue, published_on day, json_extract(raw,'$.symbols') list FROM record WHERE status='active' AND type='note' AND json_extract(raw,'$.symbols') IS NOT NULL"):
        rows += [{**r, "symbol": s, "name": "", "exchange": None} for s in loads(r["list"], [])]
    # A chart he printed is a use of its symbol too, the most frequent one by far.
    rows += [{**r, "type": "chart", "name": "", "exchange": None} for r in db.rows(conn, "SELECT s.id record, s.issue_id issue, i.publication_date day, s.symbol FROM shown_chart s JOIN issue i ON i.id=s.issue_id WHERE s.is_index=0")]
    out = []
    for u in rows:
        symbol, name = clean_symbol(u["symbol"] or ""), " ".join((u["name"] or "").split()).strip(" .,()")[:120]
        name = "" if clean_symbol(name) == symbol else name                  # only the symbol again
        symbol = MISPRINTED.get((symbol, core(name)), symbol)
        if not is_index(symbol) and (symbol or core(name)):
            out.append({**u, "symbol": symbol, "name": name, "exchange": (u["exchange"] or "").strip() or None})
    return sorted(out, key=lambda u: (u["day"] or "9999", u["issue"], u["record"]))


# ───────────────────────────── putting them together ─────────────────────────────

class _Sorter:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.by_symbol: dict[str, list[Group]] = defaultdict(list)
        self.nameless: list[Group] = []                                       # printed by name only
        self.said = {(d["symbol"], core(d["name"]), d["issue_id"]): d for d in db.rows(conn, "SELECT * FROM company_decision")}
        self.questions: list[dict] = []

    def answer(self, symbol: str, name: str = "", issue: str = "") -> dict | None:
        return self.said.get((symbol, core(name), issue))

    def find(self, symbol: str, name: str | None) -> Group | None:
        if not symbol:
            return next((g for g in self.nameless if core(name or "") in map(core, g.names)), None)
        groups = self.by_symbol.get(symbol, [])
        if not name:
            return groups[0] if len(groups) == 1 else None
        return next((g for g in groups if core(name) in map(core, g.names)), None) or next((g for g in groups if g.fits(name)), None)

    def ask(self, about: Group, choices: list[Group], message: str, *, symbol: str, name: str, issue: str = "") -> None:
        self.questions.append({"about": about, "choices": choices, "message": message, "symbol": symbol, "name": name, "issue": issue})

    def run(self, uses: list[dict]) -> list[Group]:
        for symbol, mine in self._split(uses).items():
            self._symbol(symbol, mine)
        self._names_only([u for u in uses if not u["symbol"]])
        everyone = [g for gs in self.by_symbol.values() for g in gs] + self.nameless
        self._same_name_other_symbol(everyone)
        return self._join(everyone)

    @staticmethod
    def _split(uses: list[dict]) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = defaultdict(list)
        for u in uses:
            if u["symbol"]:
                out[u["symbol"]].append(u)
        return out

    def _symbol(self, symbol: str, uses: list[dict]) -> None:
        groups = self.by_symbol[symbol]
        known: dict[str, Group] = {}
        for u in uses:
            if not u["name"]:
                continue
            g = known.get(core(u["name"])) or next((g for g in groups if g.fits(u["name"])), None)
            if g is None:
                groups.append(g := Group())
            known[core(u["name"])] = g
            g.take(u)
        open_question = False
        for g in groups[1:]:
            if self.answer(symbol, g.name) is None:
                open_question = True
                self.ask(g, [groups[0], *(x for x in groups[1:] if x is not g)], f"{symbol} is printed for both {groups[0].name} and {g.name}. Are they one company?", symbol=symbol, name=g.name)
        if not groups:
            groups.append(Group())
        spans = self._spans(symbol, groups)
        apart: Group | None = None
        for u in (u for u in uses if not u["name"]):
            told = self.answer(symbol, issue=u["issue"]) if len(spans) > 1 else None
            g = groups[0] if len(spans) == 1 else self.find(told["same_symbol"], told["same_name"]) if told and told["same_symbol"] is not None else None
            if g is None and (clear := in_use([s for _, s in spans], u["day"])):
                g = next(g for g, s in spans if s is clear)
            if g is None:                           # it stays a stock of its own until a person says whose it is
                apart = apart or Group()
                g = apart
                if not open_question and not told:
                    self.ask(g, [x for x, _ in spans], f"{symbol} stands for more than one company, and the issue of {u['day'] or 'unknown date'} prints no name. Which one is it?", symbol=symbol, name="", issue=u["issue"])
            g.take(u)
        if apart:
            groups.append(apart)

    def _spans(self, symbol: str, groups: list[Group]) -> list[tuple[Group, Group]]:
        """When each company used the symbol, judged by the issues that print its name. Names a person called one company count as one."""
        out: list[tuple[list[Group], Group]] = []
        for g in groups:
            told = self.answer(symbol, g.name) if g.names else None
            home = self.find(told["same_symbol"], told["same_name"]) if told and told["same_symbol"] is not None else None
            mine = [x for x in out if home in x[0] or any((t := self.answer(symbol, o.name)) and t["same_symbol"] is not None and self.find(t["same_symbol"], t["same_name"]) is g for o in x[0])]
            members, days = [g], [d for d in (g.first, g.last) if d]
            for x in mine:
                members = x[0] + members
                days += [d for d in (x[1].first, x[1].last) if d]
                out.remove(x)
            out.append((members, Group(first=min(days, default=None), last=max(days, default=None))))
        return [(members[0], span) for members, span in out]

    def _names_only(self, uses: list[dict]) -> None:
        where: dict[str, list[Group]] = defaultdict(list)
        for groups in self.by_symbol.values():
            for g in groups:
                for c in {core(n) for n in g.names}:
                    where[c].append(g)
        cores = list(where)
        fitting: dict[str, list[Group]] = {}
        unclear: dict[int, tuple[Group, list[Group]]] = {}
        for u in uses:
            c = core(u["name"])
            if c not in fitting:
                like = [c] if c in where else [m[0] for m in process.extract(c, cores, scorer=fuzz.token_set_ratio, score_cutoff=100, limit=8)] or \
                                              [m[0] for m in process.extract(c, cores, scorer=fuzz.ratio, score_cutoff=88, limit=8)] if len(c) >= 3 else []
                fitting[c] = list(dict.fromkeys(g for x in like for g in where[x]))
            choices, told = fitting[c], self.answer("", u["name"])
            g = self.find(told["same_symbol"], told["same_name"]) if told and told["same_symbol"] is not None else None
            if g is None and not told:
                g = choices[0] if len(choices) == 1 else in_use(choices, u["day"])
            if g is None:
                g = next((x for x in self.nameless if x.fits(u["name"])), None)
                if g is None:
                    self.nameless.append(g := Group())
                if choices and not told:
                    unclear[id(g)] = (g, choices)
            g.take(u)
        for g, choices in unclear.values():
            self.ask(g, choices, f"“{g.name}” is printed without a symbol and fits {' and '.join(x.label for x in choices[:4])}. Which one is it?", symbol="", name=g.name)

    def _same_name_other_symbol(self, everyone: list[Group]) -> None:
        owners: dict[str, list[Group]] = defaultdict(list)
        for g in everyone:
            if g.symbols and len(core(g.name)) >= 4:
                owners[core(g.name)].append(g)
        for groups in owners.values():
            groups.sort(key=lambda g: (g.first or "9999", g.symbol))
            for g in groups[1:]:
                if self.answer(g.symbol, g.name) is None and not self._renamed(groups[0], g):
                    self.ask(g, groups[:1], f"{g.name} is printed as {groups[0].symbol} and as {g.symbol}. Is that one company?", symbol=g.symbol, name=g.name)

    def _renamed(self, a: Group, b: Group) -> bool:
        return any({x, y} == {a.symbol, b.symbol} for x, y, _ in self._renames())

    def _renames(self) -> list[tuple[str, str, str]]:
        return [(r["symbol"], clean_symbol(r["new_symbol"]), r["date"]) for r in self.conn.execute("SELECT symbol, new_symbol, date FROM corporate_action WHERE kind='rename' AND new_symbol IS NOT NULL")]

    def _join(self, everyone: list[Group]) -> list[Group]:
        parent = {id(g): g for g in everyone}

        def top(g: Group) -> Group:
            while parent[id(g)] is not g:
                g = parent[id(g)]
            return g

        pairs = []
        for d in self.said.values():
            if d["issue_id"]:
                continue
            g = self.find(d["symbol"], d["name"])
            if g:
                g.confirmed = True
                if d["same_symbol"] is not None and (other := self.find(d["same_symbol"], d["same_name"])):
                    pairs.append((other, g))
        for old, new, day in self._renames():
            before = [g for g in self.by_symbol.get(old, []) if not g.first or g.first <= day]
            after = [g for g in self.by_symbol.get(new, []) if not g.last or g.last >= day]
            if before and after:
                pairs.append((max(before, key=lambda g: g.last or ""), min(after, key=lambda g: g.first or "9999")))
        for a, b in pairs:
            a, b = top(a), top(b)
            if a is not b:
                parent[id(b)] = a
        self.owner = {id(g): top(g) for g in everyone}
        for g in everyone:
            if self.owner[id(g)] is not g:
                self.owner[id(g)].join(g)
        return [g for g in everyone if self.owner[id(g)] is g]


# ───────────────────────────── saving ─────────────────────────────

def _ids(conn: sqlite3.Connection, groups: list[Group]) -> dict[int, str]:
    """A company keeps the id it has, so links to it stay good. New ones get an id made from symbol and name."""
    known: dict[str, dict[str, set[str]]] = defaultdict(lambda: {"name": set(), "symbol": set()})
    for a in conn.execute("SELECT a.company_id, a.alias, a.kind FROM company_alias a"):
        known[a["company_id"]][a["kind"]].add(core(a["alias"]) if a["kind"] == "name" else a["alias"])
    by_key: dict[tuple[str, str], list[str]] = defaultdict(list)
    for cid, has in sorted(known.items()):
        for kind, values in has.items():
            for v in values:
                by_key[kind, v].append(cid)
    out: dict[int, str] = {}
    used: set[str] = set()
    for g in sorted(groups, key=lambda g: (g.first or "9999", g.symbol, g.name)):
        names = {core(n) for n in g.names}
        votes: Counter = Counter()
        for n in names:
            votes.update({cid: 2 for cid in by_key["name", n] if not g.symbols or not known[cid]["symbol"] or known[cid]["symbol"] & set(g.symbols)})
        for s in g.symbols:
            votes.update({cid: 1 for cid in by_key["symbol", s] if cid in votes or not known[cid]["name"]})      # never the id of a company with another name
        cid = next((c for c, _ in sorted(votes.items(), key=lambda v: (-v[1], v[0])) if c not in used), None) or stable_id("co", g.symbol, *([] if g.symbol else [slugify(g.name)]))
        n = 0
        while cid in used:
            cid = stable_id("co", g.symbol, slugify(g.name), *([n] if n else []))
            n += 1
        used.add(cid)
        out[id(g)] = cid
    return out


def run(conn: sqlite3.Connection) -> dict:
    sorter = _Sorter(conn)
    groups = sorter.run(_uses(conn))
    with db.transaction(conn):
        ids = _ids(conn, groups)
        wanted: dict[str, str] = {}
        links: list[tuple[str, str]] = []
        shown: list[tuple[str, str]] = []
        conn.execute("DELETE FROM company_alias")
        for g in groups:
            cid = ids[id(g)]
            conn.execute("INSERT INTO company(id, name, symbol, exchange, valid_from, valid_to, identity) VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, symbol=excluded.symbol, "
                         "exchange=excluded.exchange, valid_from=excluded.valid_from, valid_to=excluded.valid_to, identity=excluded.identity",
                         (cid, g.name or None, g.symbol, g.exchange, g.first, g.last, "confirmed" if g.confirmed else "assumed"))
            conn.executemany("INSERT OR IGNORE INTO company_alias(company_id, alias, kind) VALUES (?,?,?)", [(cid, n, "name") for n in g.names] + [(cid, s, "symbol") for s in g.symbols])
            for u in g.uses:
                if u["type"] == "chart":
                    shown.append((cid, u["record"]))
                    continue
                links.append((u["record"], cid))
                if u["type"] != "note":
                    wanted[u["record"]] = cid
        for table in ("trade_report", "mention"):
            now_there = {r["record_id"]: r["company_id"] for r in conn.execute(f"SELECT record_id, company_id FROM {table}")}
            conn.executemany(f"UPDATE {table} SET company_id=? WHERE record_id=?", [(wanted.get(rid), rid) for rid, cid in now_there.items() if wanted.get(rid) != cid])
        conn.execute("UPDATE shown_chart SET company_id=NULL WHERE company_id IS NOT NULL")
        conn.executemany("UPDATE shown_chart SET company_id=? WHERE id=?", shown)
        conn.execute("DELETE FROM record_company")
        conn.executemany("INSERT OR IGNORE INTO record_company(record_id, company_id) VALUES (?,?)", links)
        conn.execute("DELETE FROM company WHERE id NOT IN (SELECT company_id FROM company_alias)")
        conn.execute("UPDATE chart_asset SET company_id=(SELECT m.company_id FROM citation c JOIN mention m ON m.record_id=c.record_id WHERE c.chart_id=chart_asset.id)")
        _actions(conn)
        keep = {_question(conn, q, sorter, ids) for q in sorter.questions}
        review.clear(conn, "identity", "company", keep=keep)
    return {"companies": len(groups), "companies_unclear": len(sorter.questions)}


def _actions(conn: sqlite3.Connection) -> None:
    """A split belongs to the company that used the symbol on that day."""
    owners: dict[str, list[tuple[Group, str]]] = defaultdict(list)
    for r in conn.execute("SELECT a.alias, c.id, c.valid_from, c.valid_to FROM company_alias a JOIN company c ON c.id=a.company_id WHERE a.kind='symbol'"):
        owners[r["alias"]].append((Group(first=r["valid_from"], last=r["valid_to"]), r["id"]))
    for a in db.rows(conn, "SELECT id, symbol, date FROM corporate_action"):
        mine = owners.get(a["symbol"], [])
        clear = in_use([g for g, _ in mine], a["date"])
        conn.execute("UPDATE corporate_action SET company_id=? WHERE id=?", (next((cid for g, cid in mine if g is clear), None), a["id"]))


def _question(conn: sqlite3.Connection, q: dict, sorter: _Sorter, ids: dict[int, str]) -> str:
    about = sorter.owner.get(id(q["about"]), q["about"])
    choices = list(dict.fromkeys(sorter.owner.get(id(g), g) for g in q["choices"]))
    example = next((u["record"] for u in q["about"].uses if u["type"] != "note" and (not q["issue"] or u["issue"] == q["issue"])), None)
    detail = {"symbol": q["symbol"], "name": q["name"], "issue": q["issue"], "example": example,
              "choices": [{"id": ids[id(g)], "symbol": g.symbol, "name": g.name, "from": g.first, "to": g.last, "example": next((u["record"] for u in g.uses if u["type"] != "note" and u["record"] != example), None)}
                          for g in choices if q["issue"] or g is not about]}
    return review.raise_item(conn, "identity", "medium", "company", ids[id(about)], q["message"], detail, key=f"{q['symbol']}|{core(q['name'])}|{q['issue']}")


# ───────────────────────────── answers from a person ─────────────────────────────

def decide(conn: sqlite3.Connection, symbol: str, name: str, issue: str, same_as: str | None) -> None:
    """`same_as` is the id of the company it belongs to. None means it is a company of its own."""
    target = db.one(conn, "SELECT symbol, name FROM company WHERE id=?", (same_as,)) if same_as else None
    if same_as and target is None:
        raise ValueError("that company no longer exists")
    db.upsert(conn, "company_decision", {"symbol": symbol, "name": name, "issue_id": issue, "same_symbol": target["symbol"] if target else None, "same_name": (target["name"] or "") if target else None,
                                         "decided_at": now()}, key=("symbol", "name", "issue_id"))


def forget(conn: sqlite3.Connection, symbol: str, name: str, issue: str) -> int:
    """Takes an answer back. The question it settled is open again."""
    conn.execute("UPDATE review_item SET status='open', resolution=NULL, closed_at=NULL WHERE kind='identity' AND json_extract(detail,'$.symbol')=? AND json_extract(detail,'$.name')=? AND json_extract(detail,'$.issue')=?", (symbol, name, issue))
    return conn.execute("DELETE FROM company_decision WHERE symbol=? AND name=? AND issue_id=?", (symbol, name, issue)).rowcount
