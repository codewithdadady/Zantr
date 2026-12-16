"""Search, Ask, the knowledge graph and the study material."""

import json
import re

import pytest

from zantr import coverage, db
from zantr.analytics import performance
from zantr.graph import build as graph
from zantr.search import ask, find

# ───────────────────────────── searching without AI ─────────────────────────────


def test_exact_phrase_words_and_exclusion(priced):
    conn = priced["conn"]
    r = find.passages(conn, "sitting in cash is the best trade", mode="exact", limit=100)
    assert r["total"] > 0 and all("sitting in cash is the best trade" in h["text"].lower() for h in r["hits"])
    every = find.passages(conn, '"stop trading"', limit=100)
    fewer = find.passages(conn, '"stop trading" -loudly', limit=100)
    assert fewer["total"] < every["total"] and not any("loudly" in h["text"] for h in fewer["hits"])
    for h in every["hits"]:
        assert h["highlights"] and all(h["text"][a:b].lower().startswith("stop trading") for a, b in h["highlights"])


def test_filters_dates_symbols_and_paging(priced):
    conn = priced["conn"]
    r = find.passages(conn, "bought", find.Where(start="2005-01-01", end="2005-12-31"), limit=100)
    assert r["hits"] and {h["publication_date"][:4] for h in r["hits"]} == {"2005"}
    symbol = db.scalar(conn, "SELECT symbol FROM episode LIMIT 1")
    r = find.passages(conn, "", find.Where(symbol=symbol), limit=500)
    assert r["total"] > 0 and all(symbol in h["text"] or symbol[:-1] in h["text"] for h in r["hits"])
    everything = find.passages(conn, "stock", limit=500)
    pages = [find.passages(conn, "stock", limit=7, offset=o)["hits"] for o in range(0, everything["total"], 7)]
    assert [h["id"] for p in pages for h in p] == [h["id"] for h in everything["hits"]]


def test_house_text_is_one_hit_with_its_repeats(priced):
    r = find.passages(priced["conn"], '"every number in this letter are invented"', limit=50)
    assert r["total"] <= 6 and max(h["repeats"] for h in r["hits"]) > 20            # scans and joined lines make a few variants


def test_search_by_meaning_finds_other_words(priced):
    r = find.passages(priced["conn"], "losing streak cut losses delay", limit=10)
    assert r["meaning_available"] and any("meaning" in h["found_by"] for h in r["hits"])


@pytest.mark.parametrize("query", ['"', '""', "AND OR NOT", "a*b(c", "stop-loss", "$ZZTA", "50%", "-", '-"', "'; DROP TABLE passage;--", "é ü", "x" * 400])
def test_odd_queries_do_not_break_it(priced, query):
    for mode in ("all", "words", "exact"):
        assert find.passages(priced["conn"], query, mode=mode)["total"] >= 0
    find.records(priced["conn"], query)


# ───────────────────────────── Ask ─────────────────────────────

QUESTIONS = {
    "How does Dan identify a potential 100% winner?": ([], []),
    "What does he look for before entering a breakout?": ([], ["setup:breakout"]),
    "When does he prefer sitting in cash, and what makes him start trading again?": ([], ["cash:sitting-in-cash"]),
    "What is his approach to stop losses and how does he adjust them?": ([], ["method:stop-losses"]),
    "Show me all documented losing trades and what went wrong.": (["losers"], []),
    "What are his most important lessons about overtrading?": ([], ["psychology:overtrading"]),
    "How does he add to winning positions?": ([], []),
    "Which market environments produced his best documented trade results?": (["by_regime", "statistics"], []),
    "What did he say about position sizing?": ([], ["method:position-sizing"]),
    "Compare his trading philosophy in 2005 versus 2020.": ([], []),
    "Show failed breakout examples, their market context and what he said afterward.": (["failed_breakouts"], ["setup:breakout"]),
    "Find original passages where he warns traders about bad market environments.": ([], []),
    "What did he repeatedly recommend for improving chart-reading skills?": ([], []),
}


@pytest.mark.parametrize("question", QUESTIONS)
def test_questions_from_the_brief_find_evidence(priced, question):
    wants, terms = QUESTIONS[question]
    found = ask.gather(priced["conn"], question)
    assert set(wants) <= set(found["plan"]["wants"]), found["plan"]
    assert set(terms) <= set(found["plan"]["terms"]), found["plan"]
    if not wants:
        assert not found["plan"]["wants"], "no statistics were asked for"
        assert found["evidence"], "a question about what he said needs passages"
    for e in found["evidence"]:
        assert db.scalar(priced["conn"], "SELECT text FROM passage WHERE id=?", (e["passage_id"],)) == e["text"]


def test_a_comparison_reads_both_periods(priced):
    found = ask.gather(priced["conn"], "Compare his trading philosophy in 2001 versus 2007.")
    assert found["plan"]["compare"] and {e["date"][:4] for e in found["evidence"]} == {"2001", "2007"}
    assert [c["issues"] for c in found["coverage"]] == [db.scalar(priced["conn"], "SELECT COUNT(DISTINCT edition_group) FROM issue WHERE publication_date LIKE ?", (f"{y}%",)) for y in (2001, 2007)]


def test_all_losing_trades_means_all_of_them(priced):
    conn = priced["conn"]
    found = ask.gather(conn, "Show me all documented losing trades and what went wrong.")
    rows = found["calculated"][0]["data"]["rows"]
    assert {r["id"] for r in rows} == {r["id"] for r in conn.execute("SELECT id FROM episode WHERE outcome='loss'")} and len(rows) > 3
    assert any(r["why"] for r in rows)
    one = ask.gather(conn, "How many losing trades are documented in 2005?")["calculated"][0]["data"]["rows"]
    assert all((r["first_seen"] or "").startswith("2005") for r in one)


def test_a_follow_up_keeps_the_subject(priced):
    first = ask.plan(priced["conn"], "What did he say about position sizing in 2005?")
    second = ask.plan(priced["conn"], "And in 2007?", first)
    assert second.follow_up and second.terms == first.terms and second.periods == [("2007-01-01", "2007-12-31")]
    fresh = ask.plan(priced["conn"], "What are his most important lessons about overtrading?", first)
    assert not fresh.follow_up and fresh.terms != first.terms


def test_answers_keep_only_what_can_be_verified():
    found = {"plan": {"question": "What did he say about volume?"}, "calculated": [{"key": "S1", "text": "Win rate: 40.0% (n=5)"}],
             "evidence": [{"key": "E1", "passage_id": "p1", "date": "2005-03-13", "text": "I want volume to run at least 50% above normal on the day a stock leaves its base."},
                          {"key": "E2", "passage_id": "p2", "date": "2006-01-08", "text": "Volume matters less in a runaway market."}]}

    def run(*blocks, follow=()):
        return ask.check({"blocks": [{"kind": k, "text": t, "cites": c} for k, t, c in blocks], "follow_ups": list(follow)}, found)

    ok = run(("finding", "He wants volume at least 50% above normal.", ["E1"]), ("quote", "I want volume to run at least 50% above normal", ["E1"]), ("disagreement", "In 2006 he gave volume less weight.", ["E2"]),
             ("pattern", "The documented win rate is 40.0% over 5 trades.", ["S1"]), ("gap", "The archive does not say how he measures normal volume.", []))
    assert [b["kind"] for b in ok["blocks"]] == ["finding", "quote", "disagreement", "pattern", "gap"] and ok["removed"] == {}
    assert ok["blocks"][1]["start"] == 0 and ok["blocks"][1]["cites"] == ["E1"]
    assert run(("finding", "He wants heavy volume.", ["E9"]))["removed"] == {"no valid source": 1}
    assert run(("finding", "He wants heavy volume.", []))["removed"] == {"no valid source": 1}
    assert run(("finding", "He wants volume 75% above normal.", ["E1"]))["removed"] == {"number not in its source": 1}
    assert run(("quote", "Volume is everything in this business.", ["E1"]))["removed"] == {"quotation not on the page": 1}
    assert run(("finding", "He said “volume is all that counts” in 2005.", ["E1"]))["removed"] == {"quotation not on the page": 1}
    assert run(("finding", "The win rate is 60%.", ["S1"]))["removed"] == {"number not in its source": 1}
    assert run(("nonsense", "Volume counts. [E1]", ["E1"]))["blocks"] == [{"kind": "inference", "text": "Volume counts.", "cites": ["E1"]}]
    assert ask.check({}, found)["blocks"] == []


# ───────────────────────────── knowledge graph ─────────────────────────────

_WHERE = {"issue": "issue", "company": "company", "term": "term", "episode": "episode", "principle": "principle", "chart": "chart_asset"}


def test_every_connection_has_two_ends_and_evidence(priced):
    conn = priced["conn"]
    edges = db.rows(conn, "SELECT * FROM edge")
    assert len(edges) > 300
    ids = {t: {r["id"] for r in conn.execute(f"SELECT id FROM {table}")} for t, table in _WHERE.items()} | {"record": {r["id"] for r in conn.execute("SELECT id FROM record WHERE status='active'")}}
    for e in edges:
        assert e["src_id"] in ids[e["src_type"] if e["src_type"] in _WHERE else "record"], e
        assert e["dst_id"] in ids[e["dst_type"] if e["dst_type"] in _WHERE else "record"], e
        assert e["rel"] in graph.RELATIONS
        if e["basis"] == "documented" and e["rel"] in ("reports", "about", "names", "states", "describes", "shows_setup"):
            assert e["citation_id"], e


def test_a_setup_leads_to_its_trades_and_sources(priced):
    conn = priced["conn"]
    term = db.scalar(conn, "SELECT dst_id FROM edge WHERE rel='shows_setup' GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT 1")
    n = graph.neighbourhood(conn, "term", term, limit=40)
    assert n["totals"]["episode"] >= 2 and len(n["nodes"]) <= 60
    keys = {x["key"] for x in n["nodes"]}
    assert all(link["from"] in keys and link["to"] in keys for link in n["links"])
    only = graph.neighbourhood(conn, "term", term, types={"episode"})
    assert {x["type"] for x in only["nodes"]} == {"term", "episode"}
    assert graph.neighbourhood(conn, "term", "setup:not-there") is None


# ───────────────────────────── study material ─────────────────────────────

_DATE = re.compile(r"\b(?:19|20)\d\d-\d\d-\d\d\b")


def test_exercises_never_show_the_future(priced):
    conn = priced["conn"]
    seen = {"scenario": 0, "chart": 0}
    for item in db.rows(conn, "SELECT * FROM learning_item WHERE status='active' AND kind IN ('scenario','chart')"):
        dates = _DATE.findall(item["prompt"])
        assert all(d <= item["cutoff_date"] for d in dates), item["prompt"]
        prompt, answer = json.loads(item["prompt"]), json.loads(item["answer"])
        assert "outcome" not in prompt and "did" not in prompt and "outcome" in answer
        if item["kind"] == "chart":
            assert answer["symbol"] not in item["prompt"]                   # the chart is anonymous until it is revealed
        seen[item["kind"]] += 1
    assert seen["scenario"] > 10 and seen["chart"] > 5


def test_cards_hide_the_answer_and_quizzes_contain_it(priced):
    conn = priced["conn"]
    kinds = {}
    for item in db.rows(conn, "SELECT * FROM learning_item WHERE status='active' AND kind IN ('flashcard','quiz')"):
        prompt, answer = json.loads(item["prompt"]), json.loads(item["answer"])
        if item["kind"] == "quiz":
            assert answer["correct"] in prompt["options"] and len(set(prompt["options"])) == len(prompt["options"]) >= 3 and answer["explanation"]
        elif prompt["style"] == "blank":
            assert answer["answer"].lower() not in prompt["text"].lower() and prompt["text"].replace("_____", answer["answer"]).lower() == answer["quote"].lower()
        if answer.get("citation_id"):
            assert db.scalar(conn, "SELECT 1 FROM citation WHERE id=?", (answer["citation_id"],)) == 1
        kinds[item["topic"]] = kinds.get(item["topic"], 0) + 1
    assert len(kinds) >= 10
    assert {"Warning signs", "When a rule applies", "Learning from mistakes", "When the market turns", "Recognising setups", "Risk and R"} <= set(kinds)
    quotes = [json.loads(r["prompt"]).get("quote") for r in conn.execute("SELECT prompt FROM learning_item WHERE status='active' AND kind='quiz' AND topic='Telling trades from ideas'")]
    assert len(quotes) == len(set(quotes))


# ───────────────────────────── coverage and reconciliation ─────────────────────────────

def test_coverage_adds_up(priced):
    conn, settings = priced["conn"], priced["settings"]
    c = coverage.summary(conn, settings)
    assert c["files"]["total"] == sum(c["files"]["by_status"].values())
    r = c["reading"]
    assert r["passages"] == r["cited"] + r["routine"] + r["unclassified"] + r["unread"]
    values = [x["value"] for x in c["trade_funnel"]]
    assert values == sorted(values, reverse=True)
    assert sum(y["total"] for y in c["calendar"]["years"]) == c["issues"]["distinct_issues"] - c["issues"]["undated"]
    assert c["synthetic"] is True


def test_the_performance_page_reconciles_with_the_trade_list(priced):
    conn = priced["conn"]
    full = performance.report(conn, {})
    assert full["counts"]["episodes"] == db.scalar(conn, "SELECT COUNT(*) FROM episode")
    years = {row["key"] for row in full["groups"]["year"]["rows"]} - {"none"}
    parts = [performance.report(conn, {"start": f"{y}-01-01", "end": f"{y}-12-31"}) for y in sorted(years)]
    undated = sum(r["trades"] for r in full["groups"]["year"]["rows"] if r["key"] == "none")
    assert sum(p["counts"]["episodes"] for p in parts) + undated == full["counts"]["episodes"]
    assert sum(p["counts"]["wins"] for p in parts) + next((r["wins"] for r in full["groups"]["year"]["rows"] if r["key"] == "none"), 0) == full["counts"]["wins"]
    for s in full["stats"].values():
        if s["key"].startswith(("win_rate", "expectancy", "median", "average")):
            assert s["total"] in (full["counts"]["episodes"], full["counts"]["closed"], full["counts"]["outcome_known"]), s["key"]


def test_a_question_the_archive_cannot_answer_gets_no_passages(world):
    conn = world["conn"]
    for q, word in (("What did he say about growing bananas on Mars?", "bananas"), ("What did he think of cryptocurrencies?", "cryptocurrencies"), ("How did he react to the election?", "election")):
        found = ask.gather(conn, q)
        assert found["evidence"] == [] and found["calculated"] == [] and word in found["unheard"], q
    assert find.passages(conn, "growing bananas on Mars")["total"] == 0


def test_nothing_is_sent_to_an_ai_when_there_is_nothing_to_write_from(world):
    answer = ask.compose(world["settings"], {"plan": {"question": "x"}, "evidence": [], "calculated": [], "coverage": [], "unheard": ["x"]}, "x")
    assert [b["kind"] for b in answer["blocks"]] == ["gap"]


def test_a_question_about_his_whole_approach_uses_his_core_rules_from_both_periods(world):
    found = ask.gather(world["conn"], "Compare his trading philosophy in 2002 versus 2005.")
    assert {e["period"] for e in found["evidence"]} == {0, 1}
    texts = [e["text"] for e in found["evidence"]]
    assert all(texts.count(t) <= 2 for t in texts)


def test_wrong_answers_are_clearly_different_from_the_right_one():
    from zantr.learn.generate import _unlike
    others = ["The breakout failed and fell back into its base.", "The trend line broke on heavy volume.", "The trend line broke on volume.", "Nothing happened for weeks."]
    picked = _unlike(["The breakout failed and the stock fell back into its base."], others, "seed")
    assert "Nothing happened for weeks." in picked and len(picked) == 2 and not any("breakout" in x for x in picked)


@pytest.mark.parametrize("question, wanted, unwanted", [
    ("When does he prefer sitting in cash, and what makes him start trading again?", "ten fresh bases", "No position yet"),       # he never writes "start trading again"
    ("What did he say about position sizing?", "25% of the account", "No position yet"),                                          # shares only the word "position"
    ("How does he add to winning positions?", "already showing a profit", "No position yet"),
    ("What did he repeatedly recommend for improving chart-reading skills?", "study them every evening", "No position yet")])
def test_a_paraphrased_question_reaches_what_he_wrote(priced, question, wanted, unwanted):
    said = " ".join(e["text"] for e in ask.gather(priced["conn"], question)["evidence"])
    assert wanted in said and unwanted not in said


def test_different_statements_come_before_repetitions(priced):
    """A sentence printed in thirty issues must not crowd out the other things he said about a topic."""
    found = ask.gather(priced["conn"], "What does he look for before entering a breakout?")
    texts = [e["text"] for e in found["evidence"]]
    terms = [*found["plan"]["terms"], *found["plan"]["asked"]]
    linked = {r["text"] for r in priced["conn"].execute(f"""SELECT DISTINCT p.text FROM passage p JOIN citation c ON c.passage_id=p.id JOIN record r ON r.id=c.record_id JOIN record_term t ON t.record_id=r.id
        WHERE r.status='active' AND r.type='note' AND p.kind='paragraph' AND t.term_id IN ({','.join('?' * len(terms))})""", terms)}
    assert len(linked) >= 3 and linked <= set(texts)                       # every different thing he wrote about it is there
    assert max(texts.count(t) for t in linked) <= 3


@pytest.mark.parametrize(("question", "period"), [
    ("When did he go to cash in the spring of 2000?", ("2000-03-01", "2000-06-30")), ("What did he say in March 2001?", ("2001-03-01", "2001-03-31")), ("How did he trade in late 2007?", ("2007-09-01", "2007-12-31")),
    ("What did he do in the first half of 2008?", ("2008-01-01", "2008-06-30")), ("What did he do in 2008?", ("2008-01-01", "2008-12-31")), ("What happened between 2001 and 2003?", ("2001-01-01", "2003-12-31"))])
def test_a_part_of_a_year_is_understood(tmp_path, question, period):
    from zantr import db
    from zantr.search import ask
    conn = db.connect(tmp_path / "x.db")
    db.initialise(conn)
    assert ask.plan(conn, question).periods == [period]


@pytest.mark.parametrize(("question", "want"), [
    ("What was his biggest documented winning trade in 2000, and why did he sell?", "winners"), ("What was his largest gain?", "winners"), ("What was his worst loss?", "losers"), ("Which trades lost money?", "losers"),
    ("How does he trade a cup and handle?", None), ("What is the best volume for a breakout?", None)])
def test_ranked_trades_are_looked_up(tmp_path, question, want):
    from zantr import db
    from zantr.search import ask
    conn = db.connect(tmp_path / "x.db")
    db.initialise(conn)
    wants = ask.plan(conn, question).wants
    assert (want in wants) if want else not {"winners", "losers"} & set(wants)
