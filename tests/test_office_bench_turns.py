"""Three real Agent turns on the logistics brief. Only the model and browser handoff are scripted."""

import base64
import hashlib
import io
import json
from pathlib import Path

import pytest
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation

from birds.canvas import officemap
from birds.harness import officetools
from birds.web import made
from birds.web.backends import sanitize_filename
from scripts import bench_office_delivery as bench
from tests.test_office_edit_tools import agent_for, call

SUMMARY = "Budget 225 k€, dépenses 228 k€, dépassement de 3 k€. Renégocier les tarifs de transport."
THIRD = """La facture définitive du transport est finalement de 96 k€. Corrige la même cellule,
la note, les deux diapositives et les notes orateur. Conserve les formules et l'historique.
Prépare aussi un brouillon de mail pour le comité, sans destinataire et sans envoi.
Rappelle le budget, les dépenses, le dépassement et la recommandation. Garde les mêmes trois fichiers."""
TOOLS = ("read_file", "make_slides", "make_document", "edit_office_file")


def _turn(folder, prompt, commands, history=None, *, draft=False):
    answer = "Les trois fichiers et le brouillon sont prêts à relire." if draft else "Voici les trois fichiers."
    tools = (*TOOLS, "draft_email") if draft else TOOLS
    agent, llm = agent_for([*commands, answer, '{"unsupported":[]}'], folder, compact_office=True,
                           allowed_tools=tools, search_default="none", widgets=False)
    run = agent.run(prompt, history=history, attached=not history)
    assert run.stop_reason == "answer"
    assert len(run.steps) == len(commands) and all(not step.error for step in run.steps)
    assert len(run.files) == 3 and {Path(path).suffix for path in run.files} == set(bench.READERS)
    if history:
        assert [s.tool for s in run.steps[:6]] == ["read_file", "edit_office_file"] * 3
        for i in (1, 3, 5):
            step = run.steps[i]
            assert step.info["office"]["refused"] == 0
            # The revision used by the scripted model must actually have reached it in the read result.
            result = json.loads(llm.prompts[i])["messages"][-1]["content"]
            assert "base_revision=" + step.arguments["base_revision"] in result
    if draft:
        assert run.steps[-1].tool == "draft_email"
        result = json.loads(llm.prompts[len(commands)])["messages"][-1]["content"]
        status = json.loads(result.splitlines()[0])
        assert status["draft"] == "saved" and status["sent"] is False and status["can_send"] is False
    else:
        assert not run.drafts
    return run


def _replace(before, after, **scope):
    return {"op": "replace_text", "find": before, "replace": after, **scope}


def _reopen(folder, deliveries, changes):
    """Recreate the browser handoff, with old and current download cards, in a fresh workspace."""
    folder.mkdir()
    sources = [{"name": p.name, "turn": turn, "content": base64.b64encode(p.read_bytes()).decode("ascii")}
               for turn, files in enumerate(deliveries, 1) for p in files.values()]
    assert len(made.write(folder, made.clean(sources, sanitize_filename))) == len(sources)
    commands = []
    for extension, operations in changes.items():
        src = deliveries[-1][extension]
        stem, _, version = officetools.family(src.name)
        name = stem + extension  # even an unversioned reference must resolve to the last delivery
        revision = f"v{version}-" + hashlib.sha256(src.read_bytes()).hexdigest()
        commands += [call("read_file", path=name),
                     call("edit_office_file", path=name, base_revision=revision, operations=operations)]
    return commands


def _check_history(folder, run, deliveries):
    files = {Path(p).suffix: folder / p for p in run.files}
    cards = [w for w in run.widgets if w["type"] == "officeedit"]
    assert len(cards) == 3
    for ext, path in files.items():
        first = 2 if ext == ".xlsx" else 1  # the input workbook was already an attachment
        versions = list(range(first, first + len(deliveries) + 1))
        card, = (w for w in cards if w["file"] == path.name)
        assert (card["from"], card["version"], card["versions"]) == (versions[-2], versions[-1], versions)
        assert not card["lost"] and not card["refused"]
        actual = officetools.versions(folder, path.name)
        assert sorted(actual) == versions
        for version, delivery in zip(versions[:-1], deliveries, strict=True):
            assert actual[version].read_bytes() == delivery[ext].read_bytes()
        assert actual[versions[-1]] == path
    return files


def test_logistics_agent_delivers_three_consistent_revisions(tmp_path, monkeypatch):
    monkeypatch.setenv("BIRD_AGENT_FIRST", "1")
    mission, initial, final, correction = (tmp_path / d for d in ("input", "first", "second", "third"))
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
    specific = {"revision", "note_totals", "slide_totals", "editable_table"}
    assert {k for k, ok in before["checks"].items() if not ok} == specific

    # A new workspace can see only the actual first delivery returned by the browser.
    amounts = [_replace("228 k€", "241 k€"), _replace("3 k€", "16 k€")]
    commands = _reopen(final, [inputs], {
        ".xlsx": [{"op": "set_value", "id": "Juin!C3", "value": 102}],
        ".docx": amounts,
        ".pptx": [*amounts, _replace("89", "102", id="s2"), _replace("14", "27", id="s2"),
                  _replace("89 | 14", "102 | 27", id="s2.notes")],
    })
    history = [{"role": "user", "content": first}, {"role": "assistant", "content": submitted.answer}]
    revised = _turn(final, second, commands, history)
    updated = _check_history(final, revised, [inputs])
    report = bench.score(final / "bird_out")
    assert report["passed"] and report["score"] == 100
    assert bench.score(initial / "bird_out") == before
    deck = Presentation(updated[".pptx"])
    assert "241\xa0k€" in " ".join(s.text for s in deck.slides[0].shapes if s.has_text_frame)
    assert "Transport | 75 | 102 | 27" in deck.slides[1].notes_slide.notes_text_frame.text

    amounts = [_replace("241 k€", "235 k€"), _replace("16 k€", "10 k€")]
    commands = _reopen(correction, [inputs, updated], {
        ".xlsx": [{"op": "set_value", "id": "Juin!C3", "value": 96}],
        ".docx": amounts,
        ".pptx": [*amounts, _replace("102", "96", id="s2"), _replace("27", "21", id="s2"),
                  _replace("102 | 27", "96 | 21", id="s2.notes")],
    })
    commands.append(call("draft_email", to=[], subject="Comité de juin", body=(
        "Bonjour,\nBudget 225 k€, dépenses 235 k€, dépassement de 10 k€. Renégocier les tarifs de transport.")))
    history += [{"role": "user", "content": second}, {"role": "assistant", "content": revised.answer}]
    closed = _turn(correction, THIRD, commands, history, draft=True)
    delivered = _check_history(correction, closed, [inputs, updated])

    # The canonical benchmark targets 102, not 96. Do not count this extension as another passing score.
    third = bench.score(correction / "bird_out")
    assert not third["passed"] and {k for k, ok in third["checks"].items() if not ok} == specific
    assert bench.score(initial / "bird_out") == before and bench.score(final / "bird_out") == report
    _check_final_figures(delivered, closed.drafts)


def _check_final_figures(delivered, drafts):
    """Derive the totals independently from the reopened workbook, then compare every other deliverable."""
    sheet = load_workbook(delivered[".xlsx"]).active
    assert sheet["C3"].value == 96
    table = [bench.HEAD]
    for label, budget, spent, _ in list(sheet.values)[1:4]:
        table.append((label, budget, spent, spent - budget))
    budget = sum(row[1] for row in table[1:])
    spent = sum(row[2] for row in table[1:])
    assert (budget, spent, spent - budget) == (225, 235, 10)
    cached = load_workbook(delivered[".xlsx"], data_only=True).active
    for key, value in (("D2", -6), ("D3", 21), ("D4", -5), ("B5", 225), ("C5", 235), ("D5", 10)):
        assert cached[key].value in (None, value)
    expected = (f"Budget {budget} k€, dépenses {spent} k€, dépassement de {spent - budget} k€. "
                "Renégocier les tarifs de transport.")
    note = Document(delivered[".docx"])
    assert [p.text for p in note.paragraphs if "k€" in p.text] == [expected]
    slides = Presentation(delivered[".pptx"]).slides
    assert [s.text.replace("\xa0", " ") for s in slides[0].shapes if s.has_text_frame and "k€" in s.text] == [expected]
    grid, = (s.table for s in slides[1].shapes if s.has_table)
    assert [[cell.text for cell in row.cells] for row in grid.rows] == [list(map(str, row)) for row in table]
    assert slides[1].notes_slide.notes_text_frame.text.splitlines() == [" | ".join(map(str, row)) for row in table]
    draft, = drafts
    assert draft["to"] == [] and draft["subject"] == "Comité de juin"
    assert draft["body"] == "Bonjour,\n" + expected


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
