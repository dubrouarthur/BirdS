"""Deck exports match the preview (review of 2 December 2026): charts drawn once in the deck's .docx with their
source, nothing silently cut from the .pptx (rows, steps, code lines, long titles), the text beside a table kept,
the cover title positioned for the background, the night theme's table, code panel and pills."""

from __future__ import annotations

import io
import re
import zipfile

import pytest

from birds.canvas import deck_pptx, dsl, export, images

W, H = deck_pptx.W, deck_pptx.H


def _deck(theme: str = "corporate") -> dict:
    rows = [["Année", "Valeur"]] + [[str(2010 + k), f"{k} k€"] for k in range(15)]
    doc = {"v": 1, "kind": "deck", "title": "Stratégie régionale", "subtitle": "Comité de pilotage", "theme": theme,
           "lang": "fr", "blocks": [
               {"id": "b1", "title": "Tableau long", "parts": [{"t": "table", "rows": rows},
                                                               {"t": "text", "text": "Lecture : euros courants."}]},
               {"id": "b2", "title": "Calendrier", "parts": [{"t": "timeline", "items": [
                   {"when": str(2025 + k), "what": f"étape {k}"} for k in range(10)]}]},
               {"id": "b3", "title": "Code long", "parts": [{"t": "code", "lang": "python",
                                                             "text": "\n".join(f"print({k})" for k in range(34))}]},
               {"id": "b4", "title": "Évolution", "parts": [{"t": "chart", "type": "line", "unit": "kt",
                                                             "source": "Citepa 2024", "columns": ["Année", "kt"],
                                                             "rows": [["2019", 120], ["2020", 98], ["2021", 105]]}]},
               {"id": "b5", "title": "Plan d'électrification des lignes de bus régionales, rénovation énergétique des "
                                     "écoles, création de réseaux de chaleur urbains et accompagnement des ménages "
                                     "modestes dans la transition", "parts": [{"t": "list", "items": ["a", "b"]}]},
               {"id": "b6", "title": "Un chiffre", "parts": [{"t": "kpi", "items": [
                   {"value": "92 %", "label": "satisfaits", "delta": "+6 pts"}]}]},
           ]}  # fmt: skip
    return dsl.validate(doc)


def _prs(doc):
    from pptx import Presentation

    data, _, _ = export.export(doc, "pptx", {})
    return Presentation(io.BytesIO(data))


def _texts(slide) -> str:
    return "\n".join(sh.text_frame.text for sh in slide.shapes if sh.has_text_frame).replace("\u00a0", " ").replace("\u202f", " ")


def _table(slide):
    return next(sh.table for sh in slide.shapes if sh.has_table)


def test_pptx_keeps_rows_steps_and_lines_or_says_where_they_went():
    prs = _prs(_deck())
    slides = list(prs.slides)
    tbl = _table(slides[1])
    assert len(tbl.rows) == 16 and tbl.cell(15, 0).text == "2024"  # every row the preview shows
    assert "Lecture : euros courants." in _texts(slides[1])  # the text beside the table, never hidden
    tl = _texts(slides[2])
    assert "2032" in tl and "+2 étapes dans les notes de l'orateur" in tl
    assert "2034" in slides[2].notes_slide.notes_text_frame.text
    code = _texts(slides[3])
    assert "print(29)" in code and "+4 lignes" in code
    assert "print(33)" in slides[3].notes_slide.notes_text_frame.text


def test_chart_source_on_the_slide_in_the_notes_and_in_the_docx_caption():
    doc = _deck()
    slide = list(_prs(doc).slides)[4]
    assert "Source : Citepa 2024" in _texts(slide)
    assert "Citepa 2024" in slide.notes_slide.notes_text_frame.text
    data, _, _ = export.export(doc, "docx", {})
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8")
    assert "Citepa 2024" in xml
    assert len(re.findall(r"<a:blip ", xml)) == 1  # the chart once (never again from its table of figures)


def test_long_titles_are_never_cut():
    slides = list(_prs(_deck()).slides)
    title = slides[5].shapes.title.text_frame.text
    assert title.endswith("dans la transition") and "…" not in title


def test_plain_cover_centres_the_words_without_a_generated_date_or_background_shapes():
    s = _prs(_deck()).slides[0]
    t = s.shapes.title
    sub = next(sh for sh in s.shapes if sh.has_text_frame and sh.text_frame.text == "Comité de pilotage")
    assert len(s.shapes) == 2 and t.top + t.height <= sub.top
    assert abs(t.top - (H - sub.top - sub.height)) <= 1


def test_photo_cover_title_sits_low_just_above_the_subtitle(tmp_path):
    from pptx import Presentation

    doc = _deck()
    photo = images.generated("atelier équipe", "g1", "corporate", "fr")
    doc["cover"] = {"media": photo.id}
    path = tmp_path / "photo.pptx"
    deck_pptx.build(path, doc, [photo])
    s = Presentation(path).slides[0]
    t = s.shapes.title
    sub = next(sh for sh in s.shapes if sh.has_text_frame and sh.text_frame.text == "Comité de pilotage")
    assert t.top + t.height <= sub.top and (t.top + t.height) / H > 0.6  # as .cv-cover.has-img


def test_night_theme_table_without_white_grid_code_panel_and_dark_pills():
    slides = list(_prs(_deck("night")).slides)
    tc = _table(slides[1]).cell(1, 0)._tc
    assert all(tc.tcPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}" + side) is not None
               for side in ("lnL", "lnR", "lnT", "lnB"))  # fmt: skip
    xml = "".join(sh._element.xml for sh in slides[3].shapes)
    assert deck_pptx.CODE_BOX["night"] in xml and deck_pptx.CODE_BOX["night"] != deck_pptx.PALETTES["night"]["bg"]
    pill = next(sh for sh in slides[6].shapes if sh.name == "delta")
    assert "E6F5EC" not in pill._element.xml


def test_demo_illustration_label_has_no_seed_pipe():
    m = images.generated("atelier équipe", "g1", "corporate", "fr", seed="")
    assert m.alt == "atelier équipe" and m.title == "atelier équipe"
    other = images.generated("atelier équipe", "g1", "corporate", "fr", seed="m1")
    assert other.alt == "atelier équipe" and other.data != m.data


@pytest.mark.parametrize("note", [True, False])
def test_a_table_too_long_for_its_slide_never_runs_over_the_more_line(note):
    # rows are never drawn shorter than their font allows (LibreOffice: 0.25 in at 9 pt): 27 rows on a slide ran
    # over the footer and hid « +N lignes dans les notes » (seen rendered, 02/12/2026)
    rows = [["Année", "Valeur", "Écart"]] + [[str(2000 + k), f"{k} k€", f"+{k} %"] for k in range(26)]
    parts = [{"t": "table", "rows": rows}] + ([{"t": "text", "text": "Lecture : euros courants."}] if note else [])
    doc = dsl.validate({"v": 1, "kind": "deck", "title": "T", "lang": "fr",
                        "blocks": [{"id": "b1", "title": "Tableau", "parts": parts}]})  # fmt: skip
    s = list(_prs(doc).slides)[1]
    shape = next(sh for sh in s.shapes if sh.has_table)
    more = next(sh for sh in s.shapes if sh.name == "more")
    n = len(shape.table.rows)
    drawn = n * deck_pptx._row_min(n) * 914400  # the height LibreOffice gives it, at least
    assert shape.top + drawn <= more.top
    assert f"+{27 - n} lignes" in more.text_frame.text
    assert str(2000 + n - 1) in s.notes_slide.notes_text_frame.text  # the first row left out is in the notes
