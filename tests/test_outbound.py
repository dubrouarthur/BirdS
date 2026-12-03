"""Fewer outside calls, and the console that shows them (docs/measures/outbound-2026-12-02.md): the per-service
counters (birds/harness/outbound.py) and their daily table (birds/web/outbound_stats.py, « Services appelés »), the
account reads kept a short while (accounts.py), read_page's memory of sites that refuse it (tools/web.py), one
request for the same picture search (office_media.Fetcher), the alternative search held back when the first one is
already full (tools/search.search_many)."""

from __future__ import annotations

import threading
import time

import httpx
import pytest

from birds.harness import outbound

pytest.importorskip("fastapi")


@pytest.fixture(autouse=True)
def _fresh():
    outbound.reset()
    yield
    outbound.reset()


# ---------------------------------------------------------------- counters


def test_classify_names_a_service_never_a_site():
    assert outbound.classify("abc.endpoints.huggingface.cloud") == "model"
    assert outbound.classify("rolzu.supabase.co") == "supabase"
    assert outbound.classify("fr.wikipedia.org") == "wikipedia"
    assert outbound.classify("www.wikidata.org") == "wikidata"
    assert outbound.classify("api.openverse.org") == "openverse"
    assert outbound.classify("api.search.brave.com") == "brave"
    assert outbound.classify("www.lemonde.fr") == "pages"
    assert outbound.classify("www.lemonde.fr", "/favicon.ico") == "favicons"
    assert outbound.classify("evil-wikipedia.org") == "pages"  # a suffix, never a substring
    outbound.register("https://search.example.net/", "searxng")
    assert outbound.classify("search.example.net:443") == "searxng"


def test_every_httpx_request_is_counted_with_errors_and_latency():
    outbound.install()
    outbound.install()  # idempotent

    def h(req):
        return httpx.Response(403 if "blocked" in req.url.path else 200, json={})

    c = httpx.Client(transport=httpx.MockTransport(h))
    c.get("https://fr.wikipedia.org/w/api.php")
    c.get("https://fr.wikipedia.org/blocked")
    c.get("https://www.lemonde.fr/a")

    def boom(req):
        raise httpx.ConnectError("no route")

    with pytest.raises(httpx.ConnectError):
        httpx.Client(transport=httpx.MockTransport(boom)).get("https://api.openverse.org/v1/images/")
    snap = outbound.snapshot()["services"]
    assert snap["wikipedia"]["calls"] == 2 and snap["wikipedia"]["errors"] == 1
    assert snap["pages"]["calls"] == 1 and snap["openverse"]["errors"] == 1
    assert sum(snap["wikipedia"]["buckets"]) == 2
    assert "lemonde" not in str(outbound.snapshot())  # no host, no URL kept


def test_percentiles_from_the_histogram_and_tools():
    assert outbound.percentile([0] * 8, 0.5) is None
    assert outbound.percentile([5, 3, 1, 0, 0, 0, 0, 1], 0.5) == 100
    assert outbound.percentile([5, 3, 1, 0, 0, 0, 0, 1], 0.95) == 10000
    outbound.count_tool("web_search")
    outbound.count_tool("read_page", error=True)
    assert outbound.snapshot()["tools"] == {"web_search": {"calls": 1, "errors": 0},
                                            "read_page": {"calls": 1, "errors": 1}}  # fmt: skip


def test_flush_sends_deltas_once_and_summary_sorts():
    from birds.web import outbound_stats as O

    O.reset()
    sent = []
    outbound.count("model", 300, False)
    outbound.count("model", 120, True)
    outbound.count_tool("web_search")
    assert O.flush(lambda n, a: sent.append((n, a)), "2026-12-02", force=True) == 2
    name, args = sent[0]
    assert name == "bird_outbound_add" and args["d"] == "2026-12-02"
    model = next(r for r in args["rows"] if r["name"] == "model")
    assert model["calls"] == 2 and model["errors"] == 1 and model["ms"][1] == 1 and model["ms"][2] == 1
    assert O.flush(lambda n, a: sent.append((n, a)), "2026-12-02", force=True) == 0  # nothing new
    outbound.count("model", 50, False)
    O.flush(lambda n, a: sent.append((n, a)), "2026-12-02", force=True)
    assert sent[-1][1]["rows"] == [{"kind": "service", "name": "model", "calls": 1, "errors": 0,
                                     "ms": [1, 0, 0, 0, 0, 0, 0, 0]}]  # fmt: skip

    def down(n, a):
        raise RuntimeError("away")

    outbound.count("searxng", 50, False)
    assert O.flush(down, "2026-12-02", force=True) == 0
    assert O.pending()[0]["name"] == "searxng"  # kept for the next flush
    got = O.summary({"available": True, "rows": [
        {"kind": "service", "name": "searxng", "calls": 3, "errors": 0, "ms": [3, 0, 0, 0, 0, 0, 0, 0]},
        {"kind": "service", "name": "model", "calls": 9, "errors": 1, "ms": [0, 0, 0, 9, 0, 0, 0, 0]},
        {"kind": "tool", "name": "read_page", "calls": 4, "errors": 2}], "daily": [{"day": "2026-12-02", "calls": 12}]})
    assert [s["name"] for s in got["services"]] == ["model", "searxng"]
    assert got["services"][0]["cost"] == "gpu" and got["services"][0]["p50_ms"] == 1000
    assert got["services"][0]["share"] == 0.75 and got["tools"][0]["error_rate"] == 0.5
    assert O.summary(None)["available"] is False
    O.reset()


def test_admin_services_panel_reads_the_table():
    from fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase
    from fastapi.testclient import TestClient

    from birds.web import outbound_stats as O
    from birds.web.server import create_app
    from birds.web.settings import Settings

    O.reset()
    fake = FakeSupabase(fixed_code="123456")
    app = create_app(Settings(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=b"k" * 32,
                              supabase_url=URL, supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE,
                              admin_code="owner-console-code-2026", accounts=False))  # fmt: skip
    app.state.accounts.auth._client = fake.client()
    c = TestClient(app)
    assert c.get("/api/admin/services").status_code in (401, 404)  # never without the console's session
    assert c.post("/api/admin/session", json={"code": "owner-console-code-2026"}).status_code == 200
    outbound.count("wikipedia", 200, False)
    outbound.count_tool("lookup_entity")
    got = c.get("/api/admin/services?days=30").json()
    assert got["available"] is True and got["days"] == 30
    names = {s["name"] for s in got["services"]}
    assert "wikipedia" in names and got["tools"][0]["name"] == "lookup_entity"
    assert all("url" not in s and "host" not in s for s in got["services"])
    fake.outbound_available = False
    assert c.get("/api/admin/services").json()["available"] is False  # the function missing: said, not failed
    O.reset()


# ---------------------------------------------------------------- Supabase reads kept a short while


def _accounts(clock):
    from fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase

    from birds.web import accounts as A
    from birds.web.settings import Settings

    fake = FakeSupabase(fixed_code="123456")
    s = Settings(signing="configured", signing_secret=b"k" * 32, supabase_url=URL, supabase_secret_key=SECRET,
                 supabase_publishable_key=PUBLISHABLE, user_daily_messages=10, user_daily_agent=2)  # fmt: skip
    acc = A.from_settings(s, client=fake.client())
    acc._monotonic = clock
    uid = fake.add_user("ana@example.org")
    session = fake.session_for(uid)
    session["user"] = {"id": uid, "email": "ana@example.org"}
    member, sealed = acc.sign_in(session, time.time())
    return acc, fake, member, sealed


def _count(fake, what):
    return sum(1 for _, path, _ in fake.calls if path.split("?")[0].endswith(what))


def test_usage_shown_on_a_page_open_is_read_once_per_usage_s_and_a_charge_refreshes_it():
    from birds.web import accounts as A

    t = [100.0]
    acc, fake, member, _ = _accounts(lambda: t[0])
    policy = acc.policy(member)
    now = time.time()
    acc.usage(member, policy, now)
    acc.usage(member, policy, now)
    assert _count(fake, "bird_usage") == 1
    state, _ = acc.charge(member, policy, 1, 0, now)  # a message: always counted in the database
    assert _count(fake, "bird_usage") == 2 and state.m == 1
    assert acc.usage(member, policy, now).m == 1 and _count(fake, "bird_usage") == 2  # the charge's totals
    t[0] += A.USAGE_S + 1
    acc.usage(member, policy, now)
    assert _count(fake, "bird_usage") == 3


def test_a_revoked_account_still_stops_within_check_s_and_the_tier_is_read_less_often():
    from birds.web import accounts as A

    t = [100.0]
    acc, fake, member, sealed = _accounts(lambda: t[0])
    members_at_signin = _count(fake, "bird_member")
    t[0] += A.CHECK_S + 1
    got, _ = acc.resolve(sealed, time.time())
    assert got is not None and _count(fake, "/auth/v1/user") == 1
    assert _count(fake, "bird_member") == members_at_signin  # tier still fresh (TIER_S)
    fake.access.clear()  # signed out everywhere / deleted: Supabase no longer knows the token
    t[0] += A.CHECK_S + 1
    got, cookie = acc.resolve(sealed, time.time())
    assert got is None and cookie == ""


def test_two_requests_of_one_page_make_one_check():
    from birds.web import accounts as A

    t = [100.0]
    acc, fake, member, sealed = _accounts(lambda: t[0])
    t[0] += A.CHECK_S + 1
    slow = acc.auth.user

    def user(at):
        time.sleep(0.05)
        return slow(at)

    acc.auth.user = user
    threads = [threading.Thread(target=acc.resolve, args=(sealed, time.time())) for _ in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert _count(fake, "/auth/v1/user") == 1


# ---------------------------------------------------------------- read_page: sites that refused lately


def _ctx(handler):
    from pathlib import Path

    from birds.harness.config import Config, Context

    cfg = Config(workspace=Path("/tmp"), audit_file=None)
    return Context(config=cfg, http=httpx.Client(transport=httpx.MockTransport(handler)), search=None, lang="fr",
                   request="horaires", message="horaires", found=[], sources=[], images=[])  # fmt: skip


def test_a_site_that_answered_403_is_not_asked_again_for_a_while(monkeypatch):
    from birds.harness import guard
    from birds.harness.tools import web

    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    asked = []

    def h(req):
        asked.append(req.url.path)
        return httpx.Response(403, headers={"content-type": "text/html", "cf-mitigated": "challenge"}, text="x")

    t = [0.0]
    monkeypatch.setattr(web, "BLOCKED", web.SiteMemo(ttl=1800, clock=lambda: t[0]))
    for path in ("/fr/horaires", "/fr/horaires", "/fr/tarifs", "/fr/acces"):  # the same 403 page across turns
        with pytest.raises(guard.ToolError, match="HTTP 403"):
            web.read_page({"url": f"https://www.toureiffel.paris{path}"}, _ctx(h))
    # the same page is not asked again; two refused paths set the site aside (a Cloudflare challenge)
    assert asked == ["/fr/horaires", "/fr/tarifs"] and web.page_blocked("https://toureiffel.paris/autre")
    t[0] += 1801
    assert not web.page_blocked("https://www.toureiffel.paris/")
    with pytest.raises(guard.ToolError):
        web.read_page({"url": "https://www.toureiffel.paris/fr/tarifs"}, _ctx(h))
    assert len(asked) == 3


def test_a_404_is_the_page_not_the_site(monkeypatch):
    from birds.harness import guard
    from birds.harness.tools import web

    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    with pytest.raises(guard.ToolError):
        web.read_page({"url": "https://www.lemonde.fr/x"}, _ctx(lambda req: httpx.Response(404, text="")))
    assert not web.page_blocked("https://www.lemonde.fr/y")


def test_site_memo_is_bounded():
    from birds.harness.tools import web

    m = web.SiteMemo(max_sites=3)
    for k in range(10):
        m.note(f"https://s{k}.example/a", "HTTP 403")
        m.note(f"https://s{k}.example/b", "HTTP 403")
    assert len(m._data) <= 3 and len(m._pages) <= 3 and len(m._paths) <= 3
    assert m.get("https://s9.example/c") == "HTTP 403"


def test_one_refused_path_does_not_block_the_site_for_everyone():
    """The memory is shared by every person on the instance: one path answering 403 (an admin page, a redirect
    to a banned page) stops that page only; the site is set aside once two different paths refused."""
    from birds.harness.tools import web

    t = [0.0]
    m = web.SiteMemo(ttl=1800, clock=lambda: t[0])
    m.note("https://fr.wikipedia.org/wp-admin/?x=1", "HTTP 403")
    assert m.get("https://fr.wikipedia.org/wp-admin/?x=1") == "HTTP 403"
    assert m.get("https://fr.wikipedia.org/wiki/Tour_Eiffel") is None
    m.note("https://fr.wikipedia.org/wp-admin/?x=2", "HTTP 403")  # the same path, another query: still one path
    assert m.get("https://fr.wikipedia.org/wiki/Tour_Eiffel") is None
    m.note("https://fr.wikipedia.org/autre", "HTTP 403")
    assert m.get("https://fr.wikipedia.org/wiki/Tour_Eiffel") == "HTTP 403"
    t[0] += 1801
    assert m.get("https://fr.wikipedia.org/wiki/Tour_Eiffel") is None


def test_a_rate_limit_or_an_outage_is_remembered_minutes_only(monkeypatch):
    from birds.harness import guard
    from birds.harness.tools import web

    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    t = [0.0]
    monkeypatch.setattr(web, "BLOCKED", web.SiteMemo(ttl=1800, clock=lambda: t[0]))
    with pytest.raises(guard.ToolError, match="HTTP 429"):
        web.read_page({"url": "https://example.org/a"}, _ctx(lambda req: httpx.Response(429, text="")))
    assert web.page_blocked("https://example.org/a") and not web.page_blocked("https://example.org/b")
    t[0] += web.BUSY_SITE_S + 1
    assert not web.page_blocked("https://example.org/a")


def test_the_memory_keeps_no_url_nor_query():
    from birds.harness.tools import web

    m = web.SiteMemo()
    m.note("https://example.org/compte/marie.dupont?iban=FR7630006000011234567890189", "HTTP 403")
    held = repr((m._data, m._pages, m._paths))
    assert "marie" not in held and "FR76" not in held and "compte" not in held


# ---------------------------------------------------------------- pictures: one request per search


def test_the_same_picture_search_asked_at_once_is_one_request(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from birds.harness import office_media as om

    asked = []

    def json_once(self, url, retry=1.2, headers=None):
        asked.append(url)
        time.sleep(0.05)
        return {"results": [{"id": 1}]}

    def image_once(self, url):
        asked.append(url)
        return b"png"

    monkeypatch.setattr(om.Fetcher, "_json", json_once)
    monkeypatch.setattr(om.Fetcher, "_image", image_once)
    f = om.Fetcher(None, object())
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda _: f.json("https://api.openverse.org/v1/images/?q=Eiffel"), range(3)))
    assert got == [{"results": [{"id": 1}]}] * 3 and len(asked) == 1
    got[0]["results"].clear()  # a caller changing its copy never changes the others'
    assert f.json("https://api.openverse.org/v1/images/?q=Eiffel")["results"] == [{"id": 1}]
    f.image("https://x.example/a.png")
    f.image("https://x.example/a.png")
    assert asked.count("https://x.example/a.png") == 1
    f.json("https://api.example/k", headers={"Authorization": "k"})
    f.json("https://api.example/k", headers={"Authorization": "k"})
    assert asked.count("https://api.example/k") == 2  # a call with a key is never shared


def test_a_picture_is_shared_only_under_the_same_egress_policy(monkeypatch):
    """The key is the egress policy, not the configuration object: a configuration is made per turn (its id is
    reused by chance), and an answer fetched under looser rules must never reach a caller under stricter ones."""
    from types import SimpleNamespace

    from birds.harness import office_media as om

    asked = []
    monkeypatch.setattr(om.Fetcher, "_image", lambda self, url: asked.append(url) or b"png")
    open_cfg = lambda: SimpleNamespace(allowed_ports=(80, 443), allow_domains=(), deny_domains=(), pin_dns=True)  # noqa: E731
    om.Fetcher(None, open_cfg()).image("https://x.example/a.png")
    om.Fetcher(None, open_cfg()).image("https://x.example/a.png")  # the next turn, a new configuration
    assert len(asked) == 1
    strict = SimpleNamespace(allowed_ports=(443,), allow_domains=(), deny_domains=("x.example",), pin_dns=True)
    om.Fetcher(None, strict).image("https://x.example/a.png")
    assert len(asked) == 2


def test_a_failed_picture_search_is_never_kept(monkeypatch):
    from birds.harness import office_media as om

    n = [0]

    def flaky(self, url, retry=1.2, headers=None):
        n[0] += 1
        if n[0] == 1:
            raise ValueError("HTTP 429")
        return {"results": []}

    monkeypatch.setattr(om.Fetcher, "_json", flaky)
    f = om.Fetcher(None, object())
    with pytest.raises(ValueError):
        f.json("https://api.openverse.org/v1/images/?q=x")
    assert f.json("https://api.openverse.org/v1/images/?q=x") == {"results": []}


# ---------------------------------------------------------------- the alternative query


def _searx(count, delay=0.0):
    from birds.harness.tools import search as S

    asked = []

    def h(req):
        asked.append(dict(req.url.params)["q"])
        if delay:
            time.sleep(delay)
        rows = [{"url": f"https://s{i}.example/{len(asked)}", "title": f"r{i}", "content": "texte " * 10,
                 "engines": ["google"]} for i in range(count)]  # fmt: skip
        return httpx.Response(200, json={"results": rows, "unresponsive_engines": []})

    sx = S.FallbackSearch(S.SearxngBackend("https://sx.example", httpx.Client(transport=httpx.MockTransport(h))), None)
    return S, sx, asked


def test_a_full_first_answer_needs_no_alternative_search():
    S, sx, asked = _searx(10)
    results, info = S.search_many(sx, ["prix électricité France", "tarif électricité 2026"], 5, "fr")
    assert asked == ["prix électricité France"] and len(results) == 5 and not info.get("alt_query")


def test_a_thin_or_slow_first_answer_still_gets_the_alternative(monkeypatch):
    S, sx, asked = _searx(2)
    results, info = S.search_many(sx, ["prix électricité France", "tarif électricité 2026"], 5, "fr")
    assert sorted(asked) == ["prix électricité France", "tarif électricité 2026"] and info.get("alt_query")
    monkeypatch.setattr(S, "ALT_HEDGE_S", 0.05)
    S.reset_state()
    S2, sx2, asked2 = _searx(10, delay=0.2)
    S2.search_many(sx2, ["métro parisien histoire", "histoire du métro de Paris"], 5, "fr")
    assert len(asked2) == 2


def test_an_alternative_in_another_language_always_goes():
    S, sx, asked = _searx(10)
    S.search_many(sx, ["erreur de segmentation", "segmentation fault core dumped"], 5, "fr")
    assert len(asked) == 2


def test_a_tool_name_outside_the_catalogue_is_never_kept():
    """The model may write any tool name; the counters go to the database: only catalogue names are kept."""
    from birds.harness import outbound

    outbound.reset()
    outbound.count_tool("chercher_marie_dupont_75011")
    outbound.count_tool("web_search")
    tools = outbound.snapshot()["tools"]
    assert set(tools) == {"unknown", "web_search"}
    outbound.reset()


def test_a_degraded_searxng_counts_each_of_its_requests():
    # audit of the chat systems (P3): one instance may ask twice per search (default engines, then the fallback
    # ones); each request is a call of « searxng » in the counters, not only the codes in the logs
    from birds.harness.tools import search as S

    outbound.install()
    outbound.register("https://searx-count.test/", "searxng")
    S._DEGRADED.pop("https://searx-count.test/search", None)
    seen = []

    def handler(request):
        seen.append(request.url.params.get("engines"))
        if not request.url.params.get("engines"):
            return httpx.Response(200, json={"results": [], "unresponsive_engines": [["google", "CAPTCHA"]]})
        return httpx.Response(200, json={"results": [{"title": "T", "url": "https://site.test/a", "content": "x",
                                                      "engines": ["mojeek"]}]})  # fmt: skip

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        got = S.SearxngBackend("https://searx-count.test", http).search("bird", 3, "fr")
    S._DEGRADED.pop("https://searx-count.test/search", None)
    assert got and len(seen) == 2
    assert outbound.snapshot()["services"]["searxng"]["calls"] == 2
