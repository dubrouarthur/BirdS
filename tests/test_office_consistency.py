"""Reconcile a real quote across three native files using Bird's Office tools, offline."""

import re
from zipfile import ZipFile

import pytest
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation

from birds.canvas import birddeck, birddoc, birdsheet
from birds.harness import officetools
from birds.harness.agent import Run
from birds.harness.config import Config, Context
from birds.harness.tools.files import read_file
from birds.harness.workbook.formula import Engine
from birds.harness.workbook.model import open_book


def _quote(folder):
    head = ["Poste", "Quantité", "Prix unitaire", "Montant"]
    book = birdsheet.Book("Budget", folder=str(folder))
    sheet = book.sheet("Ventes")
    formula = "=[Quantité]*[Prix unitaire]"
    sheet.table("Charges", head, [["Ateliers", 8, 12.5, formula], ["Matériel", 4, 25, formula]],
                formats={"Quantité": "int", "Prix unitaire": "eur2", "Montant": "eur2"}, total={"Montant": "sum"})
    book.save("ventes.xlsx")

    # Both items cost the same initially. A global replacement would corrupt the second one.
    rows = [["Ateliers", "8", "12,50 €", "100,00 €"], ["Matériel", "4", "25,00 €", "100,00 €"],
            ["Total", "", "", "200,00 €"]]
    doc = birddoc.Doc("Budget", kind="memo", folder=str(folder))
    doc.heading("Prévision de mai")
    doc.table(head, rows)
    doc.save("note.docx")
    deck = birddeck.Deck("Budget", folder=str(folder))
    deck.cover()
    deck.table("Prévision de mai", head, rows, notes="Référence historique de 100,00 €.")
    deck.save("plan.pptx")


def _edit(ctx, path, operations, outline):
    original = path.read_bytes()
    revision = next(line.split("=", 1)[1] for line in outline.splitlines() if line.startswith("base_revision="))
    args = {"path": path.name, "base_revision": revision, "operations": operations}
    officetools.edit(None, args, Run(lang="fr"), ctx)
    edited = path.parent / ctx.files[-1]
    assert edited.name == f"{path.stem}-v2{path.suffix}"
    assert path.read_bytes() == original
    report = ctx.office_reports[-1]["report"]
    assert not report["refused"] and not report["counts"]["added"] and not report["counts"]["removed"]
    return edited


@pytest.mark.parametrize(("price", "subtotal", "total"), [(18.75, "150,00 €", "250,00 €"), (10.05, "80,40 €", "180,40 €")])
def test_price_change_is_recalculated_and_carried_into_the_two_native_tables(tmp_path, price, subtotal, total):
    _quote(tmp_path)
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    outline = read_file({"path": "ventes.xlsx"}, ctx)
    assert "=SUM(E5:E6) (= 200)" in outline
    xlsx = _edit(ctx, tmp_path / "ventes.xlsx", [{"op": "set_value", "id": "Ventes!D5", "value": price}], outline)
    sheet = load_workbook(xlsx)["Ventes"]
    assert sheet["D5"].value == price and sheet["D5"].number_format == birdsheet.FORMATS["eur2"]
    assert [sheet[key].value for key in ("E5", "E6", "E7")] == ["=C5*D5", "=C6*D6", "=SUM(E5:E6)"]
    assert "Charges" in sheet.tables

    # Reopen the edited workbook. No model output, cached totals or external spreadsheet process.
    engine = Engine(open_book(xlsx))

    def euros(row, column):
        return f"{engine.value('Ventes', row, column):.2f} €".replace(".", ",")

    changes = {"r2.c3": euros(5, 4), "r2.c4": euros(5, 5), "r4.c4": euros(7, 5)}
    assert euros(6, 5) == "100,00 €" and not engine.unverified
    assert (changes["r2.c4"], changes["r4.c4"]) == (subtotal, total)
    updated = {}
    for name in ("note.docx", "plan.pptx"):
        outline = read_file({"path": name}, ctx)
        table = re.search(r"\[(t\d+|s2\.\d+)\] table ", outline)[1]
        ops = [{"op": "set_text", "id": f"{table}.{cell}", "text": value} for cell, value in changes.items()]
        updated[name] = _edit(ctx, tmp_path / name, ops, outline)
        assert total in read_file({"path": name}, ctx)  # The next turn sees v2 under the original name.

    doc, deck = Document(updated["note.docx"]), Presentation(updated["plan.pptx"])
    assert [p.text for p in doc.paragraphs if p.text] == ["Budget", "Prévision de mai"]
    assert len(deck.slides) == 2 and deck.slides[1].shapes.title.text == "Prévision de mai"
    slide_table, = (shape.table for shape in deck.slides[1].shapes if shape.has_table)
    for native in (doc.tables[0], slide_table):
        assert [[cell.text for cell in row.cells] for row in native.rows] == [
            ["Poste", "Quantité", "Prix unitaire", "Montant"],
            ["Ateliers", "8", f"{price:.2f} €".replace(".", ","), subtotal],
            ["Matériel", "4", "25,00 €", "100,00 €"],
            ["Total", "", "", total],
        ]
    for name, parts in (("note.docx", ["word/header1.xml", "word/footer1.xml"]),
                        ("plan.pptx", ["ppt/slides/slide1.xml", "ppt/notesSlides/notesSlide2.xml"])):
        with ZipFile(tmp_path / name) as before, ZipFile(updated[name]) as after:
            for part in parts:
                assert before.read(part) == after.read(part)
