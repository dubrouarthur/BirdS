"""Lives, freshness asks and the per-kind purge of the caches (birds/harness/cachepolicy.py, docs/CACHES.md), and the
console's « Caches » tab (birds/web/admin.py)."""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from birds.harness import cachepolicy as CP
from birds.harness import geo, toolcache
from birds.harness.cachepolicy import DAY, HOUR, MIN
from birds.harness.toolcache import L2, MemoryCacheStore
from birds.harness.tools import search_budget
from birds.harness.tools.opendata import http as odhttp

SECRET = b"k" * 32
WIKI = "https://fr.wikipedia.org/api/rest_v1/page/summary/Unesco?redirect=true"
COMMUNE = "https://geo.api.gouv.fr/communes?nom=roubaix&fields=nom"


class Clock:
    def __init__(self, t: float = 1_796_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for k in CP.KINDS:
        monkeypatch.delenv("BIRD_CACHE_TTL_" + k.upper(), raising=False)
    epochs = CP.Epochs()
    for kind in CP.PURGEABLE:  # the same hooks as the process-wide object, on a fresh one
        epochs.on_purge(kind, lambda k=kind: geo.POLICY.clear_kind(k))
        if kind in ("search", "news"):
            epochs.on_purge(kind, lambda k=kind: search_budget.CACHE.clear_kind(k))
    monkeypatch.setattr(CP, "EPOCHS", epochs)
    monkeypatch.setattr(geo, "POLICY", geo.Policy())
    search_budget.CACHE.reset()
    yield epochs
    search_budget.CACHE.reset()


# ---------------------------------------------------------------- lives


def test_the_agreed_table():
    now = datetime(2026, 12, 2, 12, 0, tzinfo=ZoneInfo("Europe/Paris")).timestamp()
    assert CP.ttl("encyclopedia") == CP.ttl("papers") == CP.ttl("companies") == CP.ttl("statistics") == 7 * DAY
    assert CP.ttl("places") == CP.ttl("images") == 30 * DAY
    assert CP.ttl("water") == CP.ttl("routes") == DAY
    assert (CP.ttl("search"), CP.ttl("weather"), CP.ttl("news"), CP.ttl("quotes")) == (6 * HOUR, 30 * MIN, 15 * MIN, MIN)
    assert CP.ttl("holidays", now=now) == pytest.approx(29.5 * DAY)  # until 1 January in Paris
    assert CP.ttl("fx", now=now) == toolcache.fx_ttl(now)  # unchanged: the ECB's next publication
    assert CP.ttl("about_bird") is None  # ships with the code
    late = datetime(2026, 12, 31, 23, 0, tzinfo=ZoneInfo("Europe/Paris")).timestamp()
    assert CP.ttl("holidays", now=late) == DAY  # a day at least


def test_every_open_data_host_has_its_kind_and_life():
    life = {h: CP.kind_of_url(f"https://{h}/x") for h in odhttp.HOSTS}
    assert "other" not in life.values(), life
    assert odhttp.life_of(WIKI) == 7 * DAY
    assert odhttp.life_of(COMMUNE) == 30 * DAY
    assert odhttp.life_of("https://hubeau.eaufrance.fr/api/v1/qualite_eau_potable/resultats_dis?code_commune=1") == DAY
    assert odhttp.life_of("https://api.coingecko.com/api/v3/simple/price?ids=bitcoin") == MIN
    assert odhttp.life_of("https://boamp-datadila.opendatasoft.com/api/x") == HOUR
    assert CP.kind_of_url("https://data.geopf.fr/navigation/itineraire?start=1") == "routes"
    assert CP.kind_of_url("https://data.geopf.fr/geocodage/search?q=Lyon") == "places"
    assert CP.kind_of_parts(("met", "https://api.met.no/x")) == "weather"
    assert CP.kind_of_parts(("opendata", "wikipedia-search", "fr", "unesco", 5)) == "encyclopedia"


def test_the_environment_overrides_a_life_without_code(monkeypatch):
    monkeypatch.setenv("BIRD_CACHE_TTL_ENCYCLOPEDIA", "3d")
    monkeypatch.setenv("BIRD_CACHE_TTL_SEARCH", "45m")
    monkeypatch.setenv("BIRD_CACHE_TTL_HOLIDAYS", "12h")
    monkeypatch.setenv("BIRD_CACHE_TTL_PAPERS", "nonsense")
    assert (CP.ttl("encyclopedia"), CP.ttl("search"), CP.ttl("holidays")) == (3 * DAY, 45 * MIN, 12 * HOUR)
    assert CP.ttl("papers") == 7 * DAY  # unreadable: ignored
    assert odhttp.life_of(WIKI) == 3 * DAY
    assert CP.describe("encyclopedia", "fr") == "3 j" and CP.describe("holidays", "en") == "12 h"
    assert [CP.parse_duration(x) for x in ("90", "2 h", "7j", "1.5d", "-1", "")] == [90, 7200, 7 * DAY, 1.5 * DAY,
                                                                                       None, None]


def test_the_console_speaks_english_too():
    from birds.web.admin import caches_view

    assert set(CP.EN) == set(CP.KINDS)
    for name, k in CP.KINDS.items():
        assert bool(CP.EN[name][1]) == bool(k.terms), name  # a provider's terms said in both languages
    rows = {r["kind"]: r for r in caches_view("en")["kinds"]}
    assert rows["weather"]["life"] == "MET's Expires (else 30 min)" and rows["holidays"]["life"] == "until 1 January"
    assert rows["statistics"]["sources"] == "Eurostat, World Bank, INSEE"


def test_a_life_of_zero_keeps_nothing(monkeypatch):
    monkeypatch.setenv("BIRD_CACHE_TTL_ENCYCLOPEDIA", "0")
    key = geo.Policy.key("opendata", WIKI)
    geo.POLICY.put(key, {"extract": "x"}, odhttp.life_of(WIKI))
    assert geo.POLICY.get(key) is None
    assert CP.describe("encyclopedia", "fr") == "non gardé"


# ---------------------------------------------------------------- freshness asks


@pytest.mark.parametrize("text", ["Quel temps fait-il aujourd'hui ?", "Les dernières nouvelles de l'Unesco",
                                  "Qui est le président actuellement", "latest results", "what is it right now",
                                  "Le cours en ce moment"])  # fmt: skip
def test_freshness_words_are_a_net(text):
    assert CP.asks_fresh(text)


@pytest.mark.parametrize("text", ["Qui est l'Unesco ?", "Roubaix, combien d'habitants ?", "Jours fériés 2026",
                                  "Explain the derivative"])  # fmt: skip
def test_no_freshness_without_the_words(text):
    assert not CP.asks_fresh(text)


def test_a_fresh_turn_skips_what_its_kind_deems_too_old():
    clock = Clock()
    geo.POLICY.wall = clock
    wiki, commune = geo.Policy.key("opendata", WIKI), geo.Policy.key("opendata", COMMUNE)
    geo.POLICY.put(wiki, {"extract": "Unesco"}, 7 * DAY)
    geo.POLICY.put(commune, [{"nom": "Roubaix"}], 30 * DAY)
    clock.t += 5
    assert geo.POLICY.get(wiki) and geo.POLICY.get(commune)
    with CP.fresh():
        assert geo.POLICY.get(wiki) is None  # encyclopedia: the source is asked again
        assert geo.POLICY.get(commune) == [{"nom": "Roubaix"}]  # a commune's code cannot be « fresher »
        geo.POLICY.put(wiki, {"extract": "Unesco, new"}, 7 * DAY)  # the fresh answer refreshes the cache
    assert geo.POLICY.get(wiki) == {"extract": "Unesco, new"}


def test_search_results_three_minutes_old_at_most_when_fresh(monkeypatch):
    t = [1000.0]
    monkeypatch.setattr(search_budget, "now", lambda: t[0])
    c = search_budget.CACHE
    c.put("k", (["r"], {}), 6 * HOUR)
    t[0] += 120
    with CP.fresh():
        assert c.get("k") == (["r"], {})
    assert c.get("k", recency="day") == (["r"], {})  # the model's own recency: the same rule
    t[0] += 120
    with CP.fresh():
        assert c.get("k") is None
    assert c.get("k", recency="day") is None
    assert c.get("k") == (["r"], {})


def test_weather_keeps_mets_expires_whatever_the_ask():
    assert CP.max_age("weather") is None
    with CP.fresh():
        assert CP.max_age("weather") is None and CP.max_age("fx") is None and CP.max_age("encyclopedia") == 0


# ---------------------------------------------------------------- purge


def two_instances(clean, store, clock):
    """Two « instances »: their own L1 and their own view of the epochs, one shared store."""
    pols, views = [], []
    for _ in range(2):
        p = geo.Policy()
        p.wall = clock
        p.l2 = L2(store, SECRET, wall=clock, background=False)
        e = CP.Epochs(monotonic=clock, check_s=30.0)
        e.attach(p.l2.breaker.run)
        e.on_purge("encyclopedia", lambda p=p: p.clear_kind("encyclopedia"))
        e.on_purge("places", lambda p=p: p.clear_kind("places"))
        pols.append(p)
        views.append(e)
    return pols, views


def test_purge_one_kind_everywhere_and_only_that_kind(clean, monkeypatch):
    clock, store = Clock(), MemoryCacheStore(now=Clock())
    store.clock = clock
    (a, b), (ea, eb) = two_instances(clean, store, clock)
    monkeypatch.setattr(geo, "POLICY", a)
    monkeypatch.setattr(CP, "EPOCHS", ea)
    wiki, commune = geo.Policy.key("opendata", WIKI), geo.Policy.key("opendata", COMMUNE)
    a.put(wiki, {"extract": "Unesco"}, 7 * DAY)
    a.put(commune, [{"nom": "Roubaix"}], 30 * DAY)
    monkeypatch.setattr(geo, "POLICY", b)
    monkeypatch.setattr(CP, "EPOCHS", eb)
    geo.Policy.key("opendata", WIKI), geo.Policy.key("opendata", COMMUNE)
    assert b.get(wiki) == {"extract": "Unesco"} and b.get(commune)  # b now holds both (from L2)
    # the console, on instance a: « Vider » encyclopedia
    monkeypatch.setattr(geo, "POLICY", a)
    monkeypatch.setattr(CP, "EPOCHS", ea)
    got = ea.purge(["encyclopedia"])
    assert got["encyclopedia"]["local"] == 1 and got["encyclopedia"]["shared"] == 1  # written once since
    assert a.get(wiki) is None and a.get(commune)  # here at once, the other kind kept
    # instance b: its memory still holds it until it reads the epochs (30 s at most), then empties that kind
    monkeypatch.setattr(geo, "POLICY", b)
    monkeypatch.setattr(CP, "EPOCHS", eb)
    clock.t += 31
    assert b.get(wiki) is None
    assert b.get(commune) == [{"nom": "Roubaix"}]
    # the old shared entry is never read again: the key carries the new epoch
    assert any(k.startswith("tc:v1:0:encyclopedia.1:") for k in [toolcache.L2.store_key(b.l2, "x", "encyclopedia")])


def test_purge_all_and_counts_without_a_store(clean):
    geo.POLICY.put(geo.Policy.key("opendata", WIKI), {"extract": "x"}, DAY)
    search_budget.CACHE.put("q", (["r"], {}), HOUR)
    search_budget.CACHE.put("n", (["h"], "lab"), HOUR, kind="news")
    got = clean.purge(list(CP.PURGEABLE))
    assert got["encyclopedia"] == {"local": 1, "shared": None}
    assert got["search"]["local"] == 1 and got["news"]["local"] == 1
    assert clean.of("encyclopedia") == 1  # this instance's own epoch moved (the disk mirror follows it)
    assert search_budget.CACHE.get("q") is None


def test_disk_mirror_follows_the_epoch(clean, tmp_path):
    key = geo.Policy.key("opendata", WIKI)
    geo.POLICY.put(key, {"extract": "x"}, DAY, str(tmp_path))
    fresh = geo.Policy()
    assert fresh.get(key, str(tmp_path)) == {"extract": "x"}
    clean.purge(["encyclopedia"])
    assert geo.Policy().get(key, str(tmp_path)) is None


def test_purge_reaches_the_answers_memo(clean):
    from birds.harness.answer_cache import Memo

    store = MemoryCacheStore()
    memo = Memo(object(), store, SECRET, mode="on")
    clean.attach(memo.breaker.run)
    _, before, _ = memo._keys(b"same input")
    clean.purge(["answers"])
    _, after, _ = memo._keys(b"same input")
    assert before != after and after.startswith("am:v1:0.1:")


# ---------------------------------------------------------------- the console


def test_console_lists_and_purges_with_a_confirmation(clean, capsys):
    pytest.importorskip("fastapi")
    from fake_supabase import PUBLISHABLE, URL, FakeSupabase
    from fake_supabase import SECRET as SB
    from fastapi.testclient import TestClient

    from birds.web.server import create_app
    from birds.web.settings import Settings

    code = "owner-console-code-2026"
    app = create_app(Settings(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=b"a" * 32,
                              supabase_url=URL, supabase_secret_key=SB, supabase_publishable_key=PUBLISHABLE,
                              admin_code=code, accounts=False))  # fmt: skip
    FakeSupabase(fixed_code="123456")
    c = TestClient(app)
    assert c.get("/api/admin/caches").status_code == 401
    assert c.post("/api/admin/session", json={"code": code}).status_code == 200
    geo.POLICY.put(geo.Policy.key("opendata", WIKI), {"extract": "x"}, DAY)
    r = c.get("/api/admin/caches?lang=fr")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    rows = {k["kind"]: k for k in r.json()["kinds"]}
    assert rows["encyclopedia"]["life"] == "7 j" and rows["encyclopedia"]["local"] == 1
    assert rows["weather"]["terms"] and rows["about_bird"]["purge"] is False
    assert "Unesco" not in r.text and "wikipedia.org" not in r.text  # counters only, never a key or a query
    w = {"X-Bird-Admin": "1"}
    assert c.post("/api/admin/caches/purge", json={"kind": "encyclopedia", "confirm": "encyclopedia"}).status_code == 403
    assert c.post("/api/admin/caches/purge", json={"kind": "encyclopedia", "confirm": "weather"},
                  headers=w).status_code == 400  # fmt: skip
    assert c.post("/api/admin/caches/purge", json={"kind": "about_bird", "confirm": "about_bird"},
                  headers=w).status_code == 404  # fmt: skip
    evil = {**w, "Origin": "https://evil.example"}  # another site's page, even with the header: refused
    assert c.post("/api/admin/caches/purge", json={"kind": "all", "confirm": "all"}, headers=evil).status_code == 403
    assert c.post("/api/admin/caches/purge", json={"kind": "all", "confirm": "all", "x": 1},
                  headers=w).status_code == 422  # fmt: skip
    capsys.readouterr()
    r = c.post("/api/admin/caches/purge", json={"kind": "encyclopedia", "confirm": "encyclopedia"}, headers=w)
    assert r.status_code == 200 and r.json()["local"] == 1 and r.json()["shared"] is None
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    audit = [x for x in lines if x.get("event") == "admin" and x.get("action") == "cache_purge"]
    assert audit == [{"event": "admin", "action": "cache_purge", "via": "code", "ok": True, "kind": "encyclopedia",
                      "local": 1}]  # fmt: skip
    r = c.post("/api/admin/caches/purge", json={"kind": "all", "confirm": "all"}, headers=w)
    assert r.status_code == 200 and set(r.json()["kinds"]) == set(CP.PURGEABLE)
    clean.attach(lambda cmds: None)  # a shared store that does not answer: 503, never « vidé »
    capsys.readouterr()
    r = c.post("/api/admin/caches/purge", json={"kind": "all", "confirm": "all"}, headers=w)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "cache_store"
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    assert [x["ok"] for x in lines if x.get("action") == "cache_purge"] == [False]


def test_a_store_that_does_not_answer_purges_nothing_and_says_so(clean):
    calls = []

    def down(cmds):
        calls.append(cmds)
        return None

    clean.attach(down)
    key = geo.Policy.key("opendata", WIKI)
    geo.POLICY.put(key, {"extract": "x"}, DAY)
    with pytest.raises(CP.StoreUnavailable):
        clean.purge(list(CP.PURGEABLE))
    assert clean.of("encyclopedia") == 0  # never a local epoch the next refresh would read back
    assert len(calls) == 1 and all(c[0] == "INCRBY" for c in calls[0])  # every epoch in one call: never half done


def test_purge_empties_l1_by_the_entrys_own_kind(clean, monkeypatch):
    key = geo.Policy.key("opendata", WIKI)
    geo.POLICY.put(key, {"extract": "x"}, DAY)
    monkeypatch.setattr(geo, "KEY_KIND", type(geo.KEY_KIND)())  # the bounded key map forgot it: still purged
    assert clean.purge(["encyclopedia"])["encyclopedia"]["local"] == 1
    assert geo.POLICY.get(key) is None


def test_purge_deletes_the_disk_files_of_that_kind_only(clean, tmp_path):
    wiki, commune = geo.Policy.key("opendata", WIKI), geo.Policy.key("opendata", COMMUNE)
    geo.POLICY.put(wiki, {"extract": "x"}, DAY, str(tmp_path))
    geo.POLICY.put(commune, [{"nom": "Roubaix"}], DAY, str(tmp_path))
    clean.purge(["encyclopedia"])
    # a restart without a shared store starts its epochs at 0 again: the purged file must be gone, not just tagged
    assert not (tmp_path / f"{wiki}.json").exists() and (tmp_path / f"{commune}.json").exists()


def test_points_of_interest_keep_seven_days_and_follow_a_fresh_ask():
    assert CP.kind_of_url("https://overpass-api.de/api/interpreter?data=x") == "pois"
    assert CP.ttl("pois") == 7 * DAY and CP.ttl("places") == 30 * DAY
    with CP.fresh():
        assert CP.max_age("pois") == 0


def test_a_fresh_ask_follows_worker_threads():
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(1) as pool:
        with CP.fresh(), toolcache.private():
            seen = pool.submit(CP.carry(lambda: (CP.is_fresh(), toolcache.is_private()))).result()
        assert seen == (True, True)
        assert pool.submit(CP.carry(CP.is_fresh)).result() is False
