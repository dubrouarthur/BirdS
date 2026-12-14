"""Charts stay bound to the embedded data through rendering, reopening and value corrections."""

import io
import json
import shutil
import subprocess

import openpyxl
import pytest
from PIL import Image
from pptx import Presentation
from pptx.chart.data import BubbleChartData, XyChartData
from pptx.enum.chart import XL_CHART_TYPE as XL

from birds.canvas import birddeck
from birds.harness import deckrender

KINDS = {
    "area": XL.AREA, "stacked_area": XL.AREA_STACKED, "percent_area": XL.AREA_STACKED_100,
    "stacked_bar": XL.BAR_STACKED, "percent_bar": XL.BAR_STACKED_100, "percent_column": XL.COLUMN_STACKED_100,
    "radar": XL.RADAR, "radar_filled": XL.RADAR_FILLED, "scatter": XL.XY_SCATTER, "bubble": XL.BUBBLE,
}
MONTHS = ["Janv.", "Fév.", "Mars", "Avril", "Mai", "Juin"]
VALUES = {"Réseau": [10, 25, 30, 18, 40, 47], "Direct": [15, 8, 18, 17, 27, 42]}
XS = [-2.5, 1, 2, 4, 8, 12]
SIZES = {"Réseau": [12, 25, 33, 45, 20, 17], "Direct": [27, 18, 21, 30, 15, 32]}


@pytest.fixture(scope="module")
def plots(tmp_path_factory):
    folder = tmp_path_factory.mktemp("plots")
    deck = birddeck.Deck("Ventes par canal", folder=folder, theme="atlas")
    deck.cover()
    for kind in KINDS:
        extra = {}
        columns = MONTHS
        title = "Ventes mensuelles par canal"
        message = {
            "area": "Le canal direct atteint 42 k€ en juin.",
            "stacked_area": "Les deux canaux totalisent 89 k€ en juin.",
            "percent_area": "Le réseau représente 10 k€ sur les 25 k€ de janvier.",
            "stacked_bar": "En avril, le réseau devance le direct de 1 k€.",
            "percent_bar": "En mars, le direct contribue à hauteur de 18 k€ sur 48 k€.",
            "percent_column": "Le réseau est majoritaire à partir de février.",
        }.get(kind)
        if kind.startswith("radar"):
            columns = ["Nord", "Ouest", "Sud", "Est", "Centre", "Littoral"]
            title = "Ventes trimestrielles par région"
            message = ("Le canal direct atteint 42 k€ sur le littoral." if kind == "radar" else
                       "Dans le Nord, la vente directe dépasse le réseau de 5 k€.")
        if kind in ("scatter", "bubble"):
            columns = XS
            extra["x_label"] = "Écart de délai (jours)"
            title, message = "Ventes et délais", "Chaque point représente une agence."
            if kind == "bubble":
                extra["sizes"] = SIZES
                message = "La surface indique le nombre de contrats."
        deck.chart(title, kind, columns, VALUES, unit="k€", message=message, source="Données fictives", **extra)
    deck.save(sources_slide=False)
    return folder


def _chart(slide):
    result, = [s.chart for s in slide.shapes if s.has_chart]
    return result


@pytest.mark.parametrize("kind", KINDS)
def test_native_plot_reopens_with_raw_excel_values_and_valid_axis_references(plots, kind):
    slide = Presentation(plots / "out.pptx").slides[list(KINDS).index(kind) + 1]
    chart = _chart(slide)
    assert chart.chart_type == KINDS[kind]
    assert {s.name: list(s.values) for s in chart.series} == VALUES
    xpath = chart._chartSpace.xpath
    axes = [int(e.get("val")) for e in xpath(".//c:axId")]
    assert len(set(axes)) == 2 and all(0 <= n < 2**31 for n in axes)
    assert set(axes) == {int(e.get("val")) for e in xpath(".//c:crossAx")}
    assert not xpath(".//c:radarChart/c:ser/c:smooth")
    workbook = openpyxl.load_workbook(io.BytesIO(chart.part.chart_workbook.xlsx_part.blob), data_only=True)
    assert [workbook.active.cell(i, 2).value for i in range(2, 8)] == VALUES["Réseau"]
    if kind in ("scatter", "bubble"):
        assert not xpath(".//c:catAx") and len(xpath(".//c:valAx")) == 2
        assert [workbook.active.cell(i, 1).value for i in range(2, 8)] == XS
        assert chart.category_axis.axis_title.text_frame.text == "Écart de délai (jours)"
        assert [float(p.text) for p in xpath(".//c:xVal//c:pt/c:v")] == XS * 2
        assert all(c.text == "General" for c in xpath(".//c:xVal//c:formatCode|.//c:bubbleSize//c:formatCode"))
        if kind == "bubble":
            assert [workbook.active.cell(i, 3).value for i in range(2, 8)] == SIZES["Réseau"]
            assert [float(p.text) for p in xpath(".//c:bubbleSize//c:pt/c:v")] == sum(SIZES.values(), [])
    else:
        assert [workbook.active.cell(i, 3).value for i in range(2, 8)] == VALUES["Direct"]
    if kind.startswith("percent_"):
        assert xpath('.//c:grouping[@val="percentStacked"]')
        assert chart.value_axis.tick_labels.number_format == "0%"
        assert chart.value_axis.minimum_scale == 0 and chart.value_axis.maximum_scale == 1
    if kind in ("percent_bar", "stacked_bar"):
        assert chart.category_axis.reverse_order and chart.plots[0].overlap == 100
    if kind in ("area", "radar_filled", "bubble"):
        assert len(xpath(".//c:ser/c:spPr/a:solidFill/a:srgbClr/a:alpha")) == len(VALUES)


@pytest.mark.parametrize("kind", ["scatter", "bubble"])
def test_fix_updates_the_requested_y_at_the_same_x_not_another_point(plots, tmp_path, kind):
    index = list(KINDS).index(kind) + 1
    before = Presentation(plots / "out.pptx")
    assert deckrender._chart_edit(lambda: (before.slides, before.slides), index + 1, "47", "42")
    modified = Presentation(plots / "out.pptx")
    data = BubbleChartData() if kind == "bubble" else XyChartData()
    for name, ys in VALUES.items():
        series = data.add_series(name)
        for i, (x, y) in enumerate(zip(XS, ys, strict=True)):
            extra = (SIZES[name][i],) if kind == "bubble" else ()
            series.add_data_point(x, 42 if y == 47 else y, *extra)
    _chart(modified.slides[index]).replace_data(data)
    modified.save(tmp_path / "edit.pptx")
    after = Presentation(tmp_path / "edit.pptx")
    assert _chart(after.slides[index]).series[0].values[-1] == 42
    assert not deckrender._chart_edit(lambda: (before.slides, after.slides), index + 1, "47", "42")


@pytest.mark.parametrize(("kind", "columns", "ys", "sizes"), [
    ("scatter", ["1", "3"], [1, 2], None), ("scatter", [1, False], [1, 2], None),
    ("scatter", [2, float("inf")], [3, 5], None), ("bubble", [1, 2], [3, 5], None),
    ("bubble", [1, 2], [3, 5], {"Nord": [1, 0]}), ("bubble", [1, 2], [3, 5], {"Nord": [10]}),
    ("radar", ["A", "B"], [1, 2], None), ("radar_filled", ["A", "B", "C"], [1, -2, 3], None),
    ("area", ["A"], [1], None), ("percent_area", ["A", "B"], [2, 0], None),
    ("percent_column", ["A", "B"], [-1, 2], None), ("percent_bar", ["A", "B"], [0, 3], None),
])
def test_invalid_coordinates_and_undefined_proportions_do_not_produce_a_file(tmp_path, kind, columns, ys, sizes):
    deck = birddeck.Deck("Bilan", folder=tmp_path)
    deck.cover()
    deck.chart("Évolution des ventes", kind, columns, {"Nord": ys}, sizes=sizes)
    with pytest.raises(birddeck.DeckError):
        deck.save()
    assert not (tmp_path / "out.pptx").exists()


@pytest.mark.skipif(not all(shutil.which(exe) for exe in ("soffice", "pdftoppm", "pdftotext")),
                    reason="LibreOffice and Poppler are required")
def test_all_ten_native_plots_render_with_their_series_and_visible_marks(plots):
    subprocess.run(["soffice", "-env:UserInstallation=" + (plots / "profile").as_uri(), "--headless",
                    "--convert-to", "pdf", "out.pptx"], cwd=plots, check=True, timeout=40)
    subprocess.run(["pdftoppm", "-scale-to", "1024", "-jpeg", "out.pdf", "page"], cwd=plots,
                   check=True, timeout=30)
    text = subprocess.check_output(["pdftotext", "-layout", "out.pdf", "-"], cwd=plots, timeout=10).decode()
    pages = text.split("\f")
    shots = [p.read_bytes() for p in sorted(plots.glob("page-*.jpg"))]
    assert len(shots) == 1 + len(KINDS)
    manifest = json.loads((plots / "deck.json").read_text())
    assert not deckrender.check((plots / "out.pptx").read_bytes(), manifest, shots, "11 slides", suggestions=[])
    for index, kind in enumerate(KINDS, 1):
        assert all(name in pages[index] for name in VALUES)
        if kind.startswith("percent_"):
            assert "100%" in pages[index].replace(" ", "")
        if kind in ("scatter", "bubble"):
            assert "Écart de délai (jours)" in pages[index]
        with Image.open(io.BytesIO(shots[index])) as sheet:
            # Inspect the plot interior without relying on title or legend ink.
            area = sheet.crop((80, 175, 530 if kind.startswith("radar") else 966, 385))
            colors = area.getcolors(area.width * area.height)
            assert sum(n for n, rgb in colors if max(rgb) - min(rgb) > 40) > 100, kind
