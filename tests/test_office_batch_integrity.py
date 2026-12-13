"""Reopen the agent's native versions. A rejected row batch must be safe to retry."""

import pytest
from docx import Document
from openpyxl import Workbook, load_workbook
from pptx import Presentation
from pptx.util import Inches

from birds.harness import guard, officetools
from birds.harness.agent import Run
from birds.harness.config import Config, Context


@pytest.fixture
def turn(tmp_path):
    return Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")


def edit(turn, name, *ops):
    return officetools.edit(None, {"path": name, "operations": list(ops)}, Run(lang=turn.lang), turn)


@pytest.mark.parametrize("merged", [False, True])
def test_slide_table_refuses_a_whole_unsafe_append_before_copying_rows(turn, tmp_path, merged):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    shape = slide.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(6), Inches(1))
    shape.table.cell(0, 0).text = "Bilan"
    if merged:
        shape.table.cell(0, 0).merge(shape.table.cell(0, 1))
    shape.table.cell(1, 0).text = "Lyon"
    original_height = shape.height
    tid = f"s1.{shape.shape_id}"
    deck.save(tmp_path / "villes.pptx")
    text = edit(turn, "villes.pptx",
                {"op": "set_text", "id": tid + ".r2.c2", "text": "19"},
                {"op": "add_rows", "id": tid + (".r1" if merged else ""),
                 "rows": [["Lille", 12], ["Nancy", 9] if merged else ["Nancy", 9, 18]]})
    result = Presentation(tmp_path / "bird_out/villes-v2.pptx").slides[0].shapes[0]
    assert result.height == original_height and len(result.table.rows) == 2
    assert result.table.cell(1, 1).text == "19"
    assert ("without merged cells" if merged else "more values than columns") in text
    assert ("cellules fusionnées" if merged else "colonnes") in turn.widgets[-1]["refused"][0]
    edit(turn, "villes.pptx", {"op": "add_rows", "id": tid + ".r2", "rows": [["Lille", 12], ["Nancy", 9]]})
    fixed = Presentation(tmp_path / "bird_out/villes-v3.pptx").slides[0].shapes[0].table
    assert [[c.text for c in r.cells] for r in fixed.rows][1:] == [["Lyon", "19"], ["Lille", "12"], ["Nancy", "9"]]


@pytest.mark.parametrize("value", ["non\x00valide", "x" * 32768, {"a": 2}, float("inf")],
                         ids=["control", "truncation", "object", "nonfinite"])
def test_excel_refusal_leaves_no_first_rows_or_ghost_cells(turn, tmp_path, value):
    book = Workbook()
    book.active.title = "Suivi"
    book.active.append(["Ville", "Total"])
    book.save(tmp_path / "suivi.xlsx")
    text = edit(turn, "suivi.xlsx",
                {"op": "set_value", "id": "Suivi!A1", "value": "Secteur"},
                {"op": "add_rows", "id": "Suivi!", "rows": [["Lille", 12], ["Nancy", value]]},
                {"op": "add_rows", "id": "Suivi!", "rows": [["Paris", "=1+2"]]})
    rows = list(load_workbook(tmp_path / "bird_out/suivi-v2.xlsx").active.values)
    assert rows == [("Secteur", "Total"), ("Paris", "=1+2")]
    assert "REFUSED (not done)" in text and "add_rows" in text
    assert len(turn.widgets[-1]["refused"]) == 1
    edit(turn, "suivi.xlsx", {"op": "add_rows", "id": "Suivi!", "rows": [["Lille", 12], ["Nancy", 9]]})
    final = list(load_workbook(tmp_path / "bird_out/suivi-v3.xlsx").active.values)
    assert final == [*rows, ("Lille", 12), ("Nancy", 9)]


def test_merged_blank_first_row_accepts_a_heading_but_not_hidden_values(turn, tmp_path):
    book = Workbook()
    book.active.merge_cells("A1:B1")
    book.save(tmp_path / "suivi.xlsx")
    text = edit(turn, "suivi.xlsx",
                {"op": "add_rows", "id": "Sheet!", "rows": [["À ignorer", 450]]},
                {"op": "add_rows", "id": "Sheet!", "rows": [["Ventes"], ["Paris", 120]]},
                {"op": "set_value", "id": "Sheet!B2", "value": float("nan")})
    assert "refused add_rows" in text and "refused set_value" in text
    result = load_workbook(tmp_path / "bird_out/suivi-v2.xlsx").active
    assert "A1:B1" in result.merged_cells
    assert list(result.values) == [("Ventes", None), ("Paris", 120)]


def test_late_refusal_is_kept_with_the_latest_usable_version_until_corrected(turn, tmp_path):
    doc = Document()
    doc.add_paragraph("Titre")
    doc.add_paragraph("Ancien")
    doc.save(tmp_path / "bilan.docx")
    edit(turn, "bilan.docx", {"op": "set_text", "id": "p1", "text": "Bilan"})
    with pytest.raises(guard.ToolError):
        edit(turn, "bilan.docx", {"op": "set_text", "id": "p99", "text": "Neuf"})
    assert Document(tmp_path / "bird_out/bilan-v2.docx").paragraphs[1].text == "Ancien"
    assert not (tmp_path / "bird_out/bilan-v3.docx").exists()
    turn.office_reports = officetools.state(turn)
    for lang, reason in [("fr", "Non fait"), ("en", "Not done")]:
        answer = officetools.ensure_statement("", turn, lang)
        assert "bilan-v2.docx" in answer and reason in answer and "p99" in answer
    edit(turn, "bilan.docx", {"op": "set_text", "id": "p2", "text": "Neuf"})
    answer, _ = officetools.grounded_answer(None, "", turn, "fr")
    assert "bilan-v3.docx" in answer and "Neuf" in answer and "p99" not in answer
    assert [p.text for p in Document(tmp_path / "bird_out/bilan-v3.docx").paragraphs] == ["Bilan", "Neuf"]


@pytest.mark.parametrize("ext", ["docx", "xlsx"])
def test_a_deck_only_look_is_not_silently_ignored_next_to_a_valid_change(turn, tmp_path, ext):
    name = "bilan." + ext
    if ext == "docx":
        source = Document()
        source.add_paragraph("Titre")
        target = "p1"
    else:
        source = Workbook()
        source.active["A1"] = "Titre"
        target = "Sheet!A1"
    source.save(tmp_path / name)
    text = edit(turn, name, {"op": "set_text", "id": target, "text": "Bilan"},
                {"op": "set_theme", "theme": "forest"})
    assert "REFUSED (not done)" in text and "forest" in text
    assert "forest" in turn.widgets[-1]["refused"][0]
    saved = tmp_path / "bird_out" / f"bilan-v2.{ext}"
    value = Document(saved).paragraphs[0].text if ext == "docx" else load_workbook(saved).active["A1"].value
    assert value == "Bilan"
