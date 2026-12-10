"""One object model of a real office file for the model: a compact, readable outline of a .docx, .pptx or .xlsx with
an id on everything it may change, and edit operations addressed by those ids, validated, applied in place so the
file keeps its own styles, layouts and formulas (docs/CANVAS.md § 21).

    outline(data, name)  ->  {"kind", "text", "items": [{"id", "type", "text", ...}]}
    apply(data, name, ops) -> (new bytes, [what was done or refused])

Ids, stable for a given file:

- .docx: ``p<n>`` a body paragraph (n counts body paragraphs from 1), ``t<k>.r<i>.c<j>`` a table cell (from 1);
- .pptx: ``s<k>.<shape id>`` a shape's text frame on slide k (the shape id is PowerPoint's own), ``s<k>.notes``;
- .xlsx: ``<sheet>!<A1>`` a cell.

Operations (a list, each a dict, checked against ``OP_SCHEMA``): ``{"op": "set_text", "id", "text"}`` (a paragraph,
a cell, a shape, notes: the text of its first run is replaced and its formatting kept, the other runs emptied),
``{"op": "set_value", "id", "value"}`` (a spreadsheet cell: a number, a text, or a formula starting with « = »),
``{"op": "insert_after", "id", "text"}`` (a .docx paragraph: a new paragraph with the same style after it),
``{"op": "delete", "id"}`` (a .docx paragraph). An unknown id or a wrong operation is refused by name, never guessed;
the result must open again or nothing is returned. Pure, no network: the reading side of a file the person attached,
and the writing side the model's operations, in the harness (never code the model wrote)."""

from __future__ import annotations

import copy
import io
import re

MAX_ITEMS = 600
MAX_TEXT = 4000
CELL_RE = re.compile(r"^(?P<sheet>[^!]{1,31})!(?P<cell>[A-Z]{1,3}[1-9][0-9]{0,6})$")
OP_SCHEMA = {
    "type": "array", "maxItems": 200,
    "items": {"type": "object", "additionalProperties": False, "required": ["op", "id"],
              "properties": {"op": {"enum": ["set_text", "set_value", "insert_after", "delete"]},
                             "id": {"type": "string", "maxLength": 80},
                             "text": {"type": "string", "maxLength": MAX_TEXT},
                             "value": {"type": ["string", "number", "boolean", "null"]}}},
}  # fmt: skip


def kind_of(name: str) -> str | None:
    ext = (name or "").lower().rsplit(".", 1)[-1]
    return ext if ext in ("docx", "pptx", "xlsx") else None


def _short(text: str, n: int = 160) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


# ------------------------------------------------------------------ reading


def _docx_items(data: bytes) -> list[dict]:
    from docx import Document

    d = Document(io.BytesIO(data))
    items = [{"id": f"p{n}", "type": "paragraph", "style": p.style.name if p.style is not None else "",
              "text": p.text} for n, p in enumerate(d.paragraphs, 1)]  # fmt: skip
    for k, t in enumerate(d.tables, 1):
        for i, row in enumerate(t.rows, 1):
            for j, c in enumerate(row.cells, 1):
                items.append({"id": f"t{k}.r{i}.c{j}", "type": "cell", "text": c.text})
    return items


def _pptx_items(data: bytes) -> list[dict]:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    items = []
    for k, s in enumerate(prs.slides, 1):
        items.append({"id": f"s{k}", "type": "slide", "layout": s.slide_layout.name, "text": ""})
        for sh in s.shapes:
            if sh.has_text_frame:
                kind = "title" if sh.is_placeholder and "title" in str(sh.placeholder_format.type).lower() else "text"
                items.append({"id": f"s{k}.{sh.shape_id}", "type": kind, "name": sh.name, "text": sh.text_frame.text})
            elif getattr(sh, "has_table", False) and sh.has_table:
                items.append({"id": f"s{k}.{sh.shape_id}", "type": "table", "name": sh.name,
                              "text": " | ".join(c.text for c in sh.table.rows[0].cells)})  # fmt: skip
            elif sh.shape_type is not None and "PICTURE" in str(sh.shape_type):
                items.append({"id": f"s{k}.{sh.shape_id}", "type": "picture", "name": sh.name, "text": ""})
        # always listed, even empty: « écris dans les notes » needs an id to write to (live 10/12/2026)
        notes = s.notes_slide.notes_text_frame.text if s.has_notes_slide else ""
        items.append({"id": f"s{k}.notes", "type": "notes", "text": notes})
    return items


def _xlsx_items(data: bytes) -> list[dict]:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data))  # formulas as written, never their cached values
    items = []
    for ws in wb.worksheets:
        items.append({"id": f"{ws.title}!", "type": "sheet", "text": "", "range": ws.dimensions})
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None:
                    items.append({"id": f"{ws.title}!{c.coordinate}", "type": "formula" if str(c.value).startswith("=")
                                  else "cell", "text": str(c.value)})  # fmt: skip
    return items


def outline(data: bytes, name: str) -> dict:
    """The file as the model reads it: one line per item, its id first. Raises ValueError on an unreadable file."""
    kind = kind_of(name)
    if kind is None:
        raise ValueError("not a .docx, .pptx or .xlsx file")
    try:
        items = {"docx": _docx_items, "pptx": _pptx_items, "xlsx": _xlsx_items}[kind](data)
    except Exception as exc:  # noqa: BLE001 - a broken file is said so, never half read
        raise ValueError(f"unreadable {kind} file: {type(exc).__name__}") from exc
    cut = len(items) > MAX_ITEMS
    items = items[:MAX_ITEMS]
    lines = []
    for it in items:
        extra = it.get("style") or it.get("layout") or it.get("range") or it.get("name") or ""
        if it["type"] in ("slide", "sheet"):
            lines.append(f"[{it['id']}] {it['type']} {extra}".rstrip())
        elif it["type"] == "paragraph" and not it["text"].strip():
            continue  # an empty paragraph: spacing, nothing to read
        elif it["type"] == "notes" and not it["text"].strip():
            lines.append(f"[{it['id']}] notes: (vides)")
        else:
            lines.append(f"[{it['id']}] {it['type']}{f' ({extra})' if extra else ''}: {_short(it['text'])}")
    if cut:
        lines.append(f"… ({MAX_ITEMS} first items)")
    return {"kind": kind, "text": "\n".join(lines), "items": items}


# ------------------------------------------------------------------ writing


def _set_runs(paragraphs, text: str) -> None:
    """The text of a frame or cell replaced, the formatting of its first run kept (others emptied)."""
    paras = list(paragraphs)
    first = paras[0]
    runs = list(first.runs)
    if runs:
        runs[0].text = text
        for r in runs[1:]:
            r.text = ""
    else:
        first.add_run(text)
    for p in paras[1:]:
        for r in p.runs:
            r.text = ""


def check_ops(ops) -> list[str]:
    """Why these operations are malformed ([] = they are well formed); ids are checked against the file by apply."""
    if not isinstance(ops, list) or len(ops) > OP_SCHEMA["maxItems"]:
        return ["operations must be a list of at most 200"]
    bad = []
    allowed = set(OP_SCHEMA["items"]["properties"])
    for i, op in enumerate(ops):
        if not isinstance(op, dict) or op.get("op") not in OP_SCHEMA["items"]["properties"]["op"]["enum"]:
            bad.append(f"operation {i + 1}: unknown op")
        elif not isinstance(op.get("id"), str) or set(op) - allowed:
            bad.append(f"operation {i + 1}: an id and only op / id / text / value")
        elif op["op"] in ("set_text", "insert_after") and not isinstance(op.get("text"), str):
            bad.append(f"operation {i + 1}: {op['op']} needs a text")
        elif isinstance(op.get("text"), str) and len(op["text"]) > MAX_TEXT:
            bad.append(f"operation {i + 1}: text longer than {MAX_TEXT}")
    return bad


def _apply_docx(data: bytes, ops: list[dict], log: list[str]) -> bytes:
    from docx import Document

    d = Document(io.BytesIO(data))
    paras = list(d.paragraphs)  # ids refer to the file as read, whatever is inserted or deleted meanwhile
    for op in ops:
        m = re.fullmatch(r"p(\d+)", op["id"])
        c = re.fullmatch(r"t(\d+)\.r(\d+)\.c(\d+)", op["id"])
        if m and 1 <= int(m.group(1)) <= len(paras):
            p = paras[int(m.group(1)) - 1]
            if op["op"] == "set_text":
                _set_runs([p], op["text"])
            elif op["op"] == "insert_after":
                new = copy.deepcopy(p._p)
                p._p.addnext(new)
                from docx.text.paragraph import Paragraph

                _set_runs([Paragraph(new, p._parent)], op["text"])
            elif op["op"] == "delete":
                p._p.getparent().remove(p._p)
            else:
                log.append(f"refused {op['op']} on {op['id']}: not for a paragraph")
                continue
            log.append(f"{op['op']} {op['id']}")
        elif c and op["op"] == "set_text":
            try:
                cell = d.tables[int(c.group(1)) - 1].rows[int(c.group(2)) - 1].cells[int(c.group(3)) - 1]
            except IndexError:
                log.append(f"refused: no {op['id']} in this file")
                continue
            _set_runs(cell.paragraphs, op["text"])
            log.append(f"set_text {op['id']}")
        else:
            log.append(f"refused {op['op']} on {op['id']}: no such item in this file")
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def _apply_pptx(data: bytes, ops: list[dict], log: list[str]) -> bytes:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    slides = list(prs.slides)
    for op in ops:
        m = re.fullmatch(r"s(\d+)\.(\d+|notes)", op["id"])
        if not m or op["op"] != "set_text" or not 1 <= int(m.group(1)) <= len(slides):
            log.append(f"refused {op['op']} on {op['id']}: no such text in this file")
            continue
        s = slides[int(m.group(1)) - 1]
        if m.group(2) == "notes":
            _set_runs(s.notes_slide.notes_text_frame.paragraphs, op["text"])
        else:
            sh = next((x for x in s.shapes if x.shape_id == int(m.group(2)) and x.has_text_frame), None)
            if sh is None:
                log.append(f"refused set_text on {op['id']}: no text frame with this id")
                continue
            _set_runs(sh.text_frame.paragraphs, op["text"])
        log.append(f"set_text {op['id']}")
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _apply_xlsx(data: bytes, ops: list[dict], log: list[str]) -> bytes:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data))
    for op in ops:
        m = CELL_RE.match(op["id"])
        if not m or m.group("sheet") not in wb.sheetnames or op["op"] not in ("set_value", "set_text"):
            log.append(f"refused {op['op']} on {op['id']}: no such cell in this file")
            continue
        value = op.get("value") if op["op"] == "set_value" else op.get("text")
        if isinstance(value, str) and len(value) > MAX_TEXT:
            log.append(f"refused {op['id']}: value too long")
            continue
        wb[m.group("sheet")][m.group("cell")].value = value  # its number format, font and fill stay
        log.append(f"{op['op']} {op['id']}")
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def apply(data: bytes, name: str, ops) -> tuple[bytes | None, list[str]]:
    """The file with ``ops`` applied (None and the reasons when the operations are malformed or the result does not
    open again). Every refused operation is named in the log; the others are applied."""
    kind = kind_of(name)
    if kind is None:
        return None, ["not a .docx, .pptx or .xlsx file"]
    bad = check_ops(ops)
    if bad:
        return None, bad
    log: list[str] = []
    try:
        out = {"docx": _apply_docx, "pptx": _apply_pptx, "xlsx": _apply_xlsx}[kind](data, ops, log)
        outline(out, name)  # the result must open again: else nothing is given back
    except Exception as exc:  # noqa: BLE001
        return None, log + [f"the edited file does not open: {type(exc).__name__}"]
    return out, log
