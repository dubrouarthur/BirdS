"""Preview the actual cached PowerPoint series, independently of the source workbook."""

from io import BytesIO
from zipfile import ZipFile

import pytest
from lxml import etree as ET
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from birds.canvas.birddeck import CHART_KINDS, Deck
from birds.web.kpi_deck import _plot
from birds.web.native_chart import chart_spec


def _xml(doc):
    output = BytesIO()
    doc.save(output)
    with ZipFile(output) as archive:
        return ET.fromstring(archive.read("ppt/charts/chart1.xml"))


@pytest.fixture(scope="module")
def native_deck(tmp_path_factory):
    folder = tmp_path_factory.mktemp("charts")
    deck = Deck("La tour Eiffel", folder=folder, theme="dune")
    deck.cover()
    for kind in CHART_KINDS:
        categories = [1, 2, 3] if kind in ("scatter", "bubble") else ["1er", "2e", "3e"]
        deck.chart("Les étages", kind, categories, {"Hauteur": [57, 115, 276]}, unit="m",
                   sizes={"Hauteur": [5, 4, 1]} if kind == "bubble" else None)
    deck.save(sources_slide=False)
    with ZipFile(folder / "out.pptx") as archive:
        return {kind: ET.fromstring(archive.read(f"ppt/charts/chart{i}.xml"))
                for i, kind in enumerate(CHART_KINDS, 1)}


@pytest.mark.parametrize("kind", CHART_KINDS)
def test_real_birddeck_series_and_colours(native_deck, kind):
    expected = {"stacked": "column", "radar_filled": "radar"}.get(kind, kind.split("_")[-1])
    chart = chart_spec(native_deck[kind], {})
    assert chart["kind"] == expected
    assert bool(chart.get("stacked")) == kind.startswith(("stacked", "percent_"))
    assert bool(chart.get("percent")) == kind.startswith("percent_")
    assert chart["unit"] == "m"
    series, = chart["series"]
    assert series["name"] == "Hauteur" and series["values"] == [57, 115, 276]
    if kind in ("pie", "doughnut"):
        assert len(set(series["colors"])) == 3
    else:
        assert series["color"].startswith("#")
    if kind in ("bubble", "scatter"):
        assert series["x"] == [1, 2, 3]
        if kind == "bubble":
            assert series["sizes"] == [5, 4, 1]
    else:
        assert chart["labels"] == ["1er", "2e", "3e"]


def test_sparse_years_are_not_serial_numbers_or_interpolated_observations():
    doc = Presentation()
    _plot(doc.slides.add_slide(doc.slide_layouts[6]), ["2020", "2023", "2024"], [("Loyer", [14, 15, 21])], trend=True)
    chart = chart_spec(_xml(doc), {})
    assert chart["labels"] == ["2020", "2023", "2024"]
    assert chart["series"][0]["x"] == [2020, 2023, 2024]
    assert chart["series"][0]["values"] == [14, 15, 21]


def test_ordinary_powerpoint_chart_with_a_gap_title_and_percentage():
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    data = CategoryChartData(number_format="0.0%")
    data.categories = ["A", "B", "C"]
    data.add_series("Janvier", [0.2, None, 0])
    data.add_series("Février", [-0.08, 0.3, 0.01])
    chart = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, Inches(6), Inches(3), data).chart
    chart.has_title = chart.has_legend = True
    chart.chart_title.text_frame.text = "Évolution des ventes"
    parsed = chart_spec(_xml(doc), {})
    assert parsed["title"] == "Évolution des ventes"
    assert parsed["legend"] is True and parsed["format"] == "percent"
    assert [s["values"] for s in parsed["series"]] == [[0.2, None, 0], [-0.08, 0.3, 0.01]]


def _plot_xml(content):
    return ET.fromstring(f"""<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"
      xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
      <c:chart><c:plotArea>{content}</c:plotArea></c:chart></c:chartSpace>""")


LITERAL = """
<c:ser><c:tx><c:v>Effectifs</c:v></c:tx>
  <c:spPr><a:solidFill><a:schemeClr val="accent1"/></a:solidFill></c:spPr>
  <c:cat><c:strLit><c:ptCount val="3"/><c:pt idx="0"><c:v>A</c:v></c:pt><c:pt idx="2"><c:v>C</c:v></c:pt></c:strLit></c:cat>
  <c:val><c:numLit><c:formatCode>0 "%"</c:formatCode><c:ptCount val="3"/>
    <c:pt idx="2"><c:v>22</c:v></c:pt><c:pt idx="0"><c:v>4</c:v></c:pt></c:numLit></c:val>
</c:ser>"""


def test_read_indexed_literals_and_substitute_only_valid_palette_colours():
    root = _plot_xml(f"<c:lineChart>{LITERAL}</c:lineChart>")
    parsed = chart_spec(root, {"accent1": "#Aa32ac"})
    assert parsed["unit"] == "%" and "format" not in parsed
    assert parsed["labels"] == ["A", "", "C"]
    assert parsed["series"] == [{"name": "Effectifs", "values": [4, None, 22], "color": "#Aa32ac"}]
    assert "color" not in chart_spec(root, {"accent1": "url(other)"})["series"][0]


@pytest.mark.parametrize("plot", [
    f"<c:lineChart>{LITERAL}</c:lineChart><c:areaChart>{LITERAL}</c:areaChart>",
    f"<c:stockChart>{LITERAL}</c:stockChart>",
    f"<c:pieChart>{LITERAL * 2}</c:pieChart>",
    f"<c:lineChart>{LITERAL * 9}</c:lineChart>",
    "<c:lineChart><c:ser><c:val><c:numRef><c:f>Sheet1!B1:B3</c:f></c:numRef></c:val></c:ser></c:lineChart>",
])
def test_no_partial_or_invented_chart(plot):
    assert chart_spec(_plot_xml(plot), {}) is None


@pytest.mark.parametrize(("old", "new"), [
    ("22", "NaN"), ("22", "inf"), ("22", "1e309"), ("22", "1e-400"), ("22", "=SUM(A1)"),
    ('idx="2"', 'idx="3"'), ('idx="2"', 'idx="0"'), ('val="3"', 'val="65"'),
    ('idx="2"', 'idx="-1"'), ("Effectifs", "A" * 170),
])
def test_invalid_or_excessive_points_fall_back(old, new):
    assert chart_spec(_plot_xml(f"<c:lineChart>{LITERAL.replace(old, new)}</c:lineChart>"), {}) is None


def test_a_native_preview_is_derived_from_the_cache_without_altering_the_package(tmp_path):
    from birds.web.native_slides import process

    deck = Deck("La tour Eiffel", folder=tmp_path, theme="dune")
    deck.cover()
    deck.bullets("Le projet", ["La construction", "Le concours"])
    deck.chart("Une prouesse technique, étage par étage", "column", ["1er", "2e", "3e"],
               {"Hauteur": [57, 115, 276]}, unit="m", message="Le troisième étage culmine à 276 m.")
    deck.save(sources_slide=False)
    source = (tmp_path / "out.pptx").read_bytes()
    untouched, blocks = process(source, [])
    assert untouched == source
    block, = [b for b in blocks if b.get("label") == "chart"]
    assert block["page"] == 3 and block["chart"]["series"][0]["values"] == [57, 115, 276]
    moved, blocks = process(source, [{"id": block["id"], "x": 0.1}])
    assert next(b["chart"] for b in blocks if b.get("label") == "chart") == block["chart"]
    with ZipFile(BytesIO(source)) as before, ZipFile(BytesIO(moved)) as after:
        for part in before.namelist():
            if part.startswith(("ppt/charts/", "ppt/embeddings/")):
                assert before.read(part) == after.read(part)


def test_category_conflict_and_duplicate_series_order_are_not_mixed():
    a = LITERAL.replace("<c:ser>", '<c:ser><c:order val="0"/>')
    b = a.replace("Effectifs", "Stagiaires")
    c = b.replace('order val="0"', 'order val="1"').replace("<c:v>A", "<c:v>B")
    for other in (b, c):
        assert chart_spec(_plot_xml(f"<c:lineChart>{a}{other}</c:lineChart>"), {}) is None


def test_source_references_do_not_cross_the_preview_boundary():
    series = LITERAL.replace('<c:numLit>', '<c:numRef><c:f>private.xlsx!$A$2:$A$4</c:f><c:numCache>')
    series = series.replace('</c:numLit>', '</c:numCache></c:numRef>')
    preview = chart_spec(_plot_xml(f"<c:lineChart>{series}</c:lineChart>"), {})
    assert preview["series"][0]["values"] == [4, None, 22]
    assert "private.xlsx" not in str(preview)
