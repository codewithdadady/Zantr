"""Charts are found whether they were drawn, pasted in as a picture, or scanned with the page."""

import io
import random
from datetime import date, timedelta

import pymupdf
import pytest
from PIL import Image

from zantr import fixtures
from zantr.pipeline.ocr import available
from zantr.pipeline.parse import figure_kind
from zantr.pipeline.readers import read

DAY = date(2005, 3, 13)


def letter():
    d = fixtures.Draft(DAY, paragraphs=["The sample market is calm this week and most groups are resting after a long run.", "Fictional Widgets (ZZTA) has built a flat base with a buy point at 45.10. No position yet.",
                                        "Patience pays more than brilliance, so wait for the right sample chart."], chart=("ZZTA", []))
    bars = fixtures._bars(random.Random(3), [(DAY - timedelta(days=200), 30.0), (DAY - timedelta(days=60), 44.0), (DAY - timedelta(days=5), 44.5), (DAY, 45.0)])
    return fixtures._pdf(d, bars)


def read_bytes(tmp_path, data, name="letter.pdf"):
    f = tmp_path / name
    f.write_bytes(data)
    return [p for doc in read(f, "pdf", language="eng") for p in doc.pages]


def check(pages):
    figures = [g for p in pages for g in p.figures]
    assert len(figures) == 1
    box = figures[0].bbox
    assert box[2] - box[0] > 350 and box[3] - box[1] > 140              # the whole chart, not a piece of it
    assert figure_kind(figures[0].label_text, None) == "chart"
    words = " ".join(b.text for p in pages for b in p.blocks if b.kind != "chart_label")
    assert "buy point at 45.10" in words and "Patience pays more than brilliance" in words
    return figures[0]


def test_a_drawn_chart(tmp_path):
    check(read_bytes(tmp_path, letter().tobytes()))


def test_a_pasted_chart(tmp_path):
    source = letter()
    box = pymupdf.Rect(check(read_bytes(tmp_path, source.tobytes())).bbox)
    pix = source[0].get_pixmap(clip=box, dpi=150)
    doc = fixtures._pdf(fixtures.Draft(DAY, paragraphs=["The sample market is calm this week and most groups are resting.", "Fictional Widgets (ZZTA) has a buy point at 45.10.", "Patience pays more than brilliance, so wait for the right sample chart."]), [])
    doc[0].insert_image(pymupdf.Rect(70, 420, 540, 620), stream=pix.tobytes("png"))
    check(read_bytes(tmp_path, doc.tobytes()))


@pytest.mark.skipif(not available(), reason="Tesseract is not installed")
@pytest.mark.parametrize("tilt", [0, 1, 2])
def test_a_scanned_chart(tmp_path, tilt):
    check(read_bytes(tmp_path, fixtures._scan(letter(), random.Random(tilt))))


@pytest.mark.skipif(not available(), reason="Tesseract is not installed")
def test_a_photographed_page(tmp_path):
    page = letter()[0].get_pixmap(dpi=130, colorspace=pymupdf.csGRAY)
    img = Image.frombytes("L", (page.width, page.height), page.samples)
    f = tmp_path / "2005-03-13.jpg"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    f.write_bytes(buf.getvalue())
    pages = [p for doc in read(f, "image", language="eng") for p in doc.pages]
    assert len([g for p in pages for g in p.figures]) == 1


def test_a_page_without_a_chart_has_none(tmp_path):
    doc = fixtures._pdf(fixtures.Draft(DAY, paragraphs=["The sample market is calm this week."] + ["Patience pays more than brilliance, so wait for the right sample chart."] * 6), [])
    assert [g for p in read_bytes(tmp_path, doc.tobytes()) for g in p.figures] == []
    if available():
        assert [g for p in read_bytes(tmp_path, fixtures._scan(doc, random.Random(1))) for g in p.figures] == []
