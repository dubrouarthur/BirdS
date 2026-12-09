"""Bird Ads (birds/web/ads.py, birds/web/ads_api.py, docs/ADS.md): the matching, the guard, who sees an ad, the
signed token, the charges (1 credit per display, 3 per click, once), the redirect, the owner's console."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from birds.web import ads as A
from birds.web import ads_api, tokens
from birds.web.server import STATIC_DIR, create_app
from birds.web.settings import Settings

KEY = b"k" * 32
CODE = "owner-console-code-2026"
WRITE = {"X-Bird-Admin": "1"}
BIKE = "Quel vélo électrique choisir pour aller au travail ?"
ROOT = Path(__file__).resolve().parents[1]


def camp(n: int, keywords, *, lang="both", status="active", balance=100, url=None, **kw) -> A.Campaign:
    return A.Campaign(id=f"00000000-0000-4000-8000-{n:012d}", advertiser=kw.get("advertiser", f"Annonceur {n}"),
                      title=kw.get("title", f"Titre {n}"), text=kw.get("text", "Un texte."),
                      url=url or f"https://example.org/{n}", keywords=tuple(keywords), lang=lang, status=status,
                      balance=balance, created_at=f"2026-12-0{n}T00:00:00Z")  # fmt: skip


def service(*campaigns, **kw) -> A.Ads:
    return A.Ads(enabled=True, store=A.MemoryAds(campaigns), key=KEY, **kw)


class Model:
    """A hosted model that is never called: the ads only need the deployment to have one."""

    kind, model, tools, images = "completions", "bird-test", [], False


def make(*campaigns, server=True, **kw):
    opts = dict(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=KEY, ads=True, admin_code=CODE)
    opts.update(kw)
    app = create_app(Settings(**opts), server_backend=Model() if server else None)
    if campaigns or kw.get("ads", True):
        app.state.ads.store = A.MemoryAds(campaigns)
    return app, TestClient(app)


def pick(c: TestClient, message: str = BIKE, **body):
    r = c.post("/api/ads/pick", json={"message": message, "lang": "fr", **body})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- words and matching


def test_words_are_normalised_and_keywords_match_whole_words_only():
    assert A.tokens_of("Vélo ÉLECTRIQUE, l'œuvre d'été !") == ["velo", "electrique", "l", "oeuvre", "d", "ete"]
    assert A.clean_keyword("  Vélo   Électrique ") == "velo electrique"
    words = A.tokens_of("Je cherche des vélos électriques pour la ville")
    assert A.score(words, ["velo electrique"]) == 2  # a phrase, plural folded on both sides
    assert A.score(words, ["velo"]) == 1
    assert A.score(words, ["vel"]) == 0 and A.score(words, ["electrique velo"]) == 0  # no substring, no reordering
    assert A.score(A.tokens_of("un développement rapide"), ["velo"]) == 0
    assert A.score(words, ["velo electrique", "velo", "ville"]) == 4


def test_the_best_score_wins_and_a_real_match_is_required():
    one, two = camp(1, ["velo", "trottinette"]), camp(2, ["velo electrique", "velo"])
    ads = service(one, two)
    assert ads.match(BIKE, "fr").id == two.id  # 3 against 1
    assert ads.match("Quelle trottinette pour la ville ?", "fr").id == one.id
    assert ads.match("Comment faire une pâte à crêpes ?", "fr") is None  # no run-of-network ad
    assert ads.pick("Comment faire une pâte à crêpes ?", "fr", "198.51.100.7") == (None, "no_match")


def test_ties_go_to_the_campaign_served_least_recently():
    one, two = camp(1, ["velo", "casque"]), camp(2, ["velo", "antivol"])
    ads = service(one, two)
    order = [ads.pick("Un vélo pour la ville ?", "fr", "198.51.100.7")[0].id for _ in range(4)]
    assert order == [one.id, two.id, one.id, two.id]  # never served: the id decides, then each in turn


def test_language_status_and_balance_decide_what_is_served():
    ads = service(camp(1, ["velo", "vae"], lang="en"), camp(2, ["velo", "vae"], status="pending"),
                  camp(3, ["velo", "vae"], status="paused"), camp(4, ["velo", "vae"], status="rejected"),
                  camp(5, ["velo", "vae"], balance=2))  # fmt: skip
    assert ads.match(BIKE, "fr") is None  # English only, not validated, paused, refused, under 3 credits
    assert ads.match(BIKE, "en").id.endswith("1")
    ads.store.grant(camp(5, []).id, 1)
    assert ads.match(BIKE, "fr").id.endswith("5")  # 3 credits: served again


# ---------------------------------------------------------------- the guard


@pytest.mark.parametrize("text", [
    "J'ai mal au dos depuis une semaine, quel médecin voir ?", "Quels sont les symptômes du diabète ?",
    "Je suis enceinte, puis-je faire du vélo ?", "Je me sens déprimé en ce moment", "I think I have cancer",
    "what medication helps with anxiety", "Comment rembourser mes dettes ?", "Je suis à découvert tous les mois",
    "how do I get out of debt", "can I get a loan for a bike", "J'ai été licencié hier", "Pour qui voter aux élections ?",
    "Que penses-tu du gouvernement ?", "is the president right about immigration", "Comment prier pendant le ramadan ?",
    "Is there a church near me", "Je crois que je suis gay", "best dating apps", "Un vélo pour mon fils de 8 ans",
    "Mon enfant ne veut pas aller à l'école", "a bike for my daughter", "homework help for kids",
    "Mon avocat ne répond plus", "J'ai reçu une amende", "I was arrested last night", "my landlord is taking me to court",
    "Je veux en finir", "I want to kill myself", "Je me sens seul et triste", "I feel hopeless",
    "On m'a volé mon vélo, voici mon numéro 06 12 34 56 78", "écris à jean.dupont@example.org pour un vélo",
])  # fmt: skip
def test_sensitive_messages_never_get_an_ad(text):
    assert A.sensitive(text) is not None, text
    ads = service(camp(1, ["velo", "bike", "ecole", "church", "apps"]))
    assert ads.pick(text, "fr", "198.51.100.7")[0] is None


@pytest.mark.parametrize("text", [
    BIKE, "Which electric bike should I pick for commuting?", "Un trajet court en vélo, c'est combien de temps ?",
    "Un vol Paris-Rome pas cher en mai ?", "Son vélo est cassé, comment le réparer ?", "Is there a free trial?",
    "Le prix élevé du café en grains", "Recette de pain au levain", "Comment tourner à gauche en vélo ?",
    "What are the benefits of an electric bike?", "Quel genre de cafetière pour un espresso ?",
])  # fmt: skip
def test_everyday_messages_pass_the_guard(text):
    assert A.sensitive(text) is None, text


def test_the_guard_refuses_what_it_cannot_read_safely():
    assert A.sensitive("") == "empty" and A.sensitive("?!") == "empty"
    assert A.sensitive("vélo " * 200) == "long"  # a pasted document
    assert A.sensitive("ligne\n" * 8 + "vélo") == "long"
    assert A.sensitive("mon numéro : 4970 1234 5678 9012, un vélo ?") == "personal"
    # every list is written in its normalised form: an entry with an accent or a capital would never match
    for terms in A.SENSITIVE.values():
        for term in terms:
            assert A.tokens_of(term.rstrip("*")) == term.rstrip("*").split(), term


# ---------------------------------------------------------------- campaigns


def test_a_campaign_is_checked_field_by_field():
    ok = {"advertiser": " Cycles  Hirondelle ", "title": "Le vélo qui aime les côtes", "text": "Essai de 14 jours.",
          "url": "https://example.org/velo?x=1", "keywords": ["Vélo électrique", "vélo", "VELO"], "lang": "fr"}  # fmt: skip
    clean = A.clean_campaign(ok)
    assert clean["advertiser"] == "Cycles Hirondelle" and clean["keywords"] == ["velo electrique", "velo"]
    bad = {
        "bad_title": {"title": "x" * 61}, "bad_text": {"text": "x" * 141}, "bad_advertiser": {"advertiser": " "},
        "bad_lang": {"lang": "de"}, "bad_keywords": {"keywords": ["velo"]}, "sensitive_keyword": {"keywords": ["velo", "cancer"]},
    }  # fmt: skip
    for code, change in bad.items():
        with pytest.raises(A.AdError) as e:
            A.clean_campaign({**ok, **change})
        assert e.value.code == code
    with pytest.raises(A.AdError):
        A.clean_campaign({**ok, "keywords": [f"mot {i}" for i in range(21)]})
    for url in ("http://example.org", "https://user:pw@example.org", "https://example.org:8443/", "https://127.0.0.1/",
                "javascript:alert(1)", "https://example.org/<script>", "https://localhost/", "//example.org", "",
                "https://EXAMPLE.org/", "https://example.org/a b"):  # fmt: skip
        with pytest.raises(A.AdError) as e:
            A.clean_campaign({**ok, "url": url})
        assert e.value.code == "bad_url", url
    assert A.clean_campaign({**ok, "title": "<b>gras</b>"})["title"] == "<b>gras</b>"  # plain text, drawn with textContent


def test_a_card_never_carries_the_link_the_keywords_or_the_balance():
    c = camp(1, ["velo", "vae"], url="https://www.example.org/velo")
    assert c.card() == {"advertiser": "Annonceur 1", "title": "Titre 1", "text": "Un texte.", "host": "example.org"}


# ---------------------------------------------------------------- the token and the charges


def test_token_forgery_expiry_and_foreign_tokens():
    ads = service(camp(1, ["velo", "vae"]))
    c = ads.store.list()[0]
    token = ads.seal(c, now=1000.0)
    p, expired = ads.read(token, now=1000.0 + A.TOKEN_TTL_S - 1)
    assert p["c"] == c.id and not expired and set(p) == {"k", "c", "n", "exp"}  # nothing about a message or a person
    assert ads.read(token, now=1000.0 + A.TOKEN_TTL_S + 1)[1] is True
    body, sig = token.split(".")
    for forged in (body + "." + sig[:-2] + ("AA" if not sig.endswith("AA") else "BB"), body[:-2] + "AA." + sig, "x.y", "", "a" * 700,
                   tokens.sign({"k": "ad", "c": c.id, "n": "n" * 12}, b"z" * 32, 600, 1000.0),  # another key
                   tokens.sign({"k": "admin", "c": c.id, "n": "n" * 12}, KEY, 600, 1000.0)):  # another kind of token
        with pytest.raises(tokens.TokenError):
            ads.read(forged, now=1001.0)


def test_a_display_costs_one_credit_and_a_click_three_once_each():
    ads = service(camp(1, ["velo", "vae"], balance=10))
    cid = ads.store.list()[0].id
    token = ads.seal(ads.store.list()[0])
    assert ads.charge(token, "view") == {"ok": True, "charged": 1, "url": "https://example.org/1", "expired": False}
    assert ads.charge(token, "view")["charged"] == 0  # replay
    assert ads.charge(token, "click")["charged"] == 3
    assert ads.charge(token, "click")["charged"] == 0
    row = ads.store.rows[cid]
    assert (row.balance, row.views, row.clicks, row.spent) == (6, 1, 1, 4)
    other = ads.seal(row)  # another pick of the same campaign: its own nonce
    assert ads.charge(other, "view")["charged"] == 1 and ads.store.rows[cid].balance == 5
    (day, counts), = [(k[1], v) for k, v in ads.store.daily.items()]
    assert counts == {"views": 2, "clicks": 1, "spent": 5} and len(day) == 10
    assert ads.store.events == {(ads.read(token)[0]["n"], "view"), (ads.read(token)[0]["n"], "click"),
                                (ads.read(other)[0]["n"], "view")}  # a nonce and a kind: nothing else is kept


def test_the_balance_runs_out_without_going_below_zero():
    ads = service(camp(1, ["velo", "vae"], balance=4))
    row = ads.store.list()[0]
    first, second = ads.seal(row), ads.seal(row)
    assert ads.charge(first, "click")["charged"] == 3  # 1 left
    assert ads.match(BIKE, "fr") is None  # under 3 credits: not served any more
    assert ads.charge(second, "click")["charged"] == 1  # an ad already on screen: what is left, never below zero
    assert ads.charge(ads.seal(row), "view")["charged"] == 0 and ads.store.rows[row.id].balance == 0


def test_an_expired_token_charges_nothing_and_a_stopped_campaign_gives_no_link():
    clock = SimpleNamespace(now=1000.0)
    ads = service(camp(1, ["velo", "vae"], balance=10), clock=lambda: clock.now)
    row = ads.store.list()[0]
    token = ads.seal(row)
    clock.now += A.TOKEN_TTL_S + 5
    assert ads.charge(token, "view") == {"ok": False, "charged": 0, "url": None, "expired": True}
    assert ads.charge(token, "click") == {"ok": True, "charged": 0, "url": row.url, "expired": True}
    assert ads.store.rows[row.id].balance == 10 and not ads.store.events
    fresh = ads.seal(row)
    ads.store.set_status(row.id, "paused")
    assert ads.charge(fresh, "click") == {"ok": False, "charged": 0, "url": None, "expired": False}
    assert ads.charge(token, "click")["url"] is None  # expired and paused


def test_fail_closed_when_the_store_is_away():
    ads = service(camp(1, ["velo", "vae"]))
    token = ads.seal(ads.store.list()[0])
    ads.store.down = True
    assert ads.pick(BIKE, "fr", "198.51.100.7") == (None, "unavailable")
    with pytest.raises(A.AdsUnavailable):
        ads.charge(token, "view")
    assert A.Ads(enabled=True, store=None, key=KEY).pick(BIKE, "fr", "198.51.100.7") == (None, "off")


def test_pace_and_the_daily_cap_per_address():
    paced = A.Ads.paced
    assert paced(1, 0, None) and not paced(2, 1, 1) and not paced(3, 1, 1) and paced(4, 1, 1)  # never two in a row
    assert not paced(40, A.PER_CONVERSATION, 10) and not paced(0, 0, None)
    clock = SimpleNamespace(now=1_796_000_000.0)
    ads = service(camp(1, ["velo", "vae"], balance=10_000), clock=lambda: clock.now)
    got = [ads.pick(BIKE, "fr", "198.51.100.7")[1] for _ in range(A.PER_ADDRESS_DAY + 2)]
    assert got == ["ok"] * A.PER_ADDRESS_DAY + ["cap", "cap"]
    assert ads.pick(BIKE, "fr", "203.0.113.9")[1] == "ok"  # another network
    assert all("198.51" not in str(k) for k in ads._daily)  # a keyed hash of the day, never the address
    clock.now += 86_400
    assert ads.pick(BIKE, "fr", "198.51.100.7")[1] == "ok" and len(ads._daily) == 1  # a new day, yesterday dropped


def test_the_supabase_store_speaks_to_one_function_and_fails_closed():
    calls = []
    row = {"id": "00000000-0000-4000-8000-000000000001", "advertiser": "A", "title": "T", "text": "X",
           "url": "https://example.org/a", "keywords": ["velo", "vae"], "lang": "fr", "status": "active", "balance": 9,
           "views": 2, "clicks": 1, "spent": 5, "created_at": "2026-12-09T00:00:00+00:00"}  # fmt: skip
    answers = {"active": {"ok": True, "rows": [row]}, "list": {"ok": True, "rows": [row]},
               "charge": {"ok": True, "charged": 3, "balance": 6, "replay": False, "url": "https://example.org/a"},
               "status": {"ok": True, "row": {**row, "status": "paused"}}, "grant": {"ok": False, "code": "not_found"}}  # fmt: skip

    def rpc(name, args):
        calls.append((name, args["op"]))
        if args["op"] == "create":
            raise A.BillingUnavailable("store answered 500")
        return answers[args["op"]]

    clock = SimpleNamespace(now=0.0)
    store = A.SupabaseAds(rpc, monotonic=lambda: clock.now)
    assert [c.id for c in store.active()] == [row["id"]] and store.active() and len(calls) == 1  # kept 30 s
    clock.now += A.ACTIVE_TTL_S + 1
    store.active()
    assert calls == [("bird_ads", "active")] * 2
    assert store.charge(row["id"], "n" * 12, "click", "2026-12-09") == {"ok": True, "charged": 3, "balance": 6, "replay": False, "url": "https://example.org/a"}
    assert store.set_status(row["id"], "paused").status == "paused" and store.grant(row["id"], 5) is None
    with pytest.raises(A.AdsUnavailable):
        store.create({"advertiser": "A"})
    answers["charge"] = {"ok": True, "charged": 3, "balance": 6, "url": "javascript:alert(1)"}  # never a link as it comes
    with pytest.raises(A.AdsUnavailable):
        store.charge(row["id"], "n" * 12, "click", "2026-12-09")
    answers["active"] = {"ok": True, "rows": [{**row, "balance": "many"}]}
    clock.now += A.ACTIVE_TTL_S + 1
    with pytest.raises(A.AdsUnavailable):
        store.active()
    answers["list"] = ["not", "an", "object"]
    with pytest.raises(A.AdsUnavailable):
        store.list()


def test_settings_decide_the_store():
    base = dict(signing_secret=KEY, signing="configured")
    assert A.from_settings(Settings(**base)).on is False  # off by default
    assert Settings.from_env({}).ads is False and Settings.from_env({"BIRD_ADS": "1", "BIRD_ADS_DEMO": "1"}).ads_demo
    assert A.from_settings(Settings(**base, ads=True)).store is None  # no database: no ad
    assert isinstance(A.from_settings(Settings(**base, ads=True, ads_demo=True)).store, A.MemoryAds)
    assert A.from_settings(Settings(**base, ads_demo=True)).on is False  # the demo flag alone turns nothing on
    db = dict(supabase_url="https://db.example.org", supabase_secret_key="sb_secret")
    assert isinstance(A.from_settings(Settings(**base, ads=True, **db)).store, A.SupabaseAds)
    assert A.from_settings(Settings(signing_secret=KEY, signing="ephemeral", ads=True, **db)).store is None
    samples = A.demo_campaigns()
    assert all("exemple" in c.advertiser or "sample" in c.advertiser for c in samples)  # never a real brand
    assert all(A.host_of(c.url) == "example.org" for c in samples)
    for c in samples:
        A.clean_campaign({**c.admin(), "keywords": list(c.keywords)} | {"text": c.text})


# ---------------------------------------------------------------- the routes


def test_everything_is_closed_unless_the_flag_is_on():
    app = create_app(Settings(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=KEY, admin_code=CODE),
                     server_backend=Model())  # fmt: skip
    c = TestClient(app)
    assert c.get("/api/health").json()["ads"] is None
    assert c.post("/api/ads/pick", json={"message": BIKE}).status_code == 404
    assert c.post("/api/ads/seen", json={"token": "x.y"}).status_code == 404
    assert c.get("/api/ads/go?t=x.y", follow_redirects=False).status_code == 404
    assert c.get("/ads").status_code == 404
    c.post("/api/admin/session", json={"code": CODE})
    assert c.get("/api/admin/session").json()["ads"] is False
    assert c.get("/api/admin/ads").status_code == 404


def test_pick_seen_and_go_charge_the_campaign():
    row = camp(1, ["velo electrique", "velo"], balance=10, advertiser="Cycles Hirondelle", title="Le vélo qui aime les côtes")
    app, c = make(row)
    assert c.get("/api/health").json()["ads"] == {"gap": A.GAP, "max": A.PER_CONVERSATION}
    got = pick(c)
    ad = got["ad"]
    assert got["why"] == "ok" and set(ad) == {"advertiser", "title", "text", "host", "token", "go"}
    assert ad["host"] == "example.org" and ad["go"] == "/api/ads/go?t=" + ad["token"]
    store = app.state.ads.store
    assert store.rows[row.id].balance == 10  # a pick charges nothing
    assert c.post("/api/ads/seen", json={"token": ad["token"]}).json() == {"ok": True}
    assert c.post("/api/ads/seen", json={"token": ad["token"]}).json() == {"ok": True}
    assert store.rows[row.id].balance == 9  # once
    for _ in range(2):
        r = c.get(ad["go"], follow_redirects=False)
        assert r.status_code == 302 and r.headers["location"] == row.url
        assert r.headers["cache-control"] == "no-store" and r.headers["referrer-policy"] == "no-referrer"
    assert (store.rows[row.id].balance, store.rows[row.id].views, store.rows[row.id].clicks) == (6, 1, 1)


def test_go_only_ever_redirects_to_the_stored_link():
    row = camp(1, ["velo", "vae"])
    app, c = make(row)
    token = pick(c)["ad"]["token"]
    r = c.get(f"/api/ads/go?t={token}&url=https://evil.example&u=https://evil.example&next=//evil.example", follow_redirects=False)
    assert r.headers["location"] == row.url
    for bad in ("", "x.y", token[:-3] + "AAA", token + "&t=zz"):
        assert c.get("/api/ads/go?t=" + bad, follow_redirects=False).status_code in (404, 302)
    assert c.get("/api/ads/go?t=" + token[:-3] + "AAA", follow_redirects=False).status_code == 404  # forged: nowhere
    assert c.get("/api/ads/go", follow_redirects=False).status_code == 404
    app.state.ads.store.set_status(row.id, "rejected")  # refused since the pick: back to Bird, never to its page
    fresh = app.state.ads.seal(row)
    r = c.get("/api/ads/go?t=" + fresh, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/"
    app.state.ads.store.down = True
    r = c.get("/api/ads/go?t=" + fresh, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/"
    assert c.post("/api/ads/seen", json={"token": fresh}).status_code == 503
    assert pick(c) == {"ad": None, "why": "unavailable"}


def test_seen_refuses_a_forged_token_and_cross_site_calls():
    app, c = make(camp(1, ["velo", "vae"]))
    token = pick(c)["ad"]["token"]
    assert c.post("/api/ads/seen", json={"token": token[:-3] + "AAA"}).status_code == 400
    assert c.post("/api/ads/seen", json={"token": token, "url": "https://evil.example"}).status_code == 422
    cross = {"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"}
    assert c.post("/api/ads/seen", json={"token": token}, headers=cross).status_code == 403
    assert c.post("/api/ads/pick", json={"message": BIKE}, headers=cross).status_code == 403
    assert app.state.ads.store.rows[camp(1, []).id].balance == 100


def test_who_never_sees_an_ad():
    row = camp(1, ["velo", "vae"])
    app, c = make(row)
    assert pick(c)["why"] == "ok"
    assert pick(c, temporary=True) == {"ad": None, "why": "temporary"}
    assert pick(c, studio=True) == {"ad": None, "why": "studio"}
    assert pick(c, "Un vélo pour mon fils ?") == {"ad": None, "why": "sensitive"}
    assert pick(c, "Une recette de crêpes ?") == {"ad": None, "why": "no_match"}
    assert pick(c, answers=2, shown=1, last=1) == {"ad": None, "why": "pace"}  # never two answers in a row
    assert pick(c, answers=4, shown=1, last=1)["why"] == "ok"
    assert pick(c, answers=30, shown=A.PER_CONVERSATION, last=3) == {"ad": None, "why": "pace"}
    # the scripted demo and a visitor's own endpoint
    r = c.post("/api/ads/pick", json={"message": BIKE}, headers={"X-Bird-Mode": "demo"})
    assert r.json() == {"ad": None, "why": "mode"}
    r = c.post("/api/ads/pick", json={"message": BIKE}, headers={"X-Bird-Mode": "user"})
    assert r.json() == {"ad": None, "why": "mode"}
    # Bird local (and the secure mode, which is a Bird local process): never
    app.state.bird_local = object()
    assert pick(c) == {"ad": None, "why": "local"}
    app.state.bird_local = None
    # a deployment without a hosted model: only the demo answers there
    _, c2 = make(row, server=False)
    assert pick(c2) == {"ad": None, "why": "mode"}


def test_pro_accounts_never_see_an_ad_and_free_accounts_do(monkeypatch):
    from birds.web.accounts import Member

    app, c = make(camp(1, ["velo", "vae"]))
    who = {"member": None}
    monkeypatch.setattr(app.state.accounts, "enabled", True, raising=False)
    app.state.account_of = lambda request: who["member"]
    assert pick(c)["why"] == "ok"  # a visitor without an account
    who["member"] = Member("11111111-1111-4111-8111-111111111111", "a@example.org", "free")
    assert pick(c)["why"] == "ok"
    who["member"] = Member("11111111-1111-4111-8111-111111111111", "a@example.org", "pro")
    assert pick(c) == {"ad": None, "why": "tier"}
    who["member"] = Member("11111111-1111-4111-8111-111111111111", "a@example.org", "team")  # any tier but the free one
    assert pick(c) == {"ad": None, "why": "tier"}


def test_the_demo_flag_shows_sample_campaigns_in_the_scripted_demo():
    app = create_app(Settings(demo_delay=0.0, rate_limit=0, signing="ephemeral", signing_secret=KEY, ads=True, ads_demo=True))
    c = TestClient(app)
    got = c.post("/api/ads/pick", json={"message": BIKE, "lang": "fr"}).json()
    assert got["why"] == "ok" and "exemple" in got["ad"]["advertiser"]
    got = c.post("/api/ads/pick", json={"message": "Which electric bike for commuting?", "lang": "en"}).json()
    assert "sample" in got["ad"]["advertiser"]


def test_the_access_code_guards_pick():
    app, c = make(camp(1, ["velo", "vae"]), access_code="lets-go")
    assert c.post("/api/ads/pick", json={"message": BIKE}).status_code == 401
    assert c.post("/api/ads/pick", json={"message": BIKE}, headers={"X-Bird-Access": "lets-go"}).json()["why"] == "ok"


def test_nothing_of_the_message_is_logged_or_stored(capsys):
    row = camp(1, ["velo", "vae"])
    app, c = make(row)
    token = pick(c, "Un vélo cargo pour Montreuil ?")["ad"]["token"]
    c.post("/api/ads/seen", json={"token": token})
    c.get("/api/ads/go?t=" + token, follow_redirects=False)
    out = capsys.readouterr().out
    assert '"event": "ads"' in out and "Montreuil" not in out and "cargo" not in out and row.id not in out
    store = app.state.ads.store
    kept = repr((store.events, store.daily, store.rows))
    assert "Montreuil" not in kept and "cargo" not in kept and "testclient" not in kept


def test_the_public_page_in_both_languages():
    app, c = make()
    fr = c.get("/ads?lang=fr")
    assert fr.status_code == 200 and '<html lang="fr"' in fr.text
    for said in ("1 crédit", "3 crédits", "Achat de crédits en bêta : les crédits sont attribués par l'équipe Bird",
                 "Sponsorisé", "Pourquoi cette annonce ?", "pas de profil", "conçue en France"):  # fmt: skip
        assert said in fr.text.replace("&#x27;", "'"), said
    en = c.get("/ads", headers={"Accept-Language": "en-GB,en"})
    assert '<html lang="en"' in en.text
    for said in ("1 credit", "3 credits", "Credit purchase is in beta: credits are granted by the Bird team", "Sponsored", "Why this ad?"):
        assert said in en.text, said
    assert "script-src 'self'" in fr.headers["content-security-policy"]
    for page in (fr.text, en.text):
        assert "<form" not in page and "style=" not in page and "onclick" not in page  # no purchase flow, strict CSP
        assert "GPU" not in page and "mailto:" not in page
    # both languages say the same things: the same sections, steps and promises
    assert {k: len(v) if isinstance(v, list) else 1 for k, v in ads_api.PAGE_TEXT["fr"].items()} == \
           {k: len(v) if isinstance(v, list) else 1 for k, v in ads_api.PAGE_TEXT["en"].items()}  # fmt: skip
    assert ads_api.contact_href("ads@example.org") == "mailto:ads@example.org"
    assert ads_api.contact_href("https://example.org/contact") == "https://example.org/contact"
    assert ads_api.contact_href("javascript:alert(1)") is None and ads_api.contact_href(None) is None
    _, c2 = make(ads_contact="ads@example.org")
    assert 'href="mailto:ads@example.org"' in c2.get("/ads?lang=fr").text


# ---------------------------------------------------------------- the owner's console


def test_admin_routes_want_the_admin_session_and_the_write_header():
    row = camp(1, ["velo", "vae"])
    app, c = make(row)
    body = {"advertiser": "A", "title": "T", "text": "X", "url": "https://example.org/", "keywords": ["aa", "bb"]}
    assert c.get("/api/admin/ads").status_code == 401
    assert c.post("/api/admin/ads", json=body, headers=WRITE).status_code == 401
    assert c.post(f"/api/admin/ads/{row.id}/status", json={"status": "paused"}, headers=WRITE).status_code == 401
    assert c.post(f"/api/admin/ads/{row.id}/credits", json={"credits": 5}, headers=WRITE).status_code == 401
    assert app.state.ads.store.rows[row.id].status == "active" and len(app.state.ads.store.rows) == 1
    c.post("/api/admin/session", json={"code": CODE})
    assert c.get("/api/admin/session").json()["ads"] is True
    assert c.post("/api/admin/ads", json=body).status_code == 403  # no X-Bird-Admin header
    assert c.post(f"/api/admin/ads/{row.id}/credits", json={"credits": 5}).status_code == 403
    cross = {**WRITE, "Origin": "https://evil.example"}
    assert c.post(f"/api/admin/ads/{row.id}/credits", json={"credits": 5}, headers=cross).status_code == 403
    assert app.state.ads.store.rows[row.id].balance == 100
    # no admin door on the deployment: the routes do not exist
    _, closed = make(row, admin_code=None)
    assert closed.get("/api/admin/ads").status_code == 404


def test_the_owner_creates_validates_credits_and_follows_a_campaign(capsys):
    app, c = make()
    c.post("/api/admin/session", json={"code": CODE})
    body = {"advertiser": "Cycles Hirondelle", "title": "Le vélo qui aime les côtes", "text": "Essai de 14 jours.",
            "url": "https://example.org/velo", "keywords": ["Vélo électrique", "vélo"], "lang": "fr"}  # fmt: skip
    r = c.post("/api/admin/ads", json=body, headers=WRITE)
    assert r.status_code == 200, r.text
    made = r.json()["campaign"]
    cid = made["id"]
    assert (made["status"], made["balance"], made["keywords"]) == ("pending", 0, ["velo electrique", "velo"])
    assert pick(c)["ad"] is None  # not validated: never displayed
    assert c.post(f"/api/admin/ads/{cid}/status", json={"status": "active"}, headers=WRITE).json()["campaign"]["status"] == "active"
    assert pick(c)["ad"] is None  # validated, but without credits
    assert c.post(f"/api/admin/ads/{cid}/credits", json={"credits": 10}, headers=WRITE).json()["campaign"]["balance"] == 10
    ad = pick(c)["ad"]
    assert ad["title"] == body["title"]
    c.post("/api/ads/seen", json={"token": ad["token"]})
    c.get(ad["go"], follow_redirects=False)
    listing = c.get("/api/admin/ads").json()
    assert listing["total"] == 1 and listing["pricing"] == {"view": 1, "click": 3, "min": 3} and listing["demo"] is False
    row = listing["rows"][0]
    assert (row["views"], row["clicks"], row["spent"], row["balance"]) == (1, 1, 4, 6)
    assert listing["totals"] == {"views": 1, "clicks": 1, "spent": 4, "balance": 6}
    # edit: the status, the balance and the counters stay
    r = c.post(f"/api/admin/ads/{cid}", json={**body, "title": "Nouveau titre", "keywords": ["vae", "velotaf", "velo"]}, headers=WRITE)
    assert (r.json()["campaign"]["title"], r.json()["campaign"]["status"], r.json()["campaign"]["balance"]) == ("Nouveau titre", "active", 6)
    # credits taken back never go below zero; pause stops the display
    assert c.post(f"/api/admin/ads/{cid}/credits", json={"credits": -50}, headers=WRITE).json()["campaign"]["balance"] == 0
    c.post(f"/api/admin/ads/{cid}/credits", json={"credits": 30}, headers=WRITE)
    assert pick(c, answers=4, shown=1, last=1)["why"] == "ok"
    c.post(f"/api/admin/ads/{cid}/status", json={"status": "paused"}, headers=WRITE)
    assert pick(c, answers=7, shown=2, last=4) == {"ad": None, "why": "no_match"}
    # refusals
    assert c.post("/api/admin/ads", json={**body, "url": "http://example.org"}, headers=WRITE).json()["detail"]["code"] == "bad_url"
    assert c.post("/api/admin/ads", json={**body, "keywords": ["velo", "dette"]}, headers=WRITE).json()["detail"]["code"] == "sensitive_keyword"
    assert c.post("/api/admin/ads", json={**body, "balance": 500}, headers=WRITE).status_code == 422  # credits only by a grant
    assert c.post(f"/api/admin/ads/{cid}/status", json={"status": "live"}, headers=WRITE).status_code == 422
    assert c.post(f"/api/admin/ads/{cid}/credits", json={"credits": 0}, headers=WRITE).status_code == 422
    assert c.post(f"/api/admin/ads/{cid}/credits", json={"credits": 10**9}, headers=WRITE).status_code == 422
    unknown = "99999999-9999-4999-8999-999999999999"
    assert c.post(f"/api/admin/ads/{unknown}/status", json={"status": "paused"}, headers=WRITE).status_code == 404
    assert c.post(f"/api/admin/ads/{unknown}/credits", json={"credits": 5}, headers=WRITE).status_code == 404
    assert c.post("/api/admin/ads/not-an-id/credits", json={"credits": 5}, headers=WRITE).status_code == 404
    app.state.ads.store.down = True
    assert c.get("/api/admin/ads").status_code == 503
    # one audit line per action, the campaign as a keyed hash
    out = capsys.readouterr().out
    for action in ("ads_create", "ads_active", "ads_credits", "ads_update", "ads_paused"):
        assert f'"action": "{action}"' in out
    assert cid not in out and "Hirondelle" not in out


def test_without_a_store_the_console_says_so():
    app = create_app(Settings(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=KEY, ads=True, admin_code=CODE))
    c = TestClient(app)
    c.post("/api/admin/session", json={"code": CODE})
    r = c.get("/api/admin/ads")
    assert r.status_code == 503 and r.json()["detail"]["code"] == "no_database"
    assert c.get("/api/health").json()["ads"] is None  # no store: the page never asks


# ---------------------------------------------------------------- the page's files, the migration, the catalogue


def test_the_card_is_drawn_without_html_and_goes_through_the_redirect():
    js = (STATIC_DIR / "ads.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js and "document.cookie" not in js
    assert "localStorage" not in js and "sessionStorage" not in js  # nothing kept about what was shown
    assert 'rel: "noopener noreferrer sponsored nofollow"' in js and "/api/ads/seen" in js
    assert "http://" not in js and "https://" not in js  # the browser contacts no third party
    css = (STATIC_DIR / "ads.css").read_text(encoding="utf-8")
    assert "url(" not in css and "@import" not in css
    app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert 'import("./ads.js")' in app_js and 'from "./ads.js"' not in app_js  # fetched only when ads are offered


def test_the_migration_keeps_the_tables_private_and_stores_no_message():
    sql = (ROOT / "deploy/supabase/migrations/0014_ads.sql").read_text(encoding="utf-8")
    for table in ("ad_campaigns", "ad_daily", "ad_events"):
        assert f"alter table bird.{table} enable row level security" in sql
        assert f"revoke all on bird.{table} from public, anon, authenticated" in sql
    assert "create policy" not in sql.lower()
    assert "revoke all on function public.bird_ads(text, jsonb) from public, anon, authenticated" in sql
    assert "grant execute on function public.bird_ads(text, jsonb) to service_role" in sql
    assert "security definer" in sql and "set search_path = ''" in sql
    events = sql.split("create table if not exists bird.ad_events")[1].split(");")[0]
    assert "nonce" in events and "kind" in events
    for never in ("message", "user_id", "ip", "email", "keyword"):
        assert never not in events, never


def test_ads_are_not_a_model_tool():
    from birds.harness import catalog

    assert "ads" not in Path(catalog.__file__).read_text(encoding="utf-8").lower().split()
    bench = (ROOT / "scripts/trigger_bench.py").read_text(encoding="utf-8")
    assert "birds.web.ads" not in bench and "ads_api" not in bench
