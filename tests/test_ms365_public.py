"""The downloadable add-in lives on the chat host. Only its HTML accepts Office frames."""

import io
import json
from pathlib import Path
from uuid import UUID
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from birds.web.server import CSP, create_app
from tests.test_web import settings

ROOT = Path(__file__).resolve().parents[1]
BASE = "/microsoft365/"
XML = "{http://schemas.microsoft.com/office/appforoffice/1.1}"
PUBLIC = "https://www.askbird.io" + BASE
FILES = {"panel.css", "panel.js", "excel.js", "word.js", "powerpoint.js"}
FILES |= {"action-preview.js", "excel-actions.js", "word-actions.js", "powerpoint-actions.js"}
FRAME = {"Sec-Fetch-Dest": "iframe"}


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(settings())) as c:
        yield c


def test_hosted_manifest_is_a_download_without_local_urls_or_host_header_input(client):
    source = ElementTree.parse(ROOT / "microsoft365" / "manifest.xml").getroot()
    r = client.get(BASE + "manifest.xml", headers={"Host": "example.invalid", "X-Forwarded-Host": "other.invalid"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/xml"
    assert r.headers["content-disposition"] == 'attachment; filename="bird-microsoft365.xml"'
    assert not any(word in r.text for word in ("localhost", "127.0.0.1", "invalid", "Private pilot", "Pilote privé"))
    root = ElementTree.fromstring(r.content)
    assert UUID(root.findtext(XML + "Id")) != UUID(source.findtext(XML + "Id"))
    assert root.find(XML + "DisplayName").get("DefaultValue") == "Bird pour Microsoft 365"
    assert root.findtext(XML + "Permissions") == "ReadWriteDocument"
    assert {e.get("Name") for e in root.findall(".//{*}Host")} == {"Document", "Presentation", "Workbook"}
    for tag, name in (("SourceLocation", ""), ("IconUrl", "icon-32.png"), ("HighResolutionIconUrl", "icon-64.png")):
        assert root.find(".//" + XML + tag).get("DefaultValue") == PUBLIC + name
        assert source.find(".//" + XML + tag).get("DefaultValue") == "https://localhost:3000" + BASE + name
    assert client.get(BASE + "manifest.xml").content == r.content


@pytest.mark.parametrize("name", ["", "index.html"])
def test_only_the_office_page_can_be_framed_by_office(client, name):
    r = client.get(BASE + name + "?name=serve.py", headers=FRAME)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert r.content == (ROOT / "microsoft365" / "index.html").read_bytes()
    assert "https://appsforoffice.microsoft.com/lib/1/hosted/office.js" in r.text
    assert "x-frame-options" not in r.headers
    csp = r.headers["content-security-policy"]
    assert "unsafe-" not in csp and "localhost" not in csp
    directives = {k: v for k, *v in (part.strip().split() for part in csp.split(";"))}
    assert directives["default-src"] == ["'none'"]
    assert directives["script-src"] == ["'self'", "https://appsforoffice.microsoft.com"]
    assert set(directives["frame-ancestors"]) == {
        "https://*.office.com", "https://*.officeapps.live.com", "https://*.cloud.microsoft",
        "https://*.microsoft365.com", "https://*.sharepoint.com", "https://onedrive.live.com",
    }
    for dest in ("object", "embed", "fencedframe"):
        assert client.get(BASE + name, headers={"Sec-Fetch-Dest": dest}).status_code == 403
    assert client.post(BASE + name, headers=FRAME).status_code == 403
    assert client.post(BASE + name).headers["x-frame-options"] == "DENY"


def test_public_files_are_only_the_static_addin_and_brand(client):
    for name in FILES | {"mark.svg", "icon-32.png", "icon-64.png"}:
        r = client.get(BASE + name)
        assert r.status_code == 200
        assert r.headers["Cross-Origin-Resource-Policy"] == ("cross-origin" if name.endswith(".png") else "same-origin")
        if name in FILES:
            assert r.content == (ROOT / "microsoft365" / name).read_bytes()
            assert r.headers["content-type"].startswith("text/css" if name.endswith(".css") else "text/javascript")
        elif name == "mark.svg":
            assert r.headers["content-type"] == "image/svg+xml"
        else:
            size = int(name[5:7])
            assert r.headers["content-type"] == "image/png"
            assert Image.open(io.BytesIO(r.content)).size == (size, size)
    for name in ("serve.py", "README.md", "propose", ".env", "panel.js.map", "a/index.html",
                 "__pycache__/serve.pyc", "%2e%2e%2fapp.py", "icon-192.png", "other.js"):
        assert client.get(BASE + name).status_code == 404
    for name in ("propose", "panel.js", "manifest.xml"):
        assert client.post(BASE + name, json={}).status_code in (404, 405)


def test_chat_and_non_html_routes_keep_all_frame_protections(client):
    for path in ("/", "/api/health", "/static/app.js", BASE + "panel.js", BASE + "manifest.xml",
                 BASE + "icon-32.png", BASE + "serve.py", BASE + "index.html.not"):
        for headers in ({}, FRAME):
            r = client.get(path, headers=headers)
            assert r.headers["content-security-policy"] == CSP
            assert r.headers["x-frame-options"] == "DENY"
            if headers:
                assert r.status_code == 403


def test_vercel_uploads_only_the_public_files_of_the_local_pilot():
    lines = (ROOT / ".vercelignore").read_text().splitlines()
    assert lines.index("!microsoft365/") < lines.index("microsoft365/*")
    allowed = {line.removeprefix("!microsoft365/") for line in lines[lines.index("microsoft365/*") + 1:]
               if line.startswith("!microsoft365/")}
    assert allowed == FILES | {"index.html", "manifest.xml"}
    blocked = json.loads((ROOT / "vercel.json").read_text())["functions"]["app.py"]["excludeFiles"]
    assert {"microsoft365/*.py", "microsoft365/*.md"} <= set(blocked.strip("{}").split(","))
