"""read_file's readers for the file types that had none (audit 11/12/2026): OpenDocument (.odt, .ods, .odp), .rtf,
.epub, .eml and a .zip's listing. Standard library and lxml only (already installed): no new dependency.

Before, read_file answered « unsupported file type » for all of them (and, with a Bird Runner, sent the model to
the console). Each reader here keeps the guards of the Office readers (birds/harness/tools/files.py): the archive is
checked before anything is unpacked (size, ratio), a member is read up to a byte limit, the text stops at the
reader's cap, and XML is parsed with entities and network access off. Nothing is executed, nothing is written."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

from birds.harness.guard import ToolError

MEMBER_MAX = 20_000_000  # bytes of one archive member read into memory
ZIP_LIST = 400  # entries of a .zip listed
EPUB_PARTS = 400  # chapters of an .epub read
_TEXT_NS = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
_TABLE_NS = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_DRAW_NS = "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
_OFFICE_NS = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"


def _xml(data: bytes):
    from lxml import etree

    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, recover=True)
    return etree.fromstring(data, parser)


def _member(zf: zipfile.ZipFile, name: str) -> bytes:
    info = zf.getinfo(name)
    if info.file_size > MEMBER_MAX:
        raise ToolError("fichier trop volumineux une fois décompressé (file too large once decompressed)")
    return zf.read(name)


def _local(el) -> str:
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def _flat(el) -> str:
    """The text of an OpenDocument paragraph: its text nodes, with tabs, line breaks and repeated spaces."""
    out = [el.text or ""]
    for child in el:
        name = _local(child)
        if name == "tab":
            out.append("\t")
        elif name == "line-break":
            out.append("\n")
        elif name == "s":
            out.append(" " * int(child.get(f"{{{_TEXT_NS}}}c") or 1))
        elif name not in ("note", "annotation"):
            out.append(_flat(child))
        out.append(child.tail or "")
    return "".join(out)


def _odf_lines(root, kind: str):
    body = root.find(f"{{{_OFFICE_NS}}}body")
    if body is None:
        return
    slide = sheet = 0
    for el in body.iter():
        name, ns = _local(el), el.tag.split("}")[0].lstrip("{") if isinstance(el.tag, str) else ""
        if ns == _DRAW_NS and name == "page" and kind == "odp":
            slide += 1
            yield f"[slide {slide}]"
        elif ns == _TABLE_NS and name == "table":
            sheet += 1
            if kind == "ods":
                yield f"[sheet {el.get(f'{{{_TABLE_NS}}}name') or sheet}]"
        elif ns == _TABLE_NS and name == "table-row":
            cells = []
            for c in el:
                if _local(c) not in ("table-cell", "covered-table-cell"):
                    continue
                text = " ".join(_flat(p).strip() for p in c.iter(f"{{{_TEXT_NS}}}p"))
                repeat = min(int(c.get(f"{{{_TABLE_NS}}}number-columns-repeated") or 1), 1 if not text else 50)
                cells += [text] * repeat
            while cells and not cells[-1]:
                cells.pop()
            if cells:
                yield " | ".join(cells)
        elif ns == _TEXT_NS and name in ("p", "h"):
            if any(_local(a) == "table-cell" for a in el.iterancestors()):
                continue  # already given with its row
            text = _flat(el).strip()
            if text:
                level = el.get(f"{{{_TEXT_NS}}}outline-level") if name == "h" else None
                bullet = any(_local(a) == "list-item" for a in el.iterancestors())
                yield ("#" * min(int(level or 1), 6) + " " if name == "h" else "- " if bullet else "") + text


def _odf(p: Path, cap: int | None = None) -> str:
    from birds.harness.tools.files import TEXT_CAP, _capped, _check_zip

    _check_zip(p)
    try:
        with zipfile.ZipFile(p) as zf:
            root = _xml(_member(zf, "content.xml"))
    except KeyError:
        raise ToolError(f"this {p.suffix} file has no content (not an OpenDocument file)") from None
    return _capped(_odf_lines(root, p.suffix.lower().lstrip(".")), cap or TEXT_CAP)


# ---------------------------------------------------------------- .rtf

_RTF_SKIP = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "header", "footer", "headerl", "headerr",
             "footerl", "footerr", "themedata", "colorschememapping", "latentstyles", "datastore", "generator",
             "listtable", "listoverridetable", "rsidtbl", "xmlnstbl", "mmathPr", "fldinst", "filetbl", "revtbl",
             "pgdsctbl", "private", "wgrffmtfilter", "panose", "falt", "bkmkstart", "bkmkend", "shpinst", "nonshppict"}
_RTF_CHARS = {"par": "\n", "sect": "\n\n", "page": "\n\n", "line": "\n", "tab": "\t", "emdash": "—", "endash": "–",
              "emspace": " ", "enspace": " ", "qmspace": " ", "bullet": "•", "lquote": "‘", "rquote": "’",
              "ldblquote": "“", "rdblquote": "”", "cell": " | ", "row": "\n", "~": " ", "_": "-", "-": ""}
_RTF_TOKEN = re.compile(r"\\([a-zA-Z]{1,32})(-?\d{1,10})?[ ]?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|[\r\n]+|(.)",
                        re.S)


def rtf_text(data: str, cap: int = 200_000) -> str:
    """The plain text of an RTF document (the usual small reader: groups, destinations skipped, \\uN and \\'hh
    characters; code page 1252 unless the file says otherwise). Formatting is dropped."""
    stack: list[tuple[int, bool]] = []
    skip, ucskip, pending = False, 1, 0
    codepage = "cp1252"
    m = re.search(r"\\ansicpg(\d{3,5})", data[:2000])
    if m:
        codepage = f"cp{m.group(1)}"
    out: list[str] = []
    size = 0
    raw = bytearray()

    def flush():
        nonlocal size
        if raw:
            try:
                text = raw.decode(codepage, "replace")
            except LookupError:
                text = raw.decode("cp1252", "replace")
            raw.clear()
            out.append(text)
            size += len(text)

    for m in _RTF_TOKEN.finditer(data):
        word, arg, hexa, sym, brace, char = m.groups()
        if size > cap:
            break
        if brace:
            flush()
            pending = 0
            if brace == "{":
                stack.append((ucskip, skip))
            elif stack:
                ucskip, skip = stack.pop()
        elif sym:
            flush()
            if sym == "*":
                skip = True
            elif not skip:
                out.append(_RTF_CHARS.get(sym, sym if sym in "\\{}" else ""))
        elif word:
            flush()
            pending = 0
            if word in _RTF_SKIP:
                skip = True
            elif skip:
                continue
            elif word in _RTF_CHARS:
                out.append(_RTF_CHARS[word])
            elif word == "uc" and arg:
                ucskip = int(arg)
            elif word == "u" and arg:
                n = int(arg)
                out.append(chr(n + 65536 if n < 0 else n))
                pending = ucskip
        elif hexa:
            if pending:
                pending -= 1
            elif not skip:
                raw.append(int(hexa, 16))
        elif char:
            if pending:
                pending -= 1
            elif not skip:
                flush()
                out.append(char)
                size += 1
    flush()
    text = "".join(out)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", text)).strip()


def _rtf(p: Path, cap: int | None = None) -> str:
    from birds.harness.tools.files import TEXT_CAP

    data = p.read_bytes()
    if not data.lstrip().startswith(b"{\\rtf"):
        raise ToolError("this .rtf file is damaged or is not a real RTF file")
    return rtf_text(data.decode("latin-1"), cap or TEXT_CAP)[: cap or TEXT_CAP]


# ---------------------------------------------------------------- .epub


def _html_text(data: bytes) -> str:
    from html.parser import HTMLParser

    class Reader(HTMLParser):
        BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "blockquote", "title"}

        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.out: list[str] = []
            self.hidden = 0

        def handle_starttag(self, tag, attrs):
            if tag in ("script", "style", "head"):
                self.hidden += 1
            elif tag in self.BLOCK:
                self.out.append("\n" + ("#" * int(tag[1]) + " " if len(tag) == 2 and tag[0] == "h" else
                                        "- " if tag == "li" else ""))  # fmt: skip

        def handle_endtag(self, tag):
            if tag in ("script", "style", "head"):
                self.hidden = max(0, self.hidden - 1)
            elif tag in self.BLOCK:
                self.out.append("\n")

        def handle_data(self, data):
            if not self.hidden:
                self.out.append(data)

    from birds.harness.textcodec import decode_bytes

    r = Reader()
    r.feed(decode_bytes(data)[0])
    text = "".join(r.out)
    return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t\r\f\v]+", " ", text)).strip()


def _epub(p: Path, cap: int | None = None) -> str:
    from birds.harness.tools.files import TEXT_CAP, _check_zip

    cap = cap or TEXT_CAP
    _check_zip(p)
    with zipfile.ZipFile(p) as zf:
        names = zf.namelist()
        order: list[str] = []
        try:  # the reading order: container.xml -> the package (.opf) -> its spine
            container = _xml(_member(zf, "META-INF/container.xml"))
            opf = next(el.get("full-path") for el in container.iter() if _local(el) == "rootfile")
            pkg = _xml(_member(zf, opf))
            base = opf.rsplit("/", 1)[0] + "/" if "/" in opf else ""
            items = {el.get("id"): el.get("href") for el in pkg.iter() if _local(el) == "item"}
            order = [base + items[el.get("idref")] for el in pkg.iter()
                     if _local(el) == "itemref" and el.get("idref") in items]  # fmt: skip
        except (KeyError, StopIteration, TypeError, ValueError):
            order = []
        order = [n for n in order if n in names] or sorted(n for n in names if n.lower().endswith((".xhtml", ".html",
                                                                                                   ".htm")))  # fmt: skip
        parts, size = [], 0
        for i, name in enumerate(order[:EPUB_PARTS], 1):
            text = _html_text(_member(zf, name))
            if not text:
                continue
            parts.append(f"[chapter {i}]\n{text}")
            size += len(text)
            if size > cap:
                parts.append(f"… (tronqué après {i} chapitres sur {len(order)} / truncated after {i} chapters of "
                             f"{len(order)})")
                break
    return "\n\n".join(parts)[: cap + 200]


# ---------------------------------------------------------------- .eml


def _eml(p: Path, cap: int | None = None) -> str:
    import email
    from email import policy

    from birds.harness.tools.files import TEXT_CAP

    msg = email.message_from_bytes(p.read_bytes(), policy=policy.default)
    lines = [f"{h}: {msg[h]}" for h in ("From", "To", "Cc", "Date", "Subject") if msg[h]]
    body = msg.get_body(preferencelist=("plain", "html"))
    text = ""
    if body is not None:
        try:
            text = body.get_content()
        except (LookupError, ValueError):
            text = (body.get_payload(decode=True) or b"").decode("utf-8", "replace")
        if body.get_content_type() == "text/html":
            text = _html_text(text.encode("utf-8"))
    files = [f"{part.get_filename()} ({part.get_content_type()})" for part in msg.iter_attachments()
             if part.get_filename()]  # fmt: skip
    if files:
        lines.append("Attachments (not read): " + ", ".join(files[:40]))
    return ("\n".join(lines) + "\n\n" + text.strip())[: cap or TEXT_CAP]


# ---------------------------------------------------------------- .zip (a listing: nothing is unpacked)


def _zip(p: Path, cap: int | None = None) -> str:
    try:
        with zipfile.ZipFile(p) as zf:
            infos = zf.infolist()
    except (zipfile.BadZipFile, OSError):
        raise ToolError("this .zip file is damaged or is not a real archive") from None
    total = sum(i.file_size for i in infos)
    files = [i for i in infos if not i.is_dir()]
    lines = [f"Archive: {len(files)} file(s), {total} bytes once unpacked. Listing only: the files inside are not "
             "read here."]  # fmt: skip
    for i in files[:ZIP_LIST]:
        lines.append(f"{i.filename} ({i.file_size} bytes)")
    if len(files) > ZIP_LIST:
        lines.append(f"… ({len(files) - ZIP_LIST} more)")
    return "\n".join(lines)


READERS = {".odt": _odf, ".ods": _odf, ".odp": _odf, ".rtf": _rtf, ".epub": _epub, ".eml": _eml, ".zip": _zip}
# code and text files read as text (decoded like every text file): the ones read_file refused before
MORE_TEXT = {".jsx", ".tsx", ".vue", ".java", ".c", ".h", ".cpp", ".hpp", ".cs", ".go", ".rs", ".rb", ".php", ".kt",
             ".swift", ".r", ".lua", ".pl", ".scala", ".toml", ".ini", ".cfg", ".conf", ".rst", ".tex", ".bat",
             ".ps1", ".ipynb", ".srt", ".vtt", ".ics", ".vcf", ".geojson", ".jsonl", ".ndjson", ".diff", ".patch",
             ".dockerfile", ".gradle", ".properties", ".bib"}  # fmt: skip
