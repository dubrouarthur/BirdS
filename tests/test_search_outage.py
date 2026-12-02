"""SearXNG outage (production, 28/11/2026): HTTP 200, 0 results, duckduckgo « CAPTCHA » and google cse « suspended ».
The keyless engines of the same instance are asked by name, then Wikipedia; /api/health reports it. No network."""

import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from birds.harness.tools import search as S

DOWN = [["duckduckgo", "CAPTCHA"], ["google cse", "Suspended: too many requests"]]
HIT = {"title": "Monoprix Saint-Cloud", "url": "https://example.org/monoprix", "content": "Supermarché",
       "engines": ["bing"]}  # fmt: skip


@pytest.fixture(autouse=True)
def fresh():
    S._DEGRADED.clear()
    yield
    S._DEGRADED.clear()


def client(seen, *, fallback_ok=True):
    def handler(req: httpx.Request) -> httpx.Response:
        q = parse_qs(urlsplit(str(req.url)).query)
        seen.append(q.get("engines", [""])[0])
        if "wikipedia.org" in str(req.url):
            body = {"query": {"pages": [{"title": "Saint-Cloud", "fullurl": "https://fr.wikipedia.org/wiki/Saint-Cloud",
                                         "extract": "Commune des Hauts-de-Seine.", "index": 1}]}}  # fmt: skip
        elif q.get("engines") and fallback_ok:
            junk = [{"title": "Bing", "url": "https://in.bing.com/"}, {"title": "x", "url": "http:///go/v1/Ab"}]
            body = {"results": [*junk, HIT], "unresponsive_engines": []}
        else:
            body = {"results": [], "unresponsive_engines": DOWN}
        return httpx.Response(200, headers={"content-type": "application/json"}, content=json.dumps(body).encode())

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_no_result_with_unresponsive_engines_asks_the_keyless_engines():
    seen = []
    b = S.SearxngBackend("https://searx.example", client(seen))
    got = b.search("supermarchés Saint-Cloud", 5, lang="fr")
    assert [r["title"] for r in got] == ["Monoprix Saint-Cloud"]
    assert seen == ["", "google cse,seznam,bing"] and b.last["engines"] == "fallback"
    b.search("boulangerie Rennes", 5)  # degraded for a few minutes: the fallback engines straight away
    assert seen[2:] == ["google cse,seznam,bing"]


def test_off_topic_answer_while_an_engine_is_down_asks_the_spare_engines_still_up():
    """02/12/2026: Google CSE suspended (429) and Bing/Yahoo answering off-topic from the cloud IP (« taux du livret
    A » → Steam). The answer is weak and an engine is down: the spare engines that are up (Seznam, Bing) are asked
    before the next instance or Brave; the suspended one is not named again."""
    seen = []
    steam = [{"title": f"Steam store {i}", "url": f"https://store{i}.example/", "content": "games", "engines": ["bing"]}
             for i in range(6)]  # fmt: skip
    good = [{"title": f"Taux du livret A {i}", "url": f"https://site{i}.example/livret-a",
             "content": "Le taux du livret A est de 2,4 %", "engines": ["seznam"]} for i in range(6)]  # fmt: skip

    def handler(req):
        q = parse_qs(urlsplit(str(req.url)).query)
        seen.append(q.get("engines", [""])[0])
        body = ({"results": good, "unresponsive_engines": []} if q.get("engines") else
                {"results": steam, "unresponsive_engines": [["google cse", "Suspended: too many requests"]]})  # fmt: skip
        return httpx.Response(200, json=body)

    b = S.SearxngBackend("https://searx.example", httpx.Client(transport=httpx.MockTransport(handler)))
    got = b.search("taux du livret A", 5, lang="fr")
    assert seen == ["", "seznam,bing"] and b.last["engines"] == "fallback"
    assert got[0]["title"].startswith("Taux du livret A") and "google cse" in b.last["down"]


def test_a_slow_off_topic_answer_goes_back_to_the_pool_at_once():
    """Past the pool's hedge window the next instance is already asked: the weak answer is returned, not retried."""
    seen, t = [], [0.0]
    steam = [{"title": f"Steam {i}", "url": f"https://s{i}.example/", "content": "games", "engines": ["bing"]}
             for i in range(6)]  # fmt: skip

    def handler(req):
        seen.append(parse_qs(urlsplit(str(req.url)).query).get("engines", [""])[0])
        t[0] += 2.5
        return httpx.Response(200, json={"results": steam, "unresponsive_engines": [["google cse", "429"]]})

    b = S.SearxngBackend("https://searx.example", httpx.Client(transport=httpx.MockTransport(handler)),
                         clock=lambda: t[0])  # fmt: skip
    b.search("taux du livret A", 5, lang="fr")
    assert seen == [""] and b.last["engines"] == "default"


def test_off_topic_answer_with_every_engine_up_is_not_asked_again():
    """A weak answer with no engine down is the engines' honest best: no second request (the chain decides)."""
    seen = []
    steam = [{"title": f"Steam {i}", "url": f"https://s{i}.example/", "content": "games", "engines": ["bing"]}
             for i in range(6)]  # fmt: skip

    def handler(req):
        seen.append(parse_qs(urlsplit(str(req.url)).query).get("engines", [""])[0])
        return httpx.Response(200, json={"results": steam, "unresponsive_engines": []})

    b = S.SearxngBackend("https://searx.example", httpx.Client(transport=httpx.MockTransport(handler)))
    b.search("taux du livret A", 5, lang="fr")
    assert seen == [""] and b.last["engines"] == "default" and not S._DEGRADED


def test_every_engine_down_falls_back_to_wikipedia_with_a_calm_code():
    seen = []
    http = client(seen, fallback_ok=False)
    fs = S.FallbackSearch(S.SearxngBackend("https://searx.example", http), S.WikipediaBackend(http))
    got = fs.search("Saint-Cloud", 5, lang="fr")
    assert got and got[0]["title"] == "Saint-Cloud"
    assert fs.last["fallback_code"] == "search_unavailable" and fs.last["fallback_from"] == "SearXNG"


def test_a_real_empty_answer_stays_no_results():
    def handler(req):
        return httpx.Response(200, headers={"content-type": "application/json"},
                              content=json.dumps({"results": [], "unresponsive_engines": []}).encode())  # fmt: skip

    b = S.SearxngBackend("https://searx.example", httpx.Client(transport=httpx.MockTransport(handler)))
    assert b.search("zzqx", 5) == []


def test_probe_reports_engines_alive_and_down():
    out = S.probe("https://searx.example", client([]))
    assert out["ok"] is False and out["degraded"] is True and out["results"] >= 1
    assert {d["engine"] for d in out["default"]["unresponsive"]} == {"duckduckgo", "google cse"}
    assert out["fallback"]["alive"] == ["bing"]


def test_health_carries_the_search_probe(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from birds.web import server
    from birds.web.server import create_app
    from birds.web.settings import Settings

    calls = []
    monkeypatch.setattr(server, "_search_probe", lambda s: calls.append(1) or {"backend": "searxng", "ok": False,
                                                                                "degraded": True})  # fmt: skip
    app = create_app(Settings(rate_limit=0, searxng_url="https://searx.example", admin_code="adm"))
    c = TestClient(app)
    assert "search" not in c.get("/api/health").json()  # public: the engines and their outages stay private
    h = c.get("/api/health/full", headers={"X-Bird-Admin": "adm"}).json()
    assert h["search"]["degraded"] is True and calls


def test_searxng_then_brave_then_wikipedia_when_a_brave_key_is_set(tmp_path):
    from birds.harness import Config

    def handler(req):
        if "api.search.brave.com" in str(req.url):
            body = {"web": {"results": [{"title": "Carrefour Saint-Cloud", "url": "https://example.org/c",
                                         "description": "Supermarché"}]}}  # fmt: skip
        else:
            body = {"results": [], "unresponsive_engines": DOWN}
        return httpx.Response(200, headers={"content-type": "application/json"}, content=json.dumps(body).encode())

    http = httpx.Client(transport=httpx.MockTransport(handler))
    import os

    os.environ["BIRD_SEARXNG_FALLBACK"] = ""  # no spare engine: straight to Brave
    try:
        s = S.make_search(Config(workspace=tmp_path, searxng_url="https://searx.example", brave_api_key="k"), http)
        got = s.search("supermarché Saint-Cloud", 5, lang="fr")
    finally:
        del os.environ["BIRD_SEARXNG_FALLBACK"]
    assert got[0]["title"] == "Carrefour Saint-Cloud"
    assert s.last["label"] == "Brave Search" and s.last["fallback_from"] == "SearXNG"


def test_fallback_keeps_an_official_home_page_in_its_rank():
    """« Site de la mairie de Saint-Cloud » in degraded mode: the town's home page is the answer, so it keeps its rank
    (its host and title hold the query's words; pass 2, 02/12: it used to be moved after the articles and cut at n);
    the engine's own pages and broken links are still kept out."""
    rows = [
        {"title": "Bing", "url": "https://in.bing.com/"},
        {"title": "r", "url": "https://www.bing.com/ck/a?u=xyz"},
        {"title": "x", "url": "http:///go/v1/Ab"},
        {"title": "Mairie de Saint-Cloud", "url": "https://www.saintcloud.fr/"},
        {"title": "Horaires", "url": "https://www.saintcloud.fr/horaires"},
        {"title": "Aide Google", "url": "https://support.google.com/maps/answer/1"},
    ]

    def handler(req):
        q = parse_qs(urlsplit(str(req.url)).query)
        if q.get("engines"):
            return httpx.Response(200, json={"results": rows, "unresponsive_engines": []})
        return httpx.Response(200, json={"results": [], "unresponsive_engines": DOWN})

    out = S.SearxngBackend("https://searx.example", httpx.Client(transport=httpx.MockTransport(handler))).search(
        "site mairie saint-cloud", 10
    )
    urls = [x["url"] for x in out]
    assert urls == [
        "https://www.saintcloud.fr/",
        "https://www.saintcloud.fr/horaires",
        "https://support.google.com/maps/answer/1",
    ]
