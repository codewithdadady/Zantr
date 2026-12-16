"""The whole pipeline on a small synthetic archive: every file accounted for, every quote real, every run repeatable."""

import json
import os
import shutil
from collections import Counter

import pytest

from tests.helpers import event, open_db, report, workspace
from zantr import config, coverage, db, fixtures
from zantr.market import prices
from zantr.pipeline import corrections, runner


def everything(conn):
    skip = {"run", "run_log", "checkpoint", "meta"}
    out = {}
    for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE '%_fts%' AND name NOT LIKE 'sqlite_%'"):
        if name in skip:
            continue
        rows = [{k: v for k, v in dict(r).items() if not k.endswith("_at")} for r in conn.execute(f"SELECT * FROM {name}")]
        out[name] = sorted(json.dumps(r, sort_keys=True) for r in rows)
    return out


def test_every_file_is_accounted_for(world):
    rows = db.rows(world["conn"], "SELECT path, status, status_reason FROM source_file")
    on_disk = {str(p) for p in world["originals"]}
    assert {r["path"] for r in rows if "!/" not in r["path"]} == on_disk
    by = {r["path"]: r for r in rows}
    assert by["broken.pdf"]["status"] == "failed" and by["broken.pdf"]["status_reason"]
    assert by["notes.xyz"]["status"] == "unsupported"
    assert by["copy of a letter.pdf"]["status"] == "duplicate"
    assert by["more-letters.zip"]["status"] == "container" and any("more-letters.zip!/" in p for p in by)
    assert all(r["status_reason"] for r in rows if r["status"] in ("failed", "unsupported", "duplicate"))
    assert sum(coverage.files(world["conn"])["by_status"].values()) == len(rows)


def test_originals_are_untouched(world):
    root = world["settings"].archive_dir
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == world["originals"]


def test_formats_dates_and_ocr(world):
    conn = world["conn"]
    formats = {r["format"] for r in conn.execute("SELECT DISTINCT f.format FROM issue i JOIN source_file f ON f.id=i.file_id")}
    assert {"pdf", "html", "text", "email", "docx"} <= formats
    assert db.scalar(conn, "SELECT COUNT(*) FROM issue WHERE text_method='ocr'") >= 5
    wrong = [r["path"] for r in conn.execute("SELECT f.path, i.publication_date d FROM issue i JOIN source_file f ON f.id=i.file_id WHERE f.filename LIKE 'sample-letter-%'") if r["d"] not in r["path"]]
    assert wrong == []
    undated = db.one(conn, "SELECT i.* FROM issue i JOIN source_file f ON f.id=i.file_id WHERE f.path='undated.txt'")
    assert undated["publication_date"] is None and undated["date_precision"] == "unknown"
    clash = db.one(conn, "SELECT i.* FROM issue i JOIN source_file f ON f.id=i.file_id WHERE f.path='2006-03-12 letter.txt'")
    assert clash["date_conflict"] == 1
    assert db.scalar(conn, "SELECT COUNT(*) FROM review_item WHERE kind='date' AND status='open'") == 2


def test_every_citation_is_exactly_what_the_page_says(world):
    conn = world["conn"]
    n = 0
    for c in conn.execute("SELECT c.quote, c.char_start, c.char_end, p.text, p.char_start a, p.char_end b, g.text page FROM citation c JOIN passage p ON p.id=c.passage_id JOIN page g ON g.id=p.page_id"):
        assert c["text"][c["char_start"]:c["char_end"]] == c["quote"]
        assert c["page"][c["a"]:c["b"]] == c["text"]
        n += 1
    assert n > 300
    assert db.scalar(conn, "SELECT COUNT(*) FROM record r WHERE r.status='active' AND NOT EXISTS (SELECT 1 FROM citation c WHERE c.record_id=r.id)") == 0


def test_house_text_is_set_aside_but_his_weekly_position_is_not(world):
    conn = world["conn"]
    house = {r["text"] for r in conn.execute("SELECT DISTINCT text FROM passage WHERE boilerplate=1")}
    assert fixtures.NOTICE in house
    assert not any("bear market" in t or "in cash" in t or "invested" in t for t in house)
    issues, notes = db.one(conn, "SELECT (SELECT COUNT(*) FROM issue i JOIN source_file f ON f.id=i.file_id WHERE f.filename LIKE 'sample-letter-%') a, (SELECT COUNT(DISTINCT issue_id) FROM record WHERE type='market_note' AND status='active') b").values()
    assert notes >= issues - 2                          # a badly scanned page may be held back


def test_trades_match_what_the_fixture_made_up(world):
    """Each invented trade appears, none is merged with another, and nothing extra counts as a purchase."""
    conn, truth = world["conn"], world["truth"]
    eps = db.rows(conn, "SELECT * FROM episode")
    held = {r["symbol_text"] for r in conn.execute("SELECT t.symbol_text FROM trade_report t JOIN record r ON r.id=t.record_id WHERE r.status='held'")}
    entries = Counter((e["symbol"], e["entry_date"]) for e in eps if e["entry_date"])
    assert max(entries.values()) == 1
    real = {(t["symbol"], t["bought"]): t for t in truth}
    missing = [k for k in real if k not in entries and k[0] not in held]
    assert missing == []
    assert [k for k in entries if k not in real] == []
    checked, specials = 0, set()
    for e in eps:
        t = real.get((e["symbol"], e["entry_date"]))
        if not t or e["state"] != "closed":
            continue
        assert e["exit_date"] == t["sold"]
        got = db.one(conn, "SELECT value, low, high, reason FROM episode_metric WHERE episode_id=? AND metric='return_pct'", (e["id"],))
        if "low" in t:                                  # he gave a price range, so the result is a range too
            assert got["value"] is None and (got["low"], got["high"]) == (pytest.approx(t["low"]), pytest.approx(t["high"])) and e["outcome"] == "win"
            continue
        if "return" in t:                               # worked out by hand in fixtures.py
            assert got["value"] == pytest.approx(t["return"]) and db.scalar(conn, "SELECT value FROM episode_metric WHERE episode_id=? AND metric='r_multiple'", (e["id"],)) == pytest.approx(t["r"])
            assert e["outcome"] == ("breakeven" if t["return"] == 0 else "win")
            if "usd" in t:
                assert db.scalar(conn, "SELECT value FROM episode_metric WHERE episode_id=? AND metric='pnl_gross_usd'", (e["id"],)) == pytest.approx(t["usd"])
            specials.add(t["symbol"])
            continue
        half = sum(p["share"] * (p["price"] / t["entry"] - 1) for p in t["parts"])
        left = 1 - sum(p["share"] for p in t["parts"])
        expected = (half + left * (t["exit"] / t["entry"] - 1)) * 100
        assert got["value"] == pytest.approx(expected, abs=1e-6), (e["symbol"], got["reason"])
        risk = (t["entry"] - t["stop"]) / t["entry"] * 100
        r = db.scalar(conn, "SELECT value FROM episode_metric WHERE episode_id=? AND metric='r_multiple'", (e["id"],))
        if r is None:                                   # only when the line with the stop was unreadable and therefore held back
            assert db.scalar(conn, "SELECT COUNT(*) FROM trade_event v JOIN record r ON r.id=v.record_id WHERE v.type='initial_stop' AND r.status='held' AND json_extract(r.raw, '$.price_text')=?", (f"{t['stop']:.2f}",)) == 1
        else:
            assert r == pytest.approx(expected / risk, rel=1e-6)
        assert e["outcome"] == ("win" if expected > 0 else "loss")
        checked += 1
    assert checked >= 10 and specials == {"ZZTM", "ZZTN", "ZZTO"}
    old = db.one(conn, "SELECT * FROM episode WHERE symbol='ZZTQ'")                  # the look back counts as a trade, the teaching example does not
    assert old["classification"] == "retrospective" and old["entry_date"] is None and db.scalar(conn, "SELECT COUNT(*) FROM episode WHERE symbol='ZZTQ'") == 1


def test_a_second_run_changes_nothing(world):
    conn, settings = world["conn"], world["settings"]
    before = everything(conn)
    progress = runner.process(conn, settings)
    assert progress["stages"]["parse"]["counts"]["files_to_read"] == 1              # only the broken file is tried again
    after = everything(conn)
    assert {t: len(v) for t, v in before.items()} == {t: len(v) for t, v in after.items()}
    for table in before:
        assert before[table] == after[table], table


def test_an_interrupted_run_carries_on(tmp_path, monkeypatch):
    settings = workspace(tmp_path / "data", tmp_path / "letters")
    fixtures.build(settings, only=24)
    conn = open_db(settings)
    real = runner.parse.store_file
    calls = []

    def stop_after_five(*args, **kw):
        calls.append(1)
        if len(calls) > 5:
            raise KeyboardInterrupt
        return real(*args, **kw)

    monkeypatch.setattr(runner.parse, "store_file", stop_after_five)
    with pytest.raises(KeyboardInterrupt):
        runner.process(conn, settings)
    assert db.scalar(conn, "SELECT status FROM run ORDER BY started_at DESC LIMIT 1") == "failed"
    kept = db.scalar(conn, "SELECT COUNT(*) FROM checkpoint WHERE stage='parse' AND status='done'")
    assert kept == 5
    monkeypatch.setattr(runner.parse, "store_file", real)
    progress = runner.process(conn, settings)
    total = db.scalar(conn, "SELECT COUNT(*) FROM checkpoint WHERE stage='parse'")
    assert progress["stages"]["parse"]["counts"]["files_to_read"] == total - 5

    clean = tmp_path / "again"
    shutil.copytree(settings.data_dir / "answers", clean / "answers")
    other = workspace(clean, settings.archive_dir)
    fresh = open_db(other)
    runner.process(fresh, other)
    for table, columns in {"issue": "id, publication_date, text_hash, edition_group", "passage": "id, text, boilerplate", "record": "id, type, status, raw", "citation": "id, quote, passage_id", "episode": "id, state, outcome, entry_date, exit_date",
                           "episode_event": "id, type, price_low, event_date", "episode_metric": "episode_id, metric, value, reason", "learning_item": "id, prompt, answer", "edge": "src_id, rel, dst_id, basis"}.items():
        both = [sorted(tuple(map(repr, r)) for r in c.execute(f"SELECT {columns} FROM {table}")) for c in (conn, fresh)]
        assert both[0] and both[0] == both[1], table


def test_a_correction_reaches_every_number_and_can_be_undone(world):
    conn, settings = world["conn"], world["settings"]
    ep = db.one(conn, "SELECT e.* FROM episode e JOIN episode_metric m ON m.episode_id=e.id AND m.metric='r_multiple' WHERE m.value IS NOT NULL AND e.outcome='win' ORDER BY e.id LIMIT 1")
    event = db.scalar(conn, "SELECT s.event_record_id FROM episode_event v JOIN episode_event_source s ON s.episode_event_id=v.id WHERE v.episode_id=? AND v.type='entry'", (ep["id"],))
    price = db.scalar(conn, "SELECT price_low FROM trade_event WHERE record_id=?", (event,))
    old = db.scalar(conn, "SELECT value FROM episode_metric WHERE episode_id=? AND metric='return_pct'", (ep["id"],))

    def rebuild():
        run = runner.Run(conn, settings, "test")
        runner.rebuild(run)
        run.finish("done")
        return db.scalar(conn, "SELECT value FROM episode_metric WHERE episode_id=? AND metric='return_pct'", (ep["id"],)), db.scalar(conn, "SELECT outcome FROM episode WHERE id=?", (ep["id"],))

    c = corrections.make(conn, "record", event, "price_text", f"{price * 1.02:.2f}", "misread by the test")
    value, outcome = rebuild()
    new_entry = round(price * 1.02, 2)
    assert outcome == "win" and value == pytest.approx(((1 + old / 100) * price / new_entry - 1) * 100, abs=1e-6)
    raw = json.loads(db.scalar(conn, "SELECT raw FROM record WHERE id=?", (event,)))
    assert f"{price:.2f}" in json.dumps(raw)                                         # what was extracted stays readable
    runner.process(conn, settings, force_extract=True)                               # a correction survives reading everything again
    assert db.scalar(conn, "SELECT value FROM episode_metric WHERE episode_id=? AND metric='return_pct'", (ep["id"],)) == pytest.approx(value)
    worse = corrections.make(conn, "record", event, "price_text", f"{price * 40:.2f}", "a wrong correction")
    _, outcome = rebuild()
    assert outcome == "unknown" and db.scalar(conn, "SELECT outcome_basis FROM episode WHERE id=?", (ep["id"],)) == "conflict"      # his words say win, the price says loss
    corrections.undo(conn, worse["id"])
    assert rebuild() == (pytest.approx(value), "win")
    corrections.undo(conn, c["id"])
    assert rebuild() == (pytest.approx(old), "win")
    with pytest.raises(corrections.CorrectionError):
        corrections.make(conn, "record", event, "price_text", "5", " ")
    with pytest.raises(corrections.CorrectionError):
        corrections.make(conn, "record", event, "raw", "{}", "not allowed")


def test_price_history_changes_only_what_depends_on_it(world):
    conn, settings = world["conn"], world["settings"]
    before = {(r["episode_id"], r["metric"]): r["value"] for r in conn.execute("SELECT * FROM episode_metric")}
    for f in sorted((settings.data_dir / "prices").glob("*.csv")):
        prices.import_csv(conn, f, f.stem, source="invented", adjustment="unadjusted")
    run = runner.Run(conn, settings, "test")
    runner.rebuild(run)
    run.finish("done")
    after = {(r["episode_id"], r["metric"]): r["value"] for r in conn.execute("SELECT * FROM episode_metric")}
    changed = {m for (e, m), v in after.items() if before[e, m] != v}
    assert changed and changed <= {"mfe_pct", "mae_pct", "mfe_r", "mae_r", "after_exit_pct", "target_reached"}
    for ep in db.rows(conn, "SELECT id FROM episode WHERE outcome='win' AND outcome_basis='calculated'"):
        best, got = after.get((ep["id"], "mfe_pct")), after[ep["id"], "return_pct"]
        assert best is None or best >= 0 and got is not None


def test_the_real_archive_refuses_made_up_answers(tmp_path, monkeypatch):
    monkeypatch.delenv("ZANTR_WORKSPACE", raising=False)
    monkeypatch.setenv("ZANTR_AI_PROVIDER", "fixture")
    with pytest.raises(ValueError, match="blocked for the real archive"):
        config.load()
    monkeypatch.setenv("ZANTR_AI_PROVIDER", "off")
    real = config.load()
    assert not real.is_synthetic
    with pytest.raises(ValueError, match="never go into the real archive"):
        fixtures.build(real)
    monkeypatch.setenv("ZANTR_DATA_DIR", str(tmp_path))                              # a test workspace ignores the real archive's folders
    assert config.load("demo").data_dir != config.load().data_dir


def test_a_misread_first_person_is_put_right_and_nothing_else():
    from zantr.pipeline.ocr import capital_i
    assert capital_i("| bought ZZTA at 31.10 and | am still holding it.") == "I bought ZZTA at 31.10 and I am still holding it."
    assert capital_i("“|’ve never seen this, l think.") == "“I’ve never seen this, I think."
    for same in ("ZZTA | Fictional Widgets | 29.35 | new", "ZZTA | 29.35", "Level 1 sold out", "all l0 of them", "a | B"):
        assert capital_i(same) == same


def test_reused_text_years_apart_is_not_a_question(arch):
    from zantr.pipeline import corpus
    house = " ".join(f"Rule {n}: cut every invented loss before it reaches {n} percent of the sample account." for n in range(1, 9))
    far = [arch.issue("2005-03-06", house, "The sample market rose and nine stocks broke out on heavy volume this week."), arch.issue("2009-08-02", house, "Everything fell apart and no chart looks right to me at the moment, so I wait.")]
    near = [arch.issue("2012-05-06", house, "A quiet week with very little to report from the sample market or its leaders."), arch.issue("2012-05-09", house, "Midweek I changed nothing at all and went fishing with an old friend instead.")]
    corpus.find_editions(arch.conn, lambda *a, **k: None)
    pairs = {frozenset((r["issue_a"], r["issue_b"])) for r in arch.conn.execute("SELECT issue_a, issue_b FROM issue_overlap")}
    assert frozenset(near) in pairs and frozenset(far) not in pairs
    assert {r["subject_id"] for r in arch.conn.execute("SELECT subject_id FROM review_item WHERE kind='duplicate'")} <= set(near)


def test_a_damaged_file_is_explained_in_plain_words():
    from zantr.pipeline.runner import _why
    said = _why(RuntimeError("Failed to open file '/Users/someone/secret/broken.pdf' as type pdf."), {"format": "pdf"})
    assert said == "The file is damaged or empty, or it is not really a PDF file."


def test_the_ai_account_in_the_env_file_is_never_used_by_a_test_workspace(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("ZANTR_AI_PROVIDER=claude-cli\nZANTR_PORT=9000\n")
    for key in ("ZANTR_AI_PROVIDER", "ZANTR_PORT", "ZANTR_WORKSPACE"):
        monkeypatch.setenv(key, "")                     # so that whatever load() sets is taken back after this test
        monkeypatch.delenv(key)
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "_FROM_FILE", set())
    for _ in range(2):                                  # in either order, and again later in the same process
        assert (config.load("fixture").ai_provider, config.load("fixture").port) == ("fixture", 8421)
        assert "ZANTR_AI_PROVIDER" not in os.environ, "a background run would inherit it"
        assert (config.load("archive").ai_provider, config.load("archive").port) == ("claude-cli", 9000)
    monkeypatch.setenv("ZANTR_AI_PROVIDER", "off")      # given with the command itself
    monkeypatch.setattr(config, "_FROM_FILE", set())
    assert config.load("fixture").ai_provider == "off"


def test_a_small_l_read_for_a_capital_i_is_put_right():
    from zantr.pipeline.ocr import capital_i
    assert capital_i("lf the lndex holds, lt's fine. ls lntel Corp. or lBM a buy? ln time.") == "If the Index holds, It's fine. Is Intel Corp. or IBM a buy? In time."
    assert capital_i("lmportant: lnvestor's lnc. and lcahn") == "Important: Investor's Inc. and Icahn"
    for fine in ("a long list of late leaders", "100 lbs of lumber, ltd", "all the llama let lie", "Will it sell? Full tilt."):
        assert capital_i(fine) == fine


def test_decisions_move_to_another_computer(tmp_path):
    """The letters and the exported decisions are enough: a fresh database ends up with the same trades and numbers."""
    here = workspace(tmp_path / "here", tmp_path / "letters")
    fixtures.build(here, only=40)
    conn = open_db(here)
    runner.process(conn, here)
    event = db.one(conn, "SELECT e.record_id, e.price_low FROM trade_event e JOIN record r ON r.id=e.record_id WHERE r.status='active' AND e.type='entry' AND e.executed='yes' AND e.price_low IS NOT NULL ORDER BY e.record_id")
    issue = db.scalar(conn, "SELECT id FROM issue WHERE publication_date IS NULL")
    corrections.make(conn, "record", event["record_id"], "price_text", f"{event['price_low'] * 1.02:.2f}", "misread by the test")
    corrections.make(conn, "issue", issue, "publication_date", "2003-08-03", "found on the envelope")
    conn.execute("INSERT INTO learning_attempt(item_id, at, response, correct, grade) VALUES ('lrn_x','2026-01-02T03:04:05Z','\"a\"',1,2)")
    conn.execute("INSERT INTO ask_thread VALUES ('t1','A question','2026-01-01','2026-01-01')")
    conn.execute("INSERT INTO ask_message VALUES ('m1','t1','reader','{}','2026-01-01')")
    run = runner.Run(conn, here, "rebuild")
    runner.rebuild(run)
    run.finish("done")
    saved = json.loads(json.dumps(corrections.export(conn)))

    there = workspace(tmp_path / "there", here.archive_dir)
    shutil.copytree(here.data_dir / "answers", there.data_dir / "answers")
    new = open_db(there)
    runner.process(new, there)
    for _ in range(2):                                   # importing twice changes nothing
        corrections.restore(new, saved)
    run = runner.Run(new, there, "rebuild")
    runner.rebuild(run)
    run.finish("done")
    numbers = "SELECT episode_id, metric, value, low, high, reason FROM episode_metric ORDER BY 1, 2"
    assert [tuple(r) for r in conn.execute(numbers)] == [tuple(r) for r in new.execute(numbers)]
    assert db.scalar(new, "SELECT publication_date FROM issue WHERE id=?", (issue,)) == "2003-08-03"
    assert db.scalar(new, "SELECT verification FROM record WHERE id=?", (event["record_id"],)) == "person_verified"
    assert [db.scalar(new, f"SELECT COUNT(*) FROM {t}") for t in ("correction", "learning_attempt", "ask_thread", "ask_message")] == [2, 1, 1, 1]


def test_the_cost_estimate_rests_on_what_reading_really_took(tmp_path):
    from zantr.ai import extract
    settings = workspace(tmp_path / "data", tmp_path / "letters")
    fixtures.build(settings, only=20)
    conn = open_db(settings)
    runner.process(conn, settings, use_ai=False)
    before = extract.estimate(conn, settings)
    words = db.scalar(conn, "SELECT SUM(word_count) FROM issue WHERE id=edition_group AND status!='unreadable'")
    assert before["measured_on"] == 0 and before["output_tokens"] == pytest.approx(words * extract.COST["thorough"]["out"], rel=0.01) and before["issues"] > 15
    i = db.one(conn, "SELECT id, word_count FROM issue WHERE word_count > 50 ORDER BY id")
    add = lambda name, provider, out: conn.execute("INSERT INTO extraction(id, issue_id, pass, chunk, provider, model, prompt_version, schema_version, input_hash, response, input_tokens, output_tokens, created_at) "    # noqa: E731
                                                   "VALUES (?,?,?,0,?,'m','1','1','h','{}',?,?,'')", (f"{name}{provider}", i["id"], name, provider, 1000, out))
    add("trades", "fixture", 999999)                                  # invented answers cost nothing and prove nothing
    add("trades", "claude-cli", i["word_count"] * 4)
    assert extract.estimate(conn, settings)["measured_on"] == 0       # one pass is not a whole letter
    add("market", "claude-cli", i["word_count"] * 3), add("notes", "claude-cli", i["word_count"] * 3)
    after = extract.estimate(conn, settings)
    assert after["measured_on"] == 1 and after["output_tokens"] == pytest.approx(words * 10, rel=0.01)


def test_a_trade_in_an_unnamed_stock_is_a_mention_until_the_stock_is_known(arch):
    """Two such stories must never be joined to one trade."""
    for day, price in (("2005-03-13", 40), ("2005-04-10", 70)):
        q = f"Years ago I sold my biggest winner at {price}."
        arch.read(day, q, report("", q, [event("exit", q, str(price))], classification="retrospective", state="closed", outcome="win"))
    assert arch.rebuild() == []
    assert [r["classification"] for r in arch.conn.execute("SELECT classification FROM trade_report")] == ["unnamed", "unnamed"]
    rid = db.scalar(arch.conn, "SELECT record_id FROM trade_report ORDER BY record_id")
    corrections.make(arch.conn, "record", rid, "symbol_text", "ZZTA", "he names it in another letter")
    ep, = arch.rebuild()
    assert ep["symbol"] == "ZZTA" and ep["classification"] == "retrospective"
