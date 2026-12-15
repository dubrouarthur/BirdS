"""Financial reports keep precise workbook data, labels and native tables."""

import io
import json
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from openpyxl import Workbook, load_workbook
from pptx import Presentation

from birds.canvas import birddeck
from birds.harness import deckrender


def _charts(path):
    return [s.chart for slide in Presentation(path).slides for s in slide.shapes if s.has_chart]


@pytest.mark.parametrize("quarters,series,message,expected", [
    (["T1", "T2", "T3"], {"Ventes": [105, 125, 150], "Objectif": [100, 130, 140]},
     "Ventes sous l'objectif au T1 et T2, au-dessus au T3.", "T1 sales 105 above target 100"),
    (["Q2", "Q1", "Q3"], {"Targets": [130, 100, 140], "Sales": [125, 105, 150]},
     "Sales were above target in Q1, but below in Q2 and Q3.", "Q3 sales 150 above target 140"),
])
def test_chart_takeaway_checked_against_native_points(tmp_path, quarters, series, message, expected):
    deck = birddeck.Deck("Bilan", folder=str(tmp_path))
    deck.cover()
    deck.chart("Bilan", "column", quarters, series, message=message)
    deck.save()
    raw = (tmp_path / "out.pptx").read_bytes()
    manifest = json.loads((tmp_path / "deck.json").read_text())
    slide = manifest["slides"][1]
    slide["data"] = []
    next(b for b in slide["boxes"] if b["role"] == "message")["text"] = "Truncated"
    issue, = deckrender.check(raw, manifest, [], attached=True, suggestions=[])
    assert "slide 2" in issue and expected in issue and "message=" in issue and "unchanged" in issue
    assert not deckrender.check(raw, manifest, [], "Translate the deck.", attached=True, suggestions=[])


@pytest.mark.parametrize("message", [
    "Ventes au-dessus de l’objectif au T1 et T3, sous l’objectif au T2.",
    "Ventes sous l’objectif au T1 et T2 en cumulé.",
    "Si les ventes sont sous l’objectif au T1, revoir la cible.",
    "Marges sous l’objectif au T1.",
    "Ventes sous l’objectif au T1 2025.",
    "Ventes sous l’objectif au T4.",
])
def test_quarter_comparison_leaves_correct_or_ambiguous_messages_alone(message):
    series = {"Ventes": [105, 125, 150], "Objectif": [100, 130, 140]}
    points = [((name, q), value) for name, values in series.items()
              for q, value in zip(["T1", "T2", "T3"], values, strict=True)]
    assert not deckrender._sales_issue({"boxes": [{"role": "message", "text": message}]}, [{"points": points}])


def test_ambiguous_native_series_cannot_contradict_a_sales_claim():
    slide = {"boxes": [{"role": "message", "text": "Sales above target in Q1."}]}
    points = [(("Sales", "Q1"), 90), (("Target", "Q1"), 100)]
    for extra in [(("Sales", "Q1"), 120), (("Forecast", "Q1"), 120), (("Sales", "Q1 2025"), 120)]:
        assert not deckrender._sales_issue(slide, [{"points": [*points, extra]}])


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


def test_single_kpi_uses_the_full_slide_without_losing_detail_or_notes(tmp_path):
    deck = birddeck.Deck("Ventes", folder=str(tmp_path))
    deck.cover()
    deck.kpis("380 k€ réalisés sur 370 k€ visés", [("+10 k€", "écart à l’objectif cumulé", "+2,7 %")],
              message="Le T3 compense le recul observé au T2.", notes="Vérifier en décembre.", kicker="Bilan")
    deck.save()
    slides = Presentation(tmp_path / "out.pptx").slides
    assert len(slides) == 2
    text = " ".join(s.text for s in slides[1].shapes if s.has_text_frame).lower()
    assert all(x in text for x in ("380 k€", "+10 k€", "+2,7 %", "bilan", "écart à l’objectif", "compense"))
    assert "Vérifier en décembre." in slides[1].notes_slide.notes_text_frame.text
    assert json.loads((tmp_path / "deck.json").read_text())["slides"][1]["layout"] == "big_number"


def test_single_kpi_rejects_text_without_a_figure(tmp_path):
    deck = birddeck.Deck("Ventes", folder=str(tmp_path))
    deck.cover()
    deck.kpis("Bilan", [("beaucoup", "clients")])
    with pytest.raises(birddeck.DeckError, match="holds no figure"):
        deck.save()


def test_new_report_does_not_invent_a_year_for_an_undated_workbook():
    ctx = SimpleNamespace(request="Create a deck from accounts.xlsx", fetched=[["file", "Q1 105 Q2 125 Q3 150"]])
    cover = {"layout": "cover", "title": "Quarterly update 2024"}
    manifest = {"slides": [cover]}
    assert "2024" in deckrender.unsupported_cover_year(ctx, manifest)
    cover["title"] = "Quarterly update 2024 k€"
    assert not deckrender.unsupported_cover_year(ctx, manifest)
    cover.update(title="Sales", boxes=[{"role": "kicker", "text": "T1 2025"}])
    assert "2025" in deckrender.unsupported_cover_year(ctx, manifest)
    ctx.said = "Reporting period 2025"
    assert not deckrender.unsupported_cover_year(ctx, manifest)
    ctx.said = ""
    ctx.fetched[0][1] += " T4 2025"
    assert not deckrender.unsupported_cover_year(ctx, manifest)


@pytest.mark.parametrize("brief", [
    "Prépare une présentation modifiable de quatre diapositives pour la direction. "
    "Ventes en milliers d’euros du T1 au T4 : 42, 59, 51, 76. Objectifs : 45, 50, 55, 60.",
    "Build a presentation for the board. Q1–Q4 sales in k€: 42, 59, 51, 76. Targets: 45, 50, 55, 60.",
])
def test_undated_quarterly_brief_and_review_use_the_periods_supplied(brief):
    hint = deckrender.draft_hint(brief)
    assert "undated" in hint and "next period" in hint
    assert "42" not in hint
    ctx = SimpleNamespace(request=brief)
    manifest = {"slides": [
        {"layout": "cover", "title": "Studio Frêne · Revue des ventes 2026"},
        {"layout": "kpis", "title": "2026 : 228 k€ vendus"},
        {"layout": "chart", "title": "Réalisé et objectif", "data": ["T1 2026"],
         "boxes": [{"role": "message", "text": "Fixer les objectifs 2027 sur la base des réalisés"}]},
        {"layout": "bullets", "title": "Next steps", "boxes": [
            {"role": "label", "text": "FY2027"},
            {"role": "message", "text": "Valider la trajectoire 2026."},
            {"role": "source", "text": "Audit 2028"},
        ]},
    ]}
    issue = deckrender.reporting_year_issue(ctx, manifest)
    assert "2026 (slides 1, 2, 4)" in issue and "2027 (slides 3, 4)" in issue
    assert "2028" not in issue and "Frêne" not in issue
    for evidence in ({"said": "Q1–Q4 2026"}, {"fetched": [["file", "FY 2026"]]},
                     {"request": brief + " Exercice 2026."}, {"request": brief + " Add a fictional scenario."},
                     {"request": "Translate the deck."}, {"request": "Compare the T1 and T4 bus routes 44 and 51."}):
        assert not deckrender.reporting_year_issue(SimpleNamespace(**{"request": brief, **evidence}), manifest)


def test_reporting_years_do_not_treat_measures_and_metadata_as_dates():
    ctx = SimpleNamespace(request="Create a slide. Q1 to Q4 sales in euro: 311, 490, 520, 705.")
    manifest = {"slides": [{"layout": "kpis", "title": "2026 € de ventes", "boxes": [
        {"role": "value", "text": "2026"}, {"role": "message", "text": "Sales 2026 units"},
        {"role": "item", "text": "Objectifs 2027,50 €"}, {"role": "kicker", "text": "T4 2028 k€"},
    ], "notes": "Ventes 2029"}, {"layout": "sources", "title": "Résultats 2030"}]}
    assert not deckrender.reporting_year_issue(ctx, manifest)


def test_comparison_brief_helps_the_first_draft_without_padding_short_decks():
    question = "Fais une présentation sur les sapins de noels en plastique ou des vrais ? un choix difficile"
    for brief in (question, "Prépare-moi un diaporama pour comparer ces solutions",
                  "Make a presentation comparing transport options"):
        hint = deckrender.draft_hint(brief)
        assert "decision rule" in hint and "one shared criterion per row" in hint
        assert "at least" not in hint and "2-6" not in hint
    assert not deckrender.draft_hint(question + ", très courte")
    assert "exactly 3 slides" in deckrender.draft_hint(question + ", en 3 slides")
    assert not deckrender.draft_hint("Modifie la présentation sur le choix du matériau")
    line = "La décision dépend du nombre de saisons où le sapin sera réutilisé."
    slides = [{"boxes": [{"role": "message", "text": msg}]} for msg in (line, line.upper())]
    assert "slide 2: takeaway repeats slide 1" in deckrender.editorial_issues({"slides": slides})[0]
    assert not deckrender.editorial_issues({"slides": slides}, "Répète le même slogan")


def test_draft_budget_matches_count_guard_and_keeps_conclusion():
    hint = deckrender.draft_hint("Prépare cinq diapositives. Termine avec une action pour T2.")
    assert "exactly 5 slides" in hint and "only 4 more" in hint and "T2" in hint and "message=" in hint
    hint = deckrender.draft_hint("Create a six-slide presentation. End with a recommendation for Q1.")
    assert "Q1" in hint and "on slide 6" in hint and "total target" not in hint
    for ask in ("Prépare 5 diapositives avec l’écart au budget total.",
                "Make seven slides on the overall variance against our forecast."):
        assert "total target and signed difference" in deckrender.draft_hint(ask)
    for ask in ("Crée 4 à 6 diapositives", "Fais environ 6 diapos", "Make up to 5 slides",
                "Make 5 slides of content", "Corrige les 2 diapositives", "Fais une diapo de plus",
                "Crée un titre et ajoute 3 diapos", "Summarize these 8 slides"):
        assert not deckrender.draft_hint(ask), ask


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


def test_cumulative_kpis_use_visible_costs_not_target_or_stale_log(tmp_path):
    deck = birddeck.Deck("Ventes", folder=str(tmp_path))
    deck.cover()
    deck.kpis("Cumul sur les trois trimestres", [
        ("380", "ventes cumulées", "objectif cumulé : 370"),
        ("120", "bénéfice cumulé", "coûts cumulés : 240"),
        ("31,58 %", "marge globale", "bénéfice / ventes"),
    ])
    deck.save()
    path = tmp_path / "out.pptx"
    original = path.read_bytes()
    manifest = json.loads((tmp_path / "deck.json").read_text())
    for box in manifest["slides"][1]["boxes"]:
        box["text"] = "stale"
    issue, = deckrender.check(original, manifest, [], attached=True, suggestions=[])
    assert "slide 2" in issue and "sales 380 minus costs 240 gives profit 140" in issue and "36.84%" in issue
    assert not deckrender.check(original, manifest, [], "Translate the deck.", attached=True, suggestions=[])
    assert not deckrender.check(original, manifest, [], previous=manifest, suggestions=[])
    deck = Presentation(path)
    replacements = {"120": "140", "31,58 %": "36,84 %"}
    for shape in deck.slides[1].shapes:
        if shape.has_text_frame and shape.text in replacements:
            shape.text = replacements[shape.text]
    fixed = io.BytesIO()
    deck.save(fixed)
    assert not deckrender.check(fixed.getvalue(), manifest, [], attached=True, suggestions=[])


@pytest.mark.parametrize("items,expected", [
    ([("380 k€", "Sales"), ("240 k€", "Costs"), ("120 k€", "Profit")], True),
    ([("$380", "Total sales"), ("$240", "Total costs"), ("$140", "Total profit"),
      ("31.58%", "Overall margin", "Profit / sales")], True),
    ([("10,50 €", "Ventes totales"), ("20,00 €", "Coûts totaux"), ("−9,50 €", "Bénéfice total"),
      ("90,48 %", "Marge sur ventes")], True),
    ([("10,50 €", "Ventes totales"), ("20,00 €", "Coûts totaux"), ("−9,50 €", "Bénéfice total"),
      ("−90,48 %", "Marge sur ventes")], False),
    ([("380", "Ventes"), ("240", "Coûts"), ("140", "Bénéfice"), ("37 %", "Marge", "Bénéfice / ventes")], False),
    ([("380", "Sales"), ("240", "Costs"), ("139", "Profit")], False),
    ([("380", "Sales"), ("240", "Costs"), ("120", "Net profit")], False),
    ([("380", "Sales"), ("240", "Costs"), ("120", "Profit", "Q1 only")], False),
    ([("380", "Sales"), ("240", "Costs"), ("120", "Profit", "Costs: 260")], False),
    ([("380", "Sales"), ("240", "Costs"), ("120", "Total profit")], False),
    ([("380", "Total sales"), ("240", "Cumulative costs"), ("120", "Total profit")], False),
    ([("380", "Sales"), ("240", "Costs"), ("120", "Profit"), ("42", "Sales")], False),
    ([("380 €", "Sales"), ("240 k€", "Costs"), ("120 €", "Profit")], False),
    ([("380", "Sales"), ("240", "Costs"), ("120 €", "Profit")], False),
    ([("1,380", "Sales"), ("240", "Costs"), ("120", "Profit")], False),
    ([("0", "Sales"), ("240", "Costs"), ("120", "Profit")], False),
    ([("380", "Sales", "Target: 370"), ("120", "Profit"), ("31.58%", "Margin", "Profit / sales")], False),
    ([("380", "Sales"), ("240", "Costs"), ("140", "Profit"), ("58%", "Margin", "Profit / costs")], False),
    ([("380", "Sales"), ("240", "Costs"), ("140", "Profit"), ("58%", "Margin")], False),
    ([("380", "Sales"), ("240", "Costs"), ("140", "Profit", "Profit / sales"), ("58%", "Margin")], False),
])
def test_profit_check_requires_unambiguous_comparable_cards(items, expected):
    boxes = [{"role": role, "text": text, "x": i, "y": j, "w": 1, "h": 1}
             for i, item in enumerate(items)
             for j, (role, text) in enumerate(zip(("value", "label", "detail"), item, strict=False))]
    assert bool(deckrender._kpi_issue({"boxes": boxes}, boxes)) is expected
    assert not deckrender._kpi_issue({"boxes": boxes}, boxes[:-1])


def _sales_book(folder, rows=None, formula="=[Ventes]-[Coûts]", fmt="num"):
    from birds.canvas import birdsheet
    from birds.harness import doccode

    dest = folder / "bird_out"
    dest.mkdir(exist_ok=True)
    b = birdsheet.Book("Ventes", folder=str(dest))
    s = b.sheet("Détail")
    rows = rows or [("T1", 105, 70, 100), ("T2", 125, 80, 130), ("T3", 150, 90, 140)]
    s.table("Detail", ["Période", "Ventes", "Coûts", "Objectif", "Bénéfice"],
            [[*row, formula] for row in rows], formats={"Coûts": fmt}, total=True)
    b.save("sales.xlsx")
    path = dest / "sales.xlsx"
    data = path.read_bytes()
    manifest = json.loads((dest / "book.json").read_text())
    path.write_bytes(doccode.embed(data, "b.save()", {**manifest, "fp": doccode.fingerprint(data)}, "xlsx"))
    return path.relative_to(folder).as_posix()


def _sales_deck(folder, profit="135", margin="35,55 %", unit=""):
    d = birddeck.Deck("Ventes", folder=str(folder))
    d.cover()
    d.chart("Trimestres", "column", ["T1", "T2", "T3"],
            {"Ventes": [105, 125, 150], "Objectif": [100, 130, 140]}, unit=unit)
    d.kpis("Cumuls sur les trois périodes", [
        ("380", "ventes cumulées"), ("370", "objectif cumulé"),
        (profit, "bénéfice (ventes − coûts)"), (margin, "marge globale (bénéfice / ventes)"),
    ], message=f"La marge globale est de {margin}.")
    d.save()
    return (folder / "out.pptx").read_bytes(), json.loads((folder / "deck.json").read_text())


def test_undisplayed_costs_require_matching_native_chart_and_same_turn_workbook(tmp_path):
    ctx = SimpleNamespace(workspace=tmp_path, files=[_sales_book(tmp_path)])
    raw, manifest = _sales_deck(tmp_path)
    for box in manifest["slides"][2]["boxes"]:
        box["text"] = "stale"
    issue, = deckrender.check(raw, manifest, [], ctx=ctx, suggestions=[])
    assert "slide 3" in issue and "profit 140" in issue and "36.84%" in issue and "message=" in issue
    assert not deckrender.check(raw, manifest, [], "Translate the deck.", ctx=ctx, attached=True, suggestions=[])
    assert not deckrender.check(raw, manifest, [], ctx=ctx, previous=manifest, suggestions=[])
    assert not deckrender.check(*_sales_deck(tmp_path, "140", "36,84 %"), [], ctx=ctx, suggestions=[])
    assert deckrender.check(*_sales_deck(tmp_path, "140"), [], ctx=ctx, suggestions=[])
    assert not deckrender.check(*_sales_deck(tmp_path, unit="k€"), [], ctx=ctx, suggestions=[])
    ctx.files.append("bird_out/second.xlsx")
    assert not deckrender.check(raw, manifest, [], ctx=ctx, suggestions=[])
    ctx.files.clear()
    assert not deckrender.check(raw, manifest, [], ctx=ctx, suggestions=[])


@pytest.mark.parametrize("changes", [
    {"rows": [("T1", 125, 70, 100), ("T2", 105, 80, 130), ("T3", 150, 90, 140)]},
    {"rows": [("T1", 105, 70, 130), ("T2", 125, 80, 100), ("T3", 150, 90, 140)]},
    {"rows": [("T1", 105, 70, 100), ("T2", 125, 80, 130), ("T2", 150, 90, 140)]},
    {"rows": [("T1", 105, 70, 100), ("T2", 125, 80, 130), ("T3", 150, 90, 140), ("T4", 0, 0, 0)]},
    {"formula": "=[Ventes]-[Objectif]"},
    {"fmt": "eur"},
])
def test_unrelated_or_ambiguous_sheet_is_not_a_source_of_profit(tmp_path, changes):
    ctx = SimpleNamespace(workspace=tmp_path, files=[_sales_book(tmp_path, **changes)])
    assert not deckrender.check(*_sales_deck(tmp_path), [], ctx=ctx, suggestions=[])


def test_aggregate_profit_does_not_imply_a_margin_denominator(tmp_path):
    ctx = SimpleNamespace(workspace=tmp_path, files=[_sales_book(tmp_path)])
    raw, manifest = _sales_deck(tmp_path)
    shapes = deckrender._shapes(raw)
    for box in shapes[-1]:
        if box["text"].startswith("bénéfice ("):
            box["text"] = "bénéfice cumulé"
        if box["text"].startswith("marge globale"):
            box["text"] = "marge globale"
    issue = deckrender._workbook_issue(ctx, manifest["slides"], shapes)
    assert "profit 140" in issue and "%" not in issue
    next(box for box in shapes[-1] if box["text"] == "135")["text"] = "140"
    assert not deckrender._workbook_issue(ctx, manifest["slides"], shapes)


def test_make_deck_repairs_profit_from_workbook_before_first_publication(tmp_path, monkeypatch):
    from birds.harness import deckcode, guard, runner
    from birds.harness.config import Config, Context

    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None)
    ctx.request = "Prépare trois diapositives avec un graphique et les cumuls."
    rel = _sales_book(tmp_path)
    ctx.files.append(rel)
    original = (tmp_path / rel).read_bytes()
    # Stand in for the transport only. Validate native documents and exercise the real delivery gate.
    script = '''from birddeck import Deck
d = Deck("Ventes")
d.cover()
d.chart("Trimestres", "column", ["T1", "T2", "T3"],
        {"Ventes": [105, 125, 150], "Objectif": [100, 130, 140]})
d.kpis("Cumuls sur les trois périodes", [("380", "ventes cumulées"), ("370", "objectif cumulé"),
       ("135", "bénéfice (ventes − coûts)"), ("35,55 %", "marge globale (bénéfice / ventes)")])
d.save()'''

    def execute(cfg, code, **kwargs):
        if "from birddeck import Deck" in code:
            if '("140", "bénéfice' in code and "36,84 %" in code:
                _sales_deck(tmp_path, "140", "36,84 %")
            else:
                _sales_deck(tmp_path)
        return {"exit_code": 0}

    monkeypatch.setattr(runner, "configured", lambda *_: True)
    monkeypatch.setattr(runner, "session_of", lambda *_: "test")
    monkeypatch.setattr(runner, "put_file", lambda *_: None)
    monkeypatch.setattr(runner, "execute", execute)
    monkeypatch.setattr(runner, "get_file", lambda cfg, session, name: (tmp_path / name).read_bytes())
    monkeypatch.setattr(deckrender, "render", lambda *_: [])
    with pytest.raises(guard.ToolError, match=r"slide 3: .*profit 140.*36\.84%"):
        deckcode.run(None, {"code": script}, None, ctx)
    assert ctx.files == [rel]
    deckcode.run(None, {"replace": [{"old": "135", "new": "140"}, {"old": "35,55", "new": "36,84"}]}, None, ctx)
    assert len(ctx.files) == 2 and (tmp_path / rel).read_bytes() == original
    result = tmp_path / ctx.files[-1]
    assert deckcode.embedded(result.read_bytes())[1]["defects"] == []
    assert any(s.has_text_frame and s.text == "36,84 %" for s in Presentation(result).slides[2].shapes)


@pytest.mark.parametrize("message,expected", [
    ("Ventes cumulées : 380 contre un objectif de 370 (+10,81 %).", "(380 - 370) / 370 = +2.70%"),
    ("Total sales: 380 vs. target 370 (−2.70%).", "(380 - 370) / 370 = +2.70%"),
    ("Ventes totales : 380 contre l’objectif de 370 (2,70 % de l’objectif).", "380 / 370 = 102.70%"),
    ("Cumulative sales: 380 units against a target of 370 units (target attainment: 103.15%).",
     "380 / 370 = 102.70%"),
])
def test_cumulative_variance_and_attainment_check_real_chart_message(tmp_path, message, expected):
    deck = birddeck.Deck("Ventes", folder=str(tmp_path))
    deck.cover()
    deck.chart("Ventes et objectif", "column", ["T1", "T2", "T3"],
               {"Objectif": [100, 130, 140], "Ventes": [105, 125, 150]}, message=message, unit="unités")
    deck.save()
    raw = (tmp_path / "out.pptx").read_bytes()
    manifest = json.loads((tmp_path / "deck.json").read_text())
    next(b for b in manifest["slides"][1]["boxes"] if b["role"] == "message")["text"] = "stale"
    issue, = deckrender.check(raw, manifest, [], attached=True, suggestions=[])
    assert expected in issue and "slide 2" in issue and "message=" in issue and "notes=" in issue
    assert not deckrender.check(raw, manifest, [], "Traduis cette présentation.", attached=True, suggestions=[])
    assert not deckrender.check(raw, manifest, [], previous=manifest, suggestions=[])


@pytest.mark.parametrize("message", [
    "Ventes cumulées : 380 contre un objectif de 370 (+2,70 %).",
    "Ventes cumulées : 380 contre un objectif de 370 (+2,7 %).",
    "Ventes cumulées : 380 contre un objectif de 370 (+3 %).",
    "Ventes cumulées : 380 contre un objectif de 370 (102,7 % de l’objectif).",
    "Cumulative sales: 380 versus the target of 370 (103% of target).",
    "Total sales 380 vs target 370 (10.81%).",
    "Total sales: 380 vs target 370 (+10.81% year over year).",
    "Cumulative sales: 380 vs target 370 (+10.81% of target).",
    "Total sales: 380 vs target 375 (+10.81%).",
    "Total sales: 385 vs target 370 (+10.81%).",
    "Total sales: 380 vs target 370 units (+10.81%).",
    "Total sales: 380 vs target 370 (+10.81 pp).",
    "If total sales: 380 vs target 370 (+10.81%).",
])
def test_no_variance_warning_for_rounding_or_ambiguous_baseline(message):
    pairs = {"q1": {"sales": 180, "target": 200}, "q2": {"sales": 200, "target": 170}}
    assert not deckrender._cumulative_issue(message.casefold().replace("’", "'").removesuffix("."), pairs)


def test_native_variance_requires_complete_series_consistent_units_and_positive_denominator():
    slide = {"boxes": [{"role": "message", "text": "Total sales: 90 vs target 100 (+10%)."}]}
    points = [(("Sales", "Q1"), 40), (("Sales", "Q2"), 50), (("Target", "Q1"), 100), (("Target", "Q2"), 0)]
    chart = {"points": points, "plain_units": True}
    assert "-10.00%" in deckrender._sales_issue(slide, [chart])
    for charts in ([chart, chart], [{**chart, "plain_units": False}], [{**chart, "points": points[:-1]}],
                   [{**chart, "points": [*points, points[-1]]}]):
        assert not deckrender._sales_issue(slide, charts)
    slide["boxes"][0]["text"] = "Total sales: 90 vs target 100 (-10%)."
    assert not deckrender._sales_issue(slide, [chart])
    slide["boxes"][0]["text"] = "Total sales: 90 vs target 0 (+10%)."
    points[2] = (("Target", "Q1"), 0)
    assert not deckrender._sales_issue(slide, [chart])
