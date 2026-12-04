"""The answer around a web search (live askbird.io, 04/12/2026, « Star Academy et ses audiences cette année »): a
reference list the model numbered itself (« 1. 1 Puremédias … [2] »), a sentence of figures left with no mark, an
OpenAlex card on a TV-audience question, a chip asking the user for figures Bird can search, a sentence broken by a
tool note's head (« sur « maradonna » à : aucune fiche… »)."""

from __future__ import annotations

from birds.harness import nextsteps
from birds.harness import opendata_route as OR
from birds.harness.router import Call
from birds.web import citations
from birds.web.tidy import tidy

SOURCES = [{"n": 1, "title": "Puremédias", "url": "https://www.ozap.com/a"},
           {"n": 2, "title": "Écran total", "url": "https://www.ecran-total.fr/b"},
           {"n": 3, "title": "Télé-Loisirs", "url": "https://www.programme-tv.net/c"}]  # fmt: skip


# ---------------------------------------------------------------- the Sources list numbered by the model


def test_a_numbered_reference_list_under_a_sources_heading_goes():
    for body in ("Les audiences sont bonnes [1].\n\n**Sources :**\n1. [1] Puremédias (ozap) – audiences du prime\n"
                 "2. [2] Écran total – bilan\n3. [3] Télé-Loisirs",
                 "Les audiences sont bonnes [1].\n\nSources :\n1. Puremédias (ozap) – audiences du prime [1]\n"
                 "2. Écran total [2]\n3. Télé-Loisirs [3]"):  # fmt: skip
        text, removed = citations.strip_footer(body, SOURCES)
        assert removed == 4 and "Puremédias" not in text and "1." not in text
        assert text == "Les audiences sont bonnes [1] [2] [3]."  # the listed sources stay cited, in order


def test_a_numbered_list_of_the_answer_is_kept():
    body = "Les temps forts :\n1. Le lancement à 5,1 millions [1]\n2. La demi-finale à 4,2 millions [2]"
    assert citations.strip_footer(body, SOURCES) == (body, 0)


# ---------------------------------------------------------------- figures with no mark


def test_a_sentence_of_figures_is_credited_to_the_snippet_that_holds_them():
    content = ("La saison a bien démarré selon la presse spécialisée [1].\n\nSaison 14 : lancement le 10 octobre 2026 "
               "avec 3,5 millions de téléspectateurs et 21,5 % de part d'audience.")  # fmt: skip
    texts = {1: "La Star Academy a bien démarré cette saison selon la presse spécialisée, très suivie."}
    results = [{"title": "Star Academy : les audiences", "url": "https://www.ozap.com/a",
                "snippet": "La Star Academy a bien démarré."},
               {"title": "Star Academy saison 14", "url": "https://www.telestar.fr/star-academy-14",
                "snippet": "Saison 14 : lancement le 10 octobre 2026 avec 3,5 millions de téléspectateurs et 21,5 % "
                           "de part d'audience pour TF1."}]  # fmt: skip
    out, sources, stats = citations.reconcile(content, SOURCES[:1], texts, results)
    assert stats["added"] == 1 and stats["unsourced_figures"] == 0
    last = out.split("\n")[-1]
    n = next(s["n"] for s in sources if "telestar" in s["url"])
    assert last.endswith(f"[{n}].")


def test_figures_no_source_holds_get_no_mark_and_are_counted():
    content = ("La saison a bien démarré selon la presse spécialisée [1].\n\nSaison 14 : lancement le 10 octobre 2026 "
               "avec 3,5 millions de téléspectateurs et 21,5 % de part d'audience.")  # fmt: skip
    texts = {1: "La Star Academy a bien démarré cette saison selon la presse spécialisée, très suivie."}
    out, _sources, stats = citations.reconcile(content, SOURCES[:1], texts, [])
    assert stats["unsourced_figures"] == 1 and out.split("\n")[-1].endswith("part d'audience.")


# ---------------------------------------------------------------- the papers card on a web search


def test_relance_la_recherche_is_no_request_for_papers():
    for text in ("Relance la recherche … Star Academy et ses audiences cette année",
                 "fais une recherche sur la Star Academy", "quelles sont les audiences publiées par Médiamétrie ?"):
        assert OR.veto_reason(Call("find_papers", {"query": "Star Academy audiences"}), text)
    for text in ("articles scientifiques sur les batteries sodium-ion", "des études sur le jeûne intermittent",
                 "quelles recherches récentes sur la pompe à chaleur ?", "find papers on CRISPR"):
        assert not OR.veto_reason(Call("find_papers", {"query": "x"}), text)


# ---------------------------------------------------------------- chips that ask the user for public data


def test_a_chip_asking_the_user_for_public_figures_is_dropped():
    obj = {"suggestions": [
        {"label": "Fournir les chiffres 2023", "prompt": "Fournissez les chiffres d'audience de 2023 pour comparer.",
         "needs": "web_search"},
        {"label": "Si vous avez les données", "prompt": "Si vous avez les données de 2023, je compare.",
         "needs": "web_search"},
        {"label": "Comparer avec 2023", "prompt": "Cherche les audiences de la Star Academy en 2023 et compare.",
         "needs": "web_search"},
        {"label": "Chiffres de 2023", "prompt": "Donne-moi les chiffres d'audience de 2023.", "needs": "web_search"},
    ]}  # fmt: skip
    kept, dropped = nextsteps.validate(obj, lang="fr")
    prompts = [k["prompt"] for k in kept]
    assert "Cherche les audiences de la Star Academy en 2023 et compare." in prompts
    assert "Donne-moi les chiffres d'audience de 2023." in prompts  # the user's own request to Bird
    assert not any("Fournissez" in p or "Si vous avez" in p for p in prompts)


# ---------------------------------------------------------------- a sentence broken by a tool note


def test_a_dangling_preposition_before_a_colon_is_mended():
    got = tidy("Je n'ai rien trouvé de fiable sur « maradonna » à : aucune fiche ne porte exactement ce nom.")
    assert got.text == "Je n'ai rien trouvé de fiable sur « maradonna » : aucune fiche ne porte exactement ce nom."
    assert got.repairs == ["dangling_preposition"]
    for ok in ("Le mot « chat » : un animal.", "Rendez-vous à : la gare.", '```\nx = "a" to: b\n```'):
        assert tidy(ok).text == ok


# ---------------------------------------------------------------- review 04/12/2026: what must stay


def test_an_answer_listed_under_a_sources_heading_is_kept():
    src = [{"n": i, "title": f"Page {i}", "url": f"https://site{i}.fr/a"} for i in range(1, 4)]
    energy = ("Le mix électrique français repose sur plusieurs filières.\n\n## Sources\n1. Le nucléaire a produit 65 % "
              "de l'électricité en 2025 [1]\n2. L'hydraulique 12 % [2]\n3. L'éolien 9 % [3]")  # fmt: skip
    assert citations.strip_footer(energy, src) == (energy, 0)
    vit = [{"n": 1, "title": "Vitamine D : où la trouver ? - Ameli", "url": "https://www.ameli.fr/a"},
           {"n": 2, "title": "Les aliments riches en vitamine D", "url": "https://www.anses.fr/b"}]
    body = ("La vitamine D vient surtout du soleil [1].\n\n**Sources :**\n1. Les poissons gras comme le saumon [1]\n"
            "2. Le jaune d'œuf [2]")  # fmt: skip
    assert citations.strip_footer(body, vit) == (body, 0)


def test_the_research_on_a_subject_may_open_the_papers_card():
    for text in ("Quoi de neuf dans la recherche sur Alzheimer ?", "État de la recherche sur la fusion nucléaire",
                 "Les derniers articles de Yann LeCun", "Qu'est-ce qui a été publié sur le covid long ?",
                 "What does the research say about intermittent fasting?", "les articles publiés par Hinton en 2024"):
        assert not OR.veto_reason(Call("find_papers", {"query": "x"}), text), text
    for text in ("refais la recherche sur le gazole", "lance une nouvelle recherche sur les audiences",
                 "explique la photosynthèse", "c'est quoi une hypothèse", "prix d'une prothèse dentaire"):
        assert OR.veto_reason(Call("find_papers", {"query": "x"}), text), text


def test_chips_that_are_tasks_for_bird_are_kept():
    for text in ("Partager les résultats en PDF", "Saisir les données dans un tableur",
                 "Ajoutez les chiffres de 2023 au graphique", "Share the results as PDF"):
        assert not nextsteps._CANT_DO.search(text), text
    for text in ("Partagez vos données de 2023", "Share your figures for 2023", "Provide the figures for 2023"):
        assert nextsteps._CANT_DO.search(text), text
