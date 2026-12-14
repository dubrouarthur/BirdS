"""Reopen translated presentations and check which words actually carry each style."""

import base64
import io

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Inches, Pt

from birds.canvas import pptx_text
from tests import test_office_backend
from tests.test_pptx_text import _deck as _sales_deck
from tests.test_translate_turn import request_file

backend_fixture = test_office_backend.backend


def _deck(*parts, width=9, height=2, line=28, sizes=None):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    frame = slide.shapes.add_textbox(Inches(.5), Inches(1), Inches(width), Inches(height)).text_frame
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = True
    p = frame.paragraphs[0]
    p.line_spacing = Pt(line)
    for i, part in enumerate(parts):
        run = p.add_run()
        run.text = part
        run.font.name = "Arial"
        run.font.size = Pt(sizes[i] if sizes else 20)
        run.font.bold = i % 2 == 1
        run.font.color.rgb = RGBColor.from_string("245CE0" if i % 2 else "102354")
    stream = io.BytesIO()
    prs.save(stream)
    return stream.getvalue()


def _runs(data):
    return Presentation(io.BytesIO(data)).slides[0].shapes[0].text_frame.paragraphs[0].runs


@pytest.mark.parametrize(("parts", "translation"), [
    (("La baisse de ", "18 %", " des délais de livraison se confirme."),
     ("Delivery times fell by ", "18%", " again.")),
    (("Le calendrier de consultation est fixé par l’article ", "56Γ", " du Code du travail."),
     ("Article ", "56Γ", " of the Labour Code sets the consultation timetable.")),
    (("Avec ", "BirdCloud", ", les équipes travaillent sur un dossier partagé."),
     ("The teams work on a shared file with ", "BirdCloud", ".")),
    (("Nous avons engagé ", "1 250 €", " pour former les équipes en région."),
     ("Training for regional teams cost ", "1 250 €", " this quarter.")),
])
def test_translation_and_return_keep_emphasis_on_the_moved_figure_or_name(parts, translation):
    source = _deck(*parts)
    styles = [r._r.rPr.xml for r in _runs(source)]
    data = source
    for expected in (translation, parts):
        data = pptx_text.replace_text(data, {"s1.p1": "".join(expected)})
        runs = _runs(data)
        assert tuple(r.text for r in runs) == expected
        assert [r._r.rPr.xml for r in runs] == styles
        assert runs[1].font.bold and str(runs[1].font.color.rgb) == "245CE0"


def test_chat_followup_preserves_both_highlights_in_the_delivered_presentation(backend_fixture, monkeypatch):
    parts = ("Avec ", "BirdCloud", ", les délais ont baissé de ", "18 %", " au dernier trimestre.")
    target = ("Last quarter, teams using ", "BirdCloud", " cut delivery times by ", "18 %", ".")
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis-la en anglais.", "Bilan.pptx", _deck(*parts),
        lambda batch: dict.fromkeys(batch, "".join(target)), previous=True,
    )
    (call,) = calls
    assert list(call.values()) == ["".join(parts)]
    (attachment,) = result["files"]
    runs = _runs(base64.b64decode(attachment["data"]))
    assert tuple(r.text for r in runs) == target
    assert [r.text for r in runs if r.font.bold] == ["BirdCloud", "18 %"]


def test_emptied_lead_in_keeps_its_size_without_blocking_a_one_line_title_fit():
    source = _deck("Art. ", "56Γ", " sur les délais", width=5.35, height=.8, line=40, sizes=(12, 32, 28))
    review = set()
    changes = {"s1.p1": "56Γ sets consultation deadlines"}
    translated = pptx_text.replace_text(source, changes, review_slides=review)
    lead, article, body = _runs(translated)
    # At the original 32/28 pt, LibreOffice pushed "deadlines" outside the fixed title box.
    assert not review
    assert (lead.text, lead.font.size.pt) == ("", 12)
    assert article.text == "56Γ" and article.font.bold and str(article.font.color.rgb) == "245CE0"
    assert body.text == " sets consultation deadlines" and not body.font.bold
    assert (article.font.size.pt, body.font.size.pt) == pytest.approx((29.5, 25.81))
    assert pptx_text.map_text(translated) == changes


def test_identical_markers_stay_local_to_the_cell_chart_title_and_speaker_notes():
    def frames(data):
        slide = data.slides[0]
        return (
            slide.shapes[2].table.cell(0, 1).text_frame,
            slide.shapes[4].chart.chart_title.text_frame,
            slide.notes_slide.notes_text_frame,
        )

    prs = Presentation(io.BytesIO(_sales_deck()))
    for frame in frames(prs):
        frame.clear()
        for part in ("Hausse de ", "18 %", " sur un an"):
            run = frame.paragraphs[0].add_run()
            run.text = part
            run.font.italic = part == "18 %"
    buf = io.BytesIO()
    prs.save(buf)
    source = buf.getvalue()
    changes = {key: "Year-on-year growth of 18%" for key, text in pptx_text.map_text(source).items()
               if text == "Hausse de 18 % sur un an"}
    assert len(changes) == 3
    result = Presentation(io.BytesIO(pptx_text.replace_text(source, changes)))
    for frame in frames(result):
        assert frame.text == "Year-on-year growth of 18%"
        assert [r.text for r in frame.paragraphs[0].runs if r.font.italic] == ["18%"]
    assert result.slides[0].shapes[4].chart.series[0].values == (40, 85)
