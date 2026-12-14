"""Conservative translation of native, horizontal PDF text in a fresh Runner session.

Only standard Latin PDF faces with an unambiguous encoding are supported. Refuse an
unknown face, missing glyph or overflow rather than substituting a font, shrinking
the text or flattening the page. A derivative must never inherit a signing widget.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import asdict

from birds.harness import runner
from birds.web.pdf_layout import Page, extract

_ERRORS = {
    21: "unsupported PDF font or glyph",
    22: "translation does not fit its original text area",
    23: "cannot safely remove the PDF signature",
    24: "cannot verify the translated PDF layout",
}
# Executed unchanged, without source bytes, translations, identifiers or filenames
# interpolated into Python. All PDF mutation and rasterisation occurs in the sandbox.
_PROGRAM = r'''
import hashlib, json, sys
from pathlib import Path
from collections import Counter
import pymupdf as pdf
from PIL import Image, ImageChops

def require(test, code=24):
    if not test:
        raise SystemExit(code)

def pixels(page):
    pix = page.get_pixmap(matrix=pdf.Matrix(2, 2), colorspace=pdf.csRGB, annots=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

def region(box):
    return tuple(round(x * 2) + pad for x, pad in zip(box, (-2, -2, 2, 2)))

def art(page):
    return [(kind, tuple(round(v, 2) for v in rect))
            for kind, rect in page.get_bboxlog() if not kind.endswith("text")]

def glyphs(page):
    # The character, its exact position and its typeface identify surviving text.
    for span in page.get_texttrace():
        require(span["type"] == 0 and span["opacity"] == 1 and span["dir"] == (1, 0))
        for code, glyph, (x, y), rect in span["chars"]:
            if chr(code).isspace():
                continue
            require(glyph > 0 and code != 65533)
            yield (chr(code), round(x, 2), round(y, 2), span["font"], round(span["size"], 2))

def inside(char, block):
    _, x, y, _, size = char
    return (block["x0"] - .35 * size <= x < block["x1"] and
            block["y0"] - 1 <= y <= block["y1"] + .35 * size)

def check_rows(chars, block, text):
    selected = [g for g in chars if inside(g, block)]
    require(selected and all(g[3] == block["font"] and abs(g[4] - block["size"]) < .1 for g in selected), 21)
    require("".join(g[0] for g in selected) == "".join(text.split()))
    return Counter(selected)

def lines(block, text, font):
    width, size = block["x1"] - block["x0"], block["size"]
    # Preserve the source baselines, leading, face, alignment and point size. Never
    # truncate, condense, hyphenate automatically or add a line beyond the block.
    rows = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split():
            longer = (line + " " + word).strip()
            if font.text_length(longer, fontsize=size) <= width:
                line = longer
            else:
                require(line and font.text_length(word, fontsize=size) <= width, 22)
                rows.append(line)
                line = word
        require(line, 22)
        rows.append(line)
    require(len(rows) <= block["lines"], 22)
    factor = {"left": 0, "center": .5, "right": 1}[block["align"]]
    for i, line in enumerate(rows):
        # PDFium supplies ink bounds, not a cursor position. Align the actual
        # glyphs, accounting for both side bearings of the new boundary letters.
        left = size * font.glyph_bbox(ord(line[0])).x0
        right = font.text_length(line[:-1], fontsize=size) + size * font.glyph_bbox(ord(line[-1])).x1
        require(0 < right - left <= width, 22)
        x = block["x0"] - left + factor * (width - right + left)
        yield line, x, block["baseline"] + i * block["leading"]

def face(page, block, text):
    name = block["font"]
    matches = [r for r in page.get_fonts() if r[3] == name]
    # Do not silently use a Base 14 lookalike for a subset, embedded face, custom
    # encoding or glyph which would trigger the renderer's fallback.
    require(name in pdf.Base14_fontdict.values() and name not in ("Symbol", "ZapfDingbats"), 21)
    require(len(matches) == 1 and matches[0][1:3] == ("n/a", "Type1")
            and matches[0][5] == "WinAnsiEncoding", 21)
    xref = matches[0][0]
    require(page.parent.xref_get_key(xref, "Encoding") == ("name", "/WinAnsiEncoding"), 21)
    require(all(page.parent.xref_get_key(xref, key)[0] == "null"
                for key in ("Widths", "FontDescriptor", "ToUnicode")), 21)
    font = pdf.Font(name)
    require(all(c == "\n" or font.has_glyph(ord(c), fallback=False) for c in text), 21)
    return font

def erase(page, rows):
    # Thin strips through the body of the original lines, with no background
    # rectangle. Neither photographs nor paths are touched by these redactions.
    for block in rows:
        for i in range(block["lines"]):
            y = block["baseline"] + i * block["leading"] - block["size"] * .35
            page.add_redact_annot((block["x0"], y - .1, block["x1"], y + .1),
                                  fill=False, cross_out=False)
    require(page.apply_redactions(images=0, graphics=0, text=0))

def signature_notice(box, language):
    x0, y0, x1, y1 = box
    text = "Unsigned translation" if language == "en" else "Traduction non signée"
    size = 8
    require(y1 - y0 >= 12 and pdf.Font("helv").text_length(text, fontsize=size) <= x1 - x0, 23)
    return dict(x0=x0, y0=y0, x1=x1, y1=y1, baseline=(y0+y1)/2+3, size=size,
                lines=1, leading=10, font="Helvetica", color=(0,0,0), align="center", value=text)

def box(block):
    return block["x0"], block["y0"], block["x1"], block["y1"]

def edit(original, page, plan, language):
    require(page.rotation == 0 and abs(page.rect.width-plan["width"]) < .1
            and abs(page.rect.height-plan["height"]) < .1)
    if not plan["rows"] and not plan["signatures"]:
        return None
    require(art(page) == art(original) and pixels(page).tobytes() == pixels(original).tobytes())
    chars = list(glyphs(page))
    remaining = Counter(chars)
    rows = plan["rows"]
    for b in rows:
        found = check_rows(chars, b, b["text"])
        require(remaining >= found)
        remaining.subtract(found)
        list(lines(b, b["value"], face(page, b, b["value"])))
    if rows:
        erase(page, rows)
    # No hidden original text, cropped neighbouring characters or lost graphics.
    require(Counter(glyphs(page)) == +remaining and art(page) == art(original))
    blank = pixels(page)
    for rect in plan["signatures"]:
        require(not any(pdf.Rect(rect).intersects(pdf.Rect(r)) for _, r in art(page)), 23)
        notice = signature_notice(rect, language)
        require(not any(inside(c, notice) for c in chars), 23)
        rows.append(notice)
    for b in rows:
        for line, x, y in lines(b, b["value"], pdf.Font(b["font"])):
            # Base14 insert_text accepts byte codes, not Unicode code points.
            # Mapping explicitly avoids a middle dot in place of ’, œ or €.
            encoded = line.encode("cp1252").decode("latin-1")
            ok = page.insert_text((x,y), encoded, fontsize=b["size"], fontname=b["font"],
                                  color=tuple(c/255 for c in b["color"]))
            require(ok == 1, 22)
    return +remaining, hashlib.sha256(blank.tobytes()).digest()

def verify(original, page, plan, state):
    require(not list(page.widgets()) and not page.annot_xrefs() and page.rect == original.rect, 23)
    require(art(page) == art(original))
    shown = pixels(page)
    changes = ImageChops.difference(pixels(original), shown)
    chars = list(glyphs(page))
    if state is None:
        require(changes.getbbox() is None and chars == list(glyphs(original)))
        return
    remaining, background = state
    expected = remaining.copy()
    for b in plan["rows"]:
        expected.update(check_rows(chars, b, b["value"]))
        require(changes.crop(region(box(b))).getbbox() is not None)
        changes.paste((0,0,0), region(box(b)))
    require(Counter(chars) == expected)
    require(changes.getbbox() is None, 22)
    if plan["rows"]:
        # Erase the replacement in the verification copy only. Its background must
        # be pixel-identical, including artwork underneath the words.
        erase(page, plan["rows"])
        blank = pixels(page)
        require(hashlib.sha256(blank.tobytes()).digest() == background)
        delta = ImageChops.difference(blank, shown)
        for b in plan["rows"]:
            require(delta.crop(region(box(b))).getbbox() is not None)

def main():
    data = Path("source.pdf").read_bytes()
    payload = Path("layout.json").read_bytes()
    plan = json.loads(payload)
    original = pdf.open(stream=data, filetype="pdf")
    require(original.is_pdf and not original.is_repaired and not original.needs_pass)
    require(len(original) == len(plan["pages"]))
    result = pdf.open()
    # Copy page content, never the AcroForm, actions, signatures or appearances.
    result.insert_pdf(original, links=False, annots=False, widgets=False)
    label = "Unsigned translation" if plan["language"] == "en" else "Traduction non signée"
    result.set_metadata({"title": label, "producer": "Bird"})
    states = [edit(original[i], result[i], p, plan["language"]) for i,p in enumerate(plan["pages"])]
    output = result.tobytes(garbage=4, deflate=True)
    require(0 < len(output) <= 12000000 and b"/ByteRange" not in output)
    proof = pdf.open(stream=output, filetype="pdf")
    require(len(proof) == len(original) and proof.get_sigflags() < 1 and not proof.is_repaired, 23)
    for i,p in enumerate(plan["pages"]):
        verify(original[i], proof[i], p, states[i])
    Path("translated.pdf").write_bytes(output)
    print(hashlib.sha256(data + payload + output).hexdigest())

try:
    main()
except Exception:
    sys.exit(24)
finally:
    for name in ("source.pdf", "layout.json"):
        Path(name).unlink(missing_ok=True)
'''

_CLEAN = """from pathlib import Path
for name in ("source.pdf", "layout.json", "translated.pdf"):
    Path(name).unlink(missing_ok=True)
"""


def _overlap(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def _plan(data, pages, changes, language):
    if language not in ("fr", "en") or not isinstance(changes, dict) or not changes:
        raise ValueError("invalid translation request")
    if pages != extract(data):
        raise ValueError("PDF layout does not match the source")
    sheets, seen, length = [], set(), 0
    for i, page in enumerate(pages, 1):
        if page.width * page.height > 2_000_000:
            raise ValueError("oversized PDF page")
        rows = []
        for j, block in enumerate(page.blocks, 1):
            key = f"p{i}_b{j}"
            if key not in changes:
                continue
            seen.add(key)
            text = changes[key]
            if (not isinstance(text, str) or not text.strip() or len(text) > 8000
                    or any(not c.isprintable() and c != "\n" for c in text)):
                raise ValueError("invalid translated text")
            if text == block.text:
                continue
            if block.font not in {"Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique",
                                   "Courier", "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique",
                                   "Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic"}:
                raise ValueError(_ERRORS[21])
            try:
                text.encode("cp1252")
            except UnicodeEncodeError:
                raise ValueError(_ERRORS[21]) from None
            if (any(_overlap(block.box, rect) for rect in page.protected)
                    or any(_overlap(block.box, b.box) for b in page.blocks if b is not block)):
                raise ValueError("overlapping or protected PDF block")
            length += len(text)
            rows.append(dict(asdict(block), value=text))
        sheets.append(dict(width=page.width, height=page.height, rows=rows, signatures=page.signatures))
    if seen != changes.keys() or not 1 <= length <= 300_000:
        raise ValueError("invalid PDF translation targets")
    return json.dumps(dict(language=language, pages=sheets), allow_nan=False).encode()


def render(cfg, data: bytes, pages: list[Page], changes: dict[str, str], language: str) -> bytes:
    """Return only the separately rendered and verified unsigned copy, or refuse."""
    payload = _plan(data, pages, changes, language)
    session = secrets.token_hex(20)
    try:
        runner.put_file(cfg, session, "source.pdf", data)
        runner.put_file(cfg, session, "layout.json", payload)
        status = runner.execute(cfg, _PROGRAM, timeout=120.0, session=session)
        if status.get("exit_code") != 0 or status.get("timed_out"):
            raise ValueError(_ERRORS.get(status.get("exit_code"), _ERRORS[24]))
        result = runner.get_file(cfg, session, "translated.pdf")
        if (not result.startswith(b"%PDF-") or len(result) > 12_000_000 or result == data
                or hashlib.sha256(data + payload + result).hexdigest() != str(status.get("stdout", "")).strip()):
            raise ValueError(_ERRORS[24])
        # A second reader independently checks that the returned bytes are still
        # supported, same-size native PDF pages and do not contain a signature.
        verified = extract(result)
        if (len(verified) != len(pages) or any(
                after.signatures or (before.width, before.height) != (after.width, after.height)
                for before, after in zip(pages, verified, strict=True))):
            raise ValueError(_ERRORS[24])
        return result
    finally:
        try:
            runner.execute(cfg, _CLEAN, timeout=5.0, session=session)
        except runner.RunnerError:
            pass  # The unshared session still expires automatically.
