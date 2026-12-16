"""Give the reading to another AI, and take its answers back. The kit is a folder of plain text files with everything a capable
assistant needs to do the work by itself, and a checker it can run. Its answers go through the same rules as those of Claude: figures and
quotations must stand in the letters, and nothing it adds of its own gets in."""

from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import zipfile
from collections import Counter
from pathlib import Path
from typing import get_args

from .. import db
from ..util import dumps, loads, now
from . import compact, digest, extract, provider, synthesise

PER_PACK = 8                                        # letters in one file: small enough to be read with care
MUST = {"market": ["s", "say"], "trades": ["s", "sym", "kind", "say"], "stocks": ["s", "sym", "kind", "say"], "groups": ["s", "name", "say"], "notes": ["s", "area", "kind", "say"], "claims": ["s", "say"]}
PAGES = Path(__file__).with_name("handoff_pages")


def _fields() -> dict:
    """What may stand in an answer, for the checker."""
    def words(model) -> dict:
        return {(f.alias or n): list(get_args(f.annotation)) for n, f in model.model_fields.items() if get_args(f.annotation) and all(isinstance(w, str) for w in get_args(f.annotation))}

    def rules(model, must: list[str]) -> dict:
        return {"all": [f.alias or n for n, f in model.model_fields.items()], "must": must, "words": words(model)}

    return {"parts": {k: rules(m, MUST[k]) for k, m in digest.PARTS.items()}, "event": rules(digest.Event, ["t", "s"]), "why": rules(digest.Why, ["q", "a", "s"]),
            "relations": list(get_args(synthesise.Member.model_fields["relation"].annotation)), "kinds": ["finding", "quote", "pattern", "inference", "disagreement", "gap"]}


def _example(conn: sqlite3.Connection) -> tuple[str, dict] | None:
    """Two letters with the answers of the large model: one full of trades, one from the later years."""
    rows = []
    for where in ("i.publication_date<'2003-08-01' AND e.response LIKE '%\"events\"%' AND i.word_count BETWEEN 170 AND 330", "i.publication_date>'2021-01-01' AND i.word_count BETWEEN 110 AND 230"):
        rows += db.rows(conn, f"SELECT i.*, e.response FROM extraction e JOIN issue i ON i.id=e.issue_id WHERE e.pass='digest' AND e.model NOT LIKE '%haiku%' AND i.id=i.edition_group AND {where} ORDER BY e.accepted DESC, e.id LIMIT 1")
    pack, _ = compact._prepare(conn, rows) if rows else (None, [])
    if pack is None or len(pack.parts) != len(rows):
        return None
    return pack.text, {"letters": [{**loads(r["response"]), "id": label} for label, r in zip(pack.parts, rows, strict=True)]}


def export(conn: sqlite3.Connection, folder: Path, record: Path, *, letters: list[dict] | None = None, topics: bool = True) -> dict:
    """Write the kit. `record` stays here: it says which letter, note and passage each number in the kit stands for."""
    todo = letters if letters is not None else db.rows(conn, f"SELECT * FROM issue WHERE id IN ({extract.QUICK}) AND id=edition_group ORDER BY publication_date, id")
    shutil.rmtree(folder, ignore_errors=True)
    for sub in ("work/letters", "work/topics", "rules", "examples", "answers/letters", "answers/topics"):
        (folder / sub).mkdir(parents=True)
    kept: dict = {"made_at": now(), "letters": {}, "topics": {}}
    groups = [todo[i:i + PER_PACK] for i in range(0, len(todo), PER_PACK)]
    for n, some in enumerate(groups, 1):
        pack, _ = compact._prepare(conn, some)
        if pack is None:
            continue
        name = f"pack-{n:02d}"
        (folder / "work/letters" / f"{name}.txt").write_text(pack.text + "\n", encoding="utf-8")
        kept["letters"][name] = [p.issue["id"] for p in pack.parts.values()]
    many = db.scalar(conn, "SELECT COUNT(*) FROM issue WHERE id=edition_group") or 0
    for term in synthesise._topics(conn, max(2, many // 400)) if topics else []:
        name = term["id"].replace(":", "-")
        notes, body = synthesise.group_request(conn, term)
        evidence = synthesise.topic_evidence(conn, term["id"])
        if len(notes) >= 2:
            (folder / "work/topics" / f"{name}.groups.txt").write_text(body + "\n", encoding="utf-8")
        if term["issues"] >= 3 and evidence:
            (folder / "work/topics" / f"{name}.summary.txt").write_text(synthesise.summary_request(term, evidence) + "\n", encoding="utf-8")
        where = {r["record_id"]: r["passage_id"] for r in conn.execute(f"SELECT record_id, passage_id FROM citation WHERE field IS NULL AND record_id IN ({','.join('?' * len(notes))})", [n["id"] for n in notes])}
        kept["topics"][name] = {"id": term["id"], "name": term["name"], "notes": [[n["id"], n["edition_group"], where.get(n["id"])] for n in notes], "evidence": [e["passage_id"] for e in evidence]}
    count = {"letters": sum(len(v) for v in kept["letters"].values()), "packs": len(kept["letters"]), "groups": len(list((folder / "work/topics").glob("*.groups.txt"))), "summaries": len(list((folder / "work/topics").glob("*.summary.txt")))}
    for page in PAGES.glob("*.md"):
        text = page.read_text(encoding="utf-8")
        for key, value in {**count, "files": count["packs"] + count["groups"] + count["summaries"], "letters_rules": digest.SYSTEM, "groups_rules": synthesise.GROUP, "summary_rules": synthesise.SUMMARY}.items():
            text = text.replace("{{" + key + "}}", f"{value:,}" if isinstance(value, int) else value)
        (folder / page.name if page.name == "START-HERE.md" else folder / "rules" / page.name).write_text(text, encoding="utf-8")
    if example := _example(conn):
        (folder / "examples/letters.txt").write_text(example[0] + "\n", encoding="utf-8")
        (folder / "examples/letters.answer.json").write_text(json.dumps(example[1], ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.copy(Path(__file__).with_name("handoff_check.py"), folder / "check.py")
    (folder / "fields.json").write_text(json.dumps(_fields(), indent=1), encoding="utf-8")
    record.write_text(dumps(kept), encoding="utf-8")
    packed = folder.with_name("zantr-handoff.zip")
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob("*")):
            z.write(f, Path(folder.name) / f.relative_to(folder))
    return {**count, "zip": str(packed)}


def _answers(source: Path) -> tuple[Path, tempfile.TemporaryDirectory | None]:
    """The folder that holds letters/ and topics/, also from a zip file. Only answer files are unpacked, whatever else is in it."""
    temp = None
    if source.is_file():
        temp = tempfile.TemporaryDirectory()
        with zipfile.ZipFile(source) as z:
            for info in z.infolist():
                parts = Path(info.filename).parts
                if len(parts) >= 2 and parts[-2] in ("letters", "topics") and parts[-1].endswith(".json") and not parts[-1].startswith(".") and "__MACOSX" not in parts and info.file_size < 5_000_000:
                    target = Path(temp.name) / parts[-2] / Path(parts[-1]).name
                    target.parent.mkdir(exist_ok=True)
                    target.write_bytes(z.read(info))
        return Path(temp.name), temp
    return (source / "answers" if (source / "answers").is_dir() else source), temp


def take_back(run, source: Path, record: Path, model: str) -> dict:
    """Save the answers as if Claude had given them. Files that are missing or broken are named and can be brought later."""
    conn, kept, counts, trouble = run.conn, loads(record.read_text(encoding="utf-8")), Counter(), []
    folder, temp = _answers(source)

    def read(path: Path) -> dict | None:
        if not path.exists():
            counts["files_missing"] += 1
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            data = exc
        if not isinstance(data, dict):
            trouble.append(f"{path.name}: no valid JSON")
            return None
        return data

    for name, ids in kept["letters"].items():
        if (data := read(folder / "letters" / f"{name}.json")) is None:
            continue
        found = {r["id"]: r for r in db.rows(conn, f"SELECT * FROM issue WHERE id IN ({','.join('?' * len(ids))})", ids)}
        pack, _ = compact._prepare(conn, [found[i] for i in ids if i in found])
        if pack is None or [p.issue["id"] for p in pack.parts.values()] != ids:
            trouble.append(f"{name}: the letters have changed since the kit was made")
            continue
        missing = compact._take(run, "handoff", pack, provider.Completion(data, model), counts)
        trouble += [f"{name}: no usable answer for the letter of {m['publication_date']}" for m in missing]
    for name, t in kept["topics"].items():
        term = db.one(conn, "SELECT id, name, kind FROM term WHERE id=?", (t["id"],))
        if term is None:
            continue
        try:
            if len(t["notes"]) >= 2 and (data := read(folder / "topics" / f"{name}.groups.json")) is not None:      # with fewer there was nothing to group
                notes = [{"id": _still_there(conn, *n), "edition_group": n[1]} for n in t["notes"]]
                counts["rules_grouped"] += synthesise.store_groups(conn, term, notes, data, model)
                counts["topics_grouped"] += 1
            if t["evidence"] and (data := read(folder / "topics" / f"{name}.summary.json")) is not None:
                evidence = _passages(conn, t["evidence"])
                result = synthesise.store_summary(conn, term, evidence, data, model)
                counts["summaries_written"] += result is not None
                counts["summary_blocks_dropped"] += max(0, len(data.get("blocks") or []) - len((result or {"blocks": []})["blocks"]))
        except provider.AiError as exc:
            trouble.append(f"{name}: {exc}")
    if temp:
        temp.cleanup()
    return {**counts, "trouble": trouble}


def _still_there(conn: sqlite3.Connection, record_id: str, issue: str, passage: str | None) -> str | None:
    """The note itself, or, when its letter was read again since, the new note on the same passage."""
    if db.scalar(conn, "SELECT 1 FROM record WHERE id=? AND status='active'", (record_id,)):
        return record_id
    return db.scalar(conn, "SELECT r.id FROM record r JOIN citation c ON c.record_id=r.id WHERE r.status='active' AND r.type='note' AND c.passage_id=? ORDER BY r.id LIMIT 1", (passage,)) if passage else None


def _passages(conn: sqlite3.Connection, ids: list[str]) -> list[dict]:
    rows = {r["passage_id"]: r for r in db.rows(conn, f"SELECT p.id passage_id, p.text, p.issue_id, i.publication_date date, i.title issue_title, g.number page, g.text_method FROM passage p JOIN issue i ON i.id=p.issue_id JOIN page g ON g.id=p.page_id WHERE p.id IN ({','.join('?' * len(ids))})", ids)}
    return [{**rows[i], "key": f"E{n}", "scanned": rows[i]["text_method"] == "ocr"} for n, i in enumerate(ids, start=1) if i in rows]
