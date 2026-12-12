"""The licensed-first search chain (docs/SEARCH.md, « Ordre de la chaîne et coût »; docs/measures/
search-scalable-2026-12-02.md): Brave's licensed API first when its key is set, SearXNG the free fallback and the first
news source, the operator's monthly cap counted across instances in the shared store (tools/search_spend.py), an
alert in the owner's console from 80 %, quota answers (402, 429 « monthly ») opening the breaker, the same query
never sent twice at once. Recorded fixtures of each tier through httpx.MockTransport; no network."""

from __future__ import annotations

import json
import logging
import threading
import time

import httpx
import pytest

from birds.harness.tools import search as S
from birds.harness.tools import search_budget as B
from birds.harness.tools import search_spend as P
from birds.web.quota import MemoryStore

# ---------------------------------------------------------------- recorded fixtures, one per tier

BRAVE_WEB = {"web": {"results": [
    {"title": "Prix des carburants : le gazole à 1,62 €", "url": "https://www.prix-carburants.gouv.fr/actu-gazole",
     "description": "Le prix moyen du gazole en France cette semaine.", "page_age": "2026-12-01T08:00:00"},
    {"title": "Gazole : les prix baissent encore", "url": "https://www.francetvinfo.fr/economie/gazole-prix.html",
     "description": "Le gazole recule pour la troisième semaine.", "age": "1 day ago"},
    {"title": "Carburants : où trouver le gazole le moins cher", "url": "https://www.lefigaro.fr/conso/gazole",
     "description": "Comparatif des stations, prix du gazole."},
]}}  # fmt: skip
SEARXNG_WEB = {"results": [
    {"title": "Prix du gazole aujourd'hui", "url": "https://www.carbu.com/france/prix-gazole", "engines": ["bing"],
     "content": "Prix du gazole en France, station par station."},
    {"title": "Gazole : prix moyen", "url": "https://www.ouest-france.fr/economie/gazole", "engines": ["yahoo"],
     "content": "Le prix du gazole a baissé."},
    {"title": "Gazole — Wikipédia", "url": "https://fr.wikipedia.org/wiki/Gazole", "engines": ["wikipedia"],
     "content": "Le gazole est un carburant."},
], "unresponsive_engines": []}  # fmt: skip
SEARXNG_NEWS = {"results": [
    {"title": "Le gazole recule", "url": "https://www.lemonde.fr/economie/article/2026/12/02/gazole_1.html",
     "publishedDate": "2026-12-02T07:00:00", "source": "Le Monde"},
]}  # fmt: skip
BRAVE_NEWS = {"results": [
    {"title": "Gazole : nouvelle baisse", "url": "https://www.lesechos.fr/industrie/gazole-baisse-2026",
     "page_age": "2026-12-02T06:00:00", "meta_url": {"hostname": "www.lesechos.fr"}},
]}  # fmt: skip
TAVILY = {"results": [
    {"title": "Prix du gazole", "url": "https://www.capital.fr/conso/gazole", "content": "Le gazole à 1,62 €."},
    {"title": "Gazole en baisse", "url": "https://www.leparisien.fr/economie/gazole", "content": "Prix du gazole."},
    {"title": "Gazole, carte des prix", "url": "https://www.carbu.com/gazole", "content": "Gazole station."},
]}  # fmt: skip
Q = "prix du gazole"


def _json(body, status: int = 200, headers: dict | None = None) -> httpx.Response:
    return httpx.Response(status, content=json.dumps(body).encode(),
                          headers={"content-type": "application/json", **(headers or {})})  # fmt: skip


class Engines:
    """Each tier's fixture, or a fault: ``brave`` / ``searxng`` / ``tavily`` = "ok" | a status | "timeout"."""

    def __init__(self, **faults):
        self.faults = {"brave": "ok", "searxng": "ok", "tavily": "ok", **faults}
        self.calls: list[str] = []
        self.lock = threading.Lock()
        self.delay = 0.0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        news = "news" in path or req.url.params.get("categories") == "news"
        who = "brave" if "brave.com" in host else "tavily" if "tavily" in host else "searxng"
        with self.lock:
            self.calls.append(who + ("_news" if news else ""))
        if self.delay:
            time.sleep(self.delay)
        fault = self.faults[who]
        if fault == "timeout":
            raise httpx.ReadTimeout("simulated", request=req)
        if fault == "429q":
            return _json({}, 429, {"x-ratelimit-remaining": "1, 0", "x-ratelimit-reset": "1, 86400"})
        if isinstance(fault, int):
            return _json({"error": "x"}, fault)
        if who == "brave":
            return _json(BRAVE_NEWS if news else BRAVE_WEB)
        if who == "tavily":
            return _json(TAVILY)
        return _json(SEARXNG_NEWS if news else SEARXNG_WEB)


def cfg(**kw):
    from types import SimpleNamespace

    d = dict(searxng_url="https://sx.test", searxng_urls=(), brave_api_key="k", tavily_api_key=None,
             search_relay_url=None, search_relay_token=None, search_default="wikipedia", search_contact=None,
             kiwix_url=None, kiwix_book=None, searxng_key=None)  # fmt: skip
    d.update(kw)
    return SimpleNamespace(**d)


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    # the spend guard is tested with the licensed tier first (BIRD_SEARCH_PRIMARY=licensed); the default order
    # (SearXNG first, Brave the paid fallback: owner decision 02/12/2026) is checked on its own below
    monkeypatch.setenv("BIRD_SEARCH_PRIMARY", "licensed")
    monkeypatch.delenv("BIRD_BRAVE_MONTHLY_CAP", raising=False)
    monkeypatch.delenv("BIRD_TAVILY_MONTHLY_CAP", raising=False)
    monkeypatch.setenv("BIRD_SEARXNG_FALLBACK", "")
    S.reset_state()
    for s in P.SPEND.values():
        s.store = None
    yield
    S.reset_state()


def chain(engines: Engines, **kw):
    return S.make_search(cfg(**kw), httpx.Client(transport=httpx.MockTransport(engines)))


# ---------------------------------------------------------------- order of the chain


def test_brave_is_asked_first_when_its_key_is_set_and_searxng_is_not_asked_after_a_good_answer():
    e = Engines()
    s = chain(e)
    assert [b.name for b in S.chain(s)] == ["brave", "searxng", "wikipedia"]
    got, info = s.search_with_info(Q, 3, lang="fr")
    assert info["label"] == "Brave Search" and "fallback_from" not in info
    assert got[0]["url"].startswith("https://www.prix-carburants.gouv.fr/")
    assert e.calls == ["brave"]  # one billed request, no scraping engine asked


def test_without_a_brave_key_or_with_the_rollback_switch_searxng_comes_first(monkeypatch):
    assert [b.name for b in S.chain(chain(Engines(), brave_api_key=None))] == ["searxng", "wikipedia"]
    monkeypatch.setenv("BIRD_SEARCH_PRIMARY", "searxng")
    assert [b.name for b in S.chain(chain(Engines()))] == ["searxng", "brave", "wikipedia"]


def test_tavily_is_the_second_licensed_provider_after_the_free_tier():
    s = chain(Engines(), tavily_api_key="t")
    assert [b.name for b in S.chain(s)] == ["brave", "searxng", "tavily", "wikipedia"]
    e = Engines(brave=402, searxng=502)
    got, info = chain(e, tavily_api_key="t").search_with_info(Q, 3, lang="fr")
    assert info["label"] == "Tavily" and [t["code"] for t in info["tried"]][:2] == ["search_quota", "search_failed"]
    assert P.SPEND["tavily"].used() == 1 and P.SPEND["brave"].used() == 0  # a refused request is never billed


# ---------------------------------------------------------------- quota answers and the breaker


@pytest.mark.parametrize("fault,code", [(402, "search_quota"), ("429q", "search_quota"), (401, "search_unauthorized")])
def test_a_quota_or_a_refused_key_goes_to_searxng_and_opens_the_breaker_at_once(fault, code):
    e = Engines(brave=fault)
    s = chain(e)
    got, info = s.search_with_info(Q, 3, lang="fr")
    assert info["label"] == "SearXNG" and info["fallback_from"] == "Brave Search" and info["fallback_code"] == code
    assert got and B.BREAKERS.is_open(B.key_of(S.chain(s)[0]))
    e.calls.clear()
    _, info = s.search_with_info("autre question sur le gazole", 3, lang="fr")
    assert e.calls == ["searxng"] and info["tried"][0]["code"] == "circuit_open"  # Brave not asked again


def test_brave_timeout_then_searxng_within_the_budget():
    e = Engines(brave="timeout")
    got, info = chain(e).search_with_info(Q, 3, lang="fr", deadline=B.Deadline(9.0))
    assert info["label"] == "SearXNG" and info["tried"][0]["code"] == "timeout" and got


# ---------------------------------------------------------------- the monthly cap


def test_the_monthly_cap_stops_brave_and_searxng_answers_without_a_breaker(monkeypatch, caplog):
    monkeypatch.setenv("BIRD_BRAVE_MONTHLY_CAP", "5")
    e = Engines()
    s = chain(e)
    with caplog.at_level(logging.WARNING, logger="bird.search"):
        for i in range(5):
            s.search_with_info(f"{Q} {i}", 3, lang="fr")
    assert e.calls == ["brave"] * 5
    levels = [json.loads(r.getMessage())["level"] for r in caplog.records if "search_spend" in r.getMessage()]
    assert levels == ["alert", "cap"]  # one line at 80 %, one at 100 %, never the query
    assert all(Q not in r.getMessage() for r in caplog.records)
    e.calls.clear()
    got, info = s.search_with_info(f"{Q} 6", 3, lang="fr")
    assert e.calls == ["searxng"] and got
    assert info["tried"][0]["code"] == "search_budget" and info["fallback_code"] == "search_budget"
    assert not B.BREAKERS.is_open(B.key_of(S.chain(s)[0]))  # a cap is no outage
    snap = P.SPEND["brave"].snapshot()
    assert snap["exhausted"] and snap["alert"] and snap["used"] == 5 and snap["cap"] == 5


def test_no_cap_means_no_limit_but_the_spend_is_still_counted():
    s = chain(Engines())
    for i in range(3):
        s.search_with_info(f"{Q} {i}", 3, lang="fr")
    snap = P.SPEND["brave"].snapshot()
    assert snap["cap"] is None and snap["used"] == 3 and not snap["alert"]
    assert P.snapshot() == [snap]


def test_the_spend_is_shared_by_every_instance_through_the_store(monkeypatch):
    monkeypatch.setenv("BIRD_BRAVE_MONTHLY_CAP", "100")
    store = MemoryStore()
    a = P.MonthlySpend("brave", "BIRD_BRAVE_MONTHLY_CAP", store=store)
    b = P.MonthlySpend("brave", "BIRD_BRAVE_MONTHLY_CAP", store=store)
    for _ in range(30):
        a.spend()
    for _ in range(55):
        b.spend()
    assert a.flush() and b.flush()
    assert b.used() == 85 and a.flush() and a.used() == 85  # each instance reads the deployment's total
    key = f"spend:brave:{a.month}"
    assert store.pipeline([["GET", key]]) == ["85"]
    assert a.snapshot()["alert"] and not a.snapshot()["exhausted"] and a.snapshot()["shared"]
    for _ in range(15):
        b.spend()
    b.flush()
    a.flush()
    assert not a.allow() and not b.allow()


def test_each_billed_request_reaches_the_store_at_once_a_serverless_instance_may_not_live_longer(monkeypatch):
    monkeypatch.setenv("BIRD_BRAVE_MONTHLY_CAP", "100")
    store = MemoryStore()
    a = P.MonthlySpend("brave", "BIRD_BRAVE_MONTHLY_CAP", store=store)
    a.spend()
    a.thread.join(2)
    key = f"spend:brave:{a.month}"
    assert store.pipeline([["GET", key]]) == ["1"]  # no batch kept back on a process that may be dropped now


def test_a_cold_instance_reads_the_deployment_total_before_its_first_paid_request(monkeypatch):
    monkeypatch.setenv("BIRD_BRAVE_MONTHLY_CAP", "5")
    store = MemoryStore()
    old = P.MonthlySpend("brave", "BIRD_BRAVE_MONTHLY_CAP", store=store)
    old.spend(5)
    old.flush()
    cold = P.MonthlySpend("brave", "BIRD_BRAVE_MONTHLY_CAP", store=store)
    assert not cold.allow() and cold.used() == 5  # the cap is known before a single request is sent


def test_an_empty_answer_is_shared_with_the_identical_search_waiting_for_it():
    class Empty(Engines):
        def __call__(self, req):
            super().__call__(req)
            return _json({"web": {"results": []}} if "brave.com" in req.url.host else {"results": []})

    e = Empty()
    e.delay = 0.2
    s = chain(e, search_default="none")
    out = []
    ts = [threading.Thread(target=lambda: out.append(s.search_with_info(Q, 3, lang="fr"))) for _ in range(3)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(out) == 3 and all(r[0] == [] for r in out)
    assert e.calls.count("brave") == 1  # an empty answer is not cached: the waiters still pay nothing


def test_a_store_that_fails_is_left_alone_and_the_count_is_kept():
    class Down:
        calls = 0

        def pipeline(self, cmds):
            Down.calls += 1
            raise RuntimeError("store down")

    s = P.MonthlySpend("brave", "BIRD_BRAVE_MONTHLY_CAP", store=Down())
    s.unsent = 3
    assert s.sync() is False and s.used() == 3  # nothing lost
    assert s.sync() is False and Down.calls == 1  # paused: no second request for PAUSE_S
    s.spend()
    assert s.thread is None and Down.calls == 1 and s.used() == 4  # nor a thread per search while it is paused
    assert s.allow()  # fail open: the provider's own quota stays the hard limit


def test_a_new_month_starts_from_zero(monkeypatch):
    monkeypatch.setenv("BIRD_BRAVE_MONTHLY_CAP", "2")
    wall = [time.mktime((2026, 12, 31, 23, 0, 0, 0, 0, 0))]
    s = P.MonthlySpend("brave", "BIRD_BRAVE_MONTHLY_CAP", wall=lambda: wall[0])
    s.spend(2)
    assert not s.allow() and s.month == "2026-12"
    wall[0] += 2 * 3600
    assert s.allow() and s.used() == 0 and s.month == "2027-01"


def test_cap_values_are_read_safely(monkeypatch):
    for raw, want in (("", 0), ("abc", 0), ("-4", 0), ("20000", 20000), ("1e4", 10000)):
        monkeypatch.setenv("BIRD_BRAVE_MONTHLY_CAP", raw)
        assert P.cap_from_env("BIRD_BRAVE_MONTHLY_CAP") == want


# ---------------------------------------------------------------- headlines: free first


def test_headlines_ask_searxng_first_even_with_brave_first_for_the_web():
    e = Engines()
    got, label, code = S.news(chain(e), "actualités", 5, lang="fr")
    assert label == "SearXNG" and code == "" and e.calls == ["searxng_news"]
    e2 = Engines(searxng=502)
    got, label, code = S.news(chain(e2), "actualités économie", 5, lang="fr")  # another query: the first is cached 15 min
    assert label == "Brave Search" and got[0]["outlet"] == "www.lesechos.fr"
    assert P.SPEND["brave"].used() == 1  # Brave News is billed and counted too


def test_brave_news_is_not_asked_past_the_cap(monkeypatch):
    monkeypatch.setenv("BIRD_BRAVE_MONTHLY_CAP", "1")
    P.SPEND["brave"].spend(1)
    e = Engines(searxng=502)
    got, label, code = S.news(chain(e), "actualités", 5, lang="fr")
    assert got == [] and code == "unavailable" and "brave_news" not in e.calls


# ---------------------------------------------------------------- the same query never paid twice


def test_two_identical_searches_at_once_send_one_request():
    e = Engines()
    e.delay = 0.2
    s = chain(e)
    out = []
    ts = [threading.Thread(target=lambda: out.append(s.search_with_info(Q, 3, lang="fr"))) for _ in range(3)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert e.calls == ["brave"] and len(out) == 3
    assert sum(1 for _, info in out if info.get("cached")) == 2
    assert all(r[0][0]["url"] == out[0][0][0]["url"] for r in out)


def test_an_alternative_query_with_the_same_words_is_not_searched_twice():
    e = Engines()
    got, info = S.search_many(chain(e), [Q, "Prix du  GAZOLE"], 3, lang="fr")
    assert e.calls == ["brave"] and got and "alt_query" not in info


# ---------------------------------------------------------------- the owner's console and the health page


def test_admin_services_shows_the_budget_and_its_alert(monkeypatch):
    pytest.importorskip("fastapi")
    from fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase
    from fastapi.testclient import TestClient

    from birds.web.server import create_app
    from birds.web.settings import Settings

    monkeypatch.setenv("BIRD_BRAVE_MONTHLY_CAP", "10")
    fake = FakeSupabase(fixed_code="123456")
    # create_app starts a background sync. Supply the in-memory store before that first read.
    store = MemoryStore()
    store.pipeline([["INCRBY", f"spend:brave:{P.month_of(time.time())}", 7]])  # the other instances' spend
    monkeypatch.setattr("birds.web.quota.store_from", lambda settings: store)
    app = create_app(Settings(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=b"k" * 32,
                              supabase_url=URL, supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE,
                              admin_code="owner-console-code-2026", accounts=False))  # fmt: skip
    app.state.accounts.auth._client = fake.client()
    assert P.SPEND["brave"].store is store
    P.SPEND["brave"].spend(1)
    c = TestClient(app)
    assert c.post("/api/admin/session", json={"code": "owner-console-code-2026"}).status_code == 200
    got = c.get("/api/admin/services").json()
    brave = next(b for b in got["budgets"] if b["provider"] == "brave")
    assert brave["used"] == 8 and brave["cap"] == 10 and brave["alert"] and not brave["exhausted"]
    assert brave["shared"] is True and set(brave) == {"provider", "month", "cap", "used", "share", "alert",
                                                      "exhausted", "shared"}  # counters only  # fmt: skip


def test_health_lists_the_spend():
    from birds.web.server import search_chain_health

    P.SPEND["brave"].spend(2)
    assert search_chain_health()["spend"][0]["used"] == 2


def test_the_budget_code_has_words_for_the_person():
    from birds.web import backends

    assert "budget" in backends._SEARCH_CODES["search_budget"][0].lower()
    assert backends._TRAIL_WORDS["search_budget"][1] == "monthly budget reached"


def test_by_default_searxng_comes_first_and_brave_is_the_paid_fallback(monkeypatch):
    """Owner decision (02/12/2026): « Brave doit rester secondaire »: without BIRD_SEARCH_PRIMARY, SearXNG first."""
    monkeypatch.delenv("BIRD_SEARCH_PRIMARY", raising=False)
    assert S.search_primary() == "searxng"
    monkeypatch.setenv("BIRD_SEARCH_PRIMARY", "licensed")
    assert S.search_primary() == "licensed"
