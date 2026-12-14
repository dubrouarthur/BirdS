"""Insert from a real existing table in place. No rebuild or model-authored values."""
import io
import zipfile
from types import SimpleNamespace

import pytest
from docx import Document
from docx.shared import Cm
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from birds.canvas import office_chart_insert, officemap
from birds.harness import guard, officetools
from birds.harness.config import Config, Context

ROWS = [["Ville", "Matin", "Soir"], ["Nantes", "1 234,5 €", "90 €"], ["Rennes", "700 €", "840,25 €"]]


def _make(ext, rows=ROWS):
    pic = io.BytesIO()
    Image.new("RGB", (36, 24), "navy").save(pic, "PNG")
    pic.seek(0)
    if ext == "pptx":
        doc = Presentation()
        s = doc.slides.add_slide(doc.slide_layouts[5])
        s.shapes.title.text = "Avant"
        s.notes_slide.notes_text_frame.text = "Conserver ces notes."
        s.shapes.add_picture(pic, Inches(1), Inches(5), Inches(1), Inches(.8))
        shape = s.shapes.add_table(len(rows), len(rows[0]), Inches(1), Inches(2), Inches(8), Inches(2))
        table, source, after = shape.table, f"s1.{shape.shape_id}", "s1"
        doc.slides.add_slide(doc.slide_layouts[5]).shapes.title.text = "Après"
    else:
        doc = Document()
        doc.add_paragraph("Avant")
        doc.sections[0].header.paragraphs[0].text = "Conserver cet en-tête."
        table, source, after = doc.add_table(rows=len(rows), cols=len(rows[0])), "t1", "t1"
        doc.add_paragraph("Après")
        doc.add_picture(pic, width=Cm(1))
    for r, cells in enumerate(rows):
        for j, text in enumerate(cells):
            table.cell(r, j).text = text
    data = io.BytesIO()
    doc.save(data)
    op = dict(op="insert_chart", id=after, table=source, kind="column", title="Billetterie")
    return data.getvalue(), op


def _books(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert len(archive.namelist()) == len(set(archive.namelist()))
        return {n: archive.read(n) for n in archive.namelist() if "/embeddings/" in n}


@pytest.mark.parametrize("ext", ["pptx", "docx"])
def test_real_chat_tool_keeps_previous_versions_media_charts_and_sheet_values(tmp_path, ext):
    original, op = _make(ext)
    source = tmp_path / ("billetterie." + ext)
    source.write_bytes(original)
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    args = {"path": source.name, "operations": [op]}
    officetools.edit(None, args, SimpleNamespace(lang="fr", flagged=False), ctx)
    first = (tmp_path / "bird_out" / f"billetterie-v2.{ext}").read_bytes()
    assert source.read_bytes() == original
    facts = officemap.facts(first, source.name)
    assert facts["charts"] == facts["pictures"] == facts["tables"] == 1
    assert [row["type"] for row in officemap.report(original, first, source.name)["changes"]].count("chart") == 1
    books = _books(first)
    assert len(books) == 1
    wb = load_workbook(io.BytesIO(next(iter(books.values()))))
    assert list(wb.active.values) == [(None, "Matin", "Soir"), ("Nantes", 1234.5, 90), ("Rennes", 700, 840.25)]
    if ext == "pptx":
        prs = Presentation(io.BytesIO(first))
        assert len(prs.slides) == 3 and prs.slides[0].shapes.title.text == "Avant"
        assert prs.slides[2].shapes.title.text == "Après"
        assert prs.slides[0].notes_slide.notes_text_frame.text == "Conserver ces notes."
        chart, = (shape.chart for shape in prs.slides[1].shapes if shape.has_chart)
        assert tuple(chart.series[1].values) == (90, 840.25)
    else:
        doc = Document(io.BytesIO(first))
        assert doc.sections[0].header.paragraphs[0].text == "Conserver cet en-tête."
        assert doc.paragraphs[0].text == "Avant" and doc.paragraphs[3].text == "Après"
        assert doc.paragraphs[2]._p.xpath(".//c:chart")
        assert "chart: Billetterie" in officemap.outline(first, source.name)["text"]
    second_op = dict(op, kind="pie", columns=[1, 3])
    nxt, log = officemap.apply(first, source.name, [second_op])
    assert nxt, log
    assert officemap.facts(nxt, source.name)["charts"] == 2
    assert books.items() <= _books(nxt).items()
    if ext == "docx":
        ids = Document(io.BytesIO(nxt)).element.body.xpath(".//wp:docPr/@id")
        assert len(ids) == len(set(ids)) == 3


@pytest.mark.parametrize("ext", ["pptx", "docx"])
def test_partial_table_and_multiple_insertions_keep_request_order(tmp_path, ext):
    data, op = _make(ext, ROWS + [["Total", "1934,5 €", "930,25 €"]])
    name = "source." + ext
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    (tmp_path / name).write_bytes(data)
    with pytest.raises(guard.ToolError, match="totals"):
        officetools.edit(None, {"path": name, "operations": [op]}, SimpleNamespace(lang="fr"), ctx)
    assert not list((tmp_path / "bird_out").glob("*"))
    ops = [dict(op, columns=[1, 2], kind=k, title=k, first_row=2, last_row=3) for k in office_chart_insert.KINDS]
    after, log = officemap.apply(data, name, ops)
    assert after and all(line.startswith("insert_chart") for line in log), log
    assert len(_books(after)) == len(ops)
    if ext == "docx":
        titles = [p.text for p in Document(io.BytesIO(after)).paragraphs if "(€)" in p.text]
    else:
        prs = Presentation(io.BytesIO(after))
        titles = [s.text for slide in prs.slides for s in slide.shapes if s.has_text_frame and "(€)" in s.text]
    assert titles == [op["title"] + " (€)" for op in ops]


@pytest.mark.parametrize("params", [
    {"columns": [1, 1]}, {"columns": [0, 3]}, {"columns": [1, True]}, {"table": "bad"},
    {"rows": [["invented", 200]]}, {"kind": "guess"}, {"title": ""}, {"first_row": 1},
])
def test_bad_schema_cannot_supply_or_silently_change_values(params):
    _, operation = _make("docx")
    assert officemap.check_ops([dict(operation, **params)])


@pytest.mark.parametrize("row", [
    ["Nice", "250,00", "90 €"], ["Nice", "—", "12 €"], ["Nice", "3,600 €", "22 €"],
    ["=1+1", "20 €", "2 €"], ["Nantes", "25 €", "75 €"], ["Nice", "NaN", "2 €"],
])
def test_ambiguous_untrusted_and_missing_data_are_not_plotted(row):
    data, op = _make("docx", ROWS + [row])
    _, log = officemap.apply(data, "doc.docx", [op])
    assert len(log) == 1 and log[0].startswith("refused insert_chart")
