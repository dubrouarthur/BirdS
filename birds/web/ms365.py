"""Public Office task pane assets only. Never import or mount the local development server."""

from functools import lru_cache
from io import BytesIO
from pathlib import Path
from xml.dom import minidom
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from fastapi import FastAPI, Request
from fastapi.responses import Response
from PIL import Image

_ROOT = Path(__file__).resolve().parents[2] / "microsoft365"
_BRAND = Path(__file__).parent / "static" / "brand"
_BASE = "/microsoft365/"
_PAGES = {_BASE, _BASE + "index.html"}
_PRODUCTION = "https://www.askbird.io" + _BASE
ICONS = {f"icon-{size}.png": size for size in (16, 32, 64, 80)}
_INSTALLERS = {
    "windows.zip": ("Bird-Windows", {"Bird-Windows.cmd": "launch-windows.cmd",
                                     "Bird-Windows.ps1": "install-windows.ps1"}),
    "mac.zip": ("Bird-Mac", {"Bird-Mac.command": "install-mac.command"}),
}
_FILES = {
    "connect.html": "text/html",
    "connect.css": "text/css",
    "connect.js": "text/javascript",
    "pair.js": "text/javascript",
    "panel.css": "text/css",
    "panel.js": "text/javascript",
    "word.js": "text/javascript",
    "excel.js": "text/javascript",
    "office-chat.js": "text/javascript",
    "chat-reply.js": "text/javascript",
    "excel-context.js": "text/javascript",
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


def _commands():
    # ShowTaskpane opens the same origin as the base manifest. No background command runtime.
    icons = "".join(f'<bt:Image size="{n}" resid="Bird.Icon{n}"/>' for n in (16, 32, 80))
    hosts = "".join(f"""
      <Host xsi:type="{name}"><DesktopFormFactor>
        <ExtensionPoint xsi:type="PrimaryCommandSurface">
          <OfficeTab id="TabHome"><Group id="Bird.{name}.Group">
            <Label resid="Bird.Name"/><Icon>{icons}</Icon>
            <Control xsi:type="Button" id="Bird.{name}.Open">
              <Label resid="Bird.Open"/>
              <Supertip><Title resid="Bird.Open"/><Description resid="Bird.Help"/></Supertip>
              <Icon>{icons}</Icon>
              <Action xsi:type="ShowTaskpane">
                <TaskpaneId>Bird.Pane</TaskpaneId><SourceLocation resid="Bird.URL"/>
              </Action>
            </Control>
          </Group></OfficeTab>
        </ExtensionPoint>
      </DesktopFormFactor></Host>""" for name in ("Document", "Workbook", "Presentation"))
    images = "".join(f'<bt:Image id="Bird.Icon{n}" DefaultValue="{_PRODUCTION}icon-{n}.png"/>'
                     for n in (16, 32, 80))
    return f"""<VersionOverrides xmlns="http://schemas.microsoft.com/office/taskpaneappversionoverrides"
      xmlns:bt="http://schemas.microsoft.com/office/officeappbasictypes/1.0"
      xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="VersionOverridesV1_0">
      <Hosts>{hosts}</Hosts>
      <Resources>
        <bt:Images>{images}</bt:Images>
        <bt:Urls><bt:Url id="Bird.URL" DefaultValue="{_PRODUCTION}"/></bt:Urls>
        <bt:ShortStrings>
          <bt:String id="Bird.Name" DefaultValue="Bird"/>
          <bt:String id="Bird.Open" DefaultValue="Ouvrir Bird">
            <bt:Override Locale="en-US" Value="Open Bird"/><bt:Override Locale="en-GB" Value="Open Bird"/>
          </bt:String>
        </bt:ShortStrings>
        <bt:LongStrings>
          <bt:String id="Bird.Help" DefaultValue="Réviser la sélection ou préparer des modifications avec Bird.">
            <bt:Override Locale="en-US" Value="Review the selection or prepare changes with Bird."/>
            <bt:Override Locale="en-GB" Value="Review the selection or prepare changes with Bird."/>
          </bt:String>
        </bt:LongStrings>
      </Resources>
    </VersionOverrides>"""


@lru_cache(maxsize=1)
def _manifest() -> bytes:
    # Keep the sideload manifest and ID independent of the installed localhost pilot.
    # Only the trusted XML in the repository is parsed. Never derive URLs from the request.
    with minidom.parse(str(_ROOT / "manifest.xml")) as doc:
        def element(tag):
            return doc.getElementsByTagName(tag)[0]

        element("Id").firstChild.data = "0264b839-7b44-42ac-b713-61cc3600fe69"
        element("Version").firstChild.data = "1.1.0.0"
        title = element("DisplayName")
        title.setAttribute("DefaultValue", "Bird pour Microsoft 365")
        for translation in title.getElementsByTagName("Override"):
            translation.setAttribute("Value", "Bird for Microsoft 365")
        element("SourceLocation").setAttribute("DefaultValue", _PRODUCTION)
        element("IconUrl").setAttribute("DefaultValue", _PRODUCTION + "icon-32.png")
        element("HighResolutionIconUrl").setAttribute("DefaultValue", _PRODUCTION + "icon-64.png")
        with minidom.parseString(_commands()) as commands:
            doc.documentElement.appendChild(doc.importNode(commands.documentElement, deep=True))
        return doc.toxml(encoding="UTF-8")


@lru_cache(maxsize=4)
def _icon(size: int) -> bytes:
    with Image.open(_BRAND / "icon-192.png") as original:
        out = BytesIO()
        original.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS).save(out, format="PNG")
        return out.getvalue()


def _installer_bytes(name: str, label: str) -> bytes:
    """Keep terminal and manual downloads byte-identical across LF and CRLF checkouts."""
    raw = (_ROOT / _INSTALLERS[name][1][label]).read_bytes().replace(b"\r\n", b"\n")
    return raw.replace(b"\n", b"\r\n") if name == "windows.zip" else raw


@lru_cache(maxsize=2)
def _archive(name: str) -> bytes:
    _, files = _INSTALLERS[name]
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        for label in files:
            raw = _installer_bytes(name, label)
            item = ZipInfo(label, (2026, 12, 12, 0, 0, 0))
            item.create_system = 3
            item.external_attr = (0o100755 if label.endswith(".command") else 0o100644) << 16
            archive.writestr(item, raw, compress_type=ZIP_DEFLATED)
    return out.getvalue()


def register(app: FastAPI) -> None:
    headers = {"Cache-Control": "no-cache"}

    def script(name, label):
        return Response(_installer_bytes(name, label), media_type="application/octet-stream", headers={
            "Cache-Control": "no-store", "Content-Disposition": f'attachment; filename="{label}"',
            "X-Content-Type-Options": "nosniff",
        })

    @app.get("/office/mac", include_in_schema=False)
    def install_mac():
        return script("mac.zip", "Bird-Mac.command")

    @app.get("/office/windows.ps1", include_in_schema=False)
    def install_windows():
        return script("windows.zip", "Bird-Windows.ps1")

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
        if name in ICONS:
            return Response(_icon(ICONS[name]), media_type="image/png", headers=headers)
        if name in _INSTALLERS:
            filename = _INSTALLERS[name][0] + ".zip"
            return Response(_archive(name), media_type="application/zip", headers={
                **headers, "Content-Disposition": f'attachment; filename="{filename}"',
            })
        if name not in _FILES:
            return Response(status_code=404)
        path = (_BRAND if name == "mark.svg" else _ROOT) / name
        return Response(path.read_bytes(), media_type=_FILES[name],
                        headers={"Cache-Control": "no-store"} if name == "connect.html" else headers)
