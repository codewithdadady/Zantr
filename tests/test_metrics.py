"""Metric correctness. Expected values are worked out by hand in the comments, not by the code under test."""

import csv

import pytest

from tests.helpers import event, market, report
from zantr.analytics import performance
from zantr.market import prices

D1, D2 = "March 10, 2005", "March 24, 2005"


def trade(arch, sym, entry, exit_=None, *, stop=None, target=None, direction="long", d1=D1, d2=D2, published="2005-03-27", size="", exit_size="", **kw):
    """One issue that tells a whole trade."""
    parts, events = [], []

    def say(text, *args, **k):
        parts.append(text)
        events.append(event(args[0], text, *args[1:], **k))

    say(f"I got into {sym} at {entry} on {d1}{f' with {size}' if size else ''}.", "entry", str(entry), date=d1, size=size)
    if stop is not None:
        say(f"My first stop on {sym} was {stop}.", "initial_stop", str(stop))
    if target is not None:
        say(f"My target for {sym} was {target}.", "target", str(target))
    for text, args, k in kw.pop("more", []):
        say(text, *args, **k)
    if exit_ is not None:
        say(f"I closed {sym} at {exit_} on {d2}{f', all {exit_size}' if exit_size else ''}.", "exit", str(exit_), date=d2, size=exit_size)
    arch.read(published, " ".join(parts), report(sym, parts[0], events, direction=direction, state="closed" if exit_ is not None else "open", **kw))


def test_a_target_named_before_the_sale_is_a_plan(arch):
    bought, stop, target, sold = "I bought ZZTA today at 40.", "My first stop on ZZTA is 38.", "My target for ZZTA is 48.", "I sold ZZTA today at 50."
    arch.read("2005-03-10", f"{bought} {stop} {target}", report("ZZTA", bought, [event("entry", bought, "40", date="today"), event("initial_stop", stop, "38"), event("target", target, "48")], state="open"))
    arch.read("2005-03-24", sold, report("ZZTA", sold, [event("exit", sold, "50", date="today")], state="closed"))
    ep, = arch.rebuild()
    assert arch.metric(ep, "planned_rr")["value"] == pytest.approx(4.0)         # (48-40)/(40-38)


def test_simple_long_winner(arch):
    trade(arch, "ZZTA", 40, 50, stop=38, target=48)
    ep, = arch.rebuild()
    m = lambda n: arch.metric(ep, n)["value"]                     # noqa: E731
    assert m("return_pct") == pytest.approx(25.0)                 # (50-40)/40
    assert m("initial_risk_pct") == pytest.approx(5.0)            # 2/40
    assert m("r_multiple") == pytest.approx(5.0)                  # 10/2
    assert m("planned_rr") is None                                # told after the sale, so it was no plan
    assert m("holding_days") == 14
    assert m("holding_sessions") == 10                            # 11 March to 24 March 2005, ten weekdays, no holiday
    assert (ep["outcome"], ep["outcome_basis"], ep["quality"]) == ("win", "calculated", "full")


def test_simple_short(arch):
    trade(arch, "ZZTA", 40, 30, stop=44, direction="short")
    trade(arch, "ZZTB", 40, 42, stop=44, direction="short")
    a, b = sorted(arch.rebuild(), key=lambda e: e["symbol"])
    assert arch.metric(a, "return_pct")["value"] == pytest.approx(25.0)      # (40-30)/40
    assert arch.metric(a, "r_multiple")["value"] == pytest.approx(2.5)       # 10/4
    assert arch.metric(b, "return_pct")["value"] == pytest.approx(-5.0)
    assert arch.metric(b, "r_multiple")["value"] == pytest.approx(-0.5)


def test_a_trailing_stop_does_not_change_r(arch):
    trade(arch, "ZZTA", 40, 50, stop=38, more=[("Then I raised the ZZTA stop to 46.", ("stop_move", "46"), {})])
    ep, = arch.rebuild()
    assert arch.metric(ep, "r_multiple")["value"] == pytest.approx(5.0)


def test_missing_and_impossible_stops_give_no_r(arch):
    trade(arch, "ZZTA", 40, 50)
    trade(arch, "ZZTB", 40, 50, stop=43)
    trade(arch, "ZZTC", 40, 50, stop=40)
    a, b, c = sorted(arch.rebuild(), key=lambda e: e["symbol"])
    assert arch.metric(a, "r_multiple")["value"] is None and "no initial stop" in arch.metric(a, "r_multiple")["reason"]
    assert "wrong side" in arch.metric(b, "r_multiple")["reason"]
    assert arch.metric(c, "r_multiple")["value"] is None
    assert arch.metric(a, "return_pct")["value"] == pytest.approx(25.0)      # the return does not need a stop


def test_breakeven(arch):
    trade(arch, "ZZTA", 40, 40, stop=38)
    ep, = arch.rebuild()
    assert ep["outcome"] == "breakeven" and arch.metric(ep, "r_multiple")["value"] == 0


def test_stated_percentage_stop(arch):
    trade(arch, "ZZTA", 40, 50, stop="8%")
    ep, = arch.rebuild()
    assert arch.metric(ep, "initial_risk_pct")["value"] == 8
    assert arch.metric(ep, "r_multiple")["value"] == pytest.approx(25 / 8)


def test_a_range_stays_a_range(arch):
    trade(arch, "ZZTA", "40 to 41", 50, stop=38)
    ep, = arch.rebuild()
    m = arch.metric(ep, "return_pct")
    assert m["value"] is None
    assert m["low"] == pytest.approx((50 - 41) / 41 * 100) and m["high"] == pytest.approx(25.0)
    assert (ep["outcome"], ep["outcome_basis"]) == ("win", "calculated_range")       # a win wherever in the range he bought
    trade(arch, "ZZTB", "40 to 41", "40.50")
    b = next(e for e in arch.rebuild() if e["symbol"] == "ZZTB")
    assert b["outcome"] == "unknown"                                                  # could be either


def test_scaled_position_with_share_counts(arch):
    # 100 at 40 and 100 at 44 cost 8,400. Sold 50 at 50 and 150 at 48 for 9,700. Profit 1,300 = 15.476 %.
    # First purchase risked 100 x 2 = 200, so 1,300 / 200 = 6.5R.
    trade(arch, "ZZTA", 40, 48, stop=38, size="100 shares", exit_size="150 shares", more=[
        ("I added to ZZTA at 44 on March 14, 2005 with 100 shares.", ("add", "44"), {"date": "March 14, 2005", "size": "100 shares"}),
        ("I trimmed ZZTA at 50 on March 18, 2005 by 50 shares.", ("partial_exit", "50"), {"date": "March 18, 2005", "size": "50 shares"})])
    ep, = arch.rebuild()
    assert arch.metric(ep, "pnl_gross_usd")["value"] == pytest.approx(1300)
    assert arch.metric(ep, "return_pct")["value"] == pytest.approx(1300 / 8400 * 100)
    assert arch.metric(ep, "r_multiple")["value"] == pytest.approx(6.5)
    assert arch.metric(ep, "planned_loss_usd")["value"] == pytest.approx(200)
    assert arch.metric(ep, "pnl_net_usd")["value"] is None


def test_one_sale_without_a_number_sells_all_the_shares(arch):
    # 200 bought at 40 and all sold at 50: 2,000 dollars. Without a number of shares at the purchase there is nothing to multiply.
    trade(arch, "ZZTA", 40, 50, stop=38, size="200 shares")
    trade(arch, "ZZTB", 40, 50, stop=38)
    a, b = sorted(arch.rebuild(), key=lambda e: e["symbol"])
    assert arch.metric(a, "pnl_gross_usd")["value"] == pytest.approx(2000) and arch.metric(a, "planned_loss_usd")["value"] == pytest.approx(400)
    assert arch.metric(b, "pnl_gross_usd")["value"] is None


def test_a_gain_per_share_is_no_sum_of_money(arch):
    q = "We closed out ZZTA with $265 in gains."
    arch.read("2023-02-12", q, report("ZZTA", q, [event("exit", q)], state="closed", outcome="win", profit="$265 in gains"))
    q = "I closed out ZZTB with a total profit of $4,500."
    arch.read("2023-02-13", q, report("ZZTB", q, [event("exit", q)], state="closed", outcome="win", profit="$4,500"))
    a, b = sorted(arch.rebuild(), key=lambda e: e["symbol"])
    m = arch.metric(a, "pnl_gross_usd")
    assert m["value"] is None and "per share ($265 in gains)" in m["reason"] and a["outcome"] == b["outcome"] == "win"
    assert arch.metric(b, "pnl_gross_usd")["value"] == 4500


def test_half_sold_early(arch):
    # Half at +25 %, half at +50 %: 37.5 %. R: 37.5 / 5 = 7.5
    trade(arch, "ZZTA", 40, 60, stop=38, more=[("I sold half of ZZTA at 50 on March 18, 2005.", ("partial_exit", "50"), {"date": "March 18, 2005", "size": "half"})])
    ep, = arch.rebuild()
    assert arch.metric(ep, "return_pct")["value"] == pytest.approx(37.5)
    assert arch.metric(ep, "r_multiple")["value"] == pytest.approx(7.5)


def test_scaling_without_sizes_is_not_calculated(arch):
    trade(arch, "ZZTA", 40, 60, more=[("I added to ZZTA at 45 on March 14, 2005.", ("add", "45"), {"date": "March 14, 2005"})])
    trade(arch, "ZZTB", 40, 60, more=[("I trimmed ZZTB at 50 on March 14, 2005.", ("partial_exit", "50"), {"date": "March 14, 2005"})])
    a, b = sorted(arch.rebuild(), key=lambda e: e["symbol"])
    assert "sizes are not documented" in arch.metric(a, "return_pct")["reason"]
    assert "how much each time" in arch.metric(b, "return_pct")["reason"]
    assert a["outcome"] == b["outcome"] == "unknown"


def test_partial_exit_leaves_the_outcome_open(arch):
    trade(arch, "ZZTA", 40, more=[("I sold half of ZZTA at 50 on March 18, 2005.", ("partial_exit", "50"), {"date": "March 18, 2005", "size": "half"})])
    ep, = arch.rebuild()
    assert (ep["state"], ep["outcome"]) == ("partially_exited", "unknown")


def test_reported_return_is_kept_as_reported(arch):
    q = "I closed out ZZTA for a 60% gain."
    arch.read("2005-03-27", q, report("ZZTA", q, [], state="closed", outcome="win", ret="a 60% gain"))
    ep, = arch.rebuild()
    m = arch.metric(ep, "return_pct")
    assert (m["value"], m["inputs"]) == (60, "disclosed") and (ep["outcome"], ep["outcome_basis"]) == ("win", "reported")
    assert arch.metric(ep, "pnl_gross_usd")["value"] is None


def test_prices_and_words_that_disagree_are_not_settled_by_code(arch):
    trade(arch, "ZZTA", 40, 50, outcome="loss")
    ep, = arch.rebuild()
    assert (ep["outcome"], ep["outcome_basis"]) == ("unknown", "conflict")


def test_approximate_prices_are_left_out_unless_asked(arch):
    trade(arch, "ZZTA", "around 40", 50, stop=38)
    trade(arch, "ZZTB", 40, 44, stop=38)
    arch.rebuild()
    assert arch.stats()["average_win_pct"]["value"] == pytest.approx(10) and arch.stats()["average_win_pct"]["n"] == 1
    assert arch.stats(approximate="1")["average_win_pct"]["value"] == pytest.approx(17.5)
    assert arch.stats()["win_rate"]["n"] == 2                                        # the win itself is not in doubt


def test_split_between_entry_and_exit(arch):
    trade(arch, "ZZTA", 80, 50, stop=76)
    ep, = arch.rebuild()
    assert arch.metric(ep, "return_pct")["value"] is None and "split" in arch.metric(ep, "return_pct")["reason"]      # -37.5 % with a stop 5 % away: asked about
    prices.add_action(arch.conn, "ZZTA", "2005-03-17", "split", "test", ratio=2)
    ep, = arch.rebuild()
    assert arch.metric(ep, "return_pct")["value"] == pytest.approx(25.0)             # 50 after the split is 100 before it
    assert arch.metric(ep, "r_multiple")["value"] == pytest.approx(5.0)
    assert ep["outcome"] == "win"


def test_prices_per_share(arch):
    """Average purchase and sale prices, worked out by hand."""
    trade(arch, "ZZTA", 40, 48, stop=38, size="100 shares", exit_size="150 shares", more=[
        ("I added to ZZTA at 44 on March 14, 2005 with 100 shares.", ("add", "44"), {"date": "March 14, 2005", "size": "100 shares"}),
        ("I trimmed ZZTA at 50 on March 18, 2005 by 50 shares.", ("partial_exit", "50"), {"date": "March 18, 2005", "size": "50 shares"})])
    trade(arch, "ZZTB", 40, 60, stop=38, more=[("I sold half of ZZTB at 50 on March 18, 2005.", ("partial_exit", "50"), {"date": "March 18, 2005", "size": "half"})])
    trade(arch, "ZZTC", 40, 60, more=[("I added to ZZTC at 45 on March 14, 2005.", ("add", "45"), {"date": "March 14, 2005"})])
    trade(arch, "ZZTD", "40 to 41", more=[("I trimmed ZZTD at 50 on March 14, 2005.", ("partial_exit", "50"), {"date": "March 14, 2005"})])
    a, b, c, d = sorted(arch.rebuild(), key=lambda e: e["symbol"])
    value = lambda ep, name: arch.metric(ep, name)["value"]            # noqa: E731
    assert value(a, "avg_entry") == pytest.approx(42) and value(a, "avg_exit") == pytest.approx(48.5)          # 8,400 / 200 and 9,700 / 200
    assert value(a, "risk_per_share") == pytest.approx(2) and (value(a, "adds_known"), value(a, "partials_known")) == (1, 1)
    assert (value(b, "avg_entry"), value(b, "avg_exit")) == (40, 55) and arch.metric(b, "avg_entry")["inputs"] == "disclosed" and arch.metric(b, "avg_exit")["inputs"] == "derived"
    assert value(c, "avg_entry") is None and "sizes are not documented" in arch.metric(c, "avg_entry")["reason"] and value(c, "avg_exit") == 60
    assert (arch.metric(d, "avg_entry")["low"], arch.metric(d, "avg_entry")["high"]) == (40, 41) and "only part of the position" in arch.metric(d, "avg_exit")["reason"]
    # 50 after a 2-for-1 split is 100 on the shares he bought, and the number says that it was restated.
    trade(arch, "ZZTE", 80, 50, stop=76)
    prices.add_action(arch.conn, "ZZTE", "2005-03-17", "split", "test", ratio=2)
    e = next(x for x in arch.rebuild() if x["symbol"] == "ZZTE")
    assert value(e, "avg_exit") == pytest.approx(100) and arch.metric(e, "avg_exit")["inputs"] == "mixed" and arch.metric(e, "avg_entry")["inputs"] == "disclosed"


@pytest.fixture
def book(arch):
    """Six trades with known answers: +25 %/5R, +10 %/2R, -5 %/-1R, -10 % without a stop, 0 %, and one still open."""
    trade(arch, "ZZTA", 40, 50, stop=38, setups=["Flat base", "Breakout"], sector="Software", d1="March 1, 2005", d2="March 8, 2005")
    trade(arch, "ZZTB", 20, 22, stop=19, setups=["Breakout"], sector="Software", d1="March 2, 2005", d2="March 9, 2005")
    trade(arch, "ZZTC", 100, 95, stop=95, setups=["Cup and handle"], d1="March 3, 2005", d2="March 10, 2005")
    trade(arch, "ZZTD", 50, 45, d1="March 4, 2005", d2="March 11, 2005")
    trade(arch, "ZZTE", 30, 30, stop=29, d1="March 7, 2005", d2="March 14, 2005")
    trade(arch, "ZZTF", 10, d1="March 8, 2005")
    arch.rebuild()
    return arch


def test_aggregates(book):
    s = book.stats()
    v = lambda k: s[k]["value"]                                    # noqa: E731
    assert v("win_rate") == pytest.approx(40.0) and s["win_rate"]["n"] == 5          # 2 of 5, breakeven counted
    assert v("win_rate_without_breakeven") == pytest.approx(50.0)
    assert v("average_win_pct") == pytest.approx(17.5)             # (25+10)/2
    assert v("average_loss_pct") == pytest.approx(-7.5)            # (-5-10)/2
    assert v("payoff_pct") == pytest.approx(17.5 / 7.5)
    assert v("median_pct") == 0
    assert v("expectancy_pct") == pytest.approx(4.0)               # (25+10-5-10+0)/5
    assert v("profit_factor_pct") == pytest.approx(35 / 15)
    assert v("average_win_r") == pytest.approx(3.5) and v("average_loss_r") == pytest.approx(-1)
    assert v("expectancy_r") == pytest.approx(1.5) and s["expectancy_r"]["n"] == 4   # (5+2-1+0)/4; ZZTD has no stop
    assert v("profit_factor_r") == pytest.approx(7.0)
    assert v("expectancy_usd") is None and s["expectancy_usd"]["n"] == 0
    assert v("largest_win_pct") == pytest.approx(25) and v("largest_loss_pct") == pytest.approx(-10)
    assert v("average_holding") == 7
    r = s["expectancy_r"]
    assert r["total"] == 5 and r["excluded"][0]["reason"] == "no initial stop is documented"


def test_group_totals_reconcile(book):
    trades = performance.load(book.conn)
    for by in performance.GROUPS:
        g = performance.breakdown(trades, by)
        assert g["total"]["trades"] == 6
        seen = {i for row in g["rows"] for i in row["ids"]}
        assert len(seen) == 6, by
        if not g["overlapping"]:
            assert sum(r["trades"] for r in g["rows"]) == 6
            assert sum(r["wins"] for r in g["rows"]) == g["total"]["wins"] == 2
    setups = performance.breakdown(trades, "setup")
    assert setups["overlapping"] and "more than one label" in setups["note"]


def test_filters_change_every_figure_together(book):
    r = performance.report(book.conn, {"setup": "setup:breakout"})
    assert r["counts"]["episodes"] == 2 and r["stats"]["win_rate"]["value"] == 100
    assert r["stats"]["profit_factor_pct"]["value"] is None and "nothing to divide by" in r["stats"]["profit_factor_pct"]["note"]
    assert r["groups"]["year"]["total"]["trades"] == 2
    r = performance.report(book.conn, {"start": "2006-01-01"})
    assert r["counts"]["episodes"] == 0 and r["stats"]["win_rate"]["value"] is None and r["stats"]["expectancy_pct"]["value"] is None


def test_streaks_thresholds_and_concentration(book):
    trades = performance.load(book.conn)
    s = performance.streaks(trades)
    assert (s["wins"]["length"], s["losses"]["length"], s["n"]) == (2, 2, 5) and "Observed" in s["note"]
    realised, touched = performance.reached(trades)
    assert [(x["level"], x["count"]) for x in realised["levels"]] == [(2, 2), (3, 1), (5, 1), (10, 0)] and realised["n"] == 4
    assert touched["n"] == 0 and touched["levels"][0]["percent"] is None             # no price history: not zero percent
    c = performance.concentration(trades)
    assert c["tops"][0]["share_of_gains"] == pytest.approx(25 / 35 * 100) and c["tops"][0]["share_of_net"] == pytest.approx(25 / 20 * 100)


def test_market_context_never_looks_ahead(arch):
    q = "This is a bear market and I am mostly in cash."
    arch.write(arch.issue("2005-03-06", q), "market", market_notes=[market(q, regimes=["Bear market"])])
    q = "Looking back, March was the start of a new bull market."
    arch.write(arch.issue("2005-06-05", q), "market", market_notes=[market(q, regimes=["Bull market"], stance="bullish", tense="retrospective")])
    q = "We are in a bull market now."
    arch.write(arch.issue("2005-03-20", q), "market", market_notes=[market(q, regimes=["Bull market"], stance="bullish")])
    trade(arch, "ZZTA", 40, 50)                                    # bought on 10 March
    arch.rebuild()
    t, = performance.load(arch.conn)
    assert [x["id"] for x in t.terms["regime"]] == ["regime:bear-market"]


def _series(arch, tmp_path, rows, adjustment="split_adjusted"):
    f = tmp_path / "ZZTA.csv"
    with f.open("w", newline="") as fh:
        csv.writer(fh).writerows([("Date", "Open", "High", "Low", "Close", "Volume"), *rows])
    return prices.import_csv(arch.conn, f, "ZZTA", source="test data", adjustment=adjustment)


BARS = [("2005-03-10", 39, 41, 38.5, 40.5, 1000), ("2005-03-11", 40.5, 44, 40, 43, 1000), ("2005-03-14", 43, 52, 39, 51, 1000), ("2005-03-24", 50, 50.5, 49, 50, 1000), ("2005-03-28", 50, 61, 50, 60, 1000)]


def test_excursions_from_price_history(arch, tmp_path):
    trade(arch, "ZZTA", 40, 50, stop=38, target=51)
    arch.rebuild()
    _series(arch, tmp_path, BARS)
    ep, = arch.rebuild()
    assert arch.metric(ep, "mfe_pct")["value"] == pytest.approx(30.0)       # high 52 against 40
    assert arch.metric(ep, "mae_pct")["value"] == pytest.approx(-2.5)       # low 39 against 40; the entry day itself is left out
    assert arch.metric(ep, "mfe_r")["value"] == pytest.approx(6.0)
    assert arch.metric(ep, "after_exit_pct")["value"] == pytest.approx(20.0)
    assert arch.metric(ep, "mfe_pct")["inputs"] == "reconstructed"
    assert arch.metric(ep, "target_reached")["value"] == 1
    realised, touched = performance.reached(performance.load(arch.conn))
    assert realised["levels"][1]["count"] == 1 and touched["levels"][2]["count"] == 1


def test_prices_that_do_not_fit_are_refused(arch, tmp_path):
    trade(arch, "ZZTA", 80, 100, stop=76)
    arch.rebuild()
    _series(arch, tmp_path, BARS)                                           # trades near 40: half of what he paid
    ep, = arch.rebuild()
    m = arch.metric(ep, "mfe_pct")
    assert m["value"] is None and "do not match" in m["reason"] and "2-for-1" in m["reason"]
    prices.add_action(arch.conn, "ZZTA", "2005-03-27", "split", "test", ratio=2)        # the split explains it
    ep, = arch.rebuild()
    assert arch.metric(ep, "mfe_pct")["value"] == pytest.approx(30.0)       # 52 x 2 against 80


def test_bad_price_rows_are_reported_not_repaired(arch, tmp_path):
    out = _series(arch, tmp_path, [*BARS, ("2005-03-29", 50, 40, 30, 45, 1), ("2005-03-30", "", 1, 1, 1, 1), ("nonsense", 1, 1, 1, 1, 1)])
    assert out["bars"] == 5 and len(out["problems"]) == 3


def test_no_market_label_when_the_purchase_is_only_told_with_the_sale(arch):
    """The reading in that issue may be the aftermath of the trade, so it must not pass as the market he bought in."""
    q = "We are in a bull market now."
    arch.write(arch.issue("2005-03-20", q), "market", market_notes=[market(q, regimes=["Bull market"], stance="bullish")])
    late = "I sold ZZTA at 50."
    arch.read("2005-03-21", late, report("ZZTA", late, [event("exit", late, "50")], state="closed"))
    both = "I bought ZZTB at 20 and sold it at 25."
    arch.read("2005-03-21", both, report("ZZTB", both, [event("entry", both, "20"), event("exit", both, "25")], state="closed"))
    early = "I bought ZZTC at 30 this week."
    arch.read("2005-03-21", early, report("ZZTC", early, [event("entry", early, "30")]))
    arch.rebuild()
    terms = {t.row["symbol"]: [x["id"] for x in t.terms["regime"]] for t in performance.load(arch.conn)}
    assert terms == {"ZZTA": [], "ZZTB": [], "ZZTC": ["regime:bull-market"]}


def test_a_trade_without_a_day_of_purchase_still_belongs_to_a_year(arch):
    q = "I still hold my Widgets (ZZTA)."
    arch.read("2022-05-04", q, report("ZZTA", q, [event("hold", q)], account="himself"))
    arch.rebuild()
    years = {y: len(performance.load(arch.conn, performance.Filters(start=f"{y}-01-01", end=f"{y}-12-31"))) for y in (2021, 2022, 2023)}
    assert years == {2021: 0, 2022: 1, 2023: 0}
    assert performance.load(arch.conn, performance.Filters(start="2022-01-01", end="2022-12-31", date_basis="exit")) == []           # nothing is known of a sale
