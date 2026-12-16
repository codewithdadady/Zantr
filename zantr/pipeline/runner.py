"""Runs the pipeline: ordered stages, checkpoints, logs, one run at a time.

Every unit of work (a file, an issue and extraction pass) has a checkpoint with a hash of its inputs. A second run
skips whatever is already done, and an interrupted run carries on where it stopped.
"""

from __future__ import annotations

import fcntl
import os
import signal
import sqlite3
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .. import VERSIONS, db, taxonomy
from ..config import Settings
from ..util import digest, dumps, loads, now, stable_id
from . import corpus, inventory, parse, rules
from . import pages as loose
from .corrections import apply_to_issue
from .readers import NotALetter

STAGES: list[tuple[str, str]] = [
    ("inventory", "Find every file"),
    ("parse", "Read pages and pictures"),
    ("organise", "Match copies, repeats and symbols"),
    ("extract", "Read for meaning with AI"),
    ("reconcile", "Link trades across issues"),
    ("derive", "Build rules, links and study material"),
    ("index", "Build search"),
    ("check", "Check everything adds up"),
]


class Stopped(Exception):
    """Someone asked the run to stop. Finished work is kept."""


class Run:
    def __init__(self, conn: sqlite3.Connection, settings: Settings, command: str) -> None:
        self.conn, self.settings = conn, settings
        self.id = stable_id("run", now(), os.getpid(), time.monotonic_ns())
        self.stop_requested = False
        self.progress: dict[str, Any] = {"pid": os.getpid(), "stages": {}}
        conn.execute("UPDATE run SET status='stopped', finished_at=? WHERE status='running'", (now(),))
        conn.execute("INSERT INTO run(id, command, started_at, status, versions, counts) VALUES (?,?,?,?,?,?)",
                     (self.id, command, now(), "running", dumps({**VERSIONS, "ai_provider": settings.ai_provider, "ai_model": settings.ai_model}), dumps(self.progress)))

    def log(self, level: str, stage: str, unit: str | None, message: str, **context: Any) -> None:
        self.conn.execute("INSERT INTO run_log(run_id, at, level, stage, unit_id, message, context) VALUES (?,?,?,?,?,?,?)",
                          (self.id, now(), level, stage, unit, message, dumps(context)))

    def save(self) -> None:
        self.conn.execute("UPDATE run SET counts=? WHERE id=?", (dumps(self.progress), self.id))

    def check_stop(self) -> None:
        if self.stop_requested:
            raise Stopped

    @contextmanager
    def stage(self, name: str) -> Iterator[dict]:
        self.check_stop()
        info = self.progress["stages"][name] = {"status": "running", "started_at": now(), "counts": {}}
        self.save()
        try:
            yield info["counts"]
        except Stopped:
            info.update(status="stopped", finished_at=now())
            self.save()
            raise
        except BaseException as exc:
            info.update(status="failed", finished_at=now(), error=str(exc)[:500])
            self.save()
            self.log("error", name, None, f"Stage failed: {exc}")
            raise
        info.update(status="done", finished_at=now())
        self.save()

    def finish(self, status: str) -> None:
        self.save()
        self.conn.execute("UPDATE run SET status=?, finished_at=? WHERE id=?", (status, now(), self.id))


# ───────────────────────────── checkpoints ─────────────────────────────

def _why(exc: Exception, f: dict) -> str:
    text = str(exc)
    if type(exc).__name__ in ("FileDataError", "EmptyFileError", "BadZipFile", "UnidentifiedImageError") or "Failed to open file" in text:
        return f"The file is damaged or empty, or it is not really a {f['format'].upper()} file."
    return (text or type(exc).__name__).replace(str(Path.home()), "~")[:400]


def is_done(conn: sqlite3.Connection, stage: str, unit: str, version: str, input_hash: str) -> bool:
    r = conn.execute("SELECT status, version, input_hash FROM checkpoint WHERE stage=? AND unit_id=?", (stage, unit)).fetchone()
    return bool(r and r["status"] == "done" and r["version"] == version and r["input_hash"] == input_hash)


def _was_tried(conn: sqlite3.Connection, file_id: str, key: str) -> bool:
    """A damaged picture does not send all pages around it through the text recognition on every run."""
    return bool(conn.execute("SELECT 1 FROM checkpoint WHERE stage='parse' AND unit_id=? AND version=? AND input_hash=?", (file_id, VERSIONS["parse"], key)).fetchone())


def mark(conn: sqlite3.Connection, stage: str, unit: str, version: str, input_hash: str, *, error: str | None = None, ms: int | None = None) -> None:
    conn.execute(
        "INSERT INTO checkpoint(stage, unit_id, version, input_hash, status, attempts, error, duration_ms, updated_at) VALUES (?,?,?,?,?,1,?,?,?) "
        "ON CONFLICT(stage, unit_id) DO UPDATE SET version=excluded.version, input_hash=excluded.input_hash, status=excluded.status, "
        "attempts=CASE WHEN checkpoint.input_hash=excluded.input_hash AND excluded.status='failed' THEN checkpoint.attempts+1 ELSE 1 END, "
        "error=excluded.error, duration_ms=excluded.duration_ms, updated_at=excluded.updated_at",
        (stage, unit, version, input_hash, "failed" if error else "done", error, ms, now()))


# ───────────────────────────── the stages ─────────────────────────────

def _page_sets(conn: sqlite3.Connection, files: list[dict]) -> tuple[dict[str, list[dict]], set[str]]:
    """Letters that come as one picture per page. Returns the pages that are read together, and those left as they are, because
    a page that was read earlier is gone from the folder and would be lost from its letter."""
    joined = {r["file_id"] for r in conn.execute("SELECT p.file_id FROM page p JOIN issue i ON i.id=p.issue_id WHERE i.id IN (SELECT issue_id FROM page GROUP BY issue_id HAVING COUNT(DISTINCT file_id) > 1)")}
    together, untouched = {}, set()
    for pictures in loose.sets(files):
        here = [f for f in pictures if f["status"] != "missing"]
        if any(f["status"] == "missing" and f["id"] in joined for f in pictures):
            untouched |= {f["id"] for f in here}
        elif len(here) > 1:
            together |= {f["id"]: here for f in here}
    return together, untouched


def _parse_stage(run: Run, counts: dict, force: bool) -> list[str]:
    """Files are read side by side and saved one letter at a time. Most letters are one file; some are one picture per page."""
    conn, settings = run.conn, run.settings
    files = {f["id"]: f for f in db.rows(conn, "SELECT * FROM source_file WHERE status NOT IN ('duplicate','unsupported') AND format != 'zip' AND size_bytes > 0 ORDER BY path")}
    letters, untouched = _page_sets(conn, list(files.values()))
    keys: dict[str, str] = {}
    due: set[str] = set()
    for i, f in files.items():
        if f["status"] == "missing" or i in untouched:
            continue
        mates = letters.get(i, [])
        keys[i] = digest(f["sha256"], f["headers"], settings.ocr_language, *(h.iso for h in parse.dates_in_path(f["path"])[:1]), *(m["sha256"] for m in mates))
        if force or not is_done(conn, "parse", i, VERSIONS["parse"], keys[i]) and not (mates and _was_tried(conn, i, keys[i])):
            due |= {i, *(m["id"] for m in mates)}           # a letter is read as a whole
    counts.update(files_to_read=len(due), files_read=0, files_failed=0)
    run.save()
    touched: list[str] = []
    if not due:
        return touched
    queue = iter([f for i, f in files.items() if i in due])
    started: dict[Future, tuple[dict, float]] = {}
    read: dict[str, tuple[list | None, int]] = {}           # what each file gave, and how long it took, until its letter is complete

    def submit(pool: ProcessPoolExecutor) -> None:
        if f := next(queue, None):
            fut = pool.submit(parse.parse_file, inventory.file_path(settings, f), f["format"], loads(f["headers"], {}), settings.ocr_language)
            started[fut] = (f, time.monotonic())

    def failed(f: dict, exc: Exception, ms: int) -> None:   # one bad file never stops the archive
        conn.execute("UPDATE source_file SET status='failed', status_reason=? WHERE id=?", (_why(exc, f), f["id"]))
        mark(conn, "parse", f["id"], VERSIONS["parse"], keys[f["id"]], error=str(exc)[:400], ms=ms)
        counts["files_failed"] += 1
        run.log("error", "parse", f["id"], f"Could not read {f['path']}", error=str(exc)[:400])

    def save(letter: list[dict]) -> None:
        got = {f["id"]: read.pop(f["id"]) for f in letter}
        good = [f for f in letter if got[f["id"]][0] is not None]
        if not good:
            return
        try:
            ids = parse.store_file(conn, settings, good[0], got[good[0]["id"]][0]) if len(letter) == 1 else parse.store_pages(conn, settings, good, {f["id"]: got[f["id"]][0] for f in good})
        except Exception as exc:
            for f in good:
                failed(f, exc, got[f["id"]][1])
            return
        touched.extend(ids)
        issues = f"{len(ids)} issue{'s' if len(ids) != 1 else ''}"
        for f in good:
            docs, ms = got[f["id"]]
            pages = sum(len(d.pages) for d in docs)
            mark(conn, "parse", f["id"], VERSIONS["parse"], keys[f["id"]], ms=ms)
            counts["files_read"] += 1
            run.log("info", "parse", f["id"], f"Read {f['path']}: {pages} page{'s' if pages != 1 else ''}" + (f", {issues}" if len(letter) == 1 else ""), ms=ms)
        if len(letter) > 1:
            run.log("info", "parse", good[0]["id"], f"{len(good)} pictures, from {good[0]['filename']} to {good[-1]['filename']}, make {issues}")

    with ProcessPoolExecutor(max_workers=settings.ocr_workers) as pool:
        try:
            for _ in range(settings.ocr_workers * 2):
                submit(pool)
            while started:
                run.check_stop()
                done, _ = wait(started, timeout=1.0, return_when=FIRST_COMPLETED)
                for fut in done:
                    f, t0 = started.pop(fut)
                    ms = int((time.monotonic() - t0) * 1000)
                    try:
                        read[f["id"]] = fut.result(), ms
                    except BrokenProcessPool:
                        raise
                    except NotALetter as exc:
                        read[f["id"]] = None, ms
                        conn.execute("DELETE FROM issue WHERE file_id=?", (f["id"],))
                        conn.execute("UPDATE source_file SET status='unsupported', status_reason=? WHERE id=?", (str(exc), f["id"]))
                        mark(conn, "parse", f["id"], VERSIONS["parse"], keys[f["id"]], ms=ms)
                        run.log("info", "parse", f["id"], f"Set aside {f['path']}: {exc}")
                    except Exception as exc:
                        read[f["id"]] = None, ms
                        failed(f, exc, ms)
                    letter = letters.get(f["id"], [f])
                    if all(m["id"] in read for m in letter):
                        save(letter)
                    submit(pool)
                run.save()
        except Stopped:
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    return touched


def process(conn: sqlite3.Connection, settings: Settings, *, command: str = "process", force_parse: bool = False,
            force_extract: bool = False, use_ai: bool = True, limit: int | None = None, span: tuple[str | None, str | None] = (None, None), spread: bool = True, improve: bool = False, plain: bool = False, rich_only: bool = False, quick: bool = False, echo: Callable[[str], None] = lambda _: None) -> dict:
    """The whole pipeline. Safe to run as often as you like."""
    run = Run(conn, settings, command)
    main = threading.current_thread() is threading.main_thread()       # only there can a program be told to stop politely
    previous = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)} if main else {}

    def ask_to_stop(*_: Any) -> None:
        run.stop_requested = True

    for s in previous:
        signal.signal(s, ask_to_stop)
    try:
        taxonomy.seed(conn)
        with run.stage("inventory") as c:
            c.update(inventory.run(conn, settings, run.log))
        echo(f"Found {c['found']} files")
        with run.stage("parse") as c:
            touched = _parse_stage(run, c, force_parse)
            for issue in db.rows(conn, "SELECT id FROM issue"):
                apply_to_issue(conn, issue["id"])
        echo(f"Read {c['files_read']} files, {c['files_failed']} failed, {c['files_to_read'] - c['files_read'] - c['files_failed']} left")
        with run.stage("organise") as c:
            stale = {r["id"] for r in db.rows(conn, "SELECT id FROM issue")} - {
                r["unit_id"] for r in db.rows(conn, "SELECT unit_id FROM checkpoint WHERE stage='tags' AND status='done' AND version=?", (VERSIONS["tags"],))}
            fresh = sorted(stale | set(touched))
            c.update(corpus.tag_passages(conn, fresh))
            for i in fresh:
                mark(conn, "tags", i, VERSIONS["tags"], "")
            if touched or not is_done(conn, "corpus", "all", VERSIONS["tags"], _corpus_hash(conn)):
                c.update(corpus.mark_repeats(conn))
                c.update(corpus.find_editions(conn, run.log))
                c.update(corpus.find_symbols(conn))
                mark(conn, "corpus", "all", VERSIONS["tags"], _corpus_hash(conn))
                c.update(rules.run(conn))
            c["distinct_issues"] = db.scalar(conn, "SELECT COUNT(DISTINCT edition_group) FROM issue")
        with run.stage("extract") as c:
            from ..ai import extract
            c.update(extract.run(run, force=force_extract, use_ai=use_ai, limit=limit, span=span, spread=spread, improve=improve, plain=plain, rich_only=rich_only))
            unread, again = quick or c.get("issues_unread", 0) or c.get("rich_waiting", 0) or c.get("paused"), c.get("issues_waiting", 0)
        # Summaries of topics rest on all letters, so they are written once, when the last letter has been read.
        rebuild(run, use_ai=use_ai and not unread, only_missing=bool(again) and limit != 0)          # a portion of 0 asks for the summaries alone, also those that are out of date
        run.finish("done")
    except Stopped:
        run.finish("stopped")
        echo("Stopped. Run the same command again to continue.")
    except BaseException:
        run.finish("failed")
        raise
    finally:
        for s, handler in previous.items():
            signal.signal(s, handler)
    return run.progress


def rebuild(run: Run, *, use_ai: bool = False, only_missing: bool = False) -> None:
    """Everything that is calculated from the extracted records. Also run after each correction."""
    from .. import study
    from ..ai import synthesise
    from ..analytics import trade_metrics
    from ..graph import build as graph
    from ..learn import generate
    from ..search import index
    from . import areas, companies, names, principles, reconcile, splits, validate

    conn = run.conn
    with run.stage("reconcile") as c:
        c.update(companies.run(conn))
        printed = names.learn(conn)
        with db.transaction(conn):
            c["companies_named"] = names.fill(conn, printed)
        c.update(areas.run(conn, printed))
        c.update(splits.run(conn, printed))
        c.update(reconcile.run(conn, run.log, printed))
        c.update(trade_metrics.run(conn))
    with run.stage("derive") as c:
        c.update(synthesise.run(conn, run.settings, run.log, use_ai=use_ai, only_missing=only_missing))
        c.update(principles.run(conn))
        c.update(corpus.link_charts(conn))
        c.update(graph.run(conn))
        c.update(generate.run(conn))
        written = study.load(conn, run.settings.data_dir)
        for name, problems in written.pop("problems").items():
            for p in problems:
                run.log("warn", "derive", None, f"The written study, {name}: {p}")
        c.update({f"study_{k}": n for k, n in written.items()})
    with run.stage("index") as c:
        c.update(index.run(conn))
    with run.stage("check") as c:
        c.update(validate.run(conn, run.settings))


def _corpus_hash(conn: sqlite3.Connection) -> str:
    r = db.one(conn, "SELECT COUNT(*) n, COALESCE(SUM(rid),0) s, (SELECT group_concat(x) FROM (SELECT issue_a || issue_b || decision x FROM copy_decision ORDER BY 1)) d, "
                     "(SELECT group_concat(id || publication_date) FROM issue) i FROM passage")
    return digest(*r.values())


@contextmanager
def exclusive(settings: Settings) -> Iterator[None]:
    """One writer at a time. A second run ends at once with a clear message."""
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    with (settings.data_dir / "run.lock").open("w") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another run is already working on this archive.") from None
        yield


def status_counts(conn: sqlite3.Connection) -> Counter:
    return Counter({r["status"]: r["n"] for r in db.rows(conn, "SELECT status, COUNT(*) n FROM source_file GROUP BY status")})
