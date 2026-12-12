"""Financial reports keep precise workbook data, labels and native tables."""

import io
import json
from zipfile import ZipFile

import pytest
from openpyxl import Workbook, load_workbook
from pptx import Presentation

from birds.canvas import birddeck
from birds.harness import deckrender


def _charts(path):
    return [s.chart for slide in Presentation(path).slides for s in slide.shapes if s.has_chart]


@pytest.mark.parametrize("theme", ["corporate", "night"])
def test_wide_workbook_keys_and_negative_columns_use_an_axis_with_units(tmp_path, theme):
    source = Workbook()
    sheet = source.active
    sheet.append(["Mois", "Chiffre d’affaires HT", "Budget prévisionnel"])
    for i in range(1, 13):
        sheet.append([f"M{i}", round(850000 + i * 102084.71, 2), round(932000 + i * 97100.39, 2)])
    source.save(tmp_path / "ventes.xlsx")
    rows = list(load_workbook(tmp_path / "ventes.xlsx", data_only=True).active.values)
    months, ca, budget = zip(*rows[1:], strict=True)
    deck = birddeck.Deck("Ventes", folder=str(tmp_path), theme=theme)
    deck.cover()
    deck.chart("Évolution des ventes", "line", months, dict(zip(rows[0][1:], [ca, budget], strict=True)), unit="€")
    deck.chart("Écart au budget", "column", months, {"Écart": [(i - 5) * 10 for i in range(12)]}, unit="€")
    deck.save()
    path = tmp_path / "out.pptx"
    line, bars = _charts(path)
    for chart in (line, bars):
        assert chart.has_legend and not chart.plots[0].has_data_labels
        assert not chart._chartSpace.xpath(".//c:dTable")
        assert chart.value_axis.tick_labels.number_format == '#,##0 "€"'
    assert line.series[0].marker.style != line.series[1].marker.style
    assert bars.value_axis.minimum_scale is None
    with ZipFile(path) as archive:
        data = archive.read(next(n for n in archive.namelist() if n.endswith("1.xlsx")))
    embedded = list(load_workbook(io.BytesIO(data), data_only=True).active.values)
    assert embedded[0][1:] == rows[0][1:]
    assert embedded[1:] == rows[1:]


def test_tiny_rates_remain_distinct_and_wide_amounts_get_a_live_table(tmp_path):
    deck = birddeck.Deck("Pilotage", folder=str(tmp_path))
    deck.cover()
    cats = list("ABCDEF")
    rates = [0.0207, 0.0264, 0.0321, 0.0378, 0.0436, 0.0493]
    deck.chart("Incidence", "line", cats, {"Taux": rates}, unit="%")
    deck.chart("Montants", "column", cats[:5], {"CA": [1006237.86 + i for i in range(5)]}, unit="€")
    deck.save()
    rates_plot, amounts = _charts(tmp_path / "out.pptx")
    assert rates_plot.series[0].values == tuple(rates)
    assert rates_plot.plots[0].data_labels.number_format == '#,##0.000 "%"'
    assert amounts._chartSpace.xpath(".//c:dTable")
    assert not amounts.plots[0].has_data_labels


@pytest.mark.parametrize("number", [float("nan"), float("inf"), float("-inf")])
def test_bad_workbook_data_fails_with_a_repairable_error(tmp_path, number):
    deck = birddeck.Deck("Budget", folder=str(tmp_path))
    deck.cover()
    deck.chart("Ventes", "column", ["T1", "T2"], {"CA": [12, number]})
    with pytest.raises(birddeck.DeckError, match="finite numbers"):
        deck.save()


def test_four_slide_report_fits_french_punctuation_without_losing_data(tmp_path):
    deck = birddeck.Deck("Ventes au T3", folder=str(tmp_path))
    deck.cover()
    deck.big_number("380 k€", "de ventes cumulées sur T1 à T3", title="L’objectif cumulé est dépassé")
    deck.chart("Réalisé contre objectif", "column", ["T1", "T2", "T3"],
               {"Réalisé": [105, 125, 150], "Objectif": [100, 130, 140]}, unit="k€")
    message = ("Recommandation pour T4 : conserver le rythme de T3, revoir l’objectif de T2, seul trimestre "
               "sous objectif, et arbitrer l’objectif T4 en comité.")
    deck.table("Écarts par trimestre", ["Trimestre", "Réalisé (k€)", "Objectif (k€)", "Écart (k€)"],
               [["T1", 105, 100, 5], ["T2", 125, 130, -5], ["T3", 150, 140, 10]], message=message)
    deck.save()
    path = tmp_path / "out.pptx"
    assert len(_charts(path)[0].series) == 2
    slides = Presentation(path).slides
    assert len(slides) == 4 and any(s.text == message for s in slides[3].shapes if s.has_text_frame)
    assert next(s.table for s in slides[3].shapes if s.has_table).cell(2, 3).text == "-5"
    request = "Créer une présentation de 4 diapositives."
    manifest = json.loads((tmp_path / "deck.json").read_text())
    assert not deckrender.structure_problems(request, manifest)
    manifest["slides"].append({"layout": "closing"})
    issue, = deckrender.structure_problems(request, manifest)
    assert "message= on d.table()" in issue and "delete the d.closing()" in issue

@pytest.mark.parametrize("conclusion,wording", [
    ("Conclus avec une recommandation pour T4.", "T4 · Vérifier les écarts chaque semaine"),
    ("End with a recommendation for Q4.", "Review variances every week in the fourth quarter"),
])
def test_shortening_a_deck_does_not_remove_the_requested_conclusion(conclusion, wording):
    prompt = "4 slides. " + conclusion
    slides = [{"layout": "cover"}, {"layout": "big_number"}, {"layout": "chart"},
              {"layout": "table", "boxes": [{"role": "message", "text": "105 vs 100"}]}]
    manifest = {"slides": slides + [{"layout": "closing", "title": wording}]}
    problem, = deckrender.structure_problems(prompt, manifest)
    assert "name " in problem and "4 explicitly" in problem
    manifest["slides"].pop()
    problem, = deckrender.structure_problems(prompt, manifest)
    assert "Do not add a slide" in problem
    assert not deckrender.structure_problems("4 slides. Ne conclus pas par une recommandation pour T4.", manifest)
    slides[-1]["notes"] = wording
    assert deckrender.structure_problems(prompt, manifest)
    slides[-1]["boxes"][0]["text"] = wording
    manifest["slides"].append({"layout": "sources"})
    assert not deckrender.structure_problems(conclusion, manifest)
