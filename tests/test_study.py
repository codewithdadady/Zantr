"""The written study and the decisions made after comparing two readings. The letters, stocks and prices here are invented."""

import json

import pytest
from fastapi.testclient import TestClient

from tests.helpers import Archive, event, open_db, report, workspace
from zantr import db, study, taxonomy
from zantr.ai import second_look
from zantr.api.server import create_app
from zantr.util import loads

ONE = "I bought Widgets (ZZTA) at $40 today. Stops are at $38. The market looks strong."
TWO = "i5 Gadgets (ZZTB) jumped. I sold Widgets (ZZTA) at $46 and went to 80% cash. Never love a stock, he said."


@pytest.fixture
def letters(tmp_path):
    settings = workspace(tmp_path / "data", tmp_path / "letters")
    settings.archive_dir.mkdir(parents=True)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    arch = Archive.__new__(Archive)
    arch.conn, arch.n, arch.settings = open_db(settings), 0, settings
    taxonomy.seed(arch.conn)
    q = "I bought Widgets (ZZTA) at $40 today."
    arch.read("2005-03-11", ONE, report("ZZTA", q, [event("entry", q, "$40", date="today")], account="himself"))
    q = "I sold Widgets (ZZTA) at $46 and went to 80% cash."
    arch.read("2005-04-04", TWO, report("ZZTA", q, [event("exit", q, "$46")], state="closed", account="himself"))
    arch.rebuild()
    return arch


def block(text, *cites, kind="finding"):
    return {"kind": kind, "text": text, "cites": list(cites)}


def put(arch, where, body):
    path = arch.settings.data_dir / "study" / where
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body if isinstance(body, str) else json.dumps(body))


def case(**change):
    good = {"title": "Widgets on a strong day", "kind": "winner", "trade": "ZZTA@2005-03-11", "decision": "2005-03-11", "question": "Do you buy?", "before": [block("The market looks strong to him.", "2005-03-11:3")],
            "then": [block("He buys at $40 and sets a stop at $38.", "2005-03-11:1-2")], "after": [block("He sells at $46.", "2005-04-04:2"), block("That is $6 a share (my count).", "2005-03-11:1", "2005-04-04:2")], "lesson": [block("Never love a stock", "2005-04-04:3", kind="quote")]}
    return {**good, **change}


def loaded(arch, name="01", kind="case"):
    made = study.load(arch.conn, arch.settings.data_dir)
    row = db.one(arch.conn, "SELECT body FROM synthesis WHERE subject_type=? AND subject_id=?", (kind, name))
    return made, loads(row["body"]) if row else None


def test_a_case_that_holds_is_kept_whole_and_knows_its_trade(letters):
    put(letters, "cases/01.json", case())
    made, body = loaded(letters)
    assert (made["cases"], made["left_out"]) == (1, 0)
    assert body["episode"] == db.scalar(letters.conn, "SELECT id FROM episode WHERE symbol='ZZTA'")
    assert set(body["sources"]) == {"2005-03-11:3", "2005-03-11:1-2", "2005-03-11:1", "2005-04-04:2", "2005-04-04:3"}


@pytest.mark.parametrize(("change", "why"), [
    ({"then": [block("He buys at $41.", "2005-03-11:1")]}, "the figure 41 is not in the cited sentences"),
    ({"then": [block("He buys.", "2005-03-11:9")]}, "there is no sentence 2005-03-11:9"),
    ({"lesson": [block("Always love a stock", "2005-04-04:3", kind="quote")]}, "not word for word"),
    ({"before": [block("He goes to cash.", "2005-04-04:2")]}, "outside the time it may speak of"),
    ({"after": [block("He bought at $40.", "2005-03-10:1")]}, "nothing that was written after the decision"),
    ({"trade": "ZZTA@2009-01-01"}, "there is no trade ZZTA@2009-01-01")])
def test_a_statement_without_its_proof_is_left_out_and_reported(letters, change, why):
    put(letters, "cases/01.json", case(**change))
    made, body = loaded(letters)
    part = next(iter(change))
    assert made["left_out"] == 1 and why in made["problems"]["case 01"][0]
    assert part == "trade" and "episode" not in body or part != "trade" and not body[part]


def test_the_digit_in_a_name_is_no_figure_but_one_in_the_text_is(letters):
    put(letters, "cases/01.json", case(then=[block("i5 Gadgets jumps.", "2005-04-04:1"), block("Gadgets jumps by 5 points.", "2005-03-11:1")]))
    made, body = loaded(letters)
    assert [b["text"] for b in body["then"]] == ["i5 Gadgets jumps."] and made["left_out"] == 1


def test_a_broken_file_does_not_stop_the_others(letters):
    put(letters, "cases/01.json", "{not json")
    put(letters, "cases/02.json", case())
    put(letters, "cases/03.json", case(kind="lucky"))
    made, body = loaded(letters, "02")
    assert made["cases"] == 1 and body and set(made["problems"]) == {"case 01", "case 03"}


def test_the_study_gives_each_piece_of_text_its_own_sources(letters):
    put(letters, "study.md", "## In short\n\n- He buys strength [2005-03-11:3].\n- He sells into it [2005-04-04:2].\n\n## What he did\n\nHe buys at $40 [2005-03-11:1], and sells at $46 [2005-04-04:2]. This part has no source.\n\n- A point at $99 [2005-03-11:1].\n- Another point [2005-03-11:2].\n\n" + "".join(f"## {p}\n\nWords.\n\n" for p in study.PARTS[1:]))
    made, body = loaded(letters, "study", "study")
    assert [(a["part"], a["pieces"][0]["text"]) for a in body["short"]] == [("What he did", "He buys strength."), ("Why he did it", "He sells into it.")]
    first, *points = body["sections"][0]["paragraphs"]
    assert [(p["text"], p["cites"]) for p in first["pieces"]] == [("He buys at $40,", ["2005-03-11:1"]), (" and sells at $46.", ["2005-04-04:2"]), (" This part has no source.", [])]
    assert len(points) == 1 and points[0]["list"] and made["left_out"] == 1                                   # the point with $99 is gone, the other stays


def test_the_pages_of_the_study(letters):
    year = {"year": "2005", "headline": "One good trade", "phases": [{"from": "2005-01-01", "to": "2005-03-31", "market": "bullish", "stand": "normal", "text": "A strong market.", "cites": ["2005-03-11:3"]}, {"from": "2005-04-01", "to": "2005-12-31", "market": "mixed", "stand": "mostly_cash", "text": "He goes to 80% cash.", "cites": ["2005-04-04:2"]}],
            "blocks": [block("He buys strength.", "2005-03-11:1") for _ in range(4)], "leaders": [{"name": "Widgets", "stocks": ["ZZTA"], "text": "The only one.", "cites": ["2005-03-11:1"]}], "by": "A test"}
    put(letters, "years/2005.json", year)
    put(letters, "cases/01.json", case())
    put(letters, "study.md", "## In short\n\n- He buys strength [2005-03-11:3].\n\n" + "".join(f"## {p}\n\nHe buys [2005-03-11:1].\n\n" for p in study.PARTS))
    assert study.load(letters.conn, letters.settings.data_dir)["left_out"] == 0
    with TestClient(create_app(letters.settings), base_url="http://localhost:8421") as site:
        all_, one, list_, portrait, home = (site.get(f"/api{p}").json() for p in ("/study", "/study/cases/01", "/study/cases", "/study/years/2005", "/overview"))
        assert site.get("/api/study/cases/99").status_code == site.get("/api/study/years/1999").status_code == 404
    assert [s["heading"] for s in all_["study"]["sections"]] == study.PARTS and all_["years"][0]["headline"] == "One good trade"
    assert (one["number"], one["of"], one["before_id"], one["sources"]["2005-03-11:1"]["quote"]) == (1, 1, None, "I bought Widgets (ZZTA) at $40 today.")
    assert list_["items"] == [{"id": "01", "title": "Widgets on a strong day", "kind": "winner", "decision": "2005-03-11", "episode": one["episode"]}]
    assert (portrait["letters"], [t["symbol"] for t in portrait["trades"]], list(portrait["stocks"])) == (2, ["ZZTA"], ["ZZTA"])
    assert home["short"]["answers"][0]["part"] == "What he did" and home["portraits"][0]["year"] == "2005"


# ───────────────────────────── decisions after comparing two readings ─────────────────────────────

def decided(tmp_path, *items):
    (tmp_path / "second-look.json").write_text(json.dumps({"compared": {"letters": 2}, "items": list(items)}))
    return second_look.items(tmp_path, "2005-03-11")


def stored(**kw):
    return {"id": "L1", "trades": [{"s": [1], "sym": "ZZTA", "kind": "executed", "by": "himself", "events": [{"t": "entry", "s": 1}], **kw}], "market": [{"s": [3], "say": "Strong.", "stand": "normal"}], "notes": []}


def test_a_missing_trade_is_added_and_the_stored_answer_stays_as_it_was(tmp_path):
    raw = stored()
    out = second_look.apply(raw, decided(tmp_path, {"ref": "2005-03-11:2", "sym": "ZZTB", "by": "chat room", "side": "short", "events": [["entry", "$12", "today", "", 2]], "say": "The chat room sold it short.", "why": "Missing."}))
    assert [(t["sym"], t["by"]) for t in out["trades"]] == [("ZZTA", "himself"), ("ZZTB", "chat room")]
    assert out["trades"][1]["events"] == [{"t": "entry", "price": "$12", "date": "today", "qty": "", "s": 2}] and len(raw["trades"]) == 1


def test_a_decision_can_replace_take_back_or_only_rename(tmp_path):
    new = second_look.apply(stored(), decided(tmp_path, {"ref": "2005-03-11:1", "sym": "ZZTA", "instead": True, "by": "model portfolio", "events": [["exit", "$46"]], "say": "It was sold.", "why": "A sale."}))
    assert [(t["by"], t["events"][0]["t"]) for t in new["trades"]] == [("model portfolio", "exit")]
    idea = second_look.apply(stored(sym="ZZTA, ZZTC"), decided(tmp_path, {"ref": "2005-03-11:1", "sym": "ZZTA", "kind": "recommendation", "why": "Only a pick."}))
    assert sorted((t["sym"], t["kind"]) for t in idea["trades"]) == [("ZZTA", "recommendation"), ("ZZTC", "executed")]
    assert second_look.apply(stored(), decided(tmp_path, {"ref": "2005-03-11:1", "sym": "ZZTA", "kind": "none", "why": "No trade."}))["trades"] == []


def test_a_decision_about_his_cash(tmp_path):
    more = second_look.apply(stored(), decided(tmp_path, {"ref": "2005-03-11:4", "market": {"say": "80% cash.", "stand": "mostly_cash", "exposure": "80% cash"}, "why": "Missing."}))
    assert [m["stand"] for m in more["market"]] == ["normal", "mostly_cash"]
    right = second_look.apply(stored(), decided(tmp_path, {"ref": "2005-03-11:3", "instead": True, "market": {"stand": "mostly_cash"}, "why": "Misread."}))
    assert [(m["say"], m["stand"]) for m in right["market"]] == [("Strong.", "mostly_cash")]


def test_the_decisions_are_told_in_words_and_a_wrong_reference_is_refused(tmp_path):
    found = decided(tmp_path, {"ref": "2005-03-11:1", "sym": "ZZTA", "kind": "recommendation", "why": "A pick."}, {"ref": "2005-03-11:2-3,5", "market": {"say": "All cash."}, "why": "x"})
    assert [second_look.in_words(i) for i in found] == ["An idea for the readers, not a trade.", "All cash."] and found[1]["s"] == [2, 3, 5]
    assert second_look.summary(tmp_path) == {"letters": 2} and second_look.summary(tmp_path / "elsewhere") is None and second_look.items(tmp_path / "elsewhere") == []
    with pytest.raises(ValueError, match="no reference to a sentence"):
        decided(tmp_path / ".", {"ref": "March 11", "sym": "ZZTA", "kind": "none", "why": "x", "say": "longer, so that the file has changed"})
