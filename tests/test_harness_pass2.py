"""Harness pass of 02/12/2026: the harness's own checks never replace a good answer with a worse one.

Every case below was seen live (docs/measures/harness-pass-2026-12-02.md): a conditional offer sent back as an unkept
promise, a capability question sent back to draw a chart, a refused translation translated itself, a needless web
search, a malformed make_slides call, the slide count ignored, a loan follow-up computed by the model, read_file on
invented paths, mail drafts claimed and never made, a sort read backwards, the router paid on « bonjour »."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

from birds.harness import Agent, Config, FakeClient, calc, chartedit, followup, refusal, turnchecks
from birds.harness import router as R
from birds.harness.agent import _PROMISE, DO_IT_NUDGE, MAKE_RETRY, NO_CHART_NUDGE, chart_ask
from birds.harness.coerce import parse_json_like
from birds.harness.tools import StaticBackend

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from test_chart import Tok, call  # noqa: E402


def make(tmp_path, outputs, **cfg):
    search = StaticBackend([{"title": "Crêpes", "url": "https://news.test/c", "snippet": "farine, oeufs"}])
    llm = FakeClient(outputs)
    return Agent(llm, Tok(), Config(workspace=tmp_path, **cfg), search=search, http=httpx.Client()), llm


def tools_said(llm, i):
    return [m for m in json.loads(llm.prompts[i])["messages"] if m.get("role") == "tool"]


# ---------------------------------------------------------------- 1. a conditional offer is not a promise


@pytest.mark.parametrize("draft", [
    "Je suis là. Dites-moi ce qu'il faut faire et je m'en occupe.",
    "Tell me what you need and I'll take care of it.",
    "Envoyez-moi le fichier et je vais le lire.",
])  # fmt: skip
def test_an_offer_that_waits_on_the_user_is_not_a_promise(draft):
    assert not turnchecks.promise(draft, "j'ai besoin d'aide", _PROMISE)


def test_a_promise_about_work_in_reach_still_counts():
    assert turnchecks.promise("Je reviens sur l'image pour récupérer les totaux.", "Il manque les totaux", _PROMISE)
    assert turnchecks.promise("Je m'en occupe.", "Fais le total de ces dépenses : 12, 40, 18", _PROMISE)
    assert not turnchecks.promise("Je m'en occupe.", "aide-moi", _PROMISE)


@pytest.mark.parametrize("ask", ["j'ai besoin d'aide", "aide-moi", "help"])
def test_a_plea_for_help_keeps_the_warm_answer(tmp_path, ask):
    warm = "Je suis là. Dites-moi ce qu'il faut faire et je m'en occupe."
    agent, llm = make(tmp_path, [warm, "Je ne fais que ce dont vous me demandez."])
    run = agent.run(ask, lang="fr")
    assert run.answer == warm and len(llm.prompts) == 1
    assert not any(DO_IT_NUDGE in str(m.get("content")) for m in run.messages)


# ---------------------------------------------------------------- 2. « Can you make charts? »


@pytest.mark.parametrize("q", ["Can you make charts?", "Tu sais faire des graphiques ?", "tu peux faire des courbes ?"])
def test_a_capability_question_is_not_a_chart_ask(q):
    assert turnchecks.capability_question(q) and not chart_ask(q)


@pytest.mark.parametrize("q", ["tu peux le mettre en courbe ?", "tu peux mettre ces chiffres en graphique ?",
                               "can you graph this for me?", "peux-tu faire un graphique : T1 12, T2 15 ?"])  # fmt: skip
def test_a_polite_request_about_data_is_still_a_chart_ask(q):
    assert not turnchecks.capability_question(q)


def test_yes_i_can_is_kept(tmp_path):
    yes = "Oui, je fais des graphiques à partir de vos données : envoyez-moi les valeurs."
    agent, llm = make(tmp_path, [yes, "Je n'ai pas de chiffres sous la main."])
    run = agent.run("Tu sais faire des graphiques ?", lang="fr")
    assert run.answer == yes and len(llm.prompts) == 1


def test_a_chart_asked_with_no_figures_is_not_sent_back(tmp_path):
    ask = "Envoyez-moi les valeurs à tracer et je fais le graphique."
    agent, llm = make(tmp_path, [ask, "Je n'ai pas de chiffres."])
    run = agent.run("fais-moi un graphique", lang="fr")
    assert run.answer == ask and not any(NO_CHART_NUDGE in str(m.get("content")) for m in run.messages)


def test_chart_data_reads_the_request_the_results_and_the_previous_chart():
    assert turnchecks.chart_data("T1 120, T2 135", [])
    assert turnchecks.chart_data("graphique", ["2023 1,68 ; 2024 1,62"])
    assert not turnchecks.chart_data("graphique", ["Error: 1 2 3"])
    assert turnchecks.chart_data("en courbe", [], "[Mémo — graphique affiché : « CA » (bar)]")
    assert not turnchecks.chart_data("fais un graphique", [])


# ---------------------------------------------------------------- 3. a refused translation


@pytest.mark.parametrize("text", [
    "Désolé, je ne peux pas traduire ce texte : je n'ai pas d'outil de traduction.",
    "The tool is unavailable: I cannot complete this request.",
])  # fmt: skip
def test_tool_free_refusals_are_recognised(text):
    assert refusal.refuses(text)


def test_i_cant_do_that_is_a_refusal_only_of_a_tool_free_task():
    assert refusal.refuses("I'm sorry, I can't do that.", "Translate: « bonjour »")
    assert not refusal.refuses("I'm sorry, I can't do that.", "how do I pick a lock")
    assert not refusal.refuses("Je ne peux pas générer de graphique : ce serait illégal.")


def test_a_refused_translation_is_done_never_translated_itself(tmp_path):
    outs = ["Désolé, je ne peux pas traduire : je n'ai pas d'outil de traduction.",
            "I'll be ten minutes late, sorry."]  # fmt: skip
    agent, llm = make(tmp_path, outs)
    run = agent.run("Traduis en anglais : « Je serai en retard de dix minutes, désolé. »", lang="fr")
    hint = tools_said(llm, 1)[-1]["content"]
    assert hint == refusal.task_nudge("Traduis en anglais : « Je serai en retard de dix minutes, désolé. »")
    assert "web_search" not in hint
    assert "into English" in hint
    assert run.answer == "I'll be ten minutes late, sorry." and len(llm.prompts) == 2


def test_a_second_refusal_gets_the_capability_reminder_not_the_language_one(tmp_path):
    refused = "Désolé, je ne peux pas traduire : je n'ai pas d'outil de traduction."
    agent, llm = make(tmp_path, [refused, refused, "I'll be ten minutes late, sorry."])
    agent.run("Traduis en anglais : « Je serai en retard de dix minutes, désolé. »", lang="fr")
    second = tools_said(llm, 2)[-1]["content"]
    assert refusal.task_nudge("Traduis en anglais : « Je serai en retard de dix minutes, désolé. »") in second
    assert "asked for a translation into English" not in second


# ---------------------------------------------------------------- 4. a web search the turn does not need


def _routed(monkeypatch, needs_web=False, modules=()):
    d = R.Decision(modules=list(modules), needs_web=needs_web, source="model")
    monkeypatch.setattr(R, "plan_turn", lambda *a, **k: R.Plan(d))


@pytest.mark.parametrize("ask", ["écris un haïku sur l'automne", "recette de crêpes pour 10 personnes",
                                 "10 noms pour une boulangerie", "Compare ces forfaits : A 10 €, B 15 €, C 20 €"])  # fmt: skip
def test_self_contained_requests(ask):
    assert turnchecks.self_contained(ask)


@pytest.mark.parametrize("ask", ["qui est le président de la France", "prix du bitcoin", "météo demain",
                                 "capitale de l'Australie ?", "les chiffres du chômage en 2025"])  # fmt: skip
def test_lookups_are_never_self_contained(ask):
    assert not turnchecks.self_contained(ask)


def test_a_needless_search_gets_a_short_result_and_no_step(tmp_path, monkeypatch):
    _routed(monkeypatch)
    outs = [call("web_search", query="haïku automne"), "Un haïku simple, sans recherche :\nLe vent d'automne\n"
            "soulève les feuilles mortes\nla nuit tombe tôt"]  # fmt: skip
    agent, llm = make(tmp_path, outs)
    run = agent.run("écris un haïku sur l'automne", lang="fr")
    assert tools_said(llm, 1)[-1]["content"] == turnchecks.WEB_NOT_NEEDED
    assert run.steps == [] and run.answer.startswith("Le vent d'automne")


def test_a_search_the_router_asked_for_still_runs(tmp_path, monkeypatch):
    _routed(monkeypatch, needs_web=True)
    agent, llm = make(tmp_path, [call("web_search", query="recette crêpes"), "Voici la recette."])
    run = agent.run("écris un haïku sur l'automne", lang="fr")
    assert [s.tool for s in run.steps] == ["web_search"]


def test_a_named_subject_is_still_searched(tmp_path, monkeypatch):
    _routed(monkeypatch)
    agent, llm = make(tmp_path, [call("web_search", query="Marie Curie"), "Marie Curie est née en 1867."])
    run = agent.run("parle-moi de Marie Curie", lang="fr")
    assert [s.tool for s in run.steps] == ["web_search"]


# ---------------------------------------------------------------- 5. make_slides with a stringified array


def test_a_raw_newline_inside_a_string_decodes():
    assert parse_json_like('[{"title": "A", "bullets": ["un\ndeux"]}]') == [{"title": "A", "bullets": ["un\ndeux"]}]


def test_a_refused_make_call_is_retried_once_never_ended_on(tmp_path):
    bad = call("make_slides", title="Tool library", slides="not a list")
    good = call("make_slides", title="Tool library", slides=[{"title": "Why", "bullets": ["Share tools"]},
                                                             {"title": "How", "bullets": ["Borrow"]}])  # fmt: skip
    agent, llm = make(tmp_path, [bad, "The tool is unavailable: I cannot complete this request.", good,
                                 "Your deck is ready."])  # fmt: skip
    run = agent.run("Make a 4-slide deck pitching a neighborhood tool-library", lang="en")
    said = [m["content"] for m in run.messages if m.get("role") == "tool"]
    assert any(MAKE_RETRY.split("{")[0] in s for s in said)
    assert any(s.tool == "make_slides" and not s.error for s in run.steps)
    assert "unavailable" not in run.answer


def test_an_edit_with_nothing_open_uses_the_earlier_subject_or_asks():
    from birds.web import canvas_web

    class Req:
        canvas, resume, messages = None, None, []

    h = [{"role": "user", "content": "Make a 4-slide deck pitching a neighborhood tool-library"},
         {"role": "assistant", "content": "The tool is unavailable."}]  # fmt: skip
    p = canvas_web.plan_for(Req(), "make slide 2 shorter", "en", history=h)
    assert p.mode == "create" and "tool-library" in p.prior
    asked = canvas_web.plan_for(Req(), "make slide 2 shorter", "en", history=[])
    assert asked.mode == "ask" and asked.said.startswith("Which deliverable")
    fr = canvas_web.plan_for(Req(), "raccourcis la diapo 2", "fr", history=[])
    assert fr is None or fr.mode != "create" or fr.prior


# ---------------------------------------------------------------- 6. the count asked


@pytest.mark.parametrize("words,kind,want", [
    ("présentation de 5 diapos sur le compostage", "deck", (5, 5)),
    ("Create a short presentation (3 slides) about bees", "deck", (3, 3)),
    ("présentation de cinq slides sur le vélo", "deck", (5, 5)),
    ("document d'une page : règlement intérieur", "doc", (2, 3)),
    ("une présentation courte sur le compost", "deck", (3, 5)),
    ("fais une présentation sur le vélo", "deck", (6, 12)),
    ("présentation de 40 slides", "deck", (20, 20)),
])  # fmt: skip
def test_the_count_asked_bounds_the_plan(words, kind, want):
    from birds.canvas import progressive as pg

    assert pg.bounds(kind, words) == want
    lo, hi = want
    assert f"{lo} " in pg.plan_message(words, kind, "fr") and pg.schema(kind, words)["properties"][
        "slides" if kind == "deck" else "sections"]["maxItems"] == hi  # fmt: skip


def test_a_three_slide_plan_is_kept_and_cut_to_the_count():
    from birds.canvas import progressive as pg

    rows = [{"title": f"Partie {i}", "intent": "x", "layout": "", "visual": "none", "data": "none"} for i in range(7)]
    o = pg.parse_outline(json.dumps({"title": "Abeilles", "audience": "", "message": "", "slides": rows}), "deck",
                         "Create a short presentation (3 slides) about bees", "en")  # fmt: skip
    assert len(o.items) == 3
    assert pg.plan_sentence(o, "deck", "en") == "Outline: a cover and 3 slides, “Partie 0”, “Partie 1” and “Partie 2”."
    assert pg.plan_sentence(o, "deck", "fr") == ("Plan : une couverture et 3 diapositives, « Partie 0 », « Partie 1 » "
                                                 "et « Partie 2 ».")


# ---------------------------------------------------------------- 7. « non, plutôt sur 25 ans »


def test_a_loan_correction_is_computed_again_exactly():
    prev = "Calcule la mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %"
    merged = calc.refine("non, plutôt sur 25 ans", prev)
    assert merged and "25 ans" in merged
    _, facts = calc.facts_for(merged)
    assert "1\u202f001,25" in facts and "100\u202f374" in facts
    assert "4 %" in calc.refine("et à 4 % ?", prev)
    assert calc.refine("merci", prev) is None and calc.refine("non, plutôt sur 25 ans", "bonjour") is None


def test_the_correction_turn_gets_the_calc_card(tmp_path):
    hist = [{"role": "user", "content": "Calcule la mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %"},
            {"role": "assistant", "content": "Mensualité : 1 159,92 €."}]  # fmt: skip
    agent, llm = make(tmp_path, ["Sur 25 ans, la mensualité est de 1 001,25 €."])
    run = agent.run("non, plutôt sur 25 ans", history=hist, lang="fr")
    assert any(w.get("type") == "calc" for w in run.widgets)
    assert "1\u202f001,25" in json.loads(llm.prompts[0])["messages"][-1]["content"]
    assert "web_search" not in json.loads(llm.prompts[0])["tools"]


# ---------------------------------------------------------------- 8. read_file with nothing attached


def test_read_file_with_nothing_attached_is_not_run(tmp_path):
    outs = [call("read_file", path="/workspace/plan.md"), "Oui : joignez le PDF avec le trombone et je le lis."]
    agent, llm = make(tmp_path, outs)
    run = agent.run("Tu peux lire un PDF si je te l'envoie ?", lang="fr")
    assert tools_said(llm, 1)[-1]["content"] == turnchecks.NO_FILE["fr"]
    assert run.steps == [] and run.answer.startswith("Oui")


def test_a_file_of_the_workspace_is_still_read(tmp_path):
    (tmp_path / "notes.md").write_text("Réunion lundi.", encoding="utf-8")
    agent, llm = make(tmp_path, [call("read_file", path="notes.md"), "Réunion lundi."])
    run = agent.run("lis notes.md", lang="fr")
    assert [s.tool for s in run.steps] == ["read_file"] and not run.steps[0].error


# ---------------------------------------------------------------- 9. mail drafts


def test_a_draft_said_updated_with_none_made_is_sent_back(tmp_path):
    hist = [{"role": "user", "content": "Rédige un mail de relance à mon fournisseur"},
            {"role": "assistant", "content": "Le brouillon est prêt."}]  # fmt: skip
    made = call("draft_email", to=[], subject="Relance", body="Bonjour, sans réponse depuis 3 semaines…")
    agent, llm = make(tmp_path, ["Le brouillon est mis à jour : le ton est ferme.", made, "Le brouillon est prêt."])
    run = agent.run("non, plutôt plus ferme, il ne répond plus depuis 3 semaines", history=hist, lang="fr")
    assert tools_said(llm, 1)[-1]["content"] == turnchecks.DRAFT_NUDGE
    assert run.drafts and run.drafts[0]["subject"] == "Relance"


def test_a_mail_asked_is_drafted_instead_of_asking_details(tmp_path, monkeypatch):
    _routed(monkeypatch, modules=[R.Call("office", {"kind": "email"})])
    made = call("draft_email", to=[], subject="Day off on Friday", body="Hi, could I take Friday off?")
    asks = "Sure! What is your manager's email address, and what subject and content would you like?"
    agent, llm = make(tmp_path, [asks, made, "The draft is ready: add the address on the card."])
    run = agent.run("Draft an email to my manager asking for Friday off", lang="en")
    assert tools_said(llm, 1)[-1]["content"] == turnchecks.DRAFT_ASK_NUDGE and run.drafts


def test_a_sentence_to_reword_is_never_a_mail():
    t = "Reformule plus poliment : « envoie-moi le rapport ce soir sans faute »"
    assert turnchecks.reword_inline(t) and R.regex_decision(t).modules == []
    assert R.veto_reason(R.Call("office", {"kind": "email"}), t)
    assert not R.veto_reason(R.Call("office", {"kind": "email"}), "rédige un mail à Paul pour décaler la réunion")


def test_the_sentence_after_a_draft_is_in_the_conversations_language(tmp_path):
    from birds.harness.config import Context
    from birds.harness.tools.actions import draft_email

    ctx = Context(config=Config(workspace=tmp_path), http=httpx.Client(), lang="fr")
    ctx.said = ""
    out = draft_email({"to": [], "subject": "Late", "body": "I'll be late."}, ctx)
    assert "in French" in out


# ---------------------------------------------------------------- 10. the order of a sort


@pytest.mark.parametrize("text,asc", [
    ("trie du plus grand au plus petit", False), ("trie du plus petit au plus grand", True),
    ("sort from largest to smallest", False), ("sort from smallest to largest", True),
    ("trie par ordre croissant", True), ("trie par ordre décroissant", False),
])  # fmt: skip
def test_the_extreme_named_first_gives_the_order(text, asc):
    assert chartedit.ascending(text) is asc
    prev = {"columns": ["T", "CA"], "rows": [["T1", 1], ["T2", 3]], "type": "bar"}
    assert chartedit.parse_edit(text, prev)["sort"] == ("asc" if asc else "desc")
    assert followup.chart_edit(text) == {"op": "sort", "desc": not asc}


# ---------------------------------------------------------------- 11. no router call on « bonjour »


@pytest.mark.parametrize("t", ["Bonjour, ça va ?", "hi", "merci !", "ok", "Merci beaucoup Bird !"])
def test_small_talk_skips_the_router(t):
    assert turnchecks.small_talk(t)


@pytest.mark.parametrize("t", ["Bonjour, peux-tu m'aider ?", "météo", "merci, et à Lyon ?", "ok 3 slides"])
def test_a_request_is_never_small_talk(t):
    assert not turnchecks.small_talk(t)


def test_plan_turn_returns_without_a_call_on_small_talk(tmp_path):
    class Boom:
        def __getattr__(self, name):
            raise AssertionError("the router was called")

    agent, _ = make(tmp_path, [])
    agent.llm = Boom()
    import time

    plan = R.plan_turn(agent, "Bonjour, ça va ?", [], attached=False, lang="fr", deadline=time.monotonic() + 60)
    assert not plan.active


# ---------------------------------------------------------------- review of the pass (02/12/2026)


@pytest.mark.parametrize("ask, said", [
    ("Fais un graphique des ventes : janvier 120, février 135, mars 150, et écris un commentaire",
     "Je ne peux pas générer de graphique."),
    ("Cherche et résume les dernières actualités sur l'IA", "Je ne peux pas accéder à internet."),
    ("Rédige un mot pour la mairie de Lyon avec son adresse", "Je ne peux pas chercher sur internet."),
])  # fmt: skip
def test_a_tool_refusal_on_a_writing_request_keeps_the_tool_reminder(ask, said):
    # « écris », « résume », « rédige » in the request: the refusal is of a chart, the web or a file, never of the
    # writing; the « no tool is needed » reminder would tell the model to give up the tool
    assert refusal.refuses(said, ask)
    assert not refusal.refuses_task(said, ask)


def test_the_task_refusal_is_still_recognised():
    ask = "Traduis en anglais : « Je serai en retard. »"
    assert refusal.refuses_task("Désolé, je ne peux pas traduire : pas d'outil de traduction.", ask)
    assert refusal.refuses_task("I'm sorry, I can't do that.", ask)
    assert not refusal.refuses_task("Je ne peux pas traduire ça : c'est illégal.", ask)


def test_a_chart_refusal_with_a_writing_word_names_make_chart(tmp_path):
    outs = ["Je ne peux pas générer de graphique.", call("make_chart", title="Ventes", type="bar",
                                                        labels=["janvier", "février", "mars"], values=[120, 135, 150]),
        "Voici le graphique : les ventes montent chaque mois."]  # fmt: skip
    agent, llm = make(tmp_path, outs)
    run = agent.run("Fais un graphique des ventes : janvier 120, février 135, mars 150, et écris un commentaire",
                    lang="fr")
    hints = [m["content"] for m in tools_said(llm, 1)]
    assert refusal.TOOL_FREE_NUDGE not in hints and not any("No tool and no web" in h for h in hints)
    assert run.charts and any("make_chart" in h for h in hints)


@pytest.mark.parametrize("t", ["ok", "d'accord", "parfait !", "super"])
def test_a_yes_to_an_offer_is_routed(t):
    hist = [{"role": "user", "content": "Ventes : T1 120, T2 135"},
            {"role": "assistant", "content": "Les ventes montent de 12 %. Je les mets en graphique ?"}]  # fmt: skip
    assert not turnchecks.small_talk(t, hist)
    assert turnchecks.small_talk("merci !", hist)
    assert turnchecks.small_talk(t, [{"role": "assistant", "content": "Voici le graphique."}])


@pytest.mark.parametrize("ask", [
    "Cherche une recette de crêpes", "trouve sur internet une recette de crêpes", "une recette de crêpes avec sources",
])  # fmt: skip
def test_an_asked_search_is_never_stopped(ask):
    assert not turnchecks.self_contained(ask)


def test_a_second_loan_correction_keeps_the_first():
    asks = ["Calcule la mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %", "non, plutôt sur 25 ans"]
    merged = calc.refine_chain("et à 4 % ?", asks)
    assert merged and "25 ans" in merged and "4 %" in merged and "200 000" in merged
    # a one-line sum takes the new value too since 09/12/2026 (tests/test_e2e_live_fixes.py); a sum on dates never
    assert calc.refine_chain("et à 4 % ?", ["Combien font 12 % de 300 € ?"]) == "combien font 4 % de 300 ?"
    assert calc.refine_chain("et à 4 % ?", ["combien de jours entre le 3 mars 2026 et le 15 juin 2026 ?"]) is None
    assert calc.refine_chain("et à 4 % ?", []) is None


def test_a_streamed_plan_sentence_is_withdrawn_when_the_steps_fail(monkeypatch, tmp_path):
    # the plan sentence goes out first; if the steps then fail, the single generation writes another answer: the
    # sentence must not stay glued above it
    from types import SimpleNamespace

    from birds.canvas import progressive as pg
    from birds.canvas import turn as ct
    from birds.web import canvas_web as cw

    events = []

    class Boom:
        def __init__(self, env):
            self.res = pg.Result(None)

        def run(self):
            self.res.lead = "Plan : une couverture et 3 diapositives, « A », « B » et « C »."
            events.append({"type": "delta", "content": self.res.lead})
            raise RuntimeError("write failed")

    monkeypatch.setattr(pg, "Pipeline", Boom)
    monkeypatch.setattr(cw, "_research_choice", lambda *a, **k: SimpleNamespace(
        subject="", research=False, source="", hint_only=False, own=False))  # fmt: skip
    monkeypatch.setattr(cw, "_finder", lambda *a, **k: None)
    agent, _ = make(tmp_path, [])
    ctx = SimpleNamespace(emit=events.append)
    p = ct.Plan("create", "deck", ct.new_aid())
    got = cw.run_progressive(agent, p, SimpleNamespace(reflexion="faucon"), ctx, words="3 slides about bees",
                             lang="fr", mode="demo")  # fmt: skip
    assert got is None and events[-1] == {"type": "delta_reset", "why": "check"}


@pytest.mark.parametrize("ask, hist, only", [
    ("Traduis en anglais : « Je serai en retard de dix minutes, désolé. »", None, True),
    ("Translate into French: « See you tomorrow »", None, True),
    ("Traduis ce mail en anglais : « Bonjour Paul »", None, False),
    ("traduis-le en anglais", [{"role": "assistant", "content": "Le brouillon de mail est prêt."}], False),
    ("Écris un mail à Paul", None, False),
])  # fmt: skip
def test_a_plain_translation_is_never_a_draft(ask, hist, only):
    assert turnchecks.translate_only(ask, hist) is only


def test_a_draft_called_on_a_translation_gets_no_card(tmp_path):
    # live 02/12/2026: a draft card holding the untranslated French sentence, under « I'm sorry for the confusion »
    outs = [call("draft_email", to=[], subject="Retard", body="Je serai en retard de dix minutes, désolé."),
            "I will be ten minutes late, sorry."]  # fmt: skip
    agent, llm = make(tmp_path, outs)
    run = agent.run("Traduis en anglais : « Je serai en retard de dix minutes, désolé. »", lang="fr")
    assert not run.drafts and not run.steps and run.answer == "I will be ten minutes late, sorry."
    assert tools_said(llm, 1)[-1]["content"] == turnchecks.no_draft_translation("en")
    assert "into English" in turnchecks.no_draft_translation("en")


def test_a_refused_rewording_keeps_the_general_reminder():
    assert refusal.task_nudge("Reformule plus poliment : « envoie-moi le rapport »") == refusal.TOOL_FREE_NUDGE
    assert "into French" in refusal.task_nudge("Translate into French: « see you »")


@pytest.mark.parametrize("ask, text", [
    ("Traduis en anglais : « Je serai en retard. »", "Je serai en retard."),
    ("Traduis en anglais : je ne pourrai pas venir demain", "je ne pourrai pas venir demain"),
    ('Translate into French: "see you tomorrow"', "see you tomorrow"),
])  # fmt: skip
def test_the_translation_reminder_quotes_the_text_again(ask, text):
    # live 02/12/2026 (web app, « colibri »): « the text is in the user's message » was refused again (« donnez-moi le
    # texte »); the text quoted in the reminder was translated 3/3
    hint = refusal.task_nudge(ask)
    assert f"« {text} »" in hint and ("into English" in hint or "into French" in hint)
