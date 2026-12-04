"""Grounding and citations of an ordinary exchange (audit 02/12/2026, « les échanges doivent être parfaits »).

- a check of the harness never eats a correct answer: a fact given while a deck is open, a how-to that names a file;
- the [n] marks the user sees point to the page that holds the sentence, in the sources panel's numbering, whether
  the model cited a page, a search result's position, or wrote from the snippets;
- the reference list the model writes itself (« [1] réponse de l'outil find_places ») never reaches the user;
- a question about the present is searched before it is answered (the router's ``needs_web``).

Offline: scripted model, stubbed HTTP (tests/test_harness.py), no network."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace as N

import pytest

from birds.canvas import turn as canvas_turn
from birds.harness import guard, router
from birds.harness import plan as taskplan
from birds.harness.agent import file_turn, unmade_claims
from birds.web import citations as C
from birds.web.backends import claims_unmade_change
from tests.test_harness import call, dns, make  # noqa: F401  (dns: the autouse fixture that patches name lookups)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_exchange_grounding as B  # noqa: E402

DECK = {"doc": {"kind": "deck", "blocks": []}}


def _run():
    return N(canvas=None, steps=[])


# ------------------------------------------------------------------ 1. an open canvas never eats a factual answer


@pytest.mark.parametrize("answer, words, open_", B.CANVAS_CLAIM_NO)
def test_an_ordinary_question_asked_with_a_canvas_open_is_answered(answer, words, open_):
    assert not claims_unmade_change(answer, open_, _run(), words=words)


@pytest.mark.parametrize("answer, words, open_", B.CANVAS_CLAIM_YES)
def test_an_edit_claimed_but_not_made_is_still_caught(answer, words, open_):
    assert claims_unmade_change(answer, open_, _run(), words=words)


def test_a_planned_patch_is_an_edit_turn_whatever_the_words():
    assert claims_unmade_change("C'est fait !", DECK, _run(), words="il marche pas", edit_turn=True)
    assert not claims_unmade_change("C'est fait !", DECK, _run(), words="il marche pas")


def test_only_the_claiming_sentence_is_replaced():
    out = canvas_turn.without_claim(
        "J'ai ajouté une diapositive sur le budget. J'ai aussi corrigé le titre. Voulez-vous un graphique ?",
        "fr", "la présentation")  # fmt: skip
    assert out.startswith("Je n'ai pas modifié la présentation cette fois")
    assert "J'ai ajouté" not in out and "J'ai aussi corrigé" not in out and out.endswith("Voulez-vous un graphique ?")
    en = canvas_turn.without_claim("I've updated slide 2. Want a chart too?", "en", "the deck")
    assert en.startswith("I did not change the deck this time") and en.endswith("Want a chart too?")


# ------------------------------------------------------------------ 2. a how-to that names a file is kept


@pytest.mark.parametrize("answer, request_", B.FILE_CLAIM_NO)
def test_a_how_to_answer_that_names_a_file_is_never_rewritten(answer, request_):
    assert not file_turn(request_, False)
    assert unmade_claims(answer, [], "fr") == answer  # passive descriptions are not claims, even on a file turn


@pytest.mark.parametrize("answer, request_", B.FILE_CLAIM_YES)
def test_birds_own_claim_of_a_file_change_is_checked(answer, request_):
    assert file_turn(request_, False)
    assert unmade_claims(answer, [], "fr") != answer


def test_the_replacement_follows_the_turns_language_not_the_sentence():
    assert unmade_claims("I've updated style.css.", [], "en") == "I did not change style.css: no file changed in this turn."
    assert unmade_claims("I've updated style.css.", [], "fr").startswith("Je n'ai pas modifié style.css")
    assert unmade_claims("I've updated style.css.", ["out/style.css"], "en") == "I've updated style.css."


def test_the_agent_keeps_a_how_to_answer_about_a_config_file(tmp_path):
    said = "Le fichier package.json est mis à jour automatiquement par npm install quand vous ajoutez une dépendance."
    agent, _ = make(tmp_path, [said])
    assert agent.run("À quoi sert package.json ?").answer == said


# ------------------------------------------------------------------ 3-4. pages read, through the real tool path


def test_a_page_read_through_the_agent_is_a_source_text_and_carries_its_number(tmp_path):
    agent, _ = make(tmp_path, [call("web_search", query="key rate", max_results=3),
                               call("read_page", url="https://news.test/rates"),
                               "The key rate is 2.5 % since June."])  # fmt: skip
    run = agent.run("What is the key rate today?")
    tool_msgs = [m["content"] for m in run.messages if m.get("role") == "tool"]
    page = next(t for t in tool_msgs if "URL: https://news.test/rates" in t)
    assert page.startswith(guard.UNTRUSTED_NOTE["en"])  # wrapped as untrusted data, before « URL: »
    assert "Source to cite: [1]" in page.split("\n\n", 1)[0]  # the page's number, in the header
    sources = [{"n": 1, "url": "https://news.test/rates", "title": "Rates"}]
    texts = C.source_texts(run.messages, run.steps, sources)
    assert list(texts) == [1]
    out, srcs, stats = C.reconcile("The key rate is 2.5 % since June, the central bank said in its statement.",
                                   sources, texts, C.search_results(run.steps))  # fmt: skip
    assert out.endswith("statement [1].") and stats["added"] == 1 and srcs == sources


def test_the_untrusted_note_does_not_hide_a_page():
    page = "URL: https://www.nasa.gov/artemis-ii\nTitle: Artemis II\n\nArtemis II emmène quatre astronautes."
    wrapped = guard.wrap_untrusted(guard.defang(guard.redact(page)), "fr")
    sources = [{"n": 1, "url": "https://www.nasa.gov/artemis-ii"}]
    assert list(C.source_texts([{"role": "tool", "content": wrapped}], [], sources)) == [1]


def test_read_page_tells_the_model_the_number_of_each_page(tmp_path):
    from birds.harness.tools import read_page
    from tests.test_harness import ctx as make_ctx

    c = make_ctx(tmp_path)
    c.lang = "fr"
    c.sources.append("https://news.test/other")
    got = read_page({"url": "https://news.test/rates"}, c)
    head = got.split("\n\n", 1)[0]
    assert head.startswith("URL: https://news.test/rates\nTitle: Rates\n") and head.endswith("Source à citer : [2]")


PAGE_1 = ("URL: https://www.nasa.gov/artemis-ii\nTitle: Artemis II\n\nArtemis II est la première mission habitée du "
          "programme Artemis. Lancée le 1er avril 2026, elle a emmené quatre astronautes autour de la Lune pendant "
          "neuf jours à bord du vaisseau Orion, avant un amerrissage dans le Pacifique.")  # fmt: skip
PAGE_2 = ("URL: https://www.esa.int/orion\nTitle: Orion ESM\n\nLe module de service européen d'Orion fournit "
          "l'électricité, l'eau et la propulsion. Il pèse 13,5 tonnes et a été construit par Airbus à Brême.")
SOURCES = [{"n": 1, "url": "https://www.nasa.gov/artemis-ii", "title": "Artemis II"},
           {"n": 2, "url": "https://www.esa.int/orion", "title": "Orion ESM"}]  # fmt: skip
RESULTS = [{"title": "Artemis – Wikipédia", "url": "https://fr.wikipedia.org/wiki/Artemis", "snippet": "Programme."},
           {"title": "Artemis II", "url": "https://www.nasa.gov/artemis-ii", "snippet": "Mission habitée."},
           {"title": "Actu", "url": "https://actu.test/a", "snippet": "Une fusée."},
           {"title": "Orion ESM", "url": "https://www.esa.int/orion", "snippet": "Module de service."}]  # fmt: skip


def _texts():
    msgs = [{"role": "tool", "content": guard.wrap_untrusted(p, "fr")} for p in (PAGE_1, PAGE_2)]
    return C.source_texts(msgs, [], SOURCES)


def test_a_search_position_becomes_the_number_of_the_page_read_from_it():
    # results 2 and 4 were read (sources 1 and 2): « [2] » and « [4] » are search positions
    answer = ("Artemis II a emmené quatre astronautes autour de la Lune pendant neuf jours [2]. "
              "Le module de service pèse 13,5 tonnes et a été construit par Airbus [4].")  # fmt: skip
    out, _, stats = C.reconcile(answer, SOURCES, _texts(), RESULTS)
    assert "neuf jours [1]." in out and "par Airbus [2]." in out and "[4]" not in out
    assert stats["moved"] == 2 and stats["dropped"] == 0


def test_a_mark_on_the_wrong_page_is_moved_and_the_other_sentences_are_still_cited():
    answer = ("Le module de service pèse 13,5 tonnes [1]. Il a été construit par Airbus à Brême, en Allemagne [1].\n\n"
              "Artemis II a emmené quatre astronautes autour de la Lune pendant neuf jours à bord du vaisseau Orion.")
    out, _, stats = C.reconcile(answer, SOURCES, _texts(), [])
    assert "13,5 tonnes [2]." in out and "en Allemagne [2]." in out and "[1]." not in out.split("\n\n")[0]
    assert out.endswith("vaisseau Orion [1].") and stats["added"] == 1  # one mark elsewhere no longer stops it


def test_a_mark_no_page_holds_or_that_points_nowhere_is_removed():
    answer = "Le commandant a ensuite été nommé directeur de Caltech, une première historique [1]. Voir aussi [7]."
    out, _, stats = C.reconcile(answer, SOURCES, _texts(), [])
    assert "[1]" not in out and "[7]" not in out and stats["dropped"] == 2
    assert C.reconcile("Le tableau `notes[1]` et liste[2] restent.", SOURCES, _texts(), [])[0] == (
        "Le tableau `notes[1]` et liste[2] restent.")  # fmt: skip


def test_a_data_tools_source_has_no_text_and_keeps_its_mark():
    fx = [{"n": 1, "url": "https://www.ecb.europa.eu/", "title": "BCE"}]
    assert C.reconcile("100 € valent 108,20 $ [1].", fx, {}, [])[0] == "100 € valent 108,20 $ [1]."


# ------------------------------------------------------------------ 5. an answer written from the snippets


def test_an_answer_from_a_snippet_lists_that_result_as_a_source():
    results = [{"title": "Ballon d'or 2026 : le palmarès", "url": "https://sport.test/ballon-or",
                "snippet": "Le Ballon d'or 2026 a été remis à Lamine Yamal lundi soir au Théâtre du Châtelet."}]
    out, srcs, stats = C.reconcile("Lamine Yamal a remporté le Ballon d'or 2026 au Théâtre du Châtelet [1].", [], {},
                                   results)  # fmt: skip
    assert out.endswith("Châtelet [1].") and stats["snippets"] == 1
    assert srcs == [{"n": 1, "title": "Ballon d'or 2026 : le palmarès", "url": "https://sport.test/ballon-or",
                     "from": "search"}]  # fmt: skip
    unmarked, srcs2, _ = C.reconcile("Le Ballon d'or 2026 a été remis à Lamine Yamal au Théâtre du Châtelet.", [], {},
                                     results)  # fmt: skip
    assert unmarked.endswith("Châtelet [1].") and len(srcs2) == 1  # the panel is never empty for a web answer


# ------------------------------------------------------------------ 7. a reference list the model wrote itself


def test_the_recorded_tool_footer_never_reaches_the_user():
    rec = json.loads(Path("docs/measures/local-practical-2026-11-28.json").read_text(encoding="utf-8"))
    answer = rec["after12"][11]["answer"]
    assert answer.endswith("[1] réponse de l'outil find_places")
    osm = [{"n": 1, "url": "https://www.openstreetmap.org/", "title": "OpenStreetMap"}]
    out, removed = C.strip_footer(answer, osm)
    assert removed == 1 and "outil" not in out and "find_places" not in out
    assert out.endswith("à 4,1 km [1].")  # the real source keeps its mark inline


@pytest.mark.parametrize("answer", B.FOOTER_YES)
def test_reference_lines_are_removed(answer):
    out, removed = C.strip_footer(answer, B.footer_sources(answer))
    assert removed and "Source :" not in out and "Références" not in out and "https://" not in out


@pytest.mark.parametrize("answer", B.FOOTER_NO)
def test_an_answer_that_only_speaks_of_sources_keeps_its_words(answer):
    assert C.strip_footer(answer, B.footer_sources(answer)) == (answer, 0)


def test_the_answer_event_runs_the_footer_and_citation_checks():
    """backends: on the final content of a sourced answer, before it is sent."""
    from birds.web import backends

    src = Path(backends.__file__).read_text()
    i = src.index("content, _footer = citations.strip_footer(content, sources)")
    assert src.index("citations.reconcile(", i) < src.index('"content": content', i)


# ------------------------------------------------------------------ 6. a question about the present is searched


@pytest.mark.parametrize("q", B.NOW_YES)
def test_a_question_about_now_is_searched_when_the_router_is_off(q):
    assert taskplan.asks_now(q)


@pytest.mark.parametrize("q", B.NOW_NO)
def test_other_asks_are_not(q):
    assert not taskplan.asks_now(q)


def _nudges(run):
    return [m["content"] for m in run.messages if m.get("role") == "tool" and m["content"].startswith("Not done yet")]


def test_the_routers_needs_web_makes_the_model_search_before_answering(tmp_path, monkeypatch):
    decision = router.Decision([], "off", True, "model")
    monkeypatch.setattr(router, "plan_turn", lambda *a, **k: router.Plan(decision))
    agent, llm = make(tmp_path, ["Le PDG de Renault est Luca de Meo.", call("web_search", query="PDG Renault"),
                                 "D'après la recherche, le taux a bougé."])  # fmt: skip
    run = agent.run("Qui dirige Renault ?")
    assert len(_nudges(run)) == 1 and "web_search" in _nudges(run)[0]
    assert [s.tool for s in run.steps] == ["web_search"] and len(llm.prompts) == 3


def test_no_search_reminder_when_the_router_says_no_web(tmp_path, monkeypatch):
    decision = router.Decision([], "off", False, "model")
    monkeypatch.setattr(router, "plan_turn", lambda *a, **k: router.Plan(decision))
    agent, llm = make(tmp_path, ["Victor Hugo a écrit Les Misérables."])
    run = agent.run("Qui a écrit Les Misérables ?")
    assert not _nudges(run) and len(llm.prompts) == 1
