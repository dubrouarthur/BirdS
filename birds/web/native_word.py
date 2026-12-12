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
import zipfile
from copy import copy
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from urllib.parse import unquote

from lxml import etree as ET
from PIL import Image, ImageOps

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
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
_STYLE = {"bold": "b", "italic": "i", "size": "sz", "color": "color"}
_ORDER = {(_W + name): i for i, name in enumerate(
    "rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint noProof "
    "snapToGrid vanish webHidden color spacing w kern position sz szCs".split())}
_BREAKS = {_W + "tab": "\t", _W + "br": "\n", _W + "cr": "\n"}
_SKIP = {_W + n for n in ("sdt", "ins", "del", "moveFrom", "moveTo", "txbxContent", "fldSimple")}
_MAX_TEXT = 20_000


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
            elif key == "size" and re.fullmatch(r"[0-9]{1,3}", value) and 2 <= int(value) <= 800:
                style[key] = int(value) / 2
            elif key == "color" and re.fullmatch("[0-9a-fA-F]{6}", value):
                style[key] = "#" + value.upper()
    return style


def _style(run, changes):
    props = run.find(_W + "rPr")
    if props is None:
        props = ET.Element(_W + "rPr")
        run.insert(0, props)
    for key, value in changes.items():
        name = _W + _STYLE[key]
        prop = props.find(name)
        if prop is None:
            prop = ET.Element(name)
            # Keep the schema order, in particular before any highlight or underline.
            index = next((i for i, child in enumerate(props) if _ORDER.get(child.tag, 100) > _ORDER[name]), len(props))
            props.insert(index, prop)
        if key == "color":
            for theme in ("themeColor", "themeShade", "themeTint"):
                prop.attrib.pop(_W + theme, None)
            prop.set(_VAL, value[1:].upper())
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


def _blocks(body, raw):
    stamp = hashlib.sha256(raw).hexdigest()[:16]
    blocks, page, fields = {}, 1, 0
    for index, p in enumerate(body.iter(_W + "p")):
        if p.getparent().tag not in (_W + "body", _W + "tc") or any(a.tag in _SKIP for a in p.iterancestors()):
            continue
        if _on(p.find(f"{_W}pPr/{_W}pageBreakBefore")) and index:
            page += 1
        # Leave field instructions and their generated results together, even across paragraphs.
        protected = bool(fields) or any(c.tag in _SKIP for c in p)
        pieces = [[]]
        pictures = [[]]
        for run in p.iter(_W + "r"):
            parent = run.getparent()
            if parent is not p and not (parent.tag == _W + "hyperlink" and parent.getparent() is p):
                continue
            for node in run:
                if node.tag == _W + "fldChar":
                    mode = node.get(_W + "fldCharType")
                    fields = max(0, fields + (mode == "begin") - (mode == "end"))
                    protected = True
                elif node.tag == _W + "instrText":
                    protected = True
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
            empty_cell = p.getparent().tag == _W + "tc" and all(c.tag == _W + "pPr" for c in p)
            if protected or (not nodes and not pictures[part] and not empty_cell):
                continue
            if len(blocks) >= 5000:
                raise ValueError("too many Word paragraphs")
            text = "".join(map(_content, nodes))
            key = f"w{index}-{part}-{stamp}"
            info = {"id": key, "page": page, "kind": "text", "text": text}
            if pictures[part]:
                info["imageCount"] = len(pictures[part])
                if not text.strip():
                    info["kind"] = "image"
            style = p.find(f"{_W}pPr/{_W}pStyle")
            if style is not None and style.get(_VAL):
                info["style"] = style.get(_VAL)[:120]
            block = _Block(p, nodes, info, pictures[part])
            # Show only uniform properties. A mixed paragraph keeps its original runs.
            formats = iter(map(_format, block.runs()))
            common = next(formats, {})
            for fmt in formats:
                common = {k: v for k, v in common.items() if fmt.get(k) == v}
                if not common:
                    break
            info.update(common)
            blocks[key] = block
        section = p.find(f"{_W}pPr/{_W}sectPr")
        if section is not None:
            how = section.find(_W + "type")
            if how is None or how.get(_VAL) in ("nextPage", "evenPage", "oddPage"):
                page += 1
    _move_groups(blocks)
    return blocks


def _set_text(node, text):
    # Native tabs and line breaks stay distinguishable from hard page breaks.
    before = node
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
    node.getparent().remove(node)


def _rewrite(block, text):
    old = block.info["text"]
    parts = [_content(n) for n in block.nodes]
    if len(parts) == 1 or not old:
        _set_text(block.nodes[0], text)
        return
    # Keep every matching character on its own run. Bound the quadratic diff on
    # long paragraphs by matching their unchanged prefix and suffix instead.
    owners = [i for i, s in enumerate(parts) for _ in s]
    if len(old) * len(text) <= 1_000_000:
        matches = SequenceMatcher(None, old, text).get_matching_blocks()
    else:
        end = min(len(old), len(text))
        a = b = 0
        while a < end and old[a] == text[a]:
            a += 1
        while b < end - a and old[-b - 1] == text[-b - 1]:
            b += 1
        matches = [(0, 0, a), (len(old) - b, len(text) - b, b), (len(old), len(text), 0)]
    result = [[] for _ in parts]
    i = j = 0
    for start, at, length in matches:
        if at > j:
            result[owners[min(i, len(old) - 1)]].append(text[j:at])
        for k in range(length):
            result[owners[start + k]].append(old[start + k])
        i, j = start + length, at + length
    for node, previous, chunks in zip(block.nodes, parts, result, strict=True):
        updated = "".join(chunks)
        if updated != previous:
            _set_text(node, updated)


def _validate(edit):
    if not isinstance(edit, dict) or not isinstance(edit.get("id"), str):
        raise ValueError("invalid Word edit")
    new = edit["id"].startswith("new:")
    if len(edit) == 1:
        raise ValueError("empty Word edit")
    if set(edit) - _STYLE.keys() - ({"id", "text", "after"} if new else {"id", "text", "rank"}):
        raise ValueError("unknown Word property")
    if "rank" in edit and type(edit["rank"]) is not int:
        raise ValueError("invalid Word rank")
    text = edit.get("text", "")
    if not isinstance(text, str) or len(text) > _MAX_TEXT or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", text):
        raise ValueError("invalid Word text")
    if new and (not re.fullmatch(r"new:[\w.-]{1,100}", edit["id"]) or not text.strip()):
        raise ValueError("invalid new paragraph")
    if any(type(edit.get(k, False)) is not bool for k in ("bold", "italic")):
        raise ValueError("invalid Word emphasis")
    size = edit.get("size", 12)
    if type(size) not in (int, float) or not 1 <= size <= 400 or size * 2 != int(size * 2):
        raise ValueError("invalid Word size")
    color = edit.get("color", "#000000")
    if not isinstance(color, str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", color):
        raise ValueError("invalid Word color")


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


def _apply(body, blocks, edits):
    _reorder(blocks, edits)
    tails = {}
    for edit in edits:
        key = edit["id"]
        if set(edit) == {"id", "rank"}:
            continue
        if key.startswith("new:"):
            p = ET.Element(_W + "p")
            if "after" in edit:
                after = edit["after"]
                if not isinstance(after, str) or after not in blocks:
                    raise ValueError("stale Word anchor")
                tails.get(after, blocks[after].paragraph).addnext(p)
                tails[after] = p
            elif (section := body.find(_W + "sectPr")) is not None:
                section.addprevious(p)
            else:
                body.append(p)
            block = _Block(p, [], {"text": ""})
        elif key in blocks:
            block = blocks[key]
            if block.info["kind"] != "text":
                raise ValueError("Word image is not text")
        else:
            raise ValueError("stale Word paragraph")
        text = edit.get("text", block.info["text"]).replace("\r\n", "\n").replace("\r", "\n")
        if len(block.info["text"]) > _MAX_TEXT:
            raise ValueError("paragraph too long")
        changes = {k: edit[k] for k in _STYLE if k in edit and edit[k] != block.info.get(k)}
        if text == block.info["text"] and not changes:
            continue
        if not block.nodes:
            block.nodes.append(ET.SubElement(ET.SubElement(block.paragraph, _W + "r"), _W + "t"))
        if changes:
            for run in block.runs():
                if any(c.tag == _W + "br" and c.get(_W + "type") == "page" for c in run):
                    raise ValueError("cannot restyle a run spanning a page break")
                _style(run, changes)
        if text != block.info["text"]:
            _rewrite(block, text)


def _write(z, main):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as dest:
        dest.comment = z.comment
        for item in z.infolist():
            name = item.filename
            if name == _SOURCE:
                continue
            raw = main if name == _MAIN else z.read(item)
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
            blocks = _blocks(body, raw)
            if edits:
                before = _bytes(root)
                _apply(body, blocks, edits)
                updated = _bytes(root)
                if updated != before:
                    data = _write(z, updated)
                    blocks = _blocks(body, updated)
            _thumbnails(z, blocks)
            return data, [b.info for b in blocks.values()]
    except (zipfile.BadZipFile, ET.XMLSyntaxError, KeyError, TypeError, OverflowError) as exc:
        raise ValueError("invalid Word document") from exc
