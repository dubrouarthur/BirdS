"""Relevance of an engine's answer (live askbird.io, 04/12/2026): « Star Academy audiences 2026 », recency month.
SearXNG 2 answered « Généalogie gratuite en ligne : les 4 meilleurs sites en 2026 » and three more pages sharing only
the year with the query; the quality check (any query word, the year included) judged it good, the chain stopped
there and Brave was never asked; Bird answered « Je n'ai pas trouvé… ». Recorded engine answers, no network."""

from __future__ import annotations

import json
import threading
from types import SimpleNamespace

import httpx
import pytest

from birds.harness.tools import search as S
from birds.harness.tools import search_rank as R
from birds.harness.tools import search_spend as P

Q = "Star Academy audiences 2026"

# SearXNG 2's answer of 04/12/2026, 16:35 (Bing and Yahoo only: time_range=month sets Mwmbl and Wikipedia aside)
JUNK = [
    {"title": "Généalogie gratuite en ligne : les 4 meilleurs sites en 2026", "url": "https://meilleursite.net/genealogie",
     "content": "Notre sélection 2026 des meilleurs sites gratuits en ligne.", "engines": ["bing"]},
    {"title": "Les meilleurs smartphones de 2026 : notre comparatif", "url": "https://www.comparatif-hightech.fr/x",
     "content": "Comparatif 2026.", "engines": ["yahoo"]},
    {"title": "Calendrier 2026 gratuit à imprimer", "url": "https://www.calendrier-pratique.fr/2026",
     "content": "Le calendrier 2026 en PDF.", "engines": ["bing"]},
    {"title": "Horoscope 2026 : ce que vous réservent les astres", "url": "https://www.astro-du-jour.fr/2026",
     "content": "Votre année 2026.", "engines": ["yahoo"]},
]  # fmt: skip
# the same instance without time_range (Mwmbl and Wikipedia back): on topic
WIDE = [
    {"title": "Star Academy : les audiences du prime de samedi", "url": "https://www.ozap.com/star-academy-audiences",
     "content": "Star Academy 2026 : 3,1 millions de téléspectateurs samedi.", "engines": ["mwmbl"]},
    {"title": "Star Academy 2026 — Wikipédia", "url": "https://fr.wikipedia.org/wiki/Star_Academy_(2026)",
     "content": "Star Academy, saison 2026.", "engines": ["wikipedia"]},
    {"title": "Audiences TV : Star Academy en tête", "url": "https://www.programme-tv.net/news/star-academy",
     "content": "Les audiences 2026 de la Star Academy.", "engines": ["bing"]},
]  # fmt: skip
BRAVE = {"web": {"results": [
    {"title": "Audiences : la Star Academy leader", "url": "https://www.ozap.com/audiences-star-academy-2026",
     "description": "Star Academy : 3,5 millions de téléspectateurs, 21,5 % de part d'audience."},
    {"title": "Star Academy 2026 : bilan des audiences", "url": "https://www.ecran-total.fr/star-academy-2026",
     "description": "Les audiences de la saison 2026 de la Star Academy."},
    {"title": "Star Academy : audiences en hausse", "url": "https://www.programme-tv.net/news/star-academy-2026",
     "description": "La Star Academy progresse."},
]}}  # fmt: skip


def _json(body, status: int = 200) -> httpx.Response:
    return httpx.Response(status, content=json.dumps(body).encode(), headers={"content-type": "application/json"})


class Engines:
    """``sx``: « junk » (always), « junk_recency » (junk with time_range, on topic without), « good »."""

    def __init__(self, sx: str = "junk"):
        self.sx, self.calls, self.lock = sx, [], threading.Lock()

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host = req.url.host
        dated = bool(req.url.params.get("time_range"))
        who = "brave" if "brave.com" in host else "wikipedia" if "wikipedia.org" in host else "searxng"
        with self.lock:
            self.calls.append(who + ("+time_range" if dated else ""))
        if who == "brave":
            return _json(BRAVE)
        if who == "wikipedia":
            return _json({"query": {"search": []}})
        junk = self.sx == "junk" or (self.sx == "junk_recency" and dated)
        return _json({"results": JUNK if junk else WIDE, "unresponsive_engines": []})


def _search(engines: Engines):
    cfg = SimpleNamespace(searxng_url="https://sx.test", searxng_urls=(), brave_api_key="k", tavily_api_key=None,
                          search_relay_url=None, search_relay_token=None, search_default="wikipedia",
                          search_contact=None, kiwix_url=None, kiwix_book=None, searxng_key=None)  # fmt: skip
    return S.make_search(cfg, httpx.Client(transport=httpx.MockTransport(engines)))


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("BIRD_SEARCH_PRIMARY", "searxng")  # the production order: SearXNG first, Brave secondary
    monkeypatch.delenv("BIRD_BRAVE_MONTHLY_CAP", raising=False)
    monkeypatch.setenv("BIRD_SEARXNG_FALLBACK", "")
    S.reset_state()
    for s in P.SPEND.values():
        s.store = None
    yield
    S.reset_state()


def _rows(raw):
    return [{"title": x["title"], "url": x["url"], "snippet": x["content"]} for x in raw]


# ---------------------------------------------------------------- the check itself (search_rank.quality)


def test_pages_that_share_only_the_year_are_off_topic():
    ok, why = R.quality(Q, _rows(JUNK))
    assert not ok and why == ["off_topic_year_only"]
    assert R.coverage(Q, _rows(JUNK)) == 0.0 and R.coverage(Q, _rows(JUNK), loose=True) == 1.0
    assert R.content_terms(Q) == ["star", "acade", "audie"]  # no year, no number, no generic word


def test_an_answer_about_the_query_stays_good():
    assert R.quality(Q, _rows(WIDE)) == (True, [])
    gazole = [{"title": "Prix du gazole", "url": f"https://site{i}.fr/gazole", "snippet": "Le gazole."} for i in range(3)]
    assert R.quality("autre question sur le gazole", gazole) == (True, [])  # one content word is enough up to three
    best = [{"title": "Meilleurs sites gratuits 2026", "url": f"https://s{i}.fr/", "snippet": ""} for i in range(3)]
    assert R.quality("meilleurs sites gratuits 2026", best)[0]  # a query made only of generic words keeps them


def test_the_topic_is_judged_on_the_results_the_model_reads():
    head, tail = _rows(WIDE), _rows(JUNK) * 3
    assert R.quality(Q, head + tail, top=3) == (True, [])
    assert not R.quality(Q, tail + head, top=3)[0]


# ---------------------------------------------------------------- the chain (SearXNG first, Brave the paid fallback)


def test_year_only_junk_from_searxng_goes_on_to_brave_and_never_reaches_the_answer():
    e = Engines("junk")
    got, info = _search(e).search_with_info(Q, 5, lang="fr")
    assert "brave" in e.calls  # escalated: SearXNG stays first, Brave the last resort
    assert e.calls.index("brave") > max(i for i, c in enumerate(e.calls) if c.startswith("searxng"))
    assert got and all("star" in R.fold(r["title"] + r["snippet"]) for r in got)
    assert not any("meilleursite" in r["url"] for r in got)
    codes = [t["code"] for t in info["tried"]]
    assert codes[0] == "low_quality" and codes[-1] == "ok"
    assert info["tried"][0]["why"] == ["off_topic_year_only"]


def test_a_weak_answer_for_a_window_asks_searxng_again_without_time_range_before_brave():
    e = Engines("junk_recency")
    got, info = _search(e).search_with_info(Q, 5, lang="fr", recency="month")
    assert e.calls[0] == "searxng+time_range" and "searxng" in e.calls
    assert "brave" not in e.calls  # the free tier answered once the date filter was off: no paid request
    assert info["recency_relaxed"] == "month"
    assert any(t.get("recency_dropped") for t in info["tried"])
    assert got and not any("meilleursite" in r["url"] for r in got)


def test_a_weak_answer_for_a_day_goes_to_brave_and_its_date_filter():
    for recency in ("day", "week"):
        S.reset_state()
        e = Engines("junk_recency")
        got, info = _search(e).search_with_info(Q, 5, lang="fr", recency=recency)
        assert e.calls[0] == "searxng+time_range" and "searxng" not in e.calls  # never last year's pages
        assert "brave" in e.calls and not info.get("recency_relaxed")
        assert got and not any("meilleursite" in r["url"] for r in got)


def test_names_and_long_queries_keep_their_good_results():
    def rows(*titles):
        return [{"title": t, "url": f"https://site{i}.example/a", "snippet": ""} for i, t in enumerate(titles)]

    top14 = rows("Top 14 : Toulouse bat Toulon 30-20", "Top 14 : résultats de la 12e journée", "Top 14 programme TV")
    assert R.quality("Top 14 classement", top14) == (True, [])
    assert R.content_terms("Top 14 classement") == ["top 14", "class"]
    assert not R.on_topic("Top 14 classement", {"title": "Les 14 meilleurs sites gratuits", "snippet": "", "url": ""})
    assert R.quality("Fox News", rows("Fox News - Breaking News", "Fox News Channel", "Fox News ratings"))[0]
    wahl = rows("Bundestagswahl: So hat München gewählt", "Wahlergebnisse Bundestagswahl", "Wahl in Bayern: CSU vorn")
    assert R.quality("Bundestagswahl Ergebnisse Wahlkreis München", wahl) == (True, [])
    long_q = "étude impact réseaux sociaux santé mentale adolescents"  # seven content words: two, or one in the title
    assert R.on_topic(long_q, {"title": "Instagram et les adolescents", "snippet": "", "url": ""})
    assert not R.on_topic(long_q, {"title": "Horoscope", "snippet": "Une étude sur les astres", "url": ""})
    ok, why = R.quality("Bundestagswahl Ergebnisse Wahlkreis München", rows("Horoscope", "Recette", "Météo"))
    assert not ok and "off_topic" in why and "off_topic_year_only" not in why  # no year nor generic word to share


def test_the_relaxed_ask_says_so_in_the_tool_result_and_the_trail():
    from pathlib import Path

    from birds.harness.config import Config, Context
    from birds.harness.tools import web
    from birds.web.backends import search_trail

    e = Engines("junk_recency")
    ctx = Context(config=Config(workspace=Path("/tmp")), http=httpx.Client(), search=_search(e), lang="fr")
    out = web.web_search({"query": Q, "recency": "month"}, ctx)
    assert "older results" in out and "ozap.com" in out
    trail = search_trail(ctx.step_info.get("tried") or [], "fr")
    assert "sans filtre de date" in trail


def test_an_answer_no_tier_found_good_is_not_cached():
    e = Engines("junk")
    s = _search(e)
    BRAVE_SAVED = dict(BRAVE)
    try:
        BRAVE["web"] = {"results": []}  # Brave finds nothing: the junk is all there is
        s.search_with_info(Q, 5, lang="fr")
        first = len(e.calls)
        s.search_with_info(Q, 5, lang="fr")
        assert len(e.calls) > first  # asked again: a junk answer is never served from the cache
    finally:
        BRAVE.update(BRAVE_SAVED)
