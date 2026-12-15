"""Preview the isolated converter's PDF on workers without Poppler."""
from __future__ import annotations

import io
import math

from birds.canvas.pdf_text import _LOCK


def render(pdf: bytes, *, width: int, limit: int, page: int | None = None, expected: int | None = None):
    """Return (JPEGs, page texts, actual page count). Never guess a slide index."""
    import pypdfium2 as pdfium

    if not pdf.startswith(b"%PDF-") or len(pdf) > 24_000_000 or not 1 <= width <= 1920 or not 1 <= limit <= 60:
        raise ValueError("invalid Office preview")
    images, texts, size = [], [], 0
    with _LOCK, pdfium.PdfDocument(pdf) as doc:
        count = len(doc)
        if count < 1 or (expected is not None and count != expected):
            raise ValueError("Office page count mismatch")
        if page is not None and not 1 <= page <= count:
            raise ValueError("Office page outside document")
        for i in ([page - 1] if page is not None else range(min(count, limit))):
            current = doc[i]
            try:
                w, h = current.get_size()
                if not all(math.isfinite(v) and v > 0 for v in (w, h)):
                    raise ValueError("invalid Office page size")
                pixels = current.render(scale=min(width / w, 2400 / h))
                try:
                    output = io.BytesIO()
                    pixels.to_pil().convert("RGB").save(output, "JPEG", quality=82)
                    size += output.tell()
                    if size > 16_000_000:
                        raise ValueError("Office preview too large")
                    images.append(output.getvalue())
                finally:
                    pixels.close()
                text = current.get_textpage()
                try:
                    n = min(8000, text.count_chars())
                    texts.append(text.get_text_range(0, n).replace("\r\n", "\n") if n else "")
                finally:
                    text.close()
            finally:
                current.close()
    return images, texts, count
