"""The Brief's headlines (audit of the chat systems, P3): SearXNG « news » follows the search budget (it used a fixed
6 s timeout) and a pool hedges to the next instance after ``hedge_after`` instead of asking them one after the other
(up to 6 s × N before Brave News). Offline: fake instances."""

from __future__ import annotations

import threading
import time

import httpx

from birds.harness.tools import search as S
from birds.harness.tools.search_budget import Deadline

HEADLINE = [{"title": "Titre", "url": "https://news.test/a", "date": "2026-12-02T08:00:00", "outlet": "T"}]


class Stuck:
    name, label = "searxng", "SearXNG A"
    url = "https://a.test/search"

    def __init__(self, seconds):
        self.seconds, self.release = seconds, threading.Event()

    def news(self, query, n, lang=None, *, deadline=None):
        self.release.wait(self.seconds)
        return []


class Quick:
    name, label = "searxng", "SearXNG B"
    url = "https://b.test/search"

    def __init__(self):
        self.calls = 0

    def news(self, query, n, lang=None, *, deadline=None):
        self.calls += 1
        return list(HEADLINE)


def test_a_pool_hedges_its_news_to_the_next_instance():
    slow, quick = Stuck(3.0), Quick()
    pool = S.SearxngPool([slow, quick], hedge_after=0.2)
    t0 = time.monotonic()
    got = pool.news("actualités", 5, "fr", deadline=Deadline(8.0))
    took = time.monotonic() - t0
    slow.release.set()
    assert got == HEADLINE and quick.calls == 1
    assert took < 1.0, took  # before: 3 s (the stuck instance's whole wait)


def test_a_good_first_instance_is_the_only_one_asked():
    first, second = Quick(), Quick()
    assert S.SearxngPool([first, second], hedge_after=0.5).news("x", 3, "fr") == HEADLINE
    assert (first.calls, second.calls) == (1, 0)


class Http:
    def __init__(self):
        self.timeouts = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.timeouts.append(timeout)
        return httpx.Response(200, json={"results": []}, request=httpx.Request("GET", url))


def test_an_instance_s_news_follows_the_budget():
    http = Http()
    S.SearxngBackend("https://a.test", http).news("x", 3, "fr", deadline=Deadline(1.0))
    t = http.timeouts[-1]
    assert getattr(t, "read", t) <= 1.0  # before: always 6 s


def test_the_news_chain_still_works_with_a_backend_without_a_budget():
    class Old:
        name, label = "old", "Old"

        def news(self, query, n, lang=None):
            return list(HEADLINE)

    got, label, code = S.news(Old(), "x", 3, "fr")
    assert (got, label, code) == (HEADLINE, "Old", "")
