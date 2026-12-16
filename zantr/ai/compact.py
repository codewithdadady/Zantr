"""Runs the compact reading: packs letters into requests, saves each letter as soon as its answer is in. The format is in digest.py."""

from __future__ import annotations

import sqlite3
from collections import Counter, deque
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .. import VERSIONS, db
from ..pipeline import review
from ..util import dumps, now, stable_id
from . import digest, provider, second_look
from .digest import Letter, Unit
from .records import Writer

if TYPE_CHECKING:
    from ..pipeline.runner import Run

REPLACES = ("trades", "market", "notes", "leftover")


@dataclass
class Part:
    issue: dict
    passages: list[dict]
    units: list[Unit]


@dataclass
class Pack:
    parts: dict[str, Part]                         # label -> letter
    tries: int = 0
    text: str = field(default="", repr=False)


def packs(issues: list[dict]) -> list[list[dict]]:
    """Letters in order of date, as many as fit one request. Neighbours help: today's letter often explains yesterday's trade."""
    out: list[list[dict]] = []
    size = 0
    for i in issues:
        if not out or size + i["word_count"] > digest.PACK_WORDS or len(out[-1]) >= digest.PACK_LETTERS:
            out.append([])
            size = 0
        out[-1].append(i)
        size += i["word_count"]
    return out


def _prepare(conn: sqlite3.Connection, issues: list[dict], tries: int = 0) -> tuple[Pack | None, list[dict]]:
    """The request for some letters. Letters without a single sentence to read come back on their own."""
    from .extract import issue_passages
    parts, empty, lines = {}, [], []
    for issue in issues:
        passages = issue_passages(conn, issue)
        rows = digest.units(passages)
        if not rows:
            empty.append(issue)
            continue
        charts: dict[str, list[str]] = {}
        for r in conn.execute("SELECT passage_id, symbol FROM shown_chart WHERE issue_id=? ORDER BY ordinal", (issue["id"],)):
            charts.setdefault(r["passage_id"], []).append(r["symbol"])
        label = f"L{len(parts) + 1}"
        parts[label] = Part(issue, passages, rows)
        lines.append(digest.letter_text(label, issue, rows, charts))
    return (Pack(parts, tries, "<letters>\n" + "\n\n".join(lines) + "\n</letters>") if parts else None), empty


def _ask(ai: provider.Provider, pack: Pack) -> provider.Completion:
    return ai.complete(system=digest.SYSTEM, content=[provider.text(pack.text)], schema=digest.schema(), max_tokens=64000, tag="digest")


def _done(conn: sqlite3.Connection, issue: dict, error: str | None = None) -> None:
    from ..pipeline.runner import mark
    from .extract import _issue_status, input_hash
    mark(conn, "extract", f"{issue['id']}:digest", VERSIONS["digest"], input_hash(conn, issue, "digest"), error=error)
    _issue_status(conn, issue["id"])


def _save(run: Run, ai_name: str, part: Part, letter: Letter, raw: dict, answer: provider.Completion, share: float, counts: Counter) -> None:
    from .extract import input_hash
    conn, issue = run.conn, part.issue
    work = digest.Expander(part.units, {p["id"]: p["text"] for p in part.passages}, part.issue["publication_date"])
    data = work.expand(Letter.model_validate(second_look.apply(raw, second_look.items(run.settings.data_dir, issue["publication_date"]))))
    tokens_in, tokens_out = (int((n or 0) * share) for n in (answer.input_tokens, answer.output_tokens))
    with db.transaction(conn):
        writer = Writer(conn, issue, "digest", part.passages)
        xid = stable_id("ext", issue["id"], "digest", now(), id(letter))
        conn.execute("INSERT INTO extraction(id, issue_id, pass, chunk, provider, model, prompt_version, schema_version, input_hash, response, input_tokens, output_tokens, created_at) VALUES (?,?,'digest',0,?,?,?,?,?,?,?,?,?)",
                     (xid, issue["id"], ai_name, answer.model, VERSIONS["digest"], VERSIONS["records"], input_hash(conn, issue, "digest"), dumps(raw), tokens_in, tokens_out, now()))
        writer.add(data, {p["id"]: p["id"] for p in part.passages}, xid)
        writer.finish(replaces=REPLACES)
        conn.execute("UPDATE extraction SET accepted=?, held=? WHERE id=?", (writer.counts["accepted"], writer.counts["held"], xid))
        conn.execute("UPDATE issue SET gist=? WHERE id=?", (letter.gist.strip()[:200] or None, issue["id"]))
        quiet = {p["id"] for p in part.passages} - {u.passage_id for u in part.units}
        conn.executemany("UPDATE passage SET routine=1 WHERE id=?", [(i,) for i in quiet])
        _done(conn, issue)
        review.clear(conn, "extraction_failed", "issue", issue["id"])
    counts["letters_read"] += 1
    counts["input_tokens"] += tokens_in
    counts["output_tokens"] += tokens_out
    counts["malformed"] += len(work.malformed) + writer.counts["malformed"]
    counts["trades_doubted"] += work.downgraded
    for k in ("accepted", "held", "superseded"):
        counts[f"records_{k}"] += writer.counts[k]
    counts["figures_dropped"] += writer.counts["figures_dropped"]


def _take(run: Run, ai_name: str, pack: Pack, answer: provider.Completion, counts: Counter) -> list[dict]:
    """Save what came back. Returns the letters the answer left out."""
    found: dict[str, tuple[Letter, dict]] = {}
    answered = answer.data.get("letters")
    for raw in answered if isinstance(answered, list) else []:
        try:
            letter = Letter.model_validate(raw)
        except ValueError:
            continue
        found[letter.id.strip("[] ").upper()] = (letter, raw)
    words = {k: sum(len(u.text.split()) for u in p.units) for k, p in pack.parts.items()}
    missing = []
    for label, part in pack.parts.items():
        if label not in found:
            missing.append(part.issue)
            continue
        try:
            _save(run, ai_name, part, *found[label], answer, words[label] / max(1, sum(words.values())), counts)
        except Exception as exc:                    # one odd answer costs one letter another try, never the whole run
            run.log("warn", "extract", part.issue["id"], f"{part.issue['publication_date']}: the answer could not be used ({type(exc).__name__}: {str(exc)[:160]}); the letter is tried again")
            counts["answers_unusable"] += 1
            missing.append(part.issue)
    return missing


def run(run: Run, ai: provider.Provider, issues: list[dict], counts: Counter) -> str | None:
    """Reads all these letters. Returns the reason when it had to pause; the next run goes on from there."""
    from ..pipeline.runner import Stopped
    conn, paused = run.conn, None
    queue: deque[tuple[list[dict], int]] = deque((p, 0) for p in packs(issues))
    started: dict[Future, Pack] = {}
    stages = run.progress["stages"]["extract"]["counts"]

    def again(letters: list[dict], tries: int, why: str) -> None:
        """What did not work is tried once more in smaller portions; a letter that fails alone is reported."""
        if len(letters) == 1 and tries >= 2:
            issue = letters[0]
            _done(conn, issue, error=why)
            review.raise_item(conn, "extraction_failed", "high", "issue", issue["id"], f"The reading of this letter failed: {why}", {"pass": "digest"}, key="digest")
            counts["requests_failed"] += 1
            return
        half = max(1, (len(letters) + 1) // 2)
        for part in (letters[:half], letters[half:]):
            if part:
                queue.appendleft((part, tries + 1))

    with ThreadPoolExecutor(max_workers=run.settings.ai_workers) as pool:
        def submit() -> bool:
            while queue:
                letters, tries = queue.popleft()
                pack, empty = _prepare(conn, letters, tries)
                for issue in empty:
                    _done(conn, issue)
                if pack:
                    started[pool.submit(_ask, ai, pack)] = pack
                    return True
            return False

        try:
            while len(started) < run.settings.ai_workers and submit():
                pass
            while started:
                done, _ = wait(started, timeout=1.0, return_when=FIRST_COMPLETED)
                if run.stop_requested and not paused:
                    paused = "stopped"
                for fut in done:
                    pack = started.pop(fut)
                    letters = [p.issue for p in pack.parts.values()]
                    try:
                        missing = _take(run, ai.name, pack, fut.result(), counts)
                        counts["requests_done"] += 1
                        if missing:
                            again(missing, pack.tries + (len(missing) == len(letters)), "no usable answer came back for this letter")
                    except provider.AiUnavailable as exc:
                        paused = paused or str(exc)
                        run.log("warn", "extract", None, str(exc))
                    except provider.AiError as exc:
                        run.log("warn", "extract", letters[0]["id"], f"{len(letters)} letters from {letters[0]['publication_date']} will be tried again: {exc}")
                        again(letters, pack.tries, str(exc))
                    except Exception as exc:
                        run.log("error", "extract", letters[0]["id"], f"{len(letters)} letters from {letters[0]['publication_date']} will be tried again after an unexpected error", error=f"{type(exc).__name__}: {str(exc)[:300]}")
                        again(letters, pack.tries + 1, f"{type(exc).__name__}: {exc}")
                    if not paused:
                        submit()
                stages.update(counts)
                run.save()
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
    if paused == "stopped":
        raise Stopped
    return paused


def replay(run: Run) -> dict:
    """Make the entries again from the answers that were saved, after a rule in digest.py has changed. Nothing is sent anywhere."""
    from ..util import loads
    conn, counts = run.conn, Counter()
    newest = db.rows(conn, "SELECT e.* FROM extraction e JOIN issue i ON i.id=e.issue_id WHERE e.pass='digest' AND i.id=i.edition_group AND e.created_at=(SELECT MAX(created_at) FROM extraction l WHERE l.issue_id=e.issue_id AND l.pass='digest') ORDER BY e.issue_id")
    for e in newest:
        issue = db.one(conn, "SELECT * FROM issue WHERE id=?", (e["issue_id"],))
        pack, _ = _prepare(conn, [issue])
        if pack is None:
            continue
        found = second_look.items(run.settings.data_dir, issue["publication_date"])
        part, letter = pack.parts["L1"], Letter.model_validate(second_look.apply(loads(e["response"]), found))
        counts["put_right_after_comparing"] += len(found)
        work = digest.Expander(part.units, {p["id"]: p["text"] for p in part.passages}, part.issue["publication_date"])
        data = work.expand(letter)
        with db.transaction(conn):
            writer = Writer(conn, issue, "digest", part.passages)
            writer.add(data, {p["id"]: p["id"] for p in part.passages}, e["id"])
            writer.finish(replaces=REPLACES)
        counts["letters_made_again"] += 1
        counts["records_accepted"] += writer.counts["accepted"]
        counts["entries_in_odd_shapes"] += len(work.malformed) + writer.counts["malformed"]
    return dict(counts)
