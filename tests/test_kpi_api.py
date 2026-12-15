"""The two exports use the same imported rows and source, never numbers from a client."""
import base64
from io import BytesIO

import openpyxl
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from birds.web.server import create_app
from birds.web.settings import Settings


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(Settings(rate_limit=0, demo_delay=0))) as c:
        yield c


def test_xlsx_select_and_export(client):
    wb = openpyxl.Workbook()
    wb.active.append(["Group", "Value"])
    wb.active.append(["Jan", 1])
    sales = wb.create_sheet("Sales")
    sales.append(["Month", "Revenue", "Costs", "Target"])
    sales.append(["Jan", 42, 35, 50])
    sales.append(["Feb", 58, 40, 45])
    sales.append(["Feb", 20, 15, 5])
    raw = BytesIO()
    wb.save(raw)
    query = dict(filename="sales.xlsx", content=base64.b64encode(raw.getvalue()).decode(), lang="en")
    first = client.post("/api/kpi", json=query)
    assert first.status_code == 200
    assert first.json()["data"]["sheets"] == ["Sheet", "Sales"]
    assert first.json()["data"]["needs_sheet"] and "total" not in first.json()["data"]
    for export in ("xlsx", True):
        ambiguous = client.post("/api/kpi", json={**query, "export": export})
        assert ambiguous.status_code == 422 and ambiguous.json()["code"] == "sheet_required"
        assert "no-store" in ambiguous.headers["cache-control"]
    query.update(sheet="Sales", group="Month", value="Revenue", cost="Costs", target="Target")
    result = client.post("/api/kpi", json=query)
    assert "no-store" in result.headers["cache-control"]
    data = result.json()["data"]
    assert data["total"] == 120 and data["total_cost"] == 90 and data["total_target"] == 100
    assert [x["value"] for x in data["items"]] == [42, 78]
    pptx = client.post("/api/kpi", json={**query, "export": True})
    assert pptx.status_code == 200 and "no-store" in pptx.headers["cache-control"]
    presentation = Presentation(BytesIO(pptx.content))
    first = presentation.slides[0]
    text = " ".join(shape.text for shape in first.shapes if shape.has_text_frame)
    assert "25%" in text and "120%" in text
    chart, = [shape.chart for shape in first.shapes if shape.has_chart]
    assert tuple(chart.series[0].values) == (42, 78)
    assert tuple(chart.series[1].values) == (50, 50)
    xlsx = client.post("/api/kpi", json={**query, "export": "xlsx"})
    assert xlsx.status_code == 200 and "no-store" in xlsx.headers["cache-control"]
    sheet = openpyxl.load_workbook(BytesIO(xlsx.content), data_only=True).active
    assert (sheet["B7"].value, sheet["G7"].value, sheet["H7"].value) == (120, 20, 1.2)
    assert len(sheet._charts[0].series) == 2
    assert client.post("/api/kpi", json={**query, "total": 400}).status_code == 422
    assert client.post("/api/kpi", json={**query, "export": "xlsm"}).status_code == 422


def test_dashboard_fails_closed(client):
    payload = {"filename": "sales.csv", "content": "!!"}
    assert client.post("/api/kpi", json=payload).status_code == 422
    assert client.post("/api/kpi", json=payload, headers={"Origin": "https://not-bird.invalid"}).status_code == 403
    with TestClient(create_app(Settings(rate_limit=0, access_code="required"))) as protected:
        assert protected.post("/api/kpi", json=payload).status_code == 401


def test_fractional_targets_stay_visible_in_cells_and_native_chart(client):
    csv = b"Mois;Ventes;Objectif\nJan;0,0025;0,0008\nFev;0,0028;0,0025\n"
    result = client.post("/api/kpi", json={
        "filename": "micro.csv", "content": base64.b64encode(csv).decode(), "lang": "fr", "export": "xlsx",
    })
    assert result.status_code == 200
    sheet = openpyxl.load_workbook(BytesIO(result.content), data_only=True).active
    assert sheet["D5"].value == pytest.approx(0.0017)
    assert sheet["E5"].value == pytest.approx(3.125)
    for cell in ("B5", "C5", "D5", "D7"):
        assert sheet[cell].number_format == "#,##0.00##"
    assert sheet._charts[0].y_axis.numFmt.formatCode == "#,##0.00##"
