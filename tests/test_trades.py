"""Trade integrity: what counts as a trade, what belongs together, what stays unknown."""

import pytest

from tests.helpers import event, report
from zantr import db
from zantr.util import now


def buy(sym="ZZTA", price="45", date="March 10, 2005", extra="", **kw):
    q = f"I bought {sym} at {price} on {date}."
    return q + extra, report(sym, q, [event("entry", q, price, date=date)], **kw)


def test_updates_of_one_position_are_one_trade(arch):
    arch.read("2005-03-13", *buy())
    q = "ZZTA is acting well and I moved my stop to 47."
    arch.read("2005-03-20", q, report("ZZTA", q, [event("stop_move", q, "47")]))
    q = "I sold my ZZTA at 54 on April 1, 2005."
    arch.read("2005-04-03", q, report("ZZTA", q, [event("exit", q, "54", date="April 1, 2005")], state="closed"))
    eps = arch.rebuild()
    assert len(eps) == 1
    assert (eps[0]["state"], eps[0]["outcome"], eps[0]["entry_date"], eps[0]["exit_date"]) == ("closed", "win", "2005-03-10", "2005-04-01")
    assert arch.metric(eps[0], "return_pct")["value"] == pytest.approx(20.0)
    types = [e["type"] for e in db.rows(arch.conn, "SELECT type FROM episode_event ORDER BY seq")]
    assert types == ["entry", "stop_move", "exit"]


def test_separate_positions_in_one_stock_stay_separate(arch):
    arch.read("2005-03-13", *buy())
    q = "I sold ZZTA at 40 on March 18, 2005."
    arch.read("2005-03-20", q, report("ZZTA", q, [event("exit", q, "40", date="March 18, 2005")], state="closed"))
    arch.read("2005-09-11", *buy(price="60", date="September 7, 2005"))
    eps = arch.rebuild()
    assert [(e["entry_date"], e["state"], e["outcome"]) for e in eps] == [("2005-03-10", "closed", "loss"), ("2005-09-07", "open_at_last_evidence", "unknown")]


def test_repeating_the_same_entry_is_not_a_second_trade(arch):
    arch.read("2005-03-13", *buy())
    arch.read("2005-03-16", *buy())
    q = "As you know I bought ZZTA at 45 earlier this month."
    arch.read("2005-03-20", q, report("ZZTA", q, [event("entry", q, "45")]))
    eps = arch.rebuild()
    assert len(eps) == 1
    sources = db.scalar(arch.conn, "SELECT COUNT(*) FROM episode_event_source")
    assert db.scalar(arch.conn, "SELECT COUNT(*) FROM episode_event") == 1 and sources == 3


@pytest.mark.parametrize("kind", ["watchlist", "hypothetical", "planned", "recommendation", "ambiguous"])
def test_ideas_never_become_trades(arch, kind):
    q = "ZZTB breaks out over 30 on volume."
    arch.read("2005-03-13", q, report("ZZTB", q, [event("planned_entry", q, "30", kind="pivot")], classification=kind, state="unknown"))
    assert arch.rebuild() == []
    assert db.scalar(arch.conn, "SELECT COUNT(*) FROM trade_report") == 1


def test_a_buy_point_marked_executed_is_corrected(arch):
    q = "ZZTA has a buy point at 45."
    arch.read("2005-03-13", q, report("ZZTA", q, [event("planned_entry", q, "45", executed="yes", kind="fill")]))
    e = db.one(arch.conn, "SELECT executed, price_kind FROM trade_event")
    assert (e["executed"], e["price_kind"]) == ("no", "unknown")


def test_silence_is_not_an_exit(arch):
    arch.read("2005-03-13", *buy())
    arch.read("2006-01-08", "Nothing to say about that stock.")
    ep, = arch.rebuild()
    assert (ep["state"], ep["outcome"], ep["exit_date"]) == ("open_at_last_evidence", "unknown", None)
    assert arch.metric(ep, "return_pct")["value"] is None
    assert "still open" in arch.metric(ep, "return_pct")["reason"]


def test_a_touched_stop_is_not_an_exit(arch):
    q0, r = buy(extra=" My stop is 42.")
    r["events"].append(event("initial_stop", "My stop is 42.", "42"))
    arch.read("2005-03-13", q0, r)
    q = "ZZTA traded down to 42 today, right at my stop."
    arch.read("2005-03-15", q, report("ZZTA", q, [event("stop_hit", q, "42", executed="unknown", kind="stop")]))
    ep, = arch.rebuild()
    assert ep["state"] == "open_at_last_evidence"


def test_doubtful_link_waits_for_a_person_and_the_decision_sticks(arch):
    arch.read("2005-03-13", *buy())
    q = "Still holding ZZTA and it looks great."
    arch.read("2005-12-04", q, report("ZZTA", q, [event("hold", q)]))     # nine months later: kept apart, but no question, as no result depends on it
    assert len(arch.rebuild()) == 2
    assert db.scalar(arch.conn, "SELECT COUNT(*) FROM review_item WHERE kind='link' AND status='open'") == 0
    arch.conn.execute("DELETE FROM record WHERE published_on='2005-12-04'")
    q = "I sold my ZZTA at 60 today."
    arch.read("2005-12-05", q, report("ZZTA", q, [event("exit", q, "60")]))
    assert len(arch.rebuild()) == 2
    item = db.one(arch.conn, "SELECT * FROM review_item WHERE kind='link' AND status='open'")
    assert "same position" in item["message"]
    a, b = [r["report_id"] for r in db.rows(arch.conn, "SELECT report_id FROM episode_report ORDER BY rowid")]
    arch.conn.execute("INSERT INTO link_decision VALUES (?,?,'same','checked',?)", (*sorted((a, b)), now()))
    assert len(arch.rebuild()) == 1
    assert len(arch.rebuild()) == 1
    assert db.scalar(arch.conn, "SELECT COUNT(*) FROM review_item WHERE kind='link' AND status='open'") == 0


def test_a_person_can_split_a_link_the_rules_made(arch):
    arch.read("2005-03-13", *buy())
    q = "ZZTA is a hold here."
    arch.read("2005-03-27", q, report("ZZTA", q, [event("hold", q)]))
    assert len(arch.rebuild()) == 1
    a, b = [r["report_id"] for r in db.rows(arch.conn, "SELECT report_id FROM episode_report ORDER BY rowid")]
    arch.conn.execute("INSERT INTO link_decision VALUES (?,?,'different','other account',?)", (*sorted((a, b)), now()))
    assert len(arch.rebuild()) == 2


def test_episode_ids_survive_an_earlier_issue_arriving_later(arch):
    q = "I sold ZZTA at 54 on April 1, 2005."
    arch.read("2005-04-03", q, report("ZZTA", q, [event("exit", q, "54", date="April 1, 2005")], state="closed"))
    before = arch.rebuild()[0]["id"]
    arch.read("2005-03-13", *buy())
    ep, = arch.rebuild()
    assert ep["id"] == before and ep["outcome"] == "win"


def test_close_and_reentry_in_one_report_are_two_trades(arch):
    text = "I sold ZZTA at 50 on March 8, 2005. I bought it back at 52 on March 10, 2005."
    a, b = "I sold ZZTA at 50 on March 8, 2005.", "I bought it back at 52 on March 10, 2005."
    arch.read("2005-03-13", text, report("ZZTA", a, [event("exit", a, "50", date="March 8, 2005"), event("reentry", b, "52", date="March 10, 2005")]))
    eps = arch.rebuild()
    assert sorted((e["state"], e["entry_date"]) for e in eps) == [("closed", None), ("open_at_last_evidence", "2005-03-10")]


def test_long_and_short_are_different_positions(arch):
    arch.read("2005-03-13", *buy())
    q = "I shorted ZZTA at 44 on March 18, 2005."
    arch.read("2005-03-20", q, report("ZZTA", q, [event("entry", q, "44", date="March 18, 2005")], direction="short"))
    assert sorted(e["direction"] for e in arch.rebuild()) == ["long", "short"]


def test_conflicting_prices_are_shown_not_chosen(arch):
    arch.read("2005-03-13", *buy())
    arch.read("2005-03-16", *buy(price="46"))
    q = "I sold ZZTA at 54 on April 1, 2005."
    arch.read("2005-04-03", q, report("ZZTA", q, [event("exit", q, "54", date="April 1, 2005")], state="closed", outcome="win"))
    ep, = arch.rebuild()
    assert db.scalar(arch.conn, "SELECT conflict FROM episode_event WHERE type='entry'") == 1
    m = arch.metric(ep, "return_pct")
    assert m["value"] is None and "disagree" in m["reason"]
    assert (ep["outcome"], ep["outcome_basis"]) == ("win", "reported")
    assert db.scalar(arch.conn, "SELECT COUNT(*) FROM review_item WHERE kind='conflict'") == 1


def test_invented_quotes_and_figures_are_held_back(arch):
    issue = arch.issue("2005-03-13", "I bought ZZTA at 45 on Friday.")
    good, fake = "I bought ZZTA at 45 on Friday.", "I bought ZZTC at 99 yesterday."
    w = arch.write(issue, reports=[report("ZZTA", good, [event("entry", good, "45 1/2", date="Friday")]), report("ZZTC", fake, [event("entry", fake, "99")])])
    assert w.counts["figures_dropped"] == 2          # 45 1/2 is not what he printed, and nothing supports 99
    states = {r["symbol_text"]: r["status"] for r in db.rows(arch.conn, "SELECT t.symbol_text, r.status FROM trade_report t JOIN record r ON r.id=t.record_id")}
    assert states == {"ZZTA": "active", "ZZTC": "held"}
    ep, = arch.rebuild()
    assert ep["symbol"] == "ZZTA" and ep["entry_date"] == "2005-03-11"
    assert db.scalar(arch.conn, "SELECT price_low FROM episode_event") is None


def test_reading_an_issue_twice_adds_nothing(arch):
    text, r = buy()
    issue = arch.issue("2005-03-13", text)
    count = lambda: {t: db.scalar(arch.conn, f"SELECT COUNT(*) FROM {t}") for t in ("record", "citation", "trade_report", "trade_event", "company")}  # noqa: E731
    arch.write(issue, reports=[r])
    first = count()
    arch.write(issue, reports=[r])
    assert count() == first


def test_a_symbol_used_by_two_companies_is_kept_apart(arch):
    q = "I bought Fictional Widgets (ZZTA) at 45 on March 10, 2005."
    arch.read("2005-03-13", q, report("ZZTA", q, [event("entry", q, "45", date="March 10, 2005")], company="Fictional Widgets"))
    q = "I bought Imaginary Seafoods (ZZTA) at 12 on May 6, 2015."
    arch.read("2015-05-10", q, report("ZZTA", q, [event("entry", q, "12", date="May 6, 2015")], company="Imaginary Seafoods"))
    assert len({e["company_id"] for e in arch.rebuild()}) == 2
    assert db.scalar(arch.conn, "SELECT COUNT(*) FROM review_item WHERE kind='identity'") == 1


def test_a_sale_belongs_to_the_only_open_position(arch):
    arch.read("2005-03-13", *buy())
    q = "I sold my ZZTA at 54 on July 1, 2005."
    arch.read("2005-07-03", q, report("ZZTA", q, [event("exit", q, "54", date="July 1, 2005")], state="closed"))     # 112 days of silence
    ep, = arch.rebuild()
    assert ep["outcome"] == "win" and "only open position" in db.scalar(arch.conn, "SELECT reason FROM episode_report WHERE reason LIKE '%only open%'")


def test_a_sale_after_a_long_silence_waits_for_a_person(arch):
    arch.read("2005-03-13", *buy())
    q = "I sold my ZZTA at 54 on December 1, 2005."
    arch.read("2005-12-04", q, report("ZZTA", q, [event("exit", q, "54", date="December 1, 2005")], state="closed"))
    assert len(arch.rebuild()) == 2
    assert db.scalar(arch.conn, "SELECT COUNT(*) FROM review_item WHERE kind='link' AND status='open'") == 1


def test_a_purchase_on_a_breakout_is_labelled_as_one_and_marked_as_our_word(arch):
    """"It cleared its flat base" is a breakout he did not call one. Buying before it happens is not a breakout."""
    said = {"ZZTA": "it cleared its flat base on heavy volume", "ZZTB": "it broke out of its handle", "ZZTC": "it moved through its old high", "ZZTD": "ahead of the breakout from its base",
            "ZZTE": "it pulled back to its 50-day average", "ZZTF": "it looked cheap"}
    for symbol, why in said.items():
        q = f"I bought {symbol} at 40 on March 10, 2005 as {why}."
        arch.read("2005-03-13", q, report(symbol, q, [event("entry", q, "40", date="March 10, 2005", why=why)]))
    arch.rebuild()
    got = {r["symbol"]: r["basis"] for r in arch.conn.execute("SELECT e.symbol, t.basis FROM episode e JOIN episode_term t ON t.episode_id=e.id WHERE t.term_id='setup:breakout'")}
    assert got == {"ZZTA": "classified", "ZZTB": "classified", "ZZTC": "classified"}


def test_remarks_go_to_the_position_he_wrote_about_last(arch):
    """He left one position without ever writing how it ended. Remarks without any detail belong to the newer one, not to a new trade each time."""
    q = "I bought ZZTA at 40 today."
    arch.read("2005-03-01", q, {**report("ZZTA", q, [event("entry", q, "40")]), "account": "himself"})
    q = "We added ZZTA to the model portfolio at 46 today."
    arch.read("2005-03-14", q, {**report("ZZTA", q, [event("entry", q, "46")]), "account": "model portfolio"})
    for day in ("2005-03-15", "2005-03-17", "2005-03-22"):
        q = f"Model stock ZZTA looks fine, {day}."
        arch.read(day, q, {**report("ZZTA", q, [event("hold", q)]), "account": "model portfolio"})
    q = "I sold ZZTA at 52 today."
    arch.read("2005-03-24", q, {**report("ZZTA", q, [event("exit", q, "52")]), "account": "himself"})
    eps = {e["first_seen_on"]: e for e in arch.rebuild()}
    assert len(eps) == 2 and db.scalar(arch.conn, "SELECT COUNT(*) FROM episode_report WHERE episode_id=?", (eps["2005-03-14"]["id"],)) >= 4


def test_a_stop_without_a_price_was_sold_near_the_stop_he_had_set(arch):
    """As in March 2000: bought at 74, stop raised to 95, and the next day only "we were checked out"."""
    q = "ZZTA goes into the model portfolio at 74 today."
    arch.read("2005-02-08", q, report("ZZTA", q, [event("entry", q, "74")]))
    q = "I will set the stop on ZZTA at 95."
    arch.read("2005-03-14", q, report("ZZTA", q, [event("stop_move", q, "95", kind="stop")]))
    q = "Today we were checked out of ZZTA."
    arch.read("2005-03-15", q, report("ZZTA", q, [event("exit", q)]))
    ep, = arch.rebuild()
    sold = db.one(arch.conn, "SELECT * FROM episode_event WHERE type='exit'")
    assert (sold["price_low"], sold["price_approx"], sold["implied"]) == (95, 1, "the stop he had set") and ep["outcome"] == "win"


def test_a_stop_that_does_not_fit_the_purchase_is_left_open(arch):
    """Bought at 271, stop at 120 two weeks later: there was a split in between, and no price is made up."""
    q = "We added ZZTA to the model portfolio today at 271."
    arch.read("2005-03-01", q, report("ZZTA", q, [event("entry", q, "271")]))
    q = "I will set the stop on ZZTA at 120."
    arch.read("2005-03-14", q, report("ZZTA", q, [event("stop_move", q, "120", kind="stop")]))
    q = "Today we were checked out of ZZTA."
    arch.read("2005-03-15", q, report("ZZTA", q, [event("stop_hit", q)]))
    ep, = arch.rebuild()
    assert ep["outcome"] == "unknown" and db.scalar(arch.conn, "SELECT price_low FROM episode_event WHERE type='stop_hit'") is None


def test_added_today_means_near_the_price_he_had_named(arch):
    q = "I will add ZZTA when it hits 71.25."
    arch.read("2005-01-08", q, {**report("ZZTA", q, [event("planned_entry", q, "71.25", executed="no", kind="trigger")]), "classification": "planned"})
    q = "ZZTA was added to the model today."
    arch.read("2005-01-09", q, report("ZZTA", q, [event("entry", q)]))
    q = "I sold ZZTA at 80 today."
    arch.read("2005-01-20", q, report("ZZTA", q, [event("exit", q, "80")]))
    ep, = arch.rebuild()
    bought = db.one(arch.conn, "SELECT * FROM episode_event WHERE type='entry'")
    assert bought["price_low"] == 71.25 and "said he would buy" in bought["implied"] and ep["outcome"] == "win"


def test_prices_that_cannot_belong_together_are_asked_about_not_counted(arch):
    q = "We added ZZTA to the model portfolio at 219. The stop is 209."
    arch.read("2005-06-08", q, report("ZZTA", q, [event("entry", q, "219"), event("initial_stop", q, "209", kind="stop")]))
    q = "I sold ZZTA at 101 today."
    arch.read("2005-07-06", q, report("ZZTA", q, [event("exit", q, "101")]))
    ep, = arch.rebuild()
    assert ep["outcome"] == "unknown" and "split" in db.scalar(arch.conn, "SELECT message FROM review_item WHERE status='open' AND kind='conflict'")
