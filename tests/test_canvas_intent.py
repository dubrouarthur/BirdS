"""EditIntent (birds/canvas/intent.py): one short structured answer says what a design edit does, code does it."""

from __future__ import annotations

import json

import pytest

from birds.canvas import dsl, intent, intents, patch, turn
from birds.web import canvas_web

DECK = """---
title: Plan vélo
---
# Contexte
- 40 % des trajets font moins de 5 km
- Le vélo progresse
# Marché
- Vélos électriques
- Location
::: image query="vélo"
:::
# Planning
- T1 : étude
- T2 : pilote
- T3 : déploiement
# Conclusion
Merci.
"""
DOC = "---\ntitle: R\n---\n# Introduction\nTexte.\n# Analyse\n" + "Une longue phrase d'analyse. " * 20 + \
      "\n- a\n- b\n# Fin\nMerci.\n"  # fmt: skip


@pytest.fixture
def deck():
    return dsl.parse(DECK, "deck")


@pytest.fixture
def doc():
    return dsl.parse(DOC, "doc")


def _plan(words, d, lang="fr", decide=None):
    return turn.plan(words, {"aid": "a1", "version": 1, "doc": d, "open": True}, lang, decide=decide)


def test_the_schema_offers_only_real_ids_and_short_enums(deck):
    s = intent.schema(deck)
    assert s["properties"]["target"]["enum"] == ["", "all", "b1", "b2", "b3", "b4"]
    assert len(s["properties"]["component"]["enum"]) <= 13
    assert s["properties"]["style"]["properties"]["font"]["enum"][1:] == list(intent.tokens.SAFE_FONTS)


def test_a_restyle_changes_tokens_not_content(deck):
    p = _plan("Change les couleurs : violet #6D28D9 et police Poppins", deck)
    assert p.mode == "direct" and p.ops[0]["op"] == "style"
    new, done, failed = patch.apply_all(deck, p.ops)
    assert new["tokens"] == {"accent": "#6D28D9", "font_head": "Poppins", "font_body": "Poppins"}
    assert [b["parts"] for b in new["blocks"]] == [b["parts"] for b in deck["blocks"]]  # no word changed
    assert p.label == "Couleurs : violet #6D28D9 · police Poppins"
    assert 2 <= len(p.chips) <= 3 and any("Revenir" in c["label"] for c in p.chips)


def test_a_hex_the_words_do_not_name_is_dropped(deck):
    got, notes = intent.check({"action": "restyle", "style": {"accent": "#FF0000", "font": "Poppins"}}, deck,
                              "rends les couleurs plus modernes")  # fmt: skip
    assert got["style"] == {} and len(notes) == 2
    got, _ = intent.check({"action": "restyle", "style": {"accent": "#6d28d9"}}, deck, "en violet #6D28D9")
    assert got["style"] == {"accent": "#6D28D9"}
    got, _ = intent.check({"action": "relayout", "target": "b9", "layout": "hologram"}, deck, "x")
    assert got["target"] == "" and got["layout"] == ""
    assert intent.check({"action": "explode"}, deck, "x")[0] is None


def test_brand_colours_not_given_are_asked_never_invented(deck):
    p = _plan("Mets les couleurs de ma marque", deck)
    assert p.mode == "ask" and not p.ops
    assert p.chips[0]["label"] == "Indiquez vos couleurs (ex. #1E3A8A)"
    p = _plan("Use my brand colours", deck, "en")
    assert p.mode == "ask" and p.chips[0]["label"] == "Give your colours (e.g. #1E3A8A)"


def test_an_unknown_font_becomes_the_nearest_said(doc):
    p = _plan("Utilise la police Montserrat pour les titres", doc)
    new = patch.apply_all(doc, p.ops)[0]
    assert new["tokens"] == {"font_head": "Poppins"}
    assert "Montserrat n'est pas disponible : Poppins, la plus proche, est utilisée" in p.said


def test_a_relayout_refused_applies_the_nearest_and_offers_the_way(deck):
    p = _plan("Mets la diapo 3 en deux colonnes", deck)  # slide 3 (the cover is 1) holds a picture
    assert p.ops == [{"op": "layout", "id": "b2", "layout": "image-left"}]
    assert p.chips[0]["label"] == "Retirer l'image pour passer en deux colonnes"
    assert "ne peut pas passer en deux colonnes" in p.said and "Ajustements automatiques" in p.said
    p = _plan("Mets la diapo 2 en deux colonnes", deck)
    assert p.ops == [{"op": "layout", "id": "b1", "layout": "columns"}]


def test_doc_columns_and_back(doc):
    p = _plan("Mets la section Analyse sur deux colonnes", doc)
    new = patch.apply_all(doc, p.ops)[0]
    assert new["blocks"][1]["layout"] == "columns" and dsl.validate(new)["blocks"][1]["layout"] == "columns"
    back = patch.apply_all(new, [{"op": "layout", "id": "b2", "layout": "flow"}])[0]
    assert "layout" not in back["blocks"][1]
    p = _plan("Mets la section 3 en deux colonnes", doc)  # one short line: said, with a chip, nothing applied
    assert p.mode == "ask" and p.chips


def test_a_component_conversion_and_a_pricing_block_without_invented_prices(deck):
    p = _plan("Transforme la diapo 4 en frise", deck)
    new = patch.apply_all(deck, p.ops)[0]
    assert new["blocks"][2]["parts"][0] == {"t": "timeline", "items": [
        {"when": "T1", "what": "étude"}, {"when": "T2", "what": "pilote"}, {"when": "T3", "what": "déploiement"}]}
    p = _plan("Ajoute une section tarifs", deck)
    new = patch.apply_all(deck, p.ops)[0]
    rows = new["blocks"][-1]["parts"][0]["rows"]
    assert all(c == "[à compléter]" for r in rows[1:] for c in r[1:])
    assert p.chips[0]["label"] == "Indiquez vos tarifs"
    p = _plan("Ajoute une section tarifs : Essentiel 9 €, Pro 29 €", deck)
    new = patch.apply_all(deck, p.ops)[0]
    assert "[à compléter]" not in json.dumps(new["blocks"][-1], ensure_ascii=False)


def test_a_compound_ask_is_one_version_with_each_step(deck):
    p = _plan("violet #6D28D9, mets la diapo 2 en deux colonnes et ajoute une jauge", deck)
    assert [o["op"] for o in p.ops] == ["style", "layout", "insert"]
    assert p.label.count("·") >= 2 and "Mise en page : diapo 2 en deux colonnes" in p.label
    assert intent.steps("mets du violet et de l'or") == ["mets du violet et de l'or"]  # a colour list, one step


def test_the_theme_cycle_is_gone_and_a_vague_ask_is_asked(deck):
    assert patch.direct_ops("change le design", deck) is None
    p = _plan("change le design", deck)
    assert p.mode == "ask" and len(p.chips) == 3 and p.chips[0]["label"].startswith("Thème")
    p = _plan("passe en thème nuit", deck)
    assert p.mode == "direct" and p.ops == [{"op": "theme", "theme": "night"}]


def test_offline_airy_and_the_model_decides_when_it_answers(deck):
    p = _plan("rends le tout plus épuré", deck)
    assert p.ops == [{"op": "style", "tokens": {"density": "airy"}}]

    calls = []

    def decide(words, d):  # the model's EditIntent wins over the rules
        calls.append(words)
        return intent.Decided({"action": "restyle", "target": "all", "style": {"base": "modern"}}, "model")

    p = _plan("rends le tout plus épuré", deck, decide=decide)
    assert calls and p.ops == [{"op": "theme", "theme": "modern"}] and p.design["source"] == "model"


class _LLM:
    def __init__(self, text):
        self.text = text

    def generate(self, prompt, n, stop, deadline=None, extra=None):
        assert n == intent.MAX_TOKENS
        return {"text": self.text}


class _Tok:
    pass


@pytest.mark.parametrize("raw,source", [('"restyle","style":{"accent":"#6D28D9"}}', "model"), ("garbage", "fallback")])
def test_decide_validates_the_answer_and_falls_back_to_the_rules(deck, raw, source, monkeypatch):
    import birds.render

    monkeypatch.setattr(birds.render, "prompt", lambda tok, msgs, tools, think: "PROMPT")
    got = intent.decide(_LLM(raw), _Tok(), "violet #6D28D9", deck, mode="hybrid")
    assert got.source == source
    assert got.intent["action"] == "restyle" and got.intent["style"]["accent"] == "#6D28D9"


def test_design_hint_leaves_questions_and_other_objects_alone():
    assert intents.design_hint("Change les couleurs : violet #6D28D9", "deck")
    assert intents.design_hint("police Poppins", "doc")
    for q in ("Quelle police pour un CV ?", "c'est quoi Poppins", "Ne change pas les couleurs", "intègre une équipe",
              "Mets un rappel lundi à 9h"):  # fmt: skip
        assert not intents.design_hint(q, "deck"), q
    assert not intents.design_hint("Change les couleurs", "")  # nothing open
    assert not intents.design_hint("Change les couleurs", "sheet")


def test_the_site_gets_its_kit_pattern_and_a_restyle_rewrites_tokens_css_only():
    from birds.canvas import code as codefiles
    from birds.canvas import codekit

    page = codekit.apply_kit([dict(f) for f in codekit.template_files("landing")])
    doc = {"v": 1, "kind": "code", "title": "B", "lang": "fr", "theme": None, "blocks": [], "media": {},
           "code": codefiles.make_code(page)}  # fmt: skip
    p = _plan("Ajoute une section tarifs", doc)
    assert p.mode == "patch" and "[Composant du kit pricing]" in p.hint
    assert "[Composant du kit pricing]" in turn.turn_message(p, "Ajoute une section tarifs", "fr")
    p = _plan("Passe le site en violet #6D28D9", doc)
    new = patch.apply_all(doc, p.ops)[0]
    before = {f["name"]: f["text"] for f in codefiles.files_of(doc)}
    after = {f["name"]: f["text"] for f in codefiles.files_of(new)}
    changed = {n for n in after if after[n] != before.get(n)}
    assert changed == {"tokens.css", "index.html"} and after["index.html"].count('href="tokens.css"') == 1


def test_the_preview_gets_the_resolved_variables_and_the_chips_reach_the_answer(deck):
    new = patch.apply_all(deck, [{"op": "style", "tokens": {"accent": "#6D28D9", "font_head": "Poppins"}}])[0]
    out = canvas_web.public(new)
    assert out["look"]["vars"]["--d-accent"] == "#6d28d9" and out["look"]["fonts"] == ["Poppins"]
    assert "look" not in dsl.validate(out)  # the browser's copy comes back without it

    class R:
        canvas = {"aid": "a1", "version": 2, "doc": new, "next": [{"label": "A", "prompt": "a"}]}

    assert canvas_web.ref(R)["next"][0] == {"label": "A", "prompt": "a"}


def test_version_restore_restores_the_tokens(deck):
    v2 = patch.apply_all(deck, [{"op": "style", "tokens": {"accent": "#6D28D9"}}])[0]
    # the browser holds every version whole: « reviens à la v1 » makes v1 the newest, tokens and all
    p = turn.plan("reviens à la v1", {"aid": "a1", "version": 2, "doc": v2, "open": True,
                                       "versions": [(1, ""), (2, "Couleurs")]}, "fr")  # fmt: skip
    assert p.mode == "restore" and p.ops[0]["to"] == 1
    assert "tokens" not in dsl.validate(deck) and dsl.validate(v2)["tokens"] == {"accent": "#6D28D9"}


def test_a_restyle_is_a_new_version_never_the_same_document(doc):
    """« Change les couleurs : violet #6D28D9 et police Poppins » changes no word: the version is still new (the demo
    and run_direct answered « déjà ainsi » before turn.same_doc looked at the tokens)."""
    p = turn.plan("Change les couleurs : violet #6D28D9 et police Poppins", {"aid": "a1", "version": 1, "doc": doc},
                  "fr")  # fmt: skip
    new = patch.apply_all(p.base, p.ops)[0]
    assert new["tokens"]["accent"] == "#6D28D9" and not turn.same_doc(p.base, new)
    assert turn.same_doc(new, json.loads(json.dumps(new)))


def test_a_column_label_names_the_section(doc):
    p = turn.plan("Mets la section Analyse sur deux colonnes", {"aid": "a1", "version": 1, "doc": doc}, "fr")
    assert p.mode == "direct" and "« Analyse »" in p.said and p.chips


def test_the_demo_asks_for_the_colours_with_its_chip(doc):
    from types import SimpleNamespace

    from birds.web import canvas_demo

    p = turn.plan("Mets les couleurs de ma marque", {"aid": "a1", "version": 1, "doc": doc}, "fr")
    assert p.mode == "ask"
    got = {}
    run = SimpleNamespace(ctx=None, lang="fr", finish=lambda said, **kw: got.update(said=said, **kw))
    canvas_demo.run(run, p, "Mets les couleurs de ma marque")
    assert "couleurs" in got["said"] and got["next_steps"][0][0].startswith("Indiquez vos couleurs")


def test_training_records_pass_the_live_check_and_never_the_eval_phrasings():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import bench_design_flex as BD
    import build_tools_mix as M

    from birds.harness.router import fold

    got = M.design_intent_records(0)
    rows = got["train"] + got["eval"]
    assert len(got["train"]) > 150 and got["eval"] and {r["lang"] for r in rows} == {"fr", "en"}
    fix = Path(__file__).resolve().parent / "fixtures"
    banned = {fold(c["words"]) for name in ("design_intent_gold.json", "design_edit_cases.json")
              for c in json.loads((fix / name).read_text("utf-8"))["cases"]}  # fmt: skip
    docs = BD.docs()
    for r in rows:
        assert r["task"] == "edit_intent" and r["messages"][-1]["role"] == "assistant"
        words = r["messages"][1]["content"].rsplit("\n", 1)[-1].split(":", 1)[1].strip()
        assert fold(words) not in banned
        label = json.loads(r["messages"][-1]["content"])
        kind = "deck" if "Livrable : deck" in r["messages"][1]["content"] or "Deliverable: deck" in \
            r["messages"][1]["content"] else "doc"  # fmt: skip
        clean, notes = intent.check(label, docs[kind], words)
        assert clean is not None and not notes, (words, label, notes)
        assert {k: v for k, v in clean.items() if v not in ("", {})} == label


# ------------------------------------------------------------------ adversarial review of 03/12/2026


def test_ask_chips_write_the_start_of_a_message_never_a_value_the_person_did_not_give(deck):
    # a sent chip « Mes tarifs : Essentiel 9 €, Pro 29 €, Équipe 79 € » filled those prices in as the person's own
    p = _plan("Ajoute une section tarifs", deck)
    ask = p.chips[0]
    assert ask["kind"] == "fill" and ask["prompt"] == "Mes tarifs : " and not any(ch.isdigit() for ch in ask["prompt"])
    for words, lang in (("Mets les couleurs de ma marque", "fr"), ("Use my brand colours", "en")):
        c = _plan(words, deck, lang).chips[0]
        assert c["kind"] == "fill" and "#" not in c["prompt"]
    assert all("kind" not in c for c in _plan("Change les couleurs : violet #6D28D9", deck).chips)


def test_the_demo_keeps_the_fill_kind_of_a_chip(doc):
    from types import SimpleNamespace

    from birds.web import canvas_demo

    p = turn.plan("Mets les couleurs de ma marque", {"aid": "a1", "version": 1, "doc": doc}, "fr")
    got = {}
    run = SimpleNamespace(ctx=None, lang="fr", finish=lambda said, **kw: got.update(said=said, **kw))
    canvas_demo.run(run, p, "Mets les couleurs de ma marque")
    assert got["next_steps"][0][2] == "fill"


def test_a_kit_pattern_is_shown_to_the_model_without_its_sample_figures():
    code = {"kind": "code", "title": "Site", "code": {"files": [{"name": "index.html", "lang": "html",
                                                                  "text": "<!doctype html><title>x</title>"}]}}
    for words in ("Ajoute une section tarifs", "Ajoute des chiffres clés", "Ajoute une frise"):
        hint = intent.site_hint(words, code, "fr")
        shown = hint.split("```html", 1)[1]
        assert "[à compléter]" in shown and not any(x in shown for x in ("9 €", "19 €", "18 300", "8,9 %", "2019"))
    from birds.canvas import codekit

    assert "France" not in intent.blank_figures(codekit.PATTERNS["data-table"]["code"])


@pytest.mark.parametrize("words,lang", [
    ("Ajoute un paragraphe sur nos couleurs de marque", "fr"), ("Add a paragraph about our brand colours", "en"),
    ("Rends la conclusion plus compacte", "fr"), ("Rends le document plus épuré en supprimant les répétitions", "fr"),
    ("Change le thème de la conclusion : parle d'avenir", "fr"), ("Change the theme of the intro to sustainability", "en"),
    ("Mets le vin rouge et le vin blanc en comparaison", "fr"), ("Change le style d'écriture, plus formel", "fr"),
    ("Ajoute les tarifs de la concurrence dans la conclusion", "fr"),
])  # fmt: skip
def test_content_asks_with_design_words_are_left_to_the_rewrite(words, lang):
    d = dsl.parse("---\ntitle: R\n---\n# Introduction\nTexte.\n# Constats\n- a\n- b\n# Conclusion\nMerci.\n", "doc")
    p = _plan(words, d, lang)
    assert p is None or p.mode == "patch" and not p.ops


def test_a_compound_ask_keeps_every_step_and_reads_numbers_as_shown(deck):
    p = _plan("Supprime la diapo 3 et mets la diapo 5 en deux colonnes", deck)  # « diapo 5 » as the person sees it
    assert p.ops == [{"op": "delete", "id": "b2"}, {"op": "layout", "id": "b4", "layout": "columns"}]
    assert p.label.startswith("Diapositive 3 « Marché » supprimée")
    p = _plan("Use purple #6D28D9 and swap slides 2 and 4", deck, "en")
    assert [o["op"] for o in p.ops] == ["style", "swap"] and p.label.startswith("Colours: purple #6D28D9")
    p = _plan("Mets les couleurs violet #6D28D9 puis retire l'image de la diapo 3", deck)  # crashed (said shadowed)
    assert [o["op"] for o in p.ops][0] == "style" and len(p.ops) == 2


def test_a_rename_takes_the_persons_words_and_a_named_colour_beats_the_models_own(deck):
    assert intent.apply({"action": "rename", "target": "b2", "what": "Résultats 2025"}, deck, "Renomme la diapo 2").ops == []
    got, _ = intent.check({"action": "restyle", "style": {"accent": "#7C3AED"}}, deck, "Mets du violet partout")
    assert got["style"] == {"accent": "#6D28D9"}
