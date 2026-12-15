"""Reopen synthetic files after *two* Office edits and a KPI export.

Local by default. --production sends only the fixtures created here, without
a login, model, email, user data or a payment. Never follow a redirect.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

import httpx
from docx import Document
from docx.shared import RGBColor
from openpyxl import Workbook, load_workbook
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
PUBLIC = "https://www.askbird.io"


def _bytes(doc):
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _native(client, raw, ext, *edits):
    body = {"name": "Bilan." + ext, "data": base64.b64encode(raw).decode(),
            "sha256": hashlib.sha256(raw).hexdigest(), "edits": list(edits), "runner_ask": True}
    response = client.post("/api/office/native", json=body)
    response.raise_for_status()
    assert "no-store" in response.headers["cache-control"]
    state = response.json()
    if edits:
        updated = base64.b64decode(state["data"], validate=True)
        assert updated != raw
        raw = updated
    assert hashlib.sha256(raw).hexdigest() == state["sha256"]
    return raw, state


def document(client):
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Audit Bird"
    table = doc.add_table(rows=2, cols=3)
    for cell, label in zip(table.rows[0].cells, ("Site", "Ventes", "Statut"), strict=True):
        cell.text = label
    table.cell(1, 0).text = "Lyon"
    table.cell(1, 1).text = ""
    run = table.cell(1, 2).paragraphs[0].add_run()
    run.bold = True
    run.font.color.rgb = RGBColor.from_string("176056")
    raw, state = _native(client, _bytes(doc), "docx")
    blanks = [b["id"] for b in state["blocks"] if b.get("text") == ""]
    assert len(blanks) == 2, "Two empty cells must be editable"
    for values in (("145 €", "Validé"), ("180 €", "Révisé")):
        changes = [{"id": key, "text": text} for key, text in zip([b["id"] for b in state["blocks"][-2:]], values, strict=True)]
        raw, state = _native(client, raw, "docx", *changes)
        saved = Document(io.BytesIO(raw))
        assert saved.sections[0].header.paragraphs[0].text == "Audit Bird"
        row = saved.tables[0].rows[1]
        assert [c.text for c in row.cells] == ["Lyon", *values]
        run, = row.cells[2].paragraphs[0].runs
        assert run.bold and str(run.font.color.rgb) == "176056"
    _, reopened = _native(client, raw, "docx")
    assert reopened["blocks"] == state["blocks"]
    return {"edits": 2, "empty_cells": len(blanks)}


def slides(client):
    from birds.canvas.birddeck import Deck
    from birds.harness import deckcode

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        deck = Deck("Ravioli", "Le bilan du semestre", theme="warm", folder=root)
        deck.cover(kicker="ATELIER", notes="Introduction")
        deck.timeline("Du projet au lancement", [("2025", "Essais"), ("2026", "Ouverture")],
                      message="Les deux phases du projet.", notes="Jalons")
        deck.chart("Ventes", "column", ["Avril", "Mai", "Juin"], {"Ventes": [30, 45, 80]},
                   message="Trois mois de croissance.")
        deck.save(sources_slide=False)
        raw = (root / "out.pptx").read_bytes()
        manifest = json.loads((root / "deck.json").read_text())
        manifest["fp"] = deckcode.fingerprint(raw)
        raw, state = _native(client, deckcode.embed(raw, "# Fixture", manifest), "pptx")
    with ZipFile(io.BytesIO(raw)) as archive:
        parts = {n: archive.read(n) for n in archive.namelist()
                 if n.startswith(("ppt/embeddings/", "ppt/notesSlides/", "ppt/charts/", "ppt/slides/slide"))
                 and n != "ppt/slides/slide1.xml"}
    assert any("embeddings/" in name for name in parts)
    for cover in ("poster", "gallery"):
        assert cover in state.get("covers", []), "Missing cover: " + cover
        raw, state = _native(client, raw, "pptx", {"id": "deck", "cover": cover})
        assert cover not in state["covers"]
        with ZipFile(io.BytesIO(raw)) as archive:
            assert all(archive.read(k) == v for k, v in parts.items())
        pages = Presentation(io.BytesIO(raw)).slides
        assert len(pages) == 3 and pages[0].shapes.title.text == "Ravioli"
        assert pages[1].notes_slide.notes_text_frame.text == "Jalons"
        assert any(shape.has_text_frame and "deux phases" in shape.text for shape in pages[1].shapes)
        chart, = [s.chart for s in pages[2].shapes if s.has_chart]
        assert tuple(chart.series[0].values) == (30, 45, 80)
    _, reopened = _native(client, raw, "pptx")
    assert reopened["sha256"] == state["sha256"] and reopened["total"] == 3
    return {"edits": 2, "slides": 3, "preserved_parts": len(parts)}


def illustrated_revision(client):
    """Edit only slide 3 of a synthetic illustrated deck. Reopen the actual exported revision."""
    from PIL import Image

    from birds.canvas.birddeck import Deck

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        Image.new("RGB", (640, 400), "#c47b42").save(root / "ochre.png")
        (root / "images.json").write_text(json.dumps([
            {"id": "img1", "file": "ochre.png", "ratio": 1.6, "alt": "Ocre", "credit": "Essai"}
        ]))
        deck = Deck("Terres d’ocre", "Les pigments du Luberon", theme="dune", folder=root)
        deck.cover(kicker="Carnets d’atelier")
        deck.chart("Nuancier", "column", ["Février", "Mars"], {"Essais": [7, 12]})
        deck.image_text("Le jardin", "img1", text="L’ocre réchauffe le mur.", notes="Notes du jardin")
        deck.save(sources_slide=False)
        raw, state = _native(client, (root / "out.pptx").read_bytes(), "pptx")
    with ZipFile(io.BytesIO(raw)) as z:
        parts = {n: z.read(n) for n in z.namelist() if n.startswith(
            ("ppt/media/", "ppt/notesSlides/", "ppt/embeddings/", "ppt/charts/",
             "ppt/slides/slide1.xml", "ppt/slides/slide2.xml"))}
    assert any(n.startswith("ppt/media/") for n in parts)
    assert any(n.startswith("ppt/embeddings/") for n in parts)
    source = Presentation(io.BytesIO(raw)).slides
    assert any(shape.name == "Bird · horizon" for shape in source[0].shapes)
    notes = source[2].notes_slide.notes_text_frame.text
    assert "Notes du jardin" in notes
    for before, after in (("Le jardin", "Le jardin d’été"), ("Le jardin d’été", "Le jardin en juin")):
        block, = [b for b in state["blocks"] if b.get("text") == before]
        raw, state = _native(client, raw, "pptx", {"id": block["id"], "text": after})
        raw, state = _native(client, raw, "pptx")
        with ZipFile(io.BytesIO(raw)) as z:
            assert all(z.read(n) == content for n, content in parts.items())
        pages = Presentation(io.BytesIO(raw)).slides
        assert len(pages) == 3 and any(s.has_text_frame and s.text == after for s in pages[2].shapes)
        chart, = [s.chart for s in pages[1].shapes if s.has_chart]
        assert tuple(chart.series[0].values) == (7, 12)
        assert pages[2].notes_slide.notes_text_frame.text == notes
        assert any(s._element.tag.endswith("}pic") for s in pages[2].shapes)
    return {"edits": 2, "reopens": 2, "slide": 3, "preserved_parts": len(parts)}


def dashboard(client):
    book = Workbook()
    book.active.append(["Note de cadrage"])
    ws = book.create_sheet("Budget")
    for row in [["Mois", "Ventes", "Coûts", "Objectif"], ["Jan", 42, 35, 50],
                ["Fév", 58, 40, 45], ["Fév", 20, 15, 5], ["Total", 120, 90, 100]]:
        ws.append(row)
    body = {"filename": "Budget.xlsx", "sheet": "Budget", "lang": "fr",
            "content": base64.b64encode(_bytes(book)).decode()}
    response = client.post("/api/kpi", json=body)
    response.raise_for_status()
    data = response.json()["data"]
    assert [data[k] for k in ("total", "total_cost", "total_target")] == [120, 90, 100]
    export = client.post("/api/kpi", json={**body, "export": True})
    export.raise_for_status()
    pages = Presentation(io.BytesIO(export.content)).slides
    chart, = [s.chart for s in pages[0].shapes if s.has_chart]
    assert len(pages) == 3 and [tuple(s.values) for s in chart.series] == [(42, 78), (50, 50)]
    export_book = client.post("/api/kpi", json={**body, "export": "xlsx"})
    export_book.raise_for_status()
    assert "no-store" in export_book.headers["cache-control"]
    summary = load_workbook(io.BytesIO(export_book.content), data_only=True).active
    assert [summary[f"G{n}"].value for n in range(5, 8)] == [-8, 28, 20]
    assert summary["H7"].value == 1.2
    assert len(summary._charts[0].series) == 2
    return {"sales": data["total"], "slides": len(pages), "variance": summary["G7"].value}


def archived_sales(client):
    """A synthetic sales ZIP must yield exactly matching, native dashboard and slide charts."""
    import csv

    table = io.StringIO()
    writer = csv.writer(table)
    writer.writerow(["Region", "Country", "Item Type", "Sales Channel", "Order Priority", "Order Date", "Order ID",
                     "Ship Date", "Units Sold", "Unit Price", "Unit Cost", "Total Revenue", "Total Cost", "Total Profit"])
    for n in range(1, 101):
        writer.writerow(["Europe" if n % 2 else "Asia", "Paris", "Food", "Online", "M", "2/2/2010", 100000000 + n,
                         "2/3/2010", n, 17.85, 7.8, f"{n*17.85:.2f}", f"{n*7.8:.2f}", f"{n*10.05:.2f}"])
    buf = io.BytesIO()
    with ZipFile(buf, "w", compression=8) as archive:
        archive.writestr("sales.csv", table.getvalue())
    body = {"filename": "archive-4-.zip", "lang": "fr", "content": base64.b64encode(buf.getvalue()).decode()}
    raw = client.post("/api/kpi", json={**body, "export": "xlsx"}).raise_for_status().content
    sheet = load_workbook(io.BytesIO(raw), data_only=True).active
    assert [sheet[f"{col}7"].value for col in "BCD"] == [90142.5, 39390, 50752.5]
    assert load_workbook(io.BytesIO(raw)).active["D7"].value == "=SUM(D5:D6)"
    assert len(sheet._charts) == 1
    deck = client.post("/api/kpi", json={**body, "export": True}).raise_for_status().content
    pages = Presentation(io.BytesIO(deck)).slides
    chart, = [shape.chart for page in pages for shape in page.shapes if shape.has_chart]
    assert len(pages) == 2 and tuple(chart.series[0].values) == (sheet["B5"].value, sheet["B6"].value) == (44625, 45517.5)
    return {"orders": 100, "sales": sheet["B7"].value, "profit": sheet["D7"].value, "slides": len(pages)}


def worksheet_choice(client):
    """Two plausible sources must never export the first one by accident."""
    doc = Workbook()
    for index, (label, first) in enumerate([("Brouillon", 99999), ("Ventes", 175), ("Archives", 73000)]):
        sheet = doc.active if not index else doc.create_sheet()
        sheet.title = label
        sheet.append(["Région", "Ventes"])
        sheet.append(["Lyon", first])
        sheet.append(["Paris", first + 10])
        if label == "Archives":
            sheet.sheet_state = "hidden"
    body = {"filename": "ventes.xlsx", "lang": "fr", "content": base64.b64encode(_bytes(doc)).decode()}
    data = client.post("/api/kpi", json=body).raise_for_status().json()["data"]
    assert data["needs_sheet"] and data["sheets"] == ["Brouillon", "Ventes"] and "total" not in data
    for export in ("xlsx", True):
        rejected = client.post("/api/kpi", json={**body, "export": export})
        assert rejected.status_code == 422 and rejected.json()["code"] == "sheet_required"
    body.update(sheet="Ventes")
    table = client.post("/api/kpi", json={**body, "export": "xlsx"}).raise_for_status().content
    slides = client.post("/api/kpi", json={**body, "export": True}).raise_for_status().content
    selected = load_workbook(io.BytesIO(table), data_only=True).active
    chart, = [s.chart for p in Presentation(io.BytesIO(slides)).slides for s in p.shapes if s.has_chart]
    assert selected["B7"].value == 360 and len(selected._charts) == 1
    assert sorted(chart.series[0].values) == sorted([selected["B5"].value, selected["B6"].value]) == [175, 185]
    return {"choices": len(data["sheets"]), "refused_exports": 2, "sales": selected["B7"].value}


def workbook(client):
    """Compare native chart and rule references against the reopened workbook after moving source cells."""
    from openpyxl.chart import BarChart, Reference
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.worksheet.datavalidation import DataValidation

    book = Workbook()
    sheet = book.active
    sheet.title = "Ventes"
    for row in [("Site", "Qté", "Prix", "Montant"), ("Lyon", 10, 3, "=B2*C2"),
                ("Nancy", 4, 7, "=B3*C3"), ("Lille", 7, 6, "=B4*C4")]:
        sheet.append(row)
    sheet["F1"] = 25
    sheet.conditional_formatting.add("D2:D4", FormulaRule(formula=["$D2>$F$1"]))
    other = book.create_sheet("Bilan")
    other["B1"] = "=SUM(Ventes!D2:D4)"
    choices = DataValidation(type="list", formula1="'Ventes'!$A$2:$A$4")
    choices.add("E2")
    other.add_data_validation(choices)
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=4, min_row=2, max_row=4))
    other.add_chart(chart, "A4")
    ops = [{"op": "insert_rows", "sheet": "Ventes", "at": 1, "count": 1},
           {"op": "rename_sheet", "name": "Ventes", "new_name": "L'été"}]
    body = {"name": "test.xlsx", "content": base64.b64encode(_bytes(book)).decode(), "encoding": "base64",
            "lang": "fr", "patches": [{"ops": [op]} for op in ops]}
    result = client.post("/api/workbook/export", json=body)
    result.raise_for_status()
    saved = load_workbook(io.BytesIO(result.content))
    cached = load_workbook(io.BytesIO(result.content), data_only=True)
    rule, = saved["L'été"].conditional_formatting["D3:D5"]
    assert rule.formula == ["$D3>$F$2"], rule.formula
    summary = saved["Bilan"]
    assert summary.data_validations.dataValidation[0].formula1 == "'L''été'!$A$3:$A$5"
    assert summary["B1"].value == "=SUM('L''été'!D3:D5)" and cached["Bilan"]["B1"].value == 100
    series = summary._charts[0].series[0].val.numRef
    assert series.f == "'L''été'!$D$3:$D$5"
    assert [v.v for v in series.numCache.pt] == [30, 28, 42]
    return {"edits": len(ops), "total": cached["Bilan"]["B1"].value, "values": [v.v for v in series.numCache.pt]}


def qualified_ranges(client):
    """Two external exports. Reopen references, cached values and chart points after each."""
    from openpyxl.chart import BarChart, Reference
    from openpyxl.chart.data_source import NumData, NumVal
    from openpyxl.worksheet.table import Table

    book = Workbook()
    sheet = book.active
    sheet.title = "Ventes"
    sheet.append(["Site", "Qté", "Prix", "Chiffre d'affaires"])
    for n, (place, quantity, price) in enumerate([("Lyon", 10, 3), ("Nancy", 4, 7), ("Lille", 7, 6)], 2):
        sheet.append([place, quantity, price, f"=B{n}*C{n}"])
    sheet.add_table(Table(displayName="TVentes", ref="A1:D4"))
    summary = book.create_sheet("Bilan")
    summary["B1"] = "=SUM(Ventes!D2:D4)"
    summary["A2"] = "=SUM(TVentes[Chiffre d''affaires])"
    summary["B2"] = "=SUM(Ventes!$D$2:Ventes!$D$4)"
    summary["C2"] = "=SUM(Ventes!$D$2:$D$4)"
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=4, min_row=2, max_row=4))
    ref = chart.series[0].val.numRef
    ref.f = "'Ventes'!$D$2:'Ventes'!$D$4"
    ref.numCache = NumData(ptCount=3, pt=[NumVal(idx=i, v=v) for i, v in enumerate([30, 28, 42])])
    summary.add_chart(chart, "A4")
    raw = _bytes(book)
    steps = [
        ([{"op": "insert_rows", "sheet": "Ventes", "at": 1, "count": 1},
          {"op": "insert_cols", "sheet": "Ventes", "at": "B", "count": 1}], "'Ventes'", 100, 30),
        ([{"op": "rename_sheet", "name": "Ventes", "new_name": "L'été à Tours"},
          {"op": "set_values", "range": "'L''été à Tours'!C3", "values": [[12]]}], "'L''été à Tours'", 106, 36),
    ]
    for ops, name, total, point in steps:
        body = {"name": "Bilan.xlsx", "content": base64.b64encode(raw).decode(), "encoding": "base64",
                "lang": "fr", "patches": [{"ops": [op]} for op in ops]}
        raw = client.post("/api/workbook/export", json=body).raise_for_status().content
        summary = load_workbook(io.BytesIO(raw))["Bilan"]
        cached = load_workbook(io.BytesIO(raw), data_only=True)["Bilan"]
        cells = ("B1", "A2", "B2", "C2")
        assert all(summary[c].data_type == "f" for c in cells)
        totals = [cached[c].value for c in cells]
        assert totals == [total] * 4, totals
        ref = summary._charts[0].series[0].val.numRef
        assert ref.f == f"{name}!$E$3:$E$5", ref.f
        assert ref.numCache and [p.v for p in ref.numCache.pt] == [point, 28, 42]
    return {"exports": len(steps), "totals": totals, "chart": [p.v for p in ref.numCache.pt]}


def comparison_revision(client):
    """Build a two-period fixture locally, then exercise the target server's workbook exporter twice."""
    from birds.web import kpi_compare

    pairs = [("janvier.csv", "Région;Ventes (€)\nNord;100\nSud;80\nOuest;40"),
             ("fevrier.csv", "Région;Ventes (€)\nSud;120\nEst;50\nNord;90")]
    data = kpi_compare.compare([(name, csv.encode()) for name, csv in pairs], lang="fr")
    raw = kpi_compare.workbook(data, lang="fr")
    for ops in ([{"op": "insert_rows", "sheet": "Comparaison", "at": 1, "count": 1}],
                [{"op": "set_values", "range": "Comparaison!C6", "values": [[110]]},
                 {"op": "rename_sheet", "name": "Comparaison", "new_name": "Ventes d’hiver"}]):
        body = {"name": "Comparaison.xlsx", "content": base64.b64encode(raw).decode(),
                "lang": "fr", "encoding": "base64", "patches": [{"ops": ops}]}
        raw = client.post("/api/workbook/export", json=body).raise_for_status().content
        formulas = load_workbook(io.BytesIO(raw)).active
        assert formulas["B10"].value == "=SUM(B6:B9)" and formulas["C11"].value == "=SUM(C6:C7)"
        cached = load_workbook(io.BytesIO(raw), data_only=True).active
        assert cached["D8"].value in (None, "") and cached["D9"].value in (None, "")
        ref = cached._charts[0].series[1].val.numRef
        assert ref.f.endswith("!$C$6:$C$7")
        assert [v.v for v in ref.numCache.pt] == [cached["C6"].value, 120]
    assert cached.title == "Ventes d’hiver" and "Ventes d’hiver" in ref.f
    assert cached["D10"].value == 60 and cached["D11"].value == 50
    return {"exports": 2, "overall_change": 60, "matched_change": 50, "chart": [v.v for v in ref.numCache.pt]}


def decimal_sales(client):
    """An unambiguous comma fraction in the first row must also apply to the second row."""
    raw = b"Region;Sales\nNorth;1,3220\nSouth;1,030\n"
    body = {"filename": "precision.csv", "lang": "en", "content": base64.b64encode(raw).decode()}
    total = client.post("/api/kpi", json=body).raise_for_status().json()["data"]["total"]
    raw = client.post("/api/kpi", json={**body, "export": "xlsx"}).raise_for_status().content
    sheet = load_workbook(io.BytesIO(raw), data_only=True).active
    points = [point.v for point in sheet._charts[0].series[0].val.numRef.numCache.pt]
    slides = client.post("/api/kpi", json={**body, "export": True}).raise_for_status().content
    pages = Presentation(io.BytesIO(slides)).slides
    graph, = [s.chart for slide in pages for s in slide.shapes if s.has_chart]
    assert [sheet[c].value for c in ("B5", "B6")] == points == list(graph.series[0].values) == [1.322, 1.03], points
    assert sheet["B7"].value == total == 2.352, total
    return {"total": total, "both_charts": points}


def sales_rollup(client):
    """A trailing regional total must agree on all measures or stay a detail row."""
    raw = b"Ville;CA;Couts\nLyon;21;5\nParis;18;7\nFrance Total;39;12\n"
    body = {"filename": "bilan.csv", "lang": "fr", "content": base64.b64encode(raw).decode()}
    data = client.post("/api/kpi", json=body).raise_for_status().json()["data"]
    assert (data["total"], data["total_cost"], data["rows"]) == (39, 12, 2), data["total"]
    return {"sales": data["total"], "costs": data["total_cost"], "rows": data["rows"]}


def annual(client):
    """Include a second metric and a unit that only appears in the workbook's number format."""
    book = Workbook()
    ws = book.active
    ws.title = "Évolution des loyers à Paris"
    ws.append(["Année", "Valeur", "Variation (%)"])
    rents = (20.3, 20.8, 21.6, 21.4, 22.9, 22.5, 23.1, 23.4, 24.5, 24.8)
    for i in reversed(range(len(rents))):
        ws.append([2016 + i, rents[i], rents[i] / rents[i-1] - 1 if i else None])
        ws.cell(ws.max_row, 2).number_format = '0.0 "€/m²"'
        ws.cell(ws.max_row, 3).number_format = "0.00%"
    body = {"filename": "Loyers.xlsx", "lang": "fr", "content": base64.b64encode(_bytes(book)).decode()}
    data = client.post("/api/kpi", json=body).raise_for_status().json()["data"]
    assert data.get("trend") and data["total"] is None, "A rent is not an additive metric"
    assert tuple(row["value"] for row in data["items"]) == rents
    raw = client.post("/api/kpi", json={**body, "export": True}).raise_for_status().content
    pages = Presentation(io.BytesIO(raw)).slides
    chart, = [s.chart for s in pages[0].shapes if s.has_chart]
    assert tuple(chart.series[0].values) == rents
    assert chart.series[0].name == "Valeur (€/m²)"
    tables = [s.table for p in pages for s in p.shapes if s.has_table]
    assert [len(table.rows) - 1 for table in tables] == [5, 5]
    assert tables[1].cell(1, 2).text == "-0,4"
    assert any("2023 → 2024" in s.text for s in pages[2].shapes if s.has_text_frame)
    mixed = "Année;Loyer moyen\n2016;20,3 €/m²\n2017;1 100 €".encode()
    invalid = {"filename": "Mixed.csv", "lang": "fr", "content": base64.b64encode(mixed).decode()}
    assert client.post("/api/kpi", json=invalid).status_code == 422
    return {"years": len(rents), "slides": len(pages), "mixed_units_rejected": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--production", action="store_true", help="Send generated fixtures to www.askbird.io")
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
    failed = []
    with client:
        version = client.get("/api/health").raise_for_status().json()["version"]
        print(json.dumps({"version": version, "production": args.production}), flush=True)
        for probe in (document, slides, dashboard, workbook, annual, archived_sales,
                      illustrated_revision, comparison_revision, qualified_ranges, decimal_sales, sales_rollup,
                      worksheet_choice):
            try:
                result = probe(client)
            except (AssertionError, KeyError, ValueError, httpx.HTTPError) as exc:
                failed.append(probe.__name__)
                result = {"error": type(exc).__name__, "detail": str(exc)[:180]}
            print(json.dumps({probe.__name__: result}), flush=True)
        if client.get("/api/health").raise_for_status().json()["version"] != version:
            failed.append("version changed")
    if failed:
        raise SystemExit("Failed: " + ", ".join(failed))


if __name__ == "__main__":
    main()
