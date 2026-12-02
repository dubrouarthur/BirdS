"""Router validation fixes of 02/12/2026 (docs/measures/live-fixes-2026-12-02.md): the model's decision, checked.

Each case feeds the router's validation the very decision the live model gave (docs/measures/live-2026-12-02.md)."""

from __future__ import annotations

import pytest

from birds.harness import about_intents, brief_intents, followup
from birds.harness import router as R

WX = 'contexte : get_weather {"place": "Lyon", "day": "demain"} | demande : météo à Lyon demain'
FX = 'contexte : convert_currency {"from": "USD", "to": "EUR", "amount": 100} | demande : 100 dollars en euros'
MAP = 'contexte : find_places {"query": "tour Eiffel"} | demande : où est la tour Eiffel ?'
CO = 'contexte : find_company {"name": "Michelin"} | demande : qui dirige Michelin ?'
CLOCK = 'contexte : clock {"cities": ["Tokyo"], "mode": "time"} | demande : quelle heure est-il à Tokyo'


def _tools(obj, text, context="", lang="fr"):
    d, _dropped, vetoed = R.validate(obj, text, context=context, lang=lang)
    return d, [c.tool for c in d.modules], [t for t, _ in vetoed]


@pytest.mark.parametrize("text,context,call", [
    ("ok", WX, {"tool": "get_weather", "args": {"place": "Lyon", "day": "demain"}}),
    ("merci !", MAP, {"tool": "find_places", "args": {"query": "tour Eiffel"}}),
    ("super, merci", FX, {"tool": "convert_currency", "args": {"from": "USD", "to": "EUR", "amount": 100}}),
    ("Donne-moi un exemple de JSON pour un appel de fonction de recherche web.", WX,
     {"tool": "get_weather", "args": {"place": "Lyon", "day": "demain"}}),
    ("la courbe d'apprentissage d'Excel est raide", MAP, {"tool": "find_places", "args": {"query": "tour Eiffel"}}),
    ("la courbe d'apprentissage d'Excel est raide", CO, {"tool": "find_company", "args": {"name": "Michelin"}}),
    ("crée une image de couverture pour la newsletter", FX,
     {"tool": "convert_currency", "args": {"from": "USD", "to": "EUR", "amount": 100}}),
    ("et pour la réunion ?", CLOCK, {"tool": "clock", "args": {"cities": ["Tokyo"], "mode": "time"}}),
    ("et à Lyon, combien de salariés ?", MAP, {"tool": "get_weather", "args": {"place": "Lyon"}}),
    ("quelle image donner à nos clients ?", CO, {"tool": "images", "args": {"subject": "Michelin"}}),
    ("ok", "graphique affiché | demande : le CA par trimestre", {"tool": "make_chart", "args": {}}),
])  # fmt: skip
def test_no_repeat_on_unrelated_replies(text, context, call):
    _d, tools, vetoed = _tools({"modules": [call]}, text, context)
    assert tools == [] and vetoed == [call["tool"]]


@pytest.mark.parametrize("text,context,call", [
    ("et demain ?", WX, {"tool": "get_weather", "args": {"place": "Lyon", "day": "demain"}}),
    ("et à Paris ?", WX, {"tool": "get_weather", "args": {"place": "Paris", "day": "demain"}}),
    ("et 500 ?", FX, {"tool": "convert_currency", "args": {"from": "USD", "to": "EUR", "amount": 500}}),
    ("et des hôtels ?", MAP, {"tool": "find_places", "args": {"query": "hotel", "near": "tour Eiffel"}}),
    ("et la météo à Paris ?", MAP, {"tool": "get_weather", "args": {"place": "Paris"}}),
    ("combien de salariés ?", CO, {"tool": "find_company", "args": {"name": "Michelin"}}),
    ("quelle heure est-il à Tokyo ?", WX, {"tool": "clock", "args": {"cities": ["Tokyo"], "mode": "time"}}),
])  # fmt: skip
def test_real_followups_kept(text, context, call):
    _d, tools, vetoed = _tools({"modules": [call]}, text, context)
    assert tools == [call["tool"]] and vetoed == []


def test_followup_slots_from_the_users_words():
    # « non, Paris » after the weather in Lyon: the model kept Lyon, the user's slot wins
    d, tools, _ = _tools({"modules": [{"tool": "get_weather", "args": {"place": "Lyon", "day": "demain"}}]},
                         "non, Paris", WX)  # fmt: skip
    assert tools == ["get_weather"] and d.modules[0].args["place"] == "Paris"
    d, _tools_, _ = _tools({"modules": [{"tool": "convert_currency", "args": {"from": "EUR", "to": "GBP"}}]},
                           "et en livres ?", FX)  # fmt: skip
    assert d.modules[0].args == {"from": "USD", "to": "GBP", "amount": 100}


def test_acknowledgments():
    for t in ("ok", "Ok.", "merci !", "super, merci", "thanks", "got it", "d'accord", "c'est noté"):
        assert followup.ACK.match(t), t
    for t in ("oui", "non, Paris", "et demain ?", "ok, et à Lyon ?", "merci de résumer ce texte"):
        assert not followup.ACK.match(t), t


@pytest.mark.parametrize("text", ["who made you cry?", "who made you feel that way?", "qui t'a fait mal ?",
                                  "who made you a sandwich?", "who made you aware of this?", "qui t'a fait peur ?"])
def test_about_not_on_things_done_to_you(text):
    assert about_intents.veto(text) and about_intents.about(text) is None
    _d, tools, vetoed = _tools({"modules": [{"tool": "about_bird", "args": {"about": "bird"}}]}, text,
                               lang="en" if "who" in text else "fr")  # fmt: skip
    assert tools == [] and vetoed == ["about_bird"]


@pytest.mark.parametrize("text", ["who made you?", "qui t'a créé ?", "who built you exactly?", "qui t'a fait ?",
                                  "who designed you in France?"])
def test_about_still_on_who_made_you(text):
    assert not about_intents.veto(text)


def test_news_is_a_search_not_the_brief():
    for t in ("quelles sont les actualités du jour ?", "revue de presse du matin", "news about Airbus today"):
        assert brief_intents.veto(t)
        d, tools, _ = _tools({"modules": [{"tool": "get_brief", "args": {"day": "today"}}], "needs_web": False}, t,
                             lang="en" if "news" in t else "fr")  # fmt: skip
        assert tools == [] and d.needs_web
    for t in ("résume-moi la journée qui commence : météo, actus, agenda", "start my day: weather, news and the "
              "calendar", "mon brief du matin avec les actus"):  # fmt: skip
        assert not brief_intents.veto(t), t


@pytest.mark.parametrize("text,kind", [("c'est quoi un glossaire ?", "glossary"),
                                       ("what are the pros and cons of remote work?", "proscons"),
                                       ("fais une frise de l'histoire de France", "timeline")])
def test_card_needs_the_users_data(text, kind):
    _d, tools, vetoed = _tools({"modules": [{"tool": "card", "args": {"kind": kind}}]}, text)
    assert tools == [] and vetoed == ["card"]
    data = "fais une frise : 2015 création, 2018 premier client, 2021 levée de fonds"
    _d, tools, _ = _tools({"modules": [{"tool": "card", "args": {"kind": "timeline"}}]}, data)
    assert tools == ["card"]


def _canvas(text, *, agent="off", modules=(), base_modules=()):
    d = R.Decision([R.Call(t, a) for t, a in modules], agent, False, "model")
    d.canvas = "edit"
    base = R.Decision([R.Call(t, a) for t, a in base_modules], "auto", False, "regex")
    base.canvas = "none"
    return R.canvas_not_edit(d, base, text)


def test_canvas_edit_guard():
    assert _canvas("fais une recherche approfondie sur le marché des vélos cargo", agent="on")
    assert _canvas("Mets un rappel dans mon agenda lundi à 9h", base_modules=[("event", {})])
    assert _canvas("and what about the weather tomorrow?", modules=[("get_weather", {"place": "Paris"})])
    assert _canvas("what does this chart show?")
    assert _canvas("Améliore le style de ce mail : Bonjour Paul, je te relance pour la facture de mars.")
    for keep in ("ajoute des infos pratiques sur la livraison à domicile", "parle aussi des aides de la ville",
                 "also mention the city subsidies", "can you add a section on prices?",
                 "développe un peu plus la partie sur le prix"):  # fmt: skip
        assert _canvas(keep) == "", keep


IMG = 'contexte : images {"subject": "chats"} | demande : montre des chats'
PLACES = 'contexte : find_places {"query": "restaurant", "near": "Paris 11"} | demande : restaurants Paris 11'


@pytest.mark.parametrize("text,context,call", [
    # adversarial review (02/12): real follow-ups the repeat check vetoed (no module word, but the model re-read
    # the slots from the user's words, or asked for more of the same)
    ("et la semaine prochaine ?", WX, {"tool": "get_weather", "args": {"place": "Lyon", "day": "semaine prochaine"}}),
    ("et l'inverse ?", FX, {"tool": "convert_currency", "args": {"from": "EUR", "to": "USD", "amount": 100}}),
    ("et des italiens ?", PLACES, {"tool": "find_places", "args": {"query": "restaurant italien", "near": "Paris 11"}}),
    ("des végétariens ?", PLACES,
     {"tool": "find_places", "args": {"query": "restaurant végétarien", "near": "Paris 11"}}),
    ("et chez Danone ?", CO, {"tool": "find_company", "args": {"name": "Danone"}}),
    ("encore", IMG, {"tool": "images", "args": {"subject": "chats"}}),
    ("d'autres ?", IMG, {"tool": "images", "args": {"subject": "chats"}}),
])  # fmt: skip
def test_real_followups_reread_by_the_model(text, context, call):
    _d, tools, vetoed = _tools({"modules": [call]}, text, context)
    assert tools == [call["tool"]] and vetoed == []


def test_a_changed_argument_must_come_from_the_words():
    # unrelated reply, the model invents a new day: still a repeat
    call = {"tool": "get_weather", "args": {"place": "Lyon", "day": "samedi"}}
    _d, tools, vetoed = _tools({"modules": [call]}, "la courbe d'apprentissage d'Excel est raide", WX)
    assert tools == [] and vetoed == ["get_weather"]
    _d, tools, _v = _tools({"modules": [{"tool": "images", "args": {"subject": "chats"}}]}, "encore", FX)
    assert tools == []  # « encore » after a rate: no pictures
