"""What people do to a folder full of letters: rename, move, unpack, lose and restore files. Nothing that was read may be lost or read twice."""

import shutil
import zipfile

import pytest

from zantr import db, fixtures
from zantr.pipeline import corrections, inventory, runner
from zantr.util import loads

from .helpers import open_db, workspace

LETTERS = ["2001/sample-letter-2001-01-07.pdf", "2001/sample-letter-2001-04-01.pdf"]


class Folder:
    def __init__(self, root, only=14):
        self.settings = workspace(root / "data", root / "letters")
        fixtures.build(self.settings, only=only)
        self.dir = self.settings.archive_dir
        self.conn = open_db(self.settings)
        self.process()

    def process(self):
        runner.process(self.conn, self.settings)
        self.conn.execute("PRAGMA foreign_key_check")
        return self

    def look(self):
        """Everything that was read, and how often the AI was asked."""
        c = self.conn
        return {"records": sorted(tuple(r) for r in c.execute("SELECT id, status, verification, issue_id FROM record")), "trades": sorted(tuple(r) for r in c.execute("SELECT id, symbol, outcome FROM episode")),
                "issues": sorted(tuple(r) for r in c.execute("SELECT id, publication_date, status, edition_group FROM issue")), "asked": db.scalar(c, "SELECT COUNT(*) FROM extraction"),
                "questions": sorted(r[0] for r in c.execute("SELECT id FROM review_item WHERE status='open'"))}

    def files(self):
        return {r["path"]: r["status"] for r in self.conn.execute("SELECT path, status FROM source_file")}

    def read_files(self):
        """How many files the last run read again. The damaged one is tried every time."""
        return -1 + loads(db.scalar(self.conn, "SELECT counts FROM run ORDER BY started_at DESC, rowid DESC LIMIT 1"), {})["stages"]["parse"]["counts"]["files_to_read"]


@pytest.fixture
def folder(tmp_path):
    f = Folder(tmp_path)
    rid = db.scalar(f.conn, "SELECT r.id FROM record r JOIN issue i ON i.id=r.issue_id JOIN source_file s ON s.id=i.file_id WHERE s.path=? AND r.type='note' AND r.status='active'", (LETTERS[0],))
    corrections.make(f.conn, "record", rid, "statement", "corrected by the test", "so that a loss would show")
    f.process()
    f.corrected = rid
    return f


def same(f, before):
    assert f.look() == before
    assert db.one(f.conn, "SELECT n.statement, r.verification FROM note n JOIN record r ON r.id=n.record_id WHERE r.id=?", (f.corrected,)) == {"statement": "corrected by the test", "verification": "person_verified"}


def test_a_renamed_or_moved_file_keeps_everything(folder):
    before = folder.look()
    (folder.dir / "elsewhere").mkdir()
    (folder.dir / LETTERS[0]).rename(folder.dir / "elsewhere" / "sample-letter-2001-01-07.pdf")
    folder.process()
    same(folder, before)
    assert folder.read_files() == 0 and "missing" not in folder.files().values()


def test_losing_one_of_two_copies_loses_nothing(folder):
    before, copy = folder.look(), "copy of a letter.pdf"
    assert folder.files()[copy] == "duplicate" and folder.files()[LETTERS[0]] == "processed"
    kept = (folder.dir / LETTERS[0]).read_bytes()
    (folder.dir / LETTERS[0]).unlink()
    folder.process()
    same(folder, before)
    assert folder.files()[copy] == "processed" and "missing" not in folder.files().values()
    (folder.dir / LETTERS[0]).write_bytes(kept)                       # and it comes back
    folder.process()
    same(folder, before)
    assert sorted((folder.files()[copy], folder.files()[LETTERS[0]])) == ["duplicate", "processed"]


def test_a_file_that_was_away_for_a_while(folder):
    before, kept = folder.look(), (folder.dir / LETTERS[1]).read_bytes()
    (folder.dir / LETTERS[1]).unlink()
    folder.process()
    same(folder, before)
    assert folder.files()[LETTERS[1]] == "missing"
    (folder.dir / LETTERS[1]).write_bytes(kept)
    folder.process()
    same(folder, before)
    assert folder.files()[LETTERS[1]] == "processed" and folder.read_files() == 0


def test_two_files_that_swap_names(folder):
    before = folder.look()
    a, b, aside = folder.dir / LETTERS[0], folder.dir / LETTERS[1], folder.dir / "x"
    a.rename(aside), b.rename(a), aside.rename(b)
    folder.process()
    read = {r["path"]: r["d"] for r in folder.conn.execute("SELECT s.path, i.publication_date d FROM source_file s JOIN issue i ON i.file_id=s.id")}
    assert read[LETTERS[1]] == "2001-01-07" and read[LETTERS[0]] == "2001-04-01"          # the masthead decides, not the new name
    assert folder.look()["records"] == before["records"] and folder.look()["asked"] == before["asked"]


def test_a_new_letter_takes_the_name_of_a_renamed_one(folder):
    before = folder.look()
    (folder.dir / LETTERS[1]).rename(folder.dir / "2001" / "first-april.pdf")
    (folder.dir / LETTERS[1]).write_bytes((folder.dir / LETTERS[1].replace("04-01", "05-13")).read_bytes() if (folder.dir / LETTERS[1].replace("04-01", "05-13")).exists() else b"%PDF-1.4 broken")
    folder.process()
    assert [r for r in folder.look()["records"] if r not in before["records"]] == [] and len(folder.look()["records"]) == len(before["records"])
    assert folder.files()["2001/first-april.pdf"] == "processed"


def test_zip_files_can_be_unpacked_packed_and_renamed(folder):
    before, box = folder.look(), next(folder.dir.glob("*.zip"))
    inside = [p for p in folder.files() if p.startswith(f"{box.name}!/")]
    assert inside
    box.rename(folder.dir / "renamed.zip")
    folder.process()
    same(folder, before)
    with zipfile.ZipFile(folder.dir / "renamed.zip") as z:           # unpacked by hand, the ZIP file thrown away
        z.extractall(folder.dir / "unpacked")
    (folder.dir / "renamed.zip").unlink()
    folder.process()
    same(folder, before)
    assert folder.files()["renamed.zip"] == "missing" and all(folder.files()["unpacked/" + p.split("!/")[1]] in ("processed", "duplicate") for p in inside)
    with zipfile.ZipFile(folder.dir / "packed again.zip", "w") as z:
        for p in sorted((folder.dir / "unpacked").rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(folder.dir / "unpacked"))
    shutil.rmtree(folder.dir / "unpacked")
    folder.process()
    same(folder, before)


def test_the_only_copy_left_is_inside_a_zip_file(folder):
    before = folder.look()
    with zipfile.ZipFile(folder.dir / "backup.zip", "w") as z:
        z.write(folder.dir / LETTERS[1], "letter.pdf")
    folder.process()
    same(folder, before)
    (folder.dir / LETTERS[1]).unlink()
    folder.process()
    same(folder, before)
    assert folder.files()["backup.zip!/letter.pdf"] == "processed"


def test_an_unplugged_disk_is_not_a_deleted_archive(folder):
    before = folder.look()
    away = folder.dir.rename(folder.dir.with_name("unplugged"))
    with pytest.raises(SystemExit, match="Is the disk connected"):
        folder.process()
    folder.dir.mkdir()                                                # or an empty folder is left behind
    with pytest.raises(SystemExit, match="Nothing was changed"):
        folder.process()
    folder.dir.rmdir()
    away.rename(folder.dir)
    folder.process()
    same(folder, before)


def test_a_letter_overwritten_with_another_one_stays_in_the_archive(folder):
    before = folder.look()
    shutil.copy(folder.dir / LETTERS[1], folder.dir / LETTERS[0])     # the copy of the first letter is still there under its other name
    (folder.dir / "copy of a letter.pdf").unlink()                    # and now it is not
    folder.process()
    now = folder.look()
    assert now["records"] == before["records"] and now["asked"] == before["asked"]
    # The overwritten file carries another date in its name than its contents. It is read on its own, and the date inside shows that it is a copy.
    assert folder.files()[LETTERS[0]] == "processed" and [s for p, s in folder.files().items() if "earlier contents" in p] == ["missing"]
    assert {i[3] for i in now["issues"]} == {i[3] for i in before["issues"]}          # and counts once


def test_a_date_in_a_new_name_counts(folder):
    undated = db.one(folder.conn, "SELECT i.id, s.path FROM issue i JOIN source_file s ON s.id=i.file_id WHERE i.publication_date IS NULL")
    asked = folder.look()["asked"]
    (folder.dir / undated["path"]).rename(folder.dir / "2003-08-03 letter.txt")
    folder.process()
    assert db.scalar(folder.conn, "SELECT publication_date FROM issue WHERE id=?", (undated["id"],)) == "2003-08-03"
    assert folder.look()["asked"] > asked                             # "last Friday" means something now, so it is read once more


def _as_text(f, path, name):
    """The same letter again in another format."""
    text = "\n\n".join(r["text"] for r in f.conn.execute("SELECT p.text FROM passage p JOIN issue i ON i.id=p.issue_id JOIN source_file s ON s.id=i.file_id WHERE s.path=? ORDER BY p.ordinal", (path,)))
    (f.dir / name).write_text(text, encoding="utf-8")


def test_a_second_format_is_neither_read_again_nor_counted(folder):
    before = folder.look()
    for n in range(4):                                                # whichever id the new file gets
        _as_text(folder, LETTERS[1], f"2001-04-01 again {n}.txt")
    folder.process()
    now = folder.look()
    assert now["asked"] == before["asked"] and now["records"] == before["records"] and now["trades"] == before["trades"]
    assert len({i[3] for i in now["issues"]}) == len({i[3] for i in before["issues"]})


def test_two_issues_found_to_be_one_count_once_and_can_be_separated(folder):
    """Both were read already. What was read from the second one is set aside, and comes back."""
    a, b = (db.scalar(folder.conn, "SELECT i.id FROM issue i JOIN source_file s ON s.id=i.file_id WHERE s.path=?", (p,)) for p in LETTERS)
    active = lambda: {r["issue_id"] for r in folder.conn.execute("SELECT DISTINCT issue_id FROM record WHERE status='active'")}        # noqa: E731
    before = folder.look()
    pair = dict(zip(("issue_a", "issue_b"), sorted((a, b)), strict=True))
    db.upsert(folder.conn, "copy_decision", {**pair, "decision": "same_edition", "decided_at": ""}, key=("issue_a", "issue_b"))
    folder.process()
    assert a in active() and b not in active()                        # the one with the correction counts
    assert len({i[3] for i in folder.look()["issues"]}) == len({i[3] for i in before["issues"]}) - 1
    folder.conn.execute("DELETE FROM copy_decision")
    folder.process()
    same(folder, before)


def test_decisions_fit_an_archive_whose_files_have_other_names(folder, tmp_path):
    saved = corrections.export(folder.conn)
    there = workspace(tmp_path / "there", tmp_path / "other letters")
    there.archive_dir.mkdir()
    (there.data_dir / "answers").mkdir(parents=True)
    letters = sorted(p for p in folder.dir.rglob("*") if p.is_file())
    for n, p in enumerate(letters):
        shutil.copy(p, there.archive_dir / f"{n:03d}{p.suffix}")      # nothing is left of the old names
        for name in {q.stem for q in letters if q.read_bytes() == p.read_bytes()}:           # the stand-in for the AI answers by file name
            for x in (folder.settings.data_dir / "answers").glob(f"{name}.*.json"):
                shutil.copy(x, there.data_dir / "answers" / x.name.replace(name, f"{n:03d}", 1))
    new = open_db(there)
    corrections.restore(new, saved)                                   # first the decisions, then the letters
    runner.process(new, there)
    read = lambda c: {tuple(r) for r in c.execute("SELECT r.id, r.verification, n.statement FROM record r LEFT JOIN note n ON n.record_id=r.id WHERE r.status='active'")}      # noqa: E731
    assert (folder.corrected, "person_verified", "corrected by the test") in read(new)
    assert {r["path"] for r in new.execute("SELECT path FROM source_file WHERE status='missing' AND path NOT LIKE '%!/%'")} == set()


def test_names_are_followed_by_content_not_by_luck(tmp_path):
    """A name that once belonged to another file does not bring back its contents."""
    s = workspace(tmp_path / "data", tmp_path / "letters")
    s.archive_dir.mkdir()
    conn = open_db(s)
    quiet = lambda *a, **k: None                                      # noqa: E731
    ids = lambda: {r["path"]: r["id"] for r in conn.execute("SELECT path, id FROM source_file")}        # noqa: E731
    (s.archive_dir / "a.txt").write_text("first letter")
    inventory.run(conn, s, quiet)
    first = ids()["a.txt"]
    (s.archive_dir / "a.txt").rename(s.archive_dir / "b.txt")
    inventory.run(conn, s, quiet)
    assert ids() == {"b.txt": first}
    (s.archive_dir / "a.txt").write_text("second letter")
    inventory.run(conn, s, quiet)
    assert ids()["b.txt"] == first and ids()["a.txt"] != first


def test_a_zip_file_that_holds_a_pdf_is_not_taken_for_one(tmp_path):
    """Stored without compression, the mark of a PDF stands near the start of the ZIP file. All letters in it must be found."""
    s = workspace(tmp_path / "data", tmp_path / "letters")
    s.archive_dir.mkdir()
    with zipfile.ZipFile(s.archive_dir / "box.zip", "w", zipfile.ZIP_STORED) as z:
        for n in range(3):
            z.writestr(f"{n}.pdf", b"%PDF-1.4 letter " + str(n).encode())
    (s.archive_dir / "stray.pdf").write_bytes(b"\r\n\r\n%PDF-1.4 letter")
    conn = open_db(s)
    inventory.run(conn, s, lambda *a, **k: None)
    assert {r["path"]: r["format"] for r in conn.execute("SELECT path, format FROM source_file")} == {"box.zip": "zip", "box.zip!/0.pdf": "pdf", "box.zip!/1.pdf": "pdf", "box.zip!/2.pdf": "pdf", "stray.pdf": "pdf"}
