"""The web server: every page's data loads, nothing leaks, and only the site itself may change anything."""

import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from zantr import db
from zantr.api.server import create_app
from zantr.pipeline import runner

WRITE = {"X-Zantr": "1"}


class InlineJobs:
    """Rebuilds in the test itself instead of in a second process."""

    def __init__(self, settings):
        self.settings, self.running, self.started = settings, None, []

    def start(self, kind):
        self.started.append(kind)

    def stop(self):
        return False

    def rebuild_soon(self):
        return self.soon("rebuild")

    def soon(self, kind):
        conn = db.connect(self.settings.db_path)
        if kind == "rebuild":
            run = runner.Run(conn, self.settings, kind)
            runner.rebuild(run)
            run.finish("done")
        else:
            runner.process(conn, self.settings, use_ai=False)
        conn.close()
        return "started"


@pytest.fixture(scope="module")
def site(priced):
    app = create_app(priced["settings"], jobs=InlineJobs(priced["settings"]))
    with TestClient(app, base_url="http://localhost:8421") as client:
        yield client


def get(site, path, **params):
    r = site.get(f"/api{path}", **({"params": params} if params else {}))
    assert r.status_code == 200, (path, params, r.status_code, r.text[:400])
    return r.json()


PAGES = ["/state", "/overview", "/study", "/study/cases", "/issues", "/trades", "/ideas", "/performance", "/compare", "/cases", "/charts", "/topics", "/topics?kind=psychology", "/topics?kind=sector,industry,theme", "/lessons", "/notes", "/notes?domain=psychology&personal=true",
         "/principles", "/principles?sort=support", "/decisions", "/market", "/cash", "/timeline", "/stocks", "/sectors", "/search?q=volume", "/search", "/suggest?q=ZZ", "/graph/start", "/learn", "/learn/next", "/learn/history", "/quality", "/files", "/review", "/runs", "/corrections",
         "/corrections/fields", "/estimate", "/ask/threads", "/metrics", "/evolution?a_start=2001&a_end=2003&b_start=2005&b_end=2007"]


@pytest.mark.parametrize("path", PAGES)
def test_every_page_loads_with_and_without_a_period(site, path):
    get(site, path)
    join = "&" if "?" in path else "?"
    get(site, f"{path}{join}start=2005&end=2005")
    get(site, f"{path}{join}start=1990&end=1991")                  # a stretch with nothing in it


def test_details_load_for_everything_listed(site, priced):
    conn = priced["conn"]
    for t in get(site, "/trades", limit=200)["items"]:
        d = get(site, f"/trades/{t['id']}")
        assert (d["events"] or d["classification"] == "retrospective") and all(e["cites"] for e in d["events"]) and len(d["reasons"]) == 19
        for moment in d["market"]["before"]:
            assert moment["date"] <= (d["entry_date"] or d["first_seen_on"])
    for i in get(site, "/issues", limit=200)["items"][::7]:
        d = get(site, f"/issues/{i['id']}")
        ids = {p["id"] for g in d["pages"] for p in g["passages"]}
        assert all(c["passage_id"] in ids for r in d["records"] for c in r["cites"])
    for kind in ("setup", "method", "psychology", "cash", "regime", "sector", "lesson", "market_topic"):
        for t in get(site, f"/topics?kind={kind}")["items"]:
            assert get(site, f"/topics/{t['id']}")["name"] == t["name"]
    for s in get(site, "/stocks")["items"]:
        assert get(site, f"/stocks/{s['id']}")["symbol"] == s["symbol"]
    for p in get(site, "/principles")["items"]:
        d = get(site, f"/principles/{p['id']}")
        assert d["issues"] >= 2 and d["members"] and d["wording"]
    for r in conn.execute("SELECT id FROM record LIMIT 40"):
        assert "raw" in get(site, f"/records/{r['id']}")


@pytest.mark.parametrize("path", ["/trades/nope", "/issues/nope", "/topics/nope", "/stocks/nope", "/principles/nope", "/passages/nope", "/records/nope", "/learn/items/nope", "/files/nope", "/charts/nope.png", "/pages/nope.webp", "/graph?type=term&id=nope", "/ask/threads/nope", "/nothing-here"])
def test_missing_things_say_so(site, path):
    r = site.get(f"/api{path}")
    assert r.status_code == 404 and isinstance(r.json()["detail"], str) and len(r.json()["detail"]) > 10


def test_bad_input_is_refused_in_words(site):
    for path in ("/trades?start=yesterday", "/search?mode=magic", "/graph?type=planet&id=1", "/trades?limit=100000", "/topics?kind=astrology"):
        r = site.get(f"/api{path}")
        assert r.status_code == 422 and r.json()["detail"]


def test_a_citation_leads_to_the_right_place(site, priced):
    """Evidence fidelity, end to end: fact, citation, issue, page, highlighted words."""
    n = 0
    for item in get(site, "/notes", limit=30)["items"]:
        c = item["cites"][0]
        issue = get(site, f"/issues/{c['issue_id']}")
        page = next(p for p in issue["pages"] if p["number"] == c["page"])
        text = next(p["text"] for p in page["passages"] if p["id"] == c["passage_id"])
        assert text[c["char_start"]:c["char_end"]] == c["quote"] and issue["date"] == c["date"]
        n += 1
    assert n >= 10


def test_pictures_come_from_the_originals(site, priced):
    pdf = next(i for i in get(site, "/issues", format="pdf", limit=50)["items"])
    r = site.get(f"/api/pages/{pdf['first_page']}.webp?w=320")
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp" and r.content[:4] == b"RIFF"
    chart = get(site, "/charts")["items"][0]
    r = site.get(f"/api/charts/{chart['id']}.png?w=480")
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    text = next(i for i in get(site, "/issues", format="text", limit=50)["items"])
    assert site.get(f"/api/pages/{text['first_page']}.webp").status_code == 404
    page = next(i for i in get(site, "/issues", format="html", limit=50)["items"])
    r = site.get(f"/api/files/{get(site, '/issues/' + page['id'])['file_id']}")
    assert r.headers["content-disposition"].startswith("attachment") and r.headers["content-type"] == "application/octet-stream"       # never run as a page


# ───────────────────────────── filters and totals ─────────────────────────────

def test_filters_agree_everywhere(site):
    everything = get(site, "/trades", limit=200)
    for facet, param in (("setup", "setup"), ("sector", "sector"), ("outcome", "outcome"), ("state", "state"), ("regime", "regime"), ("holding", "holding"), ("quality", "quality")):
        for option in everything["facets"][facet]:
            listed = get(site, "/trades", limit=200, **{param: option["id"]})
            stats = get(site, "/performance", **{param: option["id"]})
            assert listed["total"] == option["n"] == stats["counts"]["episodes"], (facet, option)
    year = get(site, "/trades", start="2005", end="2005", limit=200)
    assert year["total"] and all(t["entry_date"][:4] == "2005" for t in year["items"])
    assert get(site, "/trades", symbol="NONE")["items"] == []


def test_lists_page_without_gaps_or_repeats(site):
    for path in ("/trades", "/issues", "/ideas", "/stocks", "/notes", "/market", "/decisions", "/files"):
        whole = get(site, path, limit=200)
        key = lambda x: json.dumps(x, sort_keys=True)               # noqa: E731
        parts = []
        for offset in range(0, min(whole["total"], 200), 9):
            parts += get(site, path, limit=9, offset=offset)["items"]
        assert [key(x) for x in parts] == [key(x) for x in whole["items"]], path


def test_a_missing_value_is_never_a_zero(site):
    for t in get(site, "/trades", outcome="unknown", limit=200)["items"]:
        assert t["return"]["value"] is None and t["return"]["reason"]
    empty = get(site, "/performance", start="1990", end="1991")
    assert empty["counts"]["episodes"] == 0 and all(s["value"] is None for s in empty["stats"].values())
    c = get(site, "/cash")
    assert c["unknown"] == sum(x["low"] is None for x in c["exposures"]) and c["unknown"] > 0


# ───────────────────────────── learning ─────────────────────────────

def test_answers_stay_on_the_server_until_the_reply(site):
    for item in get(site, "/learn/next", kind="scenario,chart", limit=200, mode="all")["items"]:
        text = json.dumps(item)
        assert "outcome" not in text and "episode" not in text and "return_pct" not in text
        if item["kind"] == "chart":
            bars = get(site, f"/learn/items/{item['id']}/bars")
            assert bars["bars"] and max(b[0] for b in bars["bars"]) <= item["cutoff"]
            shown = site.post(f"/api/learn/items/{item['id']}/answer", json={"response": {"entry": 1}}, headers=WRITE).json()
            assert max(b[0] for b in shown["bars"]) > item["cutoff"] and shown["answer"]["symbol"] and shown["state"] is None
    for item in get(site, "/learn/next", kind="flashcard", limit=50)["items"]:
        assert "quote" not in json.dumps(item["prompt"]) and "explanation" not in json.dumps(item)


def test_quizzes_are_marked_and_come_back(site):
    item = get(site, "/learn/next", kind="quiz", mode="new", limit=1)["items"][0]
    url = f"/api/learn/items/{item['id']}/answer"
    assert site.post(url, json={"response": "not an option"}, headers=WRITE).status_code == 422
    first = site.post(url, json={"response": item["prompt"]["options"][0]}, headers=WRITE).json()
    right = first["answer"]["correct"]
    wrong = next(o for o in item["prompt"]["options"] if o != right)
    bad = site.post(url, json={"response": wrong}, headers=WRITE).json()
    assert bad["correct"] is False and bad["state"]["interval_days"] == 0 and bad["answer"]["explanation"]
    good = site.post(url, json={"response": right}, headers=WRITE).json()
    assert good["correct"] is True and good["state"]["seen"] == 3 and good["state"]["interval_days"] >= 1
    assert get(site, "/learn")["totals"]["quiz"]["seen"] == 1 and len(get(site, "/learn/history")["items"]) >= 3


# ───────────────────────────── Ask ─────────────────────────────

def test_ask_shows_evidence_and_says_plainly_when_there_is_no_ai(site):
    r = site.post("/api/ask", json={"question": "When does he prefer sitting in cash?"}, headers=WRITE).json()
    assert r["found"]["evidence"] and r["ai"]["ready"] is False and r["ai"]["reason"]
    answer = site.post(f"/api/ask/{r['message_id']}/compose", headers=WRITE)
    assert answer.status_code == 503 and "no AI" in answer.json()["detail"]
    again = site.post("/api/ask", json={"question": "And in 2007?", "thread_id": r["thread_id"]}, headers=WRITE).json()
    assert again["thread_id"] == r["thread_id"] and again["found"]["plan"]["follow_up"] and "cash:sitting-in-cash" in again["found"]["plan"]["terms"]
    assert len(get(site, f"/ask/threads/{r['thread_id']}")["messages"]) == 4
    site.post(f"/api/ask/threads/{r['thread_id']}/delete", headers=WRITE)
    assert site.get(f"/api/ask/threads/{r['thread_id']}").status_code == 404


def test_ask_writes_checked_answers_with_ai(site, monkeypatch):
    from zantr.ai import provider

    class Stub(provider.Provider):
        name, sends_data_out = "stub", False

        def status(self):
            return {"ready": True, "reason": None}

        def complete(self, **kw):
            body = kw["content"][0]["text"]
            assert "[E1]" in body and "Question:" in body
            quote = body.split("[E1]", 1)[1].split("\n", 2)[1]
            return provider.Completion({"blocks": [{"kind": "quote", "text": quote, "cites": ["E1"]}, {"kind": "finding", "text": "He always holds 97.31% in cash.", "cites": ["E1"]}], "follow_ups": ["What brings him back?"]}, "stub-model", 1, 1)

    monkeypatch.setattr(provider, "get", lambda settings: Stub())
    r = site.post("/api/ask", json={"question": "When does he prefer sitting in cash?"}, headers=WRITE).json()
    a = site.post(f"/api/ask/{r['message_id']}/compose", headers=WRITE).json()
    assert [b["kind"] for b in a["blocks"]] == ["quote"] and a["removed"] == {"number not in its source": 1} and a["model"] == "stub-model"
    assert site.post(f"/api/ask/{r['message_id']}/compose", headers=WRITE).json() == a             # kept, not paid for twice


# ───────────────────────────── review and corrections ─────────────────────────────

def test_a_correction_changes_the_site_and_can_be_undone(site, priced):
    trade = next(t for t in get(site, "/trades", outcome="win", limit=200)["items"] if t["r"]["value"])
    before = get(site, f"/trades/{trade['id']}")
    entry = next(e for e in before["events"] if e["type"] == "entry")
    body = {"target_type": "record", "target_id": entry["records"][0], "field": "price_text", "value": f"{entry['price_low'] * 1.01:.2f}", "reason": "Checked against the page"}
    assert site.post("/api/corrections", json={**body, "reason": ""}, headers=WRITE).status_code == 422
    made = site.post("/api/corrections", json=body, headers=WRITE).json()
    after = get(site, f"/trades/{trade['id']}")
    assert after["metrics"]["return_pct"]["value"] != before["metrics"]["return_pct"]["value"]
    record = get(site, f"/records/{entry['records'][0]}")
    assert record["verification"] == "person_verified" and record["corrections"][0]["reason"] == body["reason"] and record["raw"]["price_text"] == entry["price_text"]
    site.post(f"/api/corrections/{made['id']}/undo", headers=WRITE)
    assert get(site, f"/trades/{trade['id']}")["metrics"]["return_pct"]["value"] == before["metrics"]["return_pct"]["value"]


def test_link_questions_can_be_settled(site):
    q = get(site, "/review", kind="link", limit=50)
    if not q["items"]:
        pytest.skip("this small archive raises no link question")
    total = get(site, "/trades")["total"]
    item = q["items"][0]
    assert len(item["pair"]) == 2
    assert site.post(f"/api/review/{item['id']}", json={"action": "same"}, headers=WRITE).json()["status"] == "resolved"
    assert get(site, "/trades")["total"] == total - 1
    assert site.post(f"/api/review/{item['id']}", json={"action": "same_edition"}, headers=WRITE).status_code == 422
    assert site.post(f"/api/review/{item['id']}", json={"action": "reopen"}, headers=WRITE).json() == {"id": item["id"], "status": "open", "rebuild": "started"}
    assert get(site, "/trades")["total"] == total and item["id"] in {x["id"] for x in get(site, "/review", kind="link", limit=50)["items"]}      # the answer is gone, not only the tick
    assert site.post(f"/api/review/{item['id']}", json={"action": "dismiss"}, headers=WRITE).json()["rebuild"] is None
    site.post(f"/api/review/{item['id']}", json={"action": "reopen"}, headers=WRITE)


def test_which_company_is_asked_answered_and_taken_back(site):
    ask = lambda: get(site, "/review", kind="identity", limit=50)["items"]                      # noqa: E731
    item = next(x for x in ask() if "printed as" in x["message"])
    choice, = item["who"]["choices"]
    assert item["who"]["about"]["cites"] and choice["record"]["cites"] and choice["symbol"] != item["detail"]["symbol"]
    stocks = get(site, "/stocks", limit=200)["total"]
    assert site.post(f"/api/review/{item['id']}", json={"action": "company", "choice": "co_unknown"}, headers=WRITE).status_code == 422
    assert site.post(f"/api/review/{item['id']}", json={"action": "company", "choice": choice["id"]}, headers=WRITE).json()["rebuild"] == "started"
    one = next(s for s in get(site, "/stocks", q=choice["symbol"])["items"])
    page = get(site, f"/stocks/{one['id']}")
    assert get(site, "/stocks", limit=200)["total"] == stocks - 1 and page["identity"] == "confirmed" and len(page["records"]) == 2
    assert {a["alias"] for a in page["aliases"] if a["kind"] == "symbol"} == {choice["symbol"], item["detail"]["symbol"]}
    for symbol in (choice["symbol"], item["detail"]["symbol"]):
        assert get(site, "/search", q="watchlist", symbol=symbol)["total"] == 2                 # either symbol finds both
    said, = get(site, "/corrections")["companies"]
    site.post("/api/stocks/forget", json={k: said[k] for k in ("symbol", "name", "issue_id")}, headers=WRITE)
    assert get(site, "/stocks", limit=200)["total"] == stocks and any(x["id"] == item["id"] for x in ask())


def test_two_stocks_can_be_joined_from_their_page(site):
    a, b = (get(site, "/stocks", q=s)["items"][0] for s in ("ZZTA", "ZZTB"))
    stocks = get(site, "/stocks", limit=200)["total"]
    assert site.post(f"/api/stocks/{a['id']}/same", json={"other": a["id"]}, headers=WRITE).status_code == 422
    assert site.post(f"/api/stocks/{a['id']}/same", json={"other": b["id"]}, headers=WRITE).status_code == 200
    assert get(site, "/stocks", limit=200)["total"] == stocks - 1
    said, = get(site, "/corrections")["companies"]
    site.post("/api/stocks/forget", json={k: said[k] for k in ("symbol", "name", "issue_id")}, headers=WRITE)
    assert get(site, "/stocks", limit=200)["total"] == stocks


def test_the_same_issue_twice_is_answered_and_taken_back(site):
    item, = get(site, "/review", kind="duplicate", limit=50)["items"]
    issues = get(site, "/issues", limit=200)["total"]
    site.post(f"/api/review/{item['id']}", json={"action": "same_edition"}, headers=WRITE)
    assert get(site, "/issues", limit=200)["total"] == issues - 1
    site.post(f"/api/review/{item['id']}", json={"action": "reopen"}, headers=WRITE)
    assert get(site, "/issues", limit=200)["total"] == issues and get(site, "/review", kind="duplicate")["total"] == 1


def test_corrections_offer_only_valid_values(site):
    f = get(site, "/corrections/fields")["fields"]
    assert set(f["trade_event"]["executed"]) == {"yes", "no", "unknown"} and "win" in f["trade_report"]["reported_outcome"] and f["trade_event"]["price_text"] == []


def test_adding_files_never_overwrites(site, priced):
    root = priced["settings"].archive_dir
    files = [("files", ("../../evil.txt", b"one", "text/plain")), ("files", ("letter.txt", b"two", "text/plain")), ("files", ("letter.txt", b"three", "text/plain"))]
    r = site.post("/api/upload", files=files, headers=WRITE).json()
    assert [s["name"] for s in r["saved"]] == ["evil.txt", "letter.txt", "letter (2).txt"]
    added = sorted(p.relative_to(root).parts[0] for p in root.rglob("*evil.txt"))
    assert added == ["added"] and not (root.parent / "evil.txt").exists()
    for p in (root / "added").rglob("*"):
        if p.is_file():
            p.unlink()


# ───────────────────────────── privacy ─────────────────────────────

def test_only_the_site_itself_may_change_things(site):
    body = {"kind": "rebuild"}
    assert site.post("/api/run", json=body).status_code == 403
    assert site.post("/api/run", json=body, headers={**WRITE, "Origin": "http://evil.example"}).status_code == 403
    assert site.post("/api/run", json=body, headers={**WRITE, "Origin": "http://localhost:8421"}).status_code == 200
    assert site.post("/api/run", json={"kind": "rm -rf"}, headers=WRITE).status_code == 422


def test_foreign_names_are_refused(site):
    assert site.get("/api/state", headers={"Host": "evil.example"}).status_code == 421
    assert site.get("/api/state", headers={"Host": "127.0.0.1:8421"}).status_code == 200
    assert site.get("/api/state", headers={"Host": "[::1]:8421"}).status_code == 200


def test_responses_carry_their_protection(site):
    r = site.get("/api/state")
    assert r.headers["cache-control"] == "no-store" and "noindex" in r.headers["x-robots-tag"] and "default-src 'none'" in r.headers["content-security-policy"] and "server" not in r.headers


def test_a_password_protects_everything(priced):
    settings = replace(priced["settings"], password="open sesame")
    with TestClient(create_app(settings, jobs=InlineJobs(settings)), base_url="http://localhost:8421") as c:
        chart = db.scalar(priced["conn"], "SELECT id FROM chart_asset LIMIT 1")
        for path in ("/api/state", "/api/issues", f"/api/charts/{chart}.png", "/api/files/x"):
            assert c.get(path).status_code == 401
        assert c.get("/api/session").json() == {"needed": True, "signed_in": False}
        assert c.post("/api/login", json={"password": "wrong"}, headers=WRITE).status_code == 401
        ok = c.post("/api/login", json={"password": "open sesame"}, headers=WRITE)
        assert ok.status_code == 200 and "httponly" in ok.headers["set-cookie"].lower() and "samesite=strict" in ok.headers["set-cookie"].lower()
        assert c.get("/api/state").status_code == 200
        c.cookies.clear()
        c.cookies.set("zantr_session", "99999999999.forged")
        assert c.get("/api/state").status_code == 401
        for _ in range(12):
            last = c.post("/api/login", json={"password": "guess"}, headers=WRITE).status_code
        assert last == 429


def test_other_devices_need_a_password(priced):
    from zantr.api.server import serve
    with pytest.raises(SystemExit, match="password"):
        serve(replace(priced["settings"], password=None), host="0.0.0.0")


def test_nothing_later_is_shown_as_known_at_the_time(site):
    seen = 0
    for t in get(site, "/trades", limit=200)["items"]:
        d = get(site, f"/trades/{t['id']}")
        for r in d["market"]["before"]:
            assert d["known_until"] and r["date"] <= d["known_until"]
            assert d["exit_date"] is None or r["date"] <= d["exit_date"]
            seen += 1
        assert not {r["id"] for r in d["market"]["before"]} & {r["id"] for r in d["market"]["after"]}
    assert seen > 20


def test_lists_do_not_repeat_themselves(site):
    topics = [t["topic"] for t in get(site, "/learn")["topics"]]
    assert len(topics) == len(set(topics)) > 5
    quotes = [r["cites"][0]["quote"].lower() for r in get(site, "/search?q=breakout")["found_records"]]
    assert len(quotes) == len(set(quotes)) > 1
    notable = get(site, "/overview")["notable"]
    assert all(t["return"]["value"] > 0 for t in notable["gains"]) and all(t["return"]["value"] < 0 for t in notable["losses"]) and notable["losses"]


def test_a_sentence_is_one_entry_even_when_a_scan_splits_the_paragraph_differently(site):
    once, every = site.get("/api/notes?limit=100").json(), site.get("/api/notes?limit=100&distinct=false").json()
    said = [i["cites"][0]["quote"].lower() for i in once["items"] if i["cites"]]
    assert len(said) == len(set(said))
    assert sum(i["times"] for i in once["items"]) == every["total"] and once["total"] == len(once["items"])


def test_ideas_follow_the_same_period_as_the_trades(site):
    every = sum(get(site, "/performance")["counts"]["ideas"].values())
    by_year = [sum(get(site, "/performance", start=str(y), end=str(y))["counts"]["ideas"].values()) for y in range(2000, 2022)]
    assert every and sum(by_year) == every and max(by_year) < every
    one = get(site, "/ideas", limit=1)["items"][0]["symbol_text"]
    assert 0 < sum(get(site, "/performance", symbol=one)["counts"]["ideas"].values()) < every


def test_a_document_can_be_left_out_and_taken_back(site):
    issue = next(i for i in get(site, "/issues", limit=200)["items"] if i["date"] and i["date"] > "2004")
    total, records = get(site, "/issues", limit=200)["total"], len(get(site, f"/issues/{issue['id']}")["records"])
    name = get(site, f"/issues/{issue['id']}")["filename"]
    assert records and site.post(f"/api/issues/{issue['id']}/leave-out", headers=WRITE).json() == {"rebuild": "started"}
    assert get(site, "/issues", limit=200)["total"] == total - 1 and site.get(f"/api/issues/{issue['id']}").status_code == 404
    assert next(f for f in get(site, "/files", q=name)["items"])["status_reason"] == "left out by you"
    out, = get(site, "/corrections")["left_out"]
    assert out["path"].endswith(name)
    site.post("/api/issues/take-back", json={"file_id": out["file_id"], "text_hash": out["text_hash"]}, headers=WRITE)
    assert get(site, "/issues", limit=200)["total"] == total and get(site, "/corrections")["left_out"] == []
    assert get(site, f"/issues/{issue['id']}")["status"] == "parsed"                         # its text is back, reading it for meaning is the next run's work
