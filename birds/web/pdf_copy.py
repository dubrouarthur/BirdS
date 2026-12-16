"""Recompose a new, visibly unsigned translation. No source font or signing object is reused."""
from __future__ import annotations

import io
import unicodedata
from dataclasses import dataclass, replace
from itertools import pairwise

from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject

from . import pdf_background, pdf_layout, pdf_segments, pdf_type, pdf_verify

_LABELS = {
    "English": ("Translated copy", "Unsigned translation"),
    "French": ("Copie traduite", "Traduction non signée"),
    "German": ("Übersetzte Kopie", "Unsignierte Übersetzung"),
    "Chinese": ("翻译副本", "未签名译本"),
}


@dataclass
class Copy:
    pages: list[pdf_layout.Page]
    layer: bytes
    mapping: dict[str, str]


def _unsigned_page(page):
    """Reserve only the actual notice on the new page. A tall old widget beside a
    heading should not force the heading off centre after the signature is gone.
    """
    if not page.signatures:
        return page
    notices = []
    for left, top, right, bottom in page.signatures:
        if right - left < 42 or bottom - top < 12:
            raise ValueError("no room for unsigned notice")
        inset = max(0, (bottom - top - 26) / 2)
        notices.append((left, top + inset, right, bottom - inset))
    artwork = [box for box in page.protected if box not in page.signatures]
    return replace(page, protected=artwork + notices, signatures=notices)


def prepare(data: bytes, *, plain=False) -> Copy:
    """Preflight every page, including its nontext layer, before asking for translations."""
    if plain:
        from . import pdf_plain_background

        pages = pdf_layout.extract(data, plain=True)
        layer = pdf_plain_background.background(data, pages)
    else:
        pages = pdf_layout.extract(data)
        if not any(page.signatures for page in pages):
            raise ValueError("no signature widget to replace")
        layer = pdf_background.background(data, pages)
    mapping = {}
    clean = []
    for i, original in enumerate(pages, 1):
        # Reject any overlap in the source before freeing the widget margins.
        if original.signatures:
            pdf_segments.blocks(original)
        page = _unsigned_page(original)
        pdf_segments.zones(page)
        clean.append(page)
        for j, b in enumerate(pdf_segments.blocks(page), 1):
            mapping[f"p{i}_b{j}"] = b.text
    return Copy(clean, layer, mapping)


def _width(text, metrics):
    return sum(metrics[c][1] for c in text) / 1000


def _tokens(text, metrics, chinese):
    """Keep Latin and numeric runs intact, allow unspaced Chinese line breaks."""
    for word in text.split():
        start = 0
        if chinese:
            for i, (a, b) in enumerate(pairwise(word), 1):
                if a in "（《〈「『【“‘([«" or b in "。！？；：、，）》〉」』】”’)]».,;:!?%％":
                    continue
                if unicodedata.east_asian_width(a) in "WF" or unicodedata.east_asian_width(b) in "WF":
                    yield word[start:i], _width(word[start:i], metrics), start == 0
                    start = i
        yield word[start:], _width(word[start:], metrics), start == 0


def _wrap(words, space, limit):
    lines, line, used = [], [], 0
    for word, width, spaced in words:
        if width > limit:
            return []
        if line and used + (space if spaced else 0) + width > limit:
            lines.append("".join(line))
            line, used = [], 0
        if line and spaced:
            line.append(" ")
            used += space
        used += width
        line.append(word)
    if line:
        lines.append("".join(line))
    return lines


def _fit(block, box, text, metrics, chinese):
    # Work in ems, then map only the visible outline into the available rectangle.
    left, top, right, bottom = box
    words = list(_tokens(text, metrics, chinese))
    space = _width(" ", metrics)
    anchor = (block.x0 + block.x1) / 2
    shear = .18 if block.italic else 0
    for step in (100, 97, 94, 90, 86, 82, 78, 74, 70):
        size = block.size * step / 100
        if size < min(block.size, 7):
            break
        for scale in (1, .95, .90, .85, .80):
            span = (right - left - .2) / size - shear
            rows = _wrap(words, space, span / scale)
            if not rows or len(rows) > block.lines + 2:
                continue
            bounds = []
            for line in rows:
                glyphs = [metrics[c] for c in line]
                x0 = min(0, glyphs[0][2]) * scale / 1000
                x1 = (_width(line, metrics) + max(0, glyphs[-1][4] - glyphs[-1][1]) / 1000) * scale + shear
                y0 = -max(g[5] for g in glyphs) / 1000
                y1 = -min(g[3] for g in glyphs) / 1000
                bounds.append((x0 * size, y0 * size, x1 * size, y1 * size))
            if any(x1 - x0 > right - left for x0, _, x1, _ in bounds):
                continue
            # Keep baselines whenever possible. Redistribute only within the block,
            # never into the following article or another column.
            leading = min(block.leading, (bottom - top + bounds[0][1] - bounds[-1][3]) / max(1, len(rows) - 1))
            if len(rows) > 1 and leading < size * 1.01:
                continue
            low = max(top - b[1] - i * leading for i, b in enumerate(bounds))
            high = min(bottom - b[3] - i * leading for i, b in enumerate(bounds))
            if low > high + .001:
                continue
            baseline = min(max(block.baseline, low), high)
            placed = []
            for i, (line, (x0, _, x1, _)) in enumerate(zip(rows, bounds, strict=True)):
                x = block.x0
                if block.align == "right":
                    x = block.x1 - x1
                if block.align == "center":
                    x = anchor - (x0 + x1) / 2
                placed.append((line, min(max(x, left - x0), right - x1), baseline + i * leading))
            return size, scale, shear, placed
    raise ValueError("translation exceeds its available space")


def _notice(box, language):
    x0, y0, x1, y1 = box
    label = _LABELS[language][1]
    size = min(8.5, (y1 - y0) * .78)
    baseline = (y0 + y1) / 2 + size * (.30 if x1 - x0 > 80 else -.25)
    return pdf_layout.Block(label, x0, y0, x1, y1, size, True, (61, 72, 92), "center",
                            size * 1.1, baseline, 2, "Carlito-Bold", False)


def _emit(page, block, box, value, chinese):
    text = " ".join(unicodedata.normalize("NFC", value).split())
    bold = block.bold and not chinese
    metrics = pdf_type.face(bold, chinese=chinese)[0]["chars"]
    if not text or len(text) > 8000 or any(c not in metrics or not c.isprintable() for c in text):
        raise ValueError("unsupported glyphs in translated text")
    if block.vertical:
        # A quarter turn in PDF space. Give the fitter a horizontal local frame.
        left, top, right, bottom = box
        box = (page.height - bottom, left, page.height - top, right)
        block = replace(block, x0=page.height - block.y1, x1=page.height - block.y0,
                        y0=block.x0, y1=block.x1)
    size, scale, shear, placed = _fit(block, box, text, metrics, chinese)
    font = "BirdB" if bold else "BirdR"
    rgb = " ".join(f"{n / 255:.5f}" for n in block.color)
    output = []
    for line, x, baseline in placed:
        hexdigits = line.encode("utf-16-be").hex()
        matrix = (f"0 {scale} -1 {shear} {baseline:.4f} {x:.4f}" if block.vertical else
                  f"{scale} 0 {shear} 1 {x:.4f} {page.height - baseline:.4f}")
        output.append(f"BT /{font} {size:.4f} Tf {rgb} rg {matrix} Tm <{hexdigits}> Tj ET\n")
    return text, "".join(output)


def render(data, copy, changes, language, *, check=lambda: None):
    """Produce an independent, searchable PDF. Never release unverified or partially translated bytes."""
    if not changes or changes.keys() - copy.mapping.keys() or language not in _LABELS:
        raise ValueError("invalid translation plan")
    writer = PdfWriter(clone_from=io.BytesIO(copy.layer))
    label = _LABELS[language][1 if any(p.signatures for p in copy.pages) else 0]
    chinese = language == "Chinese"
    writer.add_metadata({"/Title": label, "/Producer": "Bird"})
    plans, used = [], {False: set(), True: set()}
    for i, (page, dest) in enumerate(zip(copy.pages, writer.pages, strict=True), 1):
        check()
        commands, expected = [], []
        pieces = list(zip(pdf_segments.blocks(page), pdf_segments.zones(page), strict=True))
        pieces.extend((_notice(box, language), box) for box in page.signatures)
        for j, (block, box) in enumerate(pieces, 1):
            value = changes.get(f"p{i}_b{j}", block.text)
            text, lines = _emit(page, block, box, value, chinese)
            commands.append(lines)
            expected.append((text, box))
            used[block.bold and not chinese].update(text)
        plans.append(expected)
        # Keep the original drawn artwork but reset its graphics state before drawing the translation.
        artwork = dest.get_contents()
        prior = artwork.get_data() if artwork is not None else b""
        dest[NameObject("/Contents")] = pdf_type.stream(writer, b"q\n" + prior + b"\nQ\n" + "".join(commands).encode())
    fonts = DictionaryObject()
    for bold, chars in used.items():
        if chars:
            fonts[NameObject("/BirdB" if bold else "/BirdR")] = pdf_type.embed(writer, bold, chars, chinese=chinese)
    for dest in writer.pages:
        dest[NameObject("/Resources")][NameObject("/Font")] = fonts
    out = io.BytesIO()
    writer.write(out)
    result = out.getvalue()
    check()
    pdf_verify.verify(data, result, plans)
    return result
