#!/usr/bin/env python3
# ruff: noqa: UP031  (percent signs on purpose: this file must also run on old versions of Python 3)
"""Checks your answer files, makes the worksheets of the later steps, and says what comes next.

    python3 check.py              after every file you write
    python3 check.py --wrap-up    only if the user wants to finish early: the last steps then use the years that are complete

It needs nothing but Python 3 and sends nothing. It only writes into worksheets/ and into progress.json."""
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIELDS = json.loads((HERE / "fields.json").read_text(encoding="utf-8"))
HEAD = re.compile(r"=== (\d{4}-\d\d-\d\d(?:-2)?) \(.*\) ===$")
LINE = re.compile(r"(\d+): (.*)$")
REF = re.compile(r"(\d{4}-\d\d-\d\d(?:-2)?):(\d+)$")
REAL = ("executed", "retrospective")
OUT = ("exit", "stop_hit", "partial_exit", "target_hit")
DEEDS = [re.compile(p, re.I) for p in FIELDS["deeds"]]
NOT_YET, ASIDE = re.compile(FIELDS["not_yet"], re.I), re.compile(FIELDS["aside"], re.I)
LETTERS, PACKS = {}, {}
STATE = {"right": {}, "wrap_up": False, "rules": 0}


# ───────────── small helpers ─────────────

def numbers(text):
    return {float(x.replace(",", "")) for x in re.findall(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", str(text))}


def plain(text):
    for a, b in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("–", "-"), ("—", "-")):
        text = str(text).replace(a, b)
    return " ".join(text.split()).strip(" .\"'").lower()


def count_words(text):
    return len(str(text or "").split())


def sentence(ref):
    m = REF.match(str(ref))
    return LETTERS.get(m[1], {}).get(int(m[2])) if m else None


def price(text):
    """A clean price as a number, otherwise None: '$45 1/8' is 45.125, 'mid 30's' is None."""
    m = re.match(r"^\$?\s*(\d[\d,]*(?:\.\d+)?)(?:[\s-]+(\d{1,2})/(\d{1,2}))?$", str(text or "").strip())
    return float(m[1].replace(",", "")) + (int(m[2]) / int(m[3]) if m[2] and int(m[3]) else 0) if m else None


def short(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_letters():
    for f in sorted((HERE / "letters").glob("*/*.txt")):
        here, PACKS[f.stem] = None, []
        for line in f.read_text(encoding="utf-8").splitlines():
            head, row = HEAD.match(line), LINE.match(line)
            if head:
                here = head[1]
                LETTERS[here] = {}
                PACKS[f.stem].append(here)
            elif row and here:
                LETTERS[here][int(row[1])] = row[2]


# ───────────── checks that several steps share ─────────────

def check_fields(entry, rules, where, bad):
    for field, allowed in rules["words"].items():
        if field in entry and entry[field] not in allowed:
            bad.append('%s: "%s" is "%s", allowed are: %s' % (where, field, entry[field], ", ".join(allowed)))
    for field in rules["must"]:
        if entry.get(field) in (None, "", []):
            bad.append('%s: "%s" is missing' % (where, field))
    for field in entry:
        if field not in rules["all"]:
            bad.append('%s: there is no field "%s"' % (where, field))


def check_cites(cites, where, bad, first=None, last=None):
    if not isinstance(cites, list) or not cites:
        bad.append('%s: "cites" must name at least one sentence, such as ["2003-04-13:5"]' % where)
        return []
    good = []
    for c in cites:
        if sentence(c) is None:
            bad.append("%s: there is no sentence %s. Write letter and sentence number like 2003-04-13:5" % (where, c))
        elif first and str(c)[:10] < first:
            bad.append("%s: %s was written before %s" % (where, c, first))
        elif last and str(c)[:10] > last:
            bad.append("%s: %s was written after %s" % (where, c, last))
        else:
            good.append(str(c))
    return good


def check_figures(text, cites, where, bad):
    """Every figure in a text must stand in the sentences it cites. Years are free."""
    have = numbers(" ".join(sentence(c) + " " + c.split(":")[0].replace("-", " ") for c in cites))
    for n in sorted(numbers(text) - have):
        if not (1950 <= n <= 2030 and n == int(n)):
            bad.append("%s: the figure %g is not in the cited sentences" % (where, n))


def check_blocks(blocks, where, bad, least, most, first=None, last=None):
    if not isinstance(blocks, list) or not least <= len(blocks) <= most:
        bad.append("%s: %s to %s blocks are needed" % (where, least, most))
        return
    for i, b in enumerate(blocks, 1):
        at = "%s %d" % (where, i)
        if not isinstance(b, dict) or set(b) != {"kind", "text", "cites"}:
            bad.append('%s: needs exactly "kind", "text" and "cites"' % at)
            continue
        if b["kind"] not in FIELDS["kinds"]:
            bad.append('%s: kind "%s", allowed are: %s' % (at, b["kind"], ", ".join(FIELDS["kinds"])))
        cites = check_cites(b["cites"], at, bad, first, last)
        if count_words(b["text"]) < 4:
            bad.append("%s: the text is missing" % at)
        if cites and b["kind"] == "quote" and plain(b["text"]) not in plain(" ".join(sentence(c) for c in cites)):
            bad.append("%s: the quotation is not word for word in the cited sentence" % at)
        check_figures(b["text"], cites, at, bad)


# ───────────── step 1: letters ─────────────

def tells_of_a_trade(text):
    for rule in DEEDS:
        m = rule.search(text)
        if m and not NOT_YET.search(text[max(0, m.start() - 45):m.start()] + " " + m[0][:24]) and not ASIDE.search(text[m.start():m.end() + 40]):
            return True
    return False


def check_letters(task, data):
    answered = data.get("letters") if isinstance(data, dict) else None
    if not isinstance(answered, list):
        return ['must be {"letters": [ ... ]}']
    want, got = PACKS[task["name"]], [x.get("id") for x in answered if isinstance(x, dict)]
    bad = ["%s has no answer" % i for i in want if i not in got] + ["%s is there twice" % i for i in want if got.count(i) > 1] + ["%s is not in this file" % i for i in got if i not in want]
    says, copied, total = {}, 0, 0
    for x in answered:
        if not isinstance(x, dict) or x.get("id") not in want:
            continue
        here, rows = x["id"], LETTERS[x["id"]]
        printed, count, traded = numbers(" ".join(rows.values()) + " " + here.replace("-", " ")), 0, set(x.get("seen") or [])
        if not str(x.get("gist") or "").strip():
            bad.append('%s: "gist" is missing' % here)
        bad += ['%s: there is no field "%s"' % (here, k) for k in x if k not in FIELDS["parts"] and k not in ("id", "gist", "guest", "empty", "short", "seen")]
        for part, rules in FIELDS["parts"].items():
            entries = x.get(part) or []
            if not isinstance(entries, list):
                bad.append('%s: "%s" must be a list' % (here, part))
                continue
            for i, e in enumerate(entries, 1):
                at = "%s %s %d" % (here, part, i)
                if not isinstance(e, dict):
                    bad.append("%s: must be an object" % at)
                    continue
                count += 1
                check_fields(e, rules, at, bad)
                s = e.get("s")
                if not isinstance(s, list) or not s or not all(isinstance(n, int) and n in rows for n in s):
                    bad.append('%s: "s" must list sentence numbers of this letter (1 to %d)' % (at, max(rows or [0])))
                    continue
                say = plain(e.get("say", ""))
                says.setdefault(say, set()).add(plain(" ".join(rows[n] for n in s)))
                total += 1
                copied += count_words(say) > 7 and say in plain(" ".join(rows[n] for n in s))
                bad += ['%s: the figure %g in "say" is nowhere in the letter' % (at, n) for n in sorted(numbers(say) - printed)]
                if part != "trades":
                    continue
                traded |= set(s)
                if len(symbols(e)) > 3:
                    bad.append("%s: %d stocks in one entry. A mere list of charts is no entry; otherwise write one for each stock he says something about" % (at, len(symbols(e))))
                for kind, inner in (("events", FIELDS["event"]), ("why", FIELDS["why"])):
                    for j, v in enumerate(e.get(kind) or [], 1):
                        spot = "%s %s %d" % (at, kind, j)
                        if not isinstance(v, dict):
                            bad.append("%s: must be an object" % spot)
                            continue
                        check_fields(v, inner, spot, bad)
                        if not isinstance(v.get("s"), int) or v["s"] not in rows:
                            bad.append('%s: "s" must be one sentence number of this letter' % spot)
                            continue
                        traded.add(v["s"])
                        off = numbers(v.get("price", "")) - numbers(" ".join(rows[n] for n in set(s) | {v["s"]})) if kind == "events" else ()
                        bad += ["%s: the price %g is not in the cited sentence" % (spot, n) for n in sorted(off)]
        guest = x.get("guest") if isinstance(x.get("guest"), list) and len(x.get("guest")) == 2 else None
        for n, text in rows.items():
            if n not in traded and not (guest and guest[0] <= n <= guest[1]) and tells_of_a_trade(text):
                bad.append('%s: sentence %d seems to tell of a purchase or sale, but no trade cites it. Record it, or write "seen": [%d] for this letter if it is none' % (here, n, n))
        if count == 0 and len(rows) > 3 and x.get("empty") is not True:
            bad.append('%s: nothing recorded from %d sentences. Read it again. If there really is nothing, add "empty": true' % (here, len(rows)))
        elif len(rows) >= 14 and count < len(rows) // 9 and not guest and x.get("short") is not True:
            bad.append("%s: only %d entries from %d sentences. Read it again, sentence by sentence" % (here, count, len(rows)))
    bad += ['the same wording stands for %d different sentences: "%s". Say what each of them says' % (len(n), say[:70]) for say, n in says.items() if len(n) > 3 and count_words(say) > 5]
    if copied > 4 and copied > total * 0.3:
        bad.append('%d entries only copy his sentence into "say". Use your own plain words' % copied)
    return bad


def letter_tasks(year):
    return [{"name": f.stem, "read": "letters/%s/%s" % (year, f.name), "write": "answers/letters/%s.json" % f.stem, "rules": "steps/1-letters.md", "test": check_letters} for f in sorted((HERE / "letters" / year).glob("*.txt"))]


def answers_of(year):
    """(letter, its entries) for one year, in order of date."""
    out = []
    for t in letter_tasks(year):
        out += [(x["id"], x) for x in read(HERE / t["write"])["letters"]]
    return sorted(out, key=lambda p: p[0])


# ───────────── step 2: trades ─────────────

def symbols(entry):
    return [s for s in re.split(r"[\s,/;]+", str(entry.get("sym") or "").upper().strip()) if s] or ["?"]


def trades_until(year, also=True):
    """Every trade written so far, in its newest version."""
    out = {}
    for f in sorted((HERE / "answers/trades").glob("*.json")):
        if f.stem[:4] < year or (also and f.stem[:4] == year):
            for t in read(f)["trades"]:
                out[t["id"]] = t
    return out


def in_files(groups, most_words, most_groups):
    files, size = [[]], 0
    for g in groups:
        n = count_words(g)
        if files[-1] and (size + n > most_words or len(files[-1]) >= most_groups):
            files.append([])
            size = 0
        files[-1].append(g)
        size += n
    return [f for f in files if f]


def trade_sheets(year):
    entries, names = {}, {}
    for letter, x in answers_of(year):
        for e in x.get("trades") or []:
            for s in symbols(e):
                entries.setdefault(s, []).append((letter, e))
                names[s] = names.get(s) or str(e.get("co") or "")
    before, groups = trades_until(year, also=False), []
    for s in sorted(entries):
        if not any(e["kind"] in REAL for _, e in entries[s]):
            continue
        lines = ["## %s %s" % (s, names[s])]
        lines += ["so far: %s" % short(t) for t in before.values() if str(t["sym"]).upper() == s]
        for letter, e in entries[s]:
            facts = ", ".join(str(e[k]) for k in ("kind", "by", "side", "state", "result") if e.get(k) not in (None, "", "unknown"))
            lines.append("- %s | %s | %s" % (letter, facts, e["say"]))
            lines += ["    [%s:%d] %s" % (letter, n, LETTERS[letter][n]) for n in sorted(set(e["s"]) | {v["s"] for v in (e.get("events") or [])})]
        groups.append("\n".join(lines))
    return {"%s-%d" % (year, i): "# Trades of %s, sheet %d\n\n%s\n" % (year, i, "\n\n".join(g)) for i, g in enumerate(in_files(groups, 2400, 14), 1)}


def check_trades(task, data):
    if not isinstance(data, dict) or not isinstance(data.get("trades"), list) or not isinstance(data.get("left_out", []), list) or set(data) - {"trades", "left_out"}:
        return ['must be {"trades": [ ... ], "left_out": [ ... ]}']
    bad, stocks, entries, stock = [], set(), [], None
    for line in (HERE / task["read"]).read_text(encoding="utf-8").splitlines():
        entry, row = re.match(r"- (\S+) \| (\w+)", line), re.match(r"\s+\[(\S+)\]", line)
        if line.startswith("## "):
            stock = line[3:].split()[0]
            stocks.add(stock)
        elif entry:
            entries.append({"stock": stock, "letter": entry[1], "kind": entry[2], "refs": set()})
        elif row and entries:
            entries[-1]["refs"].add(row[1])
    before, used, ids = trades_until(task["name"][:4], also=False), set(), []
    for i, t in enumerate(data["trades"], 1):
        if not isinstance(t, dict):
            bad.append("trade %d: must be an object" % i)
            continue
        at = "trade %d (%s)" % (i, t.get("id"))
        check_fields(t, FIELDS["trade"], at, bad)
        m = re.match(r"^(.+)-(\d+)$", str(t.get("id")))
        if not m or m[1] != str(t.get("sym")).upper():
            bad.append('%s: "id" is the ticker and a number, such as QCOM-1' % at)
        elif m[1] not in stocks:
            bad.append("%s: this stock is not on this sheet" % at)
        ids.append(t.get("id"))
        mine, bought, sold = set(), [], []
        for j, e in enumerate(t.get("events") or [], 1):
            spot = "%s event %d" % (at, j)
            if not isinstance(e, dict):
                bad.append("%s: must be an object" % spot)
                continue
            check_fields(e, FIELDS["trade_event"], spot, bad)
            if sentence(e.get("ref")) is None:
                bad.append("%s: there is no sentence %s" % (spot, e.get("ref")))
                continue
            mine.add(e["ref"])
            bought += [price(e.get("price"))] if e.get("t") in ("entry", "add", "reentry") else []
            sold += [price(e.get("price"))] if e.get("t") in ("exit", "stop_hit") else []
        for field in ("why_in", "why_out"):
            for j, w in enumerate(t.get(field) or [], 1):
                if not isinstance(w, dict) or set(w) != {"ref", "text"} or sentence(w["ref"]) is None:
                    bad.append('%s %s %d: needs exactly "ref" (a sentence) and "text"' % (at, field, j))
                else:
                    mine.add(w["ref"])
        gain = t.get("gain")
        if gain is not None:
            if not isinstance(gain, dict) or set(gain) != {"ref", "words"} or sentence(gain["ref"]) is None:
                bad.append('%s: "gain" needs exactly "ref" and "words"' % at)
            else:
                mine.add(gain["ref"])
                if plain(gain["words"]) not in plain(sentence(gain["ref"])):
                    bad.append("%s: the words of the gain are not in %s" % (at, gain["ref"]))
        used |= mine
        text = " ".join(sentence(r) for r in mine)
        for j, e in enumerate(t.get("events") or [], 1):
            if isinstance(e, dict):
                bad += ["%s event %d: the price %g is in none of the cited sentences" % (at, j, n) for n in sorted(numbers(e.get("price", "")) - numbers(text))]
        check_figures(t.get("story", ""), sorted(mine), at + " story", bad)
        if not 8 <= count_words(t.get("story")) <= 110:
            bad.append('%s: "story" needs two to four sentences' % at)
        done = [e for e in t.get("events") or [] if isinstance(e, dict) and e.get("t") in OUT]
        if t.get("state") == "closed" and not done and not gain:
            bad.append('%s: "closed" needs an event that closes it (exit, stop_hit) or a "gain" he states' % at)
        known = [p for p in bought if p], [p for p in sold if p]
        if t.get("result") in ("win", "loss", "breakeven") and not gain and not (known[0] and known[1]):
            bad.append('%s: the result needs a purchase and a sale price, or a "gain" in his words. Otherwise it is "unknown"' % at)
        elif len(bought) == len(sold) == 1 and known[0] and known[1] and not t.get("note") and t.get("side") in ("long", "short"):
            up = (known[1][0] - known[0][0]) * (1 if t["side"] == "long" else -1)
            right = "win" if up > 0 else "loss" if up < 0 else "breakeven"
            if t.get("result") != right:
                bad.append('%s: from %g to %g is a %s, not "%s". If a split or something else explains it, say so in "note"' % (at, known[0][0], known[1][0], right, t.get("result")))
        old = before.get(t.get("id"))
        if old:
            lost = {e["ref"] for e in old["events"]} - mine
            if lost:
                bad.append("%s: you wrote this trade before. Repeat it completely; %s is missing. If it is another trade, take the next number" % (at, ", ".join(sorted(lost)[:4])))
    bad += ["%s is there twice" % i for i, n in Counter(ids).items() if n > 1]
    for o in data.get("left_out", []):
        if not isinstance(o, dict) or set(o) != {"ref", "why"} or sentence(o["ref"]) is None:
            bad.append('left_out: every entry needs exactly "ref" (a sentence) and "why"')
        else:
            used.add(o["ref"])
    for e in entries:
        if e["kind"] in REAL and not e["refs"] & used:
            bad.append('%s, letter %s: this %s entry is in no trade. Put it into one, or name it in "left_out" with the reason' % (e["stock"], e["letter"], e["kind"]))
    return bad


# ───────────── step 3: years ─────────────

def trade_line(t):
    parts = ["%s %s%s" % (e["t"], e["ref"].split(":")[0], " at " + str(e["price"]) if e.get("price") else "") for e in t["events"] if e["t"] in ("entry", "add", "reentry") + OUT]
    return "%s | %s, %s, %s, %s | %s | %s" % (t["id"], t["by"], t["side"], t["state"], t["result"], "; ".join(parts), t["story"])


def year_sheet(year):
    """Everything about a year. Where that is too much to read at once, the side remarks are left out first."""
    for detail in (3, 2, 1, 0):
        text = year_lines(year, detail)
        if count_words(text) <= 14000:
            break
    return text


def year_lines(year, detail):
    lines = ["# %s: what you recorded" % year, "", "The evidence for an entry is the letter and the number: the line :4 under 2001-01-03 is 2001-01-03:4", ""]
    if detail < 3:
        lines[2:2] = ["", "This was a year of long letters, so side remarks are left out here. They stand in your answers of step 1."]
    for letter, x in answers_of(year):
        lines.append("%s  %s" % (letter, x["gist"]))
        for e in (x.get("market") or [])[:[2, 3, 5, 99][detail]]:
            lines.append("   :%d %s (%s)" % (e["s"][0], e["say"], ", ".join([str(e[k]) for k in ("when", "mood", "stand", "exposure") if e.get(k) not in (None, "", "now", "unknown")] + (["cash"] if e.get("cash") else []))))
        for e in (x.get("groups") or []) if detail > 1 else []:
            lines.append("   :%d %s: %s" % (e["s"][0], e["name"], e["say"]))
        for e in x.get("claims") or []:
            lines.append("   :%d result he states: %s" % (e["s"][0], e["say"]))
        for e in x.get("notes") or []:
            if e.get("mistake") or (e.get("worth") == "core" and detail > 0) or (e.get("himself") and detail > 2):
                lines.append("   :%d %s%s" % (e["s"][0], "mistake he admits: " if e.get("mistake") else "", e["say"]))
    done = [t for t in trades_until(year).values() if any(e["ref"][:4] == year for e in t["events"])]
    return "\n".join(lines + ["", "# Your trades with news in %s" % year, ""] + [trade_line(t) for t in done]) + "\n"


def check_year(task, data):
    year, bad = task["name"], []
    keys = {"year", "headline", "phases", "blocks", "leaders", "changed"}
    if not isinstance(data, dict) or set(data) != keys:
        return ["needs exactly these fields: " + ", ".join(sorted(keys))]
    first, last = min(i for i in LETTERS if i[:4] == year)[:10], max(i for i in LETTERS if i[:4] == year)[:10]
    if str(data["year"]) != year or not 3 <= count_words(data["headline"]) <= 18:
        bad.append('"year" must be "%s" and "headline" one line of at most 18 words' % year)
    if not isinstance(data["phases"], list) or not 2 <= len(data["phases"]) <= 9:
        return bad + ["two to nine phases are needed"]
    end = ""
    for i, p in enumerate(data["phases"], 1):
        at = "phase %d" % i
        if not isinstance(p, dict):
            bad.append("%s: must be an object" % at)
            continue
        check_fields(p, FIELDS["phase"], at, bad)
        if not re.match(r"\d{4}-\d\d-\d\d$", str(p.get("from"))) or not re.match(r"\d{4}-\d\d-\d\d$", str(p.get("to"))) or not str(p["from"]) <= str(p["to"]) or str(p["from"]) <= end:
            bad.append("%s: from and to must be days such as %s, in order and without overlap" % (at, first))
        end = str(p.get("to"))
        check_figures(p.get("text", ""), check_cites(p.get("cites"), at, bad, year + "-01-01", year + "-12-31"), at, bad)
    if data["phases"] and isinstance(data["phases"][0], dict) and isinstance(data["phases"][-1], dict) and (str(data["phases"][0].get("from"))[:7] > first[:7] or str(data["phases"][-1].get("to"))[:7] < last[:7]):
        bad.append("the phases must cover the year from %s to %s" % (first, last))
    check_blocks(data["blocks"], "block", bad, 6, 16, year + "-01-01", year + "-12-31")
    check_blocks(data["changed"], "changed", bad, 0 if year == min(YEARS) else 1, 6, None, year + "-12-31")
    for i, g in enumerate(data["leaders"] if isinstance(data["leaders"], list) else [], 1):
        at = "leader %d" % i
        if not isinstance(g, dict) or set(g) != {"name", "stocks", "text", "cites"}:
            bad.append('%s: needs exactly "name", "stocks", "text" and "cites"' % at)
        else:
            check_figures(g["text"], check_cites(g["cites"], at, bad, year + "-01-01", year + "-12-31"), at, bad)
    return bad


# ───────────── step 4: topics ─────────────

def topic_sheets(years):
    notes = {}
    for year in years:
        for letter, x in answers_of(year):
            for part in ("notes", "market"):
                for e in x.get(part) or []:
                    for name in e.get("topics") or []:
                        key = " ".join(str(name).split()).lower()
                        if key in FIELDS["topics"]:
                            notes.setdefault(FIELDS["topics"][key], []).append((letter, part, e))
    sheets = {}
    for name, rows in sorted(notes.items()):
        if len(rows) < 12 or len({r[0] for r in rows}) < 10:
            continue
        total = len(rows)
        if total > 150:                             # the strongest ones stay, the others are thinned out evenly over the years
            strong = [r for r in rows if r[2].get("worth") == "core" or r[2].get("mistake") or r[2].get("himself")]
            strong = [strong[int(i * len(strong) / 90)] for i in range(90)] if len(strong) > 90 else strong
            others = [r for r in rows if not any(r is s for s in strong)]
            room = 150 - len(strong)
            others = [others[int(i * len(others) / room)] for i in range(room)] if len(others) > room else others
            rows = sorted(strong + others, key=lambda r: r[0])
        lines = ["# %s" % name, "", "%d entries from %d letters%s." % (total, len({r[0] for r in notes[name]}), "" if len(rows) == total else "; these %d are spread over all years" % len(rows)), ""]
        for letter, _, e in rows:
            facts = ", ".join([str(e[k]) for k in ("kind", "worth") if e.get(k)] + [k for k in ("himself", "mistake") if e.get(k)])
            lines.append("[%s:%d] %s%s" % (letter, e["s"][0], e["say"], " (%s)" % facts if facts else ""))
            lines.append("    " + " ".join(LETTERS[letter][n] for n in e["s"][:3]))
        sheets[re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")] = "\n".join(lines) + "\n"
    return sheets


def check_topic(task, data):
    sheet = (HERE / task["read"]).read_text(encoding="utf-8")
    notes, bad = set(re.findall(r"^\[(\S+)\]", sheet, re.M)), []
    if not isinstance(data, dict) or set(data) != {"topic", "groups", "blocks"} or not isinstance(data["groups"], list):
        return ['needs exactly "topic", "groups" and "blocks"']
    if data["topic"] != sheet.splitlines()[0][2:]:
        bad.append('"topic" must be "%s"' % sheet.splitlines()[0][2:])
    if not data["groups"] and len(notes) > 25:
        bad.append("no group at all from %d notes? Read them again" % len(notes))
    for i, g in enumerate(data["groups"], 1):
        if not isinstance(g, dict) or set(g) != {"statement", "members"} or count_words(g.get("statement")) < 3 or not isinstance(g["members"], list):
            bad.append('group %d: needs exactly "statement" and "members"' % i)
            continue
        seen = []
        for m in g["members"]:
            if not isinstance(m, dict) or set(m) != {"ref", "relation"}:
                bad.append('group %d: every member needs exactly "ref" and "relation"' % i)
            elif m["ref"] not in notes:
                bad.append("group %d: %s is not on this sheet" % (i, m["ref"]))
            elif m["relation"] not in FIELDS["relations"]:
                bad.append('group %d: relation "%s", allowed are: %s' % (i, m["relation"], ", ".join(FIELDS["relations"])))
            else:
                seen.append(m["ref"])
        if len({r.split(":")[0] for r in seen}) < 2:
            bad.append("group %d: needs notes from at least two different letters" % i)
        if len(seen) != len(set(seen)):
            bad.append("group %d: a note is there twice" % i)
    check_blocks(data["blocks"], "block", bad, 3, 8)
    if isinstance(data["blocks"], list) and not any(isinstance(b, dict) and b.get("kind") == "quote" for b in data["blocks"]):
        bad.append("no quote yet: add one of his best sentences on this topic, word for word")
    return bad


# ───────────── steps 5 to 7: cases, learning, study ─────────────

CASES = {"winner": 8, "loser": 8, "cash": 4, "mistake": 4}


def case_sheet(years):
    trades = [t for t in trades_until(max(years)).values()]
    trades.sort(key=lambda t: (-len(t["events"]), t["id"]))
    lines = ["# Your trades, those he wrote most about first", ""] + [trade_line(t) for t in trades]
    lines += ["", "# Mistakes he admits, and cash", ""]
    for year in years:
        for letter, x in answers_of(year):
            lines += ["%s:%d mistake: %s" % (letter, e["s"][0], e["say"]) for e in x.get("notes") or [] if e.get("mistake")]
            lines += ["%s:%d cash: %s" % (letter, e["s"][0], e["say"]) for e in x.get("market") or [] if e.get("stand") in ("mostly_cash", "all_cash")]
    return "\n".join(lines) + "\n"


def check_case(task, data):
    keys, bad = {"title", "kind", "trade", "decision", "before", "then", "after", "lesson"}, []
    if not isinstance(data, dict) or set(data) != keys:
        return ["needs exactly these fields: title, kind, trade, decision, before, then, after, lesson"]
    if data["kind"] not in CASES:
        bad.append('kind "%s", allowed are: %s' % (data["kind"], ", ".join(CASES)))
    if data["trade"] and data["trade"] not in trades_until("9999"):
        bad.append("there is no trade %s in your answers" % data["trade"])
    if not re.match(r"\d{4}-\d\d-\d\d$", str(data["decision"])):
        return bad + ['"decision" is the day he decided, such as 2000-03-12']
    check_blocks(data["before"], "before", bad, 1, 6, None, data["decision"])
    check_blocks(data["then"], "then", bad, 1, 6)
    check_blocks(data["after"], "after", bad, 1, 6, data["decision"])
    check_blocks([data["lesson"]] if isinstance(data["lesson"], dict) else data["lesson"], "lesson", bad, 1, 2)
    others = Counter(read(f).get("title") for f in (HERE / "answers/cases").glob("*.json") if f.stem != task["name"])
    if not str(data["title"]).strip() or others[data["title"]]:
        bad.append('"title" is missing or used for another case')
    return bad


def cases_complete():
    kinds = Counter(read(f)["kind"] for f in (HERE / "answers/cases").glob("*.json"))
    return ["cases: %d of kind %s, at least %d are needed" % (kinds[k], k, n) for k, n in CASES.items() if kinds[k] < n]


def check_learning(task, data):
    bad = []
    if not isinstance(data, dict) or set(data) != {"field", "cards", "questions", "scenarios"}:
        return ['needs exactly "field", "cards", "questions" and "scenarios"']
    for part, least, keys in (("cards", 8, {"front", "back", "topic", "cites"}), ("questions", 6, {"question", "options", "right", "why", "topic", "cites"}), ("scenarios", 3, {"day", "situation", "cites", "question", "he_did", "he_did_cites", "lesson"})):
        rows = data[part] if isinstance(data[part], list) else []
        if len(rows) < least:
            bad.append("%s: at least %d are needed" % (part, least))
        for i, r in enumerate(rows, 1):
            at = "%s %d" % (part, i)
            if not isinstance(r, dict) or set(r) != keys:
                bad.append("%s: needs exactly %s" % (at, ", ".join(sorted(keys))))
                continue
            if part == "cards":
                check_figures(r["back"], check_cites(r["cites"], at, bad), at, bad)
            elif part == "questions":
                if not isinstance(r["options"], list) or len(r["options"]) != 4 or len({plain(o) for o in r["options"]}) != 4 or r["right"] not in (0, 1, 2, 3):
                    bad.append('%s: needs four different options, and "right" is 0, 1, 2 or 3' % at)
                check_figures(r["why"], check_cites(r["cites"], at, bad), at, bad)
            elif not re.match(r"\d{4}-\d\d-\d\d$", str(r["day"])):
                bad.append('%s: "day" must be a day such as 2000-03-12' % at)
            else:
                check_figures(r["situation"], check_cites(r["cites"], at, bad, None, r["day"]), at, bad)
                check_figures(r["he_did"], check_cites(r["he_did_cites"], at, bad, r["day"]), at, bad)
    return bad


PARTS = ["What he did", "Why he did it", "How he did it", "When he did it", "What can be learned", "What the letters do not show"]


def check_study(task, text):
    bad = ['the heading "## %s" is missing' % p for p in PARTS if not re.search(r"^## %s\s*$" % re.escape(p), text, re.M)]
    refs = re.findall(r"\d{4}-\d\d-\d\d(?:-2)?:\d+", text)
    bad += ["there is no sentence %s" % r for r in sorted(set(refs)) if sentence(r) is None]
    if len(set(refs)) < 60:
        bad.append("only %d different sentences are cited, at least 60 are needed" % len(set(refs)))
    if not 1500 <= count_words(text) <= 6000:
        bad.append("%d words; 2,000 to 5,000 are right" % count_words(text))
    for i, p in enumerate([p for p in text.split("\n\n") if p.strip() and not p.startswith("#")], 1):
        cites = [r for r in re.findall(r"\d{4}-\d\d-\d\d(?:-2)?:\d+", p) if sentence(r)]
        if cites and "my count" not in p:
            check_figures(re.sub(r"\d{4}-\d\d-\d\d(?:-2)?(?::\d+)?", "", p), cites, "paragraph %d" % i, bad)
    return bad


# ───────────── the order of the work ─────────────

def sheets(step, wanted, rules, test, make, newest=0.0):
    """Make the worksheets of a step once. They are made again only while none of them has been answered."""
    folder = HERE / "worksheets" / step
    there = sorted(f for f in folder.glob("*.txt") if f.stem == wanted or f.stem.startswith(wanted)) if folder.exists() else []
    answered = any((HERE / "answers" / step / (f.stem + ".json")).exists() for f in there)
    if not there or (not answered and min(f.stat().st_mtime for f in there) < newest):
        for f in there:
            f.unlink()
        folder.mkdir(parents=True, exist_ok=True)
        for name, text in make().items():
            (folder / (name + ".txt")).write_text(text, encoding="utf-8")
        there = sorted(f for f in folder.glob("*.txt") if f.stem == wanted or f.stem.startswith(wanted))
    order = sorted(there, key=lambda f: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", f.stem)])
    return [{"name": f.stem, "read": "worksheets/%s/%s" % (step, f.name), "write": "answers/%s/%s.json" % (step, f.stem), "rules": rules, "test": test} for f in order]


def finish(tasks, what, quiet=False):
    """Check every answer of a step that is there. True when all of them are right."""
    wrong, missing = [], []
    for t in tasks:
        path = HERE / t["write"]
        if not path.exists():
            missing.append(t)
            continue
        stamp = [path.stat().st_mtime_ns, path.stat().st_size]
        if STATE["right"].get(t["write"]) == stamp:
            continue
        try:
            data = path.read_text(encoding="utf-8") if path.suffix == ".md" else read(path)
        except ValueError as exc:
            bad = ["is no valid JSON: %s" % exc]
        else:
            try:
                bad = t["test"](t, data)
            except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
                bad = ["has an unexpected form (%s: %s). Compare it with the example in %s" % (type(exc).__name__, exc, t["rules"])]
        if bad:
            STATE["right"].pop(t["write"], None)
            wrong.append(t)
            if not quiet:
                print("\nFIX  %s" % t["write"])
                for line in bad[:25]:
                    print("   - %s" % line)
                if len(bad) > 25:
                    print("   and %d more" % (len(bad) - 25))
        else:
            STATE["right"][t["write"]] = stamp
            print("RIGHT  %s" % t["write"])
    if quiet:
        return not wrong and not missing
    if wrong:
        print("\nNEXT  correct %s" % wrong[0]["write"])
    elif missing:
        t = missing[0]
        print("\nNEXT  read %s, then write %s   (rules: %s)" % (t["read"], t["write"], t["rules"]))
    if wrong or missing:
        print("%s: %d of %d files right. %s" % (what, len(tasks) - len(wrong) - len(missing), len(tasks), progress()))
    return not wrong and not missing


def progress():
    done = sum(len(" ".join(LETTERS[i].values()).split()) for p, ids in PACKS.items() if "answers/letters/%s.json" % p in STATE["right"] for i in ids)
    total = sum(len(" ".join(x.values()).split()) for x in LETTERS.values())
    return "Letters read: %.1f%% of the archive." % (100.0 * done / max(1, total))


def newest(year, *more):
    files = [HERE / t["write"] for t in letter_tasks(year)] + [f for step in more for f in (HERE / "answers" / step).glob(year + "*.json")]
    return max(f.stat().st_mtime for f in files)


def walk():
    complete, quiet = [], STATE["wrap_up"]
    for year in YEARS:
        good = finish(letter_tasks(year), "Letters of %s" % year, quiet)
        good = good and finish(sheets("trades", year + "-", "steps/2-trades.md", check_trades, lambda y=year: trade_sheets(y), newest(year)), "Trades of %s" % year, quiet)
        good = good and finish(sheets("years", year, "steps/3-years.md", check_year, lambda y=year: {y: year_sheet(y)}, newest(year, "trades")), "Year %s" % year, quiet)
        if good:
            complete.append(year)
        elif not quiet:
            return False
    if not complete:
        print("No year is complete yet, so there is nothing to wrap up.")
        return False
    if not finish(sheets("topics", "", "steps/4-topics.md", check_topic, lambda: topic_sheets(complete)), "Topics"):
        return False
    if not (HERE / "worksheets/cases.txt").exists():
        (HERE / "worksheets/cases.txt").write_text(case_sheet(complete), encoding="utf-8")
    cases = [{"name": "%02d" % i, "read": "worksheets/cases.txt", "write": "answers/cases/%02d.json" % i, "rules": "steps/5-cases.md", "test": check_case} for i in range(1, 25)]
    if not finish(cases, "Cases"):
        return False
    if cases_complete():
        print("\nFIX  " + "; ".join(cases_complete()))
        return False
    fields = [{"name": "%02d" % i, "read": "steps/6-learning.md (field %d: %s)" % (i, f), "write": "answers/learning/%02d.json" % i, "rules": "steps/6-learning.md", "test": check_learning} for i, f in enumerate(FIELDS["learning"], 1)]
    if not finish(fields, "Learning"):
        return False
    return finish([{"name": "study", "read": "your own answers", "write": "answers/study.md", "rules": "steps/7-study.md", "test": check_study}], "Study")


def totals():
    parts, n = Counter(), 0
    for p in PACKS:
        if (HERE / "answers/letters" / (p + ".json")).exists():
            for x in read(HERE / "answers/letters" / (p + ".json"))["letters"]:
                n += 1
                parts.update({k: len(x.get(k) or []) for k in FIELDS["parts"]})
    result = Counter(t["result"] for t in trades_until("9999").values())
    print("%d letters, %s." % (n, ", ".join("%d %s" % (v, k) for k, v in parts.items())))
    print("%d trades: %d won, %d lost, %d even, %d without a known result." % (sum(result.values()), result["win"], result["loss"], result["breakeven"], result["unknown"]))


if __name__ == "__main__":
    read_letters()
    YEARS = sorted({i[:4] for i in LETTERS})
    size = Path(__file__).stat().st_size + (HERE / "fields.json").stat().st_size
    if (HERE / "progress.json").exists():
        STATE.update(read(HERE / "progress.json"))
    if STATE["rules"] != size:
        STATE.update(right={}, rules=size)
    if "--wrap-up" in sys.argv[1:]:
        STATE["wrap_up"] = True
    for folder in ("letters", "trades", "years", "topics", "cases", "learning"):
        (HERE / "answers" / folder).mkdir(parents=True, exist_ok=True)
    (HERE / "worksheets").mkdir(exist_ok=True)
    finished = walk()
    (HERE / "progress.json").write_text(json.dumps(STATE, indent=0), encoding="utf-8")
    if finished:
        totals()
        print("\nALL DONE. Now follow \"When you are finished\" in START-HERE.md.")
    sys.exit(0 if finished else 1)
