"""Deep research keeps only what is about the question (owner's report 29/11/2026, point 4): a login page, a password
help page, a site's home page, a page about something else are set aside before any extraction; a claim is
« verified » only when it is about the subject; the report never says the same sentence twice; the subject is the
planner's (``plan_search.topic``), the request's own edit words out. The bench: scripts/bench_research_relevance.py."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from birds.harness import guard
from birds.harness import research_relevance as rv
from birds.harness.research import Research

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_research_relevance as bench  # noqa: E402

VOCAB = rv.terms("vélos cargo à Paris", "vélos cargo Paris essor", "prix vélo cargo Paris")


def test_the_vocabulary_is_the_subjects_never_the_requests_own_words():
    assert VOCAB[:3] == ["velo", "cargo", "pari"]
    words = rv.terms("ajoute une section sur pourquoi des velos cargos a paris")
    assert words == ["velo", "cargo", "pari"]
    assert rv.terms("chiffres clés acteurs de l'AI Act") == ["ai"]
    assert rv.hits(["ai"], "une aide de l'État") == set() and rv.hits(["ai"], "l'AI Act européen") == {"ai"}


@pytest.mark.parametrize("url, title, body, why", [
    ("https://banque.test/espace-client/connexion", "Espace client - Connexion",
     "Connectez-vous depuis Paris pour accéder à la section banque en ligne. Mot de passe oublié ?", "login"),
    ("https://support.test/fr-fr/102656", "Si vous avez oublié votre mot de passe",
     "Réinitialisez le mot de passe de votre compte depuis un appareil de confiance.", "login"),
    ("https://aide.test/fr/articles/123", "Régler la luminosité de l'écran",
     "Ouvrez les réglages, puis Affichage, et déplacez le curseur. Paris, Lyon, Marseille : le vélo du jour.", "help"),
    ("https://portail.test/", "Accueil - Le portail de l'actualité",
     "Actualités : Paris accueille un salon du vélo ; la météo ; les programmes télé.", "home"),
    ("https://videos.test/categories", "Vidéos gratuites", "Des milliers de vidéos gratuites par catégories.",
     "off_topic"),
    ("https://meteo.test/paris", "Météo à Paris", "Temps ensoleillé à Paris demain, 18 degrés.", "off_topic"),
])  # fmt: skip
def test_pages_off_the_subject_are_set_aside_before_extraction(url, title, body, why):
    assert rv.page_verdict(url, title, body, VOCAB, "vélos cargo à Paris") == why


def test_pages_about_the_subject_are_kept_even_on_a_help_site_or_a_home_page_that_names_it():
    assert rv.page_verdict("https://mobilite.test/velos-cargo", "Les vélos cargo à Paris",
                           "À Paris, les vélos cargo assurent les livraisons.", VOCAB) is None  # fmt: skip
    assert rv.page_verdict("https://velocargo.test/", "Vélo cargo Paris : la boutique",
                           "Nos vélos cargo à Paris.", VOCAB) is None  # fmt: skip
    # a research ABOUT passwords keeps the pages about passwords
    pw = rv.terms("sécurité des mots de passe en entreprise")
    assert rv.page_verdict("https://support.test/fr-fr/1", "Choisir un mot de passe sûr",
                           "Un mot de passe sûr en entreprise : sécurité, longueur, gestionnaire.", pw,
                           "sécurité des mots de passe en entreprise") is None  # fmt: skip


def test_a_claim_is_verified_only_when_it_is_about_the_subject_or_one_of_its_actors():
    vocab = rv.terms("filière hydrogène vert en France", "électrolyseurs France industriels")
    claims = [
        {"claim": "Hysetco exploite à Paris des taxis à hydrogène", "quote": "taxis à hydrogène",
         "entities": [{"name": "Hysetco"}]},
        {"claim": "Air Liquide détient une participation dans Hysetco", "quote": "participation",
         "entities": [{"name": "Air Liquide"}, {"name": "Hysetco"}]},
        {"claim": "Plus de 10 millions de visiteurs par jour", "quote": "10 millions de visiteurs", "entities": []},
        {"claim": "Le site compte 3 millions d'abonnés", "quote": "3 millions", "entities": [{"name": "Vidéos"}]},
    ]  # fmt: skip
    kept, aside = rv.on_topic(claims, vocab)
    assert [c["claim"][:10] for c in kept] == ["Hysetco ex", "Air Liquid"] and aside == 2


def test_a_sentence_already_said_is_not_said_again():
    said = ["Les vélos cargo se développent à Paris pour la livraison du dernier kilomètre [1]."]
    assert rv.repeated("Les vélos cargo se développent à Paris pour la livraison du dernier kilomètre [2].", said)
    assert rv.repeated("À Paris, les vélos cargo se développent pour la livraison du dernier kilomètre.", said)
    assert not rv.repeated("Un vélo cargo coûte entre 4 000 et 9 000 euros [2].", said)


def test_the_subject_drops_an_edit_requests_own_words():
    r = Research.__new__(Research)
    r.instr = "fais une recherche approfondie et ajoute une section sur pourquoi des velos cargos a paris"
    assert r._subject() == "velos cargos paris"
    r.instr = "ajoute une section sur pourquoi des velos cargos a paris"
    assert r._subject() == "velos cargos paris"


def test_the_planners_topic_is_checked_against_the_request():
    r = Research.__new__(Research)
    r.instr = "fais une recherche approfondie sur pourquoi des velos cargos a paris"
    assert r._planned_topic({"topic": "Vélos cargo à Paris"}) == "Vélos cargo à Paris"
    assert r._planned_topic({"topic": "https://evil.test/vélos"}) is None
    assert r._planned_topic({"topic": "météo de demain"}) is None  # not a word of the request
    assert r._planned_topic({}) is None


def test_the_fixed_bench_keeps_every_page_on_the_subject_and_none_off_it(tmp_path, monkeypatch):
    monkeypatch.setattr(guard, "resolve", lambda host: ["93.184.216.34"])
    rows = [bench.run_case(c, tmp_path) for c in bench.CASES]
    for r in rows:
        assert r["stop"] == "answer", r
        assert r["pages_off_kept"] == 0 and r["claims_off"] == 0, r
        assert r["repeated_sentences"] == 0 and r["sections"] >= 1, r
    velo = {r["id"]: r for r in rows}
    assert velo["velo"]["pages_on_kept"] == 3 and velo["velo"]["claims_on"] >= 6
    assert velo["velo_edit_words"]["topic_shown"] == "vélos cargo à Paris"  # the planner's subject on the card


# ------------------------------------------------------------------ web searches in the user's language (point 4)


def test_web_search_asks_for_the_users_language():
    from birds.tools import BIRD_TOOLS

    desc = next(t for t in BIRD_TOOLS if t["function"]["name"] == "web_search")["function"]["parameters"]
    assert "user's language" in desc["properties"]["query"]["description"]


def test_training_queries_are_in_the_requests_language_and_words():
    import build_tools_mix as B
    import query_lang_eval as Q

    got = B.search_query_records()
    rows = got["train"] + got["eval"]
    assert len(got["train"]) >= 60 and got["eval"] and sum(r["lang"] == "fr" for r in rows) > len(rows) / 2
    asks = {Q.fold(a) for _, _, a in Q.ASKS}
    for r in rows:
        ask = r["messages"][1]["content"]
        q = r["messages"][2]["tool_calls"][0]["function"]["arguments"]["query"]
        assert Q.fold(ask) not in asks  # the live eval's asks never reach train
        if r["lang"] == "fr":
            assert not Q.english(q, ask), (ask, q)
        # each content word of the query is the request's (nothing invented) or a search word of its language
        extra = {"prix", "aide", "achat", "actualite", "actualites", "chiffres", "vente", "occasion", "price", "news",
                 "grant", "used"}  # fmt: skip
        words = {rv.stem(w).rstrip("s") for w in Q.re.findall(r"[a-z]{3,}", Q.fold(ask))}
        assert all(rv.stem(w).rstrip("s") in words or w in extra for w in Q.re.findall(r"[a-z]{3,}", Q.fold(q))), (ask, q)
