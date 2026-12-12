"""Loopback pilot only. Never calls Microsoft, an inference provider or a real Bird account."""
import io
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from birds.web.api_v1 import RunBody
from microsoft365 import serve

PATH = "/microsoft365/propose"
HEADERS = {"Origin": serve.ORIGIN, "X-Bird-Office": "1"}
DATA = {"intent": "shorten", "text": "Bilan au 12 juin"}


@pytest.fixture
def panel(monkeypatch):
    monkeypatch.delenv("BIRD_API_KEY", raising=False)
    with TestClient(serve.app, base_url=serve.ORIGIN) as client:
        yield client


def test_sideload_assets_only(panel):
    r = panel.get("/microsoft365/")
    assert r.status_code == 200 and "office.js" in r.text and r.headers["cache-control"] == "no-store"
    assert "frame-ancestors" in r.headers["content-security-policy"]
    for size in (32, 64):
        logo = panel.get(f"/microsoft365/icon-{size}.png")
        assert Image.open(io.BytesIO(logo.content)).size == (size, size)
    for asset in serve.PUBLIC:
        assert panel.get("/microsoft365/" + asset).status_code == 200
    assert panel.get("/microsoft365/serve.py").status_code == 404
    assert panel.get("/microsoft365/", headers={"host": "outside.invalid"}).status_code == 400


def test_office_cdn_cannot_block_local_recovery_ui(panel):
    from lxml import html

    doc = html.fromstring(panel.get("/microsoft365/").content)
    runtime, = doc.xpath("//head/script[@id='office-runtime']")
    assert "async" in runtime.attrib
    assert runtime.get("src") == "https://appsforoffice.microsoft.com/lib/1/hosted/office.js"
    assert doc.xpath("//head/script[@src='./panel.js' and @type='module']")
    assert doc.xpath("//button[@id='retry' and @hidden]")
    assert doc.xpath("//button[@id='read' and @disabled]")


def test_no_implicit_access_or_document_upload(panel):
    assert panel.post(PATH, json=DATA).status_code == 403
    assert panel.post(PATH, json=DATA, headers={**HEADERS, "Origin": "https://example.net"}).status_code == 403
    assert panel.post(PATH, json=DATA, headers=HEADERS).status_code == 503
    for invalid in [{"text": "a\nb"}, {"text": "s" * 2001}, {"intent": "email"}, {"file": "memo.docx"}]:
        assert panel.post(PATH, headers=HEADERS, json=DATA | invalid).status_code == 422
    assert panel.post(PATH, headers=HEADERS, json=DATA | {"text": "s" * 17000}).status_code == 413


def test_loopback_pilot_cannot_forward_an_office_plan(panel, monkeypatch):
    """Agir is hosted only. A host compatibility failure must not fall through to the local rewrite relay."""
    monkeypatch.setenv("BIRD_API_KEY", "synthetic-only")
    plan = {"host": "word", "lang": "fr", "instruction": "Ajoute un tableau."}
    with patch.object(httpx.AsyncClient, "post") as upstream:
        assert panel.post("/api/microsoft365/plan", headers=HEADERS, json=plan).status_code == 404
        assert panel.post(PATH, headers=HEADERS, json=plan).status_code == 422
        upstream.assert_not_called()


@pytest.mark.parametrize("status,expected", [("completed", 200), ("incomplete", 502), ("busy", 429)])
def test_only_selected_text_reaches_bird(panel, monkeypatch, status, expected):
    monkeypatch.setenv("BIRD_API_KEY", "synthetic-only")

    async def upstream(client, url, *, headers, json):
        assert url == serve.SOURCE and not client.follow_redirects
        assert headers["Authorization"] == "Bearer synthetic-only"
        request = RunBody.model_validate(json)
        assert not request.files and not request.images and not any(request.tools.model_dump().values())
        assert len(request.messages) == 1 and request.messages[0].content == DATA["text"]
        return httpx.Response(429 if status == "busy" else 200,
                              json={"status": status, "answer": {"text": "Bilan du 12 juin"}})

    with patch.object(httpx.AsyncClient, "post", upstream):
        response = panel.post(PATH, headers=HEADERS, json=DATA)
    assert response.status_code == expected
    assert "synthetic-only" not in response.text
    if expected == 200:
        assert response.json() == {"text": "Bilan du 12 juin"}
