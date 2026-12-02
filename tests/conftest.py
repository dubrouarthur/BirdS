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
