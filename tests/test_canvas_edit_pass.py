"""The canvas edit pass of 2 December 2026: « Demander à Bird » on one block (✦), follow-up edits named in the chat,
typed undo, moves, translations and no-op versions. Driven through the demo backend (the real plan, patch and
reply code; the model's text scripted) and the parsers with fake model answers."""

from __future__ import annotations

import json

import pytest

from birds.canvas import dsl, intents, patch, turn


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from birds.web.backends import DemoBackend
    from birds.web.server import create_app
    from birds.web.settings import Settings

    app = create_app(Settings(rate_limit=0), demo=DemoBackend(delay=0))
    with TestClient(app) as c:
        yield c


def _events(c, words: str, canvas: dict | None = None, lang: str = "fr") -> list[dict]:
    body = {"messages": [{"role": "user", "content": words}], "lang": lang}
    if canvas is not None:
        body["canvas"] = canvas
    r = c.post("/api/chat", headers={"X-Bird-Mode": "demo"}, json=body)
    return [json.loads(ln[5:]) for ln in r.text.splitlines() if ln.startswith("data:") and ln[5:].strip().startswith("{")]


def _final(evs: list[dict]) -> dict | None:
    return next((e for e in reversed(evs) if e.get("type") == "canvas" and e.get("phase") == "final"), None)


def _answer(evs: list[dict]) -> str:
    return next((e["content"] for e in reversed(evs) if e.get("type") == "answer"), "")


def _deck(c, lang: str = "fr") -> dict:
    words = "Fais une présentation sur le vélo en ville" if lang == "fr" else "Make a presentation about cycling in the city"
    ev = _final(_events(c, words, lang=lang))
    assert ev is not None
    return ev["doc"]


def _doc(c, lang: str = "fr") -> dict:
    words = "Rédige un rapport sur le vélo en ville" if lang == "fr" else "Write a report about cycling in the city"
    ev = _final(_events(c, words, lang=lang))
    assert ev is not None
    return ev["doc"]


def _canvas(doc: dict, target: str | None = None, version: int = 1, **kw) -> dict:
    out = {"aid": "a" + "1" * 12, "version": version, "doc": doc, "open": True, **kw}
    if target:
        out["target"] = target
    return out


def _titles(doc: dict) -> list[str]:
    return [b.get("title") for b in doc["blocks"]]


# ------------------------------------------------------------------ ✦ on a slide: « en 3 blocs »


@pytest.mark.parametrize("lang,words", [("fr", "Mets cette diapo en 3 blocs"), ("en", "Structure in 3 blocks")])
def test_ask_in_three_blocks_keeps_the_deck_size_and_makes_cards(client, lang, words):
    deck = _deck(client, lang)
    n = len(deck["blocks"])
    evs = _events(client, words, _canvas(deck, "b2"), lang)
    doc = _final(evs)["doc"]
    assert len(doc["blocks"]) == n  # never 2N-1 slides
    b2 = doc["blocks"][1]
    assert b2["title"] == deck["blocks"][1]["title"]  # the slide is not overwritten by the agenda
    cards = next(p for p in b2["parts"] if p["t"] == "cards")
    assert len(cards["items"]) == 3 and all(i["title"] and i["text"] for i in cards["items"])
    said = _answer(evs)
    assert ("3 blocs" in said) if lang == "fr" else ("3 cards" in said)
    assert "Nouvelle version" not in said and "New version" not in said


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_three_blocks_on_a_slide_without_a_list_never_crashes(client, lang):
    deck = _deck(client, lang)
    evs = _events(client, "Put this slide in 3 blocks" if lang == "en" else "Structure en 3 blocs",
                  _canvas(deck, "b4"), lang)  # fmt: skip
    assert not any(e.get("type") == "error" for e in evs)
    assert _final(evs) is None and _answer(evs)


def test_live_target_answer_with_three_headings_folds_into_cards():
    deck = dsl.parse("# [b1] Sommaire\n- a\n- b\n# [b2] Contexte\n- x\n- y\n- z\n# [b3] Fin\n- c\n", "deck")
    ops, how = patch.parse_patch("# Pourquoi\nLe vélo gagne.\n# Observé\nPlus de trajets.\n# À décider\nLes pistes.\n",
                                 deck, "Mets cette diapo en 3 blocs", target="b2")  # fmt: skip
    doc = patch.apply_all(deck, ops)[0]
    assert how == "target" and len(doc["blocks"]) == 3
    b2 = doc["blocks"][1]
    assert b2["title"] == "Contexte"
    assert [i["title"] for i in b2["parts"][-1]["items"]] == ["Pourquoi", "Observé", "À décider"]


# ------------------------------------------------------------------ ✦ with a theme, a structural ask


@pytest.mark.parametrize("lang,words,target,theme", [
    ("fr", "Passe au thème Nuit", "b3", "night"), ("fr", "Mets un thème plus sombre", "b2", "night"),
    ("en", "Switch to the Forest theme", "b2", "forest")])  # fmt: skip
def test_ask_with_a_theme_changes_the_theme(client, lang, words, target, theme):
    deck = _deck(client, lang)
    evs = _events(client, words, _canvas(deck, target), lang)
    doc = _final(evs)["doc"]
    assert doc["theme"] == theme
    assert [b["parts"] for b in doc["blocks"]] == [b["parts"] for b in deck["blocks"]]


def test_live_target_operation_lines_are_operations_never_slide_text():
    deck = dsl.parse("# [b1] A\n- a\n# [b2] B\n- b\n", "deck")
    ops, _ = patch.parse_patch("@theme night\n", deck, "Passe au thème nuit", target="b2")
    doc = patch.apply_all(deck, ops)[0]
    assert doc["theme"] == "night" and doc["blocks"][1]["parts"] == deck["blocks"][1]["parts"]
    ops, _ = patch.parse_patch("# [b2] B\n- b\n@theme night\n", deck, "Passe au thème nuit", target="b2")
    doc = patch.apply_all(deck, ops)[0]
    assert "@theme" not in json.dumps(doc) and doc["theme"] == "night"
    ops, _ = patch.parse_patch("@delete b2\n", deck, "supprime cette diapo", target="b2")
    assert [b["id"] for b in patch.apply_all(deck, ops)[0]["blocks"]] == ["b1"]


@pytest.mark.parametrize("lang,words,target,check", [
    ("fr", "Supprime cette diapo", "b4", lambda d, base: len(d["blocks"]) == len(base["blocks"]) - 1
     and "b4" not in [b["id"] for b in d["blocks"]]),
    ("fr", "Déplace cette diapo à la fin", "b4", lambda d, base: d["blocks"][-1]["id"] == "b4"),
    ("en", "Delete this slide", "b2", lambda d, base: "b2" not in [b["id"] for b in d["blocks"]]),
])  # fmt: skip
def test_structural_asks_from_a_slide_are_applied(client, lang, words, target, check):
    deck = _deck(client, lang)
    evs = _events(client, words, _canvas(deck, target), lang)
    doc = _final(evs)["doc"]
    assert check(doc, deck)


@pytest.mark.parametrize("lang,words", [("fr", "Supprime cette section"), ("en", "Delete this section")])
def test_delete_from_a_section_rework_deletes_it_never_two_variants(client, lang, words):
    doc = _doc(client, lang)
    sec = doc["blocks"][1]
    evs = _events(client, words, _canvas(doc, sec["id"], variants=2), lang)
    assert not any(e.get("phase") == "variants" for e in evs)
    new = _final(evs)["doc"]
    assert sec["id"] not in [b["id"] for b in new["blocks"]]


def test_direct_ops_resolve_this_slide_to_the_target_only():
    deck = dsl.parse("# [b1] A\n- a\n# [b2] B\n- b\n# [b3] C\n- c\n", "deck")
    assert patch.direct_ops("Supprime cette diapo", deck, "b2") == ([{"op": "delete", "id": "b2"}], "delete")
    # a number said is another block, as shown (the cover is slide 1: « la diapo 4 » is the third block)
    assert patch.direct_ops("Supprime la diapo 4", deck, "b2") == ([{"op": "delete", "id": "b3"}], "delete")
    assert patch.direct_ops("Supprime cette diapo", deck) is None  # no target: the model's turn
    assert patch.direct_ops("Raccourcis", deck, "b2") is None
    assert patch.direct_ops("Mets le titre en gras", deck, "b2") is None  # never a retitle to « gras »


# ------------------------------------------------------------------ the chip « Mets le contexte en 3 blocs »


@pytest.mark.parametrize("words", ["Mets la diapositive Contexte en trois blocs visuels.",
                                   "Put the Context slide in three visual blocks."])  # fmt: skip
def test_visual_blocks_is_layout_never_pictures(words):
    deck = dsl.parse("# [b1] Sommaire\n- a\n# [b2] Contexte\n- x\n- y\n- z\n", "deck")
    assert patch.direct_ops(words, deck) is None


def test_chip_three_blocks_puts_context_in_cards_fr(client):
    deck = _deck(client, "fr")
    evs = _events(client, "Mets la diapositive Contexte en trois blocs visuels.", _canvas(deck), "fr")
    doc = _final(evs)["doc"]
    ctx = next(b for b in doc["blocks"] if b["title"] == "Contexte")
    assert any(p["t"] == "cards" for p in ctx["parts"])


# ------------------------------------------------------------------ layout, alt text and caption kept


def test_a_targeted_rewrite_keeps_the_layout_picked():
    deck = dsl.parse("# [b1] A\n- a\n# [b2] Contexte\n- x\n- y\n::: image query=\"vélo\"\n:::\n", "deck")
    deck["blocks"][1]["layout"] = "section"
    ops, _ = patch.parse_patch("# Contexte\n- x\n", deck, "Reformule ce texte", target="b2")
    assert patch.apply_all(deck, ops)[0]["blocks"][1]["layout"] == "section"
    ops, _ = patch.parse_patch("# Contexte {image-right}\n- x\n", deck, "Reformule", target="b2")
    assert patch.apply_all(deck, ops)[0]["blocks"][1]["layout"] == "image-right"


def test_alt_text_and_caption_survive_a_targeted_rewrite():
    b = {"id": "b2", "title": "Constats", "parts": [{"t": "image", "query": "Le vélo en ville", "alt": "Un cycliste",
                                                       "caption": "Illustration de l'exemple"}]}  # fmt: skip
    text = dsl.block_dsl(b)
    back = dsl.parse(text, "doc")["blocks"][0]["parts"][0]
    assert back["alt"] == "Un cycliste" and back["caption"] == "Illustration de l'exemple"
    doc = {"kind": "doc", "blocks": [dict(b, parts=[dict(b["parts"][0], media="m1")])], "_next": 3}
    ops, _ = patch.parse_patch('# Constats\n::: image query="Le vélo en ville"\n:::\n', doc, "Raccourcis", target="b2")
    img = patch.apply_all(doc, ops)[0]["blocks"][0]["parts"][0]
    assert img["alt"] == "Un cycliste" and img["caption"] == "Illustration de l'exemple" and img["media"] == "m1"


# ------------------------------------------------------------------ what changed, named


def test_a_patch_names_the_slide_added(client):
    deck = _deck(client, "fr")
    evs = _events(client, "ajoute une diapo sur le financement", _canvas(deck), "fr")
    fin = _final(evs)
    said = _answer(evs)
    assert "ajoutée" in said and "Nouvelle version de la présentation" not in said
    assert "ajoutée" in fin["label"]


@pytest.mark.parametrize("lang,words,expect", [
    ("fr", "mets la diapo 5 au début", "déplacée en 2e position"),  # the cover stays slide 1
    ("fr", "duplique la diapo 2", "dupliquée (nouvelle diapositive 3)"),
    ("fr", "inverse les diapos 2 et 3", "Diapositives 2 et 3 inversées"),
    ("fr", "renomme la diapo 2 en Enjeux", "→ « Enjeux »"),
    ("en", "swap slides 2 and 3", "Slides 2 and 3 swapped"),
    ("en", "move slide 5 to the start", "moved to 2nd position"),
])  # fmt: skip
def test_direct_edits_name_what_they_did(lang, words, expect):
    deck = dsl.parse("# A\n- a\n# B\n- b\n# C\n- c\n# D\n- d\n# E\n- e\n", "deck", lang)
    p = turn.plan(words, _canvas(deck), lang)
    assert p.mode == "direct" and expect in p.said and p.label and "C'est" not in p.label


def test_describe_change_names_a_shortened_section_and_a_translation():
    base = dsl.parse("# Intro\n- a\n# Objectifs\n- un point assez long\n- deux points longs\n- trois points\n", "doc")
    new = dsl.clone(base)
    new["blocks"][1]["parts"][0]["items"] = ["un point"]
    said, label = turn.describe_change(base, new, "fr")
    assert said.startswith("Section 2 « Objectifs » raccourcie (3 → 1 point)") and label
    en = dsl.clone(base)
    en["lang"] = "en"
    assert "traduit en anglais" in turn.describe_change(base, en, "fr")[0]


# ------------------------------------------------------------------ no version identical to its base


def test_a_noop_patch_makes_no_version(client):
    deck = _deck(client, "fr")
    p = turn.Plan("patch", "deck", "a" + "1" * 12, deck, 1, "b3")
    doc = patch.apply_all(deck, [{"op": "replace", "id": "b3", "block": dsl.clone(deck["blocks"][2])}])[0]
    assert turn.settle_patch(p, doc, "reformule", "fr") is None
    deck2 = dict(deck, theme="night")
    evs = _events(client, "Passe au thème Nuit", _canvas(deck2), "fr")
    assert _final(evs) is None and "rien à changer" in _answer(evs)


# ------------------------------------------------------------------ typed undo and restore


@pytest.mark.parametrize("words,to", [("annule", 2), ("reviens à la version précédente", 2), ("reviens à la v1", 1),
                                      ("undo", 2), ("go back to version 1", 1), ("restaure la version d'avant", 2)])
def test_restore_asks(words, to):
    assert intents.restore_ask(words, [(1, "Création"), (2, "Thème Nuit"), (3, "x")], 3) == to


@pytest.mark.parametrize("words", ["annule la réunion de demain", "reviens à la ligne", "undo the merge in git please"])
def test_restore_never_on_other_words(words):
    assert intents.restore_ask(words, [(1, "a"), (2, "b")], 2) is None


def test_undo_emits_a_restore_and_names_the_version(client):
    deck = _deck(client, "fr")
    cv = _canvas(deck, version=3, versions=[{"n": 1, "label": "Création"}, {"n": 2, "label": "Thème Nuit"},
                                            {"n": 3, "label": "Diapositive 2 supprimée"}])  # fmt: skip
    evs = _events(client, "reviens à la version précédente", cv, "fr")
    ev = next(e for e in evs if e.get("phase") == "restore")
    assert ev["to"] == 2
    assert "Version 2 restaurée (« Thème Nuit »)" in _answer(evs)
    evs = _events(client, "undo", cv, "en")
    assert "Version 2 restored" in _answer(evs)


def test_undo_from_an_older_version_numbers_the_copy_after_the_newest():
    # v2 of 4 is shown: « annule » restores v1, and the browser numbers the copy v5 (after its newest), never v3
    deck = dsl.parse("# A\n- a\n# B\n- b\n", "deck", "fr")
    cv = _canvas(deck, version=2, versions=[{"n": k, "label": ""} for k in (1, 2, 3, 4)])
    from birds.web.canvas_web import canvas_in

    p = turn.plan("annule", canvas_in(cv), "fr")
    assert p.mode == "restore" and p.ops[0] == {"op": "restore", "to": 1, "next": 5}


# ------------------------------------------------------------------ moves


@pytest.mark.parametrize("words,ops", [
    # numbered as shown: the cover is slide 1, so slide 3 is the second block (b2)
    ("déplace la 3 après la 5", [{"op": "move", "id": "b2", "after": "b4"}]),
    ("déplace la diapo 3 après la 5", [{"op": "move", "id": "b2", "after": "b4"}]),
    ("inverse la 2 et la 3", [{"op": "swap", "id": "b1", "other": "b2"}]),
    ("déplace la diapo 3 en position 5", [{"op": "move", "id": "b2", "after": "b4"}]),
    ("move slide 2 to position 1", [{"op": "move", "id": "b1", "after": "start"}]),  # the cover stays first
])  # fmt: skip
def test_move_phrasings(words, ops):
    deck = dsl.parse("".join(f"# T{i}\n- x{i}\n" for i in range(1, 8)), "deck")
    assert patch.direct_ops(words, deck) == (ops, ops[0]["op"])
    assert patch.named_target(words, deck) is None


def test_the_patch_spec_lists_move_and_subtitle():
    for lg in ("fr", "en"):
        assert "@move" in turn.PATCH[lg] and "@subtitle" in turn.PATCH[lg]
    deck = dsl.parse("# [b1] A\n- a\n# [b2] B\n- b\n", "deck")
    ops, _ = patch.parse_patch("@subtitle Demo example\n@move b1 after b2\n", deck, "move and subtitle")
    out = patch.apply_all(deck, ops)[0]
    assert out["subtitle"] == "Demo example" and [b["id"] for b in out["blocks"]] == ["b2", "b1"]


# ------------------------------------------------------------------ translation


def test_a_translation_sets_the_language_and_says_so():
    base = dsl.parse("# Contexte\n- a\n", "deck", "fr")
    new = dsl.clone(base)
    new["blocks"][0]["title"] = "Context"
    p = turn.Plan("patch", "deck", "a" + "1" * 12, base, 1)
    said, label = turn.settle_patch(p, new, "traduis en anglais", "fr")
    assert new["lang"] == "en" and "traduite en anglais" in said and label == "Traduction en anglais"
    assert intents.translate_to("translate it into French") == "fr"
    assert intents.translate_to("traduis en espagnol") is None


@pytest.mark.parametrize("target", [None, "b2"])
def test_a_partial_translation_keeps_the_language_and_claims_no_translation(target):
    # « réécris la conclusion en anglais », or ✦ « traduis en anglais » on one slide: one block is in English, the
    # deck is still French (its exports, its dates); the chat never says « Présentation traduite »
    base = dsl.parse("# Contexte\n- a\n# Conclusion\n- b\n# Suite\n- c\n", "deck", "fr")
    new = dsl.clone(base)
    new["blocks"][1]["title"], new["blocks"][1]["parts"][0]["items"] = "Conclusion (EN)", ["b in English"]
    p = turn.Plan("patch", "deck", "a" + "1" * 12, base, 1, target)
    said, _ = turn.settle_patch(p, new, "réécris la conclusion en anglais", "fr")
    assert (new.get("lang") or "fr") == "fr" and "traduite" not in said and "Diapositive 3" in said


def test_a_translation_asked_from_a_slide_in_the_demo_never_flips_the_deck(client):
    deck = _deck(client)
    evs = _events(client, "Traduis en anglais", _canvas(deck, "b2"))
    f = _final(evs)
    assert f is None or (f["doc"].get("lang") or "fr") == "fr"
    assert "traduite" not in _answer(evs)


# ------------------------------------------------------------------ demo chips fit the current version


def _chips(evs: list[dict]) -> list[str]:
    return [i["prompt"] for e in evs if e.get("type") == "suggestions" for i in e.get("items") or []]


def test_demo_chips_never_point_at_a_slide_that_is_gone(client):
    deck = _deck(client, "fr")
    evs = _events(client, "supprime les diapositives 2 à 4", _canvas(deck), "fr")
    chips = _chips(evs)
    assert chips and not any("Contexte" in c for c in chips) and len(chips) >= 2


def test_demo_chips_never_repeat_the_edit_just_made():
    from birds.harness import nextsteps

    doc = {"kind": "doc", "theme": "corporate", "blocks": [{"id": "b1", "title": "Intro", "parts": []}]}
    chips = [c["prompt"] for c in nextsteps.demo("doc", "fr", doc, "raccourcis la partie 2")]
    assert len(chips) >= 2 and not any("Raccourcis" in c for c in chips)
    deck = {"kind": "deck", "theme": "night", "blocks": [{"id": "b2", "title": "Contexte",
                                                          "parts": [{"t": "cards", "items": []}]}]}  # fmt: skip
    chips = [c["prompt"] for c in nextsteps.demo("deck", "fr", deck, "Mets cette diapo en 3 blocs")]
    assert not any("blocs" in c or "Nuit" in c for c in chips) and len(chips) >= 2
