"""Shared test fixtures."""

import pytest


@pytest.fixture(autouse=True)
def _fresh_search_state():
    """A SearXNG marked degraded, an open breaker or a cached result of one test (module state) must not change what
    the next test sees."""
    from birds.harness.office_media import Fetcher
    from birds.harness.tools import search, web

    search.reset_state()
    web.BLOCKED.clear()  # a site that refused read_page in one test is not refused in the next
    Fetcher.reset()
    yield
    search.reset_state()
    web.BLOCKED.clear()
    Fetcher.reset()


@pytest.fixture(autouse=True)
def _fresh_wikimedia_state(monkeypatch):
    """Wikimedia cooldowns, Enterprise tokens and cached Wikipedia answers are process state: none crosses a test,
    and the server's optional Wikimedia settings (Enterprise, Kiwix) are off unless a test sets them."""
    from birds.harness import geo, wikimedia

    for name in ("BIRD_WIKIMEDIA_ENTERPRISE_USER", "BIRD_WIKIMEDIA_ENTERPRISE_PASSWORD",
                 "BIRD_WIKIMEDIA_ENTERPRISE_TOKEN", "BIRD_KIWIX_URL", "BIRD_KIWIX_BOOK"):  # fmt: skip
        monkeypatch.delenv(name, raising=False)
    wikimedia.reset()
    geo.POLICY.reset()
    yield
    wikimedia.reset()


@pytest.fixture(autouse=True)
def _single_generation_canvas(monkeypatch):
    """The scripted models of the canvas and crew tests write a deck in ONE generation: the progressive pipeline
    (plan, then one generation per slide) is tested on its own in tests/test_canvas_progressive.py, which turns it
    back on where it needs the whole turn."""
    monkeypatch.setenv("BIRD_CANVAS_PROGRESSIVE", "0")


@pytest.fixture(autouse=True, scope="session")
def _demarches_index(tmp_path_factory):
    """« Vos droits et démarches » is offered only once the Service-Public data is imported (production requires
    scripts/demarches_import.py): the tests run with an index built from the 30 real fiches of
    tests/fixtures/demarches/, never with a developer's own ~/.bird index. A test that needs no index sets
    BIRD_DEMARCHES_INDEX to a missing file."""
    import os
    from pathlib import Path

    from birds.harness import demarches_index as D

    path = tmp_path_factory.mktemp("demarches") / "index.zip"
    sample = Path(__file__).resolve().parent / "fixtures" / "demarches" / "vosdroits-part-sample.zip"
    D.write(path, D.build(D.parse_zip(sample, "Particuliers"),
                          [{"audience": "part", "fiches": 30, "url": "tests/fixtures"}], "2026-12-01"))  # fmt: skip
    before = os.environ.get("BIRD_DEMARCHES_INDEX")
    os.environ["BIRD_DEMARCHES_INDEX"] = str(path)
    yield path
    if before is None:
        os.environ.pop("BIRD_DEMARCHES_INDEX", None)
    else:
        os.environ["BIRD_DEMARCHES_INDEX"] = before


@pytest.fixture(autouse=True, scope="session")
def _medicines_index():
    """The medicines' reference card is offered only once the public database is imported (production requires
    scripts/medicines_import.py): the tests run with the packaged sample of 53 real specialities
    (birds/web/demo_data/medicines.zip, built from tests/fixtures/bdpm/), never with a developer's own ~/.bird index.
    A test that needs no index sets BIRD_MEDICINES_INDEX to a missing file."""
    import os

    from birds.harness import medicines_index as M

    before = os.environ.get("BIRD_MEDICINES_INDEX")
    os.environ["BIRD_MEDICINES_INDEX"] = str(M.DEMO_PATH)
    yield M.DEMO_PATH
    if before is None:
        os.environ.pop("BIRD_MEDICINES_INDEX", None)
    else:
        os.environ["BIRD_MEDICINES_INDEX"] = before
