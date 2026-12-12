"""Reopen synthetic presentations after targeted, repeated edits through the chat tools."""

from __future__ import annotations

import io
from types import SimpleNamespace

import pytest
from pptx import Presentation
from pptx.util import Inches, Pt

from birds.canvas import officemap
from birds.harness import guard, officetools
from birds.harness.config import Config, Context

RUN = SimpleNamespace(lang="en", flagged=False)


def deck():
    d = Presentation()
    for n in range(1, 4):
        s = d.slides.add_slide(d.slide_layouts[1])
        s.shapes.title.text = f"Site {n}"
        p = s.placeholders[1].text_frame.paragraphs[0]
        p.add_run().text = "Value "
        amount = p.add_run()
        amount.text = "120"
        amount.font.bold = True
        amount.font.size = Pt(24)
        suffix = p.add_run()
        suffix.text = " units"
        suffix.font.italic = True
        suffix.hyperlink.address = "https://example.org/units"
        s.notes_slide.notes_text_frame.text = "Keep 120 for comparison"
        s.shapes.add_table(1, 2, Inches(1), Inches(4), Inches(6), Inches(1)).table.cell(0, 0).text = "Quota"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def setup_review(root, *notes):
    folder = root / ".bird_made" / "0001"
    folder.mkdir(parents=True)
    (folder / "Plan-v1.pptx").write_bytes(deck())
    fr = notes[0].startswith("Diapositive")
    head = "Modifie" if fr else "Edit"
    end = (
        "Conserve le reste et fournis une nouvelle version modifiable."
        if fr
        else "Preserve the rest and return a new editable version."
    )
    request = "\n".join([f"{head} « Plan-v1.pptx ».", *notes, end])
    return Context(config=Config(workspace=root, audit_file=None), http=None, request=request)


def replace(new, scope=None):
    operation = {"op": "replace_text", "find": "120", "replace": new}
    if scope is not None:
        operation["id"] = scope
    return operation


def revise(ctx, *operations):
    args = {"path": "Plan-v1.pptx", "operations": list(operations)}
    officetools.edit(None, args, RUN, ctx)
    return Presentation(ctx.workspace / ctx.files[-1])


def values(deck):
    return [s.placeholders[1].text for s in deck.slides]


def test_default_replacement_in_editor_stays_on_requested_slide_and_preserves_notes(tmp_path):
    ctx = setup_review(tmp_path, "Slide 2 — Change 120 to 130.")
    after = revise(ctx, replace("130"))
    assert values(after) == ["Value 120 units", "Value 130 units", "Value 120 units"]
    assert all(s.notes_slide.notes_text_frame.text == "Keep 120 for comparison" for s in after.slides)


def test_same_label_in_two_different_instructions_is_edited_on_the_correct_slide(tmp_path):
    ctx = setup_review(
        tmp_path, "Diapositive 1 — Remplace « 120 » par « 130 ».", "Diapositive 3 — Remplace « 120 » par « 160 »."
    )
    after = revise(ctx, replace("160"), replace("130"))
    assert values(after) == ["Value 130 units", "Value 120 units", "Value 160 units"]
    assert all(s.notes_slide.notes_text_frame.text == "Keep 120 for comparison" for s in after.slides)


def test_unresolved_multiple_scopes_are_refused_instead_of_changing_every_slide(tmp_path):
    ctx = setup_review(tmp_path, "Slide 1 — Update the amount.", "Slide 2 — Revise.")
    with pytest.raises(guard.ToolError, match="id"):
        revise(ctx, replace("150"))
    assert not ctx.files


def test_repeated_original_path_keeps_both_edits_and_notes(tmp_path):
    ctx = setup_review(tmp_path, "Slide 1 — Change 120 to 130.", "Slide 2 — Change 120 to 150.")
    first = revise(ctx, replace("130", "s1"))
    second = revise(ctx, replace("150", "s2"))
    assert values(first) == ["Value 130 units", "Value 120 units", "Value 120 units"]
    assert values(second) == ["Value 130 units", "Value 150 units", "Value 120 units"]
    assert [r["from"] for r in ctx.office_reports] == [1, 2]
    assert all(s.notes_slide.notes_text_frame.text == "Keep 120 for comparison" for s in second.slides)


def test_slide_notes_and_visible_text_have_independent_scopes():
    changed, log = officemap.apply(deck(), "a.pptx", [replace("140", "s2"), replace("130", "s2.notes")])
    assert changed and not any(line.startswith("refused") for line in log), log
    after = Presentation(io.BytesIO(changed))
    assert after.slides[1].notes_slide.notes_text_frame.text == "Keep 130 for comparison"
    assert values(after) == ["Value 120 units", "Value 140 units", "Value 120 units"]


def test_targeting_a_paragraph_preserves_other_run_styles_and_hyperlinks():
    source = deck()
    slide = Presentation(io.BytesIO(source)).slides[1]
    sid = slide.placeholders[1].shape_id
    changed, log = officemap.apply(
        source, "a.pptx", [{"op": "set_text", "id": f"s2.{sid}", "text": "Value 1250 units"}]
    )
    assert changed, log
    p = Presentation(io.BytesIO(changed)).slides[1].placeholders[1].text_frame.paragraphs[0]
    assert p.text == "Value 1250 units"
    assert p.runs[1].text == "1250" and p.runs[1].font.bold and p.runs[1].font.size == Pt(24)
    assert (
        p.runs[2].text == " units"
        and p.runs[2].font.italic
        and p.runs[2].hyperlink.address == "https://example.org/units"
    )


def test_replacements_do_not_cross_a_soft_break_but_can_span_formatted_runs():
    d = Presentation()
    s = d.slides.add_slide(d.slide_layouts[1])
    p = s.placeholders[1].text_frame.paragraphs[0]
    p.add_run().text = "Ac"
    p.add_line_break()
    p.add_run().text = "me Ac"
    p.add_run().text = "me"
    buf = io.BytesIO()
    d.save(buf)
    after, log = officemap.apply(
        buf.getvalue(), "a.pptx", [{"op": "replace_text", "find": "Acme", "replace": "Orion", "id": "s1"}]
    )
    assert after, log
    assert Presentation(io.BytesIO(after)).slides[0].placeholders[1].text == "Ac\vme Orion"


def test_fill_previously_empty_cell_without_losing_other_operations():
    source = deck()
    table = next(sh for sh in Presentation(io.BytesIO(source)).slides[0].shapes if sh.has_table)
    after, log = officemap.apply(
        source, "a.pptx", [replace("130", "s2"), {"op": "set_text", "id": f"s1.{table.shape_id}.r1.c2", "text": "New"}]
    )
    assert after, log
    d = Presentation(io.BytesIO(after))
    assert next(sh for sh in d.slides[0].shapes if sh.has_table).table.cell(0, 1).text == "New"
    assert d.slides[1].placeholders[1].text == "Value 130 units"


def test_multiple_scopes_do_not_treat_a_partial_number_as_a_match(tmp_path):
    ctx = setup_review(tmp_path, "Slide 1 — Change 120 to 1300.", "Slide 2 — Update.")
    with pytest.raises(guard.ToolError, match="id"):
        revise(ctx, replace("130"))
    assert not ctx.files


def test_speaker_notes_instruction_requires_explicit_scope(tmp_path):
    ctx = setup_review(tmp_path, "Diapositive 2 — Corrige 120 en 130.\nUniquement dans les notes.")
    with pytest.raises(guard.ToolError, match="s2.notes"):
        revise(ctx, replace("130"))
    assert not ctx.files
    after = revise(ctx, replace("130", "s2.notes"))
    assert values(after) == ["Value 120 units"] * 3
    assert after.slides[1].notes_slide.notes_text_frame.text == "Keep 130 for comparison"


def test_whole_file_replacement_outside_a_review_still_reaches_speaker_notes():
    after, log = officemap.apply(deck(), "a.pptx", [replace("140")])
    assert after, log
    d = Presentation(io.BytesIO(after))
    assert values(d) == ["Value 140 units"] * 3
    assert all(s.notes_slide.notes_text_frame.text == "Keep 140 for comparison" for s in d.slides)
@pytest.mark.parametrize("one,two", [
    ("Diapositive 1 — Remplace 120 par 130 dans le texte, sans changer les notes.",
     "Diapositive 2 — Remplace 120 par 150 dans le texte, sans changer les notes."),
    ("Diapositive 1 — Remplace 120 par 130, conserve les notes.",
     "Diapositive 2 — Remplace 120 par 150, ne modifie pas les notes du présentateur."),
    ("Slide 1 — Replace 120 with 130. Keep speaker notes unchanged.",
     "Slide 2 — Replace 120 with 150 without changing the notes."),
])
def test_visible_replacements_when_speaker_notes_are_explicitly_protected(tmp_path, one, two):
    ctx = setup_review(tmp_path, one, two)
    after = revise(ctx, {**replace("150"), "title": "Diapositive 2"}, replace("130"))
    assert values(after) == ["Value 130 units", "Value 150 units", "Value 120 units"]
    assert all(s.notes_slide.notes_text_frame.text == "Keep 120 for comparison" for s in after.slides)


def test_note_exclusion_does_not_hide_another_request_about_speaker_notes(tmp_path):
    ctx = setup_review(tmp_path, "Slide 1 — Keep notes unchanged. Change 120 to 130 in notes only.")
    with pytest.raises(guard.ToolError, match="s1.notes"):
        revise(ctx, replace("130"))
    assert not ctx.files
