"""The person's search sources and speed (« + Outils » › Recherche, birds/harness/tools/scope.py).

The model decides whether to search; the scope only shapes how web_search asks and what reaches the model. Checked
by the server whatever the page sends. Real code (make_search, SearxngBackend, web_search) over an
httpx.MockTransport: no network."""

from __future__ import annotations

import tempfile
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from birds.harness import Config, Context
from birds.harness.tools import scope as SC
from birds.harness.tools import search as S
from birds.harness.tools import web


@pytest.fixture(autouse=True)
def _clean():
    S.reset_state()
    yield
    S.reset_state()


def test_parse_keeps_only_known_values_and_drops_the_default():
    assert SC.parse(None) is None
    assert SC.parse({"sources": "web", "depth": "fast"}) is None
    assert SC.parse({"sources": "public"}) == {"sources": "public", "depth": "fast"}
    assert SC.parse({"sources": "evil.example", "depth": "deep"}) == {"sources": "web", "depth": "deep"}
    assert SC.parse({"sources": "academic", "depth": "max", "site": "x"}) == {"sources": "academic", "depth": "fast"}
    assert SC.parse("public") is None


def test_queries_and_counts_follow_the_scope():
    assert SC.queries("loi climat", "climate law", None) == ("loi climat", "climate law")
    assert SC.queries("loi climat", "climate law", {"sources": "web", "depth": "deep"}) == ("loi climat", "climate law")
    assert SC.queries("loi climat", "", {"sources": "public", "depth": "fast"}) == (
        "loi climat site:gouv.fr", "loi climat site:wikipedia.org")  # fmt: skip
    assert SC.queries("q", "other", {"sources": "academic", "depth": "deep"}) == ("q site:hal.science", "other site:arxiv.org")
    assert SC.count(10, None) == 10
    assert SC.count(10, {"sources": "public", "depth": "fast"}) == 5
    assert SC.count(3, {"sources": "web", "depth": "deep"}) == 8


def test_the_allowlist_matches_whole_domains_only():
    pub = {"sources": "public", "depth": "fast"}
    assert SC.allowed("https://www.data.gouv.fr/fr/datasets/x", pub)
    assert SC.allowed("https://fr.wikipedia.org/wiki/Loire", pub)
    assert not SC.allowed("https://gouv.fr.evil.example/x", pub)
    assert not SC.allowed("https://notgouv.fr/x", pub)
    assert not SC.allowed("https://example.com/", pub)
    assert SC.allowed("https://example.com/", {"sources": "web", "depth": "deep"})
    aca = {"sources": "academic", "depth": "fast"}
    assert SC.allowed("https://theses.hal.science/tel-01", aca) and SC.allowed("https://arxiv.org/abs/2401.1", aca)
    assert not SC.allowed("https://fr.wikipedia.org/wiki/X", aca)


def _ctx(handler, scope) -> Context:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    cfg = Config(workspace=Path(tempfile.mkdtemp()))
    cfg.searxng_url = "http://searx.local"
    c = Context(config=cfg, http=http, lang="fr")
    c.request = "la loi climat et résilience"
    c.search = S.make_search(cfg, http)
    c.search_scope = scope
    return c


RESULTS = [
    {"title": "Loi Climat et résilience", "url": "https://www.ecologie.gouv.fr/loi-climat-resilience",
     "content": "La loi du 22 août 2021 portant lutte contre le dérèglement climatique."},
    {"title": "Un blog", "url": "https://blog.example.com/loi-climat", "content": "Mon avis sur la loi climat."},
    {"title": "Loi Climat et résilience — Wikipédia", "url": "https://fr.wikipedia.org/wiki/Loi_Climat_et_r%C3%A9silience",
     "content": "La loi Climat et résilience est une loi française."},
]  # fmt: skip


def test_public_sources_ask_with_the_site_hint_and_only_those_sources_reach_the_model():
    asked = []

    def h(req):
        if req.url.host == "searx.local":
            asked.append(dict(req.url.params).get("q"))
            return httpx.Response(200, json={"results": RESULTS, "unresponsive_engines": []})
        return httpx.Response(404)

    ctx = _ctx(h, {"sources": "public", "depth": "fast"})
    out = web.web_search({"query": "loi climat et résilience"}, ctx)
    assert any(q and q.endswith("site:gouv.fr") for q in asked)
    assert "blog.example.com" not in out
    assert "ecologie.gouv.fr" in out
    assert ctx.step_info["scope"] == {"sources": "public", "depth": "fast"}
    assert all("example.com" not in r["url"] for r in ctx.step_info["seen"])
    assert ctx.last_query == "loi climat et résilience"  # read_page ranks passages with the words, not the hint


def test_the_default_and_unknown_scopes_change_nothing():
    asked = []

    def h(req):
        if req.url.host == "searx.local":
            asked.append(dict(req.url.params).get("q"))
            return httpx.Response(200, json={"results": RESULTS[:1], "unresponsive_engines": []})
        return httpx.Response(404)

    ctx = _ctx(h, {"sources": "web", "depth": "fast"})
    web.web_search({"query": "loi climat"}, ctx)
    assert asked == ["loi climat"] and "scope" not in ctx.step_info
    asked.clear()
    ctx = _ctx(h, {"sources": "anything"})
    web.web_search({"query": "loi climat"}, ctx)
    assert asked == ["loi climat"] and "scope" not in ctx.step_info


def test_the_chat_body_accepts_known_values_only():
    from birds.web.server import ChatBody

    body = ChatBody(messages=[{"role": "user", "content": "x"}], search={"sources": "academic", "depth": "deep"})
    assert body.search.model_dump() == {"sources": "academic", "depth": "deep"}
    for bad in ({"sources": "evil"}, {"depth": "max"}, {"sources": "web", "site": "x.example"}):
        with pytest.raises(ValidationError):
            ChatBody(messages=[{"role": "user", "content": "x"}], search=bad)


def test_the_step_line_names_the_sources_searched():
    from types import SimpleNamespace

    from birds.web.backends import HarnessBackend

    assert SC.label({"sources": "public", "depth": "deep"}, "fr") == "Sources publiques · Approfondi"
    assert SC.label({"sources": "academic", "depth": "fast"}, "en") == "Academic · Quick"
    assert SC.label(None) == ""
    info = {"scope": {"sources": "public", "depth": "fast"}, "label": "SearXNG"}
    step = SimpleNamespace(tool="web_search", arguments={"query": "loi climat"}, error=None, info=info,
                           result="1. Loi Climat", chars=13, flags=[], decision="allow", seconds=0.1)  # fmt: skip
    ev = HarnessBackend._step_event(0, step, "fr")
    assert "Sources publiques · Rapide" in str(ev.data if hasattr(ev, "data") else ev)
