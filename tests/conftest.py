import json

import pytest

from tests.helpers import Archive, open_db, workspace
from zantr import fixtures
from zantr.market import prices
from zantr.pipeline import runner


@pytest.fixture
def arch(tmp_path):
    return Archive(tmp_path)


def _world(root, *, with_prices):
    settings = workspace(root / "data", root / "letters")
    fixtures.build(settings, only=70)
    originals = {p.relative_to(settings.archive_dir): p.read_bytes() for p in settings.archive_dir.rglob("*") if p.is_file()}
    conn = open_db(settings)
    runner.process(conn, settings)
    if with_prices:
        for f in sorted((settings.data_dir / "prices").glob("*.csv")):
            prices.import_csv(conn, f, f.stem, source="Invented test prices", adjustment="unadjusted")
        run = runner.Run(conn, settings, "rebuild")
        runner.rebuild(run)
        run.finish("done")
    return {"settings": settings, "conn": conn, "originals": originals, "truth": json.loads((settings.data_dir / "truth.json").read_text())}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """A small synthetic archive, processed once per test file."""
    return _world(tmp_path_factory.mktemp("world"), with_prices=False)


@pytest.fixture(scope="module")
def priced(tmp_path_factory):
    """The same archive with its invented price history."""
    return _world(tmp_path_factory.mktemp("priced"), with_prices=True)
