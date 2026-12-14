"""One real workbook correction transferred to an existing deck through both Office tools.

The scripted caller reads the recalculated amount from the latest map, just as a model must.
An inserted chart is an editable snapshot of the PowerPoint table, not a live external link.
"""

import io
import re
import shutil
import subprocess
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Inches

from birds.harness import guard, officetools
from birds.harness.config import Config, Context
from tests.test_excel_revision import Run, native, sales
from tests.test_office_chart_insert import _make


def _existing_deck():
    raw, _ = _make("pptx", [["Ville", "Montant"], ["Lyon", "30 €"], ["Nancy", "28 €"], ["Dijon", "42 €"]])
    deck = Presentation(io.BytesIO(raw))
    last = deck.slides[1]
    last.notes_slide.notes_text_frame.text = "Préserver le contexte de la saison précédente."
    previous = CategoryChartData()
    previous.categories = ["Janvier", "Février", "Mars"]
    previous.add_series("Saison précédente", [4, 8, 12])
    last.shapes.add_chart(XL_CHART_TYPE.LINE, Inches(1), Inches(2), Inches(8), Inches(4), previous)
    data = io.BytesIO()
    deck.save(data)
    return data.getvalue()


def _read(ctx, name):
    path, version, files = officetools.resolve(ctx.config.workspace, name)
    text = officetools.read_map(ctx, path, version, files)
    return path, text, re.search(r"^base_revision=(\S+)", text, re.M)[1]


def _edit(ctx, name, revision, operations):
    args = {"path": name, "base_revision": revision, "operations": operations}
    officetools.edit(None, args, Run(), ctx)


def _media(deck):
    with ZipFile(io.BytesIO(deck)) as archive:
        assert len(archive.namelist()) == len(set(archive.namelist()))
        return {part: archive.read(part) for part in archive.namelist()
                if part.startswith(("ppt/embeddings/", "ppt/media/"))}


def _transfer(tmp_path):
    wb = sales()
    wb["Ventes"]["A4"] = "Dijon"
    book, deck = native(wb), _existing_deck()
    (tmp_path / "ventes.xlsx").write_bytes(book)
    (tmp_path / "bilan.pptx").write_bytes(deck)
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None, lang="fr")
    ctx.agent_first = True
    _, _, revision = _read(ctx, "ventes.xlsx")
    _edit(ctx, "ventes.xlsx", revision, [{"op": "set_value", "id": "Ventes!B2", "value": 25}])
    source, current, _ = _read(ctx, "ventes.xlsx")
    assert source.name == "ventes-v2.xlsx" and (tmp_path / "ventes.xlsx").read_bytes() == book
    lyon = re.search(r"^\[Ventes!A2:D2\] Lyon \| .*?\(= (\d+)\)", current, re.M)[1]
    assert int(lyon) == load_workbook(source, data_only=True)["Ventes"]["D2"].value == 75
    corrected = load_workbook(source)
    assert corrected["Ventes"]["D2"].value == "=B2*C2"
    assert corrected["Bilan"]._charts[0].series[0].val.numRef.numCache.pt[0].v == 75

    _, before, rev = _read(ctx, "bilan.pptx")
    table = re.search(r"^\[(s1\.\d+)\] table ", before, re.M)[1]
    target = table + ".r2.c2"
    assert f"[{table}.r2] Lyon | 30 €" in before
    correction = {"op": "set_text", "id": target, "text": f"{lyon} €"}
    insert = {"op": "insert_chart", "id": "s1", "table": table, "title": "Billetterie par ville", "kind": "column"}
    # The insert tool requires the saved table, never an unverified pending edit.
    with pytest.raises(guard.ToolError, match="separate call"):
        _edit(ctx, "bilan.pptx", rev, [correction, insert])
    assert _read(ctx, "bilan.pptx")[2] == rev
    _edit(ctx, "bilan.pptx", rev, [correction])
    intermediate, view, v2 = _read(ctx, "bilan.pptx")
    assert intermediate.name == "bilan-v2.pptx" and f"[{table}.r2] Lyon | 75 €" in view
    _edit(ctx, "bilan.pptx", v2, [insert])
    delivered, view, _ = _read(ctx, "bilan.pptx")
    assert delivered.name == "bilan-v3.pptx" and f"[{table}.r2] Lyon | 75 €" in view
    assert (tmp_path / "bilan.pptx").read_bytes() == deck
    with pytest.raises(guard.ToolError, match="changed"):
        _edit(ctx, "bilan.pptx", rev, [{"op": "set_text", "id": target, "text": "30 €"}])
    assert _read(ctx, "bilan.pptx")[0] == delivered
    return deck, delivered


def test_recalculated_map_to_existing_slide_and_embedded_workbook(tmp_path):
    original, delivered = _transfer(tmp_path)
    before, after = _media(original), _media(delivered.read_bytes())
    assert len(before) == 2 and before.items() <= after.items()
    added, = after.keys() - before.keys()
    assert added.endswith(".xlsx")
    embedded = load_workbook(io.BytesIO(after[added]), data_only=True)
    assert list(embedded.active.values) == [(None, "Montant"), ("Lyon", 75), ("Nancy", 28), ("Dijon", 42)]
    first, chart_slide, last = Presentation(delivered).slides
    assert first.shapes.title.text == "Avant" and last.shapes.title.text == "Après"
    assert first.notes_slide.notes_text_frame.text == "Conserver ces notes."
    assert last.notes_slide.notes_text_frame.text == "Préserver le contexte de la saison précédente."
    pic, = (shape for shape in first.shapes if shape.shape_type == MSO_SHAPE_TYPE.PICTURE)
    assert (pic.left, pic.top, pic.width, pic.height) == tuple(map(Inches, [1, 5, 1, .8]))
    table, = (shape.table for shape in first.shapes if shape.has_table)
    assert table.cell(1, 1).text == "75 €"
    new, = (shape.chart for shape in chart_slide.shapes if shape.has_chart)
    old, = (shape.chart for shape in last.shapes if shape.has_chart)
    assert new.chart_type == XL_CHART_TYPE.COLUMN_CLUSTERED and tuple(new.series[0].values) == (75, 28, 42)
    assert old.chart_type == XL_CHART_TYPE.LINE and tuple(old.series[0].values) == (4, 8, 12)


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice required")
def test_impress_renders_updated_table_and_new_chart_between_original_slides(tmp_path):
    from pypdf import PdfReader

    _, path = _transfer(tmp_path)
    subprocess.run(["soffice", "--headless", "--norestore", f"-env:UserInstallation={(tmp_path / 'lo').as_uri()}",
                    "--convert-to", "pdf", "--outdir", str(tmp_path), str(path)],
                   capture_output=True, timeout=120, check=True)
    first, chart, last = (p.extract_text() for p in PdfReader(tmp_path / (path.stem + ".pdf")).pages)
    assert "Avant" in first and "75 €" in first and "30 €" not in first
    assert "Billetterie par ville" in chart and all(city in chart for city in ("Lyon", "Nancy", "Dijon"))
    assert "Après" in last and "Mars" in last
