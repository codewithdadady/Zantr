"""Letters scanned page by page, mail boxes that are exported again, and documents that are no newsletters. All text is invented."""

import mailbox
import shutil
from email.message import EmailMessage

import pymupdf
import pytest

from zantr import db
from zantr.pipeline import pages, runner

from .helpers import open_db, workspace

HEAD = "THE SAMPLE LETTER"
FILL = "The sample market moved sideways again and I kept my powder dry. Nothing in this paragraph is real, it only fills the page with words. "


def draw(path, *lines):
    """A page as a scanner would deliver it: a picture, no text."""
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    y = 60
    for size, text in lines:
        page.insert_textbox(pymupdf.Rect(54, y, 558, y + 240), text, fontsize=size)
        y += 34 if size > 12 else 26 + 15 * (len(text) // 84)
    path.parent.mkdir(parents=True, exist_ok=True)
    page.get_pixmap(dpi=170).save(path)


def first(day, text):
    return (20, HEAD), (12, day), (11, text), (11, FILL * 2)


def more(text):
    return (11, text), (11, FILL * 3)


@pytest.fixture
def desk(tmp_path):
    class Desk:
        settings = workspace(tmp_path / "data", tmp_path / "letters")
        dir = settings.archive_dir

        def __init__(self):
            self.dir.mkdir()
            (self.settings.data_dir / "answers").mkdir(parents=True)
            self.conn = open_db(self.settings)

        def run(self):
            runner.process(self.conn, self.settings)
            return [(r["publication_date"], r["page_count"]) for r in self.conn.execute("SELECT publication_date, page_count FROM issue ORDER BY COALESCE(publication_date,'9999'), id")]

        def ids(self):
            return {r["publication_date"]: r["id"] for r in self.conn.execute("SELECT id, publication_date FROM issue")}

        def files(self):
            return {r["filename"]: (r["status"], r["status_reason"]) for r in self.conn.execute("SELECT filename, status, status_reason FROM source_file")}
    return Desk()


@pytest.mark.parametrize("path, found", [
    ("a/scan001.jpg", ("a/scan", 1)), ("a/scan 12.tif", ("a/scan", 12)), ("a/2005-03-13 page 2.png", ("a/2005-03-13", 2)), ("a/2005-03-13_p3.png", ("a/2005-03-13", 3)), ("a/20050313-2.png", ("a/20050313", 2)), ("a/Letter (4).jpg", ("a/letter", 4)),
    ("a/20050313b.jpg", ("a/20050313", 2)), ("a/2005-03-13.jpg", None), ("a/March 13, 2005.jpg", None), ("a/03-13-2005.jpg", None), ("a/masthead.jpg", None), ("box.zip!/x/p7.jpg", ("box.zip!/x/", 7))])
def test_page_numbers_in_names(path, found):
    assert pages.number(path) == found


def test_pictures_with_the_date_in_their_name(desk):
    draw(desk.dir / "2005-03-13 page 1.png", *first("Sunday, March 13, 2005", "I bought ZZTA at 45 on March 10."))
    draw(desk.dir / "2005-03-13 page 2.png", *more("My first stop on ZZTA is 42."))
    draw(desk.dir / "2005-03-20 page 1.png", *first("Sunday, March 20, 2005", "I still hold ZZTA."))
    assert desk.run() == [("2005-03-13", 2), ("2005-03-20", 1)]
    assert desk.files()["2005-03-13 page 2.png"] == ("processed", "page 2 of the letter that begins with 2005-03-13 page 1.png")
    text = [r["text"] for r in desk.conn.execute("SELECT g.text FROM page g JOIN issue i ON i.id=g.issue_id WHERE i.publication_date='2005-03-13' ORDER BY g.number")]
    assert "bought ZZTA at 45" in text[0] and "first stop on ZZTA is 42" in text[1]


def test_a_numbered_pile_of_scans_is_divided_by_its_mastheads(desk):
    draw(desk.dir / "scan001.png", *first("Sunday, March 13, 2005", "The first letter begins."))
    draw(desk.dir / "scan002.png", *more("The first letter goes on."))
    draw(desk.dir / "scan003.png", *first("Sunday, March 20, 2005", "The second letter is short."))
    draw(desk.dir / "scan004.png", *first("Sunday, March 27, 2005", "The third letter begins."))
    draw(desk.dir / "scan005.png", *more("The third letter goes on."))
    assert desk.run() == [("2005-03-13", 2), ("2005-03-20", 1), ("2005-03-27", 2)]
    before = desk.ids()
    draw(desk.dir / "scan006.png", *more("A last page was found later."))                    # the pile grows
    assert desk.run() == [("2005-03-13", 2), ("2005-03-20", 1), ("2005-03-27", 3)] and desk.ids() == before
    (desk.dir / "scan002.png").unlink()                                                       # and a page gets lost
    assert desk.run() == [("2005-03-13", 2), ("2005-03-20", 1), ("2005-03-27", 3)] and desk.ids() == before
    assert desk.files()["scan002.png"][0] == "missing"


def test_pictures_without_any_sign_stay_apart(desk):
    for n in range(1, 4):
        draw(desk.dir / f"photo {n}.png", *more(f"Picture number {n} says nothing about a date or a title."))
    assert desk.run() == [(None, 1)] * 3


def test_a_damaged_page_does_not_hold_up_its_letter(desk):
    draw(desk.dir / "2005-03-13 p1.png", *first("Sunday, March 13, 2005", "The letter begins."))
    (desk.dir / "2005-03-13 p2.png").write_bytes(b"\x89PNG\r\n\x1a\n damaged")
    draw(desk.dir / "2005-03-13 p3.png", *more("The letter ends."))
    assert desk.run() == [("2005-03-13", 2)]
    assert desk.files()["2005-03-13 p2.png"][0] == "failed" and desk.files()["2005-03-13 p3.png"][0] == "processed"
    desk.run()
    assert db.scalar(desk.conn, "SELECT COUNT(*) FROM run_log WHERE message LIKE 'Read 2005%'") == 2        # the good pages are not read again and again


def _box(path, letters):
    path.unlink(missing_ok=True)
    box = mailbox.mbox(path)
    for day, subject, text in letters:
        m = EmailMessage()
        m["From"], m["Subject"], m["Date"] = "letters@example.invalid", subject, day
        m.set_content(text + "\n\n" + FILL * 3)
        box.add(m)
    box.flush()
    box.close()


MAIL = [("Sun, 13 Mar 2005 18:00:00 -0500", "Sample letter 1", "I bought ZZTA at 45 on March 10."), ("Sun, 20 Mar 2005 18:00:00 -0500", "Sample letter 2", "I still hold ZZTA and raised the stop."), ("Sun, 27 Mar 2005 18:00:00 -0500", "Sample letter 3", "I sold ZZTA at 54 on March 24.")]


def test_a_newer_mail_box_keeps_the_letters_that_were_there(desk):
    _box(desk.dir / "letters.mbox", MAIL)
    assert len(desk.run()) == 3
    before = desk.ids()
    _box(desk.dir / "letters.mbox", [("Sun, 3 Apr 2005 18:00:00 -0500", "Sample letter 4", "I am flat and wait."), *MAIL[::-1]])      # exported again, newest first
    assert len(desk.run()) == 4
    assert {d: i for d, i in desk.ids().items() if d in before} == before
    assert db.scalar(desk.conn, "SELECT COUNT(*) FROM passage p JOIN issue i ON i.id=p.issue_id WHERE i.publication_date='2005-03-27' AND p.text LIKE '%sold ZZTA at 54%'") == 1


def test_what_was_left_out_stays_out(desk):
    _box(desk.dir / "letters.mbox", MAIL)
    desk.run()
    i = db.one(desk.conn, "SELECT id, file_id, text_hash FROM issue WHERE publication_date='2005-03-20'")
    desk.conn.execute("INSERT INTO left_out VALUES (?,?,NULL,NULL,'')", (i["file_id"], i["text_hash"]))
    desk.conn.execute("DELETE FROM issue WHERE id=?", (i["id"],))
    runner.process(desk.conn, desk.settings, force_parse=True)
    assert set(desk.ids()) == {"2005-03-13", "2005-03-27"} and desk.files()["letters.mbox"] == ("processed", "1 of 3 documents left out by you")
    desk.conn.execute("DELETE FROM left_out")
    runner.process(desk.conn, desk.settings, force_parse=True)
    assert desk.ids()["2005-03-20"] == i["id"]


def test_a_folder_of_pictures_can_be_renamed(desk):
    draw(desk.dir / "old" / "scan1.png", *first("Sunday, March 13, 2005", "The letter begins."))
    draw(desk.dir / "old" / "scan2.png", *more("The letter ends."))
    assert desk.run() == [("2005-03-13", 2)]
    before = desk.ids()
    shutil.move(desk.dir / "old", desk.dir / "new")
    assert desk.run() == [("2005-03-13", 2)] and desk.ids() == before
