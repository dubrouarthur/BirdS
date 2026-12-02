"""Resilient Wikimedia access (birds/harness/wikimedia.py): a conforming User-Agent on every route, the Action API
and the REST API as each other's backup, Retry-After, the cache, at most 3 concurrent requests, the optional
Wikimedia Enterprise and Kiwix backends. Simulated transports only: no network here."""

from __future__ import annotations

import json
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from birds.harness import Config, Context, geo, guard, wikimedia
from birds.harness.tools import search as S
from birds.harness.tools.opendata import entity as E
from birds.harness.tools.opendata import http as odhttp

WIKI = {"query": {"pages": [
    {"index": 1, "title": "Airbus", "fullurl": "https://fr.wikipedia.org/wiki/Airbus", "extract": "Constructeur."}]}}  # fmt: skip
REST = {"pages": [{"id": 1, "key": "Airbus_(société)", "title": "Airbus (société)",
                   "excerpt": "<span class=\"searchmatch\">Airbus</span> SE est un groupe", "description": "groupe",
                   "thumbnail": {"url": "//thumb.wikimedia.org/wikipedia/commons/thumb/6/60/A.jpg/60px-A.jpg?utm_source=x"}}]}  # fmt: skip
SUMMARY = {"type": "standard", "title": "Airbus", "description": "groupe", "extract": "Airbus est un groupe.",
           "wikibase_item": "Q2311", "content_urls": {"desktop": {"page": "https://fr.wikipedia.org/wiki/Airbus"}}}  # fmt: skip
ACTION_SUMMARY = {"query": {"pages": [{"title": "Airbus", "extract": "Airbus est un groupe (Action).",
                                       "description": "groupe", "pageprops": {"wikibase_item": "Q2311"},
                                       "fullurl": "https://fr.wikipedia.org/wiki/Airbus"}]}}  # fmt: skip
GENERIC_UA = "python-httpx/0.28.1"


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def _kind(req) -> str:
    path = req.url.path
    if path.endswith("/w/api.php"):
        return "action"
    if "/w/rest.php/" in path or "/api/rest_v1/" in path:
        return "rest"
    return "other"


def _ctx(handler, monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    cfg = Config(workspace=Path(tempfile.gettempdir()), audit_file=None, pin_dns=False)
    return Context(config=cfg, http=_client(handler), lang="fr")


# ------------------------------------------------------------------ 1. User-Agent audit


def test_every_user_agent_bird_sends_to_wikimedia_carries_a_contact():
    from birds.harness.tools.opendata import http as od

    for ua in (guard.USER_AGENT, guard.IMAGE_USER_AGENT, od.USER_AGENT, wikimedia.USER_AGENT, S.user_agent(),
               S.user_agent("ops@example.org")):  # fmt: skip
        assert wikimedia.conforming(ua), ua
    assert not wikimedia.conforming(GENERIC_UA) and not wikimedia.conforming("BirdAssistant/0.3 (bot) httpx")
    assert wikimedia.ua_for("upload.wikimedia.org", GENERIC_UA) == wikimedia.USER_AGENT
    assert wikimedia.ua_for("example.org", GENERIC_UA) == GENERIC_UA  # other hosts: untouched


def test_the_search_backend_sends_a_contact_even_without_one_configured():
    seen = []
    S.WikipediaBackend(_client(lambda r: seen.append(r.headers["user-agent"]) or httpx.Response(200, json=WIKI))).search(
        "Airbus", 3)  # fmt: skip
    assert seen and all(wikimedia.conforming(ua) and wikimedia.CONTACT_URL in ua for ua in seen)


@pytest.mark.parametrize("route", ["fetch_bytes", "read_page", "image", "commons_json"])
def test_no_route_reaches_wikimedia_with_a_generic_user_agent(route, monkeypatch):
    """Even a caller that passes a generic User-Agent: the guard replaces it on every hop to a Wikimedia host."""
    seen = []

    def handler(req):
        seen.append((req.url.host, req.headers.get("user-agent")))
        if route == "image":
            return httpx.Response(200, headers={"content-type": "image/png"}, content=b"\x89PNG")
        if route == "read_page":
            return httpx.Response(200, headers={"content-type": "text/html"}, text="<p>Airbus</p>")
        return httpx.Response(200, headers={"content-type": "application/json"}, json={"query": {"pages": []}})

    ctx = _ctx(handler, monkeypatch)
    cfg, http = ctx.config, ctx.http
    if route == "fetch_bytes":
        guard.fetch_bytes(http, cfg, "https://www.wikidata.org/w/api.php?action=x", accept="application/json",
                          types=("application/json",), max_bytes=10_000, user_agent=GENERIC_UA)  # fmt: skip
    elif route == "read_page":
        monkeypatch.setattr(guard, "USER_AGENT", GENERIC_UA)
        guard.fetch(ctx, "https://fr.wikipedia.org/wiki/Airbus")
    elif route == "image":
        monkeypatch.setattr(guard, "IMAGE_USER_AGENT", GENERIC_UA)
        guard.fetch_image(http, cfg, "https://upload.wikimedia.org/wikipedia/commons/a/ab/A.png")
    else:
        from birds.harness import office_media as om

        om.Fetcher(http, cfg).json("https://commons.wikimedia.org/w/api.php?action=query&format=json")
    assert seen and all(wikimedia.conforming(ua) for _, ua in seen), seen


def test_open_data_calls_to_wikipedia_carry_the_contact(monkeypatch):
    seen = []
    ctx = _ctx(lambda r: seen.append(r.headers["user-agent"]) or httpx.Response(200, json=SUMMARY), monkeypatch)
    assert E._summary(ctx, "Airbus", "fr")["wikibase_item"] == "Q2311"
    assert seen and all(wikimedia.conforming(ua) for ua in seen)


# ------------------------------------------------------------------ 2. cross fallback (search)


def test_search_falls_back_to_the_rest_api_when_the_action_api_is_limited():
    calls = []

    def handler(req):
        calls.append(_kind(req))
        if _kind(req) == "action":
            return httpx.Response(429, headers={"retry-after": "38"}, text="slow down")
        return httpx.Response(200, json=REST)

    b = S.WikipediaBackend(_client(handler), sleep=lambda s: pytest.fail("no wait for a 38 s Retry-After"))
    out = b.search("Airbus", 3)
    assert calls == ["action", "rest"] and out[0]["title"] == "Airbus (société)"
    assert out[0]["url"] == "https://fr.wikipedia.org/wiki/Airbus_(soci%C3%A9t%C3%A9)"
    assert out[0]["snippet"] == "groupe. Airbus SE est un groupe"  # markup stripped
    assert out[0]["image"] == "https://upload.wikimedia.org/wikipedia/commons/thumb/6/60/A.jpg/320px-A.jpg"
    assert b.last["via"] == "rest" and b.last["label"] == "Wikipédia"
    # the Action API asked for 38 s: the next search goes straight to the REST API
    calls.clear()
    b.search("Lyon", 3)
    assert calls == ["rest"]


def test_the_rest_api_refusing_leaves_the_action_api_and_the_reverse():
    calls = []

    def handler(req):
        calls.append(_kind(req))
        return httpx.Response(503) if _kind(req) == "rest" else httpx.Response(200, json=WIKI)

    assert S.WikipediaBackend(_client(handler)).search("Airbus", 3)[0]["title"] == "Airbus"
    assert calls == ["action"]


@pytest.mark.parametrize("status,code", [(429, "wikipedia_rate_limited"), (403, "wikipedia_forbidden"),
                                         (503, "wikipedia_unavailable")])  # fmt: skip
def test_both_apis_refusing_is_a_clear_stable_error(status, code):
    calls = []
    b = S.WikipediaBackend(_client(lambda r: calls.append(_kind(r)) or httpx.Response(status)), sleep=lambda s: None)
    with pytest.raises(S.SearchError) as e:
        b.search("Airbus", 3)
    assert e.value.code == code and str(status) in str(e.value) and calls == ["action", "rest"]
    from birds.web.backends import _SEARCH_CODES

    assert code in _SEARCH_CODES  # translated in the step of the UI


def test_a_short_retry_after_is_waited_for_once_then_the_first_api_again():
    answers = {"action": [httpx.Response(429, headers={"retry-after": "2"}), httpx.Response(200, json=WIKI)],
               "rest": [httpx.Response(429, headers={"retry-after": "3"})]}  # fmt: skip
    slept = []
    out = S.WikipediaBackend(_client(lambda r: answers[_kind(r)].pop(0)), sleep=slept.append).search("Airbus", 3)
    assert slept == [2.0] and out[0]["title"] == "Airbus"


def test_a_long_retry_after_is_never_waited_for():
    slept = []
    b = S.WikipediaBackend(_client(lambda r: httpx.Response(429, headers={"retry-after": "4"})), sleep=slept.append)
    with pytest.raises(S.SearchError) as e:
        b.search("Airbus", 3)
    assert slept == [] and e.value.retry_after == 4.0


# ------------------------------------------------------------------ 3. cache and concurrency


def test_successful_searches_are_cached_and_never_asked_twice():
    calls = []
    b = S.WikipediaBackend(_client(lambda r: calls.append(1) or httpx.Response(200, json=WIKI)))
    first = b.search("Airbus", 3)
    assert b.search("  Airbus ", 3) == first and len(calls) == 1 and b.last.get("cached")
    b.search("Airbus", 3, lang="en")  # another language is another answer
    assert len(calls) == 2


def test_failures_are_not_cached():
    answers = [httpx.Response(429), httpx.Response(429), httpx.Response(200, json=WIKI)]
    b = S.WikipediaBackend(_client(lambda r: answers.pop(0)), sleep=lambda s: None)
    with pytest.raises(S.SearchError):
        b.search("Airbus", 3)
    assert b.search("Airbus", 3)[0]["title"] == "Airbus"


def _concurrency(run, n=9):
    lock, now, peak = threading.Lock(), [0], [0]

    def slow(req):
        with lock:
            now[0] += 1
            peak[0] = max(peak[0], now[0])
        time.sleep(0.05)
        with lock:
            now[0] -= 1
        return req

    threads = [threading.Thread(target=run, args=(i, slow)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return peak[0]


def test_never_more_than_three_concurrent_requests_to_wikimedia(monkeypatch):
    def handler_for(slow):
        return lambda req: slow(req) and httpx.Response(200, json=WIKI)

    def run(i, slow):
        S.WikipediaBackend(_client(handler_for(slow))).search(f"q{i}", 3)

    assert _concurrency(run) == wikimedia.MAX_CONCURRENT


def test_the_guard_routes_share_the_same_three_slots(monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    cfg = Config(workspace=Path(tempfile.gettempdir()), audit_file=None, pin_dns=False)

    def run(i, slow):
        http = _client(lambda req: slow(req) and httpx.Response(200, headers={"content-type": "application/json"},
                                                                json={}))  # fmt: skip
        host = ("fr.wikipedia.org", "www.wikidata.org", "commons.wikimedia.org")[i % 3]
        guard.fetch_bytes(http, cfg, f"https://{host}/w/api.php?q={i}", accept="application/json",
                          types=("application/json",), max_bytes=1000)  # fmt: skip

    assert _concurrency(run) == wikimedia.MAX_CONCURRENT


def test_other_hosts_are_not_held_by_the_wikimedia_slots():
    with wikimedia.slot("fr.wikipedia.org"), wikimedia.slot("fr.wikipedia.org"), wikimedia.slot("fr.wikipedia.org"):
        with wikimedia.slot("api.example.org"):
            pass  # no wait: not a Wikimedia host
        with pytest.raises(guard.ToolError):
            with wikimedia.slot("upload.wikimedia.org", wait=0.01):
                pass


# ------------------------------------------------------------------ 2'. cross fallback (entity summary)


def test_the_entity_summary_falls_back_to_the_action_api(monkeypatch):
    calls = []

    def handler(req):
        calls.append(_kind(req))
        if _kind(req) == "rest":
            return httpx.Response(429, headers={"retry-after": "60"})
        return httpx.Response(200, json=ACTION_SUMMARY)

    ctx = _ctx(handler, monkeypatch)
    got = E._summary(ctx, "Airbus", "fr")
    assert calls == ["rest", "action"] and got["extract"].endswith("(Action).") and got["wikibase_item"] == "Q2311"
    assert got["content_urls"]["desktop"]["page"] == "https://fr.wikipedia.org/wiki/Airbus"
    # the REST API asked for 60 s and the Action API's answer is cached: asked again, nothing leaves
    calls.clear()
    assert E._summary(_ctx(handler, monkeypatch), "Airbus", "fr")["wikibase_item"] == "Q2311" and calls == []


def test_an_entity_summary_nobody_can_give_is_a_clear_error_with_a_translated_code(monkeypatch):
    ctx = _ctx(lambda r: httpx.Response(403), monkeypatch)
    with pytest.raises(wikimedia.WikimediaError) as e:
        E.lookup_entity({"name": "Airbus"}, ctx)
    assert e.value.code == "wikipedia_forbidden" and ctx.step_info["code"] == "wikipedia_forbidden"


def test_a_missing_page_is_still_none_not_an_error(monkeypatch):
    ctx = _ctx(lambda r: httpx.Response(404), monkeypatch)
    assert E._summary(ctx, "Nexistepas", "fr") is None


def test_open_data_honours_a_short_retry_after_and_never_a_long_one(monkeypatch):
    slept = []
    monkeypatch.setattr(geo.POLICY, "sleep", slept.append)
    answers = [httpx.Response(429, headers={"retry-after": "2"}), httpx.Response(200, json={"ok": 1})]
    ctx = _ctx(lambda r: answers.pop(0), monkeypatch)
    waits = lambda: [s for s in slept if s >= 1]  # noqa: E731 - the host spacing (0.2 s) is not a Retry-After
    assert odhttp.get(ctx, "https://www.wikidata.org/w/api.php?a=1") == {"ok": 1} and waits() == [2.0]
    ctx = _ctx(lambda r: httpx.Response(429, headers={"retry-after": "30"}), monkeypatch)
    with pytest.raises(guard.ToolError) as e:
        odhttp.get(ctx, "https://www.wikidata.org/w/api.php?a=2")
    assert waits() == [2.0] and e.value.status == 429 and e.value.retry_after == 30.0


# ------------------------------------------------------------------ 4. Wikimedia Enterprise


def _enterprise_handler(log, article_status=200, token="tok-1"):
    def handler(req):
        log.append((req.method, req.url.host, req.url.path, req.headers.get("authorization", "")))
        if req.url.host == "auth.enterprise.wikimedia.com":
            body = json.loads(req.content)
            if body != {"username": "bird", "password": "s3cret"}:
                return httpx.Response(401, json={"message": "bad"})
            return httpx.Response(200, json={"access_token": token, "refresh_token": "r", "id_token": "i",
                                             "expires_in": 86400})  # fmt: skip
        if req.url.host == "api.enterprise.wikimedia.com":
            q = parse_qs(urlsplit(str(req.url)).query)
            assert q["fields"] and json.loads(q["filters"][0]) == {"field": "is_part_of.identifier", "value": "frwiki"}
            status = article_status() if callable(article_status) else article_status
            if status != 200:
                return httpx.Response(status)
            return httpx.Response(200, json=[{"name": "Tour Eiffel", "abstract": "La tour Eiffel est une tour.",
                                              "url": "https://fr.wikipedia.org/wiki/Tour_Eiffel",
                                              "main_entity": {"identifier": "Q243"}, "is_part_of": {"identifier": "frwiki"},
                                              "image": {"content_url": "https://upload.wikimedia.org/x.jpg"}}])  # fmt: skip
        if _kind(req) in ("action", "rest"):
            return httpx.Response(429, headers={"retry-after": "60"})
        return httpx.Response(500)

    return handler


ENV = {"BIRD_WIKIMEDIA_ENTERPRISE_USER": "Bird", "BIRD_WIKIMEDIA_ENTERPRISE_PASSWORD": "s3cret"}


def test_enterprise_is_off_without_the_servers_credentials():
    assert wikimedia.enterprise({}) is None
    assert wikimedia.enterprise({"BIRD_WIKIMEDIA_ENTERPRISE_USER": "bird"}) is None
    assert wikimedia.enterprise({"BIRD_WIKIMEDIA_ENTERPRISE_TOKEN": "t"}) is not None
    ent = wikimedia.enterprise(ENV)
    assert ent is not None and "s3cret" not in repr(ent) and ent.user == "bird"  # the username in lowercase


def test_enterprise_answers_after_action_and_rest_and_the_token_is_kept():
    log = []
    b = S.WikipediaBackend(
        _client(_enterprise_handler(log)), enterprise=wikimedia.enterprise(ENV), sleep=lambda s: None
    )
    out = b.search("tour Eiffel", 3)
    assert out == [{"title": "Tour Eiffel", "url": "https://fr.wikipedia.org/wiki/Tour_Eiffel",
                    "snippet": "La tour Eiffel est une tour."}] and b.last["via"] == "enterprise"  # fmt: skip
    hosts = [h for _, h, _, _ in log]
    # Action, REST, then opensearch for the title Enterprise looks up (refused too here: the short query is the title)
    assert hosts[:3] == ["fr.wikipedia.org"] * 3 and hosts[3:] == [
        "auth.enterprise.wikimedia.com", "api.enterprise.wikimedia.com"]  # fmt: skip
    assert log[4][2] == "/v2/articles/Tour_Eiffel" and log[4][3] == "Bearer tok-1"
    assert b.last["label"] == "Wikipédia · via Wikimedia Enterprise"
    b.search("tour Eiffel", 3)  # the cached answer keeps saying where it came from
    assert b.last["cached"] and b.last["label"] == "Wikipédia · via Wikimedia Enterprise"
    log.clear()
    b.search("tour Eiffel 2", 3)  # a second lookup: the token cached for 24 h, no new login
    assert "auth.enterprise.wikimedia.com" not in [h for _, h, _, _ in log]


def test_an_expired_enterprise_token_logs_in_again_once():
    log, statuses = [], [401, 200]
    http = _client(_enterprise_handler(log, article_status=lambda: statuses.pop(0)))
    row = wikimedia.enterprise(ENV).article(http, "Tour Eiffel", "fr")
    assert row["main_entity"]["identifier"] == "Q243"
    assert [h for _, h, _, _ in log].count("auth.enterprise.wikimedia.com") == 2


def test_enterprise_credentials_refused_never_leak(caplog):
    env = {**ENV, "BIRD_WIKIMEDIA_ENTERPRISE_PASSWORD": "wrong-pass"}
    with pytest.raises(wikimedia.WikimediaError) as e:
        wikimedia.enterprise(env).article(_client(_enterprise_handler([])), "Tour Eiffel", "fr")
    assert e.value.code == "wikipedia_enterprise_auth"
    assert "wrong-pass" not in str(e.value) and "wrong-pass" not in caplog.text


def test_enterprise_only_contacts_its_own_hosts(monkeypatch):
    ent = wikimedia.enterprise(ENV)
    monkeypatch.setattr(wikimedia, "ENTERPRISE_ARTICLE", "https://evil.example/{name}")
    with pytest.raises(guard.Blocked):
        ent.article(_client(_enterprise_handler([])), "Tour Eiffel", "fr")


def test_the_egress_guard_allows_the_enterprise_hosts_even_under_an_allowlist(monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    cfg = Config(workspace=Path(tempfile.gettempdir()), audit_file=None, allow_domains=("example.org",),
                 deny_domains=())  # fmt: skip
    row = wikimedia.enterprise(ENV).article(_client(_enterprise_handler([])), "Tour Eiffel", "fr", cfg=cfg)
    assert row["name"] == "Tour Eiffel"
    denied = Config(workspace=Path(tempfile.gettempdir()), audit_file=None, deny_domains=("wikimedia.com",))
    with pytest.raises(guard.Blocked):
        wikimedia.enterprise(ENV).article(_client(_enterprise_handler([])), "Tour Eiffel", "fr", cfg=denied)


def test_the_entity_card_comes_from_enterprise_and_still_credits_wikipedia(monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    log = []
    base = _enterprise_handler(log)

    def handler(req):
        if req.url.host == "www.wikidata.org":
            return httpx.Response(200, json={"entities": {}})
        return base(req)

    ctx = _ctx(handler, monkeypatch)
    E.lookup_entity({"name": "Tour Eiffel"}, ctx)
    w = ctx.step_info["widget"]
    assert w["extract"] == "La tour Eiffel est une tour." and w["qid"] == "Q243"
    # the fallback is said: « via Wikimedia Enterprise », the source and its licence are still Wikipédia's
    assert w["source"]["label"] == "Wikipédia · via Wikimedia Enterprise" and w["license"]["label"] == "CC BY-SA 4.0"
    assert w["url"] == "https://fr.wikipedia.org/wiki/Tour_Eiffel"


# ------------------------------------------------------------------ 5. Kiwix


KIWIX_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/"><channel>
<title>Search: Airbus</title><opensearch:totalResults>2</opensearch:totalResults>
<item><title>Airbus</title><link>/content/wikipedia_fr_all_nopic/Airbus</link>
<description>...<b>Airbus</b> SE est un groupe industriel...</description><book><title>Wikip\xc3\xa9dia</title></book></item>
<item><title>Airbus A380</title><link>/content/wikipedia_fr_all_nopic/A/Airbus_A380</link>
<description>Avion de ligne</description></item>
</channel></rss>"""


def test_kiwix_search_links_to_wikipedia_and_reads_the_xml():
    seen = {}

    def handler(req):
        seen.update(path=req.url.path, params=dict(req.url.params), ua=req.headers.get("user-agent"))
        return httpx.Response(200, headers={"content-type": "application/rss+xml"}, content=KIWIX_XML)

    k = S.KiwixBackend("http://kiwix.internal:8080/", _client(handler), book="wikipedia_fr_all_nopic")
    out = k.search("Airbus", 5)
    assert seen["path"] == "/search" and seen["params"] == {"pattern": "Airbus", "format": "xml", "pageLength": "5",
                                                             "content": "wikipedia_fr_all_nopic"}  # fmt: skip
    assert [r["url"] for r in out] == [
        "https://fr.wikipedia.org/wiki/Airbus",
        "https://fr.wikipedia.org/wiki/Airbus_A380",
    ]
    assert out[0]["snippet"] == "...Airbus SE est un groupe industriel..."
    assert k.label_for("fr") == "Wikipédia (copie Kiwix)"  # the step says it is the hosted copy


def test_kiwix_without_a_book_searches_the_zim_of_the_language():
    seen = {}
    k = S.KiwixBackend("http://k", _client(lambda r: seen.update(dict(r.url.params)) or httpx.Response(
        200, content=b"<rss><channel></channel></rss>")))  # fmt: skip
    assert k.search("Airbus", 3, lang="en") == [] and seen["books.filter.lang"] == "eng"


def test_kiwix_refuses_an_xml_with_entities():
    bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><rss><channel><item><title>&a;</title></item></channel></rss>'
    k = S.KiwixBackend("http://k", _client(lambda r: httpx.Response(200, content=bomb)))
    with pytest.raises(S.SearchError):
        k.search("x", 3)


def test_kiwix_is_off_by_default_and_first_when_configured(monkeypatch):
    http = _client(lambda r: httpx.Response(200, json={}))
    cfg = Config(workspace=Path("."))
    assert [type(b) for b in S.chain(S.make_search(cfg, http))] == [S.WikipediaBackend]  # nothing set: Wikipedia only
    monkeypatch.setenv("BIRD_KIWIX_URL", "http://kiwix.internal:8080")
    chain = S.chain(S.make_search(cfg, http))
    assert [b.name for b in chain] == ["kiwix", "wikipedia"]
    monkeypatch.setenv("BIRD_SEARXNG_URL_UNUSED", "x")
    chain = S.chain(S.make_search(Config(workspace=Path("."), searxng_url="http://sx"), http))
    assert [b.name for b in chain] == ["searxng", "kiwix", "wikipedia"]


def test_kiwix_down_falls_back_to_wikipedia(monkeypatch):
    monkeypatch.setenv("BIRD_KIWIX_URL", "http://kiwix.internal:8080")

    def handler(req):
        if req.url.host == "kiwix.internal":
            raise httpx.ConnectError("down")
        return httpx.Response(200, json=WIKI)

    s = S.make_search(Config(workspace=Path(".")), _client(handler))
    out = s.search("Airbus", 3)
    assert out[0]["url"] == "https://fr.wikipedia.org/wiki/Airbus" and s.last["label"] == "Wikipédia"


def test_classic_wikipedia_gets_its_short_retry_before_enterprise():
    """Classic Wikipedia is trusted first: a short Retry-After is waited for and the classic API asked again; only
    if it still refuses does Wikimedia Enterprise answer. A classic answer carries no Enterprise label."""
    log, calls = [], {"n": 0}

    def handler(req):
        log.append(req.url.host)
        if _kind(req) in ("action", "rest"):
            calls["n"] += 1
            if calls["n"] <= 2:
                return httpx.Response(429, headers={"retry-after": "1"})
            return httpx.Response(200, json={"query": {"pages": [{"title": "Tour Eiffel", "index": 1,
                                             "extract": "Une tour.", "fullurl": "https://fr.wikipedia.org/wiki/Tour_Eiffel"}]}})  # fmt: skip
        return _enterprise_handler([])(req)

    slept = []
    b = S.WikipediaBackend(_client(handler), enterprise=wikimedia.enterprise(ENV), sleep=slept.append)
    out = b.search("tour Eiffel retry", 3)
    assert out and slept and "api.enterprise.wikimedia.com" not in log
    assert b.last["label"] == "Wikipédia" and "via" not in b.last


def test_entity_picture_licence_from_the_wiki_when_commons_is_rate_limited(monkeypatch):
    """No licence, no picture: when Commons refuses (429), the article's own wiki answers the same imageinfo
    question (shared file repository), so the card keeps its picture with author and licence."""
    thumb = ("https://thumb.wikimedia.org/wikipedia/commons/thumb/a/a8/Tour_Eiffel.jpg/330px-Tour_Eiffel.jpg"
             "?utm_source=fr.wikipedia.org")  # fmt: skip
    meta = {"LicenseShortName": {"value": "CC BY-SA 4.0"}, "Artist": {"value": "Ada"}}

    def handler(req):
        host, q = req.url.host, parse_qs(urlsplit(str(req.url)).query)
        if host == "commons.wikimedia.org":
            return httpx.Response(429, headers={"retry-after": "60"})
        if host == "fr.wikipedia.org" and q.get("prop") == ["imageinfo"]:
            return httpx.Response(200, json={"query": {"pages": {"-1": {"imageinfo": [{"extmetadata": meta}]}}}})
        if host == "fr.wikipedia.org" and "/rest_v1/page/summary/" in req.url.path:
            return httpx.Response(200, json={"title": "Tour Eiffel", "extract": "Une tour.", "wikibase_item": "Q243",
                                             "type": "standard", "thumbnail": {"source": thumb, "width": 330, "height": 611},
                                             "content_urls": {"desktop": {"page": "https://fr.wikipedia.org/wiki/Tour_Eiffel"}}})  # fmt: skip
        if host == "www.wikidata.org":
            return httpx.Response(200, json={"entities": {}, "search": []})
        return httpx.Response(404)

    ctx = _ctx(handler, monkeypatch)
    E.lookup_entity({"name": "Tour Eiffel"}, ctx)
    img = ctx.step_info["widget"].get("image") or {}
    assert img.get("license") == "CC BY-SA 4.0" and img.get("src", "").startswith("https://upload.wikimedia.org/")
