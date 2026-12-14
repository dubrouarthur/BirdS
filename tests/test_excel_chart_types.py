"""Linked Excel chart plots on creation, the Office tool and the spreadsheet patch path."""
import io
import json
import shutil
import subprocess
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook
from openpyxl.chart import BarChart, BubbleChart, LineChart, RadarChart, ScatterChart

from birds.canvas import birdsheet, excel_charts, officemap
from birds.harness import doccode
from birds.harness.workbook import export, model, ops, planner
from tests.test_excel_revision import native, sales

EXTRA = ("stacked_area", "percent_area", "stacked_bar", "percent_bar", "percent_column",
         "radar", "radar_filled", "scatter", "bubble", "combo")
ROWS = [["Aix", 12, 9, "=[Entrées]*2"], ["Lyon", 26, 19, "=[Entrées]*2"], ["Metz", 63, 26, "=[Entrées]*2"],
        ["Paris", 24, 21, "=[Entrées]*2"]]


def _create(folder, kinds):
    b = birdsheet.Book("Comparaisons", theme="alpine", folder=str(folder))
    src = b.sheet("L'atelier")
    src.table("Flux", ["Site", "Entrées", "Sorties", "Volume"], ROWS,
              formats={"Entrées": "int", "Sorties": "int", "Volume": "int"}, total=True)
    for k in kinds:
        sh = b.sheet(k)
        opt = {"sizes": {"Sorties": "Volume"}} if k == "bubble" else {}
        xy = k in excel_charts.XY
        sh.chart(k, "Flux", "Entrées" if xy else "Site", "Sorties" if xy or k in ("pie", "doughnut") else ["Entrées", "Sorties"],
                 title="Mesure " + k, **opt)
    return Path(b.save())


def test_native_excel_types_reopen_as_linked_plots(tmp_path):
    path = _create(tmp_path, EXTRA)
    b = load_workbook(path)
    assert b["L'atelier"]["E5"].value == "=C5*2"
    assert json.loads((tmp_path / "book.json").read_text())["charts"] == len(EXTRA)
    for index, kind in enumerate(EXTRA, 1):
        ch, = b[kind]._charts
        if kind in excel_charts.XY:
            assert isinstance(ch, BubbleChart if kind == "bubble" else ScatterChart)
            series, = ch.series
            assert series.xVal.numRef.f == "'L''atelier'!$C$5:$C$8"
            assert series.yVal.numRef.f == "'L''atelier'!$D$5:$D$8"
            if kind == "bubble":
                assert series.bubbleSize.numRef.f == "'L''atelier'!$E$5:$E$8"
                assert ch.sizeRepresents == "area"
            else:
                assert ch.scatterStyle == "marker" and series.marker.symbol and series.graphicalProperties.line.noFill
        else:
            assert [s.val.numRef.f for part in ch._charts for s in part.series] == [
                "'L''atelier'!$C$5:$C$8", "'L''atelier'!$D$5:$D$8"]
            assert ch.series[0].cat.numRef.f == "'L''atelier'!$B$5:$B$8"
        if kind.startswith("percent_"):
            assert ch.grouping == "percentStacked"
            # openpyxl 3.1.5 ignores the axes of areas on *read*. Check the actual saved XML.
            with ZipFile(path) as z:
                plot = ET.fromstring(z.read(f"xl/charts/chart{index}.xml"))
            axis = plot.find(".//{*}valAx")
            assert axis.find("{*}numFmt").get("formatCode") == "0%"
            assert axis.find("{*}scaling/{*}min").get("val") == "0"
            assert axis.find("{*}scaling/{*}max").get("val") == "1"
        if kind.startswith("stacked_"):
            assert ch.grouping == "stacked"
        if isinstance(ch, BarChart):
            assert ch.type == ("bar" if kind.endswith("_bar") else "col")
            if kind != "combo":
                assert ch.overlap == 100
        if kind.startswith("radar"):
            assert isinstance(ch, RadarChart)
            assert ch.radarStyle == ("filled" if kind == "radar_filled" else "marker")
        if kind == "combo":
            assert len(ch._charts) == 2 and isinstance(ch._charts[1], LineChart)
            assert ch._charts[1].y_axis.axId == ch.y_axis.axId
    with ZipFile(path) as z:
        combo = ET.fromstring(z.read(f"xl/charts/chart{len(EXTRA)}.xml"))
    assert [v.get("val") for v in combo.findall(".//{*}ser/{*}idx")] == ["0", "1"]
    assert len(combo.findall(".//{*}valAx")) == 1


@pytest.mark.parametrize("kind,x,ys,sizes,detail", [
    ("bubble", "X", "Y", None, "positive size"), ("bubble", "X", "Y", "Z", "positive"),
    ("scatter", "Site", "Y", None, "numeric"), ("combo", "Site", "Y", None, "two comparable"),
    ("percent_column", "Site", ["Y", "Z"], None, "zero total"), ("radar", "Site", "Y", None, "three"),
    ("line", "Site", [], None, "series"),
])
def test_bad_axes_are_not_silently_substituted(tmp_path, kind, x, ys, sizes, detail):
    b = birdsheet.Book("Flux", folder=str(tmp_path))
    sh = b.sheet("Data")
    sh.table("Flux", ["Site", "X", "Y", "Z"], [["A", 12, 0, 0], ["B", 29, 66, 3]])
    sh.chart(kind, "Flux", x, ys, sizes=sizes)
    with pytest.raises(birdsheet.BookError, match=detail):
        b.save()
    assert not (tmp_path / "out.xlsx").exists()


@pytest.mark.parametrize("kind", EXTRA)
def test_office_followups_refresh_native_xy_sizes_and_combo(kind):
    data = native(sales())
    xy = kind in excel_charts.XY
    values = "Ventes!B1:D4" if xy else "Ventes!A1:C4"
    source, log = officemap.apply(data, "x.xlsx", [{"op": "add_chart", "id": "Bilan!K3", "chart": kind,
                                                    "values": values}])
    assert log[0].startswith(f"add_chart {kind}")
    for value in (12, 24):
        source, log = officemap.apply(source, "x.xlsx", [{"op": "set_value", "id": "Ventes!B2", "value": value}])
        assert not any(line.startswith(("warning", "refused")) for line in log)
        wb = load_workbook(io.BytesIO(source))
        before, ch = wb["Bilan"]._charts
        assert before.series[0].val.numRef.numCache.pt[0].v == 3 * value
        if xy:
            s = ch.series[0]
            assert s.xVal.numRef.numCache.pt[0].v == value
            assert s.yVal.numRef.numCache.pt[0].v == 3
            if kind == "bubble":
                assert s.bubbleSize.numRef.numCache.pt[0].v == 3 * value
        else:
            assert ch.series[0].val.numRef.numCache.pt[0].v == value
            if kind == "percent_area":
                with ZipFile(io.BytesIO(source)) as z:
                    area = ET.fromstring(z.read("xl/charts/chart2.xml"))
                assert area.find(".//{*}valAx/{*}numFmt").get("formatCode") == "0%"
            if kind == "combo":
                assert ch._charts[1].series[0].val.numRef.numCache.pt[0].v == 3


@pytest.mark.parametrize("kind", ["bar", "hbar", "column", *EXTRA])
def test_patch_worksheet_export_preserves_orientation_and_links(kind):
    st = ops.State(model.book_from_openpyxl(sales(), "chart.xlsx"))
    data = "Ventes!B1:D4" if kind in excel_charts.XY else "Ventes!A1:C4"
    op = {"op": "add_chart", "data": data, "type": kind, "at": "H2"}
    ops.apply(st, ops.validate({"ops": [op]}, st))
    out, *_ = export.save(st)
    chart, = load_workbook(io.BytesIO(out))["Ventes"]._charts
    if isinstance(chart, BarChart):
        assert chart.type == ("bar" if kind in ("hbar", "stacked_bar", "percent_bar") else "col")
    if kind == "bubble":
        assert chart.series[0].bubbleSize.numRef.numCache.pt[0].v == 30
    if kind == "combo":
        assert chart._charts[1].series[0].val.numRef.numCache.pt[0].v == 3


def test_model_tools_share_the_extended_vocabulary():
    schema = json.dumps(planner.schema(ops.State(model.book_from_openpyxl(sales(), "chart.xlsx")), []))
    assert set(birdsheet.CHART_KINDS) == {excel_charts.ALIASES.get(k, k) for k in excel_charts.KINDS}
    for kind in EXTRA:
        assert kind in schema and kind in officemap.OP_SCHEMA["items"]["properties"]["chart"]["enum"]
        assert kind in doccode.GUIDE_EXCEL


def test_unsupported_chart_is_refused_not_drawn_as_bars():
    st = ops.State(model.book_from_openpyxl(sales(), "chart.xlsx"))
    action = {"op": "add_chart", "data": "Ventes!A1:C4", "type": "unknown"}
    with pytest.raises(ops.PatchError):
        ops.apply(st, ops.validate({"ops": [action]}, st))
    assert not st.wb["Ventes"]._charts


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice required")
def test_calc_can_render_all_the_new_chart_types(tmp_path):
    from pypdf import PdfReader

    path = _create(tmp_path, EXTRA)
    subprocess.run(["soffice", "--headless", "--norestore", f"-env:UserInstallation={(tmp_path / 'lo').as_uri()}",
                    "--convert-to", "pdf", "--outdir", str(tmp_path), str(path)],
                   capture_output=True, timeout=120, check=True)
    pages = [page.extract_text() for page in PdfReader(path.with_suffix(".pdf")).pages]
    for kind in EXTRA:
        assert any("Mesure " + kind in page for page in pages)
    assert all("###" not in p and "#REF!" not in p for p in pages)


@pytest.mark.parametrize("request_text,chart_type,source", [
    ("Ajoute un graphique à bulles", "bubble", "Ventes!B1:D4"),
    ("Fais un nuage de points", "scatter", "Ventes!B1:D4"),
    ("Plot a filled radar chart", "radar_filled", "Ventes!A1:D4"),
    ("Fais un graphique en aires empilées à 100 %", "percent_area", "Ventes!A1:D4"),
    ("Add a horizontal stacked bar chart", "stacked_bar", "Ventes!A1:D4"),
    ("Graphique combiné", "combo", "Ventes!A1:D4"),
])
def test_planner_keeps_the_requested_plot_and_numeric_x(request_text, chart_type, source):
    st = ops.State(model.book_from_openpyxl(sales(), "chart.xlsx"))
    plan = planner.rule_plan(st, request_text, [], selection={"sheet": "Ventes", "range": "A1:D4"})
    action, = plan["patch"]["ops"]
    assert action["op"] == "add_chart" and action["type"] == chart_type and action["data"] == source


@pytest.mark.parametrize("values, categories", [
    ("Ventes!A1:C4", None), ("Ventes!B2:C4", "Ventes!A2:A4"),
    ("Ventes!B1:C4", "Ventes!A1:A4"), ("Ventes!B2:B4,Ventes!C2:C4", None),
])
def test_office_categories_survive_headers_outside_or_inside_values(values, categories):
    op = {"op": "add_chart", "id": "Bilan!J2", "chart": "combo", "values": values}
    source, log = officemap.apply(native(sales()), "chart.xlsx", [op | ({"categories": categories} if categories else {})])
    assert log[0].startswith("add_chart combo")
    ch = load_workbook(io.BytesIO(source))["Bilan"]._charts[-1]
    assert [part.series[0].cat.strRef.f for part in ch._charts] == ["'Ventes'!$A$2:$A$4"] * 2
    assert [part.series[0].val.numRef.f for part in ch._charts] == ["'Ventes'!$B$2:$B$4", "'Ventes'!$C$2:$C$4"]


def test_office_xy_never_treats_the_first_observation_as_a_header_or_coerces_text():
    action = {"op": "add_chart", "id": "Bilan!L2", "chart": "scatter", "values": "Ventes!B3:C4"}
    source, log = officemap.apply(native(sales()), "chart.xlsx", [action])
    assert log[0].startswith("add_chart scatter")
    ch = load_workbook(io.BytesIO(source))["Bilan"]._charts[-1]
    assert ch.series[0].xVal.numRef.f == "'Ventes'!$B$3:$B$4" and ch.series[0].tx is None
    rejected, log = officemap.apply(source, "chart.xlsx", [action | {"values": "Ventes!A1:C4"}])
    assert log[0].startswith("refused add_chart") and "numeric" in log[0]
    assert len(load_workbook(io.BytesIO(rejected))["Bilan"]._charts) == 2
