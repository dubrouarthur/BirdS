"""Reopen synthetic presentations after a series of native edits.

Local by default. --production sends only generated fixtures to the public
Office service. No chat, renderer, model, sign-in or payment is required.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import sys
from pathlib import Path

import httpx
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.util import Inches

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.check_office_delivery import PUBLIC, _bytes, _native  # noqa: E402

MONTHS = ("Janvier", "Février", "Mars")
SERIES = {"Ventes": (121, 89, 153), "Objectif": (100, 100, 140)}


def _fixture():
    """An illustrated section links to a second slide with an editable chart."""
    deck = Presentation()
    region, figures = [deck.slides.add_slide(deck.slide_layouts[6]) for _ in range(2)]
    for slide, title, note in [(region, "Réseau", "Détailler la couverture."),
                               (figures, "Résultats", "Montants en milliers.")]:
        slide.shapes.add_textbox(*map(Inches, (1, 0.4, 8, 1))).text = title
        slide.notes_slide.notes_text_frame.text = note
    marker = io.BytesIO()
    Image.new("RGB", (128, 64), "#1a7264").save(marker, "PNG")
    picture = region.shapes.add_picture(marker, *map(Inches, (1, 2, 4, 2)))
    picture.click_action.target_slide = figures
    data = CategoryChartData()
    data.categories = MONTHS
    for name, values in SERIES.items():
        data.add_series(name, values)
    figures.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, *map(Inches, (1, 2, 8, 4)), data)
    return _bytes(deck), marker.getvalue()


def _title(state, page, before, after):
    block, = [b for b in state["blocks"] if b["page"] == page and b.get("text") == before]
    return {"id": block["id"], "page": page, "text": after}


def _reopen(client, raw, state, *titles):
    _, again = _native(client, raw, "pptx")
    assert again["blocks"] == state["blocks"] and again["total"] == len(titles)
    assert again["sha256"] == state["sha256"]
    slides = Presentation(io.BytesIO(raw)).slides
    assert [s.shapes[0].text if len(s.shapes) else None for s in slides] == list(titles)
    assert len({s.slide_id for s in slides}) == len(titles)
    notes = []
    for i, (slide, title) in enumerate(zip(slides, titles, strict=True), start=1):
        if title:
            assert any(b["page"] == i and b.get("text") == title for b in again["blocks"])
        if slide.has_notes_slide:
            part = slide.notes_slide.part
            assert part.part_related_by(RT.SLIDE) is slide.part
            notes.append(part.partname)
    assert len(notes) == len(set(notes)), "Two slides share mutable notes"
    return slides


def _chart(slide):
    assert slide.notes_slide.notes_text_frame.text == "Montants en milliers."
    chart, = [shape.chart for shape in slide.shapes if shape.has_chart]
    assert {s.name: tuple(s.values) for s in chart.series} == SERIES
    embedded = chart.part.part_related_by(RT.PACKAGE)
    rows = list(load_workbook(io.BytesIO(embedded.blob), data_only=True).active.values)
    assert rows[0][1:] == tuple(SERIES)
    assert rows[1:] == list(zip(MONTHS, *SERIES.values(), strict=True))


def illustrated_copy(client):
    """Duplicate a photo page, edit its copy alone, move it past the destination slide."""
    raw, marker = _fixture()
    raw, state = _native(client, raw, "pptx", {"id": "deck", "action": "duplicate", "page": 1})
    original, copy, chart = _reopen(client, raw, state, "Réseau", "Réseau", "Résultats")
    assert original.slide_id != copy.slide_id
    ids = original.slide_id, chart.slide_id, copy.slide_id
    raw, state = _native(client, raw, "pptx", _title(state, 2, "Réseau", "Réseau Sud"),
                         {"id": "deck", "action": "move", "page": 2, "to": 3})
    slides = _reopen(client, raw, state, "Réseau", "Résultats", "Réseau Sud")
    assert tuple(s.slide_id for s in slides) == ids
    for slide in (slides[0], slides[2]):
        assert slide.notes_slide.notes_text_frame.text == "Détailler la couverture."
        image = slide.shapes[1]
        assert image.image.blob == marker and image.click_action.target_slide is slides[1]
    _chart(slides[1])
    return {"revisions": 2, "reopens": 2, "independent_notes": 3, "picture_links": 2, "chart_series": 2}


def interrupted_insert(client):
    """Insert a page, reject an obsolete edit, then resume on the correct version."""
    raw, marker = _fixture()
    _, initial = _native(client, raw, "pptx")
    raw, state = _native(client, raw, "pptx", {"id": "deck", "action": "insert", "page": 1})
    slides = _reopen(client, raw, state, "Réseau", None, "Résultats")
    assert not slides[1].has_notes_slide
    obsolete = client.post("/api/office/native", json={
        "name": "Bilan.pptx", "data": base64.b64encode(raw).decode(), "runner_ask": True,
        "sha256": initial["sha256"], "edits": [_title(initial, 2, "Résultats", "Ancien bilan")],
    })
    assert obsolete.status_code == 409 and obsolete.json()["detail"]["code"] == "version_mismatch"
    raw, state = _native(client, raw, "pptx",
                         {"id": "new:decision", "page": 2, "text": "Décision", "x": .1, "y": .1, "w": .7, "h": .2},
                         _title(state, 3, "Résultats", "Bilan du trimestre"))
    slides = _reopen(client, raw, state, "Réseau", "Décision", "Bilan du trimestre")
    _chart(slides[2])
    raw, state = _native(client, raw, "pptx", {"id": "deck", "action": "move", "page": 3, "to": 1})
    slides = _reopen(client, raw, state, "Bilan du trimestre", "Réseau", "Décision")
    _chart(slides[0])
    assert slides[1].shapes[1].image.blob == marker
    assert slides[1].shapes[1].click_action.target_slide is slides[0]
    return {"revisions": 3, "reopens": 3, "stale_edit_status": 409, "chart_page": 1, "embedded_values": 6}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--production", action="store_true", help="Send only synthetic presentations to www.askbird.io")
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
        for probe in (illustrated_copy, interrupted_insert):
            print(json.dumps({probe.__name__: probe(client)}), flush=True)
        assert client.get("/api/health").raise_for_status().json()["version"] == version


if __name__ == "__main__":
    main()
