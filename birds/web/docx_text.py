"""Whole-file translation of Word stories in the chat's preflighted native package.

Only visible text spans are sent for translation. Never send fields, deleted text,
comment bodies, document properties, link destinations or unreferenced parts.
"""

from __future__ import annotations

import io
import posixpath
import re
import zipfile
from copy import copy
from urllib.parse import unquote
from xml.parsers import expat

from lxml import etree as ET

from birds.canvas import office_text, officecode

from . import native_office, native_word

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
_MAIN = "word/document.xml"
_SKIP = {_W + tag for tag in ("del", "moveFrom", "fldSimple", "pPrChange", "rPrChange", "sectPrChange", "sdtPr")}
_NOTES = {_W + kind + "Reference": kind for kind in ("footnote", "endnote")}
_HEADERS = {_W + kind + "Reference": kind for kind in ("header", "footer")}
# Do not move words into or out of a tracked edit when translating a longer label.
_SPANS = {_W + tag for tag in ("p", "hyperlink", "ins", "moveTo", "sdt")}
_BOUNDARY = _SPANS | {_W + tag for tag in (
    "br", "tab", "cr", "sym", "drawing", "object", "fldChar", "instrText", "footnoteReference",
    "endnoteReference", "bookmarkStart", "bookmarkEnd", "noBreakHyphen", "softHyphen", "commentReference",
    "commentRangeStart", "commentRangeEnd", "moveToRangeStart", "moveToRangeEnd",
)}
_INVALID = re.compile(r"[\x00-\x1f\ud800-\udfff\ufffe\uffff]")
_LIMIT = 1_000_000


def _root(raw):
    root = native_word._xml(raw)
    if root.getroottree().docinfo.encoding.lower() not in ("utf-8", "utf8", "us-ascii"):
        raise ValueError("unsupported Word encoding")
    return root


def _header_refs(body, settings):
    # Word keeps disabled cover / even-page headers and footers in the file.
    # They may become active again in a later section that inherits them.
    refs = {kind: set() for kind in _HEADERS.values()}
    inherited = {}
    even = native_word._on(settings.find(_W + "evenAndOddHeaders"))
    for _, section in native_word._sections(body):
        first = section is not None and native_word._on(section.find(_W + "titlePg"))
        for node in section if section is not None else ():
            if node.tag in _HEADERS:
                which = node.get(_W + "type", "default")
                if which not in ("first", "even", "default"):
                    raise ValueError("unsupported Word header type")
                inherited[_HEADERS[node.tag], which] = node.get(_RID)
        for (kind, which), rid in inherited.items():
            if which == "default" or (which == "first" and first) or (which == "even" and even):
                refs[kind].add(rid)
    return refs


def _stories(archive, rels):
    raw = archive.read(_MAIN)
    doc = _root(raw)
    body = doc.find(_W + "body")
    if doc.tag != _W + "document" or body is None:
        raise ValueError("missing Word body")
    # Only follow references encountered by the visible body reader, never an orphan,
    # a reference in a deleted revision, or a copy in the previous section properties.
    _, settings = native_word._related_xml(archive, rels, "settings")
    refs = _header_refs(body, settings)
    refs.update({kind: set() for kind in _NOTES.values()})
    yield "body", _MAIN, raw, doc, [body], refs
    if not any(refs.values()):
        return
    seen = set()
    for rel in rels.iter(_REL):
        kind = rel.get("Type", "").rsplit("/", 1)[-1]
        rid = rel.get("Id")
        note = kind in ("footnotes", "endnotes")
        if note:
            ids = refs[kind[:-1]]
            if not ids:
                continue
        elif kind in ("header", "footer") and rid in refs[kind]:
            refs[kind].remove(rid)
        else:
            continue
        path = posixpath.normpath(posixpath.join("word", unquote(rel.get("Target", "")))).lstrip("/")
        if rel.get("TargetMode", "Internal") != "Internal" or not re.fullmatch(r"word/[^/]+\.xml", path):
            raise ValueError("ambiguous Word relationship")
        if path in seen:
            continue
        seen.add(path)
        raw = archive.read(path)
        root = _root(raw)
        if root.tag != _W + {"header": "hdr", "footer": "ftr"}.get(kind, kind):
            raise ValueError("mismatched Word story")
        nodes = [root]
        if note:
            nodes = [e for e in root.findall(_W + kind[:-1]) if e.get(_W + "id") in ids]
            ids.difference_update(e.get(_W + "id") for e in nodes)
        yield f"{kind}{len(seen)}", path, raw, root, nodes, None
    if any(refs.values()):
        raise ValueError("missing Word story")


def _units(story, hidden, refs):
    # Fields can span several runs and even paragraphs. Neither their instructions
    # nor their cached results are prose. Keep each link separate from its label.
    walk = ET.iterwalk(story, events=("start", "end"))
    # Older editors could write text into a continuation that never renders.
    # Keep the original XML without sending that text for translation.
    continuations = set()
    if story.find(".//" + _W + "vMerge") is not None:
        continuations = {cell for table in story.iter(_W + "tbl")
                         for cell, _, _, _, owner in native_word._cell_grid(table) if owner is not None}
    runs, fields = [], 0
    paragraphs, concealed = [frozenset()], [False]
    for event, node in walk:
        tag = node.tag
        if event == "end":
            if tag == _W + "p":
                paragraphs.pop()
            elif tag == _W + "r":
                concealed.pop()
            if runs and tag in _SPANS:
                yield runs
                runs = []
            continue
        skip = tag in _SKIP or node in continuations or native_word._deleted_table_part(node)
        if tag == _W + "r":
            # A hidden field delimiter still controls whether the next runs are cached field output.
            concealed.append(concealed[-1] or bool(native_word._run_hidden(node, paragraphs[-1], hidden)))
        elif tag == _W + "p":
            style = native_word._val(node.find(_W + "pPr"), "pStyle")
            paragraphs.append(hidden.get(style, frozenset()))
        elif tag == _W + "sdt":
            props = node.find(_W + "sdtPr")
            skip = props is not None and (
                props.find(_W + "dataBinding") is not None
                or native_word._val(props, "lock") in ("contentLocked", "sdtContentLocked")
            )
        if runs and (skip or concealed[-1] or tag in _BOUNDARY):
            yield runs
            runs = []
        if skip:
            walk.skip_subtree()
        elif refs is not None and tag in _NOTES and not fields and not concealed[-1]:
            refs[_NOTES[tag]].add(node.get(_W + "id"))
        elif tag == _W + "fldChar":
            what = node.get(_W + "fldCharType")
            if what == "begin":
                fields += 1
            elif what == "end" and fields:
                fields -= 1
            elif what != "separate" or not fields:
                raise ValueError("unbalanced Word field")
        elif tag == _W + "t" and node.text and not fields and not concealed[-1] and node.getparent().tag == _W + "r":
            runs.append(node)
    if fields:
        raise ValueError("open Word field")
    if runs:
        yield runs


def _process(data, changes):
    if not isinstance(data, bytes) or len(data) > officecode.MAX_FILE:
        raise ValueError("invalid DOCX")
    texts, parts, size = {}, {}, 0
    try:
        native_office._check_package(data, "docx")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            rels = (_root(archive.read(native_word._RELS)) if native_word._RELS in archive.NameToInfo
                    else ET.Element("Relationships"))
            _, styles = native_word._related_xml(archive, rels, "styles")
            hidden = native_word._hidden_styles(styles)
            for prefix, path, raw, root, stories, refs in _stories(archive, rels):
                edits = {}
                for n, story in enumerate(stories, 1):
                    for i, nodes in enumerate(_units(story, hidden, refs), 1):
                        value = "".join(t.text for t in nodes)
                        if not value.strip():
                            continue
                        key = f"{prefix}.{n}.p{i}"
                        texts[key] = value
                        size += len(value)
                        if len(texts) > 20_000 or size > _LIMIT:
                            raise OverflowError
                        if key in changes and changes[key] != value:
                            pieces = office_text.divide_translation(nodes, value, changes[key])
                            edits.update((t, s) for t, s in zip(nodes, pieces, strict=True) if t.text != s)
                if edits:
                    parts[path] = office_text.patch(raw, root, edits)
            if changes.keys() - texts.keys():
                raise ValueError("unknown Word address")
            if not parts:
                return texts, data
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w") as dest:
                dest.comment = archive.comment
                for item in archive.infolist():
                    dest.writestr(copy(item), parts[item.filename] if item.filename in parts else archive.read(item))
            return texts, output.getvalue()
    except (KeyError, OSError, RuntimeError, zipfile.BadZipFile, ET.XMLSyntaxError, expat.ExpatError) as exc:
        raise ValueError("invalid Word package") from exc


def map_text(data: bytes) -> dict[str, str]:
    return _process(data, {})[0]


def replace_text(data: bytes, changes: dict[str, str]) -> bytes:
    if (not isinstance(changes, dict) or len(changes) > 20_000
            or any(not isinstance(k, str) or not isinstance(v, str) or not v.strip() or _INVALID.search(v)
                   for k, v in changes.items()) or sum(map(len, changes.values())) > _LIMIT):
        raise ValueError("invalid Word text changes")
    original, out = _process(data, changes)
    if out is not data and (map_text(out) != original | changes or officecode.validate(out, "docx")):
        raise ValueError("Word verification failed")
    return out
