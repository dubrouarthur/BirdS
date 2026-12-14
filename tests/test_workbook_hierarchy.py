"""Hierarchical category axes in imported XLSX charts, including the XML read by viewers."""

import io
import zipfile
from xml.etree import ElementTree

import pytest
from openpyxl import load_workbook
from openpyxl.chart.data_source import Level, MultiLevelStrData, MultiLevelStrRef, StrVal

from birds.harness.workbook import chartcache, export, model, ops
from tests.test_excel_revision import native, sales


def _source(horizontal=False):
    wb = sales()
    data = wb["Ventes"]
    for i, (region, city) in enumerate([("Ouest", "Brest"), (None, "Rennes"), ("Est", "Nancy")]):
        for j, label in enumerate([region, city]):
            r, c = (j, i) if horizontal else (i, j)
            data.cell(2 + r, 6 + c, label)
    series = wb["Bilan"]._charts[0].series[0]
    if horizontal:
        for i, value in enumerate([30, 28, 42]):
            data.cell(4, 6 + i, value)
        series.val.numRef.f = "'Ventes'!$F$4:$H$4"
    series.cat.strRef = None
    series.cat.multiLvlStrRef = MultiLevelStrRef(
        f="'Ventes'!$F$2:" + ("$H$3" if horizontal else "$G$4"),
        multiLvlStrCache=MultiLevelStrData(lvl=[
            Level(pt=[StrVal(idx=0, v="Old city")]), Level(pt=[StrVal(idx=0, v="Old region")])
        ]),
    )
    return native(wb)


def _edit(raw, *changes):
    wb = load_workbook(io.BytesIO(raw))
    state = ops.State(model.book_from_openpyxl(wb, "regional.xlsx"))
    ops.replay(state, [{"ops": [change]} for change in changes])
    result, _, _, report = export.save(state)
    assert not report["lost"]
    ref = load_workbook(io.BytesIO(result))["Bilan"]._charts[0].series[0].cat.multiLvlStrRef
    return result, ref


@pytest.mark.parametrize("horizontal", [False, True])
def test_hierarchical_axes_survive_edits_and_reload(horizontal):
    raw, ref = _edit(_source(horizontal),
                     {"op": "set_values", "range": "Ventes!G3", "values": [["Nantes"]]},
                     {"op": "insert_rows", "sheet": "Ventes", "at": 1, "count": 1},
                     {"op": "rename_sheet", "name": "Ventes", "new_name": "L'été"})
    assert ref.f == "'L''été'!$F$3:" + ("$H$4" if horizontal else "$G$5")
    cities, regions = ref.multiLvlStrCache.lvl
    assert [p.v for p in cities.pt] == ["Brest", "Nantes", "Nancy"]
    assert [(p.idx, p.v) for p in regions.pt] == [(0, "Ouest"), (2, "Est")]
    # Square ranges after deletion need the numerical series to distinguish rows from columns.
    delete = {"op": "delete_cols", "at": "G"} if horizontal else {"op": "delete_rows", "at": 4}
    raw, ref = _edit(raw, {**delete, "sheet": "L'été", "count": 1})
    assert ref.f == "'L''été'!$F$3:$G$4"
    cities, regions = ref.multiLvlStrCache.lvl
    assert [p.v for p in cities.pt] == ["Brest", "Nancy"]
    assert [(p.idx, p.v) for p in regions.pt] == [(0, "Ouest"), (1, "Est")]
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        node = ElementTree.fromstring(z.read("xl/charts/chart1.xml")).find(".//{*}multiLvlStrRef")
        assert node[0].text == ref.f
        assert node.find("{*}multiLvlStrCache/{*}ptCount").get("val") == "2"


def test_hierarchy_cache_cleared_on_deletion_or_when_limits_exceeded(monkeypatch):
    raw = _source()
    _, ref = _edit(raw, {"op": "delete_cols", "sheet": "Ventes", "at": "F", "count": 2})
    assert ref.f == "#REF!" and ref.multiLvlStrCache is None
    monkeypatch.setattr(chartcache, "MAX_POINTS", 5)
    _, ref = _edit(raw)
    assert ref.multiLvlStrCache is None
