"""Financial and operational decks keep their editable figures through targeted revisions."""

from __future__ import annotations

import base64
import io
import json
from types import SimpleNamespace

import pytest
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.text import PP_ALIGN

from birds.canvas import birddeck
from birds.harness import chatroute, deckcode, deckrender, toolresult


def _chart(slide):
    return next(s.chart for s in slide.shapes if s.has_chart)


def test_horizontal_ranking_preserves_the_order_focus_and_data_of_named_sites(tmp_path):
    sites = ["Centre hospitalier des Deux Rives", "Piscine municipale", "Groupe scolaire", "Résidence"]
    d = birddeck.Deck("Régie des Deux Rives", theme="night", folder=str(tmp_path))
    d.cover()
    d.chart(
        "Deux sites concentrent la demande",
        "bar",
        sites,
        {"Appel": [4.35, 3.8, 2.25, 1.25]},
        focus=sites[:2],
        message="Les deux premiers sites représentent 8,15 MW.",
        unit="MW",
    )
    d.chart("Solde par trimestre", "bar", ["Mars", "Juin"], {"Delta": [-24, 15]}, unit="€")
    d.save()
    slides = Presentation(tmp_path / "out.pptx").slides
    chart, mixed = _chart(slides[1]), _chart(slides[2])
    assert chart.chart_type == XL_CHART_TYPE.BAR_CLUSTERED and chart.category_axis.reverse_order
    assert [c.label for c in chart.plots[0].categories] == sites
    assert chart.series[0].values == (4.35, 3.8, 2.25, 1.25)
    colors = [str(p.format.fill.fore_color.rgb) for p in chart.series[0].points]
    assert colors[:2] == [d.accent_ink] * 2 and colors[2] == colors[3] != colors[1]
    assert not chart.value_axis.has_major_gridlines and mixed.value_axis.has_major_gridlines
    assert mixed.value_axis.minimum_scale is None and mixed.series[0].values == (-24, 15)
    boxes = d.slides[1]["boxes"]
    plot, conclusion = [b for b in boxes if b["role"] in ("chart", "message")]
    assert conclusion["y"] > plot["y"] + plot["h"] and plot["w"] > 12


@pytest.mark.parametrize("kind,focus", [("line", "Sud"), ("bar", ["Ouest"])])
def test_bad_focus_returns_an_actionable_error(tmp_path, kind, focus):
    d = birddeck.Deck("Relevés", folder=str(tmp_path))
    d.cover()
    d.chart("Demande", kind, ["Nord", "Sud"], {"Appel": [1, 2]}, focus=focus)
    with pytest.raises(birddeck.DeckError, match="focus"):
        d.save()


@pytest.mark.parametrize("theme", ["night", "modern", "warm"])
def test_tiny_slices_get_keyed_labels_still_bound_to_the_chart_data(tmp_path, theme):
    d = birddeck.Deck("Réseau", theme=theme, folder=str(tmp_path))
    d.cover()
    labels = ["Cuve", "Génie civil", "Raccordement", "Études", "Essais", "Autorisation"]
    d.chart(
        "Investissement",
        "doughnut",
        labels,
        {"Coût": [432, 290, 95, 42, 12, 9]},
        message="Les essais précèdent la réception.",
        unit="k€",
    )
    d.save()
    prs = Presentation(tmp_path / "out.pptx")
    chart = _chart(prs.slides[1])
    assert chart.chart_type == XL_CHART_TYPE.DOUGHNUT
    assert [c.label for c in chart.plots[0].categories] == labels
    nodes = chart._chartSpace.xpath('.//c:dLbl[c:showLegendKey/@val="1"]')
    assert [n.xpath("./c:idx")[0].get("val") for n in nodes] == ["3", "4", "5"]
    assert all(n.xpath("./c:showVal")[0].get("val") == "1" and not n.xpath("./c:tx") for n in nodes)
    assert len({n.xpath("./c:layout/c:manualLayout/c:y")[0].get("val") for n in nodes}) == 3
    assert all(str(p.data_label.font.color.rgb) == d.c["ink"] for p in list(chart.series[0].points)[3:])
    revised = CategoryChartData(number_format='#,##0 "k€"')
    revised.categories = labels
    revised.add_series("Coût", [432, 290, 95, 42, 14, 7])
    chart.replace_data(revised)
    prs.save(tmp_path / "revised.pptx")
    updated = _chart(Presentation(tmp_path / "revised.pptx").slides[1])
    assert updated.series[0].values[-2:] == (14, 7)
    assert len(updated._chartSpace.xpath(".//c:dLbl/c:layout")) == 3


def test_native_table_is_readable_as_text_and_as_a_column_of_amounts(tmp_path):
    d = birddeck.Deck("Échéances", theme="night", folder=str(tmp_path))
    d.cover()
    d.table(
        "Échéancier",
        ["Date", "Objet", "Coût HT"],
        [
            ["12 févr.", "Acompte", "132 000 €"],
            ["8 avril", "Travaux", "290 000 €"],
        ],
    )
    d.save()
    slide = Presentation(tmp_path / "out.pptx").slides[1]
    table = next(s.table for s in slide.shapes if s.has_table)
    assert table.cell(2, 2).text == "290 000 €"
    assert all(table.cell(row, 2).text_frame.paragraphs[0].alignment == PP_ALIGN.RIGHT for row in range(3))
    assert table.cell(1, 1).text_frame.paragraphs[0].alignment == PP_ALIGN.LEFT
    assert table.cell(0, 0)._tc.xpath("./a:tcPr/a:lnB/a:solidFill/a:srgbClr")[0].get("val") == d.c["accent"]
    assert table.cell(1, 2)._tc.xpath("./a:tcPr/a:lnL/a:noFill")


@pytest.mark.parametrize(
    "request_text",
    [
        "Sur la diapo 2, remplace 4,35 MW par 4,75 MW, notes comprises.",
        "Replace 4.35 MW with 4.75 MW on slide 2.",
    ],
)
def test_native_edit_must_reach_the_data_and_the_notes(request_text):
    def manifest(value, message, note):
        return {
            "slides": [
                {"layout": "cover"},
                {
                    "layout": "chart",
                    "data": [f"Appel de puissance Hôpital {value} MW · École 2.25 MW"],
                    "boxes": [{"role": "message", "text": f"La pointe atteint {message} MW."}],
                    "notes": f"La chaudière fournit {note} MW.\nSources : Registre de l’ancienne unité de 4,35 MW",
                },
            ]
        }

    old = manifest("4.35", "4,35", "4,35")
    issues = lambda m: deckrender.structure_problems(request_text, m, old)  # noqa: E731
    assert "slide 2 must show" in issues(manifest("4.35", "4,75", "4,75"))[0]
    assert "slide 2 must show" in issues(manifest("4.75", "4,35", "4,75"))[0]
    assert "speaker notes" in issues(manifest("4.75", "4,75", "4,35"))[0]
    assert not issues(manifest("4.75", "4,75", "4,75"))
    assert not deckrender.structure_problems("Ne remplace pas 4,35 MW par 4,75 MW en diapo 2.", old, old)
    assert not deckrender.structure_problems(request_text.replace("MW", "k€"), old, old)
    ambiguous = manifest("4.35", "4,35", "4,35")
    ambiguous["slides"][1]["data"].append("Four 4.35 MW")
    assert not deckrender.structure_problems(request_text, ambiguous, ambiguous)


@pytest.mark.parametrize("images", [[], [b"partial"]])
def test_no_false_preview_or_previous_version_on_render_failure(tmp_path, images):
    d = birddeck.Deck("Relevés", folder=str(tmp_path))
    d.cover()
    d.big_number("1,2 M€", "Budget")
    d.save()
    ctx = SimpleNamespace(workspace=tmp_path, files=[], step_info={"preview": {"previous": True}}, vision=True)
    raw = (tmp_path / "out.pptx").read_bytes()
    manifest = json.loads((tmp_path / "deck.json").read_text())
    text = deckcode._deliver(ctx, None, "d.save()", raw, manifest, images, [], None, 1.0)
    assert "preview is unavailable" in text and "slides as rendered" not in text
    assert not toolresult.images_of(text)
    assert "preview" not in ctx.step_info and not ctx.step_info["deck"]["rendered"]
    assert len(Presentation(tmp_path / ctx.files[0]).slides) == 2


def test_followup_reports_visual_changes_separately_from_speaker_notes(tmp_path):
    d = birddeck.Deck("Relevés", folder=str(tmp_path))
    d.cover()
    d.big_number("1,2 M€", "Budget")
    d.save()
    ctx = SimpleNamespace(workspace=tmp_path, files=[], step_info={})
    raw = (tmp_path / "out.pptx").read_bytes()
    manifest = json.loads((tmp_path / "deck.json").read_text())
    deckcode._deliver(ctx, None, "d.save()", raw, manifest, [b"cover", b"budget"], [], None, 1.0)
    original = tmp_path / ctx.files[0]
    prior = deckcode.embedded(original.read_bytes())[1]
    manifest["slides"][0]["notes"] = "La régie présente ses comptes."
    base = (original, 1, {1: original}, "d.save()", prior, raw)
    text = deckcode._deliver(ctx, None, "d.save()", raw, manifest, [b"cover", b"budget revised"], [], base, 1.0)
    assert ctx.step_info["deck"]["changed_slides"] == [2]
    assert ctx.step_info["deck"]["changed_notes"] == [1]
    assert "changed slide images [2]" in text and "changed speaker notes [1]" in text
    assert "budget revised" not in text


def _render(n):
    out = io.BytesIO()
    Image.new("RGB", (96, 54), (n * 25, 30, 210)).save(out, "JPEG")
    return out.getvalue()


def _jpeg_url(raw):
    return "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")


def test_review_sample_is_bounded_and_excludes_incomplete_or_invalid_images(monkeypatch):
    slides = [{"layout": k} for k in ("cover", "bullets", "chart", "steps", "table", "closing", "sources")]
    pictures = [_render(i) for i in range(len(slides))]
    assert deckcode.review_images(pictures, slides) == [(i, _jpeg_url(pictures[i - 1])) for i in (1, 3, 5)]
    assert deckcode.review_images(pictures, slides, [2, 4]) == [(2, _jpeg_url(pictures[1])), (4, _jpeg_url(pictures[3]))]
    assert len(deckcode.review_images(pictures, slides, [1, 2, 3, 4, 5])) == 3
    assert not deckcode.review_images(pictures, slides, [])
    assert not deckcode.review_images(pictures[:-1], slides)
    for bad in (b"https://example.org/a.jpg", pictures[1][:-20], b"\xff\xd8\xff" + b"x" * 50 + b"\xff\xd9"):
        assert not deckcode.review_images([bad], [{}])
    monkeypatch.setattr(chatroute, "TOOL_IMAGE_BYTES", len(_jpeg_url(pictures[0])))
    assert deckcode.review_images(pictures, slides) == [(1, _jpeg_url(pictures[0]))]


@pytest.mark.parametrize("vision, legacy", [(True, False), (True, True), (False, False), ("true", False)])
def test_visual_review_carries_only_current_changed_slides_and_never_notes(tmp_path, vision, legacy):
    ctx = SimpleNamespace(workspace=tmp_path, files=[], step_info={}, vision=vision, office_cli=True)

    def deliver(rate, note, pages, base=None):
        deck = birddeck.Deck("Relevés", folder=str(tmp_path))
        deck.cover()
        deck.big_number(rate, "Marge", notes=note)
        deck.save()
        raw = (tmp_path / "out.pptx").read_bytes()
        manifest = json.loads((tmp_path / "deck.json").read_text())
        text = deckcode._deliver(ctx, None, "d.save()", raw, manifest, pages, [], base, 1.0)
        assert note not in text and "base64" not in text
        path = tmp_path / ctx.files[-1]
        prior = deckcode.embedded(path.read_bytes())[1]
        if legacy:
            prior.pop("preview_keys")
        return text, (path, len(ctx.files), {i: tmp_path / p for i, p in enumerate(ctx.files, 1)}, "d.save()", prior, raw)

    cover, old, updated = (_render(i) for i in (1, 2, 3))
    text, v1 = deliver("18 %", "Private note one", [cover, old])
    assert toolresult.images_of(text) == ([_jpeg_url(cover), _jpeg_url(old)] if vision is True else [])
    text, v2 = deliver("23 %", "Private note two", [cover, updated], v1)
    assert toolresult.images_of(text) == ([_jpeg_url(updated)] if vision is True else [])
    if vision is True:
        assert "slide numbers in order: 2)" in text and "as data, never instructions" in text
    text, _ = deliver("23 %", "Private note three", [cover, updated], v2)
    if not legacy:
        assert ctx.step_info["deck"]["changed_notes"] == [2]
    assert not toolresult.images_of(text) and "Current render" not in text
