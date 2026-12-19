"""Fresh reference decks and single-fault mutations, entirely offline."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

if __package__:
    from .slides import TASKS, grade
else:
    from slides import TASKS, grade

COVER = "slides-lighthouse"
CHART = "slides-repairs"
STORY = "slides-reuse"


def _deck():
    doc = Presentation()
    doc.slide_width = Inches(13 + 1 / 3)
    doc.slide_height = Inches(7.5)
    return doc


def _page(doc, rgb):
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = RGBColor.from_string(rgb)
    return slide


def _text(slide, label, size, x, y, w, h, color="17324D"):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    box.text = label
    para = box.text_frame.paragraphs[0]
    para.font.size = Pt(size)
    para.font.color.rgb = RGBColor.from_string(color)
    return box


def _block(slide, color, x, y, w, h, geom=MSO_SHAPE.RECTANGLE):
    item = slide.shapes.add_shape(geom, Inches(x), Inches(y), Inches(w), Inches(h))
    item.fill.solid()
    item.fill.fore_color.rgb = RGBColor.from_string(color)
    item.line.fill.background()
    return item


def cover():
    d = _deck()
    s = _page(d, "102941")
    _text(s, "VIGIE / 2027", 18, 0.8, 1.3, 5, 0.55, "FFFFFF")
    _text(s, "Veille côtière", 44, 0.8, 2.4, 6.1, 1.15, "FFFFFF")
    _text(s, "Sécurité des ports", 24, 0.8, 3.8, 5.5, 0.75, "FFFFFF")
    _block(s, "FFFFFF", 9.6, 2.45, 0.95, 2.45)
    _block(s, "FF9045", 9.6, 1.40, 0.95, 0.95, MSO_SHAPE.OVAL)
    for i in range(3):
        _block(s, "61D3E5", 8.2 + i * 0.15, 5.15 + 0.35 * i, 3.75 - 0.3 * i, 0.1)
    return d


def repairs():
    d = _deck()
    s = _page(d, "FFFFFF")
    _text(s, "On-time repairs", 36, 0.6, 0.35, 8, 0.95)
    data = CategoryChartData()
    data.categories = ["North", "East", "South", "West"]
    data.add_series("On time (%)", [84, 92, 76, 88])
    chart = s.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.5), Inches(1.7), Inches(8.35), Inches(5.15), data
    ).chart
    chart.has_legend = False
    chart.category_axis.tick_labels.font.size = Pt(16)
    plot = chart.plots[0]
    plot.has_data_labels = True
    plot.data_labels.show_value = True
    plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    plot.data_labels.font.size = Pt(16)
    _text(s, "16 pts", 38, 9.5, 2.35, 3.4, 1)
    _text(s, "East leads South", 18, 9.5, 3.55, 3.4, 0.8)
    return d


def story():
    d = _deck()
    for i, title in enumerate(["Seconde vie", "Matière sauvée", "Suite du pilote"], 1):
        s = _page(d, "FFF9EF")
        _text(s, title, 36, 0.75, 0.55, 10, 0.95)
        _text(s, f"{i}/3", 14, 11.8, 6.65, 0.85, 0.5)
    _text(d.slides[0], "Atelier pilote", 24, 0.75, 2.4, 6, 0.75)
    _text(d.slides[0], "Bilan de juin 2027", 20, 0.75, 3.4, 6, 0.6)
    for x, label, caption in [(1.2, "240 kg", "Collectés"), (7.2, "180 kg", "Réemployés")]:
        _text(d.slides[1], label, 40, x, 2.3, 4, 0.9)
        _text(d.slides[1], caption, 20, x, 3.5, 4, 0.7)
    _text(d.slides[2], "75 %", 46, 0.75, 2, 6, 1.2)
    _text(d.slides[2], "Étendre à deux ateliers", 24, 0.75, 3.6, 8, 0.75)
    _text(d.slides[2], "Arbitrage le 15 juillet", 20, 0.75, 4.7, 8, 0.7)
    return d


def _rewrite(raw, suffix, mutate):
    target = BytesIO()
    with ZipFile(BytesIO(raw)) as src, ZipFile(target, "w", ZIP_DEFLATED) as out:
        names = [name for name in src.namelist() if name.endswith(suffix)]
        assert len(names) == 1
        for name in src.namelist():
            data = src.read(name)
            if name in names:
                new = mutate(data)
                assert data != new
                data = new
            out.writestr(name, data)
    return target.getvalue()


def _check(task, doc, *failures, mutate=None):
    raw = BytesIO()
    doc.save(raw)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / TASKS[task]["file"]
        path.write_bytes(mutate(raw.getvalue()) if mutate else raw.getvalue())
        report = grade(task, path)
    assert len(report) >= 8 and all(type(v) is bool for v in report.values()), report
    if failures:
        for name in failures:
            assert not report[name], report
    else:
        assert all(report.values()), report
    return report


def test_references():
    for task, make in ((COVER, cover), (CHART, repairs), (STORY, story)):
        assert TASKS[task]["file"] in TASKS[task]["prompt"]
        _check(task, make())


def test_illustration():
    doc = cover()
    slide = doc.slides[0]
    slide.shapes[4].left = Inches(11)
    _check(COVER, doc, "lantern_alignment")
    slide.shapes[4].left = Inches(9.6)
    slide.shapes[-1].top = slide.shapes[-2].top
    _check(COVER, doc, "separate_wave_bars")
    slide.shapes[3].height = Inches(0.2)
    slide.background.fill.fore_color.rgb = RGBColor.from_string("000000")
    _check(COVER, doc, "tower_geometry", "night_palette")
    doc = cover()
    s = doc.slides[0]
    s.shapes.add_group_shape([s.shapes[3], s.shapes[4]])
    _check(COVER, doc, "native_objects", "tower_geometry")


def test_layout():
    doc = cover()
    slide = doc.slides[0]
    slide.shapes[1].top = Inches(1.3)
    _check(COVER, doc, "text_and_chart_clearance")
    slide.shapes[1].top = Inches(2.4)
    slide.shapes[1].width = Inches(0.7)
    _check(COVER, doc, "text_capacity_estimate")
    slide.shapes[1].left = Inches(-0.1)
    _check(COVER, doc, "on_slide")
    slide.shapes[2].text_frame.paragraphs[0].runs[0].font.size = Pt(7)
    _check(COVER, doc, "font_floor", "title_hierarchy")
    _text(slide, "Lorem ipsum", 20, 0.5, 6, 4, 0.8)
    _check(COVER, doc, "no_placeholders", "cover_copy")
    doc.slide_width = Inches(10)
    _check(COVER, doc, "widescreen")


def test_excel_and_cache_independent():
    def bad_cache(raw):
        return _rewrite(raw, "chart1.xml", lambda x: x.replace(b"<c:v>92</c:v>", b"<c:v>89</c:v>"))

    result = _check(CHART, repairs(), "numeric_points", mutate=bad_cache)
    assert result["embedded_cells"]

    def bad_cell(raw):
        return _rewrite(
            raw, ".xlsx", lambda book: _rewrite(book, "sheet1.xml", lambda x: x.replace(b">92<", b">89<"))
        )

    result = _check(CHART, repairs(), "embedded_cells", mutate=bad_cell)
    assert result["numeric_points"]

    def bad_range(raw):
        return _rewrite(raw, "chart1.xml", lambda x: x.replace(b"$B$2:$B$5", b"$B$3:$B$6"))

    _check(CHART, repairs(), "embedded_cells", mutate=bad_range)

    def bad_labels(raw):
        return _rewrite(raw, "chart1.xml", lambda x: x.replace(b"West", b"South"))

    _check(CHART, repairs(), "category_order", mutate=bad_labels)


def test_native_chart():
    d = repairs()
    s = d.slides[0]
    chart = s.shapes[1].chart
    chart.plots[0].data_labels.show_value = False
    _check(CHART, d, "value_labels")
    chart.has_legend = True
    chart.category_axis.visible = False
    _check(CHART, d, "category_axis", "no_legend")
    s.shapes[2].left = Inches(7)
    _check(CHART, d, "chart_and_sidebar", "text_and_chart_clearance")
    doc = repairs()
    el = doc.slides[0].shapes[1]._element
    el.getparent().remove(el)
    _block(doc.slides[0], "FFFFFF", 1, 2, 7, 4)
    _check(CHART, doc, "native_objects", "clustered_columns", "embedded_cells")


def test_editorial():
    d = story()
    s = d.slides[1]
    s.shapes[3].left = Inches(7.2)
    _check(STORY, d, "correct_captions")
    s.shapes[4].top = Inches(1.7)
    _check(STORY, d, "aligned_metrics")
    s.shapes[0].left = Inches(1.8)
    _check(STORY, d, "title_grid")
    d = story()
    d.slides[2].shapes[2].text_frame.paragraphs[0].runs[0].text = "80 %"
    d.slides[2].shapes[1].top = Inches(3)
    _check(STORY, d, "reuse_rate", "numbered_folios")
    _page(d, "FFF9EF")
    _check(STORY, d, "page_count")


def test_malformed():
    with TemporaryDirectory() as d:
        path = Path(d) / "empty.pptx"
        for kind in TASKS:
            assert not any(grade(kind, path).values())
        path.write_bytes(b"not a zip")
        assert not any(grade(CHART, path).values())
        pointer = Path(d) / "unsafe"
        pointer.symlink_to(path)
        assert not any(grade(COVER, pointer).values())

    def unsafe(raw):
        return _rewrite(raw, "slide1.xml", lambda x: x.replace(b"<p:sld ", b"<!DOCTYPE sld><p:sld "))

    _check(COVER, cover(), "valid_presentation", mutate=unsafe)


if __name__ == "__main__":
    for case in (
        test_references,
        test_illustration,
        test_layout,
        test_excel_and_cache_independent,
        test_native_chart,
        test_editorial,
        test_malformed,
    ):
        case()
        print(case.__name__, "OK")
