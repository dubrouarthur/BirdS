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
from openpyxl import Workbook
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
    return {"sales": data["total"], "slides": len(pages)}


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
        for probe in (document, slides, dashboard, annual):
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
