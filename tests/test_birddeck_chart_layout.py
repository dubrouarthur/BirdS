"""Dense, native PowerPoint charts must keep readable keys and editable values."""

import math

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE

from birds.canvas import birddeck

DIRECTIONS = [
    "Relation client", "Ressources humaines", "Exploitation réseau", "Production technique",
    "Service après-vente", "Finance et trésorerie", "Études marketing", "Affaires publiques",
    "Achats", "Publicité", "Réseau", "Événements",
]
BUDGET = [52, 21, 13, 6, 3, 2, 2, 1]


def _chart(tmp_path, values, *, kind="doughnut", theme="corporate", unit="%"):
    deck = birddeck.Deck("Investissements", folder=tmp_path, theme=theme)
    deck.cover()
    deck.chart("Budget par direction", kind, DIRECTIONS[:len(values)], {"Budget": values},
               message="La relation client reste en tête.", unit=unit)
    deck.save(sources_slide=False)
    prs = Presentation(tmp_path / "out.pptx")
    chart, = (s.chart for s in prs.slides[1].shapes if s.has_chart)
    return prs, chart


def _colors(chart):
    return [str(p.format.fill.fore_color.rgb) for p in chart.series[0].points]


def _keys(chart):
    return chart._chartSpace.xpath('.//c:dLbl[c:showLegendKey/@val="1"]')


def test_four_small_amounts_have_separate_live_labels_and_distinct_keys(tmp_path):
    prs, chart = _chart(tmp_path, BUDGET)
    assert chart.chart_type == XL_CHART_TYPE.DOUGHNUT and chart.has_legend
    assert len(set(_colors(chart))) == 8
    keys = _keys(chart)
    assert [int(node.xpath("./c:idx")[0].get("val")) for node in keys] == [4, 5, 6, 7]
    assert all(not node.xpath("./c:tx") and node.xpath('./c:showVal[@val="1"]') for node in keys)
    assert not chart._chartSpace.xpath(".//c:plotArea/c:layout/c:manualLayout")
    revised = CategoryChartData(number_format='#,##0 "%"')
    revised.categories = DIRECTIONS[:8]
    revised.add_series("Budget", [52, 21, 13, 6, 3, 2, 1, 2])
    chart.replace_data(revised)
    prs.save(tmp_path / "edited.pptx")
    updated, = (s.chart for s in Presentation(tmp_path / "edited.pptx").slides[1].shapes if s.has_chart)
    assert updated.series[0].values[-2:] == (1, 2)
    assert len(_keys(updated)) == 4 and _colors(updated) == _colors(chart)
    assert [c.label for c in updated.plots[0].categories] == DIRECTIONS[:8]


@pytest.mark.parametrize(("values", "unit"), [
    ([89] + [1] * 11, "%"),
    ([1885, 1110, 222, 105, 82, 52, 32, 14, 12, 10, 4, 1], "contrats"),
])
def test_dense_rings_have_one_live_row_per_category_outside_the_plot(tmp_path, values, unit):
    prs, chart = _chart(tmp_path, values, theme="night", unit=unit)
    frame, = (s for s in prs.slides[1].shapes if s.has_chart)
    assert len(set(_colors(chart))) == len(values) == len(_keys(chart))
    layout, = chart._chartSpace.xpath(".//c:plotArea/c:layout/c:manualLayout")

    def get(node, field):
        return float(node.xpath(f"./c:{field}")[0].get("val"))

    radius = get(layout, "h") * frame.height.inches / 2
    centre = get(layout, "x") * frame.width.inches + radius
    lines = []
    for i, label in enumerate(_keys(chart)):
        pos, = label.xpath("./c:layout/c:manualLayout")
        angle = math.tau * (sum(values[:i]) + values[i] / 2) / sum(values)
        x = centre + 0.75 * radius * math.sin(angle) + get(pos, "x") * frame.width.inches
        assert centre + radius < x < frame.width.inches
        y = frame.height.inches * (0.5 + get(pos, "y")) - 0.75 * radius * math.cos(angle)
        lines.append(y * 72)
    assert 8 < lines[0] and lines[-1] < frame.height.pt - 8
    assert all(b - a >= 16 for a, b in zip(lines, lines[1:], strict=False))


def test_long_pie_uses_distinct_colours_but_replaying_v7_keeps_the_old_keys(tmp_path, monkeypatch):
    _, pie = _chart(tmp_path, BUDGET, kind="pie")
    assert len(set(_colors(pie))) == 8
    monkeypatch.setattr(birddeck, "ART_VERSION", 7)
    _, old = _chart(tmp_path, BUDGET)
    assert not _keys(old)
    assert _colors(old)[6:] == _colors(old)[:2] == _colors(pie)[:2]


def test_long_units_cannot_put_labels_back_on_top_of_the_plot(tmp_path):
    with pytest.raises(birddeck.DeckError, match="Shorten category names or the unit"):
        _chart(tmp_path, BUDGET, unit="milliers de contrats signés sur les douze derniers mois par zone commerciale")


@pytest.mark.parametrize("theme", birddeck.THEMES.values())
def test_twelve_directions_keep_distinct_keys_across_palettes(theme):
    colors = theme["chart"].split(",")
    extended = birddeck._slice_colors(colors, 12, theme["bg"])
    assert extended[:6] == colors
    assert len(set(extended)) == 12
    assert all(birddeck._contrast(c, theme["bg"]) >= 3 for c in extended[6:])
