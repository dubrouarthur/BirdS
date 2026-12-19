"""Small Apache-2.0 subset from OSWorld, adapted for offline Office artifacts.

Copyright 2024 XLANG NLP Lab. See LICENSE-OSWorld.
Upstream xlang-ai/OSWorld @ 824274da89357f35f0be3d2dcb5c1f568c0ebf80
desktop_env/evaluators/metrics/slides.py L480–523 and docs.py L125–157, L885–898.
Bird changes: narrow imports, English comments, fail-closed missing paragraphs,
explicit typed wrappers, no OCR or UI dependencies. Applied to new briefs.
"""
from docx import Document
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT


def get_all_text_shapes(slide):
    """Include text boxes inside grouped shapes."""

    def extract_text_shapes(shape):
        results = []

        if hasattr(shape, "text") and hasattr(shape, "text_frame"):
            results.append(shape)

        if hasattr(shape, 'shapes'):
            for sub_shape in shape.shapes:
                results.extend(extract_text_shapes(sub_shape))

        return results

    all_text_shapes = []
    for shape in slide.shapes:
        all_text_shapes.extend(extract_text_shapes(shape))

    return all_text_shapes


def _has_required_bold_text(presentation, rule):
    """Check a paragraph's text and bold runs, including inside groups."""
    index = rule["slide"] - 1
    if not 0 <= index < len(presentation.slides):
        return False

    matched = False
    for paragraph in presentation.slides[index].element.xpath(".//a:p"):
        runs = [(run, run.xpath("string(a:t)")) for run in paragraph.xpath("a:r")]
        if "".join(text for _, text in runs).strip() != rule["text"]:
            continue
        matched = True
        paragraph_bold = paragraph.xpath("a:pPr/a:defRPr/@b")
        if any(
            (run.xpath("a:rPr/@b") or paragraph_bold) not in (["1"], ["true"])
            for run, text in runs
            if text.strip()
        ):
            return False
    return matched


def contains_page_break(docx_file, rules):
    """Count manual page breaks, excluding soft page breaks and section changes."""
    doc = Document(docx_file)
    key = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    count = sum(
        br.get(key + "type") == "page"
        for paragraph in doc.paragraphs
        for run in paragraph.runs
        for br in run.element.iter(key + "br")
    )
    return count > 0 and count == rules["page_break_count"]


def is_first_line_centered(docx_file):
    paragraphs = Document(docx_file).paragraphs
    return bool(paragraphs) and paragraphs[0].paragraph_format.alignment == WD_PARAGRAPH_ALIGNMENT.CENTER
