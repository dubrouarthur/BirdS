"""Inspect and patch individual editable objects inside the original PowerPoint package.

The API validates the archive limits and the digest of the inspected file. No
presentation generator, renderer or embedded script runs on this path. Only
affected slide parts are reserialized, leaving charts, media and notes intact.
"""

from __future__ import annotations

import base64
import io
import posixpath
import re
import zipfile
from copy import copy, deepcopy
from itertools import accumulate

from lxml import etree as ET
from PIL import Image

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
RELS = "ppt/_rels/presentation.xml.rels"
SOURCE = "customXml/birdDeck.xml"
GEOMETRY = {"x", "y", "w", "h"}
STYLE = {"size", "bold", "italic", "color"}
FILL = {A + s for s in ("solidFill", "noFill", "gradFill", "blipFill", "pattFill", "grpFill")}
KINDS = {P + s for s in ("sp", "pic", "graphicFrame", "grpSp", "cxnSp")}
GRAPHIC = f"{A}graphic/{A}graphicData"
TABLE = f"{GRAPHIC}/{A}tbl"
THUMB_BUDGET = 150_000


def _xml(z, name):
    node = ET.fromstring(z.read(name), ET.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))
    if node.getroottree().docinfo.doctype:
        raise ValueError("DTD in slide package")
    return node


def _bytes(node):
    return ET.tostring(node, encoding="UTF-8", xml_declaration=True, standalone=True)


def _path(base, target):
    return posixpath.normpath(posixpath.join(base, target)).lstrip("/")


def _slides(z):
    pres = _xml(z, "ppt/presentation.xml")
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
    if not 1 <= len(ordered) <= 200 or len(set(ordered)) != len(ordered):
        raise ValueError("invalid slide list")
    if not all(re.fullmatch(r"ppt/slides/[^/]+\.xml", n) for n in ordered):
        raise ValueError("invalid slide part")
    return dims, ordered


def _transform(shape):
    if shape.tag == P + "graphicFrame":
        return shape.find(P + "xfrm")
    pr = P + ("grpSpPr" if shape.tag == P + "grpSp" else "spPr")
    return shape.find(pr + "/" + A + "xfrm")


class _Thumbnails:
    """Optional object previews. Limit total output, decoded pixels and compressed input independently."""

    def __init__(self, z):
        self.z = z
        self.remaining = THUMB_BUDGET
        self.pixels = 24_000_000
        self.input_bytes = 6_000_000
        self.cache = {}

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

    def attach(self, name, objects):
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


def _shape_style(shape):
    if shape.tag == P + "grpSp":
        return {"label": "group"}
    if shape.tag == P + "graphicFrame":
        if shape.find(TABLE) is not None:
            return {"label": "table"}
        if shape.find(f"{GRAPHIC}/{{*}}chart") is not None:
            return {"label": "chart"}
    style = {}
    geom = shape.find(f"{P}spPr/{A}prstGeom")
    if geom is not None and geom.get("prst") in ("rect", "roundRect", "ellipse"):
        style["preset"] = geom.get("prst")
        color = shape.find(f"{P}spPr/{A}solidFill/{A}srgbClr")
        if color is not None and re.fullmatch("[0-9A-Fa-f]{6}", color.get("val", "")):
            style["fill"] = "#" + color.get("val").lower()
    return style


def _layouts(z, name, cache, master=False):
    """Match slide placeholders by layout index, then master placeholders by type."""
    directory, leaf = posixpath.split(name)
    kind = "slideMaster" if master else "slideLayout"
    rels = f"{directory}/_rels/{leaf}.rels"
    if rels not in z.NameToInfo:
        return {}
    for rel in _xml(z, rels):
        if rel.get("Type") != R[1:-1] + "/" + kind or rel.get("TargetMode", "Internal") != "Internal":
            continue
        path = _path(directory, rel.get("Target", ""))
        if not re.fullmatch(rf"ppt/{kind}s/[^/]+\.xml", path):
            continue
        if path not in cache:
            cache[path] = {}
            inherited = {} if master else _layouts(z, path, cache, master=True)
            for shape in _xml(z, path).iter(P + "sp"):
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
                    cache[path][role if master else ph.get("idx", "0")] = tf
        return cache[path]
    return {}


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


def _read_style(body):
    style = {}
    props = body.find(f"{A}p/{A}r/{A}rPr")
    if props is None:
        props = body.find(f"{A}p/{A}pPr/{A}defRPr")
    if props is None:
        return style
    for key, attr in (("bold", "b"), ("italic", "i")):
        if attr in props.attrib:
            style[key] = props.get(attr) in ("1", "true", "on")
    if props.get("sz", "").isdigit():
        style["size"] = int(props.get("sz")) / 100
    color = props.find(f"{A}solidFill/{A}srgbClr")
    if color is not None and re.fullmatch("[a-fA-F0-9]{6}", color.get("val", "")):
        style["color"] = "#" + color.get("val").upper()
    return style


def _paragraph_text(p):
    return "".join("\n" if r.tag == A + "br" else r.findtext(A + "t", "") for r in p if r.tag in {A + "r", A + "br"})


def _replace_runs(p, text):
    """Change the differing span, preserving the prefix and suffix in their original runs."""
    if _paragraph_text(p) == text:
        return
    for br in p.findall(A + "br"):
        p.remove(br)
    runs = p.findall(f"{A}r/{A}t")
    if not runs:
        r = ET.Element(A + "r")
        p.insert(1 if p.find(A + "pPr") is not None else 0, r)
        ET.SubElement(r, A + "t").text = text
        return
    old = "".join(t.text or "" for t in runs)
    start, end = 0, 0
    while start < min(len(old), len(text)) and old[start] == text[start]:
        start += 1
    while end < min(len(old), len(text)) - start and old[-1 - end] == text[-1 - end]:
        end += 1
    pos = 0
    inserted = False
    for t in runs:
        s = t.text or ""
        prefix = s[: max(0, start - pos)]
        suffix = s[max(0, len(old) - end - pos) :]
        if not inserted and (start < pos + len(s) or t is runs[-1]):
            prefix += text[start : len(text) - end]
            inserted = True
        t.text = prefix + suffix
        pos += len(s)


def _replace_text(body, text):
    if not isinstance(text, str) or len(text) > 20000 or text.count("\n") > 250 or "\r" in text:
        raise ValueError("invalid text")
    paragraphs = body.findall(A + "p")
    lines = text.split("\n")
    for p, line in zip(paragraphs, lines, strict=False):
        _replace_runs(p, line)
    for p in paragraphs[len(lines) :]:
        body.remove(p)
    for line in lines[len(paragraphs) :]:
        p = ET.SubElement(body, A + "p")
        r = ET.SubElement(p, A + "r")
        if paragraphs:
            props = paragraphs[-1].find(f"{A}r/{A}rPr")
            if props is not None:
                # Do not copy hyperlinks, custom actions or arbitrary extensions to new text.
                rp = ET.SubElement(r, A + "rPr")
                for attr in ("b", "i", "sz", "lang"):
                    if attr in props.attrib:
                        rp.set(attr, props.get(attr))
                for child in props:
                    if child.tag in {A + "latin", A + "solidFill"} and len(_bytes(child)) < 2048:
                        rp.append(deepcopy(child))
        ET.SubElement(r, A + "t").text = line


def _style(body, edit):
    attrs = {}
    for key, attr in (("bold", "b"), ("italic", "i")):
        if key in edit:
            if type(edit[key]) is not bool:
                raise ValueError("invalid style")
            attrs[attr] = "1" if edit[key] else "0"
    if "size" in edit:
        size = edit["size"]
        if type(size) not in (int, float) or not 1 <= size <= 400:
            raise ValueError("invalid font size")
        attrs["sz"] = str(round(size * 100))
    if "color" in edit and not re.fullmatch(r"#[a-fA-F0-9]{6}", str(edit["color"])):
        raise ValueError("invalid colour")
    for run in body.findall(f"{A}p/{A}r"):
        props = run.find(A + "rPr")
        if props is None:
            props = ET.Element(A + "rPr")
            run.insert(0, props)
        props.attrib.update(attrs)
        if "color" in edit:
            for child in list(props):
                if child.tag in FILL:
                    props.remove(child)
            fill = ET.Element(A + "solidFill")
            ET.SubElement(fill, A + "srgbClr", val=edit["color"][1:].upper())
            props.insert(1 if props.find(A + "ln") is not None else 0, fill)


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


def _cells(table, block):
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
                    **_read_style(body),
                ),
            )


def _patch(shape, edit, tf, dims, coords, kind):
    if set(edit) - (GEOMETRY | STYLE | {"id", "page", "text"}):
        raise ValueError("unsupported operation")
    if GEOMETRY & edit.keys():
        if shape.tag == A + "tc":
            raise ValueError("move the table, not a single cell")
        _position(shape, tf, dims, coords | edit)
        if coords.get("label") == "table":
            _resize_table(shape.find(TABLE), tf, edit)
    if (STYLE | {"text"}) & edit.keys():
        if kind != "text":
            raise ValueError("not a text object")
        body = shape.find((A if shape.tag == A + "tc" else P) + "txBody")
        if "text" in edit:
            _replace_text(body, edit["text"])
        if STYLE & edit.keys():
            _style(body, edit)


def _objects(tree, layouts, dims, page):
    seen = set()
    for shape in tree:
        if shape.tag not in KINDS:
            continue
        nv = shape.find(".//" + P + "cNvPr")
        if nv is None or nv.get("hidden") in ("1", "true"):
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
            block.update(_read_style(body))
        elif kind == "shape":
            block.update(_shape_style(shape))
        yield shape, tf, block
        if block.get("label") == "table":
            yield from _cells(shape.find(TABLE), block)


def _save(z, changes):
    # The old executable source would regenerate the unedited deck. Drop it
    # and its references, preserving unrelated custom XML and relationships.
    if SOURCE in z.NameToInfo:
        for name, base, attr in [(RELS, "ppt", "Target"), ("[Content_Types].xml", "", "PartName")]:
            root = _xml(z, name)
            for rel in list(root):
                if _path(base, rel.get(attr, "")) == SOURCE:
                    root.remove(rel)
            changes[name] = _bytes(root)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in z.infolist():
            if item.filename != SOURCE:
                dst.writestr(copy(item), changes[item.filename] if item.filename in changes else z.read(item))
    return out.getvalue()


def _process(z, data, edits):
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
    changes = {}
    blocks = []
    layouts = {}
    thumbs = _Thumbnails(z)
    for page, name in enumerate(names, 1):
        slide = _xml(z, name)
        tree = slide.find(f"{P}cSld/{P}spTree")
        if tree is None:
            raise ValueError("missing shape tree")
        layout = _layouts(z, name, layouts)
        objects = list(_objects(tree, layout, dims, page))
        dirty = False
        for shape, tf, block in objects:
            if (e := pending.pop(block["id"], None)) is not None:
                if e.get("page", page) != page:
                    raise ValueError("stale page")
                _patch(shape, e, tf, dims, block, block["kind"])
                dirty = True
        for e in additions.get(page, []):
            shape = _new(tree, e)
            _patch(shape, e, _transform(shape), dims, {}, "text")
            dirty = True
        if dirty:
            changes[name] = _bytes(slide)
            objects = list(_objects(tree, layout, dims, page))
        thumbs.attach(name, objects)
        blocks.extend(b for _, _, b in objects)
        if len(blocks) > 4000:
            raise ValueError("too many objects")
    if pending:
        raise ValueError("unknown object")
    return (_save(z, changes) if changes else data), blocks


def process(data: bytes, edits: list[dict]) -> tuple[bytes, list[dict]]:
    """Read or edit the inspected file, returning native bytes and updated blocks."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return _process(z, data, edits)
    except (TypeError, KeyError, OverflowError, ET.XMLSyntaxError, zipfile.BadZipFile) as exc:
        raise ValueError("invalid presentation or edit") from exc
