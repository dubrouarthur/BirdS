"""The inline Markdown of a canvas field is drawn by the preview (canvas-inline.js) and by the exported files
(office.inline_runs) with one rule: the shared cases of tests/fixtures/canvas_inline.json (also run by
tests/js/canvas-inline.test.mjs). The first three come from live answers of the model (28/11/2026). « spans » (when
it differs from « runs »): the citations found inside the runs too, glued to a word or in bold, as the deck preview
draws them (canvas-inline.js inlineSpans) and the .pptx / .docx write them (review of merge/decks-docs, 04/12/2026)."""

import json
from pathlib import Path

import pytest

from birds.harness.office import inline_runs, inline_spans

CASES = json.loads((Path(__file__).parent / "fixtures" / "canvas_inline.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[c["text"][:30] or "empty" for c in CASES])
def test_the_exported_file_and_the_preview_read_the_same_runs(case):
    assert [list(r) for r in inline_runs(case["text"])] == case["runs"]


@pytest.mark.parametrize("case", CASES, ids=[c["text"][:30] or "empty" for c in CASES])
def test_the_exported_file_and_the_preview_find_the_same_citations(case):
    assert [list(r) for r in inline_spans(case["text"])] == case.get("spans", case["runs"])


def test_a_deck_export_draws_a_chip_in_bold_and_glued_to_a_word():
    from pptx import Presentation
    from pptx.util import Inches

    from birds.harness.office import _runs

    prs = Presentation()
    box = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_textbox(0, 0, Inches(4), Inches(1))
    got = []
    for text in ("**Hausse de 52 % [1]**", "Glued word[1] here", "Baisse [2]"):
        p = box.text_frame.add_paragraph()
        _runs(p, text, 18, "1F2A44")
        got.append([(r.text, r.font.bold, r.font._rPr.get("baseline")) for r in p.runs])
    assert got[0] == [("Hausse de 52\u00a0%", True, None), ("1", False, "30000")]
    assert got[1] == [("Glued word", False, None), ("1", False, "30000"), (" here", False, None)]
    assert got[2] == [("Baisse", False, None), ("2", False, "30000")]
