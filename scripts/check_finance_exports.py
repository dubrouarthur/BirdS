"""Check credit notes, multi-year targets and currency mismatches in native Office exports.

Runs locally unless --production is explicit. Uses generated data only. No account,
chat, model, purchase, persistent project or arbitrary target URL.
"""
from __future__ import annotations

import argparse
import base64
import json
import math
import sys
from io import BytesIO
from pathlib import Path

import httpx
from openpyxl import load_workbook
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.check_office_delivery import PUBLIC, _native


def _query(text, lang):
    return {"filename": "budget.csv", "lang": lang, "content": base64.b64encode(text.encode()).decode()}


def _reports(client, text, lang, expected):
    """Require the same labelled values in the API, cells and both native chart caches."""
    body = _query(text, lang)
    preview = client.post("/api/kpi", json=body).raise_for_status().json()["data"]
    assert [(r["label"], r["value"], r["target"]) for r in preview["items"]] == expected, preview["items"]
    labels, values, goals = zip(*expected, strict=True)
    assert (preview["total"], preview["total_target"]) == (sum(values), sum(goals))

    raw = client.post("/api/kpi", json={**body, "export": "xlsx"}).raise_for_status().content
    sheet = load_workbook(BytesIO(raw), data_only=True).active
    chart, = sheet._charts
    actual, target = chart.series
    assert tuple(p.v for p in actual.cat.strRef.strCache.pt) == labels
    assert tuple(p.v for p in actual.val.numRef.numCache.pt) == values
    assert tuple(p.v for p in target.val.numRef.numCache.pt) == goals
    target_column = "C" if preview["total_cost"] is None else "F"
    for n, row in enumerate(expected, 5):
        assert (sheet[f"A{n}"].value, sheet[f"B{n}"].value, sheet[f"{target_column}{n}"].value) == row

    deck = client.post("/api/kpi", json={**body, "export": True}).raise_for_status().content
    _, state = _native(client, deck, "pptx")
    pages = Presentation(BytesIO(deck)).slides
    assert len(pages) == state["total"]
    graph, = [s.chart for page in pages for s in page.shapes if s.has_chart]
    assert tuple(graph.plots[0].categories) == labels
    assert tuple(s.values for s in graph.series) == (values, goals)
    # Editing the chart opens its embedded workbook, independently of the displayed cache.
    embedded = load_workbook(BytesIO(graph.part.chart_workbook.xlsx_part.blob)).active
    assert list(embedded.values)[1:] == expected
    return preview, raw, sheet, len(pages)


def credit_notes(client):
    text = """Région;Ventes (€);Coûts (€);Objectif (€)
Nord;1500,00;850;1400
Nord;(100,25);(50);0
Sous-total Nord;1399,75;800;1400
Sud;550,50;330;470
Sud;(20,25);(10);0
Sous-total Sud;530,25;320;470
Total;1930;1120;1870"""
    expected = [("Nord", 1399.75, 1400), ("Sud", 530.25, 470)]
    data, raw, sheet, pages = _reports(client, text, "fr", expected)
    assert data["rows"] == 4 and data["total_cost"] == 1120 and pages == 3
    assert [sheet[f"{c}7"].value for c in "BCDFG"] == [1930, 1120, 810, 1870, 60]
    assert [sheet[f"G{i}"].value for i in (5, 6)] == [-0.25, 60.25]
    assert math.isclose(sheet["E7"].value, 810 / 1930) and math.isclose(sheet["H7"].value, 1930 / 1870)
    formulas = load_workbook(BytesIO(raw)).active
    assert formulas["D7"].value == "=SUM(D5:D6)" and formulas["G7"].value == "=B7-F7"
    return {"sales": data["total"], "profit": sheet["D7"].value, "gap": sheet["G7"].value, "slides": pages}


def multi_year_revision(client):
    text = """Month;Year;Sales;Target
Jan;2025;80;88
Dec;2025;120;100
Jan;2026;100;0
Jan;2026;22;0
Feb;2026;83;80"""
    expected = [("Jan 2025", 80, 88), ("Dec 2025", 120, 100), ("Jan 2026", 122, 0), ("Feb 2026", 83, 80)]
    data, raw, sheet, pages = _reports(client, text, "en", expected)
    assert data["rows"] == 5 and pages == 2 and sheet["E7"].value is None
    assert [sheet[f"{c}9"].value for c in "BCD"] == [405, 268, 137]
    # Insert above the header, then change a zero target and rename the tab with two apostrophes.
    old, new = sheet.title, "L'équipe d'hiver"
    edits = [[{"op": "insert_rows", "sheet": old, "at": 1, "count": 1}],
             [{"op": "set_values", "range": f"{old}!C8", "values": [[90]]},
              {"op": "rename_sheet", "name": old, "new_name": new}]]
    for n, ops in enumerate(edits):
        query = {"name": "budget.xlsx", "content": base64.b64encode(raw).decode(),
                 "encoding": "base64", "lang": "en", "patches": [{"ops": ops}]}
        raw = client.post("/api/workbook/export", json=query).raise_for_status().content
        sheet = load_workbook(BytesIO(raw), data_only=True).active
        assert sheet.title == (old, new)[n] and sheet["A8"].value == "Jan 2026"
        formulas = load_workbook(BytesIO(raw)).active
        assert formulas["C10"].value == "=SUM(C6:C9)" and formulas["D10"].value == "=B10-C10"
        assert [sheet[f"{c}10"].value for c in "BCD"] == ([405, 268, 137], [405, 358, 47])[n]
        assert math.isclose(sheet["E10"].value, 405 / (268, 358)[n])
        ref = sheet._charts[0].series[1].val.numRef
        assert ref.f == (old, "'L''équipe d''hiver'")[n] + "!$C$6:$C$9"
        assert [p.v for p in ref.numCache.pt] == [88, 100, (0, 90)[n], 80]
    assert math.isclose(sheet["E8"].value, 122 / 90)
    return {"months": len(expected), "sales": data["total"], "slides": pages,
            "target_before": data["total_target"], "target_after": sheet["C10"].value, "gap_after": sheet["D10"].value}


def mixed_currency(client):
    text = "Mois;Prévu;Réalisé;Devise\n2025-12;120;100;EUR\n2026-01;100;110;USD"
    valid = _query(text.replace("USD", "EUR"), "fr")
    data = client.post("/api/kpi", json=valid).raise_for_status().json()["data"]
    assert (data["total"], data["total_target"]) == (210, 220)
    body = _query(text, "fr")
    responses = [client.post("/api/kpi", json={**body, "export": export}) for export in (False, "xlsx", True)]
    statuses = [r.status_code for r in responses]
    assert statuses == [422, 422, 422], statuses
    assert all("devise" in r.json()["message"].lower() and not r.json()["ok"] for r in responses)
    return {"single_currency": data["total"], "mixed_preview_and_exports": statuses}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--production", action="store_true", help="Send synthetic inputs to www.askbird.io")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Assertions are required")
    if args.production:
        client = httpx.Client(base_url=PUBLIC, headers={"Origin": PUBLIC}, timeout=45, follow_redirects=False)
    else:
        from fastapi.testclient import TestClient

        from birds.web.server import create_app
        from birds.web.settings import Settings

        client = TestClient(create_app(Settings(rate_limit=0, demo_delay=0)), follow_redirects=False)
    with client:
        version = client.get("/api/health").raise_for_status().json()["version"]
        print(json.dumps({"version": version, "production": args.production}), flush=True)
        for probe in (credit_notes, multi_year_revision, mixed_currency):
            print(json.dumps({probe.__name__: probe(client)}), flush=True)
        assert client.get("/api/health").raise_for_status().json()["version"] == version, "Version changed"


if __name__ == "__main__":
    main()
