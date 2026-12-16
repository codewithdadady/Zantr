"""Stage 4: read every issue for meaning, pass by pass, with checkpoints.

Work is cut into small requests (one issue, one pass). Each finished request is saved at once, so stopping, a usage
limit or a crash costs at most the requests in flight.
"""

from __future__ import annotations

import base64
import json
import sqlite3
import time
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from .. import VERSIONS, db, taxonomy
from ..config import Settings
from ..pipeline import review
from ..util import digest, dumps, loads, now, stable_id
from . import prompts, provider, schemas
from .records import CONFIDENCE, Writer, clean_symbol, match_term

if TYPE_CHECKING:
    from ..pipeline.runner import Run

THOROUGH = ("trades", "market", "notes")
COMPACT = ("digest",)
CHUNK_WORDS = 5000
MAX_CHARTS = 8                                     # pictures per request


@dataclass
class Job:
    issue: dict
    pass_name: str
    chunk: int
    content: list[dict]
    ids: dict[str, str]
    passages: list[dict]
    depth: int = 0


# ───────────────────────────── preparing requests ─────────────────────────────

def issue_passages(conn: sqlite3.Connection, issue: dict) -> list[dict]:
    """What the AI reads: everything except chart scales, and house text only the first time it is printed."""
    return db.rows(conn, """
        SELECT p.id, p.kind, p.text, p.word_count, p.boilerplate FROM passage p
        WHERE p.issue_id=? AND p.kind != 'chart_label' AND NOT (p.boilerplate=1 AND EXISTS (
            SELECT 1 FROM passage q JOIN issue j ON j.id=q.issue_id WHERE q.norm_hash=p.norm_hash AND j.id != p.issue_id
              AND (COALESCE(j.publication_date,'9999'), j.id) < (COALESCE(?, '9999'), p.issue_id)))
        ORDER BY p.ordinal""", (issue["id"], issue["publication_date"]))


def _chunks(passages: list[dict]) -> list[list[dict]]:
    if sum(p["word_count"] for p in passages) <= CHUNK_WORDS * 1.2:
        return [passages] if passages else []
    out: list[list[dict]] = [[]]
    size = 0
    for p in passages:
        if size + p["word_count"] > CHUNK_WORDS and out[-1]:
            out.append(out[-1][-2:])                # two passages of overlap keep cross-references readable
            size = sum(q["word_count"] for q in out[-1])
        out[-1].append(p)
        size += p["word_count"]
    return out


def jobs_for(conn: sqlite3.Connection, settings: Settings, issue: dict, pass_name: str, reads_pictures: bool) -> list[Job]:
    if pass_name == "charts":
        return _chart_jobs(conn, settings, issue) if reads_pictures else []
    passages = issue_passages(conn, issue)
    check: set[str] = set()
    if pass_name == "leftover":
        used = {r["passage_id"] for r in conn.execute("SELECT DISTINCT c.passage_id FROM citation c JOIN record r ON r.id=c.record_id WHERE r.issue_id=? AND r.status='active' AND r.pass != 'leftover'", (issue["id"],))}
        check = {p["id"] for p in passages if p["id"] not in used and p["kind"] != "heading" and p["word_count"] >= 4}
        if not check:
            return []
    out = []
    for n, chunk in enumerate(_chunks(passages)):
        if pass_name == "leftover" and not any(p["id"] in check for p in chunk):
            continue
        body, ids = prompts.newsletter(issue, chunk, check=check)
        out.append(Job(issue, pass_name, n, [provider.text(body)], ids, chunk))
    return out


def _chart_jobs(conn: sqlite3.Connection, settings: Settings, issue: dict) -> list[Job]:
    from ..pictures import chart_png
    charts = db.rows(conn, "SELECT c.*, p.text caption FROM chart_asset c LEFT JOIN passage p ON p.id=c.caption_id WHERE c.issue_id=? AND c.kind != 'logo' ORDER BY c.ordinal", (issue["id"],))
    out = []
    for n in range(0, len(charts), MAX_CHARTS):
        content, ids = [provider.text(f"Issue date: {issue['publication_date'] or 'unknown'}")], {}
        for k, c in enumerate(charts[n:n + MAX_CHARTS], start=1):
            label = f"C{k}"
            ids[label] = c["id"]
            content.append(provider.text(f"[{label}] Caption: {c['caption'] or 'none printed'}"))
            content.append(provider.picture(base64.b64encode(chart_png(conn, settings, c["id"], max_side=1400)).decode()))
        out.append(Job(issue, "charts", n // MAX_CHARTS, content, ids, []))
    return out


def input_hash(conn: sqlite3.Connection, issue: dict, pass_name: str) -> str:
    """Changes when the text, the date or the instructions change. Choosing another model does not force a re-read."""
    extra = ""
    if pass_name == "charts":
        extra = db.scalar(conn, "SELECT group_concat(sha256) FROM (SELECT sha256 FROM chart_asset WHERE issue_id=? AND kind != 'logo' ORDER BY ordinal)", (issue["id"],)) or ""
    return digest(version(pass_name), pass_name, issue["text_hash"], issue["publication_date"], issue["date_precision"], extra)


def core(settings: Settings) -> tuple[str, ...]:
    """The passes a letter needs before it counts as read."""
    return COMPACT if settings.ai_reading == "compact" else THOROUGH


# Letters whose newest reading was made by the small, quick model.
QUICK = """SELECT e.issue_id FROM extraction e WHERE e.pass='digest' AND e.model LIKE '%haiku%' AND NOT EXISTS (SELECT 1 FROM extraction l WHERE l.issue_id=e.issue_id AND l.pass='digest' AND l.model NOT LIKE '%haiku%' AND l.created_at >= e.created_at)"""


def first_readings(conn: sqlite3.Connection) -> int:
    return db.scalar(conn, f"SELECT COUNT(DISTINCT issue_id) FROM ({QUICK})") or 0


def version(pass_name: str) -> str:
    return VERSIONS["digest" if pass_name == "digest" else "prompts"]


def pending(conn: sqlite3.Connection, passes: tuple[str, ...], *, force: bool = False) -> list[tuple[dict, list[str]]]:
    from ..pipeline.runner import is_done
    out = []
    # One copy of each edition is read; its duplicates share the result through the edition group.
    for issue in db.rows(conn, "SELECT * FROM issue WHERE status != 'unreadable' AND id=edition_group ORDER BY COALESCE(publication_date,'9999'), id"):
        todo = [p for p in passes if force or not is_done(conn, "extract", f"{issue['id']}:{p}", version(p), input_hash(conn, issue, p))]
        if todo:
            out.append((issue, todo))
    return out


# ───────────────────────────── saving answers ─────────────────────────────

class Results:
    """Collects the chunks of one issue and pass, then writes them together."""

    def __init__(self, run: Run, ai_name: str) -> None:
        self.run, self.ai_name = run, ai_name
        self.waiting: Counter = Counter()
        self.done: dict[tuple[str, str], list[tuple[Job, provider.Completion]]] = defaultdict(list)
        self.failed: dict[tuple[str, str], str] = {}

    def expect(self, job: Job) -> None:
        self.waiting[(job.issue["id"], job.pass_name)] += 1

    def add(self, job: Job, answer: provider.Completion | None, error: str | None, counts: dict) -> None:
        key = (job.issue["id"], job.pass_name)
        self.waiting[key] -= 1
        if answer is not None:
            self.done[key].append((job, answer))
        else:
            self.failed[key] = error or "unknown error"
        if self.waiting[key] == 0:
            self._write(key, job.issue, job.pass_name, counts)

    def _write(self, key: tuple[str, str], issue: dict, pass_name: str, counts: dict) -> None:
        from ..pipeline.runner import mark
        conn, unit = self.run.conn, f"{issue['id']}:{pass_name}"
        error, results = self.failed.pop(key, None), sorted(self.done.pop(key, []), key=lambda r: (r[0].chunk, r[0].depth))
        name = issue["publication_date"] or issue["title"] or issue["id"]
        if error:
            mark(conn, "extract", unit, VERSIONS["prompts"], input_hash(conn, issue, pass_name), error=error)
            review.raise_item(conn, "extraction_failed", "high", "issue", issue["id"], f"The {pass_name} reading of this issue failed: {error}", {"pass": pass_name}, key=pass_name)
            self.run.log("error", "extract", issue["id"], f"{name}: {pass_name} reading failed", error=error)
            counts["requests_failed"] += 1
            return
        with db.transaction(conn):
            passages = [p for job, _ in results for p in job.passages]
            writer = Writer(conn, issue, pass_name, list({p["id"]: p for p in passages}.values()))
            if pass_name == "leftover":
                conn.execute("UPDATE passage SET routine=0 WHERE issue_id=?", (issue["id"],))
            for job, answer in results:
                xid = stable_id("ext", issue["id"], pass_name, job.chunk, job.depth, now(), time.monotonic_ns())
                conn.execute("INSERT INTO extraction(id, issue_id, pass, chunk, provider, model, prompt_version, schema_version, input_hash, response, input_tokens, output_tokens, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (xid, issue["id"], pass_name, job.chunk, self.ai_name, answer.model, VERSIONS["prompts"], VERSIONS["records"], input_hash(conn, issue, pass_name),
                              dumps(answer.data), answer.input_tokens, answer.output_tokens, now()))
                if pass_name == "charts":
                    _save_charts(conn, issue, job, answer.data, xid, writer)
                else:
                    writer.add(answer.data, job.ids, xid)
                conn.execute("UPDATE extraction SET accepted=?, held=? WHERE id=?", (writer.counts["accepted"], writer.counts["held"], xid))
                counts["input_tokens"] += answer.input_tokens or 0
                counts["output_tokens"] += answer.output_tokens or 0
            writer.finish(replaces=COMPACT if pass_name == "notes" else ())
            mark(conn, "extract", unit, VERSIONS["prompts"], input_hash(conn, issue, pass_name))
            review.clear(conn, "extraction_failed", "issue", issue["id"], keep={r["id"] for r in conn.execute("SELECT id FROM review_item WHERE subject_id=? AND message NOT LIKE ?", (issue["id"], f"The {pass_name} %"))})
            _issue_status(conn, issue["id"])
        for k in ("accepted", "held", "figures_dropped", "superseded", "malformed"):
            counts[f"records_{k}" if k in ("accepted", "held", "superseded") else k] += writer.counts[k]
        counts["requests_done"] += len(results)
        self.run.log("info", "extract", issue["id"], f"{name}: {pass_name} reading saved {writer.counts['accepted']} records" + (f", held back {writer.counts['held']}" if writer.counts["held"] else ""))


def _issue_status(conn: sqlite3.Connection, issue_id: str) -> None:
    done = {r["unit_id"].split(":")[1]: r["status"] for r in conn.execute("SELECT unit_id, status FROM checkpoint WHERE stage='extract' AND unit_id LIKE ?", (f"{issue_id}:%",))}
    thorough = [done.get(p) for p in THOROUGH]
    status = "extracted" if done.get("digest") == "done" or all(s == "done" for s in thorough) else "partial" if "failed" in (done.get("digest"), *thorough) else "extracting"
    conn.execute("UPDATE issue SET status=? WHERE id=? OR edition_group=?", (status, issue_id, issue_id))


def _save_charts(conn: sqlite3.Connection, issue: dict, job: Job, data: dict, xid: str, writer: Writer) -> None:
    for item in data.get("charts") or []:
        try:
            c = schemas.ChartReading.model_validate(item)
        except ValueError:
            writer.counts["malformed"] += 1
            continue
        chart_id = job.ids.get(c.chart.strip("[] "))
        if chart_id is None:
            continue
        symbol = clean_symbol(c.symbol)
        conn.execute("UPDATE chart_asset SET kind=?, label_text=COALESCE(NULLIF(?, ''), label_text) WHERE id=?", ("chart" if c.is_price_chart else "figure", c.printed_labels.strip(), chart_id))
        if not (c.description.strip() or symbol or c.company.strip()):
            continue
        rid = stable_id("rec", issue["id"], "mention", "chart", chart_id)
        writer.seen.add(rid)
        stamp = now()
        db.upsert(conn, "record", {"id": rid, "type": "mention", "issue_id": issue["id"], "pass": "charts", "headline": (f"{symbol} chart" if symbol else "Chart") + (f", {c.timeframe}" if c.timeframe.strip() else ""),
                                   "evidence_type": "interpretation", "confidence": CONFIDENCE[c.confidence], "verification": "unverified", "status": "active", "extraction_id": xid,
                                   "raw": dumps(item), "published_on": issue["publication_date"], "created_at": stamp, "updated_at": stamp})
        db.upsert(conn, "mention", {"record_id": rid, "symbol_text": symbol, "company_text": c.company.strip() or None, "kind": "chart_comment", "stance": "unknown", "statement": c.description.strip() or f"A chart of {symbol or c.company.strip()}.",
                                    "level_text": None, "upside_text": None}, key="record_id")
        conn.execute("DELETE FROM citation WHERE record_id=?", (rid,))
        conn.execute("INSERT INTO citation(id, record_id, chart_id, quote, matched) VALUES (?,?,?,?,'chart')", (stable_id("cit", rid, chart_id), rid, chart_id, c.printed_labels.strip()[:500]))
        conn.execute("DELETE FROM record_term WHERE record_id=?", (rid,))
        for label in c.patterns:
            if label.name.strip():
                conn.execute("INSERT OR IGNORE INTO record_term(record_id, term_id, basis) VALUES (?,?,?)", (rid, match_term(conn, "setup", label.name), "his_term" if label.his_term else "classified"))
        writer.counts["accepted"] += 1


# ───────────────────────────── running ─────────────────────────────

def _ask(ai: provider.Provider, job: Job) -> provider.Completion:
    tag = f"{job.issue.get('_tag') or job.issue['id']}.{job.pass_name}"
    return ai.complete(system=prompts.SYSTEM[job.pass_name], content=job.content, schema=schemas.json_schema(schemas.PASSES[job.pass_name]), tag=tag)


def _halves(job: Job) -> list[Job]:
    """An answer that did not fit: read the first and second half separately."""
    if len(job.passages) < 4 or job.depth >= 3:
        return []
    middle = len(job.passages) // 2
    out = []
    for n, part in enumerate((job.passages[:middle + 1], job.passages[middle:])):
        body, ids = prompts.newsletter(job.issue, part)
        out.append(Job(job.issue, job.pass_name, job.chunk * 2 + n, [provider.text(body)], ids, part, job.depth + 1))
    return out


def run(run: Run, *, force: bool = False, use_ai: bool = True, limit: int | None = None, span: tuple[str | None, str | None] = (None, None), spread: bool = True, improve: bool = False, plain: bool = False, rich_only: bool = False) -> dict:
    """limit: read only so many letters now, spread over the whole period or, without `spread`, the earliest ones that wait."""
    conn, settings = run.conn, run.settings
    compact = settings.ai_reading == "compact"
    ai = provider.get(replace(settings, ai_effort=settings.ai_reading_effort) if compact else settings)
    passes = core(settings)
    counts: Counter = Counter({k: 0 for k in ("requests_done", "requests_failed", "records_accepted", "records_held", "input_tokens", "output_tokens")})
    todo = pending(conn, passes, force=force)
    counts["issues_waiting"] = counts["issues_unread"] = len(todo)
    if improve and compact:                         # letters that only had a first, quick reading are read again by the model set now
        seen = {i["id"] for i, _ in todo}
        todo += [(i, list(passes)) for i in db.rows(conn, f"SELECT * FROM issue WHERE id IN ({QUICK}) AND id=edition_group ORDER BY publication_date, id") if i["id"] not in seen]
        counts["issues_waiting"] = len(todo)
    if improve or plain:
        from .worth import first
        rich = first(conn)                          # the letters with trades, cash levels and lessons come first, or are left to the careful model
        todo = [t for t in todo if t[0]["id"] not in rich] if plain else [t for t in todo if t[0]["id"] in rich] if rich_only else todo
        todo.sort(key=lambda t: (t[0]["id"] not in rich, t[0]["publication_date"] or "9999", t[0]["id"]))
    todo = [(i, p) for i, p in todo if (span[0] or "") <= (i["publication_date"] or "") <= (span[1] or "9999")] if any(span) else todo
    if not use_ai or not ai.status()["ready"]:
        reason = "skipped for this run" if not use_ai else ai.status()["reason"]
        run.log("warn" if todo else "info", "extract", None, f"AI reading did not run: {reason}", issues_waiting=len(todo))
        return {**counts, "paused": reason}
    if limit is not None and limit < len(todo) and not spread:
        todo = todo[:limit]
    elif limit is not None and limit < len(todo):
        step = len(todo) / limit                    # a sample spread over the whole period, not just the first issues
        todo = [todo[int(i * step)] for i in range(limit)]
    if not todo:
        return dict(counts)
    taxonomy.seed(conn)
    if ai.sends_data_out:
        run.log("info", "extract", None, f"Sending the text of {len(todo)} issues to Anthropic through '{ai.name}' ({ai.model})")
    if compact:
        from . import compact as many
        paused = many.run(run, ai, [i for i, _ in todo], counts)
    else:
        paused = _run_passes(run, ai, todo, counts, force)
    if paused is None:
        second = tuple(p for p, wanted in (("leftover", not compact), ("charts", ai.reads_pictures)) if wanted)
        ids = {i["id"] for i, _ in todo}
        rest = [(i, p) for i, p in pending(conn, second, force=force) if i["id"] in ids]
        paused = _run_passes(run, ai, rest, counts, force)
    counts["issues_unread"] = len(pending(conn, passes))
    counts["issues_waiting"] = counts["issues_unread"] + (first_readings(conn) if improve else 0)
    if improve and compact:                         # the summaries of topics wait for the letters that matter most
        counts["rich_waiting"] = sum(r[0] in rich for r in conn.execute(QUICK))
    return {**counts, **({"paused": paused} if paused else {})}


def _run_passes(run: Run, ai: provider.Provider, todo: list[tuple[dict, list[str]]], counts: Counter, force: bool) -> str | None:
    from ..pipeline.runner import Stopped, mark
    conn, settings = run.conn, run.settings
    results = Results(run, ai.name)
    started: dict[Future, Job] = {}
    paused: str | None = None
    stages = run.progress["stages"]["extract"]["counts"]

    def jobs():
        for issue, passes in todo:
            issue["_tag"] = _fixture_tag(conn, issue) if ai.name == "fixture" else None
            for name in passes:
                made = jobs_for(conn, settings, issue, name, ai.reads_pictures)
                if not made:
                    mark(conn, "extract", f"{issue['id']}:{name}", VERSIONS["prompts"], input_hash(conn, issue, name))
                    _issue_status(conn, issue["id"])
                for job in made:
                    results.expect(job)
                yield from made

    queue = jobs()
    with ThreadPoolExecutor(max_workers=settings.ai_workers) as pool:
        def submit() -> bool:
            job = next(queue, None)
            if job is None:
                return False
            started[pool.submit(_ask, ai, job)] = job
            return True

        try:
            while len(started) < settings.ai_workers and submit():
                pass
            while started:
                done, _ = wait(started, timeout=1.0, return_when=FIRST_COMPLETED)
                if run.stop_requested and not paused:
                    paused = "stopped"
                for fut in done:
                    job = started.pop(fut)
                    try:
                        results.add(job, fut.result(), None, counts)
                    except provider.AiUnavailable as exc:
                        paused = paused or str(exc)         # unfinished issues keep no checkpoint, so the next run picks them up
                        run.log("warn", "extract", job.issue["id"], str(exc))
                    except provider.AiTooLong:
                        halves = _halves(job)
                        for h in halves:
                            results.expect(h)
                            started[pool.submit(_ask, ai, h)] = h
                        if halves:
                            results.waiting[(job.issue["id"], job.pass_name)] -= 1
                        else:
                            results.add(job, None, "the answer is too long even for a short passage", counts)
                    except provider.AiError as exc:
                        results.add(job, None, str(exc), counts)
                    if not paused:
                        submit()
                stages.update(counts)
                run.save()
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
    if paused == "stopped":
        raise Stopped
    return paused


def _fixture_tag(conn: sqlite3.Connection, issue: dict) -> str:
    name = db.scalar(conn, "SELECT filename FROM source_file WHERE id=?", (issue["file_id"],))
    return f"{name.rsplit('.', 1)[0]}" + (f"-{issue['ordinal']}" if issue["ordinal"] else "")


# ───────────────────────────── half-price batches (Claude API only) ─────────────────────────────

def submit_batch(run: Run, *, limit: int | None = None) -> dict:
    """Hand every waiting request to the Message Batches API. Results are collected by `collect_batches`."""
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request

    conn, settings = run.conn, run.settings
    ai = provider.get(settings)
    if not isinstance(ai, provider.AnthropicProvider) or not ai.status()["ready"]:
        raise provider.AiUnavailable("Batches need ZANTR_AI_PROVIDER=anthropic and a Claude API sign-in.")
    open_units = {u for b in db.rows(conn, "SELECT requests FROM pending_batch WHERE status='submitted'") for u in (f"{r['issue_id']}:{r['pass']}" for r in loads(b["requests"]).values())}
    requests, index, size = [], {}, 0
    made = []
    todo = pending(conn, THOROUGH) or pending(conn, ("leftover", "charts"))
    for issue, passes in todo[:limit]:
        for name in passes:
            if f"{issue['id']}:{name}" in open_units:
                continue
            for job in jobs_for(conn, settings, issue, name, True):
                params = ai.params(prompts.SYSTEM[name], job.content, schemas.json_schema(schemas.PASSES[name]), 64000)
                custom = f"r{len(index)}"
                index[custom] = {"issue_id": issue["id"], "pass": name, "chunk": job.chunk, "ids": job.ids}
                requests.append(Request(custom_id=custom, params=MessageCreateParamsNonStreaming(**params)))
                size += len(json.dumps(params))
                if size > 200_000_000 or len(requests) >= 50_000:
                    made.append(_send_batch(conn, ai, requests, index))
                    requests, index, size = [], {}, 0
    if requests:
        made.append(_send_batch(conn, ai, requests, index))
    return {"batches": len(made)}


def _send_batch(conn: sqlite3.Connection, ai: provider.AnthropicProvider, requests: list, index: dict) -> str:
    batch = ai.client.messages.batches.create(requests=requests)
    conn.execute("INSERT INTO pending_batch(id, provider, model, requests, created_at, status) VALUES (?,?,?,?,?,'submitted')", (batch.id, ai.name, ai.model, dumps(index), now()))
    return batch.id


def collect_batches(run: Run) -> dict:
    """Save the answers of finished batches. Safe to call at any time; unfinished batches are left alone."""
    conn = run.conn
    ai = provider.get(run.settings)
    counts: Counter = Counter()
    for b in db.rows(conn, "SELECT * FROM pending_batch WHERE status='submitted' ORDER BY created_at"):
        if ai.client.messages.batches.retrieve(b["id"]).processing_status != "ended":
            counts["batches_still_running"] += 1
            continue
        index = loads(b["requests"])
        issues = {i["id"]: i for i in db.rows(conn, "SELECT * FROM issue")}
        results = Results(run, ai.name)
        jobs = {}
        for custom, r in index.items():
            if r["issue_id"] in issues:
                wanted = set(r["ids"].values())
                passages = [p for p in db.rows(conn, "SELECT id, kind, text, word_count FROM passage WHERE issue_id=?", (r["issue_id"],)) if p["id"] in wanted]
                jobs[custom] = Job(issues[r["issue_id"]], r["pass"], r["chunk"], [], r["ids"], passages)
                results.expect(jobs[custom])
        for item in ai.client.messages.batches.results(b["id"]):
            job = jobs.get(item.custom_id)
            if job is None:
                continue
            try:
                if item.result.type != "succeeded":
                    raise provider.AiError(f"the batch request {item.result.type}")
                results.add(job, ai.unpack(item.result.message), None, counts)
            except provider.AiError as exc:
                results.add(job, None, str(exc), counts)
        conn.execute("UPDATE pending_batch SET status='collected' WHERE id=?", (b["id"],))
        counts["batches_collected"] += 1
    return dict(counts)


# ───────────────────────────── what a run would cost ─────────────────────────────

# Tokens per word of a letter and per request, measured with Opus 5.5. Compact: 12 real letters of 4,360 words. Thorough: one dense letter.
# What Claude thinks before it answers is billed as output.
COST = {"compact": {"in": 1.5, "out": 4.2, "request": 3400}, "thorough": {"in": 6.0, "out": 36.0, "request": 4900}}


def estimate(conn: sqlite3.Connection, settings: Settings) -> dict:
    """Rough size of the waiting work, so the choice of model is made before money is spent. As soon as some letters of this
    archive have been read, the estimate rests on what those really took."""
    from . import compact as many
    passes, rates = core(settings), COST[settings.ai_reading]
    todo = [i for i, _ in pending(conn, passes)]
    words = sum(i["word_count"] for i in todo)
    requests = len(many.packs(todo)) if passes == COMPACT else len(todo) * (len(passes) + 1)
    charts = db.scalar(conn, "SELECT COUNT(*) FROM chart_asset WHERE kind != 'logo'") or 0
    done = db.one(conn, f"""SELECT COUNT(*) n, SUM(words) words, SUM(a) a, SUM(b) b FROM (SELECT i.word_count words, SUM(e.input_tokens) a, SUM(e.output_tokens) b FROM extraction e JOIN issue i ON i.id=e.issue_id
        WHERE e.provider IN ('anthropic','claude-cli') AND e.pass IN ({','.join('?' * len(passes))}) AND e.output_tokens > 0 GROUP BY i.id HAVING COUNT(DISTINCT e.pass)=?)""", (*passes, len(passes)))
    if done["n"] and done["words"]:
        tokens_in, tokens_out = (int(words * done[k] / done["words"]) for k in ("a", "b"))
    else:
        tokens_in, tokens_out = int(words * rates["in"] + requests * rates["request"]), int(words * rates["out"])
    costs = {m: round(tokens_in / 1e6 * a + tokens_out / 1e6 * b, 2) for m, (a, b) in provider.PRICES.items()}
    return {"issues": len(todo), "requests": requests, "charts": charts, "input_tokens": tokens_in, "output_tokens": tokens_out, "dollars": costs, "measured_on": done["n"], "reading": settings.ai_reading}
