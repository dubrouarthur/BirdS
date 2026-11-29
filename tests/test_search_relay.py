"""« we're using it from the web interface, why environment variables? » — a Bird local with no search engine of its
own uses the web search of Bird's hosted chat, through a search-only relay: nothing to configure."""

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness import Config
from birds.harness.tools import search as S
from birds.web.server import create_app
from birds.web.settings import Settings


def test_relay_backend_asks_the_hosted_chat_and_keeps_only_links():
    seen = {}

    def handler(request):
        seen["url"], seen["body"] = str(request.url), request.content
        return httpx.Response(200, json={"results": [
            {"title": "Lyon", "url": "https://fr.wikipedia.org/wiki/Lyon", "snippet": "Ville de France"},
            {"title": "bad", "url": "javascript:alert(1)", "snippet": "x"}], "via": "searxng"})  # fmt: skip

    b = S.RelayBackend("https://bird-s.vercel.app", httpx.Client(transport=httpx.MockTransport(handler)))
    out = b.search("lyon", 5, "fr")
    assert seen["url"] == "https://bird-s.vercel.app/api/search/relay" and b"lyon" in seen["body"]
    assert out == [{"title": "Lyon", "url": "https://fr.wikipedia.org/wiki/Lyon", "snippet": "Ville de France"}]


def test_relay_backend_error_falls_back_to_wikipedia_in_the_chain(tmp_path):
    cfg = Config(workspace=tmp_path, audit_file=None, search_relay_url="https://bird-s.vercel.app")
    chain = S.make_search(cfg, httpx.Client())
    assert isinstance(chain, S.FallbackSearch) and isinstance(chain.primary, S.RelayBackend)


@pytest.fixture
def hosted(monkeypatch):
    class Stub:
        last = {"backend": "searxng"}

        def search(self, q, n, lang=None):
            bad = [{"title": "redirect", "url": "http:///go/v1/AUDnX", "snippet": "x"}]
            return bad + [{"title": f"r{i}", "url": f"https://example.org/{i}", "snippet": "s" * 5000, "image": "x"}
                          for i in range(20)]  # fmt: skip

    monkeypatch.setattr(S, "make_search", lambda cfg, http: Stub())
    return TestClient(create_app(Settings(rate_limit=1000, demo_delay=0.0)))


def test_the_hosted_relay_searches_and_trims(hosted):
    r = hosted.post("/api/search/relay", json={"q": "lyon", "n": 3, "lang": "fr"})
    assert r.status_code == 200
    data = r.json()
    assert [x["url"] for x in data["results"]] == ["https://example.org/0", "https://example.org/1", "https://example.org/2"]
    assert all(set(x) == {"title", "url", "snippet"} and len(x["snippet"]) <= 1000 for x in data["results"])
    assert hosted.post("/api/search/relay", json={"q": "", "n": 3}).status_code in (400, 422)


def test_the_relay_is_rate_limited_and_never_relays_itself(hosted):
    codes = [hosted.post("/api/search/relay", json={"q": f"q{i}"}).status_code for i in range(32)]
    assert codes[:30] == [200] * 30 and codes[30:] == [429, 429]
    local = TestClient(create_app(Settings(rate_limit=1000, demo_delay=0.0, search_relay_url="https://bird-s.vercel.app")))
    assert local.post("/api/search/relay", json={"q": "x"}).status_code == 404


def test_the_step_names_the_real_engine_through_the_relay():
    """« c'est quel moteur de recherche ? » — the step badge read « Bird »: it says « SearXNG · via Bird »."""
    def handler(request):
        return httpx.Response(200, json={"results": [{"title": "t", "url": "https://a.fr/", "snippet": "s"}],
                                         "via": "searxng", "label": "SearXNG"})  # fmt: skip

    b = S.RelayBackend("https://bird-s.vercel.app", httpx.Client(transport=httpx.MockTransport(handler)))
    b.search("lessive", 3, "fr")
    assert b.last["label"] == "SearXNG · via Bird"
    chain = S.FallbackSearch(b, S.WikipediaBackend(httpx.Client()))
    chain.primary = b
    chain.search("lessive", 3, "fr")
    assert chain.last["label"] == "SearXNG · via Bird"
