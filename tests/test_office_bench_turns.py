"""Two real Agent turns on the logistics brief. Only the model and browser handoff are scripted."""

import base64
import hashlib
import io
from pathlib import Path

import pytest
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation

from birds.canvas import officemap
from birds.web import made
from scripts import bench_office_delivery as bench
from tests.test_office_edit_tools import agent_for, call

SUMMARY = "Budget 225 k€, dépenses 228 k€, dépassement de 3 k€. Renégocier les tarifs de transport."
TOOLS = ("read_file", "make_slides", "make_document", "edit_office_file")


def _turn(folder, prompt, commands, history=None):
    agent, _ = agent_for([*commands, "Voici les trois fichiers.", '{"unsupported":[]}'], folder,
                         compact_office=True, allowed_tools=TOOLS, search_default="none", widgets=False)
    run = agent.run(prompt, history=history, attached=not history)
    assert run.stop_reason == "answer"
    assert len(run.steps) == len(commands) and all(not step.error for step in run.steps)
    assert len(run.files) == 3 and {Path(path).suffix for path in run.files} == set(bench.READERS)
    return run


def _replace(before, after, **scope):
    return {"op": "replace_text", "find": before, "replace": after, **scope}


def test_logistics_agent_delivers_three_consistent_revisions(tmp_path, monkeypatch):
    monkeypatch.setenv("BIRD_AGENT_FIRST", "1")
    mission, initial, final = (tmp_path / d for d in ("input", "first", "second"))
    bench.make(mission)
    initial.mkdir()
    (initial / "budget.xlsx").write_bytes((mission / "budget.xlsx").read_bytes())
    first, second = [(mission / name).read_text(encoding="utf-8") for name in ("01.txt", "02.txt")]
    rows = [bench.HEAD, (*bench.ROWS[0], -6), (*bench.ROWS[1], 14), (*bench.ROWS[2], -5)]
    submitted = _turn(initial, first, [
        call("read_file", path="budget.xlsx"),
        call("edit_office_file", path="budget.xlsx",
             operations=[{"op": "set_value", "id": "Juin!D2:D5", "value": "=C2-B2"}]),
        call("make_document", title="Juin", sections=[{"heading": "Synthèse", "content": SUMMARY}]),
        call("make_slides", title="Comité de juin", subtitle=SUMMARY, total=2, slides=[
            {"title": "Postes en k€", "bullets": [" | ".join(map(str, row)) for row in rows]}]),
    ])
    inputs = {Path(p).suffix: initial / p for p in submitted.files}
    assert load_workbook(inputs[".xlsx"]).active["C3"].value == 89
    before = bench.score(initial / "bird_out")
    assert {k for k, ok in before["checks"].items() if not ok} == {
        "revision", "note_totals", "slide_totals", "editable_table"}

    # A new workspace can see only the actual first delivery returned by the browser.
    final.mkdir()
    sources = [{"name": p.name, "turn": 1, "content": base64.b64encode(p.read_bytes())} for p in inputs.values()]
    assert len(made.write(final, sources)) == 3
    amounts = [_replace("228 k€", "241 k€"), _replace("3 k€", "16 k€")]
    changes = {
        ".xlsx": [{"op": "set_value", "id": "Juin!C3", "value": 102}],
        ".docx": amounts,
        ".pptx": [*amounts, _replace("89", "102", id="s2"), _replace("14", "27", id="s2"),
                  _replace("89 | 14", "102 | 27", id="s2.notes")],
    }
    commands = []
    for extension, operations in changes.items():
        src = inputs[extension]
        version = 2 if extension == ".xlsx" else 1
        revision = f"v{version}-" + hashlib.sha256(src.read_bytes()).hexdigest()
        commands += [call("read_file", path=src.name),
                     call("edit_office_file", path=src.name, base_revision=revision, operations=operations)]
    revised = _turn(final, second, commands, history=[
        {"role": "user", "content": first}, {"role": "assistant", "content": submitted.answer}])
    assert [s.tool for s in revised.steps] == ["read_file", "edit_office_file"] * 3
    assert all(step.info["office"]["refused"] == 0 for step in revised.steps[1::2])
    report = bench.score(final / "bird_out")
    assert report["passed"] and report["score"] == 100
    assert bench.score(initial / "bird_out") == before
    deck = Presentation(next((final / "bird_out").glob("*.pptx")))
    assert "241\xa0k€" in " ".join(s.text for s in deck.slides[0].shapes if s.has_text_frame)
    assert "Transport | 75 | 102 | 27" in deck.slides[1].notes_slide.notes_text_frame.text


@pytest.mark.parametrize("gap", [" ", "\xa0", "\u202f"])
def test_amount_match_preserves_unit_style_and_unrelated_values(gap):
    doc = Document()
    paragraph = doc.add_paragraph()
    paragraph.add_run("3").bold = True
    paragraph.add_run(gap + "k€").italic = True
    rest = f" et 13{gap}k€, 1,3{gap}k€ et 1{gap}003{gap}k€."
    paragraph.add_run(rest)
    raw = io.BytesIO()
    doc.save(raw)
    updated, log = officemap.apply(raw.getvalue(), "note.docx", [_replace("3 k€", "16 k€")])
    assert updated, log
    changed = Document(io.BytesIO(updated)).paragraphs[0]
    assert changed.text == f"16{gap}k€" + rest
    assert changed.runs[0].bold and changed.runs[1].italic
