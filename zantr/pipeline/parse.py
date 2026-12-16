"""Stage 2b: turn one file into issues, pages, sections and passages, and save the pictures' positions."""

from __future__ import annotations

import html
import re
import sqlite3
from collections import Counter
from datetime import date
from pathlib import Path
from statistics import median
from urllib.parse import quote, unquote

from .. import db
from ..config import Settings
from ..evidence import locate
from ..taxonomy import is_index
from ..util import digest, dumps, loads, normalise, now, stable_id
from . import pages as loose
from . import review
from .dates import DateHit, choose_publication_date, date_from_name, find_dates
from .layout import Block, ParsedDocument, ParsedPage, unwrap
from .readers import figure_kind, read

MAX_WORDS = 200                                    # longer paragraphs are cut at sentence ends
_SENTENCE = re.compile(r"(?<=[.!?])(?:[\"'”’)\]])?\s+(?=[\"'“‘(\[]?[A-Z$\d])")
_PAGE_NUMBER = re.compile(r"^\W*(?:page\s*)?(\d{1,3})(?:\s*(?:of|/)\s*\d{1,3})?\W*$", re.I)
_ISSUE_NUMBER = re.compile(r"\b(?:issue|no\.?|number|#)\s*[:#]?\s*(\d{1,5})\b", re.I)


def parse_file(path: Path, fmt: str, headers: dict, language: str) -> list[ParsedDocument]:
    """Runs in a worker process; touches no database."""
    return read(path, fmt, headers=headers, language=language)


# ───────────────────────────── one file, several issues ─────────────────────────────

def _masthead(page: ParsedPage) -> str:
    return "\n".join(unwrap(b.text) for b in page.blocks[:14] if b.kind != "chart_label")[:1400]


_CHART_NAME = re.compile(r"(?P<symbol>[A-Za-z][\w.&$^]{0,9})[\s_]*-(?:500-)?(?P<m>\d{1,2})-(?P<d>\d{1,2})[a-z]?-?(?P<y>\d{2,4})[a-z]?\s*\.(?:gif|jpe?g|png)\s*$", re.I)
HIS_CHARTS = "https://chartpattern.com/Charts/"      # where a chart link without an address of its own points to


def chart_link(address: str) -> dict | None:
    """What the name of a linked chart says: "NVDA-05-15-01.gif" is NVDA, drawn on 15 May 2001."""
    name = unquote(html.unescape(address)).replace("\\", "/").rsplit("/", 1)[-1].strip()
    m = _CHART_NAME.search(name)
    if not m or re.search(r"banner|seminar|button|offer", name, re.I):
        return None
    year = int(m["y"]) + (2000 if len(m["y"]) == 2 else 0)
    try:
        drawn = date(year, int(m["m"]), int(m["d"])).isoformat() if 1990 < year < 2100 else None
    except ValueError:
        drawn = None
    clean = re.match(r"https?://(?:www\.)?([\w-]+(?:\.[\w-]+)+)\.?(/[^\s:]*)$", address.strip(), re.I)
    symbol = m["symbol"].upper().rstrip(".")
    return {"symbol": "SPX" if symbol in ("S&P", "SP") else symbol, "drawn_on": drawn, "url": f"https://{clean[1].lower()}{clean[2]}" if clean else HIS_CHARTS + quote(name)}


def _chart_dates(pages: list[ParsedPage], printed: list) -> list:
    """The day most of its charts were drawn on. Three charts or more that agree are as good as a date in the name."""
    drawn = Counter(c["drawn_on"] for p in pages for a, _ in p.links if (c := chart_link(a)) and c["drawn_on"])
    if not drawn or (best := drawn.most_common(1)[0])[1] < 3 or best[1] < 0.6 * sum(drawn.values()):
        return []
    weekday = next((m for h in printed if (m := re.match(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun)", h.text, re.I))), None)
    fits = date.fromisoformat(best[0]).strftime("%a").lower() == weekday[1].lower() if weekday else None
    return [DateHit(best[0], "day", f"{best[1]} chart names", 0, "charts", None, fits)]


def _dateline(page: ParsedPage) -> str:
    """Where a letter prints its own date: in a short line near the top, or at the very start of a paragraph. Dates inside running text are about other things."""
    out = []
    for b in page.blocks[:14]:
        if b.kind == "chart_label":
            continue
        flat = unwrap(b.text)
        out.append(flat if len(flat.split()) <= 14 else flat[:34] if re.match(r"\W*(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day|\d{1,2}[/. ]|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d)", flat) else "")
    return "\n".join(out)[:1400]


def split_issues(doc: ParsedDocument) -> list[list[ParsedPage]]:
    """A yearly bundle holds many issues. A page starts a new one only when the first page's own masthead line
    comes back together with a different, day-precise date."""
    if len(doc.pages) < 2:
        return [doc.pages]
    head = [normalise(re.sub(r"\d+", "#", unwrap(b.text))) for b in doc.pages[0].blocks[:3] if len(b.text.split()) <= 12]
    head = [h for h in head if len(h) >= 5]
    first = [d for d in find_dates(_masthead(doc.pages[0])) if d.precision == "day"]
    if not head or not first:
        return [doc.pages]
    groups, current = [[doc.pages[0]]], first[0].iso
    for page in doc.pages[1:]:
        top = normalise(re.sub(r"\d+", "#", _masthead(page)[:500]))
        days = [d for d in find_dates(_masthead(page)) if d.precision == "day"]
        if days and days[0].iso != current and any(h in top for h in head):
            groups.append([page])
            current = days[0].iso
        else:
            groups[-1].append(page)
    return groups


# ───────────────────────────── passages ─────────────────────────────

def _body_size(pages: list[ParsedPage]) -> float:
    sizes = [b.size for p in pages for b in p.blocks if b.size and b.kind is None for _ in range(max(1, len(b.text) // 40))]
    return median(sizes) if sizes else 0.0


def _is_heading(b: Block, text: str, body: float) -> bool:
    if b.kind == "heading":
        return len(text.split()) <= 30
    if b.kind is not None:
        return False
    n = len(text.split())
    letters = re.sub(r"[^A-Za-z]", "", text)
    if not 1 <= n <= 14 or len(letters) < 3:
        return False
    larger = body and b.size >= body * 1.15
    closed = text.rstrip().endswith((".", "!", "?", ",", ";"))
    return bool(larger and n <= 14) or ((b.bold or (letters.isupper() and n >= 2)) and not closed)


def _pieces(text: str) -> list[tuple[int, int]]:
    """Slices of a long paragraph, cut at sentence ends."""
    if len(text.split()) <= MAX_WORDS * 1.25:
        return [(0, len(text))]
    cuts = [0] + [m.end() for m in _SENTENCE.finditer(text)] + [len(text)]
    out, start = [], 0
    for i in range(1, len(cuts)):
        if len(text[start:cuts[i]].split()) >= MAX_WORDS * 0.75 and len(text[cuts[i]:].split()) >= 25:
            out.append((start, cuts[i]))
            start = cuts[i]
    out.append((start, len(text)))
    return [(a + len(text[a:b]) - len(text[a:b].lstrip()), a + len(text[a:b].rstrip())) for a, b in out if text[a:b].strip()]


def _flat(b: Block) -> str:
    return b.text if b.kind == "table" else unwrap(b.text)


def _printed_name(built: list[dict]) -> str | None:
    """The name at the very top of the first page, when it reads like a name and not like a sentence."""
    first = next((p["text"] for b in built[:1] for p in b["passages"] if p["kind"] in ("heading", "paragraph")), "")
    dates = find_dates(first)
    if dates and dates[0].text in first:
        first = first[:first.index(dates[0].text)]
    line = re.sub(r"\b(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day,?\s*$", "", first.split("\n")[0].strip(), flags=re.I).strip(" ,-\u2013\u2014|")
    if not 1 <= len(line.split()) <= 8 or line[-1] in ".!?:;":
        return None
    return line.title() if line.isupper() and len(line.split()) > 1 else line


def dates_in_path(path: str) -> list:
    """Dates in the name of a file, and in the nearest folder that has one."""
    hits = [h] if (h := date_from_name(Path(path.split("!/")[-1]).stem, where="filename")) else []
    return hits + next(([h] for part in reversed(Path(path.replace("!/", "/")).parts[:-1]) if (h := date_from_name(part, where="folder"))), [])


def _build(issue_id: str, pages: list[ParsedPage]) -> tuple[list[dict], list[dict], int, str | None]:
    """The text of each page, cut into passages. Returns (pages, sections, number of words, fingerprint of the text)."""
    body = _body_size(pages)
    built: list[dict] = []                          # pages with their text and passages
    sections: list[dict] = [{"id": stable_id("sec", issue_id, 0), "ordinal": 0, "title": None}]
    count = 0
    for number, page in enumerate(pages, start=1):
        text, passages, printed = "", [], None
        row_blocks: list[int | None] = []           # passage index of each block, for picture captions
        for i, block in enumerate(page.blocks):
            flat = _flat(block)
            edge = i in (0, len(page.blocks) - 1)
            if edge and (m := _PAGE_NUMBER.match(flat)):
                printed = m[1]
                row_blocks.append(None)
                continue
            if text:
                text += "\n\n"
            base = len(text)
            text += flat
            if block.kind in ("table", "chart_label", "caption", "list"):
                kind = block.kind
            elif _is_heading(block, flat, body):
                kind = "heading"
            elif body and block.size and block.size < body * 0.86 and re.match(r"\s*(\*|\d{1,2}[\s.)]|†)", flat) and i >= len(page.blocks) - 3:
                kind = "footnote"
            else:
                kind = "paragraph"
            if kind == "heading" and not (passages and passages[-1]["kind"] == "heading" and passages[-1]["block"] == i - 1 and len(flat.split()) <= 3):
                sections.append({"id": stable_id("sec", issue_id, len(sections)), "ordinal": len(sections), "title": flat[:200]})
            row_blocks.append(len(passages))
            for a, b in (_pieces(flat) if kind in ("paragraph", "list") else [(0, len(flat))]):
                piece = flat[a:b]
                passages.append({
                    "id": stable_id("pas", issue_id, number, count, digest(piece)), "ordinal": count, "kind": kind, "text": piece,
                    "char_start": base + a, "char_end": base + b, "bbox": dumps([round(v, 1) for v in block.bbox]) if block.bbox else None,
                    "word_count": len(piece.split()), "norm_hash": digest(normalise(piece))[:24], "section_id": sections[-1]["id"], "block": i,
                })
                count += 1
        built.append({"page": page, "number": number, "printed": printed, "text": text, "passages": passages, "row_blocks": row_blocks})

    words = sum(p["word_count"] for b in built for p in b["passages"] if p["kind"] != "chart_label")
    text_hash = digest(*[p["norm_hash"] for b in built for p in b["passages"] if p["kind"] != "chart_label"]) if words else None
    return built, sections, words, text_hash


def store_issue(conn: sqlite3.Connection, settings: Settings, file: dict, ordinal: int, pages: list[ParsedPage], doc: ParsedDocument, *, issue_id: str | None = None) -> str:
    """Write one issue. Re-running with the same content writes the same ids, so nothing doubles."""
    issue_id = issue_id or stable_id("iss", file["id"], ordinal)
    stamp = now()
    old = db.one(conn, "SELECT created_at, text_hash, status, edition_group FROM issue WHERE id=?", (issue_id,))
    flags: list[str] = []

    # Dates: masthead, then e-mail header, then file and folder names. File times are never consulted.
    hits = find_dates(_dateline(pages[0]), where="masthead") if pages else []
    hits += _chart_dates(pages, hits)
    if doc.headers.get("iso_date"):
        hits += find_dates(doc.headers["iso_date"], where="email_header")
    if doc.headers.get("heading_date"):
        hits += find_dates(doc.headers["heading_date"], where="heading")
    elif ordinal == 0 and file["format"] != "mbox":
        hits += dates_in_path(file["path"])
    chosen = choose_publication_date(hits)
    if chosen.iso is None:
        flags.append("date_unknown")
    elif chosen.precision != "day":
        flags.append("date_imprecise")
    if chosen.conflict:
        flags.append("date_conflict")
    if any("also possible" in n for n in chosen.notes):
        flags.append("date_order_assumed")
    if any("weekday" in n for n in chosen.notes):
        flags.append("weekday_mismatch")

    statuses = Counter(p.status for p in pages)
    readable = [p for p in pages if p.status in ("ok", "low_confidence")]
    if statuses["unreadable"]:
        flags.append("unreadable_pages")
    if statuses["low_confidence"]:
        flags.append("poor_scan")
    if any(not chart_link(a) and not re.search(r"banner|button|offer", a, re.I) for p in pages for a, _ in p.links):
        flags.append("pictures_missing")
    methods = {p.method for p in pages if p.method != "none"}
    confs = [(p.confidence, sum(len(b.text) for b in p.blocks)) for p in pages if p.confidence is not None]

    built, sections, words, text_hash = _build(issue_id, pages)
    title = doc.title if ordinal == 0 or file["format"] == "mbox" else None
    if not title:
        title = _printed_name(built)
    number_hit = _ISSUE_NUMBER.search(_dateline(pages[0])) if pages else None
    status = "unreadable" if not readable or (not words and not any(p.figures for p in pages)) else "parsed"
    same_text = old and old["text_hash"] == text_hash

    db.upsert(conn, "issue", {
        "id": issue_id, "file_id": file["id"], "ordinal": ordinal, "title": (title or "").strip()[:300] or None,
        "issue_number": number_hit[1] if number_hit else None,
        "publication_date": chosen.iso, "date_precision": chosen.precision, "date_basis": chosen.basis, "date_text": chosen.text,
        "date_candidates": dumps({"dates": chosen.candidates, "notes": chosen.notes}), "date_conflict": int(chosen.conflict),
        "page_count": len(pages), "word_count": words,
        "text_method": "mixed" if len(methods) > 1 else next(iter(methods), "none"),
        "ocr_confidence": round(sum(c * n for c, n in confs) / max(1, sum(n for _, n in confs)), 1) if confs else None,
        "text_hash": text_hash, "edition_group": old["edition_group"] if old else issue_id,
        "status": old["status"] if same_text and old["status"] in ("extracted", "partial") and status == "parsed" else status,
        "flags": dumps(flags), "created_at": old["created_at"] if old else stamp, "updated_at": stamp,
    })
    if not same_text or old is None or not db.scalar(conn, "SELECT COUNT(*) FROM page WHERE issue_id=?", (issue_id,)):
        _write_pages(conn, settings, issue_id, file, built, sections)
    _raise_reviews(conn, issue_id, file, chosen, statuses, pages)
    return issue_id


def _write_pages(conn: sqlite3.Connection, settings: Settings, issue_id: str, file: dict, built: list[dict], sections: list[dict]) -> None:
    cited = db.rows(conn, "SELECT c.* FROM citation c JOIN passage p ON p.id=c.passage_id WHERE p.issue_id=?", (issue_id,))
    conn.execute("DELETE FROM page WHERE issue_id=?", (issue_id,))          # cascades to passages, charts and their citations
    conn.execute("DELETE FROM section WHERE issue_id=?", (issue_id,))
    conn.execute("DELETE FROM shown_chart WHERE issue_id=?", (issue_id,))
    for s in sections:
        conn.execute("INSERT INTO section(id, issue_id, ordinal, title) VALUES (?,?,?,?)", (s["id"], issue_id, s["ordinal"], s["title"]))
    figure_no = shown = 0
    for b in built:
        page: ParsedPage = b["page"]
        page_id = stable_id("pag", issue_id, b["number"])
        conn.execute(
            "INSERT INTO page(id, issue_id, file_id, file_page, number, printed_number, width, height, text, text_method, ocr_confidence, status, note) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (page_id, issue_id, page.file_id or file["id"], page.file_page, b["number"], b["printed"], page.width, page.height, b["text"],
             page.method, page.confidence, page.status, page.note))
        conn.executemany(
            "INSERT INTO passage(id, issue_id, page_id, section_id, ordinal, kind, text, char_start, char_end, bbox, word_count, norm_hash) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [(p["id"], issue_id, page_id, p["section_id"], p["ordinal"], p["kind"], p["text"], p["char_start"], p["char_end"], p["bbox"],
              p["word_count"], p["norm_hash"]) for p in b["passages"]])
        for address, place in page.links:
            if c := chart_link(address):
                above = next((p["id"] for p in reversed(b["passages"]) if p["block"] < place), None)
                conn.execute("INSERT INTO shown_chart(id, issue_id, ordinal, passage_id, symbol, drawn_on, is_index, url) VALUES (?,?,?,?,?,?,?,?)",
                             (stable_id("shc", issue_id, shown), issue_id, shown, above, c["symbol"], c["drawn_on"], int(is_index(c["symbol"])), c["url"]))
                shown += 1
        for f in page.figures:
            chart_id = stable_id("cht", issue_id, figure_no)
            caption = _caption(f, page, b)
            stored = None
            if f.data:
                folder = settings.asset_dir / issue_id
                folder.mkdir(parents=True, exist_ok=True)
                name = f"{figure_no:03d}.{f.extension or 'png'}"
                (folder / name).write_bytes(f.data)
                stored = f"{issue_id}/{name}"
            caption_text = caption["text"] if caption else None
            conn.execute(
                "INSERT INTO chart_asset(id, issue_id, page_id, ordinal, bbox, width, height, sha256, kind, caption_id, label_text, stored_path) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (chart_id, issue_id, page_id, figure_no, dumps([round(v, 1) for v in f.bbox]) if f.bbox else None, f.width, f.height, f.sha256,
                 figure_kind(f.label_text, f"{caption_text or ''} {f.alt or ''}"), caption["id"] if caption else None, f.label_text, stored))
            figure_no += 1
    if cited:
        _reattach(conn, issue_id, file, cited)


def _reattach(conn: sqlite3.Connection, issue_id: str, file: dict, cited: list[dict]) -> None:
    """The page was read again and its passages changed. Every quote is looked up in the new text, where a letter that is
    now read correctly does not count as a difference, and the page's new wording is kept. A record whose quote is gone
    is held back for review rather than left pointing at nothing."""
    passages = db.rows(conn, "SELECT id, text FROM passage WHERE issue_id=? ORDER BY ordinal", (issue_id,))
    lost: set[str] = set()
    for c in cited:
        hit = locate(c["quote"], passages, None)
        if hit is None:
            lost.add(c["record_id"])
            continue
        db.upsert(conn, "citation", {**c, "passage_id": hit.passage_id, "quote": hit.text, "char_start": hit.start, "char_end": hit.end, "matched": c["matched"] if hit.matched == "exact" else hit.matched})
    for record_id in lost:
        if not db.scalar(conn, "SELECT COUNT(*) FROM citation WHERE record_id=?", (record_id,)):
            conn.execute("UPDATE record SET status='held', held_reason='the source page was read again and this quote is no longer in it' WHERE id=?", (record_id,))
            review.raise_item(conn, "quote", "medium", "record", record_id, f"A quote from {file['filename']} no longer matches the page text", key="lost")


def _caption(f, page: ParsedPage, built: dict) -> dict | None:
    """The short text right under a picture, else right above it."""
    passages = [p for p in built["passages"] if p["kind"] != "chart_label"]
    if f.bbox is None:
        if f.after_block is None:
            return None
        order = [f.after_block, f.after_block - 1]
        for i in order:
            hit = next((p for p in passages if p["block"] == i and p["word_count"] <= 45), None)
            if hit:
                return hit
        return None
    best, best_gap = None, 60.0 if page.height and page.height > 400 else 30.0
    for p in passages:
        box = loads(p["bbox"])
        if not box or p["word_count"] > 45 or min(box[2], f.bbox[2]) - max(box[0], f.bbox[0]) <= 0:
            continue
        below, above = box[1] - f.bbox[3], f.bbox[1] - box[3]
        gap = below if below >= -2 else above * 1.4 if above >= -2 else None
        if gap is not None and gap < best_gap:
            best, best_gap = p, gap
    return best


def _raise_reviews(conn: sqlite3.Connection, issue_id: str, file: dict, chosen, statuses: Counter, pages: list[ParsedPage]) -> None:
    review.clear(conn, "date", "issue", issue_id)
    review.clear(conn, "unreadable", "issue", issue_id)
    fixed = db.scalar(conn, "SELECT 1 FROM correction WHERE target_type='issue' AND target_id=? AND field='publication_date' AND undone_at IS NULL", (issue_id,))
    if not fixed:
        if chosen.iso is None:
            review.raise_item(conn, "date", "high", "issue", issue_id, f"No publication date found for {file['filename']}", key="unknown")
        elif chosen.conflict:
            review.raise_item(conn, "date", "high", "issue", issue_id, f"Dates disagree for {file['filename']}: " + "; ".join(chosen.notes), {"candidates": chosen.candidates}, key="conflict")
        elif any(not n.startswith("settled:") for n in chosen.notes):
            review.raise_item(conn, "date", "low", "issue", issue_id, f"Check the date of {file['filename']}: " + "; ".join(chosen.notes), {"candidates": chosen.candidates}, key="note")
    bad = [i for i, p in enumerate(pages, start=1) if p.status == "unreadable"]
    if bad:
        review.raise_item(conn, "unreadable", "high", "issue", issue_id,
                          f"{len(bad)} of {len(pages)} pages in {file['filename']} could not be read: page {', '.join(map(str, bad[:12]))}", {"pages": bad}, key="unreadable")
    if statuses["low_confidence"]:
        review.raise_item(conn, "unreadable", "medium", "issue", issue_id,
                          f"{statuses['low_confidence']} pages in {file['filename']} come from a poor scan; wording may be wrong", key="poor")


def store_file(conn: sqlite3.Connection, settings: Settings, file: dict, docs: list[ParsedDocument]) -> list[str]:
    """Save everything read from one file. Issues the file no longer contains are removed."""
    made: list[str] = []
    with db.transaction(conn):
        out = {r["text_hash"] for r in conn.execute("SELECT text_hash FROM left_out WHERE file_id=?", (file["id"],))}
        groups, skipped = [], 0
        for doc in docs:
            for group in split_issues(doc):
                if file["format"] in ("email", "mbox") and _only_a_wrapper(conn, file, group):
                    continue
                text = _build("", group)[3]
                if (text or "") in out:
                    skipped += 1
                else:
                    groups.append((group, doc, text))
        for n, issue_id in enumerate(_same_ids(conn, file, [g[2] for g in groups])):
            made.append(store_issue(conn, settings, file, n, groups[n][0], groups[n][1], issue_id=issue_id))
        for r in db.rows(conn, "SELECT id FROM issue WHERE file_id=?", (file["id"],)):
            if r["id"] not in made:
                conn.execute("DELETE FROM issue WHERE id=?", (r["id"],))
        pages = [p for d in docs for p in d.pages]
        status, reason = _outcome(pages)
        if status == "processed" and skipped:
            reason = "left out by you" if not made else f"{skipped} of {skipped + len(made)} documents left out by you"
        elif status == "processed" and not made:
            status, reason = "container", "the message only carries attachments"
        conn.execute("UPDATE source_file SET status=?, status_reason=?, page_count=? WHERE id=?", (status, reason, len(pages), file["id"]))
    return made


def _outcome(pages: list[ParsedPage]) -> tuple[str, str | None]:
    bad = sum(p.status == "unreadable" for p in pages)
    if not pages or bad == len(pages) or all(p.status == "blank" for p in pages):
        return "failed", next((p.note for p in pages if p.note), "no readable page")
    return ("partial", f"{bad} of {len(pages)} pages unreadable") if bad else ("processed", None)


def _same_ids(conn: sqlite3.Connection, file: dict, texts: list[str | None]) -> list[str]:
    """A file can hold many letters, and a newer copy of it can hold them in another order. A letter with the same text keeps
    its id, and with it everything read from it."""
    known = {r["text_hash"]: r["id"] for r in conn.execute("SELECT id, text_hash FROM issue WHERE file_id=? AND text_hash IS NOT NULL ORDER BY ordinal DESC", (file["id"],))}
    ids: list[str | None] = []
    for text in texts:
        ids.append(known.pop(text, None) if text else None)
    used = {i for i in ids if i}
    for n, text in enumerate(texts):
        if ids[n] is None:
            fresh = stable_id("iss", file["id"], n)
            if fresh in used or fresh in known.values() and len(texts) > 1:          # another letter has this place, or had it before
                fresh = stable_id("iss", file["id"], text or f"no text {n}")
            used.add(fresh)
            ids[n] = fresh
    conn.execute("UPDATE issue SET ordinal=-1-ordinal WHERE file_id=? AND ordinal >= 0", (file["id"],))        # makes room for the new order
    return ids


def store_pages(conn: sqlite3.Connection, settings: Settings, files: list[dict], docs: dict[str, list[ParsedDocument]]) -> list[str]:
    """Save pictures of single pages. Those that belong to one letter become one issue, kept under its first page."""
    pages: list[ParsedPage] = []
    for f in files:
        for doc in docs[f["id"]]:
            for page in doc.pages:
                page.file_id = f["id"]
                pages.append(page)
    groups = loose.letters(files, pages)
    if groups is None:
        return [i for f in files for i in store_file(conn, settings, f, docs[f["id"]])]
    by_id = {f["id"]: f for f in files}
    made: list[str] = []
    with db.transaction(conn):
        place: dict[str, str | None] = {}
        for group in groups:
            first = by_id[group[0].file_id]
            for n, f in enumerate(dict.fromkeys(p.file_id for p in group)):
                place[f] = f"page {n + 1} of the letter that begins with {first['filename']}" if n else None
            if conn.execute("SELECT 1 FROM left_out WHERE file_id=? AND text_hash=?", (first["id"], _build("", group)[3] or "")).fetchone():
                place.update({p.file_id: "left out by you" for p in group})
                continue
            made.append(store_issue(conn, settings, first, 0, group, ParsedDocument(group)))
        for f in files:
            conn.execute(f"DELETE FROM issue WHERE file_id=? AND id NOT IN ({','.join('?' * len(made))})", (f["id"], *made))
            own = [p for p in pages if p.file_id == f["id"]]
            status, reason = _outcome(own)
            conn.execute("UPDATE source_file SET status=?, status_reason=?, page_count=? WHERE id=?", (status, reason or place.get(f["id"]), len(own), f["id"]))
    return made


def _only_a_wrapper(conn: sqlite3.Connection, file: dict, pages: list[ParsedPage]) -> bool:
    """A covering e-mail ("newsletter attached") is not an issue of its own."""
    words = sum(len(b.text.split()) for p in pages for b in p.blocks)
    return words < 60 and bool(db.scalar(conn, "SELECT COUNT(*) FROM source_file WHERE container_id=?", (file["id"],)))
