"""Multi-turn documents (docs/measures/multiturn-docs-2026-12-11.md): the operations a turn of the journeys needs on
the person's real file (a slide moved first, a title in bold and centred), and one more try in the same turn after
an edit that changed nothing."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from birds.canvas import officemap
from birds.harness import agent as agent_mod
from birds.harness import officetools
from tests.test_office_edit_tools import RunStub, agent_for, call, ctx_for, docx_bytes, pptx_bytes

FIXTURES = Path(__file__).resolve().parents[1] / "evals/office_edit/fixtures"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("BIRD_AGENT_FIRST", "BIRD_AGENT_DEFER", "BIRD_WORKBOOK_HANDOVER", "BIRD_WORKBOOK_PLAN_S"):
        monkeypatch.delenv(k, raising=False)


def titles(data: bytes) -> list[str]:
    from pptx import Presentation

    return [s.shapes.title.text if s.shapes.title is not None else "" for s in Presentation(io.BytesIO(data)).slides]


# ---------------------------------------------------------------- move_slide


def test_a_slide_moves_first_with_everything_on_it_and_the_others_keep_their_order():
    data = pptx_bytes()
    before = titles(data)
    out, log = officemap.apply(data, "plan.pptx", [{"op": "move_slide", "id": "s3", "position": 1}])
    assert log == ["move_slide s3: slide 3 is now slide 1"]
    after = titles(out)
    assert after[0] == before[2] and [t for t in after if t != before[2]] == [t for t in before if t != before[2]]
    # the table and the notes travelled with their slide
    items = officemap.items_of(out, "plan.pptx")[1]
    assert any(it["id"].startswith("s1.") and it["type"] == "table" for it in items)
    assert next(it for it in items if it["id"] == "s1.notes")["text"] == "Insister sur le budget"
    rep = officemap.report(data, out, "plan.pptx", log)
    assert not rep["same"] and rep["applied"] == log and not rep["refused"]


def test_a_move_past_the_end_or_without_a_position_is_refused_with_its_reason():
    data = pptx_bytes()
    out, log = officemap.apply(data, "plan.pptx", [{"op": "move_slide", "id": "s2", "position": 9},
                                                   {"op": "move_slide", "id": "s9", "position": 1}])  # fmt: skip
    assert log[0] == "refused move_slide s2 to position 9: the deck has 3 slides"
    assert log[1].startswith("refused move_slide on s9")
    assert officemap.check_ops([{"op": "move_slide", "id": "s1"}]) == ["operation 1: move_slide needs position"]
    assert officemap.check_ops([{"op": "move_slide", "id": "s1", "position": True}])
    assert officetools.refused_lines({"refused": [log[0]]}, "fr") == [
        "déplacer s2 en position 9 : la présentation n'a que 3 diapos"]
    _, log = officemap.apply(docx_bytes(), "r.docx", [{"op": "move_slide", "id": "p1", "position": 1},
                                                      {"op": "replace_text", "find": "Acme", "replace": "Orion"}])
    assert log[0] == "refused move_slide: not an operation for a .docx file"


# ---------------------------------------------------------------- format_text


def test_the_contract_title_becomes_bold_and_centred_and_the_report_says_so():
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    data = (FIXTURES / "contrat_prestation.docx").read_bytes()
    assert "[p1] paragraph (Title): Contrat de prestation de services" in officemap.outline(data, "c.docx")["text"]
    out, log = officemap.apply(data, "c.docx", [{"op": "format_text", "id": "p1", "bold": True, "align": "center"}])
    assert log == ["format_text p1: bold, aligned center"]
    p = Document(io.BytesIO(out)).paragraphs[0]
    assert p.alignment == WD_ALIGN_PARAGRAPH.CENTER and all(r.bold for r in p.runs)
    assert p.text == "Contrat de prestation de services"  # the words are untouched
    # the map shows the look (the next turn sees it), and the report counts it as a change: a version is delivered
    assert "[p1] paragraph (Title, centered, bold): Contrat" in officemap.outline(out, "c.docx")["text"]
    rep = officemap.report(data, out, "c.docx", log)
    assert rep["counts"]["changed"] == 1 and not rep["same"]
    assert rep["changes"][0]["before"].startswith("plain:") and rep["changes"][0]["after"].startswith("centered, bold:")


def test_format_text_on_a_slide_shape_and_its_refusals():
    data = pptx_bytes()
    items = officemap.items_of(data, "plan.pptx")[1]
    title = next(it["id"] for it in items if it["type"] == "title")
    out, log = officemap.apply(data, "plan.pptx", [{"op": "format_text", "id": title, "italic": True,
                                                    "align": "center"}])  # fmt: skip
    assert log == [f"format_text {title}: italic, aligned center"]
    assert "centered, italic" in officemap.outline(out, "plan.pptx")["text"]
    assert not officemap.report(data, out, "plan.pptx", log)["same"]
    assert officemap.check_ops([{"op": "format_text", "id": "p1"}]) == [
        "operation 1: format_text needs bold, italic and / or align"]
    assert officemap.check_ops([{"op": "format_text", "id": "p1", "align": "middle"}])  # not in the schema's enum
    _, log = officemap.apply(docx_bytes(), "r.docx", [{"op": "format_text", "id": "p99", "bold": True},
                                                      {"op": "replace_text", "find": "Acme", "replace": "Orion"}])
    assert log[0] == "refused format_text on p99: no such item in this file"


def test_the_tool_schema_and_description_offer_the_two_operations():
    sch = officetools.schemas(False)[0]["function"]
    ops = sch["parameters"]["properties"]["operations"]["items"]
    assert {"move_slide", "format_text"} <= set(ops["properties"]["op"]["enum"])
    assert ops["properties"]["align"]["enum"] == ["left", "center", "right", "justify"]
    assert "move_slide {id" in sch["description"] and "format_text {id" in sch["description"]


# ---------------------------------------------------------------- one more try after an edit that changed nothing


def test_a_fully_refused_office_edit_goes_back_once_with_its_reason(tmp_path):
    (tmp_path / "plan.pptx").write_bytes(pptx_bytes())
    agent, llm = agent_for([
        call("edit_office_file", path="plan.pptx", operations=[{"op": "set_text", "id": "s9.1", "text": "x"}]),
        "Je n'ai pas pu modifier la diapo, je corrigerai cela.",
        call("edit_office_file", path="plan.pptx", operations=[{"op": "move_slide", "id": "s3", "position": 1}]),
        "La diapo 3 est maintenant la première.",
    ], tmp_path)  # fmt: skip
    run = agent.run("mets la diapo 3 en premier dans plan.pptx")
    assert [s.tool for s in run.steps] == ["edit_office_file", "edit_office_file"]
    assert run.steps[0].error and not run.steps[1].error
    sent = json.loads(llm.prompts[2])["messages"][-1]["content"]
    assert sent.startswith("Your edit_office_file call on the person's file changed nothing") and "s9.1" in sent
    assert run.files == ["bird_out/plan-v2.pptx"]
    assert titles((tmp_path / "bird_out/plan-v2.pptx").read_bytes())[0] == "Budget"


def test_no_second_try_when_a_version_was_delivered_or_after_one_try(tmp_path):
    (tmp_path / "plan.pptx").write_bytes(pptx_bytes())
    agent, llm = agent_for([
        call("edit_office_file", path="plan.pptx", operations=[{"op": "move_slide", "id": "s3", "position": 1}]),
        call("edit_office_file", path="plan.pptx", operations=[{"op": "set_text", "id": "s9.1", "text": "x"}]),
        "La diapo 3 est la première ; le reste n'a pas pu être fait.",
    ], tmp_path)  # fmt: skip
    run = agent.run("mets la diapo 3 en premier dans plan.pptx")
    loop = [p for p in llm.prompts if "ANSWER:" not in p]  # (not the claims check of the answer)
    assert len(loop) == 3 and len(run.steps) == 2  # a version exists: no nudge
    (tmp_path / "bird_out/plan-v2.pptx").unlink()
    agent, llm = agent_for([
        call("edit_office_file", path="plan.pptx", operations=[{"op": "set_text", "id": "s9.1", "text": "x"}]),
        "Impossible.",
        call("edit_office_file", path="plan.pptx", operations=[{"op": "set_text", "id": "s8.1", "text": "x"}]),
        "Toujours impossible : la diapo 8 n'existe pas.",
    ], tmp_path)  # fmt: skip
    run = agent.run("change la diapo 9")
    loop = [p for p in llm.prompts if "ANSWER:" not in p]
    assert len(loop) == 4 and "Non fait" in run.answer and "s8.1" in run.answer  # one retry, never two
    assert agent_mod.OFFICE_RETRY.count("{tool}") == 2


def test_the_edit_tool_refuses_with_an_actionable_reason(tmp_path):
    (tmp_path / "plan.pptx").write_bytes(pptx_bytes())
    ctx = ctx_for(tmp_path)
    with pytest.raises(Exception) as e:
        officetools.edit(None, {"path": "plan.pptx", "operations": [{"op": "move_slide", "id": "s3", "position": 7}]},
                         RunStub(), ctx)  # fmt: skip
    assert "the deck has 3 slides" in str(e.value) and "call edit_office_file again now" in str(e.value)


# ---------------------------------------------------------------- set_theme on a deck Bird made


def bird_deck(tmp_path) -> bytes:
    from birds.harness.office_deck import build

    p = tmp_path / "tour.pptx"
    build(p, "La tour Eiffel", [{"title": "Histoire", "bullets": ["Construite en 1889", "330 m de haut"]},
                                {"title": "Construction", "bullets": ["18 038 pièces", "2 ans de chantier"]},
                                {"title": "Tourisme", "bullets": ["7 millions de visiteurs", "3 étages"]}],
          "Symbole de Paris", "fr", {}, media=[], theme="corporate", sources=[], request="", options={})  # fmt: skip
    return p.read_bytes()


def test_a_deck_bird_made_is_painted_again_in_another_look_and_the_report_says_so(tmp_path):
    from pptx import Presentation

    data = bird_deck(tmp_path)
    assert "a deck made by Bird, look « corporate »" in officemap.outline(data, "tour.pptx")["text"]
    out, log = officemap.apply(data, "tour.pptx", [{"op": "set_theme", "theme": "modern"}])
    assert log[0].startswith("set_theme theme corporate -> modern: ") and int(log[0].split(": ")[1].split()[0]) > 20
    prs = Presentation(io.BytesIO(out))
    assert officemap.bird_look(prs) == "modern"
    used = officemap._slide_colours(prs)
    assert "1E5BD8" not in used and "0D9488" in used  # corporate's blue is gone, modern's teal is there
    assert titles(out) == titles(data)  # the words and the slides are untouched
    rep = officemap.report(data, out, "tour.pptx", log)
    assert rep["changes"][0]["before"] == "corporate" and rep["changes"][0]["after"] == "modern" and not rep["same"]


def test_a_look_is_never_forced_on_the_persons_template_nor_light_to_dark():
    own = (FIXTURES / "plan_strategique_verger.pptx").read_bytes()
    out, log = officemap.apply(own, "plan.pptx", [{"op": "set_theme", "theme": "modern"}])
    assert log[0].startswith("refused set_theme theme=modern: this deck was not made by Bird")
    assert "a deck made by Bird" not in officemap.outline(own, "plan.pptx")["text"]
    assert officetools.refused_lines({"refused": log}, "fr")[0].startswith("style « modern » : cette présentation n'a")
    assert officemap.check_ops([{"op": "set_theme", "theme": "pastel"}])


def test_light_to_dark_is_refused_with_the_way_to_do_it(tmp_path):
    data = bird_deck(tmp_path)
    _, log = officemap.apply(data, "tour.pptx", [{"op": "set_theme", "theme": "night"},
                                                 {"op": "set_theme", "theme": "corporate"}])  # fmt: skip
    assert "make_slides with its theme" in log[0] and log[1].endswith("the deck already has this look")


# ---------------------------------------------------------------- what the formulas written give (Bird's engine)


def test_the_values_of_written_formulas_are_computed_and_a_shifted_range_is_flagged():
    data = (FIXTURES / "ventes_mensuelles_2026.xlsx").read_bytes()
    ops = [{"op": "set_value", "id": "Ventes!D1", "value": "Total"},
           {"op": "set_value", "id": "Ventes!D2:D13", "value": "=B2+C2"},
           {"op": "add_sheet", "id": "Synthèse!"},
           # the second lot's mistake: one total filled down, its range shifting row after row
           {"op": "set_value", "id": "Synthèse!B2:B3", "value": "=AVERAGE(Ventes!B2:B13)"},
           {"op": "set_value", "id": "Synthèse!C2", "value": "=B2/0"}]  # fmt: skip
    out, log = officemap.apply(data, "v.xlsx", ops)
    rep = officemap.report(data, out, "v.xlsx", log)
    assert "values Ventes!D2:D13 computed by Bird: 20700, 19700, 23050" in rep["values"][-1]
    assert rep["values"][0] == "values Synthèse!B2:B3 computed by Bird: 15791.67, 16100"
    assert rep["warnings"][1] == "warning Synthèse!C2: =B2/0 gives #DIV/0!"
    assert rep["warnings"][0].startswith("warning Synthèse!B3: =AVERAGE(Ventes!B3:B14) reads Ventes!B14:B14, past "
                                         "the last value of that column (row 13)")
    # the notes are not operations: never counted as applied nor refused
    assert not [x for x in rep["applied"] + rep["refused"] if x.startswith(("values ", "warning "))]
    # the map (and so the report's changes and the next turn) shows what a formula without cached value gives
    assert "=B2+C2 (= 20700)" in officemap.outline(out, "v.xlsx")["text"]
    text = officetools.model_text({"delivered": True, "file": "v-v2.xlsx", "version": 2, "from": 1, "report": rep})
    assert "Values of the formulas written, computed by Bird: Synthèse!B2:B3" in text
    assert "CHECK THESE FORMULAS" in text and "Synthèse!B3: =AVERAGE(Ventes!B3:B14)" in text


def test_a_right_summary_raises_no_warning():
    data = (FIXTURES / "ventes_mensuelles_2026.xlsx").read_bytes()
    out, log = officemap.apply(data, "v.xlsx", [
        {"op": "add_sheet", "id": "Synthèse!"},
        {"op": "add_rows", "id": "Synthèse!", "rows": [["", "Moyenne", "Max"],
                                                       ["Boutique", "=AVERAGE(Ventes!B2:B13)", "=MAX(Ventes!B2:B13)"],
                                                       ["En ligne", "=AVERAGE(Ventes!C2:C13)", "=MAX(Ventes!C2:C13)"]]},
        {"op": "set_value", "id": "Synthèse!D2:D3", "value": "=AVERAGE(Ventes!$B$2:$B$13)"}])  # fmt: skip
    assert not [x for x in log if x.startswith(("warning", "refused"))]
    assert "values Synthèse!C2:C3 computed by Bird: 21900, 17800" in log


def test_a_column_formula_reading_another_row_is_refused_with_the_first_rows_formula():
    """Live, journey MB t1 (before): « ajoute une colonne total » wrote D2 = B4 + C4 down D2:D13 (the row of the
    planner's example): each total added another month's figures and the last two read empty cells."""
    from birds.harness.workbook import ops as O
    from birds.harness.workbook.model import open_book

    data = (FIXTURES / "ventes_mensuelles_2026.xlsx").read_bytes()
    # the agent loop's edit_office_file
    _, log = officemap.apply(data, "v.xlsx", [{"op": "set_value", "id": "Ventes!D2:D13", "value": "=B4+C4"}])
    assert log == ["refused set_value on Ventes!D2:D13: the formula is written for the first cell D2 and filled "
                   "down, but it reads row 4: write =B2+C2"]  # fmt: skip
    # the file's card says it in the person's language (review 12/12/2026: it was shown in English)
    assert officetools.refused_lines({"refused": log}, "fr") == [
        "Ventes!D2:D13 : la formule est celle de la première cellule D2, recopiée vers le bas, mais elle lit la "
        "ligne 4 (formule attendue : =B2+C2)"]  # fmt: skip
    assert officetools.refused_lines({"refused": log}, "en")[0].endswith("but it reads row 4: write =B2+C2")
    # the right one, a total row (=SUM over a range), a fixed cell ($) and a difference with the row above pass
    for f, rg in (("=B2+C2", "D2:D13"), ("=SUM(B2:B13)", "D2:D3"), ("=B2*$B$4", "D2:D13"), ("=B3-B2", "D2:D12")):
        _, log = officemap.apply(data, "v.xlsx", [{"op": "set_value", "id": f"Ventes!{rg}", "value": f}])
        assert not log[0].startswith("refused"), (f, log)
    # the Classeur's add_column (the planner's patch): refused before anything is applied, in French for the person
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "v.xlsx"
        p.write_bytes(data)
        st = O.State(open_book(p))
        patch = {"ops": [{"op": "add_column", "region": "Ventes!A1:C13", "header": "Total", "formula": "=B4+C4"}]}
        with pytest.raises(O.PatchError) as e:
            O.apply(st, O.validate(patch, st))
        assert e.value.fr == ("la formule est celle de la première cellule D2, recopiée vers le bas, mais elle lit "
                              "la ligne 4 : écris =B2+C2")  # fmt: skip
        st = O.State(open_book(p))
        patch["ops"][0]["formula"] = "=B2+C2"
        O.apply(st, O.validate(patch, st))
        assert st.wb["Ventes"]["D13"].value == "=B13+C13"


def test_the_files_next_version_comes_after_the_classeurs_versions(tmp_path):
    """Journey MB (before): the Classeur's card said « version 2 » at turn 1, then the agent loop delivered
    « ventes-v2.xlsx » at turn 3: two different versions 2 of one workbook."""
    from birds.harness.workbook import agenttool

    data = (FIXTURES / "ventes_mensuelles_2026.xlsx").read_bytes()
    (tmp_path / "ventes.xlsx").write_bytes(data)
    patch = {"title": "Total", "ops": [{"op": "add_column", "region": "Ventes!A1:C13", "header": "Total",
                                        "formula": "=B2+C2"}], "id": "p1"}  # fmt: skip
    agenttool.note_state(tmp_path, ["ventes.xlsx"], {"ventes.xlsx": [patch, {**patch, "id": "p2"}]})
    assert agenttool.patch_count(tmp_path, "ventes.xlsx") == 2
    ctx = ctx_for(tmp_path)
    officetools.edit(None, {"path": "ventes.xlsx", "operations": [{"op": "set_format", "id": "Ventes!B2:C13",
                                                                   "format": "#,##0 €"}]}, RunStub(), ctx)  # fmt: skip
    assert ctx.office_reports[-1]["file"] == "ventes-v4.xlsx" and ctx.office_reports[-1]["version"] == 4
    officetools.edit(None, {"path": "ventes.xlsx", "operations": [{"op": "set_value", "id": "Ventes!E1",
                                                                   "value": "Note"}]}, RunStub(), ctx)  # fmt: skip
    assert ctx.office_reports[-1]["file"] == "ventes-v5.xlsx"  # then one after the other
    # a file without any Classeur change keeps its own count
    agenttool.note_state(tmp_path, ["ventes.xlsx"], {})
    (tmp_path / "plan.xlsx").write_bytes(data)
    officetools.edit(None, {"path": "plan.xlsx", "operations": [{"op": "set_value", "id": "Ventes!E1",
                                                                 "value": "Note"}]}, RunStub(), ctx)  # fmt: skip
    assert ctx.office_reports[-1]["file"] == "plan-v2.xlsx"
