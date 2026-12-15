"""Inspect and patch individual editable objects inside the original PowerPoint package.

The API validates the archive limits and the digest of the inspected file. No
embedded script runs here. For a cover change Bird builds just one new page. Only
affected slide and chart parts are reserialized, leaving other media and notes intact.
"""

from __future__ import annotations

import base64
import io
import json
import posixpath
import re
import zipfile
from bisect import bisect_left, bisect_right
from copy import copy, deepcopy
from difflib import SequenceMatcher
from itertools import accumulate, pairwise
from uuid import NAMESPACE_URL, uuid5

from lxml import etree as ET
from PIL import Image, ImageDraw

from birds.canvas import native_runs

from .native_chart_edit import ChartEdits, ChartReadOnly

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
RELS = "ppt/_rels/presentation.xml.rels"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
P14 = "{http://schemas.microsoft.com/office/powerpoint/2010/main}"
PRESENTATION = "ppt/presentation.xml"
TYPES = "[Content_Types].xml"
MAX_SLIDES = 200
SOURCE = "customXml/birdDeck.xml"
GEOMETRY = {"x", "y", "w", "h"}
STYLE = {"size", "bold", "italic", "underline", "color"}
ALIGNMENT = {"left": "l", "center": "ctr", "right": "r", "justify": "just"}
MAX_RANGES = 500
FILL = {A + s for s in ("solidFill", "noFill", "gradFill", "blipFill", "pattFill", "grpFill")}
KINDS = {P + s for s in ("sp", "pic", "graphicFrame", "grpSp", "cxnSp")}
GRAPHIC = f"{A}graphic/{A}graphicData"
TABLE = f"{GRAPHIC}/{A}tbl"
THUMB_BUDGET = 150_000


def _xml(z, name, changes=None):
    data = changes[name] if changes and name in changes else z.read(name)
    node = ET.fromstring(data, ET.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))
    if node.getroottree().docinfo.doctype:
        raise ValueError("DTD in slide package")
    return node


def _bytes(node):
    return ET.tostring(node, encoding="UTF-8", xml_declaration=True, standalone=True)


def _path(base, target):
    return posixpath.normpath(posixpath.join(base, target)).lstrip("/")


def _slides(z):
    pres = _xml(z, PRESENTATION)
    size = pres.find(P + "sldSz")
    if size is None:
        raise ValueError("no page size")
    dims = int(size.get("cx")), int(size.get("cy"))
    if not all(914400 <= n <= 56 * 914400 for n in dims):
        raise ValueError("invalid page size")
    names = {
        r.get("Id"): _path("ppt", r.get("Target", ""))
        for r in _xml(z, RELS)
        if r.get("Type") == R[1:-1] + "/slide" and r.get("TargetMode", "Internal") == "Internal"
    }
    ordered = [names[s.get(R + "id")] for s in pres.findall(P + "sldIdLst/" + P + "sldId")]
    if not 1 <= len(ordered) <= MAX_SLIDES or len(set(ordered)) != len(ordered):
        raise ValueError("invalid slide list")
    if not all(re.fullmatch(r"ppt/slides/[^/]+\.xml", n) for n in ordered):
        raise ValueError("invalid slide part")
    return dims, ordered


def _transform(shape):
    if shape.tag == P + "graphicFrame":
        return shape.find(P + "xfrm")
    pr = P + ("grpSpPr" if shape.tag == P + "grpSp" else "spPr")
    return shape.find(pr + "/" + A + "xfrm")


def _dimension_mark(draw, props, tr, off, width, height, scale):
    """Draw the single solid ellipse in a native Bird dimension drawing."""
    origin, size = tr.find(A + "off"), tr.find(A + "ext")
    x = int(origin.get("x")) - int(off.get("x"))
    y = int(origin.get("y")) - int(off.get("y"))
    right, bottom = x + int(size.get("cx")), y + int(size.get("cy"))
    color = _solid(props, {})
    if not (color and 0 <= x < right <= width and 0 <= y < bottom <= height
            and props.find(f"{A}ln/{A}noFill") is not None):
        raise ValueError("unsupported dimension drawing")
    draw.ellipse(tuple(round(v * scale) for v in (x, y, right, bottom)), fill=color)


def _dimension_strokes(draw, path, color, stroke, width, height):
    if not 2 <= len(path) <= 256:
        raise ValueError("invalid line count")
    previous = None
    for segment in path:
        if len(segment) != 1 or segment[0].tag != A + "pt":
            raise ValueError("invalid line")
        x, y = int(segment[0].get("x")), int(segment[0].get("y"))
        if not (0 <= x <= 1000 and 0 <= y <= 1000):
            raise ValueError("outside drawing")
        point = round(x * (width - 1) / 1000), round(y * (height - 1) / 1000)
        if segment.tag == A + "lnTo" and previous is not None:
            draw.line((previous, point), fill=color, width=stroke)
        elif segment.tag != A + "moveTo":
            raise ValueError("unsupported drawing")
        previous = point


def _curves(group, tf):
    """Render supported Bird motifs and dimension drawings on a shared grid."""
    tag = group.find(f"{P}nvGrpSpPr/{P}cNvPr")
    if tag is None:
        return None
    motif = tag.get("name", "").removeprefix("Bird · ")
    if tag.get("name") != "Bird · " + motif or motif not in {
        "arches", "waves", "orbit", "Dimensions", "facets", "horizon", "rosette",
        "engraving", "vessel", "routes", "track", "still-life", "quays", "eiffel", "chateau",
    }:
        return None
    illustration = motif in {"quays", "eiffel", "chateau"}
    dimensions = motif == "Dimensions"
    solid = motif in {"facets", "horizon", "rosette", "still-life"}
    if tf.attrib or not 3 <= len(group) <= (25 if motif in {"engraving", "vessel"} else 22):
        return None
    off, ext = tf.find(A + "chOff"), tf.find(A + "chExt")
    if off is None or ext is None:
        return None
    w, h = int(ext.get("cx")), int(ext.get("cy"))
    if not 91440 <= min(w, h) <= max(w, h) <= 56 * 914400:
        return None
    scale = 512 / max(w, h)
    width, height = max(1, round(w * scale)), max(1, round(h * scale))
    image = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(image)
    for child in list(group)[2:]:
        tr = _transform(child)
        if child.tag != P + "sp" or tr is None or tr.attrib or child.find(".//" + A + "t") is not None:
            return None
        nv = child.find(f"{P}nvSpPr/{P}cNvPr")
        if nv is None or nv.get("hidden") in ("1", "true", "on"):
            return None
        props = child.find(P + "spPr")
        if (illustration or motif in {"Dimensions", "horizon", "routes"}) and props.find(f"{A}prstGeom[@prst='ellipse']") is not None:
            _dimension_mark(draw, props, tr, off, w, h, scale)
            continue
        if tr.find(A + "off").attrib != off.attrib or tr.find(A + "ext").attrib != ext.attrib:
            return None
        line = props.find(A + "ln")
        paths = props.findall(f"{A}custGeom/{A}pathLst/{A}path")
        if len(paths) != 1 or line is None or len(line) != 1:
            return None
        path = paths[0]
        if illustration:
            solid = path.get("fill") != "none"
            dimensions = not solid
        if solid:
            if (not (color := _solid(props, {})) or line.find(A + "noFill") is None
                    or path.attrib != {"w": "1000", "h": "1000"} or not 4 <= len(path) <= 12
                    or path[-1].tag != A + "close"):
                return None
        elif not (color := _solid(line, {})):
            return None
        elif (not 0 < (stroke := int(line.get("w"))) <= min(w, h) // 5
              or path.attrib != {"w": "1000", "h": "1000", "fill": "none"}):
            return None
        if dimensions:
            _dimension_strokes(draw, path, color, max(1, round(stroke * scale)), width, height)
            continue
        if not 2 <= len(path) <= 12 or path[0].tag != A + "moveTo" or len(path[0]) != 1:
            return None
        def point(pt):
            x, y = int(pt.get("x")), int(pt.get("y"))
            if pt.tag != A + "pt" or max(abs(x), abs(y)) > 2000:
                raise ValueError("invalid point")
            return round(x * width / 1000), round(y * height / 1000)

        last = path[0][0]
        points = [point(last)]
        for segment in list(path)[1:-1 if solid else None]:
            if solid and segment.tag == A + "lnTo" and len(segment) == 1:
                last = segment[0]
                points.append(point(last))
                continue
            if segment.tag != A + "cubicBezTo" or len(segment) != 3:
                return None
            control = [(int(pt.get("x")), int(pt.get("y"))) for pt in (last, *segment)]
            if any(abs(v) > 2000 for point in control for v in point):
                return None
            for i in range(41):
                t, u = i / 40, 1 - i / 40
                weights = (u**3, 3 * t * u**2, 3 * u * t**2, t**3)
                points.append(
                    tuple(
                        round(sum(f * pt[k] for f, pt in zip(weights, control, strict=True)) * n / 1000)
                        for k, n in enumerate((width, height))
                    )
                )
            last = segment[-1]
        if solid:
            draw.polygon(points, fill=color)
        else:
            draw.line(points, fill=color, width=max(1, round(stroke * scale)), joint="curve")
    out = io.BytesIO()
    image.save(out, format="PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def _picture(shape, path):
    """Only plain embedded photos, never a linked image, a movie poster or a tiled fill."""
    fill = shape.find(P + "blipFill")
    blip = shape.find(f"{P}blipFill/{A}blip")
    props = shape.find(f"{P}nvPicPr/{P}nvPr")
    return bool(shape.tag == P + "pic" and blip is not None and blip.get(R + "embed")
                and len(fill.findall(A + "blip")) == 1 and not blip.get(R + "link")
                and all(child.tag == A + "extLst" for child in blip)
                and props is not None and not len(props)
                and fill.find(A + "stretch") is not None and fill.find(A + "tile") is None
                and re.fullmatch(r"ppt/media/[^/]+\.(?:png|jpe?g)", path, re.I))


class _Thumbnails:
    """Optional object previews. Limit total output, decoded pixels and compressed input independently."""

    def __init__(self, z, changes, chart_edits):
        self.writer = ChartEdits(z, changes, chart_edits)
        self.z = z
        self.remaining = THUMB_BUDGET
        self.pixels = 24_000_000
        self.input_bytes = 6_000_000
        self.cache = {}
        self.groups = 8
        self.chart_input = 3_000_000
        self.chart_output = 120_000

    def _render(self, path, crop):
        if path not in self.z.NameToInfo:
            return None
        size = self.z.getinfo(path).file_size
        if size > min(self.input_bytes, 3_200_000):
            return None
        self.input_bytes -= size
        try:
            with Image.open(io.BytesIO(self.z.read(path)), formats=["PNG", "JPEG"]) as image:
                w, h = image.size
                if w * h > min(self.pixels, 12_000_000) or max(w, h) > 16000:
                    return None
                self.pixels -= w * h
                if any(crop):
                    left, top, right, bottom = crop
                    box = (
                        round(w * left / 100000),
                        round(h * top / 100000),
                        round(w * (1 - right / 100000)),
                        round(h * (1 - bottom / 100000)),
                    )
                    if box[0] >= box[2] or box[1] >= box[3]:
                        return None
                    image = image.crop(box)
                image.thumbnail((256, 256), Image.Resampling.LANCZOS)
                alpha = "A" in image.getbands() or "transparency" in image.info
                # Encode only raster pixels; no provider metadata, EXIF, filenames or embedded profiles.
                thumb = image.convert("RGBA" if alpha else "RGB")
                thumb.info.clear()
                stream = io.BytesIO()
                fmt = "PNG" if alpha else "JPEG"
                thumb.save(stream, format=fmt, quality=75)
                return f"data:image/{fmt.lower()};base64," + base64.b64encode(stream.getvalue()).decode("ascii")
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            return None

    def _charts(self, name, objects, palette):
        from .native_chart import chart_spec

        refs = _relationships(name)
        if refs not in self.z.NameToInfo:
            return
        charts = {r.get("Id"): r for r in _xml(self.z, refs)
                  if r.get("Type") == R[1:-1] + "/chart" and r.get("Id")}
        for shape, _, block in objects:
            if block.get("label") != "chart":
                continue
            ref = shape.find(f"{GRAPHIC}/{{*}}chart")
            rel = charts.get(ref.get(R + "id")) if ref is not None else None
            if rel is None:
                continue
            try:
                path = _target(self.z, name, rel)
                if not re.fullmatch(r"ppt/charts/[^/]+\.xml", path):
                    continue
                size = self.z.getinfo(path).file_size
                if size > min(self.chart_input, 512_000):
                    continue
                self.chart_input -= size
                spec = chart_spec(_xml(self.z, path), palette)
                if spec:
                    cost = len(json.dumps(spec, allow_nan=False))
                    if cost <= self.chart_output:
                        block["chart"] = spec
                        self.chart_output -= cost
            except (ValueError, TypeError, KeyError, ArithmeticError, ET.XMLSyntaxError):
                continue  # A malformed optional preview must not prevent editing the slide.
            if "chart" in block:
                self.writer.offer(name, shape, rel, block)

    def attach(self, name, objects, palette):
        if self.chart_output and any(block.get("label") == "chart" for _, _, block in objects):
            self._charts(name, objects, palette)
        for shape, tf, block in objects:
            if not self.groups or not self.remaining:
                break
            if block.get("label") == "group":
                self.groups -= 1
                try:
                    url = _curves(shape, tf)
                except (ValueError, TypeError, AttributeError):
                    continue
                if url and len(url) <= self.remaining:
                    block["thumb"] = url
                    self.remaining -= len(url)
        pictures = [(shape, block) for shape, _, block in objects if block["kind"] == "image"]
        refs = "ppt/slides/_rels/" + posixpath.basename(name) + ".rels"
        if not pictures or not self.remaining or refs not in self.z.NameToInfo:
            return
        paths = {
            rel.get("Id"): _path("ppt/slides", rel.get("Target", ""))
            for rel in _xml(self.z, refs)
            if rel.get("Type") == R[1:-1] + "/image" and rel.get("TargetMode", "Internal") == "Internal"
        }
        for shape, block in pictures:
            blip = shape.find(f"{P}blipFill/{A}blip")
            if blip is None or not blip.get(R + "embed"):
                continue
            path = paths.get(blip.get(R + "embed"), "")
            if not re.fullmatch(r"ppt/media/[^/]+\.(?:png|jpe?g)", path, re.I):
                continue
            rect = shape.find(f"{P}blipFill/{A}srcRect")
            try:
                crop = tuple(int(rect.get(k, 0)) if rect is not None else 0 for k in "ltrb")
            except ValueError:
                continue
            if min(crop) < 0 or max(crop) > 100000:
                continue
            key = path, crop
            if key not in self.cache:
                if len(self.cache) >= 24 or not self.remaining:
                    continue
                self.cache[key] = self._render(path, crop)
            url = self.cache[key]
            if url and len(url) <= self.remaining:
                block["thumb"] = url
                self.remaining -= len(url)
                if _picture(shape, path):
                    block["imageEditable"] = True


def _rgb(node):
    if node is None or len(node):
        return None  # transformed or translucent colours require compositing
    if node.tag not in {A + "srgbClr", A + "sysClr"}:
        return None
    value = node.get("lastClr" if node.tag == A + "sysClr" else "val", "")
    return "#" + value.lower() if re.fullmatch("[0-9A-Fa-f]{6}", value) else None


def _solid(props, palette):
    fill = props.find(A + "solidFill") if props is not None else None
    if fill is None or len(fill) != 1:
        return None
    node = fill[0]
    if node.tag == A + "schemeClr" and not len(node):
        return palette.get(node.get("val"))
    return _rgb(node)


def _theme(z, master, cache):
    refs = _relationships(master)
    if refs not in z.NameToInfo:
        return {}
    for rel in _xml(z, refs):
        if rel.get("Type") != R[1:-1] + "/theme" or rel.get("TargetMode", "Internal") != "Internal":
            continue
        path = _path(posixpath.dirname(master), rel.get("Target", ""))
        if not re.fullmatch(r"ppt/theme/[^/]+[.]xml", path) or path not in z.NameToInfo:
            continue
        if path not in cache:
            scheme = _xml(z, path).find(f"{A}themeElements/{A}clrScheme")
            cache[path] = {}
            if scheme is not None and len(scheme) <= 16:
                for child in scheme:
                    if isinstance(child.tag, str) and len(child) == 1 and (color := _rgb(child[0])):
                        cache[path][child.tag.removeprefix(A)] = color
        return cache[path]
    return {}


def _colours(root, parent):
    theme, mapping, background = parent
    overrides = root.find(f"{P}clrMapOvr/{A}overrideClrMapping")
    if overrides is not None:
        mapping = overrides.attrib
    own = root.find(f"{P}cSld/{P}bg")
    return theme, mapping, own if own is not None else background


def _shape_style(shape, palette):
    if shape.tag == P + "grpSp":
        return {"label": "group"}
    if shape.tag == P + "graphicFrame":
        if shape.find(TABLE) is not None:
            return {"label": "table"}
        if shape.find(f"{GRAPHIC}/{{*}}chart") is not None:
            return {"label": "chart"}
    style = {}
    geom = shape.find(f"{P}spPr/{A}prstGeom")
    # A picture may be carried by a shape's fill rather than its own p:pic.
    # Only advertise recolouring for plain shapes without complex paint or fields.
    if (
        shape.tag == P + "sp"
        and geom is not None
        and geom.get("prst") in ("rect", "roundRect", "ellipse")
        and shape.find(".//" + A + "fld") is None
        and all(child.tag not in FILL or child.tag in {A + "solidFill", A + "noFill"} for child in geom.getparent())
    ):
        style["preset"] = geom.get("prst")
        if color := _solid(geom.getparent(), palette):
            style["fill"] = color
    return style


def _set_fill(shape, value):
    if not isinstance(value, str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", value):
        raise ValueError("invalid shape colour")
    props = shape.find(P + "spPr")
    for child in list(props):
        if child.tag in FILL:
            props.remove(child)
    paint = ET.Element(A + "solidFill")
    ET.SubElement(paint, A + "srgbClr", val=value[1:].upper())
    # In DrawingML fill follows geometry and precedes the line, shadow and other effects.
    props.insert(props.index(props.find(A + "prstGeom")) + 1, paint)


def _layouts(z, name, cache, master=False):
    """Match slide placeholders by layout index, then master placeholders by type."""
    directory, leaf = posixpath.split(name)
    kind = "slideMaster" if master else "slideLayout"
    rels = f"{directory}/_rels/{leaf}.rels"
    if rels not in z.NameToInfo:
        return {}, ({}, {}, None)
    for rel in _xml(z, rels):
        if rel.get("Type") != R[1:-1] + "/" + kind or rel.get("TargetMode", "Internal") != "Internal":
            continue
        path = _path(directory, rel.get("Target", ""))
        if not re.fullmatch(rf"ppt/{kind}s/[^/]+\.xml", path):
            continue
        if path not in cache:
            root = _xml(z, path)
            if master:
                cmap = root.find(P + "clrMap")
                inherited, paint = {}, (_theme(z, path, cache), cmap.attrib if cmap is not None else {}, None)
            else:
                inherited, paint = _layouts(z, path, cache, master=True)
            transforms = {}
            cache[path] = transforms, _colours(root, paint)
            for shape in root.iter(P + "sp"):
                ph = shape.find(".//" + P + "ph")
                if ph is None:
                    continue
                role = ph.get("type", "obj")
                tf = _transform(shape)
                if tf is None:
                    parent_role = {"ctrTitle": "title", "subTitle": "body", "obj": "body", "pic": "body"}.get(
                        role, role
                    )
                    tf = inherited.get(parent_role)
                if tf is not None:
                    transforms[role if master else ph.get("idx", "0")] = tf
        return cache[path]
    return {}, ({}, {}, None)


def _geometry(transform, dims):
    if transform is None:
        return None
    off, ext = transform.find(A + "off"), transform.find(A + "ext")
    if off is None or ext is None:
        return None
    x, y = int(off.get("x")) / dims[0], int(off.get("y")) / dims[1]
    w, h = int(ext.get("cx")) / dims[0], int(ext.get("cy")) / dims[1]
    if min(w, h) <= 0 or x < 0 or y < 0 or x + w > 1.000001 or y + h > 1.000001:
        return None  # bleed/decorations cannot be positioned faithfully by the editor
    return dict(x=x, y=y, w=min(w, 1 - x), h=min(h, 1 - y))


def _position(shape, transform, dims, coords):
    x, y, w, h = (coords[k] for k in "xywh")
    if not all(type(v) in (float, int) and 0 <= v <= 1 for v in (x, y, w, h)):
        raise ValueError("invalid coordinate")
    if min(w, h) < 0.00001 or x + w > 1.000001 or y + h > 1.000001:
        raise ValueError("object outside slide")
    if _transform(shape) is None:
        transform = deepcopy(transform)
        properties = shape.find(P + "spPr")
        if properties is None:
            raise ValueError("invalid shape properties")
        properties.insert(0, transform)
    off, ext = transform.find(A + "off"), transform.find(A + "ext")
    off.set("x", str(round(x * dims[0])))
    off.set("y", str(round(y * dims[1])))
    ext.set("cx", str(round(w * dims[0])))
    ext.set("cy", str(round(h * dims[1])))


def _properties(props, palette):
    style = {}
    if props is None:
        return style
    for key, attr in (("bold", "b"), ("italic", "i")):
        if attr in props.attrib:
            style[key] = props.get(attr) in ("1", "true", "on")
    if "u" in props.attrib:
        style["underline"] = props.get("u") != "none"
    if props.get("sz", "").isdigit():
        style["size"] = int(props.get("sz")) / 100
    if color := _solid(props, palette):
        style["color"] = color.upper()
    return style


def _spans(body):
    """Offsets use the browser's UTF-16 units. Both soft breaks and paragraph boundaries appear as LF."""
    offset = 0
    for index, paragraph in enumerate(body.findall(A + "p")):
        if index:
            offset += 1
        for node in paragraph:
            if node.tag == A + "br":
                offset += 1
            elif node.tag == A + "r":
                text = node.findtext(A + "t", "")
                if text:
                    end = offset + len(text.encode("utf-16-le")) // 2
                    yield node, offset, end
                    offset = end


def _alignment(body):
    """Only surface a shared alignment; never flatten mixed paragraphs during inspection."""
    styles = body.find(A + "lstStyle")
    inherited = {}
    if styles is not None:
        inherited = {child.tag: child.get("algn") for child in styles if "algn" in child.attrib}
    values = set()
    for paragraph in body.findall(A + "p"):
        props = paragraph.find(A + "pPr")
        level = props.get("lvl", "0") if props is not None else "0"
        default = inherited.get(A + "defPPr")
        if re.fullmatch("[0-8]", level):
            default = inherited.get(f"{A}lvl{int(level) + 1}pPr", default)
        values.add(props.get("algn", default) if props is not None else default)
    return next((name for name, value in ALIGNMENT.items() if values == {value}), None)


def _set_alignment(body, value):
    if not isinstance(value, str) or value not in ALIGNMENT:
        raise ValueError("invalid alignment")
    for paragraph in body.findall(A + "p"):
        props = paragraph.find(A + "pPr")
        if props is None:
            props = ET.Element(A + "pPr")
            paragraph.insert(0, props)
        props.set("algn", ALIGNMENT[value])


def _read_style(body, palette):
    # A mixed box must not advertise its first word's format as the style of the entire box.
    uniform, ranges = None, []
    previous = None
    for run, start, end in _spans(body):
        inherited = _properties(run.getparent().find(f"{A}pPr/{A}defRPr"), palette)
        style = inherited | _properties(run.find(A + "rPr"), palette)
        uniform = style if uniform is None else {k: v for k, v in uniform.items() if style.get(k) == v}
        if style and len(ranges) < MAX_RANGES:
            if style == previous and ranges[-1]["end"] == start:
                ranges[-1]["end"] = end
            else:
                ranges.append(dict(start=start, end=end, **style))
        previous = style
    if uniform is None:
        uniform = _properties(body.find(f"{A}p/{A}pPr/{A}defRPr"), palette)
    if align := _alignment(body):
        uniform["align"] = align
    anchor = body.find(A + "bodyPr")
    if anchor is not None and anchor.get("anchor") in ("ctr", "b"):
        uniform["vertical"] = "center" if anchor.get("anchor") == "ctr" else "end"
    return {**uniform, "runs": ranges} if ranges else uniform


def _paragraph_text(p):
    return "".join("\n" if r.tag == A + "br" else r.findtext(A + "t", "") for r in p if r.tag in {A + "r", A + "br"})


def _lines(paragraphs):
    """The browser shows both a:br and paragraph boundaries as LF. Keep their distinct owners."""
    for p in paragraphs:
        br, runs = None, []
        for child in p:
            if child.tag == A + "br":
                yield p, br, runs
                br, runs = child, []
            elif child.tag == A + "r":
                runs.append(child)
        yield p, br, runs


def _write_run(node, value):
    """Adjacent words are not part of an unchanged hyperlink or click action."""
    run = node.getparent()
    props = run.find(A + "rPr")
    links = [el for el in props if el.tag in {A + "hlinkClick", A + "hlinkMouseOver"}] if props is not None else []
    if not value or not node.text:
        # Erase an obsolete action, not the font that the next edit should inherit.
        for el in links:
            props.remove(el)
    elif links and value != node.text and value.count(node.text) == 1:
        prefix, _, suffix = value.partition(node.text)
        if prefix and not prefix[-1].isalnum():
            run.addprevious(_plain_run(props, prefix))
            value = value[len(prefix):]
        if suffix and not suffix[0].isalnum():
            run.addnext(_plain_run(props, suffix))
            value = value[:-len(suffix)]
    node.text = value


def _replace_runs(p, br, runs, text):
    """Match unchanged text inside the line, including links between two separate edits."""
    nodes = [node for run in runs if (node := run.find(A + "t")) is not None]
    nodes = [node for node in nodes if node.text] or nodes[:1]
    if not nodes:
        if text:
            r = ET.Element(A + "r")
            if br is not None:
                br.addnext(r)
            else:
                p.insert(1 if p.find(A + "pPr") is not None else 0, r)
            ET.SubElement(r, A + "t").text = text
        return
    if len(nodes) == 1:
        _write_run(nodes[0], text)
        return
    for node, value in zip(nodes, native_runs.rewrite([n.text for n in nodes], text), strict=True):
        _write_run(node, value)


def _plain_run(props, text):
    """Inherit only basic typography, never hyperlinks, custom actions or arbitrary extensions."""
    r = ET.Element(A + "r")
    if props is not None:
        rp = ET.SubElement(r, A + "rPr")
        for attr in ("b", "i", "u", "sz", "lang"):
            if attr in props.attrib:
                rp.set(attr, props.get(attr))
        for child in props:
            if child.tag in {A + "latin", A + "solidFill"} and len(_bytes(child)) < 2048:
                rp.append(deepcopy(child))
    ET.SubElement(r, A + "t").text = text
    return r


def _replace_text(body, text):
    if not isinstance(text, str) or len(text) > 20000 or text.count("\n") > 250 or "\r" in text:
        raise ValueError("invalid text")
    paragraphs = body.findall(A + "p")
    original = list(_lines(paragraphs))
    old = ["".join(r.findtext(A + "t", "") for r in runs) for _, _, runs in original]
    if text == "\n".join(old):
        return
    lines = text.split("\n")
    # Match whole lines before editing their text. Inserting a paragraph above
    # a link must not give the new paragraph the link and strip the old one.
    assigned = {}
    if len(old) > 251:
        assigned.update((i, i) for i in range(min(len(old), len(lines))))
    else:
        for _, a, b, c, d in SequenceMatcher(None, old, lines, autojunk=False).get_opcodes():
            assigned.update(zip(range(c, d), range(a, b), strict=False))
    retained = set(assigned.values())
    used = set()
    for i, (p, br, runs) in enumerate(original):
        if br is not None and (i not in retained or p not in used):
            p.remove(br)
        if i not in retained:
            for run in runs:
                p.remove(run)
        else:
            used.add(p)
    for p in paragraphs:
        if p not in used:
            body.remove(p)

    previous = None
    for i, line in enumerate(lines):
        if i in assigned:
            j = assigned[i]
            p, br, runs = original[j]
            if old[j] != line:
                _replace_runs(p, br if br is not None and br.getparent() is p else None, runs, line)
            previous = p
            continue
        # A new line between two soft lines belongs inside the same paragraph.
        after = next((original[assigned[k]] for k in range(i + 1, len(lines)) if k in assigned), None)
        run = _plain_run(previous.find(f"{A}r/{A}rPr") if previous is not None else None, line)
        if after and after[0] is previous:
            after[1].addprevious(ET.Element(A + "br"))
            after[1].addprevious(run)
            continue
        p = ET.Element(A + "p")
        if after:
            after[0].addprevious(p)
        else:
            body.append(p)
        props = previous.find(A + "pPr") if previous is not None else None
        if props is not None and props.get("algn") in ALIGNMENT.values():
            ET.SubElement(p, A + "pPr", algn=props.get("algn"))
        p.append(run)
        previous = p


def _validate_style(edit):
    attrs = {}
    for key, attr in (("bold", "b"), ("italic", "i")):
        if key in edit:
            if type(edit[key]) is not bool:
                raise ValueError("invalid style")
            attrs[attr] = "1" if edit[key] else "0"
    if "underline" in edit:
        if type(edit["underline"]) is not bool:
            raise ValueError("invalid underline")
        attrs["u"] = "sng" if edit["underline"] else "none"
    if "size" in edit:
        size = edit["size"]
        if type(size) not in (int, float) or not 1 <= size <= 400:
            raise ValueError("invalid font size")
        attrs["sz"] = str(round(size * 100))
    if "color" in edit and not (isinstance(edit["color"], str) and re.fullmatch(r"#[a-fA-F0-9]{6}", edit["color"])):
        raise ValueError("invalid colour")
    return attrs


def _style_run(run, attrs, color):
    props = run.find(A + "rPr")
    if props is None:
        props = ET.Element(A + "rPr")
        run.insert(0, props)
    props.attrib.update(attrs)
    if color:
        for child in list(props):
            if child.tag in FILL:
                props.remove(child)
        fill = ET.Element(A + "solidFill")
        ET.SubElement(fill, A + "srgbClr", val=color[1:].upper())
        props.insert(1 if props.find(A + "ln") is not None else 0, fill)


def _inline(body, edits):
    """Split only at selection boundaries. Cloned runs keep their own fonts, language and hyperlink IDs."""
    if not isinstance(edits, list) or not 1 <= len(edits) <= MAX_RANGES:
        raise ValueError("invalid selections")
    text = "\n".join(_paragraph_text(p) for p in body.findall(A + "p"))
    if len(text) > 20000:
        raise ValueError("text too long")
    units = text.encode("utf-16-le")
    ranges = []
    for part in edits:
        if not isinstance(part, dict) or set(part) - (STYLE | {"start", "end"}) or not STYLE.intersection(part):
            raise ValueError("invalid format")
        start, end = part.get("start"), part.get("end")
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(units) // 2:
            raise ValueError("invalid selection")
        # Reject half a surrogate pair, including when a subsequent selection overrides this one.
        if not units[start * 2 : end * 2].decode("utf-16-le").strip("\n"):
            raise ValueError("no text selected")
        ranges.append((start, end, _validate_style(part), part.get("color")))

    # Resolve overlaps once in request order, independently for each property.
    cuts = sorted({0, len(units) // 2, *(n for a, b, _, _ in ranges for n in (a, b))})
    styles = []
    for left, right in pairwise(cuts):
        attrs, color = {}, None
        for a, b, values, rgb in ranges:
            if a <= left and b >= right:
                attrs.update(values)
                color = rgb or color
        styles.append((attrs, color))

    # Materialize before editing: a newly inserted sibling must never be treated as a second original.
    for run, start, end in list(_spans(body)):
        first = bisect_right(cuts, start) - 1
        stop = bisect_left(cuts, end)
        node = run
        if stop > first + 1:
            # Clone only formatting and references, never the large original text or a new format.
            template = deepcopy(run)
            template.find(A + "t").text = ""
            if len(_bytes(template)) > 8192:
                raise ValueError("run too complex to split")
        for i in range(first, stop):
            if i > first:
                sibling = deepcopy(template)
                node.addnext(sibling)
                node = sibling
            if stop > first + 1:
                left, right = max(start, cuts[i]), min(end, cuts[i + 1])
                node.find(A + "t").text = units[2 * left : 2 * right].decode("utf-16-le")
            attrs, color = styles[i]
            if attrs or color:
                _style_run(node, attrs, color)


def _new(tree, edit):
    if (
        not (GEOMETRY | {"text", "page"}) <= edit.keys()
        or not isinstance(edit["text"], str)
        or not edit["text"].strip()
    ):
        raise ValueError("incomplete text box")
    ident = 1 + max((int(n.get("id")) for n in tree.iter(P + "cNvPr")), default=1)
    if ident > 4294967295:
        raise ValueError("invalid object id")
    shape = ET.Element(P + "sp")
    ext = tree.find(P + "extLst")
    tree.insert(tree.index(ext) if ext is not None else len(tree), shape)
    nv = ET.SubElement(shape, P + "nvSpPr")
    ET.SubElement(nv, P + "cNvPr", id=str(ident), name=f"Bird {ident}")
    ET.SubElement(nv, P + "cNvSpPr", txBox="1")
    ET.SubElement(nv, P + "nvPr")
    props = ET.SubElement(shape, P + "spPr")
    tf = ET.SubElement(props, A + "xfrm")
    ET.SubElement(tf, A + "off")
    ET.SubElement(tf, A + "ext")
    ET.SubElement(ET.SubElement(props, A + "prstGeom", prst="rect"), A + "avLst")
    ET.SubElement(props, A + "noFill")
    body = ET.SubElement(shape, P + "txBody")
    ET.SubElement(body, A + "bodyPr")
    ET.SubElement(body, A + "lstStyle")
    return shape


def _axis(nodes, attr):
    sizes = [int(item.get(attr)) for item in nodes]
    if not sizes or min(sizes) <= 0:
        raise ValueError("invalid table grid")
    total = sum(sizes)
    return [offset / total for offset in accumulate(sizes, initial=0)]


def _resize_table(table, tf, edit):
    # A table has both an outer frame and native column widths / row heights. Scale
    # from cumulative boundaries to preserve the total despite rounding to whole EMUs.
    ext = tf.find(A + "ext")
    for key, attr, nodes in (
        ("w", "cx", table.findall(f"{A}tblGrid/{A}gridCol")),
        ("h", "cy", table.findall(A + "tr")),
    ):
        if key not in edit:
            continue
        length = int(ext.get(attr))
        ends = [round(n * length) for n in _axis(nodes, key)]
        for i, node in enumerate(nodes):
            span = ends[i + 1] - ends[i]
            if span < 1:
                raise ValueError("empty table dimension")
            node.set(key, str(span))


def _cells(table, block, palette):
    cols = table.findall(f"{A}tblGrid/{A}gridCol")
    rows = table.findall(A + "tr")
    if not cols or not rows or len(cols) * len(rows) > 1000:
        return  # the frame stays movable even when listing all cells would overwhelm the editor
    xs, ys = _axis(cols, "w"), _axis(rows, "h")
    for row, tr in enumerate(rows):
        cells = tr.findall(A + "tc")
        if len(cells) != len(cols):
            continue
        for col, cell in enumerate(cells):
            if any(cell.get(k) in ("1", "true", "on") for k in ("vMerge", "hMerge")):
                continue  # only the top-left origin of a merged region is editable
            body = cell.find(A + "txBody")
            if body is None or body.find(".//" + A + "fld") is not None:
                continue
            right = col + int(cell.get("gridSpan", 1))
            bottom = row + int(cell.get("rowSpan", 1))
            if not (col < right <= len(cols) and row < bottom <= len(rows)):
                continue
            text = "\n".join(_paragraph_text(p) for p in body.findall(A + "p"))
            yield (
                cell,
                None,
                dict(
                    id=f"{block['id']}:r{row}c{col}",
                    table=block["id"],
                    page=block["page"],
                    kind="text",
                    row=row,
                    col=col,
                    text=text,
                    x=block["x"] + xs[col] * block["w"],
                    y=block["y"] + ys[row] * block["h"],
                    w=(xs[right] - xs[col]) * block["w"],
                    h=(ys[bottom] - ys[row]) * block["h"],
                    **_read_style(body, palette),
                ),
            )


def _fit_bird_title(shape, text, block, dims):
    """Shrink a changed, single-run Bird heading in place. Never move or crop neighbouring artwork."""
    from birds.canvas import birddeck

    size = block.get("size", 0)
    if (not text.strip() or len(text) > 200 or "\n" in text or not 22 < size <= 180 or int(size) != size
            or not block.get("bold") or block.get("italic")):
        return
    body = shape.find(P + "txBody")
    if body is None or len(body.findall(A + "p")) != 1 or len(body.findall(f"{A}p/{A}r")) != 1:
        return
    padding = body.find(A + "bodyPr")
    props = body.find(f"{A}p/{A}r/{A}rPr")
    spacing = body.find(f"{A}p/{A}pPr/{A}lnSpc/{A}spcPts")
    if (padding is None or padding.find(A + "noAutofit") is None
            or any(padding.get(side + "Ins") != "0" for side in "lrtb")
            or props is None or props.get("sz") != str(round(size * 100))
            or spacing is None or spacing.get("val") != str(round(size * birddeck.LINE * 100))):
        return
    face = props.find(A + "latin")
    if face is None or face.get("typeface") not in {"Arial", "Times New Roman"}:
        return
    width = block["w"] * dims[0] / 12700 - 5
    height = block["h"] * dims[1] / 12700

    def fits(pt):
        font = birddeck._font(pt, True, serif=face.get("typeface") == "Times New Roman")
        if font is None:
            return False
        line, rows = "", 1
        for word in text.split(" "):
            trial = line + " " + word if line else word
            if font.getlength(trial) <= width * 4:
                line = trial
            elif not line or font.getlength(word) > width * 4:
                return False
            else:
                line, rows = word, rows + 1
        return rows * pt * birddeck.LINE <= height + .1

    # BirdDeck sets exact line spacing, so adjusting the font alone does not
    # reclaim the vertical space needed when a longer word changes the wrap.
    low, high = 22, int(size)
    if fits(high) or not fits(low):
        return
    while low + 1 < high:
        mid = (low + high) // 2
        if fits(mid):
            low = mid
        else:
            high = mid
    props.set("sz", str(low * 100))
    spacing.set("val", str(round(low * birddeck.LINE * 100)))


def _patch(shape, edit, tf, dims, coords, kind):
    if set(edit) - (GEOMETRY | STYLE | {"id", "page", "text", "inline", "align", "fill"}):
        raise ValueError("unsupported operation")
    if "fill" in edit:
        if kind != "shape" or not coords.get("preset"):
            raise ValueError("not a simple shape")
        _set_fill(shape, edit["fill"])
    if GEOMETRY & edit.keys():
        if shape.tag == A + "tc":
            raise ValueError("move the table, not a single cell")
        _position(shape, tf, dims, coords | edit)
        if coords.get("label") == "table":
            _resize_table(shape.find(TABLE), tf, edit)
    if (STYLE | {"text", "inline", "align"}) & edit.keys():
        if kind != "text":
            raise ValueError("not a text object")
        body = shape.find((A if shape.tag == A + "tc" else P) + "txBody")
        if "text" in edit:
            _replace_text(body, edit["text"])
        if "align" in edit:
            _set_alignment(body, edit["align"])
        if STYLE & edit.keys():
            attrs = _validate_style(edit)
            for run in body.findall(f"{A}p/{A}r"):
                _style_run(run, attrs, edit.get("color"))
        if "inline" in edit:
            _inline(body, edit["inline"])


def _objects(tree, layouts, dims, page, palette):
    seen = set()
    for shape in tree:
        if shape.tag not in KINDS:
            continue
        nv = shape.find(".//" + P + "cNvPr")
        if nv is None or nv.get("hidden") in ("1", "true", "on"):
            continue
        obj_id = f"s{page}:{int(nv.get('id'))}"
        if obj_id in seen:
            raise ValueError("duplicate shape id")
        seen.add(obj_id)
        tf = _transform(shape)
        if tf is None and shape.tag == P + "sp":
            ph = shape.find(".//" + P + "ph")
            if ph is not None:
                tf = layouts.get(ph.get("idx", "0"))
        coords = _geometry(tf, dims)
        if coords is None:
            continue
        body = shape.find(P + "txBody")
        kind = "image" if shape.tag == P + "pic" else "shape"
        text = ""
        if body is not None and body.find(".//" + A + "fld") is None:
            text = "\n".join(_paragraph_text(p) for p in body.findall(A + "p"))
            if text or shape.find(f"{P}nvSpPr/{P}cNvSpPr[@txBox='1']") is not None:
                kind = "text"
        block = dict(id=obj_id, page=page, kind=kind, text=text, **coords)
        if kind == "text":
            block.update(_read_style(body, palette))
        elif kind == "shape":
            block.update(_shape_style(shape, palette))
        yield shape, tf, block
        if block.get("label") == "table":
            yield from _cells(shape.find(TABLE), block, palette)


def _relationships(name):
    folder, leaf = posixpath.split(name)
    return f"{folder}/_rels/{leaf}.rels"


def _target(z, name, rel):
    if rel.get("TargetMode", "Internal") != "Internal":
        raise ValueError("expected an internal part")
    target = _path(posixpath.dirname(name), rel.get("Target", ""))
    if target not in z.NameToInfo:
        raise ValueError("missing linked part")
    return target


def _linked(z, name, kind):
    links = [rel for rel in _xml(z, _relationships(name)) if rel.get("Type") == R[1:-1] + "/" + kind]
    if len(links) != 1:
        raise ValueError("missing or ambiguous slide link")
    target = _target(z, name, links[0])
    if not re.fullmatch(rf"ppt/{kind}s/[^/]+\.xml", target):
        raise ValueError("unexpected slide part location")
    return target


def _link(rels, owner, kind, target):
    used = {rel.get("Id") for rel in rels}
    rid = next(f"rId{i}" for i in range(1, len(used) + 2) if f"rId{i}" not in used)
    ET.SubElement(
        rels,
        REL + "Relationship",
        Id=rid,
        Type=R[1:-1] + "/" + kind,
        Target=posixpath.relpath(target, posixpath.dirname(owner)),
    )
    return rid


def _allocate(z, types, kind):
    # Never renumber existing parts. Notes, actions and hyperlinks may reference them by name.
    used = {name.casefold() for name in z.NameToInfo}
    used.update(node.get("PartName", "").lstrip("/").casefold() for node in types)
    for i in range(1, len(used) + 2):
        name = f"ppt/{kind}s/{kind}{i}.xml"
        if name.casefold() not in used and _relationships(name).casefold() not in used:
            ET.SubElement(
                types,
                CT + "Override",
                PartName="/" + name,
                ContentType=f"application/vnd.openxmlformats-officedocument.presentationml.{kind}+xml",
            )
            return name
    raise ValueError("no available part name")


def _blank(kind):
    root = ET.Element(P + kind, nsmap={"a": A[1:-1], "p": P[1:-1], "r": R[1:-1]})
    if kind == "sldLayout":
        root.attrib.update({"type": "blank", "preserve": "1"})
    tree = ET.SubElement(ET.SubElement(root, P + "cSld"), P + "spTree")
    group = ET.SubElement(tree, P + "nvGrpSpPr")
    ET.SubElement(group, P + "cNvPr", id="1", name="")
    ET.SubElement(group, P + "cNvGrpSpPr")
    ET.SubElement(group, P + "nvPr")
    ET.SubElement(tree, P + "grpSpPr")
    ET.SubElement(ET.SubElement(root, P + "clrMapOvr"), A + "masterClrMapping")
    return _bytes(root)


def _blank_layout(z, source, types, changes):
    """Use a blank layout on the same master. Some exported decks ship only a title/content layout."""
    origin = _linked(z, source, "slideLayout")
    if _xml(z, origin).get("type") == "blank":
        return origin
    master = _linked(z, origin, "slideMaster")
    rels = _xml(z, _relationships(master))
    checked = set()
    for rel in rels:
        if rel.get("Type") != R[1:-1] + "/slideLayout":
            continue
        layout = _target(z, master, rel)
        if not re.fullmatch(r"ppt/slideLayouts/[^/]+\.xml", layout):
            raise ValueError("unexpected layout location")
        if layout not in checked and _xml(z, layout).get("type") == "blank":
            return layout
        checked.add(layout)
    layout = _allocate(z, types, "slideLayout")
    changes[layout] = _blank("sldLayout")
    back = ET.Element(REL + "Relationships", nsmap={None: REL[1:-1]})
    _link(back, layout, "slideMaster", master)
    changes[_relationships(layout)] = _bytes(back)
    definition = _xml(z, master)
    layouts = definition.find(P + "sldLayoutIdLst")
    if layouts is None:
        raise ValueError("invalid slide master")
    # Master/layout IDs share the upper half of the 32-bit identifier space.
    used = {n.get("id") for n in _xml(z, PRESENTATION).iter(P + "sldMasterId")}
    for part in z.NameToInfo:
        if re.fullmatch(r"ppt/slideMasters/[^/]+\.xml", part):
            used.update(n.get("id") for n in _xml(z, part).iter(P + "sldLayoutId"))
    lid = next(str(i) for i in range(2**31, 2**31 + len(used) + 1) if str(i) not in used)
    ET.SubElement(layouts, P + "sldLayoutId", id=lid).set(R + "id", _link(rels, master, "slideLayout", layout))
    changes[master] = _bytes(definition)
    changes[_relationships(master)] = _bytes(rels)
    return layout


def _chart_parts(z, source, rel, types, remaining):
    """Validate a classic chart whose only dependency is its own embedded XLSX."""
    from .native_office import _check_package

    def local(owner, link):
        part = _target(z, owner, link)
        if link.get("Target") not in {"/" + part, posixpath.relpath(part, posixpath.dirname(owner))}:
            raise ValueError("unsupported chart link")
        return part

    chart = local(source, rel)
    if not re.fullmatch(r"ppt/charts/[^/]+\.xml", chart):
        raise ValueError("unexpected chart location")
    # Bound repeated references before parsing or expanding a shared part again.
    remaining[0] -= 3
    remaining[1] -= z.getinfo(chart).file_size + z.getinfo(_relationships(chart)).file_size
    if min(remaining) < 0:
        raise ValueError("chart copies exceed the package budget")
    c = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
    root = _xml(z, chart)
    data = root.findall(c + "externalData")
    links = _xml(z, _relationships(chart))
    if (root.tag != c + "chartSpace" or root.find(c + "chart/" + c + "plotArea") is None or len(data) != 1
            or links.tag != REL + "Relationships" or len(links) != 1 or links[0].tag != REL + "Relationship"
            or links[0].get("Type") != R[1:-1] + "/package" or not links[0].get("Id")
            or data[0].get(R + "id") != links[0].get("Id")
            or any(node is not data[0] or key != R + "id" for node in root.iter() for key in node.attrib
                   if key.startswith(R))):
        raise ValueError("unsupported chart dependencies")
    book = local(chart, links[0])
    if (not re.fullmatch(r"ppt/embeddings/[^/]+\.xlsx", book, re.I)
            or _relationships(book) in z.NameToInfo):
        raise ValueError("unexpected chart workbook")

    remaining[1] -= z.getinfo(book).file_size
    if remaining[1] < 0:
        raise ValueError("chart copies exceed the package budget")
    workbook = z.read(book)
    _check_package(workbook, "xlsx", remaining)
    prefix = "application/vnd.openxmlformats-officedocument."
    for original, extension, mime in ((chart, "xml", prefix + "drawingml.chart+xml"),
                                      (book, "xlsx", prefix + "spreadsheetml.sheet")):
        overrides = [t.get("ContentType") for t in types if t.tag == CT + "Override"
                     and t.get("PartName") == "/" + original]
        defaults = [t.get("ContentType") for t in types if t.tag == CT + "Default"
                    and t.get("Extension", "").lower() == extension]
        if (overrides or defaults) != [mime]:
            raise ValueError("unsupported chart content type")
    return chart, root, links, book, workbook


def _duplicate_chart(z, source, rel, types, changes, remaining):
    chart, _, links, _, workbook = _chart_parts(z, source, rel, types, remaining)
    used = {name.casefold() for name in (*z.NameToInfo, *changes)}
    used.update(node.get("PartName", "").lstrip("/").casefold() for node in types)

    def reserve(stem, extension, mime):
        for i in range(1, len(used) + 2):
            name = f"ppt/{stem}{i}.{extension}"
            if name.casefold() not in used and _relationships(name).casefold() not in used:
                ET.SubElement(types, CT + "Override", PartName="/" + name, ContentType=mime)
                return name
        raise ValueError("no available chart part name")

    prefix = "application/vnd.openxmlformats-officedocument."
    new_chart = reserve("charts/chart", "xml", prefix + "drawingml.chart+xml")
    new_book = reserve("embeddings/Microsoft_Excel_Sheet", "xlsx", prefix + "spreadsheetml.sheet")
    links[0].set("Target", posixpath.relpath(new_book, posixpath.dirname(new_chart)))
    changes[new_book] = workbook
    changes[new_chart] = z.read(chart)
    changes[_relationships(new_chart)] = _bytes(links)
    rel.set("Target", posixpath.relpath(new_chart, posixpath.dirname(source)))


def _duplicate(z, source, target, types, changes):
    """Share immutable media, layout and link targets. Clone notes, charts and chart data."""
    from .native_office import _MAX_PARTS, ZIP_MAX_BYTES

    slide = _xml(z, source, changes)
    rels = _xml(z, _relationships(source))
    _linked(z, source, "slideLayout")
    notes = False
    remaining = [_MAX_PARTS, ZIP_MAX_BYTES]
    charts = [node.get(R + "id") for node in slide.iter("{http://schemas.openxmlformats.org/drawingml/2006/chart}chart")]
    if charts and len({rel.get("Id") for rel in rels}) != len(rels):
        raise ValueError("ambiguous chart relationships")
    for rel in rels:
        kind = rel.get("Type", "").removeprefix(R[1:-1] + "/")
        if kind == "hyperlink" and rel.get("TargetMode") == "External":
            continue
        if kind in {"slideLayout", "image", "slide"}:
            _target(z, source, rel)
            continue
        if rel.get("Type") == R[1:-1] + "/chart":
            if not rel.get("Id") or rel.get("Id") not in charts:
                raise ValueError("orphaned chart relationship")
            charts.remove(rel.get("Id"))
            _duplicate_chart(z, source, rel, types, changes, remaining)
            continue
        if kind != "notesSlide" or notes:
            raise ValueError("cannot duplicate complex slide")
        notes = True
        old = _target(z, source, rel)
        if not re.fullmatch(r"ppt/notesSlides/[^/]+\.xml", old):
            raise ValueError("invalid notes location")
        new = _allocate(z, types, "notesSlide")
        back = _xml(z, _relationships(old))
        if _linked(z, old, "slide") != source:
            raise ValueError("incorrect notes link")
        for link in back:
            tag = link.get("Type", "").removeprefix(R[1:-1] + "/")
            if tag == "slide":
                link.set("Target", posixpath.relpath(target, posixpath.dirname(new)))
            elif tag in {"notesMaster", "image"}:
                _target(z, old, link)
            elif tag != "hyperlink":
                raise ValueError("cannot duplicate complex notes")
        changes[new] = z.read(old)
        changes[_relationships(new)] = _bytes(back)
        rel.set("Target", posixpath.relpath(new, posixpath.dirname(target)))
    if charts:
        raise ValueError("missing chart relationship")
    # PowerPoint's optional creation identifiers distinguish two otherwise identical slides.
    for creation in slide.iter(P14 + "creationId"):
        creation.set("val", str(uuid5(NAMESPACE_URL, target).int % 2**32))
    for i, creation in enumerate(slide.iter("{http://schemas.microsoft.com/office/drawing/2014/main}creationId")):
        creation.set("id", "{" + str(uuid5(NAMESPACE_URL, f"{target}#{i}")).upper() + "}")
    changes[target] = _bytes(slide)
    changes[_relationships(target)] = _bytes(rels)


def _structure(z, names, changes, edit):
    action, page = edit.get("action"), edit.get("page")
    required = {"id", "action", "page"} | ({"to"} if action == "move" else set())
    if set(edit) != required or action not in ("move", "insert", "duplicate"):
        raise ValueError("invalid deck operation")
    pres = _xml(z, PRESENTATION)
    listing = pres.find(P + "sldIdLst")
    slides = listing.findall(P + "sldId")
    ids = {int(slide.get("id")) for slide in slides}
    if len(ids) != len(names) or not all(256 <= n < 2**31 for n in ids):
        raise ValueError("invalid slide id")
    if action == "move":
        to = edit["to"]
        if type(to) is not int or not 1 <= to <= len(names):
            raise ValueError("invalid target page")
        if page == to:
            return
        node = slides[page - 1]
        anchor = slides[to - 1]
        listing.remove(node)
        listing.insert(listing.index(anchor) + int(page < to), node)
    else:
        if len(names) >= MAX_SLIDES:
            raise ValueError("too many slides")
        source = names[page - 1]
        types = _xml(z, TYPES)
        rels = _xml(z, RELS)
        target = _allocate(z, types, "slide")
        if action == "insert":
            layout = _blank_layout(z, source, types, changes)
            links = ET.Element(REL + "Relationships", nsmap={None: REL[1:-1]})
            _link(links, target, "slideLayout", layout)
            changes[target] = _blank("sld")
            changes[_relationships(target)] = _bytes(links)
        else:
            _duplicate(z, source, target, types, changes)
        new_id = next(n for n in range(256, 257 + len(ids)) if n not in ids)
        node = ET.Element(P + "sldId", id=str(new_id))
        node.set(R + "id", _link(rels, PRESENTATION, "slide", target))
        anchor = slides[page - 1]
        listing.insert(listing.index(anchor) + 1, node)
        changes[TYPES], changes[RELS] = _bytes(types), _bytes(rels)
    # If the presentation uses PowerPoint sections, keep its parallel slide list in sync.
    for sections in pres.iter(P14 + "sectionLst"):
        members = {n.get("id"): n for n in sections.iter(P14 + "sldId")}
        destination = members.get(anchor.get("id"))
        if destination is None:
            raise ValueError("incomplete sections")
        entry = ET.Element(P14 + "sldId", id=node.get("id"))
        if action == "move":
            entry = members[node.get("id")]
            entry.getparent().remove(entry)
        parent = destination.getparent()
        parent.insert(parent.index(destination) + int(action != "move" or page < edit["to"]), entry)
    changes[PRESENTATION] = _bytes(pres)


def _save(z, changes):
    # The old executable source would regenerate the unedited deck. Drop it
    # and its references, preserving unrelated custom XML and relationships.
    if SOURCE in z.NameToInfo:
        for name, base, attr in [(RELS, "ppt", "Target"), (TYPES, "", "PartName")]:
            root = _xml(z, name, changes)
            for rel in list(root):
                if _path(base, rel.get(attr, "")) == SOURCE:
                    root.remove(rel)
            changes[name] = _bytes(root)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in z.infolist():
            if item.filename != SOURCE and changes.get(item.filename, b"") is not None:
                dst.writestr(copy(item), changes[item.filename] if item.filename in changes else z.read(item))
        for name in sorted(changes.keys() - z.NameToInfo.keys()):
            dst.writestr(zipfile.ZipInfo(name), changes[name], compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()


def bird_theme(z, names):
    """A colour match alone does not authorise changing an imported template."""
    core = "docProps/core.xml"
    if core not in z.NameToInfo or _xml(z, core).findtext("{http://purl.org/dc/elements/1.1/}creator") != "Bird":
        return ""
    from collections import Counter

    from birds.canvas import deck_theme

    counts = Counter()
    for name in names:
        counts.update(deck_theme.colours(_xml(z, name)))
    return deck_theme.identify(counts)


def _recolour(z, names, edits, operation):
    from birds.canvas import deck_theme

    if len(edits) != 1 or set(operation) != {"id", "theme"} or not isinstance(operation["theme"], str):
        raise ValueError("the theme must be the only edit")
    old, new = bird_theme(z, names), operation["theme"]
    changes = {}
    charts = [key for key in z.NameToInfo if re.fullmatch(r"ppt/charts/chart[0-9]+\.xml", key)]
    for name in [*names, *charts]:
        root = _xml(z, name)
        if deck_theme.repaint(root, old, new):
            changes[name] = _bytes(root)
    if not changes:
        raise ValueError("no colour changed")
    updated = _save(z, changes)
    with zipfile.ZipFile(io.BytesIO(updated)) as check:
        if bird_theme(check, names) != new:
            raise ValueError("unverified theme")
    return updated


def _process(z, data, edits, backgrounds):
    dims, names = _slides(z)
    pending = {}
    additions = {}
    seen = set()
    if not isinstance(edits, list) or len(edits) > 200:
        raise ValueError("invalid edit list")
    for e in edits:
        key = e.get("id") if isinstance(e, dict) else None
        if not isinstance(key, str) or key in seen or len(e) < 2:
            raise ValueError("invalid edit")
        seen.add(key)
        if "page" in e and (type(e["page"]) is not int or not 1 <= e["page"] <= len(names)):
            raise ValueError("invalid page")
        if re.fullmatch(r"new:[\w-]{1,80}", key):
            additions.setdefault(e["page"], []).append(e)
        else:
            pending[key] = e
    chart_edits = {e["id"]: e["chartValues"] for e in edits if "chartValues" in e}
    operation = pending.pop("deck", None)
    if chart_edits and operation:
        raise ChartReadOnly
    if operation and "cover" in operation:
        from . import native_cover

        if len(edits) != 1 or set(operation) != {"id", "cover"} or not isinstance(operation["cover"], str):
            raise ValueError("the cover must be the only edit")
        options = native_cover.options(z, data, dims, names, bird_theme(z, names))
        if operation["cover"] not in options:
            raise ValueError("unsupported cover")
        updated = _save(z, {names[0]: options[operation["cover"]]})
        return process(updated, [], backgrounds=backgrounds)
    if operation and "theme" in operation:
        return process(_recolour(z, names, edits, operation), [], backgrounds=backgrounds)
    changes = {}
    blocks = []
    pictures = None
    if image_count := sum("imageData" in e for e in edits):
        from .native_picture import PictureEdits

        if image_count > 4 or operation:
            raise ValueError("invalid picture batch")
        pictures = PictureEdits(z, changes)
    layouts = {}
    thumbs = _Thumbnails(z, changes, chart_edits)
    managed = None
    for page, name in enumerate(names, 1):
        # Structural saves re-read the final order. Only inspect the affected original pages twice.
        if operation and page not in additions and not any(key.startswith(f"s{page}:") for key in pending):
            continue
        slide = _xml(z, name)
        tree = slide.find(f"{P}cSld/{P}spTree")
        if tree is None:
            raise ValueError("missing shape tree")
        layout, paint = _layouts(z, name, layouts)
        theme, mapping, background = _colours(slide, paint)
        palette = theme | {key: theme[value] for key, value in mapping.items() if value in theme}
        if not operation and backgrounds is not None and background is not None:
            if fill := _solid(background.find(P + "bgPr"), palette):
                backgrounds[str(page)] = fill
        objects = list(_objects(tree, layout, dims, page, palette))
        dirty = False
        for shape, tf, block in objects:
            if (e := pending.pop(block["id"], None)) is not None:
                if e.get("page", page) != page:
                    raise ValueError("stale page")
                if "chartValues" in e:
                    if block.get("label") != "chart":
                        raise ChartReadOnly
                    e = {k: v for k, v in e.items() if k != "chartValues"}
                    if not e.keys() - {"id", "page"}:
                        continue  # Keep the original slide bytes for a chart-only update.
                if "imageData" in e:
                    if block["kind"] != "image":
                        raise ValueError("not a picture")
                    _patch(shape, {k: v for k, v in e.items() if k != "imageData"}, tf, dims, block, "image")
                    pictures.replace(name, slide, shape, e["imageData"])
                    dirty = True
                    continue
                _patch(shape, e, tf, dims, block, block["kind"])
                if ("text" in e and e["text"] != block.get("text") and e.keys() <= {"id", "page", "text"}
                        and shape.find(f"{P}nvSpPr/{P}nvPr/{P}ph[@type='title']") is not None):
                    if managed is None:
                        managed = bool(bird_theme(z, names))
                    if managed:
                        _fit_bird_title(shape, e["text"], block, dims)
                dirty = True
        for e in additions.get(page, []):
            shape = _new(tree, e)
            _patch(shape, e, _transform(shape), dims, {}, "text")
            dirty = True
        if dirty:
            changes[name] = _bytes(slide)
        if operation:
            continue  # after reordering, inspect again for final IDs, page numbers and thumbnail budget
        if dirty:
            objects = list(_objects(tree, layout, dims, page, palette))
        thumbs.attach(name, objects, palette)
        blocks.extend(b for _, _, b in objects)
        if len(blocks) > 4000:
            raise ValueError("too many objects")
    if chart_edits:
        raise ChartReadOnly
    if pending:
        raise ValueError("unknown object")
    if pictures:
        pictures.finish()
        return process(_save(z, changes), [], backgrounds=backgrounds)
    if operation:
        _structure(z, names, changes, operation)
        return process(_save(z, changes) if changes else data, [], backgrounds=backgrounds)
    return (_save(z, changes) if changes else data), blocks


def process(data: bytes, edits: list[dict], *, backgrounds=None) -> tuple[bytes, list[dict]]:
    """Read or edit the inspected file, returning native bytes and updated blocks."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            updated, blocks = _process(z, data, edits, backgrounds)
            if any("chartValues" in e or "text" in e for e in edits):
                from birds.canvas.mirror_notes import sync_notes

                updated = sync_notes(data, updated)
            return updated, blocks
    except (TypeError, KeyError, OverflowError, ET.XMLSyntaxError, zipfile.BadZipFile) as exc:
        raise ValueError("invalid presentation or edit") from exc
