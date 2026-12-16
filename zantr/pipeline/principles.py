"""Stage 6a: recurring ideas become one principle each, with every occurrence kept.

How occurrences are counted (shown on the site):
  * one issue counts once, however often it repeats the idea, and copies of an edition count as one issue;
  * a passage printed word for word in other issues adds those issues to the count, marked as a repeat;
  * saying something often shows that he repeats it. It does not show that it works.
Without AI, ideas are grouped by shared topic and similar wording. With AI, the grouping pass in ai/synthesise.py
replaces the group for a topic and can also name exceptions and contradictions.
"""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict

import numpy as np

from .. import db
from ..search.text import NEGATIONS, Vocabulary, tokens
from ..util import dumps, loads, stable_id

KINDS = ("rule", "tip", "warning", "lesson", "advice", "criteria", "trigger", "stop", "sizing", "management", "failure_sign", "exception", "reentry", "definition", "opinion", "rant", "reflection")
SIMILAR = 0.42


def _negative(text: str) -> bool:
    return bool(NEGATIONS & set(text.lower().split()))


def candidates(conn: sqlite3.Connection) -> list[dict]:
    """His own general statements. Quotations of other people are excluded."""
    rows = db.rows(conn, f"""
        SELECT r.id, r.published_on, r.issue_id, i.edition_group, n.statement, n.kind, n.domain, n.detail, c.quote, g.text_method='ocr' scanned
        FROM note n JOIN record r ON r.id=n.record_id JOIN issue i ON i.id=r.issue_id
        LEFT JOIN citation c ON c.id=(SELECT id FROM citation WHERE record_id=r.id AND passage_id IS NOT NULL ORDER BY field IS NOT NULL, id LIMIT 1)
        LEFT JOIN passage p ON p.id=c.passage_id LEFT JOIN page g ON g.id=p.page_id
        WHERE r.status='active' AND n.speaker='dan' AND n.domain IN ('methodology','psychology','cash','lesson') AND n.kind IN ({','.join('?' * len(KINDS))})
        ORDER BY COALESCE(r.published_on,'9999'), r.id""", KINDS)
    topics = defaultdict(set)
    for t in conn.execute("SELECT rt.record_id, rt.term_id, t.kind FROM record_term rt JOIN term t ON t.id=rt.term_id WHERE t.kind != 'lesson'"):
        topics[t["record_id"]].add(t["term_id"])
    for r in rows:
        r["topics"] = topics[r["id"]]
    return [r for r in rows if r["quote"]]


class _Groups:
    """Groups of like statements with an index from word to group, so a new statement is only compared with groups that share its words.

    A group's centre is the sum of its members' weighted words; likeness is the cosine between a statement and the centre."""

    def __init__(self) -> None:
        self.items: list[dict] = []
        self.by_word: dict[int, dict[int, float]] = defaultdict(dict)      # word -> {group: weight in the centre}

    def scores(self, words: list[tuple[int, float]]) -> dict[int, float]:
        out: dict[int, float] = defaultdict(float)
        for w, v in words:
            for g, weight in self.by_word[w].items():
                out[g] += v * weight
        return out

    def nearest(self, r: dict, words: list[tuple[int, float]], negative: bool) -> tuple[int, float, float] | None:
        """The best group this statement may join, its likeness and the raw product with its centre."""
        found = ((dot / self.items[g]["norm"], -g, dot) for g, dot in self.scores(words).items())
        for s, minus_g, dot in sorted((f for f in found if f[0] >= SIMILAR), reverse=True):
            g = self.items[-minus_g]
            if g["negative"] != negative:                                  # "buy breakouts" and "never buy breakouts" are not one rule
                continue
            if (r["topics"] & g["topics"]) or not (r["topics"] or g["topics"]):
                return -minus_g, s, dot
        return None

    def add(self, n: int, r: dict, words: list[tuple[int, float]]) -> None:
        negative = _negative(r["quote"])
        hit = self.nearest(r, words, negative)
        if hit:
            at, score, dot = hit
            g = self.items[at]
            g["members"].append((r, score))
            g["norm"] = (g["norm"] ** 2 + 2 * dot + 1) ** 0.5              # each statement has length 1
            g["topics"] |= r["topics"]
        else:
            at = len(self.items)
            g = {"members": [(r, 1.0)], "norm": 1.0, "topics": set(r["topics"]), "negative": negative}
            self.items.append(g)
        for w, v in words:
            self.by_word[w][at] = self.by_word[w].get(at, 0.0) + v


def run(conn: sqlite3.Connection) -> dict:
    rows = candidates(conn)
    by_ai = {r["record_id"] for r in conn.execute("SELECT m.record_id FROM principle_member m JOIN principle p ON p.id=m.principle_id WHERE p.made_by != 'rule'")}
    rows = [r for r in rows if r["id"] not in by_ai]
    groups = _Groups()
    words: dict[str, list[tuple[int, float]]] = {}
    if rows:
        texts = [tokens(f"{r['statement']} {r['quote']}") for r in rows]
        matrix = Vocabulary(texts).matrix(texts).tocsr()
        shared = np.asarray((matrix > 0).sum(axis=0)).ravel() > 1          # a word only one statement uses can never make two alike
        for n, r in enumerate(rows):
            a, b = matrix.indptr[n], matrix.indptr[n + 1]
            words[r["id"]] = [(int(w), float(v)) for w, v in zip(matrix.indices[a:b], matrix.data[a:b], strict=True) if shared[w]]
            groups.add(n, r, words[r["id"]])

    def central(at: int, r: dict) -> float:
        return round(sum(v * groups.by_word[w].get(at, 0.0) for w, v in words[r["id"]]), 6)

    with db.transaction(conn):
        conn.execute("DELETE FROM principle WHERE made_by='rule'")
        for at, g in enumerate(groups.items):
            issues = {r["edition_group"] for r, _ in g["members"]}
            if len(issues) < 2:
                continue                            # said once: it stays a single entry in the library
            # His clearest wording stands for the rule: the member closest to the middle of the group, and a typed
            # page before a scanned one, because scans misread letters.
            lead = max(g["members"], key=lambda m: (not m[0]["scanned"], central(at, m[0]), m[0]["published_on"] or ""))[0]     # noqa: B023
            pid = stable_id("prn", g["members"][0][0]["id"])
            category = Counter(t for r, _ in g["members"] for t in r["topics"]).most_common(1)
            conn.execute("INSERT OR REPLACE INTO principle(id, statement, basis, category_id, made_by, detail) VALUES (?,?,'his_words',?,'rule',?)",
                         (pid, lead["quote"], category[0][0] if category else None, dumps({"lead_record": lead["id"]})))
            conn.executemany("INSERT OR IGNORE INTO principle_member(principle_id, record_id, relation, similarity) VALUES (?,?,'supports',?)", [(pid, r["id"], round(s, 3)) for r, s in g["members"]])
        conn.execute("DELETE FROM principle WHERE id NOT IN (SELECT principle_id FROM principle_member)")
    return {"principles": db.scalar(conn, "SELECT COUNT(*) FROM principle"), "statements_grouped": db.scalar(conn, "SELECT COUNT(*) FROM principle_member")}


def facts(conn: sqlite3.Connection, principle_id: str) -> dict:
    """Recurrence, support and importance, each worked out the same way for every principle."""
    members = db.rows(conn, """
        SELECT m.relation, r.id, r.published_on, r.headline, i.edition_group, i.id issue_id, n.statement, n.detail, n.qualifiers, n.exceptions, n.context, n.kind,
               c.quote, c.passage_id, p.norm_hash FROM principle_member m JOIN record r ON r.id=m.record_id JOIN issue i ON i.id=r.issue_id JOIN note n ON n.record_id=r.id
        LEFT JOIN citation c ON c.id=(SELECT id FROM citation WHERE record_id=r.id AND passage_id IS NOT NULL ORDER BY field IS NOT NULL, id LIMIT 1) LEFT JOIN passage p ON p.id=c.passage_id
        WHERE m.principle_id=? AND r.status='active' ORDER BY COALESCE(r.published_on,'9999'), r.id""", (principle_id,))
    groups = {m["edition_group"]: m["published_on"] for m in members if m["relation"] in ("supports", "variation")}
    repeats: dict[str, dict] = {}
    for h in {m["norm_hash"] for m in members if m["norm_hash"]}:
        for r in conn.execute("SELECT i.edition_group g, i.id issue_id, i.publication_date d, p.id passage_id FROM passage p JOIN issue i ON i.id=p.issue_id WHERE p.norm_hash=?", (h,)):
            if r["g"] not in groups and r["g"] not in repeats:
                repeats[r["g"]] = {"issue_id": r["issue_id"], "published_on": r["d"], "passage_id": r["passage_id"]}
    dates = sorted(d for d in [*groups.values(), *(r["published_on"] for r in repeats.values())] if d)
    trades = [dict(r) for r in conn.execute("SELECT DISTINCT e.id, e.symbol, e.entry_date, e.first_seen_on, e.outcome FROM edge g JOIN principle_member m ON m.record_id=g.src_id AND g.src_type='note' "
                                            "JOIN episode e ON e.id=g.dst_id WHERE g.rel='illustrated_by' AND m.principle_id=?", (principle_id,))]
    labels = Counter(loads(m["detail"], {}).get("importance") for m in members)
    importance = "core" if labels["core"] * 2 >= len(members) else "useful" if labels["core"] + labels["useful"] else "minor"
    relations = Counter(m["relation"] for m in members)
    return {"members": members, "repeats": sorted(repeats.values(), key=lambda r: r["published_on"] or "9999"), "issues": len(groups) + len(repeats), "first": dates[0] if dates else None, "last": dates[-1] if dates else None,
            "years": sorted({d[:4] for d in dates}), "trades": trades, "relations": dict(relations), "importance": importance,
            "importance_reason": next((loads(m["detail"], {}).get("importance_reason") for m in members if loads(m["detail"], {}).get("importance") == importance and loads(m["detail"], {}).get("importance_reason")), None),
            "support": len(groups) + len(repeats) + 2 * len(trades) - relations["contradicts"]}
