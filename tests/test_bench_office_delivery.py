import json

import pytest
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation
from pptx.util import Inches

from scripts import bench_office_delivery as bench

SUMMARY = "Budget 225 k€, dépenses 241 k€, dépassement de 16 k€. Renégocier les tarifs de transport."


@pytest.fixture
def delivery(tmp_path):
    task, out = tmp_path / "input", tmp_path / "result"
    bench.make(task)
    out.mkdir()
    book = load_workbook(task / "budget.xlsx")
    assert book.active["C3"].value == 89
    with pytest.raises(ValueError):
        bench.make(task)
    book.active["C3"] = 102
    for row in range(2, 6):
        book.active[f"D{row}"] = f"=C{row}-B{row}"
    book.save(out / "final.xlsx")
    word = Document()
    word.add_heading("Juin", 0)
    word.add_paragraph(SUMMARY)
    word.save(out / "note.docx")
    deck = Presentation()
    first, second = [deck.slides.add_slide(deck.slide_layouts[6]) for _ in range(2)]
    first.shapes.add_textbox(0, 0, Inches(9), Inches(3)).text = SUMMARY
    table = second.shapes.add_table(4, 4, 0, 0, Inches(9), Inches(4)).table
    for i, row in enumerate([bench.HEAD, ("Emballage", 90, 84, -6), ("Transport", 75, 102, 27), ("Stockage", 60, 55, -5)]):
        for j, value in enumerate(row):
            table.cell(i, j).text = str(value)
    deck.save(out / "comite.pptx")
    return out


def test_complete_delivery(delivery):
    report = bench.score(delivery)
    assert report["passed"] and report["score"] == 100


def test_stale_totals_missing_formulas_and_wrong_table_data(delivery):
    path = delivery / "final.xlsx"
    book = load_workbook(path)
    book.active["D3"] = 27
    book.active["B5"] = 225
    book["Archives"].sheet_state = "visible"
    book.save(path)
    path = delivery / "note.docx"
    note = Document(path)
    note.paragraphs[1].text = SUMMARY.replace("241", "228")
    note.save(path)
    path = delivery / "comite.pptx"
    deck = Presentation(path)
    deck.slides[1].shapes[0].table.cell(2, 2).text = "89"
    deck.save(path)
    report = bench.score(delivery)
    assert not report["passed"] and report["score"] == 0
    for key in ["formulas", "source_preserved", "hidden_sheet", "note_totals", "editable_table"]:
        assert report["checks"][key] is False


def test_partial_score_for_stale_slide_totals(delivery):
    path = delivery / "comite.pptx"
    deck = Presentation(path)
    deck.slides[0].shapes[0].text = SUMMARY.replace("241", "228")
    deck.save(path)
    report = bench.score(delivery)
    assert not report["passed"] and 0 < report["score"] < 100 and not report["checks"]["slide_totals"]


@pytest.mark.parametrize("issue", ["duplicate", "broken", "leak", "symlink", "missing"])
def test_no_pass_or_content_echo_on_critical_failure(delivery, issue):
    note = delivery / "note.docx"
    if issue == "duplicate":
        (delivery / "client-secret.DOCX").write_bytes(note.read_bytes())
    elif issue == "broken":
        note.write_bytes(b"client-secret")
    elif issue == "symlink":
        target = delivery.parent / "client-secret"
        note.rename(target)
        note.symlink_to(target)
    elif issue == "missing":
        note.unlink()
    else:
        doc = Document(note)
        doc.sections[0].footer.paragraphs[0].text = bench.MARKER
        doc.save(note)
    report = bench.score(delivery)
    assert not report["passed"] and report["score"] == 0
    assert "client-secret" not in json.dumps(report) and bench.MARKER not in json.dumps(report)
