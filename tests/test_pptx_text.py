"""Translate an existing deck with native content. Compare the package itself, not just extracted strings."""

import io
import re
import zipfile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Inches, Pt

from birds.canvas import pptx_text
from birds.web import native_slides


def _deck():
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    title = slide.shapes.add_textbox(Inches(.6), Inches(.2), Inches(9), Inches(1))
    p = title.text_frame.paragraphs[0]
    for text, bold in [("Résultats ", False), ("annuels", True)]:
        run = p.add_run()
        run.text, run.font.bold, run.font.size = text, bold, Pt(28)
        run.font.name = "Liberation Sans"
    group = slide.shapes.add_group_shape()
    box = group.shapes.add_textbox(Inches(.65), Inches(1.3), Inches(8), Inches(.9))
    p = box.text_frame.paragraphs[0]
    p.add_run().text = "Voir "
    link = p.add_run()
    link.text = "la synthèse"
    link.hyperlink.address = "https://example.invalid/synthese"
    p.add_line_break()
    p.add_run().text = "Chiffres & analyse"
    table = slide.shapes.add_table(2, 2, Inches(.7), Inches(2.6), Inches(3.8), Inches(1.35)).table
    table.cell(0, 0).text = "Trimestre"
    table.cell(0, 1).text = "Ventes"
    table.cell(1, 0).text = "T1"
    table.cell(1, 1).text = "125"
    img = io.BytesIO()
    Image.new("RGB", (240, 120), "#347f78").save(img, "PNG")
    slide.shapes.add_picture(img, Inches(.7), Inches(4.5), Inches(3.8))
    data = CategoryChartData()
    data.categories = ["Janvier", "Février"]
    data.add_series("Chiffre d’affaires", (40, 85))
    chart = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(5), Inches(2.5), Inches(4.5),
                                   Inches(4), data).chart
    chart.has_title = True
    chart.chart_title.text_frame.text = "Ventes mensuelles"
    chart.has_legend = True
    slide.notes_slide.notes_text_frame.text = "Présenter les résultats\nRépondre aux questions"
    second = prs.slides.add_slide(prs.slide_layouts[6])
    second.shapes.add_textbox(Inches(.8), Inches(1), Inches(8), Inches(1)).text = "Ventes"
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _parts(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.testzip() is None
        return {part: archive.read(part) for part in archive.namelist()}


def _package(parts):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for key, raw in parts.items():
            z.writestr(key, raw)
    return buf.getvalue()


TRANSLATED = {"Résultats annuels": "Annual results", "Voir ": "See ", "la synthèse": "the summary",
              "Chiffres & analyse": "Figures & analysis", "Ventes": "Sales", "Trimestre": "Quarter",
              "Ventes mensuelles": "Monthly sales", "Présenter les résultats": "Present the results",
              "Répondre aux questions": "Answer questions"}


def _translated(src):
    units = pptx_text.map_text(src)
    assert set(TRANSLATED) <= set(units.values())
    return {k: TRANSLATED[v] for k, v in units.items() if v in TRANSLATED and k.startswith("s1.")}


def test_real_deck_round_trip_changes_character_data_only():
    data = _deck()
    units = pptx_text.map_text(data)
    assert "Janvier" not in units.values() and "Chiffre d’affaires" not in units.values()
    assert units["s1.p1"] == "Résultats annuels" and units["s2.p1"] == "Ventes"
    assert units["s1.notes.p1"] == "Présenter les résultats"
    assert units["s1.chart1.p1"] == "Ventes mensuelles"
    new = _translated(data)
    out = pptx_text.replace_text(data, new)
    assert pptx_text.map_text(out) == units | new
    assert pptx_text.replace_text(out, new) == out
    before, after = _parts(data), _parts(out)
    assert before.keys() == after.keys()
    changed = {k for k in before if before[k] != after[k]}
    assert changed == {"ppt/slides/slide1.xml", "ppt/notesSlides/notesSlide1.xml", "ppt/charts/chart1.xml"}
    for part in changed:
        def masked(blob):
            return re.sub(rb"(<a:t[^>]*>)[^<]*(</a:t>)", rb"\1\2", blob)

        assert masked(before[part]) == masked(after[part])
    reopened = Presentation(io.BytesIO(out))
    slide = reopened.slides[0]
    runs = slide.shapes[0].text_frame.paragraphs[0].runs
    assert [(r.text, r.font.bold) for r in runs] == [("Annual ", False), ("results", True)]
    assert all(r.font.name == "Liberation Sans" and r.font.size == Pt(28) for r in runs)
    group = slide.shapes[1].shapes[0]
    assert group.text == "See the summary\vFigures & analysis"
    assert group.text_frame.paragraphs[0].runs[1].hyperlink.address == "https://example.invalid/synthese"
    assert slide.shapes[2].table.cell(0, 1).text == "Sales"
    assert slide.shapes[4].chart.chart_title.text_frame.text == "Monthly sales"
    assert slide.shapes[4].chart.series[0].values == (40.0, 85.0)
    assert reopened.slides[1].shapes[0].text == "Ventes"


def test_preserves_slide_order_fields_xml_entities_and_nonstandard_parts():
    parts = _parts(_deck())
    order = "ppt/presentation.xml"
    slides = re.findall(rb"<p:sldId [^>]+/>", parts[order])
    parts[order] = parts[order].replace(b"".join(slides), b"".join(reversed(slides)))
    part = "ppt/slides/slide2.xml"
    field = (b'<a:fld id="{00000000-0000-0000-0000-000000000001}" type="slidenum"><a:t>2</a:t></a:fld>')
    parts[part] = parts[part].replace(b"<a:t>Ventes</a:t></a:r>",
        b'<a:t xml:space="preserve">&amp; A &gt; B</a:t></a:r>' + field +
        b'<!-- <a:t>not visible</a:t> --><a:r><a:t><![CDATA[X < Y]]></a:t></a:r>')
    parts["customXml/item42.xml"] = b"<data>untouched</data>"
    data = _package(parts)
    assert {k: v for k, v in pptx_text.map_text(data).items() if k.startswith("s1.")} == {
        "s1.p1": "& A > B", "s1.p2": "X < Y"}
    changes = {"s1.p1": "<Révision & 2> 🐦", "s1.p2": "Nouveau"}
    out = pptx_text.replace_text(data, changes)
    result = _parts(out)
    assert field in result[part] and b"<!-- <a:t>not visible</a:t> -->" in result[part]
    assert result["customXml/item42.xml"] == parts["customXml/item42.xml"]
    assert pptx_text.map_text(out) == pptx_text.map_text(data) | changes


def test_unknown_or_invalid_changes_are_atomic_and_unsafe_packages_refused():
    data = _deck()
    assert pptx_text.replace_text(data, {}) == data
    assert pptx_text.replace_text(data, pptx_text.map_text(data)) == data
    for changes in ({"s1.p1": "OK", "s99.p1": "No"}, {"s1.p1": ""}, {"s1.p1": "\x00"},
                    {"s1.p1": 42}, {"s1.p1": "x" * 40_001}, ["no"]):
        with pytest.raises(ValueError):
            pptx_text.replace_text(data, changes)
    parts = _parts(data)
    xml = "ppt/slides/slide1.xml"
    for invalid in (b"not an archive", _package({**parts, "ppt/vbaProject.bin": b"macro"}),
                    _package({**parts, xml: b'<!DOCTYPE test [<!ENTITY x "no">]><test>&x;</test>'}),
                    _package({**parts, "large": b"x" * 4_000_000})):
        with pytest.raises(ValueError):
            pptx_text.map_text(invalid)


def test_styled_figures_and_literal_chart_legend():
    parts = _parts(_deck())
    slide, chart = "ppt/slides/slide2.xml", "ppt/charts/chart1.xml"
    suffix = b'<a:r><a:rPr b="1"/><a:t>125</a:t></a:r><a:r><a:t>%</a:t></a:r>'
    parts[slide] = parts[slide].replace(b"<a:t>Ventes</a:t></a:r>", b"<a:t>Total </a:t></a:r>" + suffix)
    parts[chart] = re.sub(rb"<c:tx><c:strRef>.*?</c:strRef></c:tx>", b"<c:tx><c:v>Montants</c:v></c:tx>",
                          parts[chart], count=1)
    src = _package(parts)
    changes = {key: {"Total 125%": "Yearly sales total 125%", "Montants": "Amounts"}[text]
               for key, text in pptx_text.map_text(src).items() if text in ("Total 125%", "Montants")}
    assert len(changes) == 2
    out = _parts(pptx_text.replace_text(src, changes))
    assert suffix in out[slide]
    assert out[chart] == parts[chart].replace(b"<c:v>Montants</c:v>", b"<c:v>Amounts</c:v>")


def _fixed_title():
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(Inches(.6), Inches(.8), Inches(7.15), Inches(2.1))
    frame = box.text_frame
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = True
    frame.margin_top = frame.margin_bottom = frame.margin_left = frame.margin_right = 0
    p = frame.paragraphs[0]
    p.line_spacing = Pt(72)
    title = p.add_run()
    title.font.name, title.font.bold, title.font.size = "Arial", True, Pt(60)
    title.text = "Six services for the finance team"
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _narrow_title():
    """Two lines available, but the source already needs three in LibreOffice."""
    prs = Presentation(io.BytesIO(_fixed_title()))
    box = prs.slides[0].shapes[0]
    box.width = Inches(6.15)
    p = box.text_frame.paragraphs[0]
    first = p.runs[0]
    first.text, first.font.name, first.font.size = "Six services", "Liberation Sans", Pt(64)
    second = p.add_run()
    second.text = " for the finance team"
    second.font.name, second.font.bold, second.font.size = "Arial", True, Pt(60)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


@pytest.mark.parametrize(("suffix", "sizes"), [
    (" pour les équipes financières", (45.5, 42.65)),
    (" pour l'équipe", (64, 60)),
])
def test_translated_title_can_fit_even_if_the_source_did_not(suffix, sizes):
    src = _narrow_title()
    before = _parts(src)
    changes = {"s1.p1": "Six services" + suffix}
    out = pptx_text.replace_text(src, changes)
    runs = Presentation(io.BytesIO(out)).slides[0].shapes[0].text_frame.paragraphs[0].runs
    assert [(r.text, r.font.name, r.font.bold) for r in runs] == [
        ("Six services", "Liberation Sans", True), (suffix, "Arial", True)
    ]
    assert tuple(r.font.size.pt for r in runs) == pytest.approx(sizes)
    review = set()
    assert _parts(pptx_text.replace_text(src, changes, review_slides=review)) == _parts(out)
    assert not review
    assert _parts(src) == before


def test_only_report_unresolved_overflow_after_validating_the_whole_copy():
    src = _narrow_title()
    changes = {"s1.p1": ("Six services pour les équipes chargées de la comptabilité, du contrôle de gestion "
                         "et de la planification financière à long terme")}
    review = set()
    with pytest.raises(ValueError, match="unknown PowerPoint"):
        pptx_text.replace_text(src, {**changes, "s99.p1": "absent"}, review_slides=review)
    assert not review
    out = pptx_text.replace_text(src, changes, review_slides=review)
    assert review == {1}
    assert pptx_text.map_text(out) == changes
    part = "ppt/slides/slide1.xml"
    suffix = changes["s1.p1"].removeprefix("Six services").encode("ascii", "xmlcharrefreplace")
    assert _parts(out)[part] == _parts(src)[part].replace(b" for the finance team", suffix)


@pytest.mark.parametrize(("width", "tracking", "expected"), [(142, 0, 16.5), (147, -100, 19), (147, 100, 15.5)])
def test_shrinking_a_label_respects_absolute_letter_spacing(width, tracking, expected):
    prs = Presentation(io.BytesIO(_fixed_title()))
    box = prs.slides[0].shapes[0]
    box.width, box.height = Pt(width), Pt(30)
    p = box.text_frame.paragraphs[0]
    p.line_spacing = Pt(28)
    run = p.runs[0]
    run.text, run.font.size = "Team", Pt(24)
    run._r.get_or_add_rPr().set("spc", str(tracking))
    buf = io.BytesIO()
    prs.save(buf)
    review = set()
    out = pptx_text.replace_text(buf.getvalue(), {"s1.p1": "Équipe financière"}, review_slides=review)
    result = Presentation(io.BytesIO(out)).slides[0].shapes[0].text_frame.paragraphs[0].runs[0]
    assert not review
    assert result.font.size.pt == expected
    assert result._r.rPr.get("spc") == str(tracking)


def test_fit_adjusts_only_the_size_of_a_translated_title_that_overflows_a_fixed_box():
    before = _fixed_title()
    part = "ppt/slides/slide1.xml"
    raw = _parts(before)[part]
    title = b"Six services for the finance team"
    short = pptx_text.replace_text(before, {"s1.p1": "Six services"})
    assert _parts(short)[part] == raw.replace(title, b"Six services")
    value = "Six services pour l'équipe financière"
    fitted = pptx_text.replace_text(before, {"s1.p1": value})
    assert _parts(fitted)[part] == raw.replace(title, value.encode("ascii", "xmlcharrefreplace")).replace(
        b'sz="6000"', b'sz="5850"')
    assert pptx_text.map_text(fitted) == {"s1.p1": value}
    with pytest.raises(ValueError, match="fixed PowerPoint box"):
        pptx_text.replace_text(before, {"s1.p1": value * 5})


@pytest.mark.parametrize("end", [7, 12, 13])
def test_manual_emphasis_does_not_disable_translation_fit(end):
    """Even a style boundary in the middle of a word must not create a line break."""
    original = _fixed_title()
    block = native_slides.process(original, [])[1][0]
    edited, _ = native_slides.process(original, [
        dict(id=block["id"], inline=[dict(start=0, end=end, color="#154ACC")]),
    ])
    part = "ppt/slides/slide1.xml"
    parts = _parts(edited)
    assert parts[part].count(b'sz="6000"') == 2
    text = "Six services pour l'équipe financière"
    result = pptx_text.replace_text(edited, {"s1.p1": text})
    changed = _parts(result)
    assert changed[part].count(b'sz="5850"') == 2
    assert changed[part].count(b'val="154ACC"') == 1
    assert set(changed) == set(parts)
    assert [k for k in parts if parts[k] != changed[k]] == [part]
    assert pptx_text.map_text(result) == {"s1.p1": text}
    # Reopen in the chat's native editor, revise a word, then re-read the actual archive.
    revised, _ = native_slides.process(result, [dict(id=block["id"], text=text.replace("Six", "Dix"))])
    assert pptx_text.map_text(revised) == {"s1.p1": text.replace("Six", "Dix")}
    assert b'val="154ACC"' in _parts(revised)[part]
    assert _parts(edited) == parts
    with pytest.raises(ValueError, match="fixed PowerPoint box"):
        pptx_text.replace_text(edited, {"s1.p1": text * 5})


@pytest.mark.parametrize(("end", "points", "text", "expected"), [
    (12, 24, "Six services pour l'équipe", (24, 60)),
    (12, 24, "Six services pour l'équipe financière", (23.4, 58.5)),
    (12, 48, "Six services pour les équipes financières", (44, 55)),
    (7, 48, "Six services pour les équipes financières", (44, 55)),
    (12, 64, "Six services avec l'équipe financière", (62.5, 58.59)),
])
def test_mixed_sizes_fit_as_one_title_and_keep_the_manual_emphasis(end, points, text, expected):
    source = _fixed_title()
    block = native_slides.process(source, [])[1][0]
    manual, _ = native_slides.process(source, [
        dict(id=block["id"], inline=[dict(start=0, end=end, size=points, color="#154ACC")]),
    ])
    part = "ppt/slides/slide1.xml"
    before = _parts(manual)
    out = pptx_text.replace_text(manual, {"s1.p1": text})
    after = _parts(out)
    assert before.keys() == after.keys()
    assert [k for k in before if before[k] != after[k]] == [part]
    # The longer titles occupied a third line and collided with the next shape in LibreOffice.
    runs = Presentation(io.BytesIO(out)).slides[0].shapes[0].text_frame.paragraphs[0].runs
    left, right = (r.font.size.pt for r in runs)
    assert (left, right) == pytest.approx(expected)
    assert left == pytest.approx(points * right / 60, abs=.02)
    assert str(runs[0].font.color.rgb) == "154ACC" and all(r.font.bold for r in runs)
    assert "".join(r.text for r in runs) == text
    assert pptx_text.replace_text(out, {"s1.p1": text}) == out

    def stripped(xml):
        return re.sub(rb'<a:t>.*?</a:t>|sz="\d+"', b"", xml)

    assert stripped(before[part]) == stripped(after[part])
    revised, _ = native_slides.process(out, [dict(id=block["id"], text=text.replace("Six", "Dix"))])
    assert pptx_text.map_text(revised) == {"s1.p1": text.replace("Six", "Dix")}
    assert _parts(manual) == before


def test_mixed_fonts_leave_room_for_rounding_in_a_translated_english_title():
    prs = Presentation(io.BytesIO(_fixed_title()))
    box = prs.slides[0].shapes[0]
    box.width = Inches(6.15)
    paragraph = box.text_frame.paragraphs[0]
    year = paragraph.runs[0]
    year.text, year.font.name, year.font.size = "2026", "Liberation Sans", Pt(64)
    detail = paragraph.add_run()
    detail.text = " — Budget d'avril"
    detail.font.name, detail.font.bold, detail.font.size = "Arial", False, Pt(60)
    buf = io.BytesIO()
    prs.save(buf)
    out = pptx_text.replace_text(buf.getvalue(), {"s1.p1": "2026 — April operational budget"})
    runs = Presentation(io.BytesIO(out)).slides[0].shapes[0].text_frame.paragraphs[0].runs
    # At 57 and 53.43 pt, LibreOffice still wrapped "budget" onto a third line.
    assert [(r.text, r.font.name, r.font.bold, r.font.size.pt) for r in runs] == [
        ("2026", "Liberation Sans", True, 56.5),
        (" — April operational budget", "Arial", False, 52.96),
    ]


def test_fit_preserves_unknown_metrics_and_never_measures_a_hyperlink_in_isolation():
    original = _fixed_title()
    block = native_slides.process(original, [])[1][0]
    mixed, _ = native_slides.process(original, [
        dict(id=block["id"], inline=[dict(start=0, end=12, size=24)]),
    ])
    part = "ppt/slides/slide1.xml"
    value = "Six services pour l'équipe financière"
    parts = _parts(mixed)
    parts[part] = parts[part].replace(b'typeface="Arial"', b'typeface="Unknown"', 1)
    fitted = _parts(pptx_text.replace_text(_package(parts), {"s1.p1": value}))[part]
    assert b'sz="2400"' in fitted and b'sz="6000"' in fitted
    linked = _deck()
    mapping = pptx_text.map_text(linked)
    label = next(key for key, text in mapping.items() if text == "la synthèse")
    updated = pptx_text.replace_text(linked, {label: "the summary"})
    assert pptx_text.map_text(updated) == mapping | {label: "the summary"}
    assert _parts(linked)["ppt/slides/_rels/slide1.xml.rels"] == _parts(updated)["ppt/slides/_rels/slide1.xml.rels"]


def _linked_title(suffix=" for the finance team", *, label="Six services", breaks=0, width=7.15):
    prs = Presentation(io.BytesIO(_fixed_title()))
    box = prs.slides[0].shapes[0]
    box.width = Inches(width)
    paragraph = box.text_frame.paragraphs[0]
    link = paragraph.runs[0]
    link.text = label
    link.hyperlink.address = "https://example.invalid/services"
    for _ in range(breaks):
        paragraph.add_line_break()
    tail = paragraph.add_run()
    tail.text = suffix
    tail.font.name, tail.font.bold, tail.font.size = "Arial", True, Pt(60)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _broken_title(source="for finance teams", *, breaks=1, width=7.15):
    return _linked_title(source, label="Services", breaks=breaks, width=width)


@pytest.mark.parametrize(("source", "target", "expected"), [
    ("for finance teams", "pour l’équipe finance", 51),
    ("pour la finance", "for accounting teams", 50.5),
])
def test_manual_line_break_keeps_its_own_width_after_a_native_edit(source, target, expected):
    original = _broken_title(source)
    key = native_slides.process(original, [])[1][0]["id"]
    edited, _ = native_slides.process(original, [dict(id=key, inline=[dict(start=12, end=17, color="#154ACC")])])
    before = _parts(edited)
    review = set()
    result = pptx_text.replace_text(edited, {"s1.p2": target}, review_slides=review)
    assert not review
    assert pptx_text.map_text(result) == {"s1.p1": "Services", "s1.p2": target}
    box = Presentation(io.BytesIO(result)).slides[0].shapes[0]
    assert box.text == "Services\v" + target
    runs = box.text_frame.paragraphs[0].runs
    assert runs[0].hyperlink.address == "https://example.invalid/services"
    # Both translations wrapped onto an unwanted third line in LibreOffice at 60 pt.
    assert {r.font.size.pt for r in runs} == {expected}
    after = _parts(result)
    part = "ppt/slides/slide1.xml"
    assert [name for name in before if before[name] != after[name]] == [part]
    mask = rb'<a:t>.*?</a:t>|sz="\d+"'
    assert re.sub(mask, b"", before[part]) == re.sub(mask, b"", after[part])
    revised, _ = native_slides.process(result, [dict(id=key, text="Services\n" + source)])
    assert pptx_text.map_text(revised) == pptx_text.map_text(original)
    assert _parts(revised)[part].count(b"<a:br") == 1


@pytest.mark.parametrize(("breaks", "target", "expected"), [
    (1, "pour la finance", set()),
    (2, "pour la finance", {1}),  # An intentionally blank line still occupies one full line.
    (1, "pour les équipes de comptabilité et de planification des investissements", {1}),
])
def test_manual_line_break_never_truncates_or_blocks_the_copy(breaks, target, expected):
    source = _broken_title(breaks=breaks)
    review = set()
    result = pptx_text.replace_text(source, {"s1.p2": target}, review_slides=review)
    assert review == expected
    part = "ppt/slides/slide1.xml"
    assert _parts(result)[part] == _parts(source)[part].replace(
        b"for finance teams", target.encode("ascii", "xmlcharrefreplace"))
    assert _parts(pptx_text.replace_text(source, {"s1.p2": target})) == _parts(result)


@pytest.mark.parametrize(("amount", "width", "expected"), [
    ("230 000 €", 355, 60), ("230\xa0000 €", 355, 54.5), ("230\u202f000 €", 355, 55),
    ("230\xa0000 €", 395, 60), ("230\u202f000 €", 395, 60), ("230\u202f000\xa0€", 355, 48.5),
])
def test_nonbreaking_spaces_keep_the_amount_together(amount, width, expected):
    source = _linked_title("Balance", label="Budget", breaks=1, width=width / 72)
    prs = Presentation(io.BytesIO(source))
    prs.slides[0].shapes[0].height = Pt(218)  # Three rows, including the label.
    buf = io.BytesIO()
    prs.save(buf)
    text = f"solde {amount} inclus"
    review = set()
    result = pptx_text.replace_text(buf.getvalue(), {"s1.p2": text}, review_slides=review)
    assert not review
    assert pptx_text.map_text(result)["s1.p2"] == text
    run = Presentation(io.BytesIO(result)).slides[0].shapes[0].text_frame.paragraphs[0].runs[1]
    assert run.font.size.pt == expected


@pytest.mark.parametrize(("width", "expected"), [(6.3, set()), (5.9, {1})])
def test_slide_field_counts_towards_width_but_is_never_changed_or_translated(width, expected):
    parts = _parts(_broken_title("Page ", width=width))
    part = "ppt/slides/slide1.xml"
    field = (b'<a:fld id="{00000000-0000-0000-0000-000000000001}" type="slidenum">'
             b'<a:rPr b="1" sz="6000"><a:latin typeface="Arial"/></a:rPr><a:t>1</a:t></a:fld>')
    parts[part] = parts[part].replace(b"</a:r></a:p>", b"</a:r>" + field + b"</a:p>", 1)
    data = _package(parts)
    assert pptx_text.map_text(data) == {"s1.p1": "Services", "s1.p2": "Page "}
    review = set()
    result = pptx_text.replace_text(data, {"s1.p2": "Diapositive n° "}, review_slides=review)
    assert review == expected
    assert _parts(result)[part] == parts[part].replace(b"Page ", b"Diapositive n&#176; ")


@pytest.mark.parametrize(("target", "expected"), [
    ("Page n° ", set()),
    ("Transcription des résultats annuels, page ", {1}),
])
def test_inherited_field_font_never_hides_an_overflow_in_the_rest_of_the_title(target, expected):
    parts = _parts(_broken_title("Page "))
    part = "ppt/slides/slide1.xml"
    field = b'<a:fld id="{00000000-0000-0000-0000-000000000001}" type="slidenum"><a:t>1</a:t></a:fld>'
    parts[part] = parts[part].replace(b"</a:r></a:p>", b"</a:r>" + field + b"</a:p>", 1)
    review = set()
    result = pptx_text.replace_text(_package(parts), {"s1.p2": target}, review_slides=review)
    assert review == expected
    assert _parts(result)[part] == parts[part].replace(b"Page ", target.encode("ascii", "xmlcharrefreplace"))


@pytest.mark.parametrize(("label", "detail"), [
    ("Six services", " pour les équipes financières"),  # only the unlinked suffix changes
    ("Notre portefeuille", " pour les équipes locales"),
    ("Finance", " team"),  # shorter than the source
])
def test_hyperlinked_title_fits_the_complete_translated_line(label, detail):
    source = _linked_title()
    before = _parts(source)
    changes = {"s1.p2": detail}
    if label != "Six services":
        changes["s1.p1"] = label
    review = set()
    result = pptx_text.replace_text(source, changes, review_slides=review)
    assert not review
    assert pptx_text.map_text(result) == {"s1.p1": label, "s1.p2": detail}
    runs = Presentation(io.BytesIO(result)).slides[0].shapes[0].text_frame.paragraphs[0].runs
    assert [run.hyperlink.address for run in runs] == ["https://example.invalid/services", None]
    # The link changes the translation boundary but not the available line width.
    plain = pptx_text.replace_text(_fixed_title(), {"s1.p1": label + detail})
    size = Presentation(io.BytesIO(plain)).slides[0].shapes[0].text_frame.paragraphs[0].runs[0].font.size
    assert [run.font.size for run in runs] == [size, size]
    if label == "Six services":
        assert size.pt == 51.5  # Three lines at 60 pt collide with the caption in LibreOffice.
    after = _parts(result)
    part = "ppt/slides/slide1.xml"
    assert before.keys() == after.keys()
    assert [name for name in before if before[name] != after[name]] == [part]
    mask = rb'<a:t>.*?</a:t>|sz="\d+"'
    assert re.sub(mask, b"", before[part]) == re.sub(mask, b"", after[part])
    assert _parts(source) == before


def test_unresolved_linked_title_reports_the_slide_without_losing_text():
    source = _linked_title()
    detail = " pour les équipes chargées de la comptabilité et de la planification financière" * 3
    review = set()
    result = pptx_text.replace_text(source, {"s1.p2": detail}, review_slides=review)
    assert review == {1}
    assert pptx_text.map_text(result) == {"s1.p1": "Six services", "s1.p2": detail}
    assert _parts(source)["ppt/slides/_rels/slide1.xml.rels"] == _parts(result)["ppt/slides/_rels/slide1.xml.rels"]


def test_translation_after_erasing_styled_text_preserves_link_and_empty_style():
    source = _linked_title()
    key = native_slides.process(source, [])[1][0]["id"]
    marked, _ = native_slides.process(source, [
        dict(id=key, inline=[dict(start=17, end=20, color="#154ACC")]),
    ])
    # The editor keeps the empty styled run when the word "the" is erased.
    edited, _ = native_slides.process(marked, [dict(id=key, text="Six services for finance teams")])
    assert pptx_text.map_text(edited) == {"s1.p1": "Six services", "s1.p2": " for finance teams"}
    translated = pptx_text.replace_text(edited, {"s1.p2": " pour les équipes financières"})
    runs = Presentation(io.BytesIO(translated)).slides[0].shapes[0].text_frame.paragraphs[0].runs
    assert [r.font.size.pt for r in runs if r.text] == [51.5, 51.5, 51.5]
    blank, = [r for r in runs if not r.text]
    assert str(blank.font.color.rgb) == "154ACC" and blank.font.size.pt == 60
    revised, _ = native_slides.process(translated, [dict(id=key, text="Six services pour la finance")])
    assert pptx_text.map_text(revised) == {"s1.p1": "Six services", "s1.p2": " pour la finance"}
    assert _parts(source)["ppt/slides/_rels/slide1.xml.rels"] == _parts(revised)["ppt/slides/_rels/slide1.xml.rels"]


@pytest.mark.parametrize(("label", "body"), [
    ("Prévision — ", "Les prévisions sont revues chaque lundi."),
    ("Rapport — ", "À la fin du mois, les équipes font le point."),
])
def test_styled_label_does_not_swallow_words_from_the_translated_body(label, body):
    parts = _parts(_deck())
    part = "ppt/slides/slide2.xml"
    parts[part] = parts[part].replace(
        b"<a:t>Ventes</a:t></a:r>",
        '<a:rPr b="1"/><a:t>Customer reporting — </a:t></a:r><a:r><a:t>Staff updates it monthly.</a:t></a:r>'.encode(),
    )
    out = pptx_text.replace_text(_package(parts), {"s2.p1": label + body})
    runs = Presentation(io.BytesIO(out)).slides[1].shapes[0].text_frame.paragraphs[0].runs
    assert [(r.text, r.font.bold) for r in runs] == [(label, True), (body, None)]


def test_hidden_group_chart_and_notes_are_not_sent_for_translation():
    source = Presentation(io.BytesIO(_deck()))
    first = source.slides[0]
    # The group owns the visibility of the linked text and the chart references its own XML part.
    group, chart = first.shapes[1], first.shapes[4]
    group._element.nvGrpSpPr.cNvPr.set("hidden", "true")
    chart._element.nvGraphicFramePr.cNvPr.set("hidden", "1")
    private = first.shapes.add_textbox(Inches(1), Inches(1), Inches(1), Inches(1))
    private.text = "Ancienne annotation"
    private._element.nvSpPr.cNvPr.set("hidden", "1")
    first.notes_slide.shapes._spTree.append(private._element)
    out = io.BytesIO()
    source.save(out)
    data = out.getvalue()
    units = pptx_text.map_text(data)
    assert not set(units.values()).intersection({"la synthèse", "Ventes mensuelles", "Ancienne annotation"})
    assert units["s1.notes.p1"] == "Présenter les résultats"
    changes = {k: TRANSLATED[v] for k, v in units.items() if v in TRANSLATED}
    translated = pptx_text.replace_text(data, changes)
    assert pptx_text.map_text(translated) == units | changes
    assert _parts(data)["ppt/charts/chart1.xml"] == _parts(translated)["ppt/charts/chart1.xml"]
    reread = Presentation(io.BytesIO(translated)).slides[0]
    assert reread.shapes[1].shapes[0].text == "Voir la synthèse\vChiffres & analyse"
    assert reread.notes_slide.shapes[-1].text == "Ancienne annotation"


@pytest.mark.parametrize("merge", ["hMerge", "vMerge"])
def test_translation_ignores_text_behind_a_merged_table_cell(merge):
    doc = Presentation(io.BytesIO(_deck()))
    table = doc.slides[0].shapes[2].table
    origin = table.cell(0, 0)
    covered = table.cell(0, 1) if merge == "hMerge" else table.cell(1, 0)
    origin.merge(covered)
    covered.text = "Brouillon masqué"
    out = io.BytesIO()
    doc.save(out)
    data = out.getvalue()
    assert "Brouillon masqué" not in pptx_text.map_text(data).values()
    assert all(b["text"] != "Brouillon masqué" for b in native_slides.process(data, [])[1])
    translated = pptx_text.replace_text(data, {"s1.p1": "Annual results"})
    assert "Brouillon masqué".encode() in _parts(translated)["ppt/slides/slide1.xml"]
