"""The logos of the connector library (docs/MCP.md « Logos de la bibliothèque »): local files that Bird serves from
``birds/web/static/connectors/icons/`` (CSP: the browser never contacts a third party), drawn by the page as a tile.

Where a logo comes from, in this order (``scripts/connector_icons.py`` writes the files and the catalogue's ``icon``
fields, ``scripts/connector_icons.json`` says which logo is whose):

- ``simple-icons`` — the Simple Icons package (CC0 1.0; some icons carry their own licence, kept): one path, drawn as
  a **glyph** (a mask) in the brand's colour, which the catalogue keeps as data (``color``);
- ``svg-logos`` — Gil Barbara's SVG Logos (CC0 1.0), full-colour **images**;
- ``lobe-icons`` — LobeHub's AI brand icons (MIT), glyphs or full-colour images;
- ``thesvg`` — theSVG's brand icons (package MIT; each logo used under its owner's terms, recorded), full colour;
- ``site`` — the vendor's own icon, fetched from its official site at build time only, its address recorded.

A publisher none of these covers keeps its monogram, drawn by the page. The trademarks belong to their owners; the
logos only name the service (the library's footer and docs/MCP.md say so).

Everything that comes from a package or a site is data: an SVG is rebuilt here from an allow-list of elements and
attributes (no script, no style sheet, no event, no outside reference, no text), so a file served from Bird's own origin
can never run anything, whoever opens it. :func:`is_clean` is what the tests check on every file of the directory.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import quoteattr

ICONS = Path(__file__).resolve().parents[1] / "static" / "connectors" / "icons"
FILE = re.compile(r"^(si|logos|lobe|tsvg|site)-[a-z0-9][a-z0-9-]{0,56}\.(svg|png|webp)$")
SOURCES = {"si": "simple-icons", "logos": "svg-logos", "lobe": "lobe-icons", "tsvg": "thesvg", "site": "site"}
KINDS = ("glyph", "image")  # a one-colour mask tinted by the page, or a picture drawn as it is
COLOR = re.compile(r"^[0-9A-F]{6}$")
LICENSE = re.compile(r"^[A-Za-z0-9.+-]{2,24}$")
MAX_SVG = 64_000  # bytes, the input; what is kept is far smaller
MAX_NODES = 1500
MAX_DEPTH = 24

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
# shapes, groups and paint servers: nothing that runs, loads, links or writes text
ELEMENTS = {"svg", "g", "path", "circle", "ellipse", "rect", "polygon", "polyline", "line", "defs", "linearGradient",
            "radialGradient", "stop", "clipPath", "mask", "use"}  # fmt: skip
GEOMETRY = {"d", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "fx", "fy", "fr", "width", "height",
            "points", "offset", "pathLength"}  # fmt: skip
PAINT = {"fill", "fill-opacity", "fill-rule", "clip-rule", "stroke", "stroke-width", "stroke-linecap",
         "stroke-linejoin", "stroke-miterlimit", "stroke-opacity", "stroke-dasharray", "stroke-dashoffset", "opacity",
         "stop-color", "stop-opacity", "clip-path", "mask", "transform", "color"}  # fmt: skip
STRUCTURE = {"id", "gradientUnits", "gradientTransform", "spreadMethod", "clipPathUnits", "maskUnits",
             "maskContentUnits", "href"}  # fmt: skip
ROOT = {"viewBox", "fill", "fill-rule", "clip-rule", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin"}
_LOCAL_URL = re.compile(r"^url\(#[A-Za-z0-9_.:-]{1,80}\)$")
_LOCAL_HREF = re.compile(r"^#[A-Za-z0-9_.:-]{1,80}$")
_VIEWBOX = re.compile(r"^-?[\d.]+(?:e-?\d+)?(?:[\s,]+-?[\d.]+(?:e-?\d+)?){3}$")
_VALUE = re.compile(r"^[A-Za-z0-9#%.,:;()_\s+\-/]{0,20000}$")  # numbers, colours, path data, ids, transforms
_BAD = re.compile(r"javascript|data:|expression|@import|\\", re.I)
# the CSS functions a logo may use (case is ignored by CSS, so here too): a local url(#id), colours and transforms;
# anything else (image(), image-set(), src(), element(), attr()…) is how a value could reach outside the file
_FUNCTION = re.compile(r"([A-Za-z_-][A-Za-z0-9_-]*)\s*\(")
_FUNCTIONS = {"url", "rgb", "rgba", "hsl", "hsla", "matrix", "translate", "scale", "rotate", "skewx", "skewy"}


class IconError(ValueError):
    """An SVG Bird refuses to serve (malformed, a document type, nothing drawable left)."""


def _local(tag: str) -> str | None:
    """The SVG element's local name, or None for anything outside the SVG namespace."""
    if tag.startswith("{" + SVG_NS + "}"):
        return tag[len(SVG_NS) + 2 :]
    return None


def _safe_value(name: str, value: str) -> str | None:
    v = " ".join(value.split())
    if not _VALUE.match(v) or _BAD.search(v):
        return None
    if any(f.lower() not in _FUNCTIONS for f in _FUNCTION.findall(v)):
        return None
    if re.search(r"url\s*\(", v, re.I) and not _LOCAL_URL.match(v):
        return None  # a paint server or a clip path of this file only, never an address (URL( or Url( alike)
    if name == "href" and not _LOCAL_HREF.match(v):
        return None
    return v


def _declarations(text: str) -> list[tuple[str, str]]:
    """The paint properties of a CSS declaration block (``fill:#fff;opacity:.5``), values checked; nothing else."""
    out = []
    for decl in text.split(";"):
        prop, _, value = decl.partition(":")
        prop = prop.strip().lower()
        if prop in PAINT and (v := _safe_value(prop, value.strip())) is not None and v:
            out.append((prop, v))
    return out


def _class_rules(root: ET.Element) -> dict[str, list[tuple[str, str]]]:
    """``.name{…}`` rules of the file's style sheets (an exported logo often paints through them), as declarations to
    copy onto the elements; any other selector or at-rule is ignored, and the style sheet itself is never kept."""
    rules: dict[str, list[tuple[str, str]]] = {}
    for el in root.iter():
        if _local(el.tag) != "style":
            continue
        css = re.sub(r"/\*.*?\*/", "", "".join(el.itertext()), flags=re.S)
        css = re.sub(r"@[^{};]*;", "", css)  # @import, @charset…: dropped, without taking the next rule with them
        for selectors, body in re.findall(r"([^{}@]+)\{([^{}]*)\}", css):
            decls = _declarations(body)
            for sel in selectors.split(","):
                if m := re.fullmatch(r"\s*\.([A-Za-z0-9_-]{1,60})\s*", sel):
                    rules.setdefault(m.group(1), []).extend(decls)
    return rules


def _attributes(el: ET.Element, allowed: set[str], rules: dict | None = None) -> list[tuple[str, str]]:
    """The allowed attributes, then what the file's class rules and the style attribute say (in CSS order: an inline
    style wins over a class rule, which wins over an attribute), all written as plain attributes."""
    out: dict[str, str] = {}
    for raw, value in el.attrib.items():
        name = "href" if raw == "{" + XLINK_NS + "}href" else raw
        if name in allowed and (v := _safe_value(name, value)) is not None:
            out[name] = v
    for cls in el.attrib.get("class", "").split():
        out.update((rules or {}).get(cls, []))
    out.update(_declarations(el.attrib.get("style", "")))
    return list(out.items())


def _rebuild(el: ET.Element, depth: int, count: list[int], rules: dict) -> str:
    name = _local(el.tag)
    if name not in ELEMENTS or name == "svg" or depth > MAX_DEPTH:
        return ""  # an element outside the allow-list goes with all it holds (script, style, text, image, a…)
    count[0] += 1
    if count[0] > MAX_NODES:
        raise IconError("too many elements")
    attrs = _attributes(el, GEOMETRY | PAINT | STRUCTURE, rules)
    if name == "use" and not any(k == "href" for k, _ in attrs):
        return ""  # a use pointing outside this file
    inner = "".join(_rebuild(child, depth + 1, count, rules) for child in el)
    if name in ("g", "defs", "clipPath", "mask") and not inner:
        return ""  # an empty container draws nothing
    head = "<" + name + "".join(f" {k}={quoteattr(v)}" for k, v in attrs)
    return head + (">" + inner + f"</{name}>" if inner else "/>")


def sanitize_svg(text: str) -> str:
    """The SVG rebuilt from the allow-list, on one line: ``<svg xmlns=… viewBox=…>shapes</svg>``. Raises IconError."""
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_SVG:
        raise IconError("not an SVG of a reasonable size")
    low = text.lower()
    if "<!doctype" in low or "<!entity" in low or "<?xml-stylesheet" in low:
        raise IconError("a document type or an entity: refused")  # no entity expansion, ever
    try:
        root = ET.fromstring(text.strip())
    except ET.ParseError as e:
        raise IconError(f"not well-formed: {e}") from None
    if _local(root.tag) != "svg":
        raise IconError("the root is not an SVG element")
    box = " ".join(root.attrib.get("viewBox", "").replace(",", " ").split())
    if not _VIEWBOX.match(box):
        w, h = root.attrib.get("width", ""), root.attrib.get("height", "")
        if not (re.fullmatch(r"\d+(\.\d+)?", w) and re.fullmatch(r"\d+(\.\d+)?", h)):
            raise IconError("no viewBox")
        box = f"0 0 {w} {h}"
    rules = _class_rules(root)
    attrs = [("viewBox", box)] + [(k, v) for k, v in _attributes(root, ROOT, rules) if k != "viewBox" and k in ROOT]
    count = [0]
    inner = "".join(_rebuild(child, 1, count, rules) for child in root)
    if not re.search(r"<(path|circle|ellipse|rect|polygon|polyline|line|use)\b", inner):
        raise IconError("nothing drawable left")
    return f'<svg xmlns="{SVG_NS}"' + "".join(f" {k}={quoteattr(v)}" for k, v in attrs) + f">{inner}</svg>"


def is_clean(text: str) -> bool:
    """A file as Bird serves it: what the sanitizer gives back unchanged."""
    try:
        return sanitize_svg(text) == text.strip()
    except IconError:
        return False


def wrap(body: str, width: int, height: int) -> str:
    """An Iconify icon body (svg-logos) as an SVG document, to be sanitized like any other."""
    return f'<svg xmlns="{SVG_NS}" xmlns:xlink="{XLINK_NS}" viewBox="0 0 {int(width)} {int(height)}">{body}</svg>'
