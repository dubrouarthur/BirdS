"""HTTP boundary for the single Office editor. Real OOXML, no provider calls."""
from __future__ import annotations

import base64
import hashlib
import io
import zipfile

import pytest
from docx import Document
from fastapi.testclient import TestClient
from pptx import Presentation

from birds.web import delivery_previews, native_office
from birds.web.server import create_app
from birds.web.settings import Settings

PATH = "/api/office/native"


def encoded(raw):
    return base64.b64encode(raw).decode("ascii")


def package(ext="pptx"):
    output = io.BytesIO()
    if ext == "pptx":
        doc = Presentation()
        doc.slides.add_slide(doc.slide_layouts[0]).shapes.title.text = "Avant"
    else:
        doc = Document()
        doc.add_paragraph("Avant")
    doc.save(output)
    return output.getvalue()


def append(raw, name, content):
    out = io.BytesIO(raw)
    with zipfile.ZipFile(out, "a", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, content)
    return out.getvalue()


@pytest.fixture(scope="module")
def slides():
    return {"name": "Bilan.pptx", "data": encoded(package())}


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(Settings(rate_limit=0, demo_delay=0))) as c:
        yield c


@pytest.mark.parametrize(("ext", "kind"), [("pptx", "slides"), ("docx", "document")])
def test_native_reopen_after_edit(client, ext, kind):
    raw = package(ext)
    body = {"name": f"Bilan.{ext}", "data": encoded(raw)}
    first = client.post(PATH, json=body)
    assert first.status_code == 200 and first.headers["cache-control"] == "no-store"
    state = first.json()
    assert state["sha256"] == hashlib.sha256(raw).hexdigest() and state["kind"] == kind
    assert "data" not in state and "preview" not in state
    original = next(b for b in state["blocks"] if b.get("text") == "Avant")
    change = {"id": original["id"], "text": "Après"}
    patch = {**body, "edits": [change]}
    for version in (None, "0" * 64):
        failed = client.post(PATH, json={**patch, "sha256": version})
        assert failed.status_code == 409 and failed.json()["detail"]["code"] == "version_mismatch"
    patch["sha256"] = state["sha256"]
    assert client.post(PATH, json={**patch, "edits": [change, change]}).status_code == 422
    assert client.post(PATH, json={**patch, "edits": [{"id": "missing", "text": "x"}]}).status_code == 422
    changed = client.post(PATH, json=patch)
    assert changed.status_code == 200, changed.text[:130]
    result = changed.json()
    assert result["sha256"] != state["sha256"] and "preview" not in result
    saved = base64.b64decode(result["data"], validate=True)
    assert hashlib.sha256(saved).hexdigest() == result["sha256"]
    if ext == "pptx":
        assert Presentation(io.BytesIO(saved)).slides[0].shapes.title.text == "Après"
    else:
        assert Document(io.BytesIO(saved)).paragraphs[0].text == "Après"
    reopened = client.post(PATH, json={**body, "data": result["data"]}).json()
    assert reopened["blocks"] == result["blocks"]
    assert client.post(PATH, json={**patch, "data": result["data"]}).status_code == 409


def test_native_origin_code_and_limit(slides):
    with TestClient(create_app(Settings(rate_limit=2, access_code="test", demo_delay=0))) as c:
        allowed = {"x-bird-access": "test"}
        assert c.post(PATH, headers={**allowed, "origin": "https://other.invalid"}, json=slides).status_code == 403
        assert c.post(PATH, json=slides).status_code == 401
        assert c.post(PATH, headers=allowed, json=slides).status_code == 200
        assert c.post(PATH, headers=allowed, json=slides).status_code == 429


def test_native_slide_size_and_empty_last_slide_survive_save(client):
    from pptx.util import Inches

    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(8), Inches(10)
    first_slide = deck.slides.add_slide(deck.slide_layouts[6])
    first_slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text = "Avant"
    deck.slides.add_slide(deck.slide_layouts[6])
    stream = io.BytesIO()
    deck.save(stream)
    body = {"name": "Portrait.pptx", "data": encoded(stream.getvalue())}
    first = client.post(PATH, json=body).json()
    source = next(b for b in first["blocks"] if b.get("text") == "Avant")
    saved = client.post(PATH, json={**body, "sha256": first["sha256"],
                                   "edits": [{"id": source["id"], "text": "Après"}]}).json()
    for state in (first, saved):
        assert state["aspect"] == 0.8 and state["widthPt"] == 576 and state["total"] == 2
        assert {b["page"] for b in state["blocks"]} == {1}


@pytest.mark.parametrize("extra", [
    {"name": "../Bilan.pptx"}, {"name": "Bilan.pptm"}, {"name": "Bilan.docx"},
    {"data": "private-secret"}, {"edits": [{"id": "x", "x": ["private-secret"]}]},
    {"sha256": "private-secret"}, {"edits": ["private-secret"]}, {"lang": "private-secret"},
    {"edits": [{"id": "private-secret"}] * 201}, {"runner_ask": "private-secret"},
])
def test_invalid_input_never_echoes_content(client, slides, extra):
    r = client.post(PATH, json={**slides, **extra})
    assert r.status_code in {415, 422} and "private-secret" not in r.text and slides["data"][:120] not in r.text


@pytest.mark.parametrize(("name", "content"), [
    ("ppt/../out.xml", b"<doc/>"), ("ppt/%2e%2e/test.xml", b"<doc/>"), ("/test.xml", b"<doc/>"),
    ("PPT/Presentation.xml", b"<doc/>"), ("ppt/vbaProject.bin", b"x"),
    ("ppt/activeX/activeX1.xml", b"<doc/>"), ("ppt/embeddings/embedded.xlsx", b"bad"),
    ("ppt/item.xml", b'<!DOCTYPE item [<!ENTITY x "x">]><item>&x;</item>'),
    ("ppt/_rels/bad.xml.rels", b'<Relationships><Relationship Type="image" TargetMode="External" '
                               b'Target="https://example.invalid/x"/></Relationships>'),
    ("ppt/_rels/bad.xml.rels", b'<Relationships><Relationship Type="image" Target="../../x"/></Relationships>'),
])
def test_unsafe_package_rejected_before_parser(client, slides, name, content, monkeypatch):
    from birds.web import native_slides

    monkeypatch.setattr(native_slides, "process", lambda *_: pytest.fail("unsafe package reached parser"))
    raw = append(base64.b64decode(slides["data"]), name, content)
    r = client.post(PATH, json={**slides, "data": encoded(raw)})
    assert r.status_code == 422


def test_size_limits(client, slides, monkeypatch):
    with TestClient(create_app(Settings(max_inline_file_bytes=1, rate_limit=0))) as c:
        assert c.post(PATH, json=slides).status_code == 413
    monkeypatch.setattr(native_office, "ZIP_MAX_BYTES", 1)
    assert client.post(PATH, json=slides).status_code == 413


@pytest.mark.parametrize(("ext", "key"), [("pptx", "thumb"), ("docx", "thumbnail")])
def test_preview_size_must_not_prevent_saving_original_media(client, monkeypatch, ext, key):
    from PIL import Image
    from pptx.util import Inches

    image, raw = io.BytesIO(), io.BytesIO()
    pixels = hashlib.shake_256(b"test").digest(128 * 128 * 3)
    Image.frombytes("RGB", (128, 128), pixels).save(image, "PNG")
    if ext == "pptx":
        doc = Presentation(io.BytesIO(package(ext)))
        doc.slides[0].shapes.add_picture(image, Inches(1), Inches(1), width=Inches(1))
    else:
        doc = Document(io.BytesIO(package(ext)))
        doc.add_picture(image)
    doc.save(raw)
    body = {"name": f"Bilan.{ext}", "data": encoded(raw.getvalue())}
    first = client.post(PATH, json=body).json()
    assert len(first["blocks"][-1][key]) > 4096
    source = next(b for b in first["blocks"] if b.get("text") == "Avant")
    patch = {**body, "sha256": first["sha256"], "edits": [{"id": source["id"], "text": "Après"}]}
    monkeypatch.setattr(native_office, "_MAX_RESPONSE", len(body["data"]) + 4096)
    saved = client.post(PATH, json=patch).json()
    assert key not in saved["blocks"][-1] and saved["blocks"][-1]["kind"] == "image"
    assert any(b.get("text") == "Après" for b in saved["blocks"])
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(saved["data"]))) as archive:
        assert archive.read(next(n for n in archive.namelist() if "/media/" in n)) == image.getvalue()
    monkeypatch.setattr(native_office, "_MAX_RESPONSE", len(body["data"]) // 2)
    assert client.post(PATH, json=patch).status_code == 413


def test_only_render_saved_bytes_when_permitted(slides, monkeypatch):
    calls = []

    def render(entry, cfg, ctx, lang):
        assert cfg.runner_ask is False and ctx.seconds_left() > 0
        calls.append(entry["data"])
        if len(calls) == 1:
            return {"kind": "slides", "v": 2}
        if len(calls) == 2:
            return None
        if len(calls) == 3:
            return {"kind": "document"}
        raise TimeoutError

    monkeypatch.setattr(delivery_previews, "render_revision", render)
    config = Settings(rate_limit=0, runner_url="https://example.invalid", runner_token="test", runner_ask=True)
    with TestClient(create_app(config)) as c:
        first = c.post(PATH, json=slides).json()
        source = next(b for b in first["blocks"] if b.get("text") == "Avant")
        patch = {**slides, "edits": [{"id": source["id"], "text": "Après"}], "sha256": first["sha256"]}
        for options in ({}, {"runner_ask": True}):
            assert "preview" not in c.post(PATH, json={**patch, **options}).json()
        assert not calls
        patch["runner_ask"] = False
        saved = c.post(PATH, json=patch).json()
        assert calls == [saved["data"]] and saved["data"] != slides["data"]
        assert saved["preview"]["kind"] == "slides"
        for _ in range(3):
            fallback = c.post(PATH, json=patch).json()
            assert "preview" not in fallback and fallback["data"] == calls[-1]
            assert hashlib.sha256(base64.b64decode(fallback["data"])).hexdigest() == fallback["sha256"]
            assert any(b.get("text") == "Après" for b in fallback["blocks"])


def test_native_chart_keeps_its_embedded_workbook(client):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Avant"
    values = CategoryChartData()
    values.categories = ["Janvier", "Février", "Mars"]
    values.add_series("Commandes", (250, 380, 405))
    slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(6), Inches(4), values)
    stream = io.BytesIO()
    deck.save(stream)
    body = {"name": "Bilan.pptx", "data": encoded(stream.getvalue())}
    first = client.post(PATH, json=body).json()
    source = next(b for b in first["blocks"] if b.get("text") == "Avant")
    saved = client.post(PATH, json={**body, "sha256": first["sha256"],
                                   "edits": [{"id": source["id"], "text": "Après"}]}).json()
    reopened = Presentation(io.BytesIO(base64.b64decode(saved["data"]))).slides[0]
    assert reopened.shapes.title.text == "Après"
    chart = next(s.chart for s in reopened.shapes if s.has_chart)
    assert list(chart.series[0].values) == [250, 380, 405]
