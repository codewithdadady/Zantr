"""Stage 1: find every supplied file and account for it.

Originals are only ever read. Containers (zip, e-mail attachments) are unpacked into the data folder and every
member gets its own row, so nothing inside them disappears from the count.

A row follows the content of its file, not the name. Whatever was read from a letter, and every correction made to it,
stays when the file is renamed, moved, taken out of a ZIP file or replaced by its own exact copy.
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import mailbox
import os
import shutil
import sqlite3
import zipfile
from collections import Counter, defaultdict, deque
from collections.abc import Callable
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from pathlib import Path, PurePosixPath

from .. import db
from ..config import Settings
from ..util import dumps, loads, now, stable_id
from .dates import date_from_name

Log = Callable[..., None]

EXTENSIONS = {
    ".pdf": "pdf", ".txt": "text", ".text": "text", ".md": "text", ".asc": "text",
    ".htm": "html", ".html": "html", ".xhtml": "html", ".eml": "email", ".mbox": "mbox",
    ".docx": "docx", ".doc": "doc", ".rtf": "rtf", ".zip": "zip",
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".gif": "image", ".tif": "image", ".tiff": "image",
    ".webp": "image", ".bmp": "image", ".heic": "image",
}
READABLE = {"pdf", "text", "html", "email", "mbox", "docx", "doc", "rtf", "image"}
SYSTEM_FILES = {".ds_store", "thumbs.db", "desktop.ini", ".localized"}
MAX_UNPACKED = 20 * 1024**3
MAX_DEPTH = 3


def sniff(path: Path) -> str:
    """Format from the first bytes, falling back to the extension. A mislabelled PDF is still a PDF."""
    with path.open("rb") as fh:
        head = fh.read(2048)
    ext = path.suffix.lower()
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith((b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"II*\x00", b"MM\x00*", b"BM")) or head[8:12] == b"WEBP":
        return "image"
    if head[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1"):
        return "image"
    if head.startswith(b"PK\x03\x04"):
        return "docx" if ext == ".docx" else "zip" if ext in (".zip", "") else EXTENSIONS.get(ext, "unknown")
    if head.startswith(b"{\\rtf"):
        return "rtf"
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return "doc" if ext in (".doc", "") else "unknown"
    if head.startswith(b"From ") and ext in (".mbox", ""):
        return "mbox"
    if b"%PDF-" in head[:1024] and ext in (".pdf", ""):      # some PDF files start with stray bytes; a ZIP file that holds one is none
        return "pdf"
    guess = EXTENSIONS.get(ext)
    if guess in ("text", None):
        low = head.lstrip().lower()
        if low.startswith((b"<!doctype html", b"<html", b"<head", b"<body")):
            return "html"
        if guess is None and head and b"\x00" not in head and ext in ("", ".nws", ".msg.txt"):
            return "text"
    return guess or "unknown"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def file_path(settings: Settings, row: dict) -> Path:
    """Where the bytes of a source_file row live: in the archive, or unpacked from a container."""
    if row["container_id"]:
        return settings.data_dir / "unpacked" / row["container_id"] / row["path"].split("!/")[-1]
    return settings.archive_dir / row["path"]


def _scan(root: Path) -> tuple[list[Path], Counter]:
    found, ignored = [], Counter()
    for folder, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith((".", "__MACOSX")))
        for name in sorted(names):
            path = Path(folder) / name
            if name.lower() in SYSTEM_FILES or name.startswith(("._", ".")):
                ignored["operating-system file"] += 1
            elif path.is_symlink():
                ignored["shortcut (link) to another file"] += 1
            else:
                found.append(path)
    return found, ignored


def _email_headers(msg: EmailMessage) -> dict:
    out = {}
    for key in ("date", "subject", "from"):
        value = msg.get(key)
        if value:
            out[key] = str(value).strip()
    if "date" in out:
        try:
            out["iso_date"] = parsedate_to_datetime(out["date"]).date().isoformat()
        except (TypeError, ValueError):
            pass
    return out


def _safe_member(name: str) -> str | None:
    p = PurePosixPath(name.replace("\\", "/"))
    if p.is_absolute() or ".." in p.parts or not p.name:
        return None
    if p.name.lower() in SYSTEM_FILES or p.name.startswith("._") or "__MACOSX" in p.parts:
        return None
    return str(p)


def _unpack(settings: Settings, row: dict, source: Path, log: Log) -> list[tuple[str, Path, dict]]:
    """Copy container members into the data folder. Returns (member path, file on disk, headers)."""
    target = settings.data_dir / "unpacked" / row["id"]
    manifest = target.with_suffix(".json")
    if manifest.exists():
        saved = loads(manifest.read_text(encoding="utf-8"), {})
        if saved.get("sha256") == row["sha256"] and all((target / n).exists() for n, _ in saved["members"]):
            return [(n, target / n, h) for n, h in saved["members"]]
    if target.exists():
        shutil.rmtree(target)
    members = _unpack_fresh(settings, row, source, target, log)
    target.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(dumps({"sha256": row["sha256"], "members": [[n, h] for n, _, h in members]}), encoding="utf-8")
    return members


def _unpack_fresh(settings: Settings, row: dict, source: Path, target: Path, log: Log) -> list[tuple[str, Path, dict]]:
    members: list[tuple[str, Path, dict]] = []
    if row["format"] == "zip":
        with zipfile.ZipFile(source) as z:
            total = sum(i.file_size for i in z.infolist())
            if total > MAX_UNPACKED:
                raise ValueError(f"unpacked size {total / 1024**3:.1f} GB is over the {MAX_UNPACKED // 1024**3} GB limit")
            if shutil.disk_usage(settings.data_dir).free < total * 1.1:
                raise ValueError(f"not enough free disk space to unpack {total / 1024**3:.1f} GB")
            for info in z.infolist():
                if info.is_dir():
                    continue
                name = _safe_member(info.filename)
                if name is None:
                    log("info", "inventory", row["id"], f"Skipped a system or unsafe path inside {row['path']}", member=info.filename)
                    continue
                out = target / name
                out.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, out.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                members.append((name, out, {}))
        return members
    messages = [email.message_from_bytes(source.read_bytes(), policy=email.policy.default)] if row["format"] == "email" else [
        email.message_from_bytes(m.as_bytes(), policy=email.policy.default) for m in mailbox.mbox(source, create=False)]
    for index, msg in enumerate(messages):
        headers = _email_headers(msg)
        for part_no, part in enumerate(msg.iter_attachments()):
            name = _safe_member(part.get_filename() or "")
            if not name or EXTENSIONS.get(Path(name).suffix.lower()) not in {"pdf", "docx", "doc", "rtf", "html", "text", "zip"}:
                continue                      # inline pictures belong to the message itself and are read with it
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            member = f"{index + 1:05d}-{part_no}-{Path(name).name}"
            out = target / member
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(payload)
            members.append((member, out, headers))
    return members


def _modified(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _files(settings: Settings, known: dict[str, dict], log: Log) -> tuple[dict[str, Path], Counter]:
    """The files in the archive folder. An unplugged disk must not look like a deleted archive."""
    root = settings.archive_dir
    had = sum(1 for r in known.values() if not r["container_id"] and r["status"] != "missing")
    try:
        if not had:
            root.mkdir(parents=True, exist_ok=True)
        paths, ignored = _scan(root) if root.is_dir() else ([], Counter())
    except OSError as exc:
        raise SystemExit(f"The archive folder {root} cannot be opened: {exc.strerror}") from None
    if had and not paths:
        message = f"The archive folder {root} is empty or cannot be reached, but {had} files were there before. Is the disk connected? Nothing was changed."
        log("error", "inventory", None, message)
        raise SystemExit(message)
    return {p.relative_to(root).as_posix(): p for p in paths}, ignored


def _place(conn: sqlite3.Connection, row: dict, rel: str, container: str | None) -> None:
    """Give a row the place where its content is now. What lies inside a ZIP file moves with it."""
    conn.execute("UPDATE source_file SET path=?, filename=?, container_id=? WHERE id=?", (rel, PurePosixPath(rel.split("!/")[-1]).name, container, row["id"]))
    inside = f"{row['path']}!/"
    conn.execute("UPDATE source_file SET path=? || substr(path, ?) WHERE substr(path, 1, ?)=?", (f"{rel}!/", len(inside) + 1, len(inside), inside))


def _follow(conn: sqlite3.Connection, known: dict[str, dict], digests: dict[str, str], log: Log) -> tuple[int, dict[str, list[dict]]]:
    """Match rows to the files that hold their content now. Returns how many moved, and the rows whose content was not found."""
    used = {r["file_id"] for r in conn.execute("SELECT DISTINCT file_id FROM issue")}
    free: dict[str, list[str]] = defaultdict(list)          # content -> places that hold it and that nothing was read from
    for rel, digest in sorted(digests.items()):
        r = known.get(rel)
        if r is None or r["sha256"] != digest or r["status"] == "duplicate":
            free[digest].append(rel)
    homeless = []
    for r in known.values():
        outer = r["path"].split("!/")[0]                    # the file itself, or the ZIP file it lies in
        if r["status"] != "duplicate" and (outer not in digests or outer in known and known[outer]["sha256"] != digests[outer]):
            homeless.append(r)
    homeless.sort(key=lambda r: (r["id"] not in used, r["path"]))
    moves = []
    for r in homeless:
        if places := free.get(r["sha256"]):                 # under its own name if possible, and rather in a new place than in that of a copy
            best = min(places, key=lambda p: (PurePosixPath(p).name != r["filename"], p in known, p))
            places.remove(best)
            moves.append((r, best))
    moving = {r["id"] for r, _ in moves}
    held = {r["sha256"] for r in known.values() if r["status"] != "duplicate"}
    for r in homeless:                                      # overwritten by a copy of another letter: that is no new version of this one
        if r["id"] not in moving and r["id"] in used and digests.get(r["path"]) in held:
            _place(conn, r, f"{r['path']} (earlier contents, {r['sha256'][:8]})", None)
    for n, (r, _) in enumerate(moves):                      # two files can have swapped names, so all step aside first
        _place(conn, r, f"moving/{n}", None)
    for n, (r, rel) in enumerate(moves):
        there = known.get(rel)
        if there and there["id"] not in moving:
            if there["status"] == "duplicate":
                conn.execute("DELETE FROM source_file WHERE id=?", (there["id"],))          # the copy becomes the file itself
            else:
                _place(conn, there, f"{rel} (earlier contents, {there['sha256'][:8]})", None)
        _place(conn, {**r, "path": f"moving/{n}"}, rel, None)
        log("info", "inventory", r["id"], f"{r['path']} is gone, its exact copy {rel} takes its place" if there and there["status"] == "duplicate" else f"Moved: {r['path']} is now {rel}")
    lost: dict[str, list[dict]] = defaultdict(list)
    for r in homeless:
        if r["id"] not in moving and r["path"].split("!/")[0] not in digests:
            lost[r["sha256"]].append(r)
    return len(moves), lost


def _before(conn: sqlite3.Connection, file_id: str) -> str | None:
    """What a file was before it went missing, judged by what is still stored of it."""
    pages, bad = conn.execute("SELECT COUNT(*), COALESCE(SUM(status='unreadable'),0) FROM page WHERE file_id=?", (file_id,)).fetchone()
    return None if not pages or pages == bad else "partial" if bad else "processed"


def run(conn: sqlite3.Connection, settings: Settings, log: Log) -> dict:
    stamp = now()
    known = {r["path"]: r for r in db.rows(conn, "SELECT * FROM source_file")}
    paths, ignored = _files(settings, known, log)
    digests = {rel: r["sha256"] if (r := known.get(rel)) and (r["size_bytes"], r["modified_at"]) == (p.stat().st_size, _modified(p)) else sha256(p) for rel, p in paths.items()}
    counts: Counter = Counter(found=len(paths), ignored=sum(ignored.values()))
    seen: set[str] = set()
    queue: deque[tuple[str, Path, str | None, dict, int]] = deque((rel, p, None, {}, 0) for rel, p in paths.items())

    with db.transaction(conn):
        counts["moved"], lost = _follow(conn, known, digests, log)
        known = {r["path"]: r for r in db.rows(conn, "SELECT * FROM source_file")}
        ids = {r["id"] for r in known.values()}
        while queue:
            rel, path, container, headers, depth = queue.popleft()
            size, modified, old = path.stat().st_size, _modified(path), known.get(rel)
            digest = digests[rel] if container is None else old["sha256"] if old and (old["size_bytes"], old["modified_at"]) == (size, modified) else sha256(path)
            if lost.get(digest) and (old is None or old["status"] == "duplicate"):      # what was read from it is now found inside a container
                if old:
                    conn.execute("DELETE FROM source_file WHERE id=?", (old["id"],))
                    ids.discard(old["id"])
                old = lost[digest].pop(0)
                _place(conn, old, rel, container)
                log("info", "inventory", old["id"], f"Moved: {old['path']} is now {rel}")
                counts["moved"] += 1
            fid = old["id"] if old else stable_id("file", rel)
            if old is None and fid in ids:                  # the name once belonged to another file
                fid = stable_id("file", rel, digest)
            ids.add(fid)
            seen.add(fid)
            fmt = sniff(path)
            if old and old["sha256"] != digest:
                counts["changed"] += 1
                log("info", "inventory", fid, f"Contents changed since the last run: {rel}")
            elif not old:
                counts["new"] += 1
            status, reason = "inventoried", None
            keep = bool(old) and old["sha256"] == digest
            if keep and old["status"] == "missing":
                status = _before(conn, fid) or status
            elif keep:
                status, reason = old["status"], old["status_reason"]
            if fmt not in READABLE and fmt != "zip":
                status, reason = "unsupported", f"no reader for {path.suffix or 'files without an extension'}"
            if size == 0:
                status, reason = "failed", "the file is empty"
            if status == "inventoried":                     # whatever is listed as "to read" is read
                conn.execute("DELETE FROM checkpoint WHERE stage='parse' AND unit_id=?", (fid,))
            db.upsert(conn, "source_file", {
                "id": fid, "path": rel, "filename": path.name, "container_id": container, "format": fmt,
                "size_bytes": size, "modified_at": modified, "sha256": digest,
                "headers": dumps(headers) if headers else (old["headers"] if old else "{}"),
                "page_count": old["page_count"] if keep else None, "status": status, "status_reason": reason,
                "duplicate_of": old["duplicate_of"] if keep else None,
                "first_seen_at": old["first_seen_at"] if old else stamp, "last_seen_at": stamp,
            })
            if fmt in ("zip", "email", "mbox") and size and depth < MAX_DEPTH:
                row = db.one(conn, "SELECT * FROM source_file WHERE id=?", (fid,))
                try:
                    members = _unpack(settings, row, path, log)
                except (zipfile.BadZipFile, ValueError, OSError, RuntimeError) as exc:
                    conn.execute("UPDATE source_file SET status='failed', status_reason=? WHERE id=?", (f"could not unpack: {exc}", fid))
                    log("error", "inventory", fid, f"Could not unpack {rel}", error=str(exc))
                    continue
                if fmt == "zip":
                    conn.execute("UPDATE source_file SET status='container', status_reason=? WHERE id=?", (f"holds {len(members)} files", fid))
                for name, out, member_headers in members:
                    queue.append((f"{rel}!/{name}", out, fid, member_headers, depth + 1))
        # Files that were here before and are not now. Their extracted material stays; the gap is shown.
        for r in db.rows(conn, "SELECT id, path FROM source_file WHERE status != 'missing'"):
            if r["id"] not in seen:
                conn.execute("UPDATE source_file SET status='missing', status_reason='no longer in the archive folder' WHERE id=?", (r["id"],))
                log("warn", "inventory", r["id"], f"Missing: {r['path']} was here on an earlier run")
        _mark_duplicates(conn, log)

    for r in db.rows(conn, "SELECT status, COUNT(*) n FROM source_file GROUP BY status"):
        counts[f"status_{r['status']}"] = r["n"]
    for reason, n in ignored.items():
        log("info", "inventory", None, f"Left out {n} {reason}{'s' if n != 1 else ''}")
    return dict(counts)


def _by_date(group: list[dict]) -> list[list[dict]]:
    """The same bytes saved under two dates are no plain copies: one of the two dates has lost its letter. Each is kept and read, and
    the dates inside the letter settle which is right."""
    dated: dict[str, list[dict]] = defaultdict(list)
    loose = []
    for r in group:
        hit = date_from_name(PurePosixPath(r["path"].split("!/")[-1]).stem)
        if hit and hit.precision == "day":
            dated[hit.iso].append(r)
        else:
            loose.append(r)
    if not dated:
        return [loose]
    dated[min(dated)] += loose
    return list(dated.values())


def _mark_duplicates(conn: sqlite3.Connection, log: Log) -> None:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in db.rows(conn, "SELECT * FROM source_file WHERE status NOT IN ('missing','container','unsupported') AND size_bytes > 0"):
        groups[r["sha256"]].append(r)
    for group in [g for whole in groups.values() for g in _by_date(whole)]:
        # The copy that is already in use stays the original; otherwise the shortest, then first, path.
        # Keep the copy that was already read, then one with a date in its name, then the first one found.
        group.sort(key=lambda r: (r["status"] == "duplicate", r["status"] not in ("processed", "partial"), not date_from_name(r["path"]), r["first_seen_at"], len(r["path"]), r["path"]))
        first = group[0]
        if first["status"] == "duplicate":            # its original changed: this copy is now the only one of its kind
            conn.execute("UPDATE source_file SET status='inventoried', status_reason=NULL, duplicate_of=NULL WHERE id=?", (first["id"],))
        for r in group[1:]:
            if r["status"] != "duplicate" or r["duplicate_of"] != first["id"]:
                conn.execute("UPDATE source_file SET status='duplicate', duplicate_of=?, status_reason=? WHERE id=?",
                             (first["id"], f"same bytes as {first['path']}", r["id"]))
                conn.execute("DELETE FROM issue WHERE file_id=?", (r["id"],))
                log("info", "inventory", r["id"], f"Exact copy: {r['path']} matches {first['path']}")


def header_date(row: dict) -> str | None:
    return (loads(row["headers"], {}) or {}).get("iso_date")
