"""The web search chain under outages (audit of 02/12/2026): two SearXNG instances hedged and merged, one time budget
for the whole chain, circuit breakers, a trace of every step, weak answers merged with the next engine, Wikipedia's
twin APIs on any failure, the relay's real error codes. HTTP is httpx.MockTransport; time is the search bench's
scaled clock (tests/support/search_sim.py). No network."""

from __future__ import annotations

import json
import time
from types import SimpleNamespace

import httpx
import pytest
from support import search_sim as sim

from birds.harness import wikimedia
from birds.harness.tools import search as S
from birds.harness.tools import search_budget as B
from birds.harness.tools import search_rank as R
from birds.harness.tools import web as W

ROW = {"id": "t-1", "cat": "news", "lang": "fr", "query": "prix du gazole aujourd'hui", "recency": "day",
       "keywords": ["gazole"], "good_domains": ["prix-carburants.gouv.fr", "francetvinfo.fr", "lefigaro.fr"],
       "bad_domains": ["bing.com"]}  # fmt: skip
FACT = {"id": "t-2", "cat": "facts", "lang": "fr", "query": "hauteur de la tour Eiffel", "recency": "none",
        "keywords": ["eiffel"], "good_domains": ["toureiffel.paris", "larousse.fr", "wikipedia.org"],
        "bad_domains": ["bing.com"]}  # fmt: skip


@pytest.fixture(autouse=True)
def searxng_first(monkeypatch):
    """These tests are about SearXNG itself (the pool, hedging, merges, breakers) with Brave as its backup: the order
    of before the licensed-first chain (BIRD_SEARCH_PRIMARY=searxng). The default order: tests/test_search_spend.py."""
    monkeypatch.setenv("BIRD_SEARCH_PRIMARY", "searxng")


@pytest.fixture(autouse=True)
def scaled_time(monkeypatch):
    # 1 simulated second = 0.1 s here (the bench uses 0.02): thread overheads stay small even on a loaded test machine
    monkeypatch.setattr(sim, "SCALE", 0.1)
    monkeypatch.setattr(B, "CLOCK", sim.vclock)
    monkeypatch.setattr(B, "REAL_PER_SECOND", 0.1)
    monkeypatch.setattr(time, "sleep", sim.vsleep)


def chain_for(faults: dict, rows=(ROW, FACT), **cfg):
    world = sim.World(list(rows), faults)
    http = httpx.Client(transport=httpx.MockTransport(world.handler))
    return S.make_search(sim.config(**cfg), http), world


def run(search, row=ROW, **args):
    ctx = sim.context(search, row)
    t0 = sim.vclock()
    try:
        text, err = W.web_search({"query": row["query"], **args}, ctx), None
    except W.ToolError as e:
        text, err = "", str(e)
    return text, err, ctx.step_info or {}, sim.vclock() - t0


# ---------------------------------------------------------------- configuration: every instance is read


def test_settings_read_the_second_and_third_instances():
    from birds.web.settings import Settings

    s = Settings.from_env({"BIRD_SEARXNG_URL": "https://a.example", "BIRD_SEARXNG_URL_2": "https://b.example/",
                           "BIRD_SEARXNG_URLS": "https://c.example, https://b.example, ftp://x",
                           "BIRD_SEARXNG_KEY": "k" * 30})  # fmt: skip
    assert s.searxng_url == "https://a.example" and s.searxng_urls == ("https://b.example", "https://c.example")
    assert "kkkk" not in repr(s)
    from birds.web.server import harness_config

    hc = harness_config(s)
    assert hc["searxng_urls"] == ("https://b.example", "https://c.example") and hc["searxng_key"] == "k" * 30


def test_two_urls_make_a_pool_and_the_key_header_is_sent():
    seen = []

    def handler(req):
        seen.append((req.url.host, req.headers.get("x-bird-search-key")))
        return httpx.Response(200, json={"results": [], "unresponsive_engines": []})

    cfg = sim.config(brave_api_key=None, searxng_key="gate-key-123")
    s = S.make_search(cfg, httpx.Client(transport=httpx.MockTransport(handler)))
    pool = S.chain(s)[0]
    assert isinstance(pool, S.SearxngPool) and [b.label for b in pool.backends] == ["SearXNG", "SearXNG 2"]
    assert "gate-key" not in repr(pool.backends[0])
    s.search("q", 3, "fr")
    assert all(k == "gate-key-123" for h, k in seen if h.startswith("sx"))


def test_the_first_instance_turns_at_each_call():
    s, world = chain_for({"sx1": "healthy", "sx2": "healthy"})
    S.chain(s)[0].hedge_after = 1000.0  # rotation only: no hedge, whatever the load of the test machine
    for row in (ROW, FACT, ROW, FACT):
        S.reset_state()  # no cache: each call reaches an instance
        run(s, row)
    assert world.calls["sx1"] == 2 and world.calls["sx2"] == 2


# ---------------------------------------------------------------- hedging and fusion


def test_a_slow_instance_is_hedged_and_the_fast_one_wins():
    s, world = chain_for({"sx1": "prod", "sx2": "healthy"})  # instance 1 takes 4.1 s, instance 2 0.8 s
    S.chain(s)[0]._turn = 0
    text, err, info, secs = run(s)
    assert not err and "prix-carburants.gouv.fr" in text
    assert secs < 3.9, secs  # 1.5 s of patience, then instance 2 answers in 0.8 s (instance 1: 4.1 s)
    assert world.calls["sx2"] == 1 and "brave" not in world.calls


def test_a_captcha_instance_is_merged_with_the_good_one():
    s, world = chain_for({"sx1": "captcha", "sx2": "healthy"})
    S.chain(s)[0]._turn = 0
    text, err, info, secs = run(s)
    assert not err and "prix-carburants.gouv.fr" in text and "bing.com" not in text and "wikidata" not in text
    assert world.calls["sx2"] == 1 and "brave" not in world.calls and secs < 3.9  # hedged at 1.5 s


def test_both_instances_down_falls_back_to_brave_with_the_trace():
    s, world = chain_for({"sx1": "down", "sx2": "down"})
    text, err, info, _ = run(s)
    assert not err and info["label"] == "Brave Search" and info["fallback_from"] == "SearXNG"
    assert [t["label"] for t in info["tried"]][:3] == ["SearXNG", "SearXNG 2", "Brave Search"]
    assert info["tried"][0]["code"] == "search_failed"


def test_rrf_dedupes_tracking_copies_caps_domains_and_is_deterministic():
    a = [{"title": "A", "url": "https://www.x.fr/a/?utm_source=bing#top"}, {"title": "B", "url": "https://x.fr/b"},
         {"title": "C", "url": "https://x.fr/c"}, {"title": "D", "url": "https://y.fr/d"}]  # fmt: skip
    b = [{"title": "A2", "url": "http://x.fr/a", "date": "2026-11-30"}, {"title": "E", "url": "https://z.fr/e"}]
    out = R.rrf([("searxng", a), ("brave", b)])
    # Σ w/(60 + rank): Brave (1.1) ranks z.fr/e above SearXNG's x.fr/b; x.fr/c is the third of its domain
    assert [r["url"] for r in out] == ["https://www.x.fr/a/?utm_source=bing#top", "https://z.fr/e",
                                       "https://x.fr/b", "https://y.fr/d"]  # fmt: skip
    assert out[0]["date"] == "2026-11-30" and out[0]["engine"] == "searxng"  # the copy's date is kept
    assert R.rrf([("searxng", a), ("brave", b)]) == out
    assert R.canonical("HTTPS://M.Example.org/amp/?fbclid=1&q=2#x") == "https://example.org?q=2"


def test_engine_links_only_count_as_nothing_and_the_next_backend_answers():
    def handler(req):
        if req.url.host.startswith("sx"):
            return httpx.Response(200, json={"results": [{"title": "x", "url": "https://www.bing.com/ck/a?u=1"},
                                                         {"title": "y", "url": "https://in.bing.com/"}]})  # fmt: skip
        return sim.World([ROW]).handler(req)

    s = S.make_search(sim.config(searxng_urls=()), httpx.Client(transport=httpx.MockTransport(handler)))
    text, err, info, _ = run(s)
    assert not err and "bing.com" not in text and info["label"] == "Brave Search"
    assert info["tried"][0]["code"] == "empty"


def test_null_results_are_empty_not_a_crash():
    def handler(req):
        if req.url.host.startswith("sx"):
            return httpx.Response(200, json={"results": None})
        return sim.World([ROW]).handler(req)

    s = S.make_search(sim.config(searxng_urls=()), httpx.Client(transport=httpx.MockTransport(handler)))
    text, err, info, _ = run(s)
    assert not err and info["label"] == "Brave Search" and info["fallback_code"] == "empty"


# ---------------------------------------------------------------- Brave, Tavily: every code in the trace


@pytest.mark.parametrize(("fault", "code"), [("401", "search_unauthorized"), ("402", "search_quota"),
                                             ("429q", "search_quota"), ("timeout", "timeout")])  # fmt: skip
def test_brave_failures_stay_visible_in_the_trace(fault, code):
    s, _ = chain_for({"sx1": "down", "sx2": "down", "brave": fault}, rows=(FACT,))
    text, err, info, _ = run(s, FACT)
    assert not err and info["backend"] == "wikipedia"
    assert {"label": "Brave Search", "code": code} in info["tried"]


def test_brave_per_second_limit_retries_once_only_with_budget():
    hits = []

    def handler(req):
        hits.append(req.url.host)
        return httpx.Response(429, headers={"x-ratelimit-remaining": "0, 900", "x-ratelimit-reset": "1, 86400"})

    b = S.BraveBackend("k", httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda s: None)
    with pytest.raises(S.SearchError):
        b.search("q", 3, deadline=B.Deadline(10.0))
    assert len(hits) == 2
    hits.clear()
    with pytest.raises(S.SearchError):
        b.search("q", 3, deadline=B.Deadline(2.0))  # no room for the wait: no retry
    assert len(hits) == 1


def test_tavily_432_is_a_quota():
    t = S.TavilyBackend("k", httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(432, json={}))))
    with pytest.raises(S.SearchError) as e:
        t.search("q", 3, "fr")
    assert e.value.code == "search_quota"


# ---------------------------------------------------------------- Wikipedia: the twin API on any failure


@pytest.mark.parametrize("fault", ["500", "timeout", "maxlag"])
def test_wikipedia_action_failures_go_to_rest(fault):
    s, world = chain_for({"sx1": "down", "sx2": "down", "brave": "402", "wiki_action": fault}, rows=(FACT,))
    text, err, info, _ = run(s, FACT)
    assert not err and "wikipedia.org" in text and info["backend"] == "wikipedia" and info.get("via") == "rest"
    assert world.calls.get("wiki_rest") == 1


def test_wikipedia_connection_refused_goes_to_rest():
    def handler(req):
        if "api.php" in req.url.path:
            raise httpx.ConnectError("refused", request=req)
        return sim.World([FACT]).handler(req)

    w = S.WikipediaBackend(httpx.Client(transport=httpx.MockTransport(handler)), enterprise=False)
    w.enterprise = None
    assert w.search("tour Eiffel", 3)[0]["title"] == "Eiffel" and w.last["via"] == "rest"


def test_no_maxlag_parameter_any_more():
    seen = {}

    def handler(req):
        seen.update(dict(req.url.params))
        return sim.World([FACT]).handler(req)

    S.WikipediaBackend(httpx.Client(transport=httpx.MockTransport(handler))).search("tour Eiffel", 3)
    assert "maxlag" not in seen


class _Ent:
    def __init__(self, error=None):
        self.titles, self.error = [], error

    def article(self, http, title, lang, cfg=None, deadline=None):
        self.titles.append(title)
        if self.error:
            raise self.error
        return {"name": title, "abstract": "Résumé."}


def _wiki_down(opensearch_title=None):
    def handler(req):
        if req.url.params.get("action") == "opensearch" and opensearch_title:
            return httpx.Response(200, json=["q", [opensearch_title], [""], [""]])
        return httpx.Response(503, headers={"retry-after": "60"})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_enterprise_looks_up_the_title_opensearch_gives_for_a_natural_question():
    ent = _Ent()
    w = S.WikipediaBackend(_wiki_down("Tour Eiffel"), enterprise=ent, sleep=lambda s: None)
    out = w.search("quelle est la hauteur de la tour Eiffel en mètres", 3)
    assert ent.titles == ["Tour Eiffel"] and out[0]["title"] == "Tour Eiffel" and w.last["via"] == "enterprise"


def test_enterprise_is_not_asked_with_a_long_question_and_no_title():
    ent = _Ent()
    w = S.WikipediaBackend(_wiki_down(), enterprise=ent, sleep=lambda s: None)
    with pytest.raises(S.SearchError):
        w.search("quelle est la hauteur de la tour Eiffel en mètres", 3)
    assert ent.titles == []


def test_enterprise_refused_credentials_are_a_trace_code_not_silence():
    ent = _Ent(error=wikimedia.WikimediaError("wikipedia_enterprise_auth"))
    w = S.WikipediaBackend(_wiki_down(), enterprise=ent, sleep=lambda s: None)
    with pytest.raises(S.SearchError) as e:
        w.search("tour Eiffel", 3)
    assert {"backend": "wikipedia", "label": "Wikimedia Enterprise", "code": "wikipedia_enterprise_auth"} in e.value.tried


def test_kiwix_down_reads_as_the_copy_and_a_pinned_book_gives_its_language():
    k = S.KiwixBackend("http://kiwix.local", httpx.Client(), book="wikipedia_fr_all_maxi")
    assert k.book_lang == "fr" and k.label_for("fr") == "Wikipédia (copie Kiwix)"
    xml = (b'<?xml version="1.0"?><rss><channel><item><title>Lyon</title><link>/content/wikipedia_fr_all_maxi/A/Lyon'
           b'</link><description>Ville</description></item></channel></rss>')  # fmt: skip
    k.http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=xml)))
    out = k.search("Lyon", 3, lang="en")  # an English chat with a French book: French links
    assert out[0]["url"] == "https://fr.wikipedia.org/wiki/Lyon"


# ---------------------------------------------------------------- one budget, breakers


def test_everything_timing_out_ends_within_the_budget():
    s, _ = chain_for({"sx1": "timeout", "sx2": "timeout", "brave": "timeout", "wiki": "timeout"})
    text, err, info, secs = run(s)
    assert err and err.startswith("Search unavailable (all engines failed)") and secs <= B.BUDGET_S + 0.6, secs
    assert info["code"] == "search_unavailable" and info["tried"]


def test_the_worst_case_of_the_audit_ends_within_the_budget():
    """scen4: SearXNG slow and unresponsive, fallback engines timing out, Brave 429 then timeout, Wikipedia 429 with
    Retry-After 3 then timeout: 59.8 s before; now within the budget."""
    def handler(req):
        h = req.url.host
        if h.startswith("sx"):  # 5.9 s, or its own timeout when shorter (as a real slow instance)
            limit = (req.extensions.get("timeout") or {}).get("read") or 30
            sim.vsleep(min(5.9, limit))
            if limit < 5.9:
                raise httpx.ReadTimeout("slow", request=req)
            return httpx.Response(200, json={"results": [], "unresponsive_engines": [["bing", "timeout"]]})
        if "brave" in h:
            return httpx.Response(429, headers={"x-ratelimit-reset": "1, 9", "x-ratelimit-remaining": "0, 5"})
        if "api.php" in req.url.path:
            return httpx.Response(429, headers={"retry-after": "3"})
        sim.vsleep((req.extensions.get("timeout") or {}).get("read") or 5)
        raise httpx.ReadTimeout("slow", request=req)

    s = S.make_search(sim.config(), httpx.Client(transport=httpx.MockTransport(handler)))
    text, err, info, secs = run(s)
    assert err and secs <= B.BUDGET_S + 0.6, secs


def test_a_breaker_opens_after_two_hard_failures_and_closes_after_120_s():
    s, world = chain_for({"sx1": "down", "sx2": "down"})
    run(s)
    B.CACHE.reset()
    run(s, FACT)
    calls = dict(world.calls)
    B.CACHE.reset()
    text, err, info, _ = run(s)
    assert world.calls["sx1"] == calls["sx1"] and world.calls["sx2"] == calls["sx2"]  # set aside: not asked
    assert [t["code"] for t in info["tried"][:2]] == ["circuit_open", "circuit_open"]
    key = B.key_of(S.chain(s)[0].backends[0])
    assert B.BREAKERS.is_open(key)
    B.BREAKERS.state[key]["until"] = B.now() - 1  # 120 s later
    assert not B.BREAKERS.is_open(key)


def test_a_quota_with_retry_after_keeps_the_backend_aside_that_long():
    B.BREAKERS.record("brave|", "search_quota", retry_after=3600)
    assert B.BREAKERS.is_open("brave|") and 3500 < B.BREAKERS.left("brave|") <= 3600
    snap = B.BREAKERS.snapshot()
    assert snap == [{"backend": "brave", "open": True, "fails": 1, "code": "search_quota", "retry_in_s": 3600}]


def test_the_cache_answers_a_repeated_query_and_keeps_results_only():
    s, world = chain_for({"sx1": "healthy", "sx2": "healthy"})
    run(s)
    n = sum(world.calls.values())
    text, err, info, _ = run(s)
    assert sum(world.calls.values()) == n and info.get("cached") is True
    assert B.STATS.snapshot()["events"]["cache_hit"] == 1
    assert all(len(k) == 64 for k in B.CACHE.rows)  # a hash, never the query in clear
    for _, (_results, cached), *_ in B.CACHE.rows.values():
        assert "tried" not in cached and set(cached) <= {"backend", "label", "engines", "down", "asked", "instances",
                                                        "merged", "fallback_from", "fallback_code"}  # fmt: skip


# ---------------------------------------------------------------- language, freshness, the model's arguments


def test_language_country_and_freshness_reach_the_engines():
    seen = {}

    def handler(req):
        seen[req.url.host.split(".")[0]] = dict(req.url.params)
        return sim.World([ROW]).handler(req)

    s = S.make_search(sim.config(searxng_urls=()), httpx.Client(transport=httpx.MockTransport(handler)))
    S.search_with_info(s, "prix", 5, "fr", recency="day")
    assert seen["sx1"]["language"] == "fr-FR" and seen["sx1"]["time_range"] == "day"
    brave = S.BraveBackend.params("prix", 5, "fr", "week")
    assert (brave["country"], brave["search_lang"], brave["ui_lang"], brave["freshness"]) == ("FR", "fr", "fr-FR", "pw")
    assert S.BraveBackend.params("price", 5, "en", None)["country"] == "US"


def test_tavily_gets_its_country_and_time_range():
    seen = {}

    def handler(req):
        seen.update(json.loads(req.content))
        return httpx.Response(200, json={"results": []})

    S.TavilyBackend("k", httpx.Client(transport=httpx.MockTransport(handler))).search("q", 3, "fr", recency="month")
    assert seen["country"] == "france" and seen["time_range"] == "month"


def test_dates_are_kept_and_the_model_sees_the_day():
    s, _ = chain_for({"sx1": "healthy", "sx2": "healthy"})
    text, err, info, _ = run(s)
    assert text.startswith("Today's date: ") and "(2026-11-28)" in text
    assert info["results"][0]["date"] == "2026-11-28"


def test_recency_from_the_model_wins_and_the_hint_only_fills_a_gap():
    ctx = SimpleNamespace(request="prix du gazole aujourd'hui")
    assert W.recency_of({"query": "x", "recency": "month"}, ctx) == "month"
    # invalid: ignored, then the hint, read on the clause of the request about the query's subject (pass 2:
    # « aujourd'hui » is a day, as in coerce.py)
    assert W.recency_of({"query": "prix du gazole", "recency": "bientôt"}, ctx) == "day"
    assert W.recency_of({"query": "x", "recency": "bientôt"}, ctx) is None  # nothing of the request is the subject
    assert W.recency_of({"query": "hauteur tour Eiffel"}, SimpleNamespace(request="hauteur tour Eiffel")) is None
    assert B.STATS.snapshot()["events"]["recency_hint"] == 1


def test_the_schema_offers_recency_and_alt_query_and_coerce_drops_bad_values():
    from birds.harness.coerce import coerce_args
    from birds.tools import BIRD_TOOLS

    spec = next(t for t in BIRD_TOOLS if t["function"]["name"] == "web_search")["function"]["parameters"]
    assert spec["properties"]["recency"]["enum"] == ["day", "week", "month", "year"]
    assert spec["properties"]["alt_query"]["maxLength"] == 120 and spec["required"] == ["query"]
    out, notes = coerce_args("web_search", {"query": "q", "recency": "aujourd'hui", "alt_query": "x" * 300}, spec)
    assert out["recency"] == "day" and len(out["alt_query"]) == 120
    out, notes = coerce_args("web_search", {"query": "q", "recency": "soon"}, spec)
    assert "recency" not in out and notes


def test_alt_query_is_asked_in_parallel_and_merged():
    rows = [ROW, dict(FACT, query="diesel price France", good_domains=["reuters.com", "lefigaro.fr"],
                      keywords=["diesel"])]  # fmt: skip
    s, world = chain_for({"sx1": "healthy", "sx2": "healthy"}, rows=rows)
    text, err, info, _ = run(s, ROW, alt_query="diesel price France")
    assert not err and "diesel" in text.lower() and "prix-carburants.gouv.fr" in text and info.get("alt_query")
    assert world.calls["sx1"] + world.calls["sx2"] >= 2


# ---------------------------------------------------------------- what the model and the person are told


def test_total_failure_gives_the_model_one_short_directive_and_the_real_culprit():
    s, _ = chain_for({"sx1": "down", "sx2": "down", "brave": "402", "wiki": "500"})
    text, err, info, _ = run(s)
    assert err == W.UNAVAILABLE and info["code"] == "search_unavailable"
    assert info["label"] in ("Wikipédia", "Brave Search") and info["label"] != "SearXNG"
    assert [t["label"] for t in info["tried"]][-1] == "Wikipédia"
    assert all(set(t) == {"label", "code"} for t in info["tried"])  # no URL, no query in the trace


def test_relay_server_answers_within_its_budget_with_the_real_code(monkeypatch):
    from fastapi.testclient import TestClient

    from birds.web.server import create_app
    from birds.web.settings import Settings

    class Quota:
        name, label = "brave", "Brave Search"

        def search_with_info(self, q, n, lang=None, *, deadline=None, recency=None):
            assert deadline is not None and deadline.total == B.RELAY_BUDGET_S
            raise S.SearchError("search_quota", "quota", 3600)

    monkeypatch.setattr(S, "make_search", lambda cfg, http: Quota())
    c = TestClient(create_app(Settings(rate_limit=1000, demo_delay=0.0)))
    r = c.post("/api/search/relay", json={"q": "x", "n": 3, "lang": "fr", "recency": "week"})
    assert r.json() == {"results": [], "error": "search_quota", "retry_after": 3600}


def test_relay_client_keeps_the_quota_code_and_sets_the_relay_aside():
    def handler(req):
        return httpx.Response(429, headers={"retry-after": "7200"},
                              json={"detail": {"code": "quota_reached", "message": "daily search limit reached"}})  # fmt: skip

    relay = S.RelayBackend("https://bird.example", httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(S.SearchError) as e:
        relay.search("q", 3)
    assert e.value.code == "search_quota" and e.value.retry_after == 7200
    wiki_calls = []

    class Wiki:
        name, label = "wikipedia", "Wikipédia"

        def search(self, q, n, lang=None):
            wiki_calls.append(q)
            return [{"title": "W", "url": "https://fr.wikipedia.org/wiki/W", "snippet": "w"}]

    chain = S.FallbackSearch(relay, Wiki())
    chain.search("a", 3)
    chain.search("b", 3)
    assert [t["code"] for t in chain.last["tried"]][0] == "circuit_open"  # Retry-After honoured: no 15 s wait


def test_two_relayed_searches_at_once_never_mix_their_engine():
    from concurrent.futures import ThreadPoolExecutor

    def handler(req):
        body = json.loads(req.content)
        sim.vsleep(0.5 if body["q"] == "a" else 0.1)
        label = "SearXNG" if body["q"] == "a" else "Wikipédia"
        return httpx.Response(200, json={"results": [{"title": body["q"], "url": f"https://{body['q']}.fr/x",
                                                      "snippet": "s"}], "via": "x", "label": label})  # fmt: skip

    relay = S.RelayBackend("https://bird.example", httpx.Client(transport=httpx.MockTransport(handler)))
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda q: S.search_with_info(relay, q, 3, "fr"), ["a", "b"])
    assert a[1]["label"] == "SearXNG · via Bird" and b[1]["label"] == "Wikipédia · via Bird"


def test_relay_closed_beta_is_its_own_code():
    relay = S.RelayBackend("https://bird.example", httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(403, json={}))))  # fmt: skip
    with pytest.raises(S.SearchError) as e:
        relay.search("q", 3)
    assert e.value.code == "beta_closed"


def test_nothing_in_the_search_log_line_but_codes(caplog):
    import logging

    s, _ = chain_for({"sx1": "healthy", "sx2": "healthy"})
    with caplog.at_level(logging.INFO, logger="bird.search"):
        run(s)
    lines = [r.getMessage() for r in caplog.records if "search_call" in r.getMessage()]
    assert lines and "gazole" not in " ".join(lines) and "sx1.test" not in " ".join(lines)


def test_full_health_shows_breakers_and_counters_never_urls(monkeypatch):
    from fastapi.testclient import TestClient

    from birds.web import server
    from birds.web.server import create_app
    from birds.web.settings import Settings

    monkeypatch.setattr(server, "_search_probe", lambda s: {"backend": "searxng", "ok": True})
    B.BREAKERS.record("searxng|https://secret-instance.example/search", "timeout")
    B.BREAKERS.record("searxng|https://secret-instance.example/search", "timeout")
    B.STATS.attempt("searxng", "timeout", 2.5)
    c = TestClient(create_app(Settings(rate_limit=0, searxng_url="https://secret-instance.example", admin_code="a")))
    h = c.get("/api/health/full", headers={"X-Bird-Admin": "a"}).json()
    chain = h["search_chain"]
    assert chain["breakers"][0]["open"] and chain["breakers"][0]["backend"].startswith("searxng#")
    assert chain["stats"]["backends"]["searxng"]["codes"] == {"timeout": 1}
    assert "secret-instance" not in json.dumps(h) and "search_chain" not in c.get("/api/health").json()


def test_training_records_teach_recency_alt_query_and_their_absence():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))
    import build_tools_mix as M

    got = M.search_recency_records()
    rows = got["train"] + got["eval"]
    by = {g: [r for r in rows if r["group"] == g] for g in ("recency", "alt", "neg")}
    assert len(by["recency"]) >= 150 and len(by["alt"]) >= 40 and len(by["neg"]) >= 80 and got["eval"]
    for r in rows:
        args = r["messages"][2]["tool_calls"][0]["function"]["arguments"]
        assert ("recency" in args) == (r["group"] == "recency") and ("alt_query" in args) == (r["group"] == "alt")
        assert args.get("recency", "day") in S.RECENCY and len(args.get("alt_query", "")) <= 120
    import search_args  # the arguments bench never reaches train

    asks = {R.fold(a) for _, a, _, _ in search_args.CASES}
    assert not any(R.fold(r["messages"][1]["content"]) in asks for r in rows)


# ---------------------------------------------------------------- the step the person sees


def _event(tool, error, info, lang):
    from birds.web.backends import HarnessBackend

    step = SimpleNamespace(tool=tool, error=error, info=info, decision="allow", chars=120, result="x", seconds=1.2,
                           flags=[], arguments={"query": "q"}, repairs=None)  # fmt: skip
    return HarnessBackend._step_event(0, step, lang)


@pytest.mark.parametrize(("lang", "want"), [("fr", "Recherche web indisponible : je réponds sans source vérifiée"),
                                            ("en", "Web search unavailable: answering without a verified source")])  # fmt: skip
def test_exhausted_search_has_a_label_and_never_the_models_directive(lang, want):
    e = _event("web_search", W.UNAVAILABLE + " " + W._no_figures(lang), {"code": "search_exhausted", "label": "X"},
               lang)  # fmt: skip
    assert e["summary"].startswith(want) and "Answer without" not in e["summary"]
    unknown = _event("web_search", "boom ReadTimeout('x')", {"code": "weird_code"}, lang)
    assert "boom" not in unknown["summary"] and "ReadTimeout" not in unknown["summary"]


def test_the_step_shows_the_trail_of_engines():
    tried = [{"label": "SearXNG", "code": "search_unavailable"}, {"label": "Brave Search", "code": "search_quota"},
             {"label": "Wikipédia", "code": "ok"}]  # fmt: skip
    ok = _event("web_search", None, {"label": "Wikipédia", "fallback_from": "SearXNG", "tried": tried}, "fr")
    assert ok["info"]["trail"] == "SearXNG (blocage) → Brave Search (quota) → Wikipédia" and "tried" not in ok["info"]
    err = _event("web_search", W.UNAVAILABLE, {"code": "search_unavailable", "label": "Wikipédia",
                                               "tried": tried[:2] + [{"label": "Wikipédia", "code": "timeout"}]},
                 "en")  # fmt: skip
    assert err["summary"] == ("Web search unavailable: answering without a verified source · SearXNG (blocked) → "
                              "Brave Search (quota) → Wikipédia (too slow)")  # fmt: skip


def test_daily_counters_reach_the_store_as_deltas_and_read_back():
    from birds.web import search_stats

    class Store:  # the quota store's command pipeline (INCRBY / EXPIREAT / GET), in memory
        def __init__(self):
            self.kv = {}

        def pipeline(self, cmds):
            out = []
            for op, key, *rest in cmds:
                if op == "INCRBY":
                    self.kv[key] = self.kv.get(key, 0) + int(rest[0])
                    out.append(self.kv[key])
                elif op == "GET":
                    out.append(str(self.kv[key]) if key in self.kv else None)
                else:
                    out.append(1)
            return out

    search_stats.reset()
    store = Store()
    B.STATS.attempt("searxng", "timeout", 2.0)
    B.STATS.attempt("brave", "ok", 0.7)
    B.STATS.count("fallback")
    assert search_stats.flush(store, "2026-12-02", now=1000.0) == 3
    B.STATS.attempt("brave", "ok", 0.6)
    assert search_stats.flush(store, "2026-12-02", now=1010.0) == 0  # at most once a minute
    assert search_stats.flush(store, "2026-12-02", now=1100.0) == 1  # only the new count
    got = search_stats.summary(store, ["2026-12-02", "2026-12-01"])
    assert got == {"2026-12-02": {"searxng:timeout": 1, "brave:ok": 2, "event:fallback": 1}}
    assert all(k.startswith("search:2026-12-02:") for k in store.kv)  # counters only: no query, no URL
    search_stats.reset()


def test_reset_waits_for_the_loser_of_a_hedge():
    """The slower instance of a hedge keeps running after the answer: a reset must wait for it, or its counters land
    in the next test (the parallel-run flake of the health counters)."""
    import threading

    release = threading.Event()

    class Inst:
        name, label, timeout = "searxng", "X", 5

        def __init__(self, url, slow):
            self.url, self.slow = url, slow

        def search_with_info(self, q, n, lang=None, *, deadline=None, recency=None):
            if self.slow:
                release.wait(2)
            rows = [{"url": f"{self.url}/r{i}", "title": "eiffel tower height", "snippet": "eiffel tower 330 m"}
                    for i in range(3)]  # fmt: skip
            return rows, {}

        def search(self, *a, **k):
            return self.search_with_info(*a, **k)[0]

    pool = S.SearxngPool([Inst("https://slow.example", True), Inst("https://fast.example", False)], hedge_after=0.0)
    rows, _ = pool.search_with_info("eiffel tower height", 3, "en", deadline=S.Deadline())
    assert rows
    threading.Timer(0.1, release.set).start()  # the loser ends after the answer
    S.reset_state()
    threading.Event().wait(0.2)
    assert B.STATS.snapshot()["backends"] == {}
