"""Secondary analysis of equivalent representations. Always retain the first score."""
from __future__ import annotations

import re

from docx import Document
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE


def equivalents(task, path, raw):
    checks = raw.copy()
    if task == "word-briefing" and "input_counts" in raw:
        lines = []
        for p in Document(path).paragraphs:
            if p._p.xpath('.//w:br[@w:type="page"]'):
                break
            lines.append(p.text.casefold())
        text = " ".join(lines)
        checks["input_counts"] = bool(re.search(r"\b48\s+inscrits\b", text) and
                                      re.search(r"\b36\s+(?:personnes\s+(?:étaient\s+)?)?présente?s\b", text))
    if task == "word-minutes" and raw.get("english_bullets") and not raw["approval_en"]:
        paragraphs = [p.text.strip() for p in Document(path).paragraphs if p.text.strip()]
        after = paragraphs.index("Decisions") + 1 if "Decisions" in paragraphs else len(paragraphs)
        first = paragraphs[after].casefold() if after < len(paragraphs) else ""
        checks["approval_en"] = bool(
            re.search(r"\bl-17\b", first) and re.search(r"\bapproved\b", first)
            and not re.search(r"\b(?:not|never)\s+approved\b", first)
            and re.search(r"\beur\s*4[ ,]?800(?![\d]|[.,]\d)", first))
    if task == "slides-lighthouse" and "night_palette" in raw and not raw["night_palette"]:
        prs = Presentation(path)
        if not prs.slides or not prs.slides[0].shapes:
            return checks
        page = prs.slides[0]
        bg = page.shapes[0]
        if (bg.shape_type == 1 and bg.auto_shape_type == MSO_SHAPE.RECTANGLE and not bg.text.strip()
                and bg.left == bg.top == bg.rotation == 0
                and (bg.width,bg.height) == (prs.slide_width,prs.slide_height)
                and bg._element.xpath("p:spPr/a:solidFill/a:srgbClr/@val") == ["102941"]
                and not bg._element.xpath("p:spPr/a:solidFill/a:srgbClr/*")
                and raw["cover_copy"]):
            title_boxes = [s for s in page.shapes if getattr(s, "text", "").strip()]
            checks["night_palette"] = len(title_boxes)==3 and all(
                set(s._element.xpath(".//a:srgbClr/@val"))=={"FFFFFF"}
                and not s._element.xpath(".//a:srgbClr/*") for s in title_boxes)
    return checks
