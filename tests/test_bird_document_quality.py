"""Offline production writers and reviewers, exercised on re-opened Office files."""

import json
from io import BytesIO

import pytest
from docx import Document
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE

from birds import office_check
from birds.canvas import birddeck, birddoc
from birds.harness import deckrender, office_evidence
from birds.harness.workbook import export, model, ops


def _bytes(document):
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def _sales():
    book = Workbook()
    sheet = book.active
    sheet.title = "Ventes"
    sheet.append(["Agence", "Quantité", "PU", "CA"])
    for i, (city, qty, price) in enumerate([("Paris", 2, 45), ("Lyon", 0, 10), ("Lille", -1, 20)], 2):
        sheet.append([city, qty, price, f"=B{i}*C{i}"])
    report = book.create_sheet("Bilan")
    report["A1"] = "=SUM(Ventes!$D$2:$D$4)"
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=4, min_row=1, max_row=4), titles_from_data=True)
    chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=4))
    report.add_chart(chart, "B2")
    return _bytes(book)


def _edit(data, *changes):
    # Rebuild state from the actual download, including chart links and formulas.
    book = load_workbook(BytesIO(data))
    state = ops.State(model.book_from_openpyxl(book, "ventes.xlsx"))
    for change in changes:
        ops.apply(state, ops.validate({"ops": [change]}, state))
    raw, _, _, report = export.save(state)
    assert not report["lost"]
    return raw


def test_row_insertion_preserves_the_gap_then_recalculates_both_views():
    raw = _edit(_sales(), {"op": "insert_rows", "sheet": "Ventes", "at": 3, "count": 1})
    reopened = load_workbook(BytesIO(raw))
    chart, = reopened["Bilan"]._charts
    ref = chart.series[0].val.numRef
    assert ref.f == "'Ventes'!$D$2:$D$5"
    assert [(p.idx, p.v) for p in ref.numCache.pt] == [(0, 90), (2, 0), (3, -20)]
    raw = _edit(raw, {"op": "set_values", "range": "Ventes!A3:C3", "values": [["Tours", 4, 15]]},
                {"op": "set_formula", "range": "Ventes!D3", "formula": "=B3*C3"})
    formulas = load_workbook(BytesIO(raw))
    values = load_workbook(BytesIO(raw), data_only=True)
    assert formulas["Bilan"]["A1"].value == "=SUM(Ventes!$D$2:$D$5)"
    assert values["Bilan"]["A1"].value == 130
    series, = formulas["Bilan"]._charts[0].series
    assert [p.v for p in series.val.numRef.numCache.pt] == [90, 60, 0, -20]
    assert [p.v for p in series.cat.strRef.strCache.pt] == ["Paris", "Tours", "Lyon", "Lille"]


def test_chart_and_formula_follow_a_renamed_source_after_column_insertion():
    raw = _edit(_sales(), {"op": "insert_cols", "sheet": "Ventes", "at": "B", "count": 1})
    raw = _edit(raw, {"op": "rename_sheet", "name": "Ventes", "new_name": "L'été"})
    book = load_workbook(BytesIO(raw))
    assert book["L'été"]["E4"].value == "=C4*D4"
    assert book["Bilan"]["A1"].value == "=SUM('L''été'!$E$2:$E$4)"
    assert load_workbook(BytesIO(raw), data_only=True)["Bilan"]["A1"].value == 70
    series, = book["Bilan"]._charts[0].series
    assert series.val.numRef.f == "'L''été'!$E$2:$E$4"
    assert series.cat.strRef.f == "'L''été'!$A$2:$A$4"
    assert series.tx.strRef.f == "'L''été'!E1"


def test_an_existing_chart_on_the_wrong_sheet_cannot_fulfil_the_contract():
    plan = {"sheets": [{"name": "Bilan", "blocks": [{"kind": "chart"}]}], "charts": 1}
    raw = _edit(_sales())
    assert office_evidence.content_issue(raw, "xlsx", plan, {}) is None
    book = load_workbook(BytesIO(raw))
    book["Ventes"].add_chart(book["Bilan"]._charts.pop(), "H1")
    moved = _bytes(book)
    assert office_check._check(moved, "xlsx", ["Bilan"], 1) is None
    assert office_evidence.content_issue(moved, "xlsx", plan, {})[0] == "incomplete"


def test_hidden_inputs_cannot_mask_an_empty_dashboard_but_zero_is_data():
    book = load_workbook(BytesIO(_sales()))
    book["Ventes"].sheet_state = "hidden"
    book["Bilan"]._charts.clear()
    book["Bilan"]["A1"] = " \u200b\ufeff "
    assert office_check._check(_bytes(book), "xlsx", ["Bilan"], 0)[0] == "empty"
    book["Bilan"]["A1"] = 0
    assert office_check._check(_bytes(book), "xlsx", ["Bilan"], 0) is None


def _deck(folder, *, label_x=None):
    deck = birddeck.Deck("Revue des ventes", folder=folder)
    deck.cover()
    if label_x is None:
        deck.chart("Évolution du résultat", "column", ["Paris", "Lyon", "Lille"], {"Solde": [90, 0, -20]}, unit="€")
    else:
        deck.custom("Quotas")
        deck.label("Paris", 10, 30, 30, 10)
        deck.label("Lyon", label_x, 30, 30, 10)
    deck.save(sources_slide=False)
    return (folder / "out.pptx").read_bytes(), json.loads((folder / "deck.json").read_text(encoding="utf-8"))


def test_label_collision_names_both_regions_then_clears_after_relayout(tmp_path):
    raw, plan = _deck(tmp_path, label_x=20)
    issues = deckrender.check(raw, plan, [], suggestions=[])
    assert any("slide 2" in i and "overlap" in i and "Paris" in i and "Lyon" in i for i in issues)
    raw, plan = _deck(tmp_path, label_x=60)
    assert not deckrender.check(raw, plan, [], suggestions=[])


def test_native_chart_keeps_its_live_workbook_and_signed_series(tmp_path):
    raw, plan = _deck(tmp_path)
    assert office_evidence.content_issue(raw, "pptx", plan, {"slides": 2}) is None
    frame, = (s for s in Presentation(BytesIO(raw)).slides[1].shapes if s.has_chart)
    workbook = frame.chart.part.chart_workbook.xlsx_part.blob
    rows = list(load_workbook(BytesIO(workbook), data_only=True).active.values)
    assert rows[1:] == [("Paris", 90), ("Lyon", 0), ("Lille", -20)]
    assert frame.chart.series[0].values == tuple(r[1] for r in rows[1:])


def test_opaque_panel_hides_a_chart_only_when_painted_last(tmp_path):
    raw, plan = _deck(tmp_path)
    prs = Presentation(BytesIO(raw))
    slide = prs.slides[1]
    frame, = (s for s in slide.shapes if s.has_chart)
    panel = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, frame.left, frame.top, frame.width, frame.height)
    panel.fill.solid()
    panel.fill.fore_color.rgb = RGBColor(255, 255, 255)
    issues = deckrender.check(_bytes(prs), plan, [], suggestions=[])
    assert any("slide 2" in i and "chart" in i and "fully hidden" in i for i in issues)
    frame.element.addprevious(panel.element)
    assert not deckrender.check(_bytes(prs), plan, [], suggestions=[])


def test_notes_alone_do_not_count_as_the_promised_third_slide(tmp_path):
    raw, plan = _deck(tmp_path)
    prs = Presentation(BytesIO(raw))
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.notes_slide.notes_text_frame.text = "Décision approuvée."
    plan["slides"].append({"title": "Décision"})
    code, message = office_evidence.content_issue(_bytes(prs), "pptx", plan, {"slides": 3}, "fr")
    assert code == "incomplete" and "3" in message
    slide.shapes.add_textbox(300000, 300000, 3000000, 600000).text = "Décision approuvée."
    assert office_evidence.content_issue(_bytes(prs), "pptx", plan, {"slides": 3}, "fr") is None


def test_navigation_targets_distinguish_repeated_section_titles(tmp_path):
    doc = birddoc.Doc("Évaluation", folder=tmp_path)
    doc.toc()
    for city in ("Paris", "Lyon"):
        doc.heading(city)
        doc.heading("Résultat", 2)
        doc.para("Contrôle terminé.")
    saved = Document(doc.save())
    root = saved.element
    anchors = root.xpath(".//w:hyperlink/@w:anchor")
    targets = root.xpath(".//w:bookmarkStart/@w:name")
    fields = [t.split()[1] for t in root.xpath(".//w:instrText/text()") if "PAGEREF" in t]
    assert len(set(anchors)) == 4 and anchors == targets == fields
    assert [p.text for p in saved.paragraphs if p.style.name == "Heading 2"] == ["Résultat", "Résultat"]


def test_long_word_table_has_repeating_headers_intact_rows_and_signed_totals(tmp_path):
    doc = birddoc.Doc("Résultats", folder=tmp_path)
    rows = [[f"Agence {i}", "1 200 €" if i % 2 else "-20 €"] for i in range(60)]
    doc.table(["Agence", "Résultat"], rows, total=True)
    table, = Document(doc.save()).tables
    assert len(table.rows) == 62
    assert table.rows[0]._tr.xpath("./w:trPr/w:tblHeader")
    assert all(r._tr.xpath("./w:trPr/w:cantSplit") for r in table.rows)
    assert [r.cells[0].text for r in table.rows[1:-1]] == [r[0] for r in rows]
    assert "".join(table.rows[-1].cells[1].text.split()) == "35400€"


def test_incoherent_heading_hierarchy_never_publishes_a_draft(tmp_path):
    doc = birddoc.Doc("Dossier", folder=tmp_path)
    doc.heading("Résultats")
    doc.heading("Détail", 3)
    doc.para("Coût validé.")
    with pytest.raises(birddoc.DocError, match="skip a level"):
        doc.save()
    assert not list(tmp_path.glob("*.docx"))


def test_footer_and_empty_table_do_not_replace_the_body_of_a_memo():
    doc = Document()
    doc.sections[0].footer.paragraphs[0].text = "Diffusion restreinte"
    cell = doc.add_table(rows=1, cols=1).cell(0, 0)
    cell.text = "\u200b\ufeff"
    assert office_check._check(_bytes(doc), "docx", [], 0)[0] == "empty"
    cell.text = "Budget approuvé"
    assert office_check._check(_bytes(doc), "docx", [], 0) is None
