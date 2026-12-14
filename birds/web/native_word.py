"""Edit WordprocessingML in a preflighted DOCX, without re-creating the document.

The HTTP boundary checks the package limits and file digest. Here only ordinary
paragraphs in the body and table cells are editable. A page is an explicit break
group, not an estimate of where a word processor will wrap the text.
"""

from __future__ import annotations

import base64
import hashlib
import io
import posixpath
import re
import unicodedata
import zipfile
from copy import copy
from dataclasses import dataclass, field
from heapq import heappop, heappush
from itertools import groupby, pairwise
from urllib.parse import unquote

from lxml import etree as ET
from PIL import Image, ImageOps

from birds.canvas import native_runs

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
_WPS = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_PIC = "{http://schemas.openxmlformats.org/drawingml/2006/picture}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_BLIP = f"{_WP}inline/{_A}graphic/{_A}graphicData/{_PIC}pic/{_PIC}blipFill/{_A}blip"
_VAL = _W + "val"
_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_MAIN = "word/document.xml"
_RELS = "word/_rels/document.xml.rels"
_SOURCE = "customXml/birdDoc.xml"
_TYPES = "[Content_Types].xml"
_CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_PARAGRAPH = {"normal": "Normal", "title": "Title", "heading1": "Heading 1", "heading2": "Heading 2",
              "heading3": "Heading 3", "bullet": "List Bullet", "number": "List Number"}
_ALIGN = {"left": "left", "center": "center", "right": "right", "justify": "both"}
_READ_ALIGN = {**{v: k for k, v in _ALIGN.items()}, "start": "left", "end": "right", "distribute": "justify"}
_AFTER_JC = {_W + name for name in (
    "textDirection textAlignment textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange").split()}
_AFTER_SPACING = _AFTER_JC | {_W + n for n in ("ind", "contextualSpacing", "mirrorIndents", "suppressOverlap", "jc")}
_FONTS = {"Arial", "Aptos", "Calibri", "Georgia", "Times New Roman", "Verdana"}
_SPACING = {1: "240", 1.15: "276", 1.5: "360", 2: "480"}  # w:lineRule=auto uses 240ths of one line
_STYLE = {"bold": "b", "italic": "i", "underline": "u", "size": "sz", "color": "color"}
_ORDER = {(_W + name): i for i, name in enumerate(
    "rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint noProof "
    "snapToGrid vanish webHidden color spacing w kern position sz szCs highlight u "
    "effect bdr shd fitText vertAlign rtl cs em lang eastAsianLayout specVanish oMath".split())}
_BREAKS = {_W + "tab": "\t", _W + "br": "\n", _W + "cr": "\n"}
_SKIP = {_W + n for n in ("sdt", "ins", "del", "moveFrom", "moveTo", "txbxContent", "fldSimple")}
_HIDDEN = {_W + tag for tag in ("vanish", "webHidden", "specVanish")}
_DEFAULT_CHARACTER = object()  # None already denotes a paragraph without a named style.
_TABLE_DELETIONS = {_W + "tr": f"{_W}trPr/{_W}del", _W + "tc": f"{_W}tcPr/{_W}cellDel"}
_MAX_TEXT = 20_000
_MAX_RANGES = 500
_MAX_BLOCKS = 5_000


def _xml(data):
    parser = ET.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)
    root = ET.fromstring(data, parser)
    if root.getroottree().docinfo.doctype:
        raise ValueError("DTD in Word document")
    return root


def _bytes(root):
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


def _on(node):
    return node is not None and node.get(_VAL, "1").lower() not in ("0", "false", "off")


def _val(parent, name):
    child = parent.find(_W + name) if parent is not None else None
    return child.get(_VAL) if child is not None else None


def _hidden(props, inherited=frozenset()):
    if props is None:
        return inherited
    flags = set(inherited)
    for n in props:
        if n.tag in _HIDDEN:
            if _on(n):
                flags.add(n.tag)
            else:
                flags.discard(n.tag)
    return frozenset(flags)


def _run_hidden(run, paragraph, hidden):
    props = run.find(_W + "rPr")
    character = _val(props, "rStyle") or _DEFAULT_CHARACTER
    return _hidden(props, paragraph | hidden.get(character, frozenset()))


def _hidden_styles(root):
    """Resolve hidden text identically in the editor and the whole-file translator."""
    if not any(node.tag in _HIDDEN for node in root.iter()):
        return {}
    hidden = {None: _hidden(root.find(f"{_W}docDefaults/{_W}rPrDefault/{_W}rPr"))}
    children, styles, defaults = {}, {}, {}
    for style in root.findall(_W + "style"):
        name = style.get(_W + "styleId")
        if not name:
            continue
        styles[name] = style
        if style.get(_W + "default") in ("1", "true", "on") and style.get(_W + "type") in ("paragraph", "character"):
            defaults[style.get(_W + "type")] = name
    for name, style in styles.items():
        parent = _val(style, "basedOn")
        children.setdefault(parent if parent in styles else None, []).append(name)
    pending = [None]
    while pending:
        parent = pending.pop()
        for name in children.get(parent, []):
            hidden[name] = _hidden(styles[name].find(_W + "rPr"), hidden[parent])
            pending.append(name)
    if len(hidden) != len(styles) + 1:
        raise ValueError("circular Word style inheritance")
    if "paragraph" in defaults:
        hidden[None] = hidden[defaults["paragraph"]]
    if "character" in defaults:
        hidden[_DEFAULT_CHARACTER] = hidden[defaults["character"]]
    return hidden


def _deleted_table_part(node):
    # A tracked row or cell deletion can leave ordinary w:t nodes underneath it.
    path = _TABLE_DELETIONS.get(node.tag)
    return path is not None and node.find(path) is not None


def _property(parent, name, value):
    return ET.SubElement(parent, _W + name, {_VAL: str(value)})


def _latin_font(props, inherited=None):
    """Only return a known, unambiguous Latin family. Theme and script fonts remain in the file."""
    fonts = props.find(_W + "rFonts") if props is not None else None
    if fonts is None:
        return inherited
    if any(_W + attr in fonts.attrib for attr in ("asciiTheme", "hAnsiTheme")):
        return None
    names = {fonts.get(_W + attr) for attr in ("ascii", "hAnsi")} - {None}
    if not names:
        return inherited
    return next((family for family in _FONTS if names == {family}), None)


def _kind(name):
    token = re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD", name or "").lower())
    return {"normal": "normal", "title": "title", "titre": "title",
            "heading1": "heading1", "heading2": "heading2", "heading3": "heading3",
            "titre1": "heading1", "titre2": "heading2", "titre3": "heading3",
            "listbullet": "bullet", "listeapuces": "bullet",
            "listnumber": "number", "listenumero": "number", "listenumerotee": "number"}.get(token)


def _free_id(root, tag, attr, start):
    used = {el.get(_W + attr) for el in root.iterchildren(_W + tag)}
    while str(start) in used:
        start += 1
    return str(start)


def _sections(body):
    """Section properties live at the end of the section they describe."""
    for p in body.iterchildren(_W + "p"):
        section = p.find(f"{_W}pPr/{_W}sectPr")
        if section is not None:
            yield p, section
    yield None, body.find(_W + "sectPr")


def _related_xml(z, rels, kind):
    """Read settings and styles by relationship, including nonstandard part names."""
    rel = next((r for r in rels if r.get("Type") == _R[1:-1] + "/" + kind), None)
    if rel is not None and rel.get("TargetMode", "Internal") != "Internal":
        raise ValueError("invalid Word relationship")
    target = rel.get("Target") if rel is not None else None
    path = posixpath.normpath(posixpath.join("word", unquote(target or kind + ".xml"))).lstrip("/")
    if not path.startswith("word/") or path in (_MAIN, _RELS) or not path.endswith(".xml"):
        raise ValueError("invalid Word style part")
    root = _xml(z.read(path)) if path in z.NameToInfo else ET.Element(_W + kind, nsmap={"w": _W[1:-1]})
    if root.tag != _W + kind:
        raise ValueError("invalid Word style root")
    return path, root


class _Styles:
    """Resolve the document's own styles first. Only add parts on demand."""

    def __init__(self, z, body):
        self.rels = _xml(z.read(_RELS)) if _RELS in z.NameToInfo else ET.Element(_PKG + "Relationships", nsmap={None: _PKG[1:-1]})
        self.paths, self.roots, self.dirty = {}, {}, set()
        for kind in ("styles", "numbering"):
            self.paths[kind], self.roots[kind] = _related_xml(z, self.rels, kind)
        self.hidden = _hidden_styles(self.roots["styles"])
        self.defs, self.by_kind, self.default = {}, {}, None
        for style in self.roots["styles"].iterchildren(_W + "style"):
            key = style.get(_W + "styleId")
            if not key or style.get(_W + "type", "paragraph") != "paragraph":
                continue
            self.defs[key] = style
            if style.get(_W + "default") in ("1", "true", "on"):
                self.default = key
            if kind := _kind(_val(style, "name")) or _kind(key):
                self.by_kind.setdefault(kind, key)
        if self.default:
            self.by_kind.setdefault("normal", self.default)
        defaults = self.roots["styles"].find(_W + "docDefaults")
        self.paragraph_defaults = defaults.find(f"{_W}pPrDefault/{_W}pPr") if defaults is not None else None
        self.font_default = _latin_font(defaults.find(f"{_W}rPrDefault/{_W}rPr")) if defaults is not None else None
        nums = self.roots["numbering"]
        # A stripped numbering part can leave live references in other styles
        # and paragraphs. A new list must not silently activate those references.
        self.reserved = {n.get(_VAL) for part in (body, self.roots["styles"]) for n in part.iter(_W + "numId")}
        self.reserved.update(n.get(_W + "numId") for n in nums.iterchildren(_W + "num"))
        abstract = {n.get(_W + "abstractNumId"): n for n in nums.iterchildren(_W + "abstractNum")}
        self.formats, self.repairs = {}, {}
        for n in nums.iterchildren(_W + "num"):
            definition = abstract.get(_val(n, "abstractNumId"))
            if definition is not None:
                self.formats[n.get(_W + "numId")] = {lvl.get(_W + "ilvl", "0"): _val(lvl, "numFmt")
                                                     for lvl in definition.iterchildren(_W + "lvl")}

    def _chain(self, key):
        seen = set()
        while key in self.defs and key not in seen and len(seen) < 32:
            seen.add(key)
            style = self.defs[key]
            yield style
            key = _val(style, "basedOn")

    def describe(self, paragraph):
        direct = paragraph.find(_W + "pPr")
        key = _val(direct, "pStyle") or self.default
        kind = _kind(_val(self.defs.get(key), "name")) or _kind(key)
        chain = list(self._chain(key))
        font = self.font_default
        for style in reversed(chain):
            font = _latin_font(style.find(_W + "rPr"), font)
        align = number = level = line = rule = None
        for props in (direct, *(s.find(_W + "pPr") for s in chain), self.paragraph_defaults):
            if props is None:
                continue
            align = align or _READ_ALIGN.get(_val(props, "jc"))
            spacing = props.find(_W + "spacing")
            if spacing is not None:
                line = line or spacing.get(_W + "line")
                rule = rule or spacing.get(_W + "lineRule")
            num = props.find(_W + "numPr")
            number = number or _val(num, "numId")
            level = level or _val(num, "ilvl")
        fmt = self.formats.get(number, {}).get(level or "0")
        if fmt and fmt != "none":
            kind = "bullet" if fmt == "bullet" else "number"
        elif number == "0" and kind in ("bullet", "number"):
            kind = "normal"
        info = {"paragraphStyle": kind or "normal", "align": align or "left"}
        if font:
            info["font"] = font
        if rule in (None, "auto") and line in _SPACING.values():
            info["spacing"] = next(factor for factor, units in _SPACING.items() if units == line)
        return info

    def _list(self, bullet, key):
        nums = self.roots["numbering"]
        aid = _free_id(nums, "abstractNum", "abstractNumId", 0)
        i = 1
        while str(i) in self.reserved:
            i += 1
        nid = str(i)
        self.reserved.add(nid)
        abstract = ET.Element(_W + "abstractNum", {_W + "abstractNumId": aid})
        _property(abstract, "multiLevelType", "singleLevel")
        level = ET.SubElement(abstract, _W + "lvl", {_W + "ilvl": "0"})
        fmt = "bullet" if bullet else "decimal"
        _property(level, "start", 1)
        _property(level, "numFmt", fmt)
        _property(level, "pStyle", key)
        _property(level, "lvlText", "•" if bullet else "%1.")
        _property(level, "lvlJc", "left")
        ET.SubElement(ET.SubElement(level, _W + "pPr"), _W + "ind", {_W + "left": "720", _W + "hanging": "360"})
        number = ET.Element(_W + "num", {_W + "numId": nid})
        _property(number, "abstractNumId", aid)
        cleanup = nums.find(_W + "numIdMacAtCleanup")
        if cleanup is None:
            nums.append(number)
        else:
            cleanup.addprevious(number)
        nums.find(_W + "num").addprevious(abstract)
        self.formats[nid] = {"0": fmt}
        self.dirty.add("numbering")
        return nid

    def list_override(self, kind, key):
        # A document can carry a built-in list style but lack numbering.xml.
        # Repair only the selected paragraph, not other users of that style.
        for style in self._chain(key):
            props = style.find(_W + "pPr")
            if props is not None and (nid := _val(props.find(_W + "numPr"), "numId")):
                fmt = self.formats.get(nid, {}).get("0")
                if fmt and fmt != "none" and (fmt == "bullet") == (kind == "bullet"):
                    return None
                break
        if kind not in self.repairs:
            self.repairs[kind] = self._list(kind == "bullet", key)
        return self.repairs[kind]

    def ensure(self, kind):
        existing = self.by_kind.get(kind)
        if existing:
            return existing
        base = self.ensure("normal") if kind != "normal" else None
        root = self.roots["styles"]
        name = _PARAGRAPH[kind]
        key = name.replace(" ", "")
        taken = {s.get(_W + "styleId") for s in root.iterchildren(_W + "style")}
        while key in taken:
            key = "Bird" + key
        style = ET.SubElement(root, _W + "style", {_W + "type": "paragraph", _W + "styleId": key})
        _property(style, "name", name)
        if base:
            if base in self.hidden:
                self.hidden[key] = self.hidden[base]
            _property(style, "basedOn", base)
            _property(style, "next", base if kind not in ("bullet", "number") else key)
        ET.SubElement(style, _W + "qFormat")
        if kind in ("bullet", "number"):
            num = ET.SubElement(ET.SubElement(style, _W + "pPr"), _W + "numPr")
            _property(num, "numId", self._list(kind == "bullet", key))
        elif kind != "normal":
            props = ET.SubElement(style, _W + "pPr")
            ET.SubElement(props, _W + "keepNext")
            ET.SubElement(props, _W + "spacing", {_W + "before": "240", _W + "after": "120"})
            if kind != "title":
                _property(props, "outlineLvl", int(kind[-1]) - 1)
            run = ET.SubElement(style, _W + "rPr")
            ET.SubElement(run, _W + "b")
            _property(run, "sz", {"title": 52, "heading1": 40, "heading2": 32, "heading3": 28}[kind])
        self.dirty.add("styles")
        self.defs[key] = style
        self.by_kind[kind] = key
        return key

    def updates(self, z):
        if not self.dirty:
            return {}
        changes = {}
        types = _xml(z.read(_TYPES))
        for kind in sorted(self.dirty):
            path, reltype = self.paths[kind], _R[1:-1] + "/" + kind
            changes[path] = _bytes(self.roots[kind])
            if not any(r.get("Type") == reltype for r in self.rels):
                used = {r.get("Id") for r in self.rels}
                rid = "rIdBird" + kind
                while rid in used:
                    rid += "X"
                ET.SubElement(self.rels, _PKG + "Relationship", Id=rid, Type=reltype, Target=posixpath.relpath(path, "word"))
                changes[_RELS] = _bytes(self.rels)
            if not any(t.get("PartName") == "/" + path for t in types):
                content = "application/vnd.openxmlformats-officedocument.wordprocessingml." + kind + "+xml"
                ET.SubElement(types, _CT + "Override", PartName="/" + path, ContentType=content)
                changes[_TYPES] = _bytes(types)
        return changes


def _format(run):
    props = run.find(_W + "rPr")
    style = {}
    if props is not None:
        for key, name in _STYLE.items():
            prop = props.find(_W + name)
            if prop is None:
                continue
            value = prop.get(_VAL, "")
            if key in ("italic", "bold"):
                style[key] = _on(prop)
            elif key == "underline":
                # Word uses an enum, including double and patterned lines. Absence means inherited.
                style[key] = value != "none"
            elif key == "size" and re.fullmatch(r"[0-9]{1,3}", value) and 2 <= int(value) <= 800:
                style[key] = int(value) / 2
            elif key == "color" and re.fullmatch("[0-9a-fA-F]{6}", value):
                style[key] = "#" + value.upper()
    return style


def _run_props(run):
    props = run.find(_W + "rPr")
    if props is None:
        props = ET.Element(_W + "rPr")
        run.insert(0, props)
    return props


def _run_prop(props, name):
    prop = props.find(name)
    if prop is None:
        prop = ET.Element(name)
        # Keep the schema order, including highlight before underline.
        index = next((i for i, child in enumerate(props) if _ORDER.get(child.tag, 100) > _ORDER[name]), len(props))
        props.insert(index, prop)
    return prop


def _style(run, changes):
    props = _run_props(run)
    for key, value in changes.items():
        name = _W + ("rFonts" if key == "font" else _STYLE[key])
        prop = _run_prop(props, name)
        if key == "font":
            # A theme attribute wins over a literal family. Leave CJK and complex-script fonts alone.
            for attr in ("ascii", "hAnsi"):
                prop.attrib.pop(_W + attr + "Theme", None)
                prop.set(_W + attr, value)
        elif key == "color":
            for theme in ("themeColor", "themeShade", "themeTint"):
                prop.attrib.pop(_W + theme, None)
            prop.set(_VAL, value[1:].upper())
        elif key == "underline":
            prop.set(_VAL, "single" if value else "none")
        else:
            raw = str(int(value * 2)) if key == "size" else str(int(value))
            prop.set(_VAL, raw)
            companion = props.find(name + "Cs")
            if companion is not None:
                companion.set(_VAL, raw)


def _content(node):
    return _BREAKS.get(node.tag, node.text or "")


@dataclass
class _Block:
    paragraph: ET._Element
    nodes: list
    info: dict
    images: list[str] = field(default_factory=list)

    def runs(self):
        return dict.fromkeys(n.getparent() for n in self.nodes)


def _read_styles(block):
    """Direct formatting, in the UTF-16 offsets used by JS selectionStart/End."""
    offset, common, previous = 0, None, None
    inherited = block.info.get("font")
    if not block.info["text"] and block.info["kind"] == "text" and "cell" in block.info:
        # No character range yet. Show the format of the run that will receive input.
        run = block.nodes[0].getparent() if block.nodes else block.paragraph.find(_W + "r")
        if run is not None:
            block.info.update(_format(run))
            if family := _latin_font(run.find(_W + "rPr")):
                block.info["font"] = family
        return
    families = set()
    spans = []
    for run, nodes in groupby(block.nodes, key=lambda n: n.getparent()):
        end = offset + sum(len(_content(n).encode("utf-16-le")) // 2 for n in nodes)
        if end == offset:
            continue
        props = run.find(_W + "rPr")
        families.add(_latin_font(props, None if _val(props, "rStyle") else inherited))
        style = _format(run)
        common = style if common is None else {k: v for k, v in common.items() if style.get(k) == v}
        if style and style == previous and spans[-1]["end"] == offset:
            spans[-1]["end"] = end
        elif style and len(spans) < _MAX_RANGES:
            spans.append({"start": offset, "end": end, **style})
        previous, offset = style, end
    if spans:
        block.info["runs"] = spans
    if common:
        block.info.update(common)
    if families:
        block.info.pop("font", None)
        if len(families) == 1 and None not in families:
            block.info["font"] = families.pop()


def _rgb(value):
    return "#" + value.upper() if value and re.fullmatch(r"[a-fA-F0-9]{6}", value) else None


def _cover(body):
    """Bird's original report starts with a page-anchored band and a short accent behind the text."""
    if not len(body) or body[0].tag != _W + "p":
        return {}
    first = body[0]
    anchors = first.findall(f"{_W}r/{_W}drawing/{_WP}anchor")
    title = first.getnext()
    if len(anchors) != 2 or title is None or _val(title.find(_W + "pPr"), "pStyle") != "Title":
        return {}
    colors = []
    for anchor in anchors:
        if anchor.get("behindDoc") not in ("1", "true") or any(
            anchor.find(f"{_WP}position{axis}[@relativeFrom='page']") is None for axis in "HV"
        ):
            return {}
        shape = anchor.find(f"{_A}graphic/{_A}graphicData/{_WPS}wsp/{_WPS}spPr")
        if shape is None or shape.find(f"{_A}prstGeom[@prst='rect']") is None:
            return {}
        fill = shape.find(f"{_A}solidFill/{_A}srgbClr")
        if fill is None or not (color := _rgb(fill.get("val"))):
            return {}
        colors.append(color)
    palette = {"fill": colors[0], "accent": colors[1]}
    parts = {first: {**palette, "part": "kicker"}, title: {**palette, "part": "title"}}
    subtitle = title.getnext()
    if subtitle is not None and _val(subtitle.find(_W + "pPr"), "pStyle") == "Subtitle":
        parts[subtitle] = {**palette, "part": "subtitle"}
    return parts


def _grid_widths(table):
    grid = table.find(_W + "tblGrid")
    if grid is None or not 2 <= len(grid) <= 64:
        return None
    widths = []
    for column in grid.iterchildren(_W + "gridCol"):
        value = column.get(_W + "w", "")
        if not re.fullmatch(r"[0-9]{1,5}", value) or not int(value):
            return None
        widths.append(int(value))
    # Equal columns may differ by one twip after Word's rounding.
    if len(widths) > 1 and max(widths) - min(widths) > 1:
        total = sum(widths)
        return [round(w / total, 7) for w in widths]
    return None


def _cell_grid(table):
    """Resolve vertical continuations by grid columns, not by the XML cell index."""
    def count(value, default):
        return int(value) if value and re.fullmatch(r"[0-9]{1,4}", value) else default

    active = {}
    for row_id, row in enumerate(table.iterchildren(_W + "tr")):
        previous, active = active, {}
        before = row.find(f"{_W}trPr/{_W}gridBefore")
        col = count(before.get(_VAL), 0) if before is not None else 0
        for cell in row.iterchildren(_W + "tc"):
            width = cell.find(f"{_W}tcPr/{_W}gridSpan")
            span = max(1, count(width.get(_VAL), 1)) if width is not None else 1
            merge = cell.find(f"{_W}tcPr/{_W}vMerge")
            owner = None
            if merge is not None:
                # Only a matching restart in the preceding rows can hide a cell.
                # Leave orphan markers visible, as Word importers can ignore them.
                mode = merge.get(_VAL, "continue")
                if mode == "restart":
                    active[col, span] = cell
                elif mode == "continue" and (col, span) in previous:
                    owner = active[col, span] = previous[col, span]
            yield cell, row_id, col, span, owner
            col += span


def _cells(body):
    """Map real grid coordinates once. A merged cell advances by its full span."""
    cells, grids, continuations = {}, {}, set()
    for table_id, table in enumerate(body.iter(_W + "tbl")):
        if widths := _grid_widths(table):
            grids[table_id] = widths
        for cell, row_id, col, span, owner in _cell_grid(table):
            if owner is not None:
                continuations.add(cell)
                cells[owner]["rowSpan"] = row_id - cells[owner]["row"] + 1
                continue
            cells[cell] = {"table": table_id, "row": row_id, "col": col, "span": span}
            shading = cell.find(f"{_W}tcPr/{_W}shd")
            if shading is not None and shading.get(_VAL, "clear") == "clear":
                if fill := _rgb(shading.get(_W + "fill")):
                    cells[cell]["fill"] = fill
    return cells, grids, continuations


def _movable(block):
    """Only whole, ordinary paragraphs can move. Never detach a range marker,
    a footnote, a floating object, a field, a section or a tracked change."""
    p = block.paragraph
    if _on(p.find(f"{_W}pPr/{_W}pageBreakBefore")):
        return False
    if any(n.tag not in (_W + "pPr", _W + "r", _W + "hyperlink") for n in p):
        return False
    if any(n.tag != _W + "r" for link in p.iter(_W + "hyperlink") for n in link):
        return False
    if any(n.tag in _SKIP or n.tag in (_W + "sectPr", _W + "pPrChange", _W + "rPrChange") for n in p.iter()):
        return False
    for run in p.iter(_W + "r"):
        for node in run:
            if node.tag == _W + "drawing":
                if len(node) != 1 or node.find(_BLIP) is None:
                    return False
            elif node.tag == _W + "br":
                if node.get(_W + "type", "textWrapping") != "textWrapping":
                    return False
            elif node.tag not in (_W + "t", _W + "tab", _W + "cr", _W + "rPr"):
                return False
    return True


def _move_groups(blocks):
    # XML siblings rather than consecutive visible blocks: skipped paragraphs,
    # nested tables, breaks and different cells all form real boundaries.
    group = []
    previous = None

    def finish():
        if 2 <= len(group) <= 200:
            for rank, block in enumerate(group):
                block.info.update(moveGroup="g" + group[0].info["id"], rank=rank)
        group.clear()

    for block in blocks.values():
        if group and group[-1].paragraph.getnext() is not block.paragraph:
            finish()
        if block.paragraph is not previous and _movable(block):
            group.append(block)
        else:
            finish()
        previous = block.paragraph
    finish()


def _thumbnails(z, blocks):
    """Bounded, local-only thumbnails. Never expose a raw attachment or follow a URI."""
    if _RELS not in z.NameToInfo or not any(b.images for b in blocks.values()):
        return
    targets = {}
    for r in _xml(z.read(_RELS)):
        if r.get("TargetMode", "Internal") != "Internal" or not r.get("Type", "").endswith("/image"):
            continue
        path = posixpath.normpath(posixpath.join("word", unquote(r.get("Target", "")))).lstrip("/")
        if re.fullmatch(r"word/media/[^/]+\.(?:png|jpe?g)", path, re.I) and path in z.NameToInfo:
            targets[r.get("Id")] = path
    cache = {}
    budget, pixels = 256_000, 24_000_000
    for block in blocks.values():
        if not block.images or not (path := targets.get(block.images[0])):
            continue
        if path not in cache:
            if len(cache) >= 48 or budget < 1_000 or z.getinfo(path).file_size > 4_000_000:
                continue
            cache[path] = None
            try:
                with Image.open(io.BytesIO(z.read(path)), formats=("PNG", "JPEG")) as img:
                    count = img.width * img.height
                    if count > min(10_000_000, pixels) or max(img.size) > 16_384:
                        continue
                    pixels -= count
                    img.thumbnail((320, 200), Image.Resampling.LANCZOS)
                    rgba = ImageOps.exif_transpose(img).convert("RGBA")
                    canvas = Image.new("RGB", rgba.size, "white")
                    canvas.paste(rgba, mask=rgba.getchannel("A"))
                    out = io.BytesIO()
                    canvas.save(out, "JPEG", quality=78)
                    cache[path] = "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode("ascii")
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                continue  # unsupported or damaged picture stays intact in the original file
        if (url := cache[path]) and len(url) <= min(budget, 40_000):
            budget -= len(url)
            block.info["thumbnail"] = url


def _map_targets(body, blocks):
    """Match officemap._docx_body and _TableEdits.target on the original nodes.

    The native editor also sees partial paragraphs and nested tables. Only send a
    chat target if set_text would replace precisely the visible text of this block.
    """
    visible = {b.paragraph: b.info for b in blocks.values() if b.info["kind"] == "text"}

    def mark(p, address):
        info = visible.get(p)
        if not info or not info["text"].strip():
            return
        # Restrict to unambiguous python-docx Paragraph.text and Run.text semantics.
        # Replacing a paragraph with a hyperlink or picture could drop its relationship.
        text = []
        for run in p:
            if run.tag == _W + "pPr":
                continue
            if run.tag != _W + "r":
                return
            for node in run:
                if node.tag == _W + "rPr":
                    continue
                if node.tag == _W + "br" and node.get(_W + "type", "textWrapping") != "textWrapping":
                    return
                if node.tag != _W + "t" and node.tag not in _BREAKS:
                    return
                text.append(_content(node))
        if "".join(text) == info["text"]:
            info["mapId"] = address

    paragraph = table = 0
    for child in body:
        if not isinstance(child.tag, str):
            continue
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            # Count even empty, protected or skipped paragraphs, separately from tables.
            paragraph += 1
            if child.tag == _W + "p":
                mark(child, f"p{paragraph}")
        elif tag == "tbl":
            table += 1
            if child.tag != _W + "tbl":
                continue
            cols = len(child.findall(f"{_W}tblGrid/{_W}gridCol"))
            rows = child.findall(_W + "tr")
            # A row's logical column number and its XML cell index can differ.
            if (not cols or child.find(f".//{_W}tbl") is not None
                    or any(child.find(".//" + _W + name) is not None
                           for name in ("gridBefore", "gridAfter", "gridSpan", "hMerge", "vMerge"))
                    or any(len(row.findall(_W + "tc")) != cols for row in rows)):
                continue
            for i, row in enumerate(rows, 1):
                for j, cell in enumerate(row.iterchildren(_W + "tc"), 1):
                    paras = cell.findall(_W + "p")
                    if len(paras) == 1 and all(n.tag in (_W + "tcPr", _W + "p") for n in cell):
                        mark(paras[0], f"t{table}.r{i}.c{j}")


def _blank_cell(p, paragraph, hidden):
    """A template can have empty, preformatted runs. Never infer a blank from skipped content."""
    if p.getparent().tag != _W + "tc" or paragraph:
        return False
    for child in p:
        if child.tag == _W + "pPr":
            continue
        if (child.tag != _W + "r" or _run_hidden(child, paragraph, hidden)
                or any(node.tag != _W + "rPr" for node in child)):
            return False
    return True


def _blocks(body, raw, styles):
    stamp = hashlib.sha256(raw).hexdigest()[:16]
    cells, grids, continuations = _cells(body)
    cover = _cover(body)
    hidden = styles.hidden
    # A break before section B is described by B's properties, not A's.
    page_ends = {p for (p, _), (_, following) in pairwise(_sections(body))
                 if _val(following, "type") in (None, "nextPage", "evenPage", "oddPage")}
    blocks, page, fields = {}, 1, 0
    for index, p in enumerate(body.iter(_W + "p")):
        if p.getparent().tag not in (_W + "body", _W + "tc") or any(
            a.tag in _SKIP or a in continuations or _deleted_table_part(a) for a in p.iterancestors()
        ):
            continue
        if _on(p.find(f"{_W}pPr/{_W}pageBreakBefore")) and index:
            page += 1
        # Leave field instructions and their generated results together, even across paragraphs.
        protected = bool(fields) or any(c.tag in _SKIP for c in p)
        paragraph = hidden.get(_val(p.find(_W + "pPr"), "pStyle"), frozenset())
        pieces = [[]]
        pictures = [[]]
        for run in p.iter(_W + "r"):
            parent = run.getparent()
            if parent is not p and not (parent.tag == _W + "hyperlink" and parent.getparent() is p):
                continue
            concealed = _run_hidden(run, paragraph, hidden)
            for node in run:
                if node.tag == _W + "fldChar":
                    mode = node.get(_W + "fldCharType")
                    fields = max(0, fields + (mode == "begin") - (mode == "end"))
                    protected = True
                elif node.tag == _W + "instrText":
                    protected = True
                elif concealed:
                    # Preserve hidden text verbatim. It cannot own any character
                    # of the user's replacement, nor expose a hidden image.
                    continue
                elif node.tag == _W + "br" and node.get(_W + "type") == "page":
                    pieces.append([])
                    pictures.append([])
                elif node.tag == _W + "br" and node.get(_W + "type") == "column":
                    protected = True
                elif node.tag == _W + "drawing":
                    blip = node.find(_BLIP)
                    if blip is not None and blip.get(_R + "embed"):
                        pictures[-1].append(blip.get(_R + "embed"))
                elif node.tag == _W + "t" or node.tag in _BREAKS:
                    pieces[-1].append(node)
        for part, nodes in enumerate(pieces):
            page += int(part > 0)
            if protected or (not nodes and not pictures[part] and not _blank_cell(p, paragraph, hidden)):
                continue
            if len(blocks) >= _MAX_BLOCKS:
                raise ValueError("too many Word paragraphs")
            text = "".join(map(_content, nodes))
            key = f"w{index}-{part}-{stamp}"
            info = {"id": key, "page": page, "kind": "text", "text": text}
            if p in cover and page == 1:
                info["cover"] = cover[p]
            if p.getparent() in cells:
                info["cell"] = cells[p.getparent()]
                # Carry the grid once, on the first visible block, even after skipped fields.
                if widths := grids.pop(info["cell"]["table"], None):
                    info["cell"] = {**info["cell"], "widths": widths}
            if pictures[part]:
                info["imageCount"] = len(pictures[part])
                if not text.strip():
                    info["kind"] = "image"
            style = p.find(f"{_W}pPr/{_W}pStyle")
            if style is not None and style.get(_VAL):
                info["style"] = style.get(_VAL)[:120]
            if info["kind"] == "text":
                info.update(styles.describe(p))
            block = _Block(p, nodes, info, pictures[part])
            _read_styles(block)
            blocks[key] = block
        if p in page_ends:
            page += 1
    _move_groups(blocks)
    _map_targets(body, blocks)
    return blocks


def _set_text(node, text):
    # Native tabs and line breaks stay distinguishable from hard page breaks.
    before = node
    updated = []
    for part in re.split(r"([\t\n])", text) if text else [""]:
        if not part and text:
            continue
        if part in ("\t", "\n"):
            item = ET.Element(_W + ("tab" if part == "\t" else "br"))
        else:
            item = ET.Element(_W + "t")
            item.text = part
            if part != part.strip():
                item.set(_SPACE, "preserve")
        before.addnext(item)
        before = item
        updated.append(item)
    node.getparent().remove(node)
    return updated


def _rewrite_group(parent, changes):
    if parent.tag == _W + "hyperlink":
        # A run at a link boundary can receive newly typed words. Keep them
        # outside the link, without copying its style or touching its target.
        # Work per link: adjacent labels may be identical but have distinct URLs.
        changes = list(changes)
        label = "".join(old for _, old, _ in changes)
        value = "".join(new for _, _, new in changes)
        if label and label != value:
            left, found, right = value.partition(label)
            # A renamed word stays linked. A page-spanning link belongs to
            # multiple blocks, so a sibling could land on the wrong page.
            if (found and not (left and left[-1].isalnum() and label[0].isalnum())
                    and not (right and label[-1].isalnum() and right[0].isalnum())
                    and parent.find(f".//{_W}br[@{_W}type='page']") is None):
                if left:
                    run = ET.Element(_W + "r")
                    parent.addprevious(run)
                    yield from _set_text(ET.SubElement(run, _W + "t"), left)
                yield from (node for node, _, _ in changes)
                if right:
                    run = ET.Element(_W + "r")
                    parent.addnext(run)
                    yield from _set_text(ET.SubElement(run, _W + "t"), right)
                return
    for node, previous, updated in changes:
        yield from _set_text(node, updated) if updated != previous else [node]


def _rewrite(block, text):
    parts = [_content(n) for n in block.nodes]
    changes = zip(block.nodes, parts, native_runs.rewrite(parts, text), strict=True)
    groups = groupby(changes, key=lambda row: row[0].getparent().getparent())
    block.nodes = [node for parent, items in groups for node in _rewrite_group(parent, items)]


def _validate(edit):
    if not isinstance(edit, dict) or not isinstance(edit.get("id"), str):
        raise ValueError("invalid Word edit")
    new = edit["id"].startswith("new:")
    if new and not re.fullmatch(r"new:[\w.-]{1,100}", edit["id"]):
        raise ValueError("invalid Word insertion ID")
    if edit.get("kind") == "table":
        rows, cols = edit.get("rows"), edit.get("cols")
        if (not new or set(edit) - {"id", "kind", "rows", "cols", "after"}
                or type(rows) is not int or not 1 <= rows <= 12
                or type(cols) is not int or not 1 <= cols <= 8):
            raise ValueError("invalid Word table")
        return
    if len(edit) == 1:
        raise ValueError("empty Word edit")
    if set(edit) - _STYLE.keys() - {"id", "text", "inline", "align", "paragraphStyle", "font", "spacing",
                                    "after" if new else "rank"}:
        raise ValueError("unknown Word property")
    for prop, allowed in (("align", _ALIGN), ("paragraphStyle", _PARAGRAPH), ("font", _FONTS)):
        if prop in edit and (not isinstance(edit[prop], str) or edit[prop] not in allowed):
            raise ValueError("invalid Word paragraph property")
    if "spacing" in edit and (type(edit["spacing"]) not in (int, float) or edit["spacing"] not in _SPACING):
        raise ValueError("invalid Word line spacing")
    if "rank" in edit and type(edit["rank"]) is not int:
        raise ValueError("invalid Word rank")
    text = edit.get("text", "")
    if not isinstance(text, str) or len(text) > _MAX_TEXT or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", text):
        raise ValueError("invalid Word text")
    if new and not text.strip():
        raise ValueError("invalid new paragraph")
    _validate_style(edit)
    inline = edit.get("inline", [])
    if not isinstance(inline, list) or len(inline) > _MAX_RANGES:
        raise ValueError("invalid Word selections")
    for patch in inline:
        if (not isinstance(patch, dict) or not patch.keys() & _STYLE.keys()
                or set(patch) - _STYLE.keys() - {"start", "end"}
                or type(patch.get("start")) is not int or type(patch.get("end")) is not int
                or not 0 <= patch["start"] < patch["end"]):
            raise ValueError("invalid Word selection")
        _validate_style(patch)


def _validate_style(edit):
    if any(type(edit.get(k, False)) is not bool for k in ("bold", "italic", "underline")):
        raise ValueError("invalid Word emphasis")
    size = edit.get("size", 12)
    if type(size) not in (int, float) or not 1 <= size <= 400 or size * 2 != int(size * 2):
        raise ValueError("invalid Word size")
    color = edit.get("color", "#000000")
    if not isinstance(color, str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", color):
        raise ValueError("invalid Word color")


def _ranges(text, base, patches):
    # Resolve each selection against the *edited* text. There is deliberately no
    # offset inside a surrogate pair. Later patches win per property, not per run.
    if not patches:
        yield len(text), base
        return
    positions = {0: 0}
    units = 0
    for i, char in enumerate(text, 1):
        units += 2 if ord(char) > 0xffff else 1
        positions[units] = i
    cuts = {0, units}
    starts = {}
    for i, patch in enumerate(patches):
        if patch["start"] not in positions or patch["end"] not in positions:
            raise ValueError("invalid Word selection boundary")
        cuts.update((patch["start"], patch["end"]))
        starts.setdefault(patch["start"], []).append((i, patch))
    # One heap per property: at most one push and pop per style per selection,
    # even with hundreds of overlapping ranges applied in arbitrary order.
    active = {k: [] for k in _STYLE}
    for start, end in pairwise(sorted(cuts)):
        for i, patch in starts.get(start, ()):
            for key in _STYLE:
                if key in patch:
                    heappush(active[key], (-i, patch["end"], patch[key]))
        style = base.copy()
        for key, heap in active.items():
            while heap and heap[0][1] <= start:
                heappop(heap)
            if heap:
                style[key] = heap[0][2]
        yield positions[end], style


def _split_run(run, selections, budget):
    """Split only the textual content. Keep drawings, references, breaks and
    any unselected content exactly once, in the same hyperlink and order."""
    groups = []
    props = run.find(_W + "rPr")
    for node in run:
        if node is props:
            continue
        parts = selections.get(node, [(None, {})])
        if len(parts) > 1:
            budget -= sum(len(k.encode()) + len(v.encode()) for k, v in node.attrib.items()) * (len(parts) - 1)
            if budget < 0:
                raise ValueError("Word text attributes too complex")
        for i, (text, patch) in enumerate(parts):
            part = node
            if len(parts) > 1:
                # Only w:t can contain more than one Unicode character.
                part = ET.Element(node.tag, attrib=node.attrib)
                part.text = text
                if text.strip() != text:
                    part.set(_SPACE, "preserve")
                if i == len(parts) - 1:
                    part.tail = node.tail
            if not groups or groups[-1][0] != patch:
                groups.append((patch, []))
            groups[-1][1].append(part)
    if len(groups) == 1:
        _style(run, groups[0][0])
        return budget
    # Never clone an entire run: it may hold an inline picture or a footnote.
    shell = ET.Element(run.tag, attrib=run.attrib)
    if props is not None:
        if any(n.tag in _SKIP or n.tag in (_W + "rPrChange", _W + "drawing") for n in props.iter()):
            raise ValueError("cannot split a revised run")
        shell.append(copy(props))
    budget -= len(ET.tostring(shell)) * (len(groups) - 1)
    if budget < 0:
        raise ValueError("Word formatting too complex")
    for child in list(run):
        if child is not props:
            run.remove(child)
    current = run
    for i, (patch, children) in enumerate(groups):
        if i:
            sibling = copy(shell)
            current.addnext(sibling)
            current = sibling
        current.extend(children)
        if patch:
            _style(current, patch)
    current.tail, run.tail = run.tail, None
    return budget


def _inline(block, text, base, patches, budget):
    if not text:
        if patches:
            raise ValueError("cannot select empty text")
        for run in block.runs():
            _style(run, base)
        return budget
    ranges = _ranges(text, base, patches)
    stop, style = next(ranges)
    pos = 0
    for run, nodes in groupby(block.nodes, key=lambda n: n.getparent()):
        original = _format(run)
        selections = {}
        for node in nodes:
            remaining = _content(node)
            parts = []
            while remaining:
                if pos == stop:
                    stop, style = next(ranges)
                length = min(len(remaining), stop - pos)
                patch = {k: v for k, v in style.items() if v != original.get(k)}
                chunk, remaining = remaining[:length], remaining[length:]
                pos += length
                if parts and parts[-1][1] == patch:
                    parts[-1] = (parts[-1][0] + chunk, patch)
                else:
                    parts.append((chunk, patch))
            if any(patch for _, patch in parts):
                selections[node] = parts
        if selections:
            budget = _split_run(run, selections, budget)
    return budget


def _reorder(blocks, edits):
    ranked, groups = {}, {}
    for edit in edits:
        _validate(edit)
        key = edit["id"]
        if key in ranked:
            raise ValueError("duplicate Word edit")
        ranked[key] = edit.get("rank")
        if "rank" in edit:
            if key not in blocks or "moveGroup" not in blocks[key].info:
                raise ValueError("immovable Word block")
            groups[blocks[key].info["moveGroup"]] = []
    if not groups:
        return
    for block in blocks.values():
        if (group := block.info.get("moveGroup")) in groups:
            groups[group].append(block)
    for members in groups.values():
        ranks = [ranked.get(b.info["id"]) for b in members]
        if set(ranks) != set(range(len(members))):
            raise ValueError("incomplete Word permutation")
        if ranks == list(range(len(members))):
            continue
        # Relocate the original nodes, including runs, links, media relationships
        # and paragraph properties. Insertions anchored to them follow afterwards.
        following = members[-1].paragraph.getnext()
        parent = members[0].paragraph.getparent()
        for _, block in sorted(zip(ranks, members, strict=True)):
            if following is None:
                parent.append(block.paragraph)
            else:
                following.addprevious(block.paragraph)


def _paragraph(p, updates, styles):
    if any(n.tag in _SKIP or n.tag in (_W + "pPrChange", _W + "rPrChange", _W + "fldChar", _W + "instrText")
           for n in p.iter()):
        raise ValueError("protected Word paragraph")
    props = p.find(_W + "pPr")
    if props is None:
        props = ET.Element(_W + "pPr")
        p.insert(0, props)
    if kind := updates.get("paragraphStyle"):
        style = props.find(_W + "pStyle")
        if style is None:
            style = ET.Element(_W + "pStyle")
            props.insert(0, style)
        key = styles.ensure(kind)
        # Applying a heading must not reveal a draft or make the visible title disappear.
        old = styles.hidden.get(style.get(_VAL), frozenset())
        new = styles.hidden.get(key, frozenset())
        if old != new:
            for run in p.iter(_W + "r"):
                before = _run_hidden(run, old, styles.hidden)
                after = _run_hidden(run, new, styles.hidden)
                for name in sorted(before ^ after):
                    _run_prop(_run_props(run), name).set(_VAL, "1" if name in before else "0")
        style.set(_VAL, key)
        # A local list override wins over the requested paragraph style.
        num = props.find(_W + "numPr")
        if num is not None:
            props.remove(num)
        if kind in ("bullet", "number") and (nid := styles.list_override(kind, key)):
            num = ET.Element(_W + "numPr")
            _property(num, "ilvl", 0)
            _property(num, "numId", nid)
            preceding = {_W + name for name in ("pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl")}
            props.insert(next((i for i, child in enumerate(props) if child.tag not in preceding), len(props)), num)
    if "spacing" in updates:
        spacing = props.find(_W + "spacing")
        if spacing is None:
            spacing = ET.Element(_W + "spacing")
            props.insert(next((i for i, child in enumerate(props) if child.tag in _AFTER_SPACING), len(props)), spacing)
        spacing.set(_W + "line", _SPACING[updates["spacing"]])
        spacing.set(_W + "lineRule", "auto")
    if align := updates.get("align"):
        jc = props.find(_W + "jc")
        if jc is None:
            jc = ET.Element(_W + "jc")
            props.insert(next((i for i, child in enumerate(props) if child.tag in _AFTER_JC), len(props)), jc)
        jc.set(_VAL, _ALIGN[align])


def _column_width(section):
    """Preferred grid width in twips. The actual table is 100% of the text column."""
    def measure(node, key, default):
        raw = node.get(_W + key, "") if node is not None else ""
        return int(raw) if re.fullmatch(r"[0-9]{1,5}", raw) else default

    if section is None:
        return 8640
    page = measure(section.find(_W + "pgSz"), "w", 12240)
    margin = section.find(_W + "pgMar")
    width = page - measure(margin, "left", 1800) - measure(margin, "right", 1800) - measure(margin, "gutter", 0)
    columns = section.find(_W + "cols")
    count = max(1, measure(columns, "num", 1))
    available = (width - (count - 1) * measure(columns, "space", 720)) // count
    if columns is not None:
        for col in columns.iterchildren(_W + "col"):
            available = min(available, measure(col, "w", available))
    return available if 8 <= available <= 31680 else 8640


def _fill_table(table, section, rows, cols):
    width, remainder = divmod(_column_width(section), cols)
    widths = [str(width + (i < remainder)) for i in range(cols)]
    props = ET.SubElement(table, _W + "tblPr")
    ET.SubElement(props, _W + "tblW", {_W + "type": "pct", _W + "w": "5000"})
    borders = ET.SubElement(props, _W + "tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        ET.SubElement(borders, _W + edge, {_VAL: "single", _W + "sz": "4", _W + "color": "CCD7E3"})
    ET.SubElement(props, _W + "tblLayout", {_W + "type": "fixed"})
    margins = ET.SubElement(props, _W + "tblCellMar")
    for edge in ("top", "left", "bottom", "right"):
        inset = 70 if edge in ("top", "bottom") else min(110, width // 8)
        ET.SubElement(margins, _W + edge, {_W + "type": "dxa", _W + "w": str(inset)})
    grid = ET.SubElement(table, _W + "tblGrid")
    for w in widths:
        ET.SubElement(grid, _W + "gridCol", {_W + "w": w})
    for i in range(rows):
        row = ET.SubElement(table, _W + "tr")
        if i == 0:
            ET.SubElement(ET.SubElement(row, _W + "trPr"), _W + "tblHeader")
        for w in widths:
            cell = ET.SubElement(row, _W + "tc")
            props = ET.SubElement(cell, _W + "tcPr")
            ET.SubElement(props, _W + "tcW", {_W + "type": "dxa", _W + "w": w})
            if i == 0:
                ET.SubElement(props, _W + "shd", {_VAL: "clear", _W + "fill": "EDF3F9"})
            _property(props, "vAlign", "center")
            # One empty paragraph per cell, never a placeholder to be deleted by the user.
            props = ET.SubElement(ET.SubElement(cell, _W + "p"), _W + "pPr")
            ET.SubElement(props, _W + "spacing", {_W + "before": "0", _W + "after": "0"})
    return table.find(f"{_W}tr/{_W}tc/{_W}p")


def _finish_tables(body, tables):
    """A section ends at its sectPr. Resolve each insertion against its own section."""
    first_cells = {}
    section = None
    for node in reversed(body):
        if node.tag == _W + "sectPr":
            section = node
        elif node.tag == _W + "p" and (end := node.find(f"{_W}pPr/{_W}sectPr")) is not None:
            section = end
        elif node in tables:
            edit = tables[node]
            first = _fill_table(node, section, edit["rows"], edit["cols"])
            first_cells[first] = edit["id"]
    # Word can merge adjacent tables. Separate them only after all the other
    # insertions have landed, without changing either neighbouring table.
    for table in tables:
        for adjacent, insert in ((table.getprevious(), table.addprevious), (table.getnext(), table.addnext)):
            if adjacent is not None and adjacent.tag == _W + "tbl":
                spacer = ET.Element(_W + "p")
                ET.SubElement(ET.SubElement(spacer, _W + "pPr"), _W + "spacing",
                              {_W + "before": "0", _W + "after": "0", _W + "line": "60", _W + "lineRule": "exact"})
                insert(spacer)
    return first_cells


def _apply(body, blocks, edits, styles):
    _reorder(blocks, edits)
    added = sum(e["rows"] * e["cols"] if e.get("kind") == "table" else 1
                for e in edits if e["id"].startswith("new:"))
    if len(blocks) + added > _MAX_BLOCKS:
        raise ValueError("too many Word paragraphs")
    tails, paragraphs, tables = {}, {}, {}
    budget = 4_000_000  # additional copied run properties across all edits
    for edit in edits:
        key = edit["id"]
        if set(edit) == {"id", "rank"}:
            continue
        if key.startswith("new:"):
            table = edit.get("kind") == "table"
            node = ET.Element(_W + ("tbl" if table else "p"))
            if "after" in edit:
                after = edit["after"]
                if not isinstance(after, str) or after not in blocks:
                    raise ValueError("stale Word anchor")
                anchor = blocks[after].paragraph
                if table and anchor.getparent() is not body:
                    raise ValueError("cannot nest a Word table")
                tails.get(anchor, anchor).addnext(node)
                tails[anchor] = node
            elif (section := body.find(_W + "sectPr")) is not None:
                section.addprevious(node)
            else:
                body.append(node)
            if table:
                tables[node] = edit
                continue
            block = _Block(node, [], {"text": ""})
        elif key in blocks:
            block = blocks[key]
            if block.info["kind"] != "text":
                raise ValueError("Word image is not text")
        else:
            raise ValueError("stale Word paragraph")
        for prop in ("paragraphStyle", "align", "spacing"):
            if prop in edit:
                # The two pieces of a hard page break share a single w:pPr.
                changes = paragraphs.setdefault(block.paragraph, {})
                if changes.setdefault(prop, edit[prop]) != edit[prop]:
                    raise ValueError("conflicting Word paragraph formats")
        text = edit.get("text", block.info["text"]).replace("\r\n", "\n").replace("\r", "\n")
        if len(block.info["text"]) > _MAX_TEXT:
            raise ValueError("paragraph too long")
        changes = {k: edit[k] for k in _STYLE if k in edit and edit[k] != block.info.get(k)}
        if "font" in edit and (edit["font"] != block.info.get("font") or "paragraphStyle" in edit):
            changes["font"] = edit["font"]
        patches = edit.get("inline", [])
        if text == block.info["text"] and not changes and not patches:
            continue
        if not block.nodes:
            # Reuse the template's blank run, but only materialize text on a real edit.
            run = block.paragraph.find(_W + "r")
            if run is None:
                run = ET.SubElement(block.paragraph, _W + "r")
            block.nodes.append(ET.SubElement(run, _W + "t"))
        if text != block.info["text"]:
            _rewrite(block, text)
        if changes or patches:
            budget = _inline(block, text, changes, patches, budget)
    for p, requested in paragraphs.items():
        old = styles.describe(p)
        updates = {k: v for k, v in requested.items() if old.get(k) != v}
        key = _val(p.find(_W + "pPr"), "pStyle")
        if "paragraphStyle" in requested and key and key not in styles.defs:
            updates["paragraphStyle"] = requested["paragraphStyle"]
        if "paragraphStyle" in updates:
            updates.update(requested)
        if updates:
            _paragraph(p, updates, styles)
    return _finish_tables(body, tables) if tables else {}


def _write(z, main, changes):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as dest:
        dest.comment = z.comment
        for item in z.infolist():
            name = item.filename
            if name == _SOURCE:
                continue
            raw = main if name == _MAIN else changes.pop(name) if name in changes else z.read(item)
            # A script built from an earlier version must never regenerate over a manual edit.
            if _SOURCE in z.NameToInfo and name in (_RELS, _TYPES):
                root = _xml(raw)
                for el in list(root):
                    if name == _RELS:
                        target = posixpath.normpath(posixpath.join("word", el.get("Target", ""))).lstrip("/")
                    else:
                        target = el.get("PartName", "").lstrip("/")
                    if target == _SOURCE:
                        root.remove(el)
                raw = _bytes(root)
            dest.writestr(copy(item), raw)
        for name, content in changes.items():
            dest.writestr(name, content, compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()


def process(data: bytes, edits: list[dict]) -> tuple[bytes, list[dict]]:
    """Return original bytes on inspection and fresh opaque block IDs after a save."""
    if not isinstance(edits, list) or len(edits) > 200:
        raise ValueError("invalid Word edit list")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if len(z.NameToInfo) != len(z.infolist()) or _MAIN not in z.NameToInfo:
                raise ValueError("invalid main document part")
            raw = z.read(_MAIN)
            root = _xml(raw)
            body = root.find(_W + "body")
            if root.tag != _W + "document" or body is None:
                raise ValueError("unsupported Word document")
            styles = _Styles(z, body)
            blocks = _blocks(body, raw, styles)
            if edits:
                before = _bytes(root)
                first_cells = _apply(body, blocks, edits, styles)
                updated = _bytes(root)
                if updated != before or styles.dirty:
                    data = _write(z, updated, styles.updates(z))
                    blocks = _blocks(body, updated, styles)
                    if first_cells:
                        # A one-response focus target, not metadata embedded into the DOCX.
                        for block in blocks.values():
                            if inserted := first_cells.pop(block.paragraph, None):
                                block.info["insertedBy"] = inserted
                        if first_cells:
                            raise ValueError("cannot insert a table inside a protected Word field")
            _thumbnails(z, blocks)
            return data, [b.info for b in blocks.values()]
    except (zipfile.BadZipFile, ET.XMLSyntaxError, KeyError, TypeError, OverflowError) as exc:
        raise ValueError("invalid Word document") from exc
