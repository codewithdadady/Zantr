#!/usr/bin/env python3
"""Checks the answer files. Run it after every file you write:

    python3 check.py              everything that is there so far, and what is still missing
    python3 check.py pack-03      only files with this in their name

It needs nothing but Python 3. It never changes a file."""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIELDS = json.loads((HERE / "fields.json").read_text(encoding="utf-8"))
only = sys.argv[1] if len(sys.argv) > 1 else ""


def numbers(text):
    return {float(x.replace(",", "")) for x in re.findall(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", str(text))}


def plain(text):
    return " ".join(str(text).replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-").split()).strip(" .\"'").lower()


def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8")), []
    except ValueError as exc:
        return None, [f"is no valid JSON: {exc}"]


def sentences_ok(value, known):
    return isinstance(value, list) and value and all(isinstance(n, int) and not isinstance(n, bool) and n in known for n in value)


def words_ok(entry, rules, where, bad):
    for field, allowed in rules["words"].items():
        if field in entry and entry[field] not in allowed:
            bad.append(f'{where}: "{field}" is "{entry[field]}", allowed are: {", ".join(allowed)}')
    for field in rules["must"]:
        if entry.get(field) in (None, "", []):
            bad.append(f'{where}: "{field}" is missing')
    for field in entry:
        if field not in rules["all"]:
            bad.append(f'{where}: there is no field "{field}"')


def check_letters(work, data):
    letters, label = {}, None
    for line in work.read_text(encoding="utf-8").splitlines():
        if m := re.match(r"=== (L\d+) \((.*?)\) ===", line):
            label = m[1]
            letters[label] = {0: m[2]}
        elif label and (m := re.match(r"(\d+): (.*)", line)):
            letters[label][int(m[1])] = m[2]
    bad, answered = [], data.get("letters") if isinstance(data, dict) else None
    if not isinstance(answered, list):
        return ['must be {"letters": [ ... ]}']
    ids = [x.get("id") for x in answered if isinstance(x, dict)]
    bad += [f"{x} has no answer" for x in letters if x not in ids] + [f"{x} is there twice" for x in letters if ids.count(x) > 1] + [f"{x} is not in this pack" for x in ids if x not in letters]
    for x in answered:
        if not isinstance(x, dict) or x.get("id") not in letters:
            continue
        here = x["id"]
        rows = {n: t for n, t in letters[here].items() if n}
        all_numbers = numbers(" ".join(letters[here].values()))
        if not str(x.get("gist") or "").strip():
            bad.append(f'{here}: "gist" is missing')
        count = 0
        for part, rules in FIELDS["parts"].items():
            entries = x.get(part) or []
            if not isinstance(entries, list):
                bad.append(f'{here}: "{part}" must be a list')
                continue
            for i, e in enumerate(entries, 1):
                where = f"{here} {part} {i}"
                if not isinstance(e, dict):
                    bad.append(f"{where}: must be an object")
                    continue
                count += 1
                words_ok(e, rules, where, bad)
                if not sentences_ok(e.get("s"), rows):
                    bad.append(f'{where}: "s" must list sentence numbers of this letter (1 to {max(rows, default=0)})')
                    continue
                for n in sorted(numbers(e.get("say", "")) - all_numbers):
                    bad.append(f'{where}: the figure {n:g} in "say" is nowhere in the letter')
                if part != "trades":
                    continue
                cited = numbers(" ".join(rows[n] for n in e["s"]))
                for kind, inner in (("events", FIELDS["event"]), ("why", FIELDS["why"])):
                    for j, v in enumerate(e.get(kind) or [], 1):
                        at = f"{where} {kind} {j}"
                        if not isinstance(v, dict):
                            bad.append(f"{at}: must be an object")
                            continue
                        words_ok(v, inner, at, bad)
                        if v.get("s") not in rows:
                            bad.append(f'{at}: "s" must be one sentence number of this letter')
                        elif kind == "events" and (off := numbers(v.get("price", "")) - cited - numbers(rows[v["s"]])):
                            bad.append(f"{at}: the price {', '.join(f'{n:g}' for n in sorted(off))} is not in the cited sentence")
        if count == 0 and len(rows) > 3 and x.get("empty") is not True:
            bad.append(f'{here}: nothing recorded from {len(rows)} sentences. Read it again. If there really is nothing, add "empty": true')
    return bad


def check_groups(work, data):
    notes = dict(re.findall(r"^\[(N\d+)\] (\S+?):? ", work.read_text(encoding="utf-8"), re.M))
    bad = []
    if not isinstance(data, dict) or set(data) != {"groups"} or not isinstance(data["groups"], list):
        return ['must be {"groups": [ ... ]} and nothing else']
    if not data["groups"] and len(notes) > 12 and only:
        bad.append("no group at all? Read the notes again")
    for i, g in enumerate(data["groups"], 1):
        if not isinstance(g, dict) or set(g) != {"statement", "members"} or not str(g.get("statement") or "").strip() or not isinstance(g["members"], list):
            bad.append(f'group {i}: needs exactly "statement" and "members"')
            continue
        seen = []
        for m in g["members"]:
            if not isinstance(m, dict) or set(m) != {"note", "relation"}:
                bad.append(f'group {i}: every member needs exactly "note" and "relation"')
            elif m["note"] not in notes:
                bad.append(f'group {i}: there is no note {m["note"]}')
            elif m["relation"] not in FIELDS["relations"]:
                bad.append(f'group {i}: relation "{m["relation"]}", allowed are: {", ".join(FIELDS["relations"])}')
            else:
                seen.append(m["note"])
        if len({notes[n] for n in seen}) < 2:
            bad.append(f"group {i}: needs notes from at least two different dates")
        if len(seen) != len(set(seen)):
            bad.append(f"group {i}: a note is there twice")
    return bad


def check_summary(work, data):
    parts = re.split(r"^\[(E\d+)\] Issue of (.*)$", work.read_text(encoding="utf-8"), flags=re.M)
    items = {parts[i]: (parts[i + 1].strip(), parts[i + 2]) for i in range(1, len(parts), 3)}
    bad = []
    if not isinstance(data, dict) or set(data) != {"blocks", "follow_ups"} or not isinstance(data["blocks"], list) or data["follow_ups"] != []:
        return ['must be {"blocks": [ ... ], "follow_ups": []} and nothing else']
    if not 2 <= len(data["blocks"]) <= 8:
        bad.append(f"{len(data['blocks'])} blocks; three to six are right")
    for i, b in enumerate(data["blocks"], 1):
        if not isinstance(b, dict) or set(b) != {"kind", "text", "cites"}:
            bad.append(f'block {i}: needs exactly "kind", "text" and "cites"')
            continue
        if b["kind"] not in FIELDS["kinds"]:
            bad.append(f'block {i}: kind "{b["kind"]}", allowed are: {", ".join(FIELDS["kinds"])}')
        cites = [c for c in b["cites"] if c in items] if isinstance(b["cites"], list) else []
        if not cites or len(cites) != len(b["cites"]):
            bad.append(f"block {i}: cites must name items of this file, such as E3")
            continue
        if b["kind"] == "quote" and not any(plain(b["text"]) in plain(items[c][1]) for c in cites):
            bad.append(f"block {i}: the quotation is not word for word in the cited item")
        source = " ".join(f"{items[c][0].replace('-', ' ')} {items[c][1]}" for c in cites)
        for n in sorted(numbers(b["text"]) - numbers(source)):
            bad.append(f"block {i}: the figure {n:g} is not in the cited items")
    return bad


def main():
    wrong, missing, good = 0, [], 0
    tasks = [(w, HERE / "answers" / "letters" / f"{w.stem}.json", check_letters) for w in sorted((HERE / "work/letters").glob("*.txt"))]
    tasks += [(w, HERE / "answers" / "topics" / f"{w.stem}.json", check_groups if w.stem.endswith(".groups") else check_summary) for w in sorted((HERE / "work/topics").glob("*.txt"))]
    for work, answer, test in tasks:
        if only and only not in work.name:
            continue
        if not answer.exists():
            missing.append(str(answer.relative_to(HERE)))
            continue
        data, bad = load(answer)
        bad = bad or test(work, data)
        if bad:
            wrong += 1
            print(f"\nFIX {answer.relative_to(HERE)}")
            for line in bad[:25]:
                print("   -", line)
            if len(bad) > 25:
                print(f"   and {len(bad) - 25} more")
        else:
            good += 1
    print(f"\n{good} files are right, {wrong} need a correction, {len(missing)} are still missing" + (f". Next: {missing[0]}" if missing else "."))
    if not only and not wrong and not missing:
        print("ALL DONE. Now follow the last step in START-HERE.md.")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
