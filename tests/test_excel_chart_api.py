"""Reopen the XLSX from the writer via the actual HTTP routes, including chart data and a second edit."""
import base64
import io
from copy import copy

import pytest
from openpyxl import load_workbook

from birds.canvas import birdsheet
from tests.test_excel_chart_types import ROWS, _create
from tests.test_workbook_api import body, client  # noqa: F401

TYPES = {"column": "bar", "bar": "hbar", "stacked_bar": "stacked_hbar", "percent_bar": "stacked_hbar",
         "percent_area": "stacked_area", "percent_column": "stacked", "doughnut": "donut"}


def _post(http, raw, route="open", **kwargs):
    response = http.post("/api/workbook/" + route, json=body(content=base64.b64encode(raw).decode(), **kwargs))
    assert response.status_code == 200 and response.json()["ok"], response.text[:300]
    data = response.json()
    return {s["name"]: s["charts"] for s in data["sheets"]}, data


def test_open_all_native_excel_chart_kinds_and_apply_two_revisions(client, tmp_path):  # noqa: F811
    raw = _create(tmp_path, birdsheet.CHART_KINDS).read_bytes()
    sheets, _ = _post(client, raw)
    for k in birdsheet.CHART_KINDS:
        assert len(sheets[k]) == 1, k
        chart, = sheets[k]
        spec = chart["spec"]
        assert chart["at"] == "B4" and chart["w"] == 17
        assert spec["title"] == "Mesure " + k
        assert spec["type"] == TYPES.get(k, k)
        if k in ("scatter", "bubble"):
            assert spec["axes"] == ["Entrées", "Sorties"]
            assert spec["rows"][0][1:] == ([12, 9, 24] if k == "bubble" else [12, 9])
            assert spec["pointSeries"] == [0] * len(ROWS)
        elif k in ("pie", "doughnut"):
            assert spec["rows"] == [[site, y] for site, _, y, _ in ROWS]
        else:
            assert spec["rows"] == [row[:3] for row in ROWS]
            if k.startswith("percent_"):
                assert spec["percentStacked"] and spec["unit"] == "%"
                for i, (_, x, y, _) in enumerate(ROWS):
                    actual = [s["values"][i] for s in spec["series"]]
                    assert actual == pytest.approx([100 * x / (x + y), 100 * y / (x + y)])
                    assert sum(actual) == pytest.approx(100)
        if k == "combo":
            assert [(s["mark"], s["axis"]) for s in spec["series"]] == [("bar", "y"), ("line", "y")]
    patches = []
    for value in (45, 600):
        patch = {"ops": [{"op": "set_values", "range": "'L''atelier'!C5", "values": [[value]]},
                         {"op": "set_values", "range": "'L''atelier'!D4", "values": [[f"Départs {value}"]]}]}
        sheets, result = _post(client, raw, "apply", patches=patches, patch=patch)
        patches.append(result["patch"])
        assert sheets["combo"][0]["spec"]["series"][-1]["axis"] == "y"
        assert sheets["bubble"][0]["spec"]["axes"] == ["Entrées", f"Départs {value}"]
        assert sheets["bubble"][0]["spec"]["rows"][0][1:] == [value, 9, value * 2]
        assert sheets["percent_column"][0]["spec"]["rows"][0] == ["Aix", value, 9]
    reopened, _ = _post(client, raw, patches=patches)
    assert reopened == sheets


def test_multiple_xy_groups_and_two_real_axes(client, tmp_path):  # noqa: F811
    b = birdsheet.Book("Test", folder=str(tmp_path))
    sheet = b.sheet("Data$")
    sheet.table("Flux", ["X", "A", "B", "Taille A", "Taille B"],
                [[2, 15, 3, 12, 1], [6, 82, 5, 23, 7], [5, 3, 1, 21, 4]])
    b.sheet("Data").table("Autre", ["X", "A", "B"], [[1, 0, 0], [1, 0, 0], [1, 0, 0]])
    charts = b.sheet("Graphiques")
    charts.chart("bubble", "Flux", "X", ["A", "B"], sizes={"A": "Taille A", "B": "Taille B"})
    charts.chart("combo", "Flux", "X", ["A", "B"])
    wb = load_workbook(b.save())
    overlay = wb["Graphiques"]._charts[1]._charts[1]
    overlay.y_axis = copy(overlay.y_axis)
    overlay.y_axis.axId, overlay.y_axis.axPos, overlay.y_axis.crosses = 200, "r", "max"
    out = io.BytesIO()
    wb.save(out)
    sheets, _ = _post(client, out.getvalue())
    bubble, combo = sheets["Graphiques"]
    assert bubble["spec"]["pointSeries"] == [0, 0, 0, 1, 1, 1]
    assert [row[1:] for row in bubble["spec"]["rows"]] == [[2, 15, 12], [6, 82, 23], [5, 3, 21],
                                                              [2, 3, 1], [6, 5, 7], [5, 1, 4]]
    assert [s["name"] for s in bubble["spec"]["series"]] == ["A", "B"]
    assert "'Data$'!F5:F7" in bubble["data"]
    assert [s["axis"] for s in combo["spec"]["series"]] == ["y", "y2"]


def test_circular_charts_keep_all_rows_including_zeroes(client, tmp_path):  # noqa: F811
    b = birdsheet.Book("Flux", folder=str(tmp_path))
    sheet = b.sheet("Données")
    rows = [[f"Ville {i}", i] for i in range(10)]
    sheet.table("Flux", ["Ville", "Volume"], rows)
    sheet.chart("doughnut", "Flux", "Ville", "Volume")
    b.save()
    sheets, _ = _post(client, (tmp_path / "out.xlsx").read_bytes())
    assert sheets["Données"][0]["spec"]["rows"] == rows
