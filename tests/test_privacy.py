"""Reading the archive happens on this computer. Nothing may go online unless AI reading is switched on."""

import os
import shutil
import subprocess
import sys

import pymupdf
import pytest

from tests.helpers import workspace
from zantr import fixtures

OFFLINE = '(version 1)(allow default)(deny network-outbound (remote ip "*:*") (with send-signal SIGKILL))'


def test_reading_a_pdf_never_loads_the_library_that_reports_to_microsoft(tmp_path):
    """PyMuPDF's table finder loads a layout model unless told not to, and that model's library calls home when it starts."""
    doc = pymupdf.open()
    page = doc.new_page()
    for y in (100, 130, 160):
        page.draw_line((72, y), (400, y))
    for x in (72, 236, 400):
        page.draw_line((x, 100), (x, 160))
    for (x, y), text in {(80, 120): "Stock", (240, 120): "Buy point", (80, 150): "ZZTA", (240, 150): "31.10"}.items():
        page.insert_text((x, y), text)
    doc.save(tmp_path / "table.pdf")
    code = ("import sys; from zantr.pipeline import readers; import pymupdf\n"
            f"blocks = readers._ruled_tables(pymupdf.open({str(tmp_path / 'table.pdf')!r})[0])\n"
            "print(len(blocks), sorted(m for m in sys.modules if 'onnx' in m or m.startswith('pymupdf.layout')))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.split("\n")
    assert "1 []" in out, out
    assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"


@pytest.mark.skipif(not shutil.which("sandbox-exec"), reason="needs the macOS sandbox")
def test_a_whole_run_makes_no_connection(tmp_path):
    """The run happens in a sandbox that kills a program the moment it opens a connection to any address."""
    online = [sys.executable, "-c", "import socket; socket.create_connection(('192.0.2.1', 9), timeout=2)"]
    assert subprocess.run(["sandbox-exec", "-p", OFFLINE, *online], capture_output=True).returncode != 1, "the sandbox itself must work"
    settings = workspace(tmp_path / "data", tmp_path / "letters")
    fixtures.build(settings, only=12)                   # PDF, scan, Word, web page, e-mail, text and a ZIP
    (tmp_path / "run.py").write_text(f"""
from dataclasses import replace
from pathlib import Path
from tests.helpers import open_db, workspace
from zantr.pipeline import runner
if __name__ == "__main__":
    settings = replace(workspace(Path({str(settings.data_dir)!r}), Path({str(settings.archive_dir)!r})), ai_provider="off")
    runner.process(open_db(settings), settings)
    print("finished")
""")
    done = subprocess.run(["sandbox-exec", "-p", OFFLINE, sys.executable, str(tmp_path / "run.py")], capture_output=True, text=True, cwd=str(tmp_path), env={**os.environ, "PYTHONPATH": os.getcwd()})
    assert done.returncode == 0 and "finished" in done.stdout, done.stderr[-800:]
