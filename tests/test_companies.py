"""Who is who. Every company, symbol and price here is invented."""

import pytest

from zantr import db
from zantr.market import prices
from zantr.pipeline import companies, corrections
from zantr.util import loads

from .helpers import event, report


def bought(arch, published, symbol, company, price, on, *, name=None):
    q = f"I bought {company or symbol}{f' ({symbol})' if company and symbol else ''} at {price} on {on}."
    return arch.read(published, q, report(symbol, q, [event("entry", q, str(price), date=on)], company=company), **({"name": name} if name else {}))


def sold(arch, published, symbol, company, price, on):
    q = f"I sold my {company or symbol}{f' ({symbol})' if company and symbol else ''} at {price} on {on}."
    return arch.read(published, q, report(symbol, q, [event("exit", q, str(price), date=on)], company=company, state="closed"))


def questions(arch, status="open"):
    return db.rows(arch.conn, "SELECT * FROM review_item WHERE kind='identity' AND status=? ORDER BY message", (status,))


def answer(arch, question, same_as):
    d = loads(question["detail"])
    companies.decide(arch.conn, d["symbol"], d["name"], d["issue"], same_as)
    return arch.rebuild()


def owners(arch):
    return {(r["symbol"], r["name"]) for r in arch.conn.execute("SELECT symbol, name FROM company")}


@pytest.mark.parametrize("a, b, same", [
    ("Dreamt Widgets, Inc.", "Dreamt Widgets", True), ("Dreamt.com", "Dreamt", True), ("Research In Fiction", "RIF", True), ("Fictional Widgets", "Fictionai Widgets", True),
    ("Dreamt Technologies", "Dreamt Systems", True), ("Fictional Widgets", "Imaginary Seafoods", False), ("Fictional Airlines", "Fictional Express", False), ("Dreamt Dairy", "Painted Dairy", False), ("JDR Unifiction", "JDRU", True), ("Travel Fiction", "TravelFiction", True), ("F.P. Morgue", "FP Morgue", True), ("Intl Fiction Machines", "IFM", True)])
def test_which_names_mean_the_same(a, b, same):
    assert companies.same_name(a, b) is same and companies.same_name(b, a) is same


def test_spellings_of_one_name_are_one_company(arch):
    bought(arch, "2005-03-13", "ZZTA", "Research In Fiction", 45, "March 10, 2005")
    sold(arch, "2005-04-10", "ZZTA", "RIF", 54, "April 7, 2005")
    ep, = arch.rebuild()
    assert ep["outcome"] == "win" and len(owners(arch)) == 1 and not questions(arch)


def test_the_order_of_reading_does_not_matter(arch, tmp_path):
    """The same letters, read in the opposite order, give the same companies with the same ids."""
    from .helpers import Archive
    letters = [("2005-03-13", "ZZTA", "Fictional Widgets", 45, "March 10, 2005"), ("2015-05-10", "ZZTA", "Imaginary Seafoods", 12, "May 6, 2015"), ("2005-05-15", "ZZTA", "", 47, "May 12, 2005"), ("2016-02-14", "ZZTA", "", 15, "February 11, 2016")]
    (tmp_path / "other").mkdir()
    other = Archive(tmp_path / "other")
    for a, order in ((arch, letters), (other, letters[::-1])):
        for x in order:
            bought(a, *x, name=f"{x[0]}.txt")
        a.rebuild()
    read = lambda a: sorted(tuple(r) for r in a.conn.execute("SELECT r.published_on, c.id, c.name FROM trade_report t JOIN record r ON r.id=t.record_id JOIN company c ON c.id=t.company_id"))  # noqa: E731
    assert read(arch) == read(other)
    assert [r[0] for r in arch.conn.execute("SELECT c.name FROM trade_report t JOIN record r ON r.id=t.record_id JOIN company c ON c.id=t.company_id ORDER BY r.published_on")] == [
        "Fictional Widgets", "Fictional Widgets", "Imaginary Seafoods", "Imaginary Seafoods"]                # a bare symbol goes to whoever used it then
    q, = questions(arch)
    assert "Are they one company" in q["message"]


def test_a_person_can_say_two_names_are_one_company_and_take_it_back(arch):
    bought(arch, "2005-03-13", "ZZTA", "Fictional Widgets", 45, "March 10, 2005")
    sold(arch, "2005-04-10", "ZZTA", "Painted Gadgets", 54, "April 7, 2005")                                  # renamed in between
    assert [e["outcome"] for e in arch.rebuild()] == ["unknown", "unknown"]
    q, = questions(arch)
    d = loads(q["detail"])
    ep, = answer(arch, q, d["choices"][0]["id"])
    assert ep["outcome"] == "win" and not questions(arch)
    assert db.one(arch.conn, "SELECT name, identity FROM company")["identity"] == "confirmed"
    assert {r["alias"] for r in arch.conn.execute("SELECT alias FROM company_alias")} == {"ZZTA", "Fictional Widgets", "Painted Gadgets"}
    companies.forget(arch.conn, d["symbol"], d["name"], d["issue"])
    assert len(arch.rebuild()) == 2 and len(questions(arch)) == 1
    answer(arch, q, None)                                                                                     # two companies: not asked again
    assert len(owners(arch)) == 2 and not questions(arch)


def test_a_bare_symbol_is_only_asked_about_when_the_time_does_not_settle_it(arch):
    for year in (2005, 2006):
        bought(arch, f"{year}-03-13", "ZZTA", "Fictional Widgets", 45, f"March 10, {year}")
        bought(arch, f"{year}-06-12", "ZZTA", "Imaginary Seafoods", 12, f"June 9, {year}")
    bare = bought(arch, "2005-12-11", "ZZTA", "", 30, "December 8, 2005")
    arch.rebuild()
    owner = lambda: db.scalar(arch.conn, "SELECT c.name FROM trade_report t JOIN record r ON r.id=t.record_id JOIN company c ON c.id=t.company_id WHERE r.issue_id=?", (bare,))  # noqa: E731
    assert owner() is None and len(owners(arch)) == 3                                                         # nobody's, until it is known whose
    q, = questions(arch)
    answer(arch, q, None)                                                                                     # really two companies
    q, = questions(arch)
    d = loads(q["detail"])
    assert d["issue"] == bare and {c["name"] for c in d["choices"]} == {"Fictional Widgets", "Imaginary Seafoods"}
    answer(arch, q, next(c["id"] for c in d["choices"] if c["name"] == "Imaginary Seafoods"))
    assert not questions(arch)
    assert owner() == "Imaginary Seafoods" and len(owners(arch)) == 2


def test_a_bare_symbol_follows_when_two_names_turn_out_to_be_one_company(arch):
    for year in (2005, 2006):
        bought(arch, f"{year}-03-13", "ZZTA", "Fictional Widgets", 45, f"March 10, {year}")
        bought(arch, f"{year}-06-12", "ZZTA", "Painted Gadgets", 12, f"June 9, {year}")
    bought(arch, "2005-12-11", "ZZTA", "", 30, "December 8, 2005")
    arch.rebuild()
    q, = questions(arch)
    answer(arch, q, loads(q["detail"])["choices"][0]["id"])
    assert len(owners(arch)) == 1 and not questions(arch)


def test_a_name_without_a_symbol(arch):
    bought(arch, "2005-03-13", "ZZTA", "Fictional Widgets", 45, "March 10, 2005")
    sold(arch, "2005-04-10", "", "Fictional Widgets Inc", 54, "April 7, 2005")                                # fits one company
    ep, = arch.rebuild()
    assert ep["symbol"] == "ZZTA" and ep["outcome"] == "win"
    bought(arch, "2005-03-20", "ZZTB", "Fictional Wagons", 20, "March 17, 2005")
    bought(arch, "2005-05-08", "", "Fictional", 60, "May 5, 2005")                                            # fits two
    arch.rebuild()
    q, = questions(arch)
    assert "fits Fictional Widgets (ZZTA) and Fictional Wagons (ZZTB)" in q["message"]
    assert ("", "Fictional") in owners(arch)                                                                  # kept apart until someone says
    d = loads(q["detail"])
    answer(arch, q, next(c["id"] for c in d["choices"] if c["symbol"] == "ZZTB"))
    assert owners(arch) == {("ZZTA", "Fictional Widgets"), ("ZZTB", "Fictional Wagons")} and not questions(arch)


def test_a_new_symbol_for_the_same_company(arch):
    bought(arch, "2005-03-13", "ZZTA", "Fictional Widgets", 45, "March 10, 2005")
    sold(arch, "2005-06-12", "ZZTB", "Fictional Widgets", 54, "June 9, 2005")
    assert len(arch.rebuild()) == 2
    q, = questions(arch)
    assert "printed as ZZTA and as ZZTB" in q["message"]
    prices.add_action(arch.conn, "ZZTA", "2005-05-02", "rename", "invented for this test", new_symbol="zztb")   # a recorded rename settles it
    ep, = arch.rebuild()
    assert ep["outcome"] == "win" and not questions(arch)
    assert {r["alias"] for r in arch.conn.execute("SELECT alias FROM company_alias WHERE kind='symbol'")} == {"ZZTA", "ZZTB"}


def test_a_corrected_symbol_moves_the_trade_to_the_right_stock(arch):
    bought(arch, "2005-03-13", "ZZTA", "", 45, "March 10, 2005")
    sold(arch, "2005-04-10", "ZZT4", "", 54, "April 7, 2005")                                                 # misread on a scan
    assert len(arch.rebuild()) == 2
    wrong = db.scalar(arch.conn, "SELECT record_id FROM trade_report WHERE symbol_text='ZZT4'")
    corrections.make(arch.conn, "record", wrong, "symbol_text", "ZZTA", "the scan shows an A")
    ep, = arch.rebuild()
    assert ep["outcome"] == "win" and owners(arch) == {("ZZTA", None)}


def test_a_split_belongs_to_the_company_that_used_the_symbol_then(arch):
    bought(arch, "2005-03-13", "ZZTA", "Fictional Widgets", 45, "March 10, 2005")
    bought(arch, "2015-05-10", "ZZTA", "Imaginary Seafoods", 12, "May 6, 2015")
    prices.add_action(arch.conn, "ZZTA", "2015-06-01", "split", "invented for this test", ratio=2)
    arch.rebuild()
    assert db.scalar(arch.conn, "SELECT c.name FROM corporate_action a JOIN company c ON c.id=a.company_id") == "Imaginary Seafoods"


def test_a_corrected_name_moves_a_bare_symbol_to_its_company(arch):
    bought(arch, "2005-03-13", "ZZTA", "Fictional Widgets", 45, "March 10, 2005")
    bought(arch, "2009-06-14", "ZZTA", "Imaginary Seafoods", 12, "June 11, 2009")
    late = bought(arch, "2005-09-11", "ZZTA", "", 30, "September 8, 2005")
    arch.rebuild()
    owner = lambda: db.scalar(arch.conn, "SELECT c.name FROM trade_report t JOIN record r ON r.id=t.record_id JOIN company c ON c.id=t.company_id WHERE r.issue_id=?", (late,))  # noqa: E731
    assert owner() == "Fictional Widgets"
    corrections.make(arch.conn, "record", db.scalar(arch.conn, "SELECT id FROM record WHERE issue_id=? AND type='trade_report'", (late,)), "company_text", "Imaginary Seafoods", "the chart next to it shows the name")
    arch.rebuild()
    assert owner() == "Imaginary Seafoods"
