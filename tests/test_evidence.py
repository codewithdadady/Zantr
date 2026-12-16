"""Evidence fidelity: a quote is the page's own characters, and no number is ever changed to fit."""

import pytest

from zantr import db
from zantr.evidence import figures_present, locate

PAGE = "I bought ZZTA at 45 1/8 on Tuesday and placed my first stop at 42.50, just under the low of that day."


def find(quote, text=PAGE):
    return locate(quote, [{"id": "p", "text": text}], "p")


def test_exact_and_typographic_differences():
    assert find("placed my first stop at 42.50").matched == "exact"
    curly = "He said \u201cdon\u2019t  chase\u201d today."
    hit = find('said "don\'t chase" today', curly)
    assert hit.matched == "normalised" and hit.text == "said \u201cdon\u2019t  chase\u201d today"


def test_a_changed_number_is_never_accepted():
    assert find("I bought ZZTA at 46 1/8 on Tuesday and placed my first stop at 42.50") is None
    assert find("I bought ZZTA at 45 1/8 on Tuesday and placed my first stop at 42.05") is None


def test_scanning_errors_in_letters_are_tolerated_but_the_page_wording_is_stored():
    scan = "1 bought ZZT1 at 45.10 on September 27 as it cleared its cup and handle on heavy volurne."
    hit = find("I bought ZZTI at 45.10 on September 27 as it cleared its cup and handle on heavy volume.", scan.replace("1 bought", "| bought"))
    assert hit.matched == "close" and "ZZT1" in hit.text and "volurne" in hit.text


@pytest.mark.parametrize("quote", ["", "  ", "ab", "I sold everything", "I bought it because the trend was strong and earnings were great."])
def test_what_is_not_there_is_not_found(quote):
    assert find(quote) is None


@pytest.mark.parametrize(("claimed", "source", "ok"), [
    ("45", "at 45 today", True), ("45", "at 45.50 today", False), ("1,200", "above 1200", True), ("20%", "up 20 percent", True), ("10M", "10 million", True), ("3/8", "45 3/8", True),
    ("8%", "18%", False), ("ZZT1", "ZZTI", True), ("2nd", "the 2nd try", True), ("2nd", "the 3rd try", False)])
def test_figures(claimed, source, ok):
    assert figures_present(claimed, source) is ok


def test_a_better_reading_of_a_scan_keeps_its_records(arch):
    """The scan said "lf", the new reading says "If". The quotation moves with the page and nobody is asked."""
    said = "lf a stock falls back into its base within 3 days, the breakout has failed and I leave."
    blank = dict.fromkeys(("speaker_name", "context", "qualifiers", "exceptions", "situation", "alternatives", "rationale", "action", "invalidation", "consequence", "exposure_text", "importance_reason"), "")
    note = {**blank, "headline": "Failed breakout", "domain": "methodology", "kind": "failure_sign", "statement": "A return into the base is a failed breakout.", "speaker": "dan", "tense": "general", "topics": [], "lesson_categories": [], "symbols": [],
            "inputs": [], "signals": [], "personal_experience": False, "admits_mistake": False, "importance": "core", "confidence": "high", "evidence": [{"passage": "P1", "quote": said}]}
    issue = arch.issue("2005-03-13", said, name="scan.pdf")
    arch.write(issue, "notes", notes=[note])
    before = db.one(arch.conn, "SELECT r.id, c.quote FROM record r JOIN citation c ON c.record_id=r.id WHERE r.status='active'")
    assert before and before["quote"] == said
    arch.issue("2005-03-13", said.replace("lf", "If", 1), name="scan.pdf")
    after = db.one(arch.conn, "SELECT r.id, r.status, c.quote, p.text FROM record r JOIN citation c ON c.record_id=r.id JOIN passage p ON p.id=c.passage_id WHERE r.id=?", (before["id"],))
    assert after and after["status"] == "active" and after["quote"] == after["text"] == said.replace("lf", "If", 1)
    assert db.scalar(arch.conn, "SELECT COUNT(*) FROM review_item WHERE kind='quote' AND status='open'") == 0
    # A number that changed is another statement, however alike the words are.
    arch.issue("2005-03-13", said.replace("lf", "If", 1).replace("3 days", "8 days"), name="scan.pdf")
    assert db.scalar(arch.conn, "SELECT status FROM record WHERE id=?", (before["id"],)) == "held"
    assert db.scalar(arch.conn, "SELECT COUNT(*) FROM review_item WHERE kind='quote' AND status='open'") == 1
