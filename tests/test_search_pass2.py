"""Web search, pass 2 (02/12/2026, docs/measures/web-search-pass2-2026-12-02.md): freshness, ranking and reading.

Every case is the real code (make_search, FallbackSearch, SearxngBackend, web_search, read_page) over an
httpx.MockTransport: no network, nothing live."""

from __future__ import annotations

import tempfile
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from birds.harness import Config, Context, guard
from birds.harness.tools import search as S
from birds.harness.tools import search_rank as R
from birds.harness.tools import web


@pytest.fixture(autouse=True)
def _clean():
    S.reset_state()
    from birds.harness import geo, wikimedia

    wikimedia.reset()
    geo.POLICY.reset()
    yield
    S.reset_state()


def _ctx(handler, **kw) -> Context:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    cfg = Config(workspace=Path(tempfile.mkdtemp()))
    for k, v in kw.pop("cfg", {}).items():
        setattr(cfg, k, v)
    c = Context(config=cfg, http=http, lang=kw.pop("lang", "fr"))
    for k, v in kw.items():
        setattr(c, k, v)
    return c


# ---------------------------------------------------------------- freshness


def _wiki_answer():
    return {"query": {"pages": [
        {"index": 1, "title": "Gazole", "fullurl": "https://fr.wikipedia.org/wiki/Gazole",
         "extract": "Le gazole est un carburant. En 2022, le prix moyen du gazole a dépassé 2 € le litre."},
        {"index": 2, "title": "Prix des carburants en France",
         "fullurl": "https://fr.wikipedia.org/wiki/Prix_des_carburants_en_France",
         "extract": "Le prix du gazole à la pompe : 1,85 € en moyenne en 2023."}]}}  # fmt: skip


def test_a_today_search_answered_by_wikipedia_is_flagged_not_current():
    """« prix du gazole aujourd'hui », SearXNG on CAPTCHA, Wikipédia answers: the model is told these pages are
    encyclopedic, not current, and the step says « non actualisé »."""

    def h(req):
        if req.url.host == "searx.local":
            return httpx.Response(200, json={"results": [], "unresponsive_engines": [["google", "CAPTCHA"]]})
        if req.url.host.endswith("wikipedia.org"):
            return httpx.Response(200, json=_wiki_answer())
        return httpx.Response(404)

    ctx = _ctx(h, request="prix du gazole aujourd'hui", cfg={"searxng_url": "http://searx.local"})
    ctx.search = S.make_search(ctx.config, ctx.http)
    out = web.web_search({"query": "prix du gazole", "recency": "day"}, ctx)
    assert "encyclopedic pages, not today's news" in out and "give no current price" in out
    assert out.count("(encyclopedia, not current)") == 3  # the note, then each of the two results
    assert ctx.step_info.get("not_recent") is True
    trail = [t for t in ctx.step_info.get("tried", [])]
    assert trail  # SearXNG then Wikipédia
    from birds.web.backends import HarnessBackend

    step = SimpleNamespace(tool="web_search", arguments={"query": "prix du gazole"}, error=None, info=ctx.step_info,
                           result=out, chars=len(out), flags=[], decision="allow", seconds=0.1)  # fmt: skip
    ev = HarnessBackend._step_event(0, step, "fr")
    assert "non actualisé" in str(ev.data if hasattr(ev, "data") else ev)


def test_without_a_time_filter_wikipedia_is_not_flagged():
    def h(req):
        if req.url.host == "searx.local":
            return httpx.Response(200, json={"results": [], "unresponsive_engines": [["google", "CAPTCHA"]]})
        return httpx.Response(200, json=_wiki_answer())

    ctx = _ctx(h, request="c'est quoi le gazole", cfg={"searxng_url": "http://searx.local"})
    ctx.search = S.make_search(ctx.config, ctx.http)
    out = web.web_search({"query": "gazole"}, ctx)
    assert "encyclopedia" not in out and not ctx.step_info.get("not_recent")


def test_an_empty_answer_under_a_time_filter_is_asked_again_wider_and_not_counted():
    sent = []

    def h(req):
        p = dict(req.url.params)
        sent.append(p.get("time_range"))
        if p.get("time_range") == "week":
            return httpx.Response(200, json={"results": [], "unresponsive_engines": []})
        return httpx.Response(200, json={"results": [
            {"title": "Causes de la Révolution française", "url": "https://fr.wikipedia.org/wiki/Causes",
             "content": "Les causes de la Révolution française", "engines": ["bing"]},
            {"title": "Révolution : les causes", "url": "https://www.histoire.example/causes",
             "content": "Les causes de la Révolution", "engines": ["bing"]},
            {"title": "La crise financière de 1788", "url": "https://www.lumni.example/revolution",
             "content": "causes de la Révolution française", "engines": ["bing"]}], "unresponsive_engines": []})  # fmt: skip

    ctx = _ctx(h, request="cherche les causes de la Révolution française")
    ctx.search = S.FallbackSearch(S.SearxngBackend("http://searx.local", ctx.http), None)
    out = web.web_search({"query": "causes de la Révolution française", "recency": "week"}, ctx)
    assert "Nothing was found in the past week; older results" in out and "Causes de la Révolution" in out
    assert sent[0] == "week" and sent[-1] is None  # then no time filter at all
    assert ctx.step_info["recency_relaxed"] == "week" and ctx.empty_searches == 0


def test_the_word_hint_is_never_applied_again_after_an_empty_search():
    ctx = SimpleNamespace(request="les dernières nouvelles du climat", empty_searches=1)
    assert web.recency_of({"query": "dernières nouvelles climat"}, ctx) is None
    ctx.empty_searches = 0
    assert web.recency_of({"query": "dernières nouvelles climat"}, ctx) == "week"


@pytest.mark.parametrize("request_, query, expected", [
    ("Quel est le prix du gazole aujourd’hui ?", "prix du gazole", "day"),
    ("prix du gazole aujourd'hui", "prix du gazole", "day"),
    ("les derniers résultats de la ligue 1", "résultats ligue 1", "week"),
    ("score du dernier match du PSG", "score PSG", "week"),
    ("résultats du match d’hier soir", "résultats match", "day"),
    ("yesterday election results", "election results", "day"),
    ("qui a gagné hier", "qui a gagné", "day"),
    ("Aujourd'hui j'ai un exposé, cherche les causes de la Révolution française",
     "causes de la Révolution française", None),
    ("Actuellement je révise : qui était Napoléon ?", "Napoléon", None),
    ("un resto ouvert ce soir à Lyon", "restaurant ouvert Lyon", None),
    ("qui était le dernier roi de France", "dernier roi de France", None),
])  # fmt: skip
def test_the_recency_hint_reads_the_subject_of_the_search(request_, query, expected):
    ctx = SimpleNamespace(request=request_, empty_searches=0)
    assert web.recency_of({"query": query}, ctx) == expected


# ---------------------------------------------------------------- a year asked


def test_a_year_in_the_query_must_be_in_the_results():
    rows = [{"title": f"Aides rénovation énergétique {y}", "url": f"https://{d}/aides", "snippet": "aides", "date": f"{y}-01-10"}
            for y, d in ((2024, "a.fr"), (2025, "b.fr"), (2024, "c.fr"))]  # fmt: skip
    ok, why = R.quality("aides rénovation énergétique 2026", rows)
    assert not ok and "wrong_year" in why
    rows[0]["title"] = "Aides rénovation 2026 : ce qui change"
    rows[1]["snippet"] = "Le barème 2026"
    assert R.quality("aides rénovation énergétique 2026", rows) == (True, [])
    assert R.quality("aides rénovation énergétique", rows) == (True, [])  # no year asked: no rule


def test_web_search_flags_a_result_older_than_the_year_asked():
    res = [{"title": "Barème impôts", "url": "https://a.fr/bareme", "snippet": "barème", "date": "2024-03-01"},
           {"title": "Barème 2026", "url": "https://b.fr/bareme", "snippet": "barème 2026", "date": "2026-01-02"}]
    ctx = SimpleNamespace(search=web.StaticBackend(res), lang="fr", request="", found=[], images=[], empty_searches=0,
                          query_of={}, tz=None)  # fmt: skip
    out = web.web_search({"query": "barème impôts 2026"}, ctx)
    assert "(2024-03-01; older than 2026, the year asked)" in out and "(2026-01-02)\n" in out


# ---------------------------------------------------------------- language of each query


def test_an_english_alt_query_is_sent_in_english_and_brave_keeps_its_country():
    sent = []

    def h(req):
        sent.append(dict(req.url.params))
        return httpx.Response(200, json={"results": [], "unresponsive_engines": []})

    http = httpx.Client(transport=httpx.MockTransport(h))
    sx = S.FallbackSearch(S.SearxngBackend("http://searx.local", http), None)
    S.search_many(sx, ["erreur de segmentation", "segmentation fault core dumped"], 5, "fr")
    by_q = {p["q"]: p.get("language") for p in sent}
    assert by_q == {"erreur de segmentation": "fr-FR", "segmentation fault core dumped": "en"}
    p = S.BraveBackend.params("rust borrow checker error", 5, S.query_lang("rust borrow checker error", "fr"), None)
    assert "search_lang" not in p and p["country"] == "FR"
    assert S.BraveBackend.params("prix du gazole", 5, "fr", None)["search_lang"] == "fr"


# ---------------------------------------------------------------- ranking


def _sx(results):
    def h(req):
        return httpx.Response(200, json={"results": results, "unresponsive_engines": []})

    cfg = SimpleNamespace(searxng_urls=["https://sx.example"], search_default="none")
    return S.make_search(cfg, httpx.Client(transport=httpx.MockTransport(h)))


def test_an_official_home_page_ranked_first_survives():
    rows = [{"url": "https://www.caf.fr/", "title": "Caf.fr | Allocations familiales - site officiel",
             "content": "Site officiel de la Caisse d'allocations familiales", "engines": ["bing", "google"]}] + [
        {"url": f"https://blog{i}.example/caf-astuce-{i}", "title": f"CAF astuce {i}", "content": "caf site officiel",
         "engines": ["bing"]} for i in range(6)]  # fmt: skip
    res, _ = S.search_with_info(_sx(rows), "site officiel de la caf", 5, "fr")
    assert res[0]["url"] == "https://www.caf.fr/"


def test_an_off_subject_home_page_is_still_moved_after_the_pages():
    rows = [{"url": "https://a.example/page", "title": "Carte grise", "content": "carte grise", "engines": ["bing"]},
            {"url": "https://www.unrelated.example/", "title": "Accueil", "content": "", "engines": ["bing"]},
            {"url": "https://b.example/page", "title": "Carte grise", "content": "carte grise", "engines": ["bing"]}]
    assert [x["url"] for x in S._demote_homes("carte grise", rows)][-1] == "https://www.unrelated.example/"


def test_the_cap_per_site_runs_before_the_cut_at_n():
    rows = [{"url": f"https://www.service-public.fr/particuliers/vosdroits/F{i}", "title": f"Carte grise F{i}",
             "content": "carte grise démarche", "engines": ["bing"]} for i in range(4)] + [
        {"url": f"https://site{i}.example/carte-grise", "title": "Carte grise", "content": "carte grise démarche",
         "engines": ["bing"]} for i in range(5)]  # fmt: skip
    res, _ = S.search_with_info(_sx(rows), "carte grise démarche", 5, "fr")
    assert len(res) == 5 and sum("service-public" in r["url"] for r in res) == 2


@pytest.mark.parametrize("a, b", [
    ("https://fr.wikipedia.org/wiki/Impôt", "https://fr.m.wikipedia.org/wiki/Impôt"),
    ("https://twitter.com/x/status/1", "https://mobile.twitter.com/x/status/1"),
    ("https://20minutes.fr/societe/123-article", "https://20minutes.fr/amp/societe/123-article"),
    ("https://lefigaro.fr/a.php", "https://lefigaro.fr/a.php?amp=1"),
    ("https://ex.fr/news/a.html", "https://ex.fr/news/a.amp.html"),
    ("https://www.lemonde.fr/x/article/2026/a.html",
     "https://www-lemonde-fr.cdn.ampproject.org/c/s/www.lemonde.fr/x/article/2026/a.html"),
    ("https://boulanger.com/ref/1", "https://boulanger.com/ref/1?srsltid=AfmBOoq"),
    ("https://francetvinfo.fr/a.html", "https://francetvinfo.fr/a.html?at_medium=rss&at_campaign=x"),
    ("https://ex.com/p?a=1&b=2", "https://ex.com/p?b=2&a=1"),
    ("https://ex.com/p?outputType=amp", "https://ex.com/p"),
])  # fmt: skip
def test_mobile_amp_and_tracking_variants_are_one_page(a, b):
    assert R.canonical(a) == R.canonical(b)


def test_different_pages_stay_different():
    assert R.canonical("https://ex.com/p?a=1") != R.canonical("https://ex.com/p?a=2")
    assert R.canonical("https://ex.com/amplifier") != R.canonical("https://ex.com/")
    assert R.canonical("https://m.ex.com/") == R.canonical("https://ex.com/")
    assert R.domain("https://fr.m.wikipedia.org/wiki/A") == "fr.wikipedia.org"


def test_the_cap_counts_a_publisher_once_whatever_its_subdomain():
    rows = [{"url": u, "title": "loyer"} for u in (
        "https://www.lefigaro.fr/conso/loyer", "https://immobilier.lefigaro.fr/loyer", "https://madame.lefigaro.fr/loyer",
        "https://etudiant.lefigaro.fr/loyer", "https://www.lefigaro.fr/conso/loyer2", "https://www.pap.fr/loyer")]  # fmt: skip
    capped = [r["url"] for r in R.cap_domains(rows)]
    assert len(capped) == 3 and capped[-1] == "https://www.pap.fr/loyer"
    assert R.site("https://impots.gouv.fr/x") != R.site("https://www.service-public.fr/x")
    assert R.site("https://fr.wikipedia.org/wiki/A") != R.site("https://en.wikipedia.org/wiki/A")
    assert R.site("https://news.bbc.co.uk/x") == "bbc.co.uk"
    ok, why = R.quality("loyer", rows[:4])
    assert "few_domains" in why


def test_official_sources_move_up_a_few_ranks_and_forums_down():
    a = [{"url": "https://www.quora.com/q/passeport", "title": "passeport"},
         {"url": "https://www.pinterest.fr/pin/123", "title": "passeport"},
         {"url": "https://www.service-public.fr/particuliers/vosdroits/F14929", "title": "passeport"},
         {"url": "https://www.commentcamarche.net/passeport", "title": "passeport"},
         {"url": "https://passeport.ants.gouv.fr/", "title": "passeport"}]
    order = [r["url"] for r in R.rrf([("searxng", a)])]
    assert order[0].startswith("https://www.service-public.fr") and order[1].startswith("https://passeport.ants")
    # only a few ranks: an official page far down does not jump over the whole list
    far = [{"url": f"https://site{i}.example/x", "title": "x"} for i in range(8)] + [
        {"url": "https://www.insee.fr/x", "title": "x"}]
    assert [r["url"] for r in R.rrf([("searxng", far)], per_domain=None)].index("https://www.insee.fr/x") >= 5


def test_copies_of_a_page_keep_the_best_title_and_url():
    a = [{"url": "http://m.lemonde.fr/x/article/a.html?utm_source=tw", "title": "", "snippet": "s"}]
    b = [{"url": "https://www.lemonde.fr/x/article/a.html", "title": "Le vrai titre - Le Monde", "snippet": "plus long"}]
    row = R.rrf([("searxng", a), ("brave", b)])[0]
    assert row["url"] == "https://www.lemonde.fr/x/article/a.html" and row["title"] == "Le vrai titre - Le Monde"
    assert row["snippet"] == "plus long"
    assert R.dedupe(a + b)[0]["title"] == "Le vrai titre - Le Monde"


# ---------------------------------------------------------------- reading


def _page(sections: str) -> str:
    return (f"<html><head><title>Guide</title></head><body><article><h1>Guide des transports</h1><p>Introduction au "
            f"guide des transports franciliens, mis à jour chaque année.</p>{sections}</article></body></html>")


_FILLER = "".join(f"<h2>Section {i}</h2><p>" + ("Le contexte historique de la région est décrit ici en détail avec "
                  "beaucoup de phrases générales. " * 6) + "</p>" for i in range(40))  # fmt: skip
_TARGET = "<h2>Tarifs 2027</h2><p>Le tarif du passe Navigo mensuel passe à 90,80 euros au 1er janvier 2027.</p>"


def _read(handler, url="https://www.example.fr/guide", **kw):
    guard_resolve = guard.resolve
    guard.resolve = lambda host: ["93.184.216.34"]
    try:
        ctx = _ctx(handler, **kw)
        return web.read_page({"url": url}, ctx), ctx
    finally:
        guard.resolve = guard_resolve


def _html(body: str, status: int = 200, **headers):
    return lambda req: httpx.Response(status, headers={"content-type": "text/html; charset=utf-8", **headers},
                                      content=body.encode())  # fmt: skip


def test_a_query_that_matches_nothing_still_gets_most_of_the_budget():
    out, ctx = _read(_html(_page(_FILLER + _TARGET + _FILLER)), last_query="météo paris demain")
    body = out.split("\n\n", 1)[1]
    cap = ctx.config.max_result_chars - 400
    assert len(body) >= 0.8 * cap and "Introduction au guide" in body


def test_the_matching_passage_comes_with_its_context():
    out, ctx = _read(_html(_page(_FILLER + _TARGET + _FILLER)), last_query="tarif passe navigo 2027")
    assert "90,80" in out and "Introduction au guide" in out and len(out) > 4000


def test_a_pasted_url_is_read_with_the_users_question():
    url = "https://www.example.fr/guide"
    out, _ = _read(_html(_page(_FILLER + _TARGET + _FILLER)), url=url,
                   request=f"Quel est le tarif du passe Navigo en 2027 sur {url} ?")  # fmt: skip
    assert "90,80" in out and len(out) < 7000


def test_a_page_found_by_an_earlier_search_is_ranked_with_its_own_query():
    url = "https://www.example.fr/guide"
    out, _ = _read(_html(_page(_FILLER + _TARGET + _FILLER)), url=url, last_query="météo paris demain",
                   query_of={R.canonical(url): "tarif navigo 2027"})  # fmt: skip
    assert "90,80" in out


def test_a_table_row_is_kept_with_its_header():
    rows = "\n".join(f"| Ville {i} | {1000 + i} | {2000 + i} |" for i in range(2000))
    text = "# Population\n\nTableau des communes.\n\n| Commune | 1999 | 2020 |\n|---|---|---|\n" + rows
    out, cut = R.passages("population Ville 1234", text, 5600)
    i = out.find("| Ville 1234 |")
    assert cut and i > 0 and out.rfind("| Commune | 1999 | 2020 |", 0, i) >= 0


def test_a_single_newline_text_is_cut_in_windows():
    text = "\n".join([f"Ligne de remplissage numéro {i} sur les transports." for i in range(400)]
                     + ["Le tarif navigo mensuel est de 90,80 euros."]
                     + [f"Autre ligne de texte {i}." for i in range(400)])  # fmt: skip
    out, cut = R.passages("tarif navigo", text, 5600)
    assert cut and "90,80" in out and len(out) <= 5600 + 400


def test_a_consent_page_is_never_a_source():
    consent = ("<html><head><title>Avant d'accéder à Yahoo</title></head><body><h1>Yahoo fait partie de la famille de "
               "marques Yahoo.</h1><p>" + ("Lorsque vous utilisez nos sites, nous utilisons des cookies et des "
               "technologies similaires. Nos partenaires et nous traitons vos données. Cliquez sur Tout accepter ou "
               "sur Refuser, ou sur Gérer les paramètres de confidentialité et la vie privée. ") * 3 + "</p></body></html>")  # fmt: skip

    def h(req):
        if req.url.host == "fr.news.yahoo.com":
            return httpx.Response(302, headers={"location": "https://consent.yahoo.com/v2/collectConsent?sessionId=abc"})
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=consent.encode())

    with pytest.raises(web.PageError) as e:
        _read(h, url="https://fr.news.yahoo.com/a.html")
    assert e.value.code == "needs_browser"


def test_an_article_that_mentions_cookies_is_still_read():
    text = "<p>" + ("La CNIL a sanctionné un éditeur pour ses cookies publicitaires déposés sans consentement. "
                    "L'amende atteint 2 millions d'euros selon la délibération publiée jeudi. " * 8) + "</p>"  # fmt: skip
    out, _ = _read(_html(f"<html><head><title>CNIL</title></head><body><article>{text}</article></body></html>"))
    assert "2 millions" in out


def test_an_undated_page_gets_no_date_from_its_body():
    body = ("<html><head><title>Démarche</title></head><body><article><p>" + "Le décret du 12 mars 2019 fixe les "
            "règles de la démarche, toujours en vigueur pour les usagers et les entreprises. " * 6 + "</p><p>© 2014 "
            "Site</p></article></body></html>")  # fmt: skip
    out, _ = _read(_html(body))
    assert "Date:" not in out
    dated = body.replace("<head>", '<head><meta property="article:published_time" content="2026-11-20T08:00:00+01:00">')
    out, ctx = _read(_html(dated))
    assert "Date: 2026-11-20" in out and ctx.step_info["page"]["date"] == "2026-11-20"


@pytest.mark.parametrize("ctype", ["application/octet-stream", "application/x-pdf", "binary/octet-stream",
                                   "application/force-download"])  # fmt: skip
def test_a_pdf_served_under_a_generic_type_is_read(ctype):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from bench.read_eval.pages import _pdf

    data = _pdf(["Notice Insee : le taux de chômage est de 7,4 % au troisième trimestre."])
    out, _ = _read(lambda req: httpx.Response(200, headers={"content-type": ctype}, content=data),
                   url="https://www.insee.fr/notice.pdf")  # fmt: skip
    assert "Type: PDF" in out and "7,4 %" in out


def test_a_generic_binary_that_is_not_a_pdf_is_refused():
    with pytest.raises(guard.Blocked):
        _read(lambda req: httpx.Response(200, headers={"content-type": "application/octet-stream"},
                                         content=b"MZ\x90\x00" + b"\x00" * 2000), url="https://x.example/f.bin")  # fmt: skip


def test_a_meta_refresh_stub_is_followed_once():
    stub = '<html><head><title>Redirection</title><meta http-equiv="refresh" content="0; url=/new"></head><body><p>Redirection en cours...</p></body></html>'
    art = ("<html><head><title>Budget 2027</title></head><body><article><p>" + "Le projet de loi de finances pour "
           "2027 prévoit un déficit public de 4,6 % du PIB. " * 6 + "</p></article></body></html>")  # fmt: skip

    def h(req):
        body = stub if req.url.path == "/old" else art
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=body.encode())

    out, ctx = _read(h, url="https://www.example.gouv.fr/old")
    assert "URL: https://www.example.gouv.fr/new" in out and "4,6 %" in out and "Redirection en cours" not in out
    assert ctx.sources == ["https://www.example.gouv.fr/new"]


# ---------------------------------------------------------------- resilience


def test_degraded_mode_goes_back_to_the_default_engines_when_the_fallback_ones_fail():
    t = [0.0]
    asked = []

    def h(req):
        engines = dict(req.url.params).get("engines")
        asked.append(engines or "default")
        if engines:  # the fallback engines are blocked now
            return httpx.Response(200, json={"results": [], "unresponsive_engines": [["bing", "CAPTCHA"]]})
        if t[0] < 10:
            return httpx.Response(200, json={"results": [], "unresponsive_engines": [["google", "CAPTCHA"]]})
        return httpx.Response(200, json={"results": [{"title": "Piscine", "url": "https://p.example/x", "engines": ["google"]}],
                                         "unresponsive_engines": []})  # fmt: skip

    b = S.SearxngBackend("https://sx.example", httpx.Client(transport=httpx.MockTransport(h)), clock=lambda: t[0])
    with pytest.raises(S.SearchError):
        b.search("piscine", 5)
    assert S._DEGRADED
    t[0] = 20
    asked.clear()
    assert [r["title"] for r in b.search("piscine", 5)] == ["Piscine"]
    assert asked[-1] == "default" and not S._DEGRADED


def test_the_alternative_query_never_asks_an_instance_set_aside():
    from birds.harness.tools.search_budget import BREAKERS, key_of

    calls = []

    def h(req):
        calls.append(dict(req.url.params)["q"])
        return httpx.Response(200, json={"results": [], "unresponsive_engines": [["google", "CAPTCHA"]]})

    http = httpx.Client(transport=httpx.MockTransport(h))
    sx = S.SearxngBackend("https://sx.example", http)
    for _ in range(4):
        BREAKERS.record(key_of(sx), "search_unavailable")
    assert BREAKERS.is_open(key_of(sx))
    chain = S.FallbackSearch(sx, web.StaticBackend([{"title": "Lyon", "url": "https://l.example/a", "snippet": "x"}]))
    S.search_many(chain, ["Lyon Part-Dieu horaires", "horaires gare Lyon"], 5, "fr")
    assert calls == []


# ---------------------------------------------------------------- review of pass 2


def test_consent_words_are_whole_words_never_inside_fiable_or_variable():
    text = ("Les données sont fiables et variables selon les cas. " * 3)[:290]
    assert web._wall("<html></html>", text, "https://x.example/a") is None


def test_a_page_about_cookies_found_by_a_search_about_cookies_is_read():
    law = ("Cookies et traceurs : que dit la loi ? Les cookies et autres traceurs sont soumis au consentement. "
           "Les sites doivent permettre de refuser aussi facilement que d'accepter. Les partenaires publicitaires "
           "ne peuvent déposer de traceurs sans consentement. Le bouton tout accepter va avec un bouton tout "
           "refuser. ") * 5  # fmt: skip
    assert web._wall("<html></html>", law, "https://cnil.example/cookies") == "consent"  # dense: a wall by default
    assert web._wall("<html></html>", law, "https://cnil.example/cookies", "loi cookies consentement") is None


def test_a_wider_window_that_fails_keeps_the_empty_answer_not_an_outage():
    calls = []

    def h(req):
        calls.append(dict(req.url.params).get("time_range"))
        if len(calls) == 1:
            return httpx.Response(200, json={"results": [], "unresponsive_engines": []})
        return httpx.Response(503)

    ctx = _ctx(h, request="cherche les causes de la Révolution française")
    ctx.search = S.FallbackSearch(S.SearxngBackend("http://searx.local", ctx.http), None)
    out = web.web_search({"query": "causes de la Révolution française", "recency": "week"}, ctx)
    assert out.startswith(web.NO_RESULTS) and ctx.step_info.get("code") == "empty"
    assert "recency_relaxed" not in ctx.step_info
