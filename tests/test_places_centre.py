"""Owner's report (production, 02/12/2026), a French conversation: « super », « ca va ? », « plutot bien », then « il me
faut une pizza ». Bird called « Lieux (OpenStreetMap) » with « pizza » and no place, and answered in English after a
meta line: « Here is the same answer, now entirely in English: Some pizzerias near you are: Pizza — village — Uvu
Uda; PIZZA — cemetery — San Juan de Pastocalle ».

1. the language: the run language had followed the English interface (the pin before birds/harness/lang.py); the
   language reminder must never push an answer toward a language the person's own words contradict, and a line about
   the rewrite itself never reaches the person;
2. a kind of place with no centre is never searched across the world: the position or « Ma ville » the person gave,
   else one short question with « Utiliser ma position »; only places of the kind, near the centre;
3. « near you » only when the centre is the person's position.
No network: fake geocoders (tests/fixtures/places_centre_cases.json) and a scripted model."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.harness import Agent, Config, FakeClient, geo
from birds.harness import agent as A
from birds.harness.template import TemplateTokenizer
from birds.harness.tools import places as P
from birds.web.backends import conv_lang, decided_lang, turn_lang
from birds.web.widgets import build_widgets

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_places_centre as BP  # noqa: E402

TOK = TemplateTokenizer()
OWNER = ["super", "ca va ?", "plutot bien", "il me faut une pizza"]
REPLIES = ["Merci ! Qu'est-ce que je peux faire pour vous ?", "Ça va, merci. Et vous ?",
           "Plutôt bien, c'est noté. Comment puis-je vous aider ?"]  # fmt: skip
HISTORY = [m for u, a in zip(OWNER, REPLIES, strict=False) for m in ({"role": "user", "content": u},
                                                                     {"role": "assistant", "content": a})]  # fmt: skip
BAD = ("Here is the same answer, now entirely in English:\n\nSome pizzerias near you are:\n\n* Pizza — village — Uvu Uda"
       "\n* PIZZA — cemetery — San Juan de Pastocalle\n\nThe map shows a “Directions” link for each place: that's how "
       "you can find out how to get there.")  # fmt: skip


def j(modules, agent="off", needs_web=False) -> str:
    return json.dumps({"modules": modules, "agent": agent, "needs_web": needs_web}, ensure_ascii=False)


@pytest.fixture(autouse=True)
def _clean():
    geo.POLICY.reset()
    yield
    geo.POLICY.reset()


# ---------------------------------------------------------------- 1. the language


@pytest.mark.parametrize("ui", ["fr", "en"])
@pytest.mark.parametrize("pin, src", [(None, None), ("en", "ui"), ("fr", "ui"), ("en", None)])
def test_the_owners_conversation_is_french_whatever_the_interface(ui, pin, src):
    msgs = []
    for i, text in enumerate(OWNER):
        msgs = [*msgs, {"role": "user", "content": text}]
        r = SimpleNamespace(conv_lang=pin, conv_lang_src=src, messages=msgs, lang=ui)
        conv = conv_lang(r)
        if i:  # « super » says no language: from « ca va ? » on, the conversation is French
            assert (conv, turn_lang(r, conv)) == ("fr", "fr"), text
        msgs.append({"role": "assistant", "content": REPLIES[i] if i < len(REPLIES) else "…"})
        if (d := decided_lang(pin, msgs, ui, src)) is not None:
            pin, src = d, "text"


def test_the_bench_counts_the_owners_conversation():
    import bench_reply_lang as BL

    after, before = BL.measure("after"), BL.measure("before")
    assert after["by_set"]["owner_pizza"] == [14, 14]  # 7 messages under each interface language
    assert before["by_set"]["owner_pizza"][0] < 14  # the interface's pin made the turn English


@pytest.mark.parametrize("text", [
    BAD,
    "Voici la même réponse, entièrement en français :\n\nQuelques pizzerias…",
    "Here's my answer again, in English:\nThe nearest one is…",
    "(Réponse réécrite en français)\n\nOù souhaitez-vous chercher ?",
])  # fmt: skip
def test_a_line_about_the_rewrite_never_reaches_the_person(text):
    out = A.strip_rewrite_lead(text)
    assert out != text and not out.lower().startswith(("here", "voici la même", "(réponse"))


@pytest.mark.parametrize("text", [
    "Voici la réponse :\n\nParis est la capitale de la France.",
    "Voici la traduction en anglais :\n\nGood morning everyone.",
    "Here is the summary of the report:\n- sales up 4 %",
    "Here is the same answer, now entirely in English:",  # nothing after it: kept rather than emptied
])  # fmt: skip
def test_ordinary_lead_lines_stay(text):
    assert A.strip_rewrite_lead(text) == text


def _agent(tmp_path, outputs, **cfg):
    llm = FakeClient(outputs)
    return Agent(llm, TOK, Config(workspace=tmp_path, search_default="none", **cfg)), llm


FR_ANSWER = ("Avec plaisir ! Dans quelle ville ou près de quelle adresse voulez-vous que je cherche une pizzeria pour "
             "vous ?")  # fmt: skip
EN_ANSWER = ("Sure! Which town or address should I look around to find you a pizzeria? Just tell me where you are and "
             "I will show the nearest ones on the map.")  # fmt: skip


def test_no_reminder_toward_english_when_the_person_writes_french(tmp_path, monkeypatch):
    """The production turn: run language left on « en », the person writes French, the answer is French. No language
    reminder (it was « write your whole answer again in English »), so no « Here is the same answer… »."""
    monkeypatch.setenv("BIRD_ROUTER", "regex")
    a, llm = _agent(tmp_path, [FR_ANSWER])
    run = a.run(OWNER[-1], history=HISTORY, lang="en")
    assert run.answer == FR_ANSWER and len(llm.prompts) == 1


def test_the_reminder_still_brings_an_english_answer_back_to_french_without_its_lead_line(tmp_path, monkeypatch):
    monkeypatch.setenv("BIRD_ROUTER", "regex")
    a, llm = _agent(tmp_path, [EN_ANSWER, "Voici la même réponse, entièrement en français :\n\n" + FR_ANSWER])
    run = a.run(OWNER[-1], history=HISTORY, lang="fr")
    assert len(llm.prompts) == 2 and A.LANG_NUDGE["fr"] in llm.prompts[1]
    assert "Start directly with its first sentence" in A.LANG_NUDGE["fr"]
    assert run.answer == FR_ANSWER


# ---------------------------------------------------------------- 2. a kind of place needs a centre


def test_places_fixed_set_before_after():
    """scripts/bench_places_centre.py: 17 cases, all right, no place out of context, no world lookup for a kind."""
    s = BP.summary(BP.run())
    assert s == {"cases": 17, "right": 17, "out_of_context_shown": 0, "world_lookups_for_a_kind": 0,
                 "asked_where": 9}  # fmt: skip


@pytest.mark.parametrize("args, home, want", [
    ({"query": "pizza"}, None, "pizza"),
    ({"query": "pizzeria"}, None, "pizza"),
    ({"query": "les pharmacies"}, None, "pharmacy"),
    ({"query": "boulangerie"}, None, "bakery"),
    ({"query": "pizza", "near": "ma position"}, None, "pizza"),
    ({"query": "pizza", "near": "Lyon"}, None, ""),
    ({"query": "pizza"}, {"lat": 45.76, "lon": 4.84}, ""),
    ({"query": "pizza"}, {"name": "Lyon"}, ""),
    ({"query": "tour Eiffel"}, None, ""),
    ({"query": "Louvre ; Orsay"}, None, ""),
    ({"query": "Pizza Hut"}, None, ""),
    # the kind word with an article or a plural, or in English (review 02/12/2026: « une pizza » went to the world)
    ({"query": "une pizza"}, None, "pizza"),
    ({"query": "pizzas"}, None, "pizza"),
    ({"query": "a pizza"}, None, "pizza"),
    ({"query": "pizza places"}, None, "pizza"),
    ({"query": "a bakery"}, None, "bakery"),
    ({"query": "Pizza Paradiso"}, None, ""),
])  # fmt: skip
def test_needs_centre(args, home, want):
    ctx = SimpleNamespace(home=home)
    assert P.needs_centre(args, ctx) == want


@pytest.mark.parametrize("q, want", [
    ("une pizza", ("pizza", "")), ("des pizzas", ("pizza", "")), ("pizza place", ("pizza", "")),
    ("the pizza places", ("pizza", "")), ("pizza les meilleures", ("pizza", "les meilleures")),
    ("pizza végétarienne", ("pizza", "végétarienne")), ("Pizza Hut", None), ("gare de Lyon", None),
    ("lescar", None), ("pharmacie de garde", ("pharmacy", "de garde")),
])  # fmt: skip
def test_the_kind_word_whatever_its_article_or_number(q, want):
    assert P.category(q) == want


def test_only_places_of_the_kind():
    poi = geo.Place("Il Forno", 45.76, 4.83, kind="restaurant", category="amenity")
    assert P.is_poi(poi, P.TYPES["pizza"]) and P.is_poi(poi)
    for kind, cls in (("village", "place"), ("cemetery", "landuse"), ("grave_yard", "amenity"), ("street", "highway"),
                      ("hamlet", "place")):  # fmt: skip
        assert not P.is_poi(geo.Place("Pizza", 0, 0, kind=kind, category=cls)), kind


def test_the_router_lookup_without_a_centre_becomes_the_question(tmp_path, monkeypatch):
    """The model chose find_places {"query": "pizza"} (right: the person wants a pizza); with no place known, the
    harness looks nothing up and asks where, with the « Où chercher ? » card."""
    monkeypatch.setenv("BIRD_ROUTER", "model")
    a, llm = _agent(tmp_path, [j([{"tool": "find_places", "args": {"query": "pizza"}}]), FR_ANSWER])
    run = a.run(OWNER[-1], history=HISTORY, lang="fr")
    assert not any(s.tool == "find_places" for s in run.steps)
    asks = [w for w in run.widgets if w.get("type") == "ask_place"]
    assert asks and asks[0]["kind"] == "pizza" and asks[0]["kinds"] == "Pizzerias"
    assert asks[0]["ask"] == OWNER[-1]
    assert "Utiliser ma position" in llm.prompts[-1] and "ne dis pas « près de chez vous »" in llm.prompts[-1]
    assert run.answer == FR_ANSWER


def test_a_model_call_mid_run_without_a_centre_asks_too(tmp_path):
    ctx = BP._ctx(BP.load(), {"lang": "fr", "request": "il me faut une pizza"}, tmp_path, log := [])
    text = P.find_places({"query": "pizza"}, ctx)
    assert "rien n'a été cherché" in text and "Utiliser ma position" in text and not log
    assert ctx.step_info == {"found": 0, "ask_place": "pizza"}
    assert [w["type"] for w in ctx.widgets] == ["ask_place"]
    P.find_places({"query": "pizzeria"}, ctx)
    assert len(ctx.widgets) == 1  # one card, however many calls


def test_the_card_reaches_the_page_clean(tmp_path):
    extra = [P.ask_widget("pizza", "fr", "il me faut une pizza"), {"type": "ask_place", "kind": "<b>x</b>"}]
    ws = build_widgets([], "il me faut une pizza", "fr", datetime(2026, 12, 2, 12), b"k", extra=extra)
    assert ws == [{"type": "ask_place", "v": 1, "kind": "pizza", "kinds": "Pizzerias", "lang": "fr",
                   "ask": "il me faut une pizza"}]  # fmt: skip
    en = build_widgets([], "I need a pizza", "en", datetime(2026, 12, 2, 12), b"k",
                       extra=[P.ask_widget("pizza", "en", "I need a pizza")])  # fmt: skip
    assert en[0]["kinds"] == "Pizzerias" and en[0]["lang"] == "en"


@pytest.mark.parametrize("text, want", [
    ("il me faut une pizza", "pizza"), ("je veux manger une pizza", "pizza"), ("I need a pizza", "pizza"),
    ("une pizzeria près de moi", "pizza"), ("il me faut une pharmacie", "pharmacy"),
    ("recette de pizza", ""), ("histoire de la pizza", ""), ("il me faut un rapport", ""), ("pizza à Lyon", ""),
])  # fmt: skip
def test_the_demo_shows_the_question_for_the_same_asks(text, want):
    from birds.web.backends import demo_ask_kind, pick_scenario

    assert demo_ask_kind(text) == want
    assert (pick_scenario(text) == "ask_place") == bool(want)


def test_the_router_vetoes_the_food_itself():
    from birds.harness import router as R

    call = R.Call("find_places", {"query": "pizza"})
    for t in ("recette de pizza", "histoire de la pizza", "pizza recipe", "fais un sondage pizza ou burger"):
        assert R.veto_reason(call, t) == "the food itself, not a place", t
    for t in ("il me faut une pizza", "je veux manger une pizza", "où manger une pizza ?", "I need a pizza"):
        assert R.veto_reason(call, t) == "", t


# ---------------------------------------------------------------- 3. « near you » only from the person's position


def test_near_you_only_from_a_shared_position(tmp_path):
    data = BP.load()
    case = {"lang": "fr", "request": "Pizzerias autour de ma position", "home": {"lat": 45.76, "lon": 4.84}}
    ctx = BP._ctx(data, case, tmp_path, [])
    BP.guard.resolve, keep = (lambda host: ["93.184.216.34"]), BP.guard.resolve
    try:
        text = P.find_places({"query": "pizza"}, ctx)
        w = ctx.step_info["widget"]
        assert w["center"]["position"] is True and w["center"]["name"] == "votre position"
        assert "tu peux dire « près de vous »" in text
        assert w["center"]["lat"] == 45.76 and w["center"]["lon"] == 4.84  # never more precise than ≈ 1 km
        ctx = BP._ctx(data, {"lang": "fr", "request": "pizza à Lyon"}, tmp_path, [])
        text = P.find_places({"query": "pizza", "near": "Lyon"}, ctx)
        assert "ne dis pas « près de vous »" in text and "position" not in ctx.step_info["widget"]["center"]
    finally:
        BP.guard.resolve = keep


def test_a_shared_position_never_goes_to_the_shared_cache(tmp_path, monkeypatch):
    from birds.harness import toolcache

    seen = []
    real = P._by_tags

    def spy(*a, **k):
        seen.append(toolcache.is_private())
        return real(*a, **k)

    monkeypatch.setattr(P, "_by_tags", spy)
    monkeypatch.setattr(BP.guard, "resolve", lambda host: ["93.184.216.34"])
    case = {"lang": "fr", "request": "x", "home": {"lat": 45.76, "lon": 4.84}}
    P.find_places({"query": "pizza"}, BP._ctx(BP.load(), case, tmp_path, []))
    P.find_places({"query": "pizza", "near": "Lyon"}, BP._ctx(BP.load(), {"lang": "fr"}, tmp_path, []))
    assert seen == [True, False]
