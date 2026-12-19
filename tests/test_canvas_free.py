"""The free canvas of a larger model (birds/canvas/free.py, birds/canvas/grid.py, docs/CANVAS.md § 20): documents
with free structure, sidebars, exercises, columns, their own pages and style; decks composed on a grid, with speaker
notes and their own theme variation. Every deliverable stays valid (dsl.validate), exported faithfully (.docx,
.pptx: the same plan as the preview) and the 4B path byte-identical (its prompts, schemas and budgets)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from birds.canvas import deck_pptx, docx_out, dsl, free, grid, layouts, progressive, tokens, turn

ROOT = Path(__file__).resolve().parents[1]
GRID_FIXTURE = json.loads((ROOT / "tests" / "fixtures" / "canvas_grid.json").read_text("utf-8"))

DECK = """---
title: Livraison à vélo
subtitle: Levée de fonds
image: bike courier city
accent: #FFD500
police-titres: Poppins
---
# Un marché qui double {grid}
::: text at="1,1,7,6"
## Pourquoi maintenant
- Les centres-villes ferment aux camionnettes
- Les commerçants veulent livrer en une heure
:::
::: kpi at="8,1,5,3" fill=soft
1,2 M€ | Chiffre d'affaires 2025
:::
::: image at="8,4,5,3" query="cargo bike delivery"
:::
Notes : On ouvre sur le marché, puis le chiffre.

# Le plan
- Trois villes en 2026
- Dix en 2028
Notes : Le calendrier.

# Exercice
::: exercise title="Calcul"
Calculez la marge.
- sur une livraison
Corrigé : 2,10 € par course
:::
"""

DOC = """---
title: Formation Excel
template: procedure
garde: oui
sommaire: oui
numerotation: non
accent: #0F766E
police-texte: Source Serif 4
---
# Introduction
Un paragraphe d'introduction.
::: aside title="Le saviez-vous ?"
Le premier tableur grand public date de 1979.
- VisiCalc
:::
# Exercices {columns}
### Niveau 1
::: exercise title="Somme"
Calculez la somme.
- colonne A
- colonne B
Corrigé : =SOMME(A:A)
:::
"""


def _free_doc(text: str, kind: str, free_on: bool = True) -> tuple[dict, list[str]]:
    repairs: list[str] = []
    doc = dsl.parse(text, kind, "fr", repairs, free=free_on)
    turn.finish_doc(doc, kind, "fais une présentation", "fr", repairs, free=free_on)
    return dsl.validate(doc), repairs


# ------------------------------------------------------------------ the 4B path is untouched


def test_the_4b_prompts_schemas_and_budgets_are_byte_identical():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import canvas_4b_fingerprint as fp
    finally:
        sys.path.pop(0)
    found = fp.items()
    assert fp.digest(found) == fp.BASELINE
    # Keep the older invariant independently. Check the exact published advice first, then
    # prove that every other byte still matches the previous production baseline.
    advice = ("\n(Optional presentation approach, subject to the supplied evidence and instructions. "
              "Show a user’s problem, then the product in use. Keep demonstrated outcomes separate from assumptions.)")
    key = "render.turn_message.deck.en.Make a 10-sl"
    assert found[key].endswith(advice)
    assert fp.digest({**found, key: found[key].removesuffix(advice)}) == fp.PRE_DIRECTION_BASELINE


def test_enabled_from_capabilities_never_the_name(monkeypatch):
    from birds.harness import models

    monkeypatch.delenv(free.FLAG, raising=False)
    assert free.enabled(spec=models.BIRD_35B)
    assert not free.enabled(spec=models.BIRD_S_4B)
    assert not free.enabled()  # a client without a model spec: the 4B's
    assert free.answer_tokens(spec=models.BIRD_35B) == min(free.FREE_ANSWER_TOKENS, models.BIRD_35B.max_tokens)
    monkeypatch.setenv(free.FLAG, "0")
    assert not free.enabled(spec=models.BIRD_35B)
    monkeypatch.setenv(free.FLAG, "1")
    assert free.enabled(spec=models.BIRD_S_4B)


def test_turn_message_and_budget_switch_only_for_a_free_plan():
    p4 = turn.Plan(mode="create", kind="deck", aid="a1")
    p35 = turn.Plan(mode="create", kind="deck", aid="a1", free=True, free_tokens=8192)
    assert turn.turn_message(p4, "x", "fr").endswith(turn.SPEC["deck"]["fr"])
    assert "{grid}" in turn.turn_message(p35, "x", "fr")
    assert turn.answer_tokens(p4) == turn.CANVAS_MAX_TOKENS
    assert turn.answer_tokens(p35) == 8192
    for kind in ("deck", "doc"):
        for lang in ("fr", "en"):
            assert free.spec_text(kind, lang).startswith("[Canevas libre]" if lang == "fr" else "[Free canvas]")


def test_progressive_free_plan_and_writing():
    words = "Rédige un rapport de 20 pages sur la rénovation des écoles"
    assert progressive.bounds("doc", words) == (min(progressive.MAX_COUNT, 21), progressive.MAX_COUNT)
    assert progressive.bounds("doc", words, free=True) == (20, 24)
    assert progressive.bounds("deck", "un pitch deck", free=True) == free.FREE_BOUNDS["deck"]
    sch = progressive.schema("deck", "x", free=True)
    assert "grid" in sch["properties"]["slides"]["items"]["properties"]["layout"]["enum"]
    assert "style" in sch["properties"]
    assert "pages" in progressive.schema("doc", "x", free=True)["properties"]
    raw = json.dumps({"title": "T", "audience": "A", "message": "M", "style": {"accent": "#0F766E"},
                      "slides": [{"title": f"S{i}", "intent": "i", "layout": "grid" if i == 1 else "bullets",
                                  "visual": "none", "data": "none"} for i in range(9)]})  # fmt: skip
    o = progressive.parse_outline(raw, "deck", "un pitch", "fr", [], free=True)
    assert o is not None and o.items[1].layout == "grid" and o.style == {"accent": "#0F766E"}
    o4 = progressive.parse_outline(raw, "deck", "un pitch", "fr", [])
    assert o4 is not None and o4.items[1].layout == "" and o4.style == {}
    msg = progressive.write_message(o, 1, "un pitch", "fr", progressive.Gathered(), free=True)
    assert "{grid}" in msg and "Notes" in msg
    text = '# S1 {grid}\n::: text at="1,1,12,6"\n- un point\n:::\nNotes : bonjour'
    b = progressive.read_block(text, o, 1, "fr", [], free=True)
    assert b["layout"] == "grid" and b["notes"] == "bonjour" and b["parts"][0]["box"] == [1, 1, 12, 6]
    assert progressive.read_block(text, o4, 1, "fr", [])["notes"] == ""


# ------------------------------------------------------------------ the format


def test_parse_reads_boxes_fills_free_parts_style_and_pages():
    repairs: list[str] = []
    doc = dsl.parse(DECK, "deck", "fr", repairs, free=True)
    b = doc["blocks"][0]
    assert b["layout"] == "grid"
    assert [p.get("box") for p in b["parts"]] == [[1, 1, 7, 6], [1, 1, 7, 6], [8, 1, 5, 3], [8, 4, 5, 3]]
    assert b["parts"][2]["fill"] == "soft"
    assert doc["_style"] == {"accent": "#FFD500", "font_head": "Poppins"}
    ex = doc["blocks"][2]["parts"][0]
    assert ex == {"t": "exercise", "title": "Calcul", "text": "Calculez la marge.", "items": ["sur une livraison"],
                  "answer": "2,10 € par course"}  # fmt: skip
    d = dsl.parse(DOC, "doc", "fr", free=True)
    assert d["_pages"] == {"title_page": "oui", "toc": "oui", "numbered": "non"}
    assert d["blocks"][0]["parts"][1]["t"] == "aside"


def test_round_trip_through_the_text_format_keeps_boxes_and_free_parts():
    deck, _ = _free_doc(DECK, "deck")
    again = dsl.validate(dsl.parse(dsl.to_dsl(deck), "deck", free=True))
    assert [b["parts"] for b in again["blocks"]] == [b["parts"] for b in deck["blocks"]]
    doc, _ = _free_doc(DOC, "doc")
    again = dsl.validate(dsl.parse(dsl.to_dsl(doc), "doc", free=True))
    assert [b["parts"] for b in again["blocks"]] == [b["parts"] for b in doc["blocks"]]


def test_validate_drops_malformed_boxes_and_unknown_fills():
    doc = dsl.empty("deck")
    doc["blocks"] = [{"id": "b1", "title": "T", "layout": "grid", "parts": [
        {"t": "text", "text": "a", "box": [0, 1, 2, 2]}, {"t": "text", "text": "b", "box": [1, 1, 2, 2], "fill": "red"},
        {"t": "text", "text": "c", "box": "1,1,2,2"}]}]  # fmt: skip
    out = dsl.validate(doc)["blocks"][0]["parts"]
    assert "box" not in out[0] and out[1]["box"] == [1, 1, 2, 2] and "fill" not in out[1] and "box" not in out[2]


# ------------------------------------------------------------------ decks


def test_a_free_deck_keeps_its_grid_slide_style_notes_and_turns_an_exercise_into_slide_parts():
    deck, repairs = _free_doc(DECK, "deck")
    assert layouts.pick(deck["blocks"][0], 0, 3) == "grid"
    assert deck["tokens"]["font_head"] == "Poppins"
    assert any("assombri" in r for r in repairs)  # #FFD500 is too light for text: clamped and said
    pal, clamps = tokens.of_doc(deck)
    assert clamps and tokens.contrast(pal.deck["accent"], pal.deck["bg"]) >= 4.5
    assert [b["notes"] for b in deck["blocks"]][:2] == ["On ouvre sur le marché, puis le chiffre.", "Le calendrier."]
    ex = deck["blocks"][2]
    assert [p["t"] for p in ex["parts"]] == ["heading", "text", "list"] and "Corrigé : 2,10 €" in ex["notes"]


def test_the_4b_path_strips_boxes_and_style():
    deck, _ = _free_doc(DECK, "deck", free_on=False)
    assert "tokens" not in deck
    assert all("box" not in p for b in deck["blocks"] for p in b["parts"])
    assert layouts.pick(deck["blocks"][0], 0, 3) != "grid"


@pytest.mark.parametrize("bad,why", [
    ([[1, 1, 7, 6], [6, 1, 5, 3]], "overlap"),
    ([[1, 1, 7, 6], None], "without a box"),
    ([[1, 1, 2, 1], [8, 1, 5, 3]], "overflows"),
])  # fmt: skip
def test_a_grid_that_fails_the_check_falls_back_to_a_fixed_layout(bad, why):
    b = {"id": "b1", "title": "T", "layout": "grid", "parts": [
        {"t": "list", "items": ["un point assez long pour remplir une petite case " * 3] * 4, "ordered": False},
        {"t": "kpi", "items": [{"value": "12 %", "label": "part", "delta": ""}]}]}  # fmt: skip
    for p, bx in zip(b["parts"], bad, strict=True):
        if bx:
            p["box"] = bx
    assert any(why in w for w in grid.check(b))
    repairs: list[str] = []
    assert not grid.settle(b, deck_pptx.PALETTES["corporate"], repairs)
    assert "layout" not in b and not any("box" in p for p in b["parts"]) and repairs
    assert layouts.pick(b, 0, 2) in layouts.CATALOGUE


def test_a_fill_that_cannot_read_is_refused():
    pal = dict(deck_pptx.PALETTES["corporate"])
    pal["accent"] = "777777"  # neither white, the paper nor near-black reads at 4.5:1 on it
    pal["ink"] = "777777"
    b = {"title": "T", "layout": "grid", "parts": [{"t": "text", "text": "x", "box": [1, 1, 6, 3], "fill": "accent"}]}
    assert any("reads" in w for w in grid.check(b, pal))


def test_the_pptx_draws_the_grid_cells_where_the_plan_puts_them():
    from pptx import Presentation

    deck, _ = _free_doc(DECK, "deck")
    buf = io.BytesIO()
    st = deck_pptx.build(buf, deck, [])
    assert st["layouts"][1] == "grid"
    prs = Presentation(io.BytesIO(buf.getvalue()))
    s = prs.slides[1]
    plan = grid.plan(deck["blocks"][0], st["palette"])
    filled = plan[1]
    x, y, w, h = (int(v * deck_pptx.IN) for v in filled["rect"])
    shapes = [sh for sh in s.shapes if sh.left == x and sh.top == y and sh.width == w and sh.height == h]
    assert shapes, "the soft fill of the key-figure cell at its rectangle"
    texts = " ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame).replace("\u00a0", " ")
    assert "Pourquoi maintenant" in texts and "1,2 M€" in texts
    assert prs.slides[1].notes_slide.notes_text_frame.text.startswith("On ouvre sur le marché")
    assert "Corrigé" in prs.slides[3].notes_slide.notes_text_frame.text


# ------------------------------------------------------------------ documents


def test_a_free_document_keeps_its_pages_style_columns_sidebar_and_exercise():
    doc, _ = _free_doc(DOC, "doc")
    assert doc["pages"] == {"cover": True, "toc": False, "numbered": False} or doc["pages"]["numbered"] is False
    lk = docx_out.look(doc)
    assert lk["numbered"] is False and lk["cover"] is True
    assert doc["tokens"]["font_body"] == "Source Serif 4"
    assert doc["blocks"][1].get("layout") == "columns"
    plan = docx_out.outline(doc)
    assert [x["k"] for x in plan if x["k"] in ("aside", "exercise")] == ["aside", "exercise"]
    assert next(x for x in plan if x["k"] == "exercise")["n"] == 1


def test_the_docx_carries_the_sidebar_the_exercise_and_its_answer(tmp_path):
    from docx import Document

    doc, _ = _free_doc(DOC, "doc")
    path = tmp_path / "free.docx"
    st = docx_out.build(path, doc, [])
    assert st.get("asides") == 1 and st.get("exercises") == 1 and st["columns"] == [doc["blocks"][1]["id"]]
    d = Document(str(path))
    cells = " ".join(c.text for t in d.tables for r in t.rows for c in r.cells)
    assert "Le saviez-vous ?" in cells and "Exercice 1 — Somme" in cells and "Corrigé : =SOMME(A:A)" in cells
    heads = [p.text for p in d.paragraphs if p.style.name.startswith("Heading")]
    assert "Introduction" in heads  # numbering off: « Introduction », never « 1. Introduction »


def test_pages_never_change_a_letter():
    doc = dsl.empty("doc")
    doc.update({"template": "lettre", "pages": {"cover": True, "toc": True, "numbered": True},
                "blocks": [{"id": "b1", "title": "Objet", "parts": [{"t": "text", "text": "Madame,"}], "notes": ""}]})
    lk = docx_out.look(dsl.validate(doc))
    assert lk["letter"] and not lk["cover"] and not lk["toc"]


# ------------------------------------------------------------------ preview = file: the shared grid fixture


def test_grid_fixture_matches_python():
    for case in GRID_FIXTURE:
        b = case["block"]
        assert grid.check(b, case["palette"]) == case["check"], case["note"]
        if not case["check"]:
            got = grid.plan(b, case["palette"])
            assert len(got) == len(case["plan"])
            for g, want in zip(got, case["plan"], strict=True):
                assert g["box"] == want["box"] and g["fill"] == want["fill"] and g["ink"] == want["ink"]
                assert all(abs(a - c) < 1e-3 for a, c in zip(g["rect"], want["rect"], strict=True))
                assert g.get("size") == want.get("size") and g.get("sizes") == want.get("sizes"), case["note"]


def test_grid_fixture_matches_the_browser():
    node = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "canvas-grid.test.mjs")],
                          capture_output=True, text=True, timeout=120)  # fmt: skip
    assert node.returncode == 0, node.stdout[-2000:] + node.stderr[-2000:]


# ------------------------------------------------------------------ the browser's palette, the follow-ups, the eval set


def test_public_sends_the_exporters_palette_for_a_grid_deck():
    from birds.web import canvas_web

    deck, _ = _free_doc(DECK, "deck")
    out = canvas_web.public(deck)
    assert out["gridpal"]["theme"] == (deck.get("theme") or "corporate")
    assert out["gridpal"]["p"] == deck_pptx.build(io.BytesIO(), deck, [])["palette"]  # the .pptx's own colours
    doc, _ = _free_doc(DOC, "doc")
    assert "gridpal" not in canvas_web.public(doc)


def test_a_free_document_offers_its_own_follow_ups():
    from birds.canvas import templates

    doc, _ = _free_doc(DOC, "doc")
    chips = templates.next_steps(doc, "fr")
    assert 2 <= len(chips) <= 3
    labels = [c["label"] for c in chips]
    assert "Un exercice de plus" in labels
    assert not any(x.startswith("Ajouter «") for x in labels)  # the template is only its page look


def test_the_eval_references_are_valid_and_meet_their_expectations():
    import sys

    sys.path.insert(0, str(ROOT))
    from scripts import free_canvas_eval as ev

    for case in ev.load():
        doc, repairs, raw = ev.build_doc(case)
        c = ev.counts(doc)
        assert ev.same(doc, dsl.validate(doc)) and c["blocks"] == raw["blocks"], case["id"]
        assert not ev.expectations(case, doc, c, repairs), case["id"]
        assert ev.small_path(case)["ok"], case["id"]


def test_the_small_model_reads_a_sidebar_or_an_exercise_word_as_before():
    """« ::: exercice » or « ::: sidebar » from Bird S 4B: an unknown directive, its lines kept as text (as before the
    free canvas); the same words on a free turn: the parts themselves."""
    text = "# Chapitre\n::: exercice\nCalculez la somme.\nCorrigé : 4\n:::\n::: sidebar\nUn conseil.\n:::\n"
    small = dsl.parse(text, "doc", "fr")
    assert not any(p["t"] in dsl.FREE_PARTS for b in small["blocks"] for p in b["parts"])
    assert "Calculez" in str(small) and "Un conseil" in str(small)
    big = dsl.parse(text, "doc", "fr", free=True)
    assert [p["t"] for p in big["blocks"][0]["parts"]] == ["exercise", "aside"]
    assert not dsl.FREE_PARSE.get()  # the flag never outlives the call
