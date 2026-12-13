"""Reopen the original Office parts after multiple edits around a styled link."""

import io
from zipfile import ZipFile

import pytest
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pptx import Presentation
from pptx.util import Inches

from birds.web import native_slides, native_word

URL = "https://example.invalid/report"


def fixture(kind, repeats):
    phrase = "the annual report "
    words = ["2024 ", phrase * repeats, "the report", " and ", "the annual data", " " + phrase * repeats, "2024"]
    if kind == "docx":
        doc = Document()
        doc.sections[0].header.paragraphs[0].text = "Orion"
        p = doc.add_paragraph()
        for i, word in enumerate(words):
            run = p.add_run(word)
            if i == 2:
                link = OxmlElement("w:hyperlink")
                link.set(qn("r:id"), doc.part.relate_to(URL, RT.HYPERLINK, is_external=True))
                link.append(run._r)
                p._p.append(link)
            if i == 4:
                run.bold = True
    else:
        doc = Presentation()
        slide = doc.slides.add_slide(doc.slide_layouts[6])
        slide.notes_slide.notes_text_frame.text = "Orion"
        p = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(5)).text_frame.paragraphs[0]
        for i, word in enumerate(words):
            run = p.add_run()
            run.text = word
            if i == 2:
                run.hyperlink.address = URL
            if i == 4:
                run.font.bold = True
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue(), "".join(words)


@pytest.mark.parametrize("kind", ["docx", "pptx"])
@pytest.mark.parametrize("repeats", [7, 45, 490])
def test_distant_corrections_keep_the_same_words_linked_and_bold(kind, repeats):
    process = native_word.process if kind == "docx" else native_slides.process
    data, original = fixture(kind, repeats)
    previous, (block,) = process(data, [])
    for year in ("2025", "2030"):
        expected = original.replace("2024", year)
        updated, (block,) = process(previous, [{"id": block["id"], "text": expected}])
        assert block["text"] == expected
        if kind == "docx":
            part = "word/document.xml"
            doc = Document(io.BytesIO(updated))
            p = doc.paragraphs[0]
            assert doc.sections[0].header.paragraphs[0].text == "Orion"
            assert [(link.text, link.address) for link in p.hyperlinks] == [("the report", URL)]
            assert [r.text for r in p.runs if r.bold] == ["the annual data"]
        else:
            part = "ppt/slides/slide1.xml"
            slide, = Presentation(io.BytesIO(updated)).slides
            p = slide.shapes[0].text_frame.paragraphs[0]
            assert slide.notes_slide.notes_text_frame.text == "Orion"
            assert [(r.text, r.hyperlink.address) for r in p.runs if r.hyperlink.address] == [("the report", URL)]
            assert [r.text for r in p.runs if r.font.bold] == ["the annual data"]
        assert p.text == expected
        with ZipFile(io.BytesIO(previous)) as before, ZipFile(io.BytesIO(updated)) as after:
            assert before.namelist() == after.namelist()
            assert [n for n in before.namelist() if before.read(n) != after.read(n)] == [part]
        previous = updated
