"""The whole archive for another AI, to be studied from scratch. The kit holds the letters, the rules and a checker, and nothing this program or
Claude found in them. Its answers become a database of their own, so that the two versions can be compared and never get mixed."""

from __future__ import annotations

import json
import shutil
import sqlite3
from collections import Counter
from datetime import date
from pathlib import Path

from .. import db
from ..pipeline import recheck
from ..util import digest as stamp
from ..util import dumps, loads, now
from . import compact, digest, handoff, provider, synthesise

PER_FILE, WORDS = 8, 1900                           # a file is small enough to be read with care
KIT = Path(__file__).with_name("scratch_kit")
LEARNING = ["Chart patterns and setups", "When he buys", "Stops and losses", "Taking profits and getting out", "Position size and exposure", "Cash and surviving bad markets",
            "Psychology", "Reading the market", "Choosing stocks and groups", "How he changed from 2000 to 2025"]
TOPIC_KINDS = ("method", "decision", "psychology", "cash", "lesson", "indicator", "setup", "market_topic", "regime")


def _fields(conn: sqlite3.Connection) -> dict:
    """What may stand in an answer, for the checker."""
    f = handoff._fields()
    events = f["event"]["words"]["t"]
    words = f["parts"]["trades"]["words"]
    trade = ["id", "sym", "co", "by", "side", "state", "result", "events", "gain", "why_in", "why_out", "setups", "story", "lesson", "sure", "note"]
    names = [r[0] for r in conn.execute(f"SELECT DISTINCT name FROM term WHERE kind IN ({','.join('?' * len(TOPIC_KINDS))}) ORDER BY name", TOPIC_KINDS) if r[0] in digest.SYSTEM]
    return {**f, "trade": {"all": trade, "must": ["id", "sym", "by", "side", "state", "result", "events", "story", "sure"],
                           "words": {"by": words["by"], "side": words["side"], "state": words["state"], "result": words["result"], "sure": ["high", "medium", "low"]}},
            "trade_event": {"all": ["t", "ref", "price", "qty", "date", "why"], "must": ["t", "ref"], "words": {"t": events}},
            "phase": {"all": ["from", "to", "market", "stand", "cash", "text", "cites"], "must": ["from", "to", "market", "stand", "text", "cites"],
                      "words": {"market": ["bullish", "bearish", "sideways", "mixed"], "stand": f["parts"]["market"]["words"]["stand"]}},
            "topics": {n.lower(): n for n in names}, "learning": LEARNING, "deeds": [recheck.BOUGHT.pattern, recheck.SOLD.pattern], "not_yet": recheck._NOT_YET.pattern, "aside": recheck._ASIDE.pattern}


def _part(conn: sqlite3.Connection, issue: dict) -> tuple[compact.Part, list[str]] | None:
    """One letter with its numbered sentences, as every AI gets it."""
    pack, _ = compact._prepare(conn, [issue])
    return (pack.parts["L1"], pack.text.split("\n")[2:-1]) if pack else None


def export(conn: sqlite3.Connection, folder: Path, record: Path, *, where: str = "1") -> dict:
    """Write the kit. `record` stays here: it says which letter of the database each day in the kit stands for."""
    issues = db.rows(conn, f"SELECT * FROM issue WHERE id=edition_group AND word_count>0 AND status!='unreadable' AND publication_date IS NOT NULL AND ({where}) ORDER BY publication_date, id")
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(KIT, folder, ignore=shutil.ignore_patterns("__pycache__"))
    kept, used, files, words = {}, Counter(), [], 0
    for issue in issues:
        if (made := _part(conn, issue)) is None:
            continue
        _, lines = made
        day = issue["publication_date"]
        used[day] += 1
        label = day if used[day] == 1 else f"{day}-{used[day]}"
        size = sum(len(x.split()) for x in lines)
        if not files or files[-1][0] != day[:4] or len(files[-1][1]) >= PER_FILE or words + size > WORDS:
            files.append((day[:4], []))
            words = 0
        files[-1][1].append("\n".join([f"=== {label} ({date.fromisoformat(day):%A}) ===", *lines]))
        words += size
        kept[label] = {"issue": issue["id"], "stamp": stamp(*lines)}
    number: Counter = Counter()
    for year, texts in files:
        number[year] += 1
        path = folder / "letters" / year / f"{year}-pack-{number[year]:02d}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n\n".join(texts) + "\n", encoding="utf-8")
    fill = {"letters": f"{len(kept):,}", "packs": str(len(files)), "folder": folder.name, "letter_rules": digest.SYSTEM.split("RULES FOR EVERY ENTRY", 1)[1].rstrip(),
            "learning": "\n".join(f"{i}. {x}" for i, x in enumerate(LEARNING, 1))}
    for page in folder.rglob("*.md"):
        text = page.read_text(encoding="utf-8")
        for key, value in fill.items():
            text = text.replace("{{" + key + "}}", value)
        page.write_text(text, encoding="utf-8")
    (folder / "fields.json").write_text(json.dumps(_fields(conn), indent=1, ensure_ascii=False), encoding="utf-8")
    record.write_text(dumps({"made_at": now(), "letters": kept}), encoding="utf-8")
    return {"letters": len(kept), "files": len(files), "years": len(number)}


def take_in(run, folder: Path, record: Path, model: str) -> dict:
    """Build the version of the other AI in the database of `run`, from its answers alone."""
    from ..pipeline import runner
    conn, kept, counts, trouble = run.conn, loads(record.read_text(encoding="utf-8"))["letters"], Counter(), []
    rows: dict[str, dict[int, str]] = {}            # letter → sentence number → passage
    for path in sorted((folder / "answers/letters").glob("*.json")):
        try:
            answered = [x for x in json.loads(path.read_text(encoding="utf-8"))["letters"] if x.get("id") in kept]
        except (ValueError, KeyError, TypeError, AttributeError):
            trouble.append(f"{path.name}: no usable JSON")
            continue
        parts, fresh = {}, []
        for x in answered:
            issue = db.one(conn, "SELECT * FROM issue WHERE id=?", (kept[x["id"]]["issue"],))
            made = _part(conn, issue) if issue else None
            if made is None or stamp(*made[1]) != kept[x["id"]]["stamp"]:
                trouble.append(f"{x['id']}: the letter is not the same as in the kit")
                continue
            rows[x["id"]] = {u.number: u.passage_id for u in made[0].units}
            for t in x.get("trades") or []:
                t["sym"] = "" if t.get("sym") == "?" else t.get("sym")
            if db.scalar(conn, "SELECT response FROM extraction WHERE issue_id=? ORDER BY created_at DESC, rowid DESC LIMIT 1", (issue["id"],)) == dumps(x):
                counts["letters_unchanged"] += 1
                continue
            parts[x["id"]] = made[0]
            fresh.append(x)
        if parts:
            missing = compact._take(run, "handoff", compact.Pack(parts, 0, ""), provider.Completion({"letters": fresh}, model), counts)
            trouble += [f"{m['publication_date']}: the answer could not be used" for m in missing]
    runner.rebuild(run)
    for path in sorted((folder / "answers/topics").glob("*.json")):
        try:
            _topic(conn, json.loads(path.read_text(encoding="utf-8")), rows, model, counts)
        except (ValueError, KeyError, TypeError, AttributeError, provider.AiError) as exc:
            trouble.append(f"{path.name}: {type(exc).__name__} {exc}")
    runner.rebuild(run)
    for step in ("trades", "years", "cases", "learning"):
        counts[f"{step}_files"] = len(list((folder / "answers" / step).glob("*.json")))
    return {**counts, "letters_waiting": len(kept) - len(rows), "trouble": trouble}


def _topic(conn: sqlite3.Connection, data: dict, rows: dict[str, dict[int, str]], model: str, counts: Counter) -> None:
    """The rules and the summary of one topic. The topic with the most entries gets them when a name stands in several lists."""
    term = db.one(conn, f"""SELECT t.id, t.name, t.kind FROM term t WHERE t.name=? COLLATE NOCASE AND t.kind IN ({','.join('?' * len(TOPIC_KINDS))})
                            ORDER BY (SELECT COUNT(*) FROM record_term x JOIN record r ON r.id=x.record_id WHERE x.term_id=t.id AND r.status='active') DESC LIMIT 1""", (data["topic"], *TOPIC_KINDS))
    if term is None:
        raise ValueError(f"there is no topic {data['topic']}")

    def passage(ref: str) -> str | None:
        letter, _, n = ref.rpartition(":")
        return rows.get(letter, {}).get(int(n)) if n.isdigit() else None

    notes, number, groups = [], {}, []
    for g in data.get("groups") or []:
        members = []
        for m in g["members"]:
            if m["ref"] not in number:
                found = db.one(conn, """SELECT r.id, i.edition_group FROM record r JOIN citation c ON c.record_id=r.id JOIN issue i ON i.id=r.issue_id LEFT JOIN record_term x ON x.record_id=r.id AND x.term_id=?
                                        WHERE r.status='active' AND c.passage_id=? AND r.type IN ('note','market_note','market') ORDER BY x.term_id IS NULL, r.type!='note', r.id LIMIT 1""", (term["id"], passage(m["ref"])))
                notes.append(found or {"id": None, "edition_group": None})
                number[m["ref"]] = f"N{len(notes)}"
            members.append({"note": number[m["ref"]], "relation": m["relation"]})
        groups.append({"statement": g["statement"], "members": members})
    counts["rules"] += synthesise.store_groups(conn, term, notes, {"groups": groups}, model)
    ids = list(dict.fromkeys(p for b in data["blocks"] for c in b["cites"] if (p := passage(c))))
    evidence = handoff._passages(conn, ids)
    key = {e["passage_id"]: e["key"] for e in evidence}
    blocks = [{"kind": b["kind"], "text": b["text"], "cites": list(dict.fromkeys(key[p] for c in b["cites"] if (p := passage(c)) in key))} for b in data["blocks"]]
    result = synthesise.store_summary(conn, term, evidence, {"blocks": blocks, "follow_ups": []}, model)
    counts["summaries"] += result is not None
    counts["blocks_dropped"] += len(blocks) - len((result or {"blocks": []})["blocks"])
