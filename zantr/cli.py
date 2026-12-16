"""Command line. `zantr --help` lists everything; docs/operations.md explains when to use what."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from dataclasses import replace
from pathlib import Path

from . import __version__, config, coverage, db
from .ai import provider


def _open(args) -> tuple[config.Settings, object]:
    settings = config.load(args.workspace)
    conn = db.connect(settings.db_path)
    db.initialise(conn)
    return settings, conn


def _summary(settings, conn) -> None:
    s = coverage.summary(conn, settings)
    f, i, r = s["files"], s["issues"], s["reading"]
    print(f"\nWorkspace  {settings.workspace}" + ("   SYNTHETIC TEST DATA - not Dan Zanger" if settings.is_synthetic else ""))
    print(f"Archive    {settings.archive_dir}")
    print(f"Files      {f['total']}" + "".join(f"  {k}: {v}" for k, v in f["by_status"].items()))
    print(f"Issues     {i['distinct_issues']} distinct, {i['first'] or '-'} to {i['last'] or '-'}, {i['undated']} without a date")
    print(f"Pages      {i['pages']}" + "".join(f"  {k}: {v}" for k, v in i["pages_by_status"].items()))
    print(f"Passages   {r['passages']}: {r['cited']} used as evidence, {r['routine']} routine, {r['unclassified']} unclassified, {r['unread']} not read for meaning")
    print(f"Records    {sum(r['records'].values())} shown, {r['held']} held back")
    print(f"Trades     {s['trade_fields']['total']} documented")
    print(f"To review  {sum(s['review'].values())} open items")
    for x in s["integrations"]:
        print(f"{'ready  ' if x['ready'] else 'not set'}    {x['name']}: {x['detail']}")


def cmd_process(args) -> int:
    from .pipeline import runner
    settings, conn = _open(args)
    options = {"use_ai": not args.no_ai, "span": (args.since, args.until), "improve": args.improve, "plain": args.plain, "rich_only": args.rich, "quick": args.quick}
    if args.patient:
        return _patiently(settings, conn, options, args.portion, args.pause)
    with runner.exclusive(settings):
        runner.process(conn, settings, command="process", force_parse=args.reread, force_extract=args.reextract, limit=args.sample, echo=print, **options)
    _summary(settings, conn)
    return 0


def _patiently(settings, conn, options: dict, portion: int, pause: int) -> int:
    """Reads in portions until nothing waits. At a usage limit it sleeps and tries again, so it can run for days. After each
    portion the site is up to date, and between portions everything else can be done as usual."""
    import time

    from .pipeline import runner
    failures = int(os.environ.get("ZANTR_TRIES_WITHOUT_ANSWER", "0"))
    while True:
        with runner.exclusive(settings):
            stages = runner.process(conn, settings, command="process", limit=portion, spread=False, **options)["stages"]
        if "derive" not in stages:                  # somebody stopped it in the middle; what was read is saved
            print(f"{time.strftime('%d %b %H:%M')}  stopped before the portion was finished")
            return 1
        c, waiting = stages["extract"]["counts"], stages["derive"]["counts"].get("summaries_waiting", 0)
        read, left, why = c.get("letters_read", 0), c.get("issues_waiting", 0), c.get("paused") or (f"{waiting} topic summaries are still to be written" if waiting else None)
        print(f"{time.strftime('%d %b %H:%M')}  read {read} letters, {left} waiting" + (f"; paused: {why}" if why else ""), flush=True)
        if not why and not read:
            print("Done." if not left else "Nothing more can be read now.")
            return 0
        failures = 0 if read else failures + 1
        if failures > 1500:
            print("Gave up after two weeks without an answer.")
            return 1
        if why:
            time.sleep(60 if read else 900)
        elif pause:
            time.sleep(pause * 60)
        os.environ["ZANTR_TRIES_WITHOUT_ANSWER"] = str(failures)
        conn.close()                                # start afresh, so that a change in the program or in .env counts from here on
        sys.stdout.flush()
        os.execv(sys.executable, [sys.executable, *sys.argv])


def cmd_handoff(args) -> int:
    """Pack what is left to read for another AI."""
    settings, conn = _open(args)
    from .ai import handoff
    folder = Path(args.folder or config.ROOT / "handoff").expanduser()
    if folder.exists() and any((folder / "answers").rglob("*.json")):
        print(f"{folder / 'answers'} already holds answers. Take them in first with `zantr take-back {folder}`, or name another folder.")
        return 1
    done = handoff.export(conn, folder, settings.data_dir / "handoff.json")
    print(f"Letters     {done['letters']} in {done['packs']} files\nTopics      {done['groups']} to group, {done['summaries']} to summarise\nFolder      {folder}\nTo upload   {done['zip']}")
    print("These files hold text of the newsletters. Whoever gets them can read it.")
    return 0


def cmd_take_back(args) -> int:
    """Take in the answers of another AI. They pass the same checks as those of Claude."""
    from .ai import handoff
    from .pipeline import runner
    settings, conn = _open(args)
    with runner.exclusive(settings):
        run = runner.Run(conn, settings, "rebuild")
        done = handoff.take_back(run, Path(args.answers).expanduser(), settings.data_dir / "handoff.json", args.model)
        runner.rebuild(run)
        done["summaries_out_of_date"] = db.scalar(conn, "SELECT COUNT(*) FROM synthesis WHERE stale=1") or 0
        run.finish("done")
    for line in done.pop("trouble"):
        print("!", line)
    print("\n".join(f"{k.replace('_', ' '):<26}{v}" for k, v in done.items()))
    return 0


def cmd_from_scratch(args) -> int:
    """Pack the whole archive, without any result, for an independent study by another AI."""
    settings, conn = _open(args)
    from .ai import scratch
    folder = Path(args.folder or config.ROOT / "gpt-from-scratch").expanduser()
    if folder.exists() and any((folder / "answers").rglob("*.*")):
        print(f"{folder} already holds answers. Name another folder.")
        return 1
    done = scratch.export(conn, folder, settings.data_dir / "from-scratch.json")
    print(f"Letters     {done['letters']} in {done['files']} files, {done['years']} years\nFolder      {folder}")
    print("The folder holds the full text of the newsletters. Whoever gets it can read it.")
    return 0


def cmd_second_version(args) -> int:
    """Build a database of its own from the answers of another AI, so that the two versions can be compared."""
    from .ai import scratch
    from .pipeline import runner
    settings = config.load(args.workspace)
    own = replace(settings, data_dir=Path(args.data or config.ROOT / "data-gpt").expanduser().resolve())
    if own.data_dir == settings.data_dir.resolve():
        print("The second version needs a folder of its own.")
        return 1
    own.data_dir.mkdir(parents=True, exist_ok=True)
    conn = db.connect(own.db_path)
    db.initialise(conn)
    with runner.exclusive(own):
        if not db.scalar(conn, "SELECT COUNT(*) FROM issue"):
            runner.process(conn, own, command="process", use_ai=False, echo=print)
        run = runner.Run(conn, own, "rebuild")
        done = scratch.take_in(run, Path(args.folder).expanduser(), settings.data_dir / "from-scratch.json", args.model)
        run.finish("done")
    for line in done.pop("trouble")[:40]:
        print("!", line)
    print("\n".join(f"{k.replace('_', ' '):<26}{v}" for k, v in done.items()))
    print(f"Look at it with: ZANTR_DATA_DIR={own.data_dir} uv run zantr serve --port 8422")
    return 0


def cmd_rebuild(args) -> int:
    from .pipeline import runner
    settings, conn = _open(args)
    with runner.exclusive(settings):
        run = runner.Run(conn, settings, "rebuild")
        if args.answers:
            from .ai import compact
            print(compact.replay(run))
        runner.rebuild(run)
        run.finish("done")
    _summary(settings, conn)
    return 0


def cmd_study(args) -> int:
    """Check the written study and put it on the site."""
    from . import study
    from .pipeline import runner
    settings, conn = _open(args)
    with runner.exclusive(settings):
        done = study.load(conn, settings.data_dir)
    problems = done.pop("problems")
    print(f"Years {done.get('years', 0)}, cases {done.get('cases', 0)}, study {'yes' if done.get('study') else 'no'}; {done.get('sources', 0)} sentences linked, {done['left_out']} statements left out")
    for name, rows in problems.items():
        for r in rows:
            print(f"  {name}: {r}")
    return 1 if problems else 0


def cmd_summaries(args) -> int:
    """Write the topic summaries again that are out of date, and nothing else."""
    from .ai import synthesise
    from .pipeline import runner
    settings, conn = _open(args)
    with runner.exclusive(settings):
        old, every = synthesise.mark_stale(conn), db.scalar(conn, "SELECT COUNT(*) FROM synthesis WHERE subject_type='term'")
        print(f"{old} of {every} topic summaries are out of date")
        if args.list:
            for r in conn.execute("SELECT t.name, s.model FROM synthesis s JOIN term t ON t.id=s.subject_id WHERE s.stale=1 ORDER BY t.name"):
                print(f"  {r['name']} (by {r['model']})")
        if args.list or not old:
            return 0
        run = runner.Run(conn, settings, "summaries")
        try:
            for name, written in synthesise.renew(conn, settings, run.log):
                print(f"  {'written again' if written else 'no usable answer':<18}{name}", flush=True)
        except provider.AiUnavailable as exc:
            print(f"Paused: {exc}. Start it again later; what is written stays.")
            run.finish("stopped")
            return 1
        run.finish("done")
    return 0


def cmd_status(args) -> int:
    settings, conn = _open(args)
    _summary(settings, conn)
    return 0


def cmd_estimate(args) -> int:
    from .ai import extract
    settings, conn = _open(args)
    e = extract.estimate(conn, settings)
    print(f"{e['issues']} issues are waiting to be read: about {e['input_tokens']:,} tokens in and {e['output_tokens']:,} out, {e['requests']:,} requests.")
    print(f"Based on what {e['measured_on']} letters of this archive really took." if e["measured_on"] else "Based on a dozen letters. Read a sample first (`zantr process --sample 20`), then this rests on your own letters.")
    print("Cost through the Claude API (half that with `zantr batch`):")
    for model, dollars in e["dollars"].items():
        print(f"  {model:<20} ${dollars:,.2f}" + ("   <- selected" if model == settings.ai_model else ""))
    print("With ZANTR_AI_PROVIDER=claude-cli the work counts against your Claude plan's usage limits instead.")
    return 0


def cmd_batch(args) -> int:
    from .ai import extract
    from .pipeline import runner
    settings, conn = _open(args)
    with runner.exclusive(settings):
        run = runner.Run(conn, settings, f"batch {args.action}")
        with run.stage("extract") as c:
            c.update(extract.submit_batch(run, limit=args.limit) if args.action == "submit" else extract.collect_batches(run))
        if args.action == "collect" and c.get("batches_collected"):
            runner.rebuild(run)
        run.finish("done")
        print(dict(c))
    return 0


def cmd_serve(args) -> int:
    from .api.server import serve
    serve(config.load(args.workspace), host=args.host, port=args.port)
    return 0


def cmd_prices(args) -> int:
    from .market import prices
    settings, conn = _open(args)
    paths = sorted(p for p in Path(args.path).rglob("*.csv")) if Path(args.path).is_dir() else [Path(args.path)]
    failed = 0
    for p in paths:
        try:
            r = prices.import_csv(conn, p, args.symbol or p.stem.split("_")[0].split("-")[0], source=args.source, adjustment=args.adjustment, company_id=args.company)
            print(f"{p.name}: {r['bars']} days, {r['from']} to {r['to']}" + (f", {len(r['problems'])} rows refused" if r["problems"] else ""))
            for line in r["problems"][:5]:
                print(f"  {line}")
        except prices.PriceError as exc:
            failed += 1
            print(f"{p.name}: {exc}")
    print("Run `zantr rebuild` to use the new prices.")
    return 1 if failed else 0


def cmd_action(args) -> int:
    from .market import prices
    _, conn = _open(args)
    prices.add_action(conn, args.symbol, args.date, args.kind, args.source, ratio=args.ratio, new_symbol=args.new_symbol)
    print("Saved. Run `zantr rebuild` to apply it.")
    return 0


def cmd_corrections(args) -> int:
    from .pipeline import corrections
    _, conn = _open(args)
    if args.action == "export":
        rows = corrections.export(conn)
        Path(args.file).write_text(json.dumps(rows, indent=2), encoding="utf-8")
        print(f"Saved {len(rows['correction'])} corrections, {sum(len(rows[t]) for t in ('link_decision', 'company_decision', 'copy_decision'))} answers to open questions, "
              f"{len(rows['learning_attempt'])} practice answers and {len(rows['ask_thread'])} conversations to {args.file}")
        return 0
    counts = corrections.restore(conn, json.loads(Path(args.file).read_text(encoding="utf-8")))
    print(f"Added {counts['correction']} corrections, {sum(counts[t] for t in ('link_decision', 'company_decision', 'copy_decision'))} answers, {counts['learning_attempt']} practice answers and {counts['ask_thread']} conversations.\n"
          "Run `zantr process` to apply them.")
    return 0


def cmd_fixture(args) -> int:
    from .fixtures import build
    settings = config.load(args.workspace or "fixture")        # build() refuses the real archive
    n = build(settings, scale=args.scale)
    run = f"uv run zantr --workspace {settings.workspace}"
    print(f"Wrote {n} invented newsletters to {settings.archive_dir}\nNext:\n  {run} process\n  {run} prices {shlex.quote(str(settings.data_dir / 'prices'))} --source \"Invented test prices\" --adjustment unadjusted\n  {run} rebuild\n  {run} serve")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="zantr", description="Private research archive of Dan Zanger's newsletters.")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--workspace", help="leave out for the real archive; 'fixture' is the isolated synthetic test workspace")
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("process", help="read everything new in the archive folder; carries on where it stopped")
    c.add_argument("--no-ai", action="store_true", help="skip AI reading for this run")
    c.add_argument("--sample", type=int, metavar="N", help="let the AI read only N waiting issues, spread over the whole period")
    c.add_argument("--from", dest="since", metavar="DATE", help="let the AI read only letters from this day on, such as 2000-01-01")
    c.add_argument("--to", dest="until", metavar="DATE", help="let the AI read only letters up to this day")
    c.add_argument("--patient", action="store_true", help="go on until every letter is read; sleep at a usage limit and continue after it")
    c.add_argument("--portion", type=int, default=240, metavar="N", help="with --patient: letters per portion (240)")
    c.add_argument("--pause", type=int, default=0, metavar="MINUTES", help="with --patient: rest between portions, so that your Claude plan has room for other work")
    c.add_argument("--quick", action="store_true", help="a first reading only: the summaries of topics are left to the careful one")
    c.add_argument("--plain", action="store_true", help="only letters without trades, cash levels or lessons, judged by their words; for the small model")
    c.add_argument("--rich", action="store_true", help="with --improve: only the letters with trades, cash levels and lessons")
    c.add_argument("--improve", action="store_true", help="read again, with the model set now, the letters that only had a first reading by the small model")
    c.add_argument("--reread", action="store_true", help="read every file again, for example after changing the OCR language")
    c.add_argument("--reextract", action="store_true", help="send every issue to the AI again")
    c.set_defaults(run=cmd_process)
    c = sub.add_parser("handoff", help="pack what is left to read for another AI, such as ChatGPT")
    c.add_argument("folder", nargs="?", help="where to put it (handoff/ in this folder)")
    c.set_defaults(run=cmd_handoff)

    c = sub.add_parser("take-back", help="take in the answers of another AI")
    c.add_argument("answers", help="the handoff folder, or zantr-answers.zip")
    c.add_argument("--model", default="ChatGPT", help="who wrote them; the site shows it beside each summary")
    c.set_defaults(run=cmd_take_back)

    c = sub.add_parser("from-scratch", help="pack the whole archive for an independent study by another AI")
    c.add_argument("folder", nargs="?", help="where to put it (gpt-from-scratch/ in this folder)")
    c.set_defaults(run=cmd_from_scratch)

    c = sub.add_parser("second-version", help="build a separate database from the answers of that study")
    c.add_argument("folder", help="the folder with its answers")
    c.add_argument("--data", help="where the separate database goes (data-gpt/ in this folder)")
    c.add_argument("--model", default="ChatGPT", help="who wrote the answers")
    c.set_defaults(run=cmd_second_version)

    c = sub.add_parser("rebuild", help="recalculate trades, statistics, links, study material and search from saved records")
    c.add_argument("--answers", action="store_true", help="first make the entries again from the saved AI answers; nothing is sent")
    c.set_defaults(run=cmd_rebuild)
    c = sub.add_parser("study", help="check the written study in data/study (portraits of the years, cases, study.md) and put it on the site")
    c.set_defaults(run=cmd_study)

    c = sub.add_parser("summaries", help="write the topic summaries again that are out of date; up to 40 passages go to the AI for each")
    c.add_argument("--list", action="store_true", help="only name them")
    c.set_defaults(run=cmd_summaries)
    c = sub.add_parser("status", help="what is in the archive and what is missing")
    c.set_defaults(run=cmd_status)
    c = sub.add_parser("estimate", help="what AI reading of the waiting issues would cost")
    c.set_defaults(run=cmd_estimate)
    c = sub.add_parser("batch", help="half-price AI reading through the Claude batch service (Claude API only)")
    c.add_argument("action", choices=["submit", "collect"])
    c.add_argument("--limit", type=int)
    c.set_defaults(run=cmd_batch)
    c = sub.add_parser("serve", help="start the website")
    c.add_argument("--host")
    c.add_argument("--port", type=int)
    c.set_defaults(run=cmd_serve)
    c = sub.add_parser("prices", help="import daily price history from CSV files (file name = symbol)")
    c.add_argument("path")
    c.add_argument("--symbol")
    c.add_argument("--company", help="company id, when a symbol stands for more than one company")
    c.add_argument("--source", required=True, help="where the prices come from, shown under every chart")
    c.add_argument("--adjustment", required=True, choices=["unadjusted", "split_adjusted", "split_and_dividend_adjusted", "unknown"])
    c.set_defaults(run=cmd_prices)
    c = sub.add_parser("action", help="record a stock split, rename or delisting")
    c.add_argument("symbol")
    c.add_argument("date")
    c.add_argument("kind", choices=["split", "reverse_split", "dividend", "rename", "delisting", "merger"])
    c.add_argument("--ratio", type=float, help="new shares per old share, 2 for a 2-for-1 split")
    c.add_argument("--new-symbol")
    c.add_argument("--source", required=True)
    c.set_defaults(run=cmd_action)
    c = sub.add_parser("corrections", help="save or restore everything a person decided")
    c.add_argument("action", choices=["export", "import"])
    c.add_argument("file")
    c.set_defaults(run=cmd_corrections)
    c = sub.add_parser("fixture", help="write the synthetic test newsletters (invented author, invented stocks)")
    c.add_argument("--scale", type=int, default=1)
    c.set_defaults(run=cmd_fixture)

    args = p.parse_args(argv)
    try:
        return args.run(args)
    except provider.AiUnavailable as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
