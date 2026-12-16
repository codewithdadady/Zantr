"""Stage 6b: the connections between things, each with what it rests on.

documented  a newsletter passage states it
derived     worked out by a fixed rule from documented facts
inferred    plausible, not proven; drawn dashed on the site
Two things appearing in the same issue is never enough for a connection.
"""

from __future__ import annotations

import re
import sqlite3
from collections import defaultdict

from .. import db
from ..evidence import sentences
from ..taxonomy import patterns

RELATIONS = {
    "reports": "reports", "in_stock": "is a position in", "shows_setup": "shows the setup", "in_sector": "belongs to the sector", "in_market": "was entered during",
    "next_position": "was followed by another position", "about": "is about", "names": "names", "illustrated_by": "is illustrated by", "states": "states", "describes": "describes",
    "context_for": "gives the market context for", "supported_by": "is supported by", "varied_by": "is varied by", "excepted_by": "has an exception in",
    "contradicted_by": "is contradicted by", "pictures": "pictures", "prints": "prints", "idea_before": "was named before",
}


def _cite(record: str) -> str:
    return f"(SELECT id FROM citation c WHERE c.record_id={record} ORDER BY c.field IS NOT NULL, c.id LIMIT 1)"


# Each query returns: source type, source id, relation, target type, target id, basis, weight, citation id.
_EDGES = [
    # An issue reports a trade.
    f"""SELECT 'issue', r.issue_id, 'reports', 'episode', er.episode_id, 'documented', COUNT(*), MIN({_cite('r.id')})
        FROM episode_report er JOIN record r ON r.id=er.report_id GROUP BY r.issue_id, er.episode_id""",
    "SELECT 'episode', id, 'in_stock', 'company', company_id, 'documented', 1, NULL FROM episode WHERE company_id IS NOT NULL",
    # A trade shows a setup or sits in a sector: documented when he used the name himself.
    f"""SELECT 'episode', et.episode_id, CASE t.kind WHEN 'sector' THEN 'in_sector' ELSE 'shows_setup' END, 'term', et.term_id,
        CASE WHEN SUM(et.basis='his_term')>0 THEN 'documented' ELSE 'derived' END, 1, MIN({_cite('et.source_record_id')})
        FROM episode_term et JOIN term t ON t.id=et.term_id WHERE et.basis!='market_context' AND t.kind IN ('setup','indicator','method','sector') GROUP BY et.episode_id, et.term_id""",
    "SELECT 'episode', episode_id, 'in_market', 'term', term_id, 'derived', 1, NULL FROM episode_term WHERE basis='market_context' GROUP BY episode_id, term_id",
    f"""SELECT 'market_note', source_record_id, 'context_for', 'episode', episode_id, 'derived', 1, {_cite('source_record_id')}
        FROM episode_term WHERE basis='market_context' GROUP BY source_record_id, episode_id""",
    f"""SELECT r.type, r.id, CASE r.type WHEN 'market_note' THEN 'describes' ELSE 'about' END, 'term', rt.term_id, CASE rt.basis WHEN 'his_term' THEN 'documented' ELSE 'derived' END, 1, {_cite('r.id')}
        FROM record r JOIN record_term rt ON rt.record_id=r.id WHERE r.status='active' AND r.type IN ('note','market_note','mention')""",
    f"""SELECT r.type, r.id, 'names', 'company', rc.company_id, 'documented', 1, {_cite('r.id')}
        FROM record r JOIN record_company rc ON rc.record_id=r.id WHERE r.status='active' AND r.type IN ('note','mention')""",
    f"SELECT 'issue', r.issue_id, 'states', r.type, r.id, 'documented', 1, {_cite('r.id')} FROM record r WHERE r.status='active' AND r.type IN ('note','market_note','mention')",
    # A note that names a stock, written while a documented position in that stock was running or within 45 days after it.
    f"""SELECT 'note', r.id, 'illustrated_by', 'episode', e.id, 'derived', 1, {_cite('r.id')}
        FROM record r JOIN note n ON n.record_id=r.id JOIN record_company rc ON rc.record_id=r.id JOIN episode e ON e.company_id=rc.company_id
        WHERE r.status='active' AND n.domain != 'sector' AND r.published_on >= COALESCE(e.entry_date, e.first_seen_on)
          AND r.published_on <= date(COALESCE(e.exit_date, e.last_seen_on), '+45 days')""",
    f"""SELECT 'company', rc.company_id, 'in_sector', 'term', rt.term_id, 'documented', COUNT(*), MIN({_cite('rt.record_id')})
        FROM record_company rc JOIN record_term rt ON rt.record_id=rc.record_id JOIN term t ON t.id=rt.term_id JOIN record r ON r.id=rc.record_id
        WHERE t.kind='sector' AND r.status='active' AND r.type IN ('trade_report','mention') GROUP BY rc.company_id, rt.term_id""",
    f"""SELECT 'principle', m.principle_id, CASE m.relation WHEN 'supports' THEN 'supported_by' WHEN 'variation' THEN 'varied_by' WHEN 'exception' THEN 'excepted_by' ELSE 'contradicted_by' END,
        'note', m.record_id, 'derived', 1, {_cite('m.record_id')} FROM principle_member m""",
    "SELECT 'principle', id, 'about', 'term', category_id, 'derived', 1, NULL FROM principle WHERE category_id IS NOT NULL",
    "SELECT 'chart', id, 'pictures', 'company', company_id, 'derived', 1, NULL FROM chart_asset WHERE company_id IS NOT NULL AND kind='chart'",
    "SELECT 'issue', issue_id, 'prints', 'chart', id, 'documented', 1, NULL FROM chart_asset WHERE kind='chart'",
    f"SELECT 'trade_report', l.report_id, 'idea_before', 'episode', l.episode_id, 'inferred', 1, {_cite('l.report_id')} FROM link_candidate l WHERE l.kind='idea_before_trade'",
    """SELECT 'episode', a.id, 'next_position', 'episode', b.id, 'derived', 1, NULL FROM episode a JOIN episode b ON b.id=(
          SELECT x.id FROM episode x WHERE x.company_id=a.company_id AND x.id != a.id AND COALESCE(x.entry_date,x.first_seen_on) > COALESCE(a.entry_date,a.first_seen_on)
          ORDER BY COALESCE(x.entry_date,x.first_seen_on) LIMIT 1)""",
]


_INTRODUCES = re.compile(r"\b(?:now|next|let[’']?s|here (?:is|are)|few|some|couple|on to|first up|then|group|names|stocks|start)\b", re.I)


def sectors_he_shows(conn: sqlite3.Connection) -> list[tuple[str, str, int]]:
    """"Now on to a few biotechs", followed by five charts, says what those five are. A stock gets the sector he shows it under in
    three letters or more, and in one of 25 that show it, as long as he does not show it under other ones nearly as often."""
    known = [(tid, p) for tid, p in patterns() if tid.startswith("sector:")]
    seen: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for r in conn.execute("SELECT p.text, p.issue_id, group_concat(DISTINCT s.company_id) stocks FROM shown_chart s JOIN passage p ON p.id=s.passage_id JOIN issue i ON i.id=s.issue_id WHERE s.company_id IS NOT NULL AND i.id=i.edition_group GROUP BY p.id"):
        parts = sentences(r["text"])
        if not parts:
            continue
        last = r["text"][parts[-1][0]:parts[-1][1]]
        named = [tid for tid, p in known if p.search(last)]
        if len(named) == 1 and _INTRODUCES.search(last):
            for company in r["stocks"].split(","):
                seen[company][named[0]].add(r["issue_id"])
    shown = {r["company_id"]: r["n"] for r in conn.execute("SELECT s.company_id, COUNT(DISTINCT s.issue_id) n FROM shown_chart s JOIN issue i ON i.id=s.issue_id WHERE s.company_id IS NOT NULL AND i.id=i.edition_group GROUP BY 1")}
    out = []
    for company, groups in seen.items():
        sector, letters = max(groups.items(), key=lambda g: (len(g[1]), g[0]))
        if len(letters) >= max(3, 0.04 * shown.get(company, 0)) and len(letters) >= 0.6 * sum(len(v) for v in groups.values()):
            out.append((company, sector, len(letters)))
    return out


def run(conn: sqlite3.Connection) -> dict:
    with db.transaction(conn):
        conn.execute("DELETE FROM edge")
        for sql in _EDGES:
            conn.execute(f"INSERT OR IGNORE INTO edge(src_type, src_id, rel, dst_type, dst_id, basis, weight, citation_id) {sql}")
        conn.executemany("INSERT INTO edge(src_type, src_id, rel, dst_type, dst_id, basis, weight) VALUES ('company',?,'in_sector','term',?,'derived',?) ON CONFLICT DO UPDATE SET weight=MAX(weight, excluded.weight)", sectors_he_shows(conn))
    return {"connections": db.scalar(conn, "SELECT COUNT(*) FROM edge")}


# ───────────────────────────── reading the graph ─────────────────────────────

_LABEL = {
    "issue": "SELECT COALESCE(title, 'Newsletter') label, publication_date date, NULL kind FROM issue WHERE id=?",
    "company": "SELECT CASE WHEN symbol='' THEN name ELSE symbol END label, NULL date, NULL kind FROM company WHERE id=?",
    "term": "SELECT name label, NULL date, kind FROM term WHERE id=?",
    "episode": "SELECT symbol || CASE direction WHEN 'short' THEN ' short' ELSE ' trade' END label, COALESCE(entry_date, first_seen_on) date, outcome kind FROM episode WHERE id=?",
    "principle": "SELECT statement label, NULL date, NULL kind FROM principle WHERE id=?",
    "chart": "SELECT 'Chart' label, (SELECT publication_date FROM issue WHERE id=issue_id) date, NULL kind FROM chart_asset WHERE id=?",
}
_RECORD = "SELECT headline label, published_on date, (SELECT domain FROM note WHERE record_id=record.id) kind FROM record WHERE id=?"


def node(conn: sqlite3.Connection, kind: str, node_id: str) -> dict | None:
    r = db.one(conn, _LABEL.get(kind, _RECORD), (node_id,))
    if r is None:
        return None
    return {"type": kind, "id": node_id, "key": f"{kind}:{node_id}", "label": (r["label"] or "")[:140], "date": r["date"], "kind": r["kind"], "degree": degree(conn, kind, node_id)}


def degree(conn: sqlite3.Connection, kind: str, node_id: str) -> int:
    return db.scalar(conn, "SELECT (SELECT COUNT(*) FROM edge WHERE src_type=? AND src_id=?) + (SELECT COUNT(*) FROM edge WHERE dst_type=? AND dst_id=?)", (kind, node_id, kind, node_id))


def neighbourhood(conn: sqlite3.Connection, kind: str, node_id: str, *, limit: int = 40, types: set[str] | None = None,
                  relations: set[str] | None = None, bases: set[str] | None = None) -> dict | None:
    """One node and what it connects to directly. Capped per neighbour type, with the true totals reported."""
    centre = node(conn, kind, node_id)
    if centre is None:
        return None
    edges = db.rows(conn, "SELECT *, 'out' way FROM edge WHERE src_type=? AND src_id=? UNION ALL SELECT *, 'in' way FROM edge WHERE dst_type=? AND dst_id=?", (kind, node_id, kind, node_id))
    totals: dict[str, int] = {}
    kept: dict[str, list[dict]] = {}
    for e in edges:
        e["other"] = (e["dst_type"], e["dst_id"]) if e["way"] == "out" else (e["src_type"], e["src_id"])
        totals[e["other"][0]] = totals.get(e["other"][0], 0) + 1
        if (types and e["other"][0] not in types) or (relations and e["rel"] not in relations) or (bases and e["basis"] not in bases):
            continue
        kept.setdefault(e["other"][0], []).append(e)
    share = max(3, limit // max(1, len(kept)))
    nodes, links = {(kind, node_id): centre}, []
    for group in kept.values():
        group.sort(key=lambda e: (-e["weight"], e["other"][1]))
        for e in group[:share]:
            if e["other"] not in nodes:
                found = node(conn, *e["other"])
                if found is None:
                    continue
                nodes[e["other"]] = found
            links.append({"from": f"{e['src_type']}:{e['src_id']}", "to": f"{e['dst_type']}:{e['dst_id']}", "rel": e["rel"], "label": RELATIONS.get(e["rel"], e["rel"]),
                          "basis": e["basis"], "weight": e["weight"], "citation_id": e["citation_id"]})
    return {"centre": centre["key"], "nodes": list(nodes.values()), "links": links, "totals": totals, "shown": {k: min(len(v), share) for k, v in kept.items()}}
