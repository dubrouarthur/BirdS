"""Public Office task pane assets only. Never import or mount the local development server."""

from functools import lru_cache
from io import BytesIO
from pathlib import Path
from xml.dom import minidom

from fastapi import FastAPI, Request
from fastapi.responses import Response
from PIL import Image

_ROOT = Path(__file__).resolve().parents[2] / "microsoft365"
_BRAND = Path(__file__).parent / "static" / "brand"
_BASE = "/microsoft365/"
_PAGES = {_BASE, _BASE + "index.html"}
_PRODUCTION = "https://www.askbird.io" + _BASE
_FILES = {
    "panel.css": "text/css",
    "panel.js": "text/javascript",
    "word.js": "text/javascript",
    "excel.js": "text/javascript",
    "powerpoint.js": "text/javascript",
    "action-preview.js": "text/javascript",
    "excel-actions.js": "text/javascript",
    "word-actions.js": "text/javascript",
    "powerpoint-actions.js": "text/javascript",
    "mark.svg": "image/svg+xml",
}
_CSP = (
    "default-src 'none'; script-src 'self' https://appsforoffice.microsoft.com; "
    "style-src 'self'; img-src 'self'; connect-src 'self' https://appsforoffice.microsoft.com; "
    "frame-ancestors https://*.office.com https://*.officeapps.live.com https://*.cloud.microsoft "
    "https://*.microsoft365.com https://*.sharepoint.com https://onedrive.live.com; base-uri 'none'; form-action 'none'"
)


def is_panel(request: Request) -> bool:
    return request.method == "GET" and request.scope["path"] in _PAGES


def panel_headers(headers) -> None:
    # X-Frame-Options cannot express Office's allowed parent hosts. CSP applies to every ancestor.
    del headers["X-Frame-Options"]
    headers["Content-Security-Policy"] = _CSP


@lru_cache(maxsize=1)
def _manifest() -> bytes:
    # Keep the sideload manifest and ID independent of the installed localhost pilot.
    # Only the trusted XML in the repository is parsed. Never derive URLs from the request.
    with minidom.parse(str(_ROOT / "manifest.xml")) as doc:
        def element(tag):
            return doc.getElementsByTagName(tag)[0]

        element("Id").firstChild.data = "0264b839-7b44-42ac-b713-61cc3600fe69"
        title = element("DisplayName")
        title.setAttribute("DefaultValue", "Bird pour Microsoft 365")
        for translation in title.getElementsByTagName("Override"):
            translation.setAttribute("Value", "Bird for Microsoft 365")
        element("SourceLocation").setAttribute("DefaultValue", _PRODUCTION)
        element("IconUrl").setAttribute("DefaultValue", _PRODUCTION + "icon-32.png")
        element("HighResolutionIconUrl").setAttribute("DefaultValue", _PRODUCTION + "icon-64.png")
        return doc.toxml(encoding="UTF-8")


@lru_cache(maxsize=2)
def _icon(size: int) -> bytes:
    with Image.open(_BRAND / "icon-192.png") as original:
        out = BytesIO()
        original.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS).save(out, format="PNG")
        return out.getvalue()


def register(app: FastAPI) -> None:
    headers = {"Cache-Control": "no-cache"}

    @app.get(_BASE, include_in_schema=False)
    @app.get(_BASE + "index.html", include_in_schema=False)
    def panel():
        return Response((_ROOT / "index.html").read_bytes(), media_type="text/html", headers=headers)

    @app.get(_BASE + "manifest.xml", include_in_schema=False)
    def manifest():
        return Response(_manifest(), media_type="application/xml", headers={
            **headers, "Content-Disposition": 'attachment; filename="bird-microsoft365.xml"',
        })

    @app.get(_BASE + "{name}", include_in_schema=False)
    def asset(name: str):
        if name in ("icon-32.png", "icon-64.png"):
            return Response(_icon(32 if name == "icon-32.png" else 64), media_type="image/png", headers=headers)
        if name not in _FILES:
            return Response(status_code=404)
        path = (_BRAND if name == "mark.svg" else _ROOT) / name
        return Response(path.read_bytes(), media_type=_FILES[name], headers=headers)
