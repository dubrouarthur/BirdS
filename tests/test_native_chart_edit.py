"""Round-trip real chart packages, comparing the preview, cache and embedded XLSX independently."""
import base64
import hashlib
import io

import pytest
from lxml import etree as ET
from openpyxl import load_workbook
from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE

from birds.web import native_office
from birds.web.native_chart_edit import SHEET, ChartReadOnly, ChartValues
from birds.web.native_slides import process
from tests.test_native_chart_copy import BOOK, CHART, LINKS, SLIDE, _data, _deck
from tests.test_native_office import PATH, client, encoded  # noqa: F401
from tests.test_native_slides import _bytes, _package, _parts


def _chart(source):
    return next(b for b in process(source, [])[1] if b.get("label") == "chart")


def _make(values=(44625, 45517.5), second=None, kind=XL_CHART_TYPE.COLUMN_CLUSTERED, **axis):
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    data = _data(values)
    if second is not None:
        data.add_series("Prévu", second)
    shape = s.shapes.add_chart(kind, 100000, 100000, 3000000, 3000000, data)
    for name, value in axis.items():
        setattr(shape.chart.value_axis, name, value)
    return _bytes(p)


def _assert_only(before, after, *expected):
    a, b = _parts(before), _parts(after)
    assert a.keys() == b.keys()
    assert {name for name in a if a[name] != b[name]} == set(expected)


def test_kpi_http_roundtrip(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(native_office, "_preview", lambda *args: None)
    raw = _make(minimum_scale=0)
    body = {"name": "KPI.pptx", "data": encoded(raw)}
    first = client.post(PATH, json=body).json()
    chart, = first["blocks"]
    assert chart["chartEditable"] and chart["chartMin"] == 0 and "chartMax" not in chart
    body.update(sha256=first["sha256"], edits=[{"id": chart["id"], "chartValues": [[49002.5, 0]]}])
    response = client.post(PATH, json=body)
    assert response.status_code == 200
    changed = response.json()
    data = base64.b64decode(changed["data"])
    assert changed["sha256"] == hashlib.sha256(data).hexdigest() != first["sha256"]
    _assert_only(raw, data, CHART, BOOK)
    _assert_only(_parts(raw)[BOOK], _parts(data)[BOOK], SHEET)
    chart = Presentation(io.BytesIO(data)).slides[0].shapes[0].chart
    assert chart.series[0].values == (49002.5, 0)
    assert chart.value_axis.minimum_scale == 0
    assert list(load_workbook(io.BytesIO(_parts(data)[BOOK])).active.values) == [
        (None, "Ventes"), ("Avril", 49002.5), ("Mai", 0)]
    reopened = client.post(PATH, json={"name": body["name"], "data": changed["data"]}).json()
    assert reopened["blocks"] == changed["blocks"] and reopened["blocks"][0]["chartEditable"]
    assert reopened["blocks"][0]["chart"]["series"][0]["values"] == [49002.5, 0]
    assert client.post(PATH, json={**body, "data": changed["data"]}).status_code == 409


@pytest.mark.parametrize("kind", [XL_CHART_TYPE.COLUMN_CLUSTERED, XL_CHART_TYPE.BAR_CLUSTERED,
                                  XL_CHART_TYPE.LINE, XL_CHART_TYPE.AREA, XL_CHART_TYPE.PIE,
                                  XL_CHART_TYPE.DOUGHNUT])
def test_category_charts_can_move_and_change_points_together(kind):
    raw = _make(kind=kind)
    chart = _chart(raw)
    assert chart["chartEditable"]
    edit = {"id": chart["id"], "chartValues": [[0, 15.75]], "x": .32}
    out, shown = process(raw, [edit])
    assert shown == process(out, [])[1] and shown[0]["x"] == .32
    assert shown[0]["chart"]["series"][0]["values"] == [0, 15.75]
    unchanged, _ = process(out, [{"id": chart["id"], "chartValues": [[0.0, 15.75]]}])
    assert unchanged == out


def test_reordered_series_are_addressed_by_display_order_and_original_range():
    parts = _parts(_make(second=(85, 100)))
    xml = ET.fromstring(parts[CHART])
    first, second = xml.findall(".//{*}ser/{*}order")
    first.set("val", "1")
    second.set("val", "0")
    parts[CHART] = ET.tostring(xml)
    raw = _package(parts)
    chart = _chart(raw)
    assert chart["chart"]["series"][0]["name"] == "Prévu"
    out, shown = process(raw, [{"id": chart["id"], "chartValues": [[120, 130], [-3.5, 12]]}])
    assert shown == process(out, [])[1]
    assert [s["values"] for s in shown[0]["chart"]["series"]] == [[120, 130], [-3.5, 12]]
    assert list(load_workbook(io.BytesIO(_parts(out)[BOOK])).active.values) == [
        (None, "Ventes", "Prévu"), ("Avril", -3.5, 120), ("Mai", 12, 130)]


def test_another_chart_and_slide_notes_are_exactly_preserved():
    raw = _deck(2)
    a, b = process(raw, [])[1]
    changed, blocks = process(raw, [{"id": a["id"], "chartValues": [[999, 123]]}])
    _assert_only(raw, changed, CHART, BOOK)
    assert b == blocks[1] and blocks == process(changed, [])[1]


@pytest.mark.parametrize("bad", [None, "2", True, [], [[]], [3, 4], [[2]], [[1, 2, 3]], [[1, 2], [3, 4]],
                                 [[1, False]], [[None, 2]], [[1, "=SUM(A1)"]], [[{}, 3]], [[2, 10**12 + 1]],
                                 [[1, 0.1234567890123456]], [[1, 1e-101]], [[-1, 4]]])
def test_invalid_matrix_is_refused_without_returning_a_file(client, bad):  # noqa: F811
    raw = _make(minimum_scale=0)
    change = {"id": _chart(raw)["id"], "chartValues": bad}
    result = client.post(PATH, json={"name": "test.pptx", "data": encoded(raw),
                                     "sha256": hashlib.sha256(raw).hexdigest(), "edits": [change]})
    assert result.status_code == 422 and result.json()["detail"]["code"] == "chart_values"
    assert "data" not in result.json()


def test_generated_quarterly_chart_keeps_its_literal_unit_and_data_table(tmp_path):
    from birds.canvas.birddeck import Deck

    deck = Deck("Pilotage", folder=str(tmp_path))
    deck.cover()
    deck.chart("Ventes", "column", ["T1", "T2", "T3", "T4"],
               {"Réalisé": [42, 59, 51, 76], "Objectif": [45, 50, 55, 60]}, unit="k€")
    deck.save(sources_slide=False)
    raw = (tmp_path / "out.pptx").read_bytes()
    chart = _chart(raw)
    assert chart["chartEditable"] and chart["chart"]["unit"] == "k€"
    assert chart["chart"]["dataTable"] is True
    values = [[43, 59, 50, 76], [46, 50, 54, 60]]
    out, _ = process(raw, [{"id": chart["id"], "chartValues": values}])
    actual = _chart(out)
    assert actual["chartEditable"] and actual["chart"]["unit"] == "k€"
    assert [series["values"] for series in actual["chart"]["series"]] == values
    _assert_only(raw, out, CHART, BOOK)
    sheet = load_workbook(io.BytesIO(_parts(out)[BOOK])).active
    assert sheet["B2"].number_format == '#,##0 "k€"'
    assert list(sheet.values)[1:] == list(zip(["T1", "T2", "T3", "T4"], *values, strict=True))
    assert ET.fromstring(_parts(out)[CHART]).find(".//{*}dTable") is not None


@pytest.mark.parametrize("fmt", ['0.0%', '0 "%"', '0, "k€"', '0 "[m]"', '0 "kg"'])
def test_scaled_or_inconsistent_unit_is_read_only(fmt):
    parts = _parts(_make(second=(20, 30)))
    xml = ET.fromstring(parts[CHART])
    first, second = xml.findall(".//{*}numCache/{*}formatCode")
    first.text = '0 "k€"'
    second.text = fmt
    parts[CHART] = ET.tostring(xml)
    assert not _chart(_package(parts)).get("chartEditable")


def test_max_bound_and_non_empty_pie():
    for source, bad in [(_make((-1, -2), maximum_scale=0), [1, -2]),
                        (_make(kind=XL_CHART_TYPE.PIE), [0, 0])]:
        chart = _chart(source)
        assert chart.get("chartMax", chart.get("chartMin")) == 0
        with pytest.raises(ChartValues):
            process(source, [{"id": chart["id"], "chartValues": [bad]}])
    for source in [_make(minimum_scale=1), _make((-1, 2), minimum_scale=0), _make(maximum_scale=0),
                   _make(minimum_scale=0, maximum_scale=0)]:
        assert not _chart(source).get("chartEditable")


@pytest.mark.parametrize(("part", "source", "change"), [
    (CHART, b"Sheet1!$B$2:$B$3", b"Sheet1!$B$2:$B$4"),
    (CHART, b"Sheet1!$B$2:$B$3", b"Other!$B$2:$B$3"),
    (CHART, b"Sheet1!$B$2:$B$3", b"Sheet1!$A$2:$A$3"),
    (CHART, b"Sheet1!$B$2:$B$3", b"[external.xlsx]Sheet1!$B$2:$B$3"),
    (CHART, b"Sheet1!$B$2:$B$3", b"OFFSET(Sheet1!$B$2,0,0,2)"),
    (CHART, b"<c:formatCode>General", b"<c:formatCode>0%"),
    (CHART, b"<c:v>44625</c:v>", b"<c:v></c:v>"),
    (CHART, b"<c:v>Avril</c:v>", b"<c:v>Janvier</c:v>"),
    (CHART, b"<c:scaling/>", b'<c:scaling><c:logBase val="10"/></c:scaling>'),
    (SHEET, b"<v>44625</v>", b"<f>SUM(1,2)</f><v>44625</v>"),
    (SHEET, b"<v>44625</v>", b"<v>44626</v>"),
    (SHEET, b"<v>44625</v>", b"<v/>"),
    (SHEET, b'<c r="B2"', b'<c r="B2"><v>44625</v></c><c r="B2"'),
    (SHEET, b'<c r="B2"', b'<c r="B2" t="s"'),
    (SHEET, b'<c r="B2"', b'<c r="B2" t="str"'),
    (SHEET, b"</worksheet>", b"<sheetProtection/></worksheet>"),
    ("xl/styles.xml", b'<xf numFmtId="0"', b'<xf numFmtId="9"'),
    (LINKS, b'Target="../embeddings/', b'TargetMode="External" Target="https://invalid.example/'),
    (SLIDE, b'Target="../charts/', b'TargetMode="External" Target="https://invalid.example/'),
])
def test_untrusted_or_ambiguous_chart_remains_read_only(client, part, source, change):  # noqa: F811
    raw = _make()
    edit = {"id": _chart(raw)["id"], "chartValues": [[35, 40]]}
    parts = _parts(raw)
    target = parts if part in parts else _parts(parts[BOOK])
    assert source in target[part]
    target[part] = target[part].replace(source, change)
    if target is not parts:
        parts[BOOK] = _package(target)
    raw = _package(parts)
    assert not _chart(raw).get("chartEditable")
    with pytest.raises(ChartReadOnly):
        process(raw, [edit])
    response = client.post(PATH, json={"name": "p.pptx", "data": encoded(raw), "edits": [edit],
                                       "sha256": hashlib.sha256(raw).hexdigest(), "lang": "en"})
    assert response.status_code == 422 and response.json()["detail"]["code"] == "chart_read_only"


@pytest.mark.parametrize("part", [SLIDE, "ppt/charts/_rels/chart2.xml.rels"])
def test_a_shared_source_cannot_be_edited(part):
    parts = _parts(_deck(2))
    parts[part] = parts[part].replace(b"chart2.xml", b"chart1.xml").replace(b"Sheet2.xlsx", b"Sheet1.xlsx")
    raw = _package(parts)
    assert not _chart(raw).get("chartEditable")
    with pytest.raises(ChartReadOnly):
        process(raw, [{"id": _chart(raw)["id"], "chartValues": [[3, 5]]}])


def test_shared_slide_reference_and_paired_structure_change_do_not_leak_a_write():
    parts = _parts(_deck(2))
    parts["ppt/slides/slide1.xml"] = parts["ppt/slides/slide1.xml"].replace(b'r:id="rId4"', b'r:id="rId3"')
    bad = _package(parts)
    assert not _chart(bad).get("chartEditable")
    raw = _make()
    edit = {"id": _chart(raw)["id"], "chartValues": [[1, 2]]}
    with pytest.raises(ChartReadOnly):
        process(raw, [edit, {"id": "deck", "action": "duplicate", "page": 1}])


@pytest.mark.parametrize("language", ["fr", "en"])
def test_edit_generated_kpi_with_localized_labels(language):
    from birds.web.kpi_data import analyze
    from birds.web.kpi_deck import deck

    raw = b"Region;Total Revenue;Total Cost\nEurope;44625;19500\nAsia;45517.5;19890"
    blob = deck(analyze("sales.csv", raw), lang=language)
    block = _chart(blob)
    assert block.get("chartEditable") and block["chartMin"] == 0
    modified = process(blob, [{"id": block["id"], "chartValues": [[44000, 45000]]}])[0]
    assert _chart(modified)["chart"]["series"][0]["values"] == [44000, 45000]
