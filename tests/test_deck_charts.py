"""Charts in decks and documents that are true and make sense (birds/harness/chartsense.py, docs/CHARTS.md
§ Présentations et documents): no chart of figures no one gave (even under a source the writer typed), one set of
rules for every path (canvas writer, official series, office files), one layout for the preview, the .pptx and the
.docx, the source and its licence everywhere, a text alternative, palettes that read on every theme."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from birds.canvas import dsl, figures
from birds.canvas import progressive as pg
from birds.harness import chartsense as cs

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_deck_charts as bench  # noqa: E402


def chart(kind, rows, unit="", cols=None, title="T"):
    return {"t": "chart", "type": kind, "unit": unit, "title": title, "columns": cols or ["", unit or "Valeur"],
            "rows": rows}  # fmt: skip


# ------------------------------------------------------------------ P0-A: no invented chart, no fake source


def test_a_source_the_writer_types_never_vouches_for_its_figures():
    block = {"parts": [{**chart("bar", [["A", 42.0], ["B", 57.0]], "%"), "source": "INSEE"}]}
    assert pg.check_figures(block, set(), "deck") == 1 and block["parts"] == []  # the audit's probe3
    doc = dsl.parse('# Le vélo\n::: chart type=bar unit="%" source="INSEE"\n2019: 3\n2021: 5\n:::', "deck")
    part = doc["blocks"][0]["parts"][0]
    assert part["t"] == "chart" and part["source"] == "" and "origin" not in part


def test_a_series_the_harness_fetched_keeps_its_source_and_licence():
    part, _ = bench._pipeline()[1].statistics(pg.Item(title="x", visual="chart", data="statistics",
                                                      indicator="unemployment"))  # fmt: skip
    assert part["origin"] == "statistics" and part["src"]["licence"].startswith("Eurostat, réutilisation")
    assert part["source"].startswith("Eurostat (une_rt_a) · réutilisation autorisée avec mention de la source")
    block = {"parts": [part]}
    assert pg.check_figures(block, set(), "deck") == 0  # the harness's own series is not re-audited
    assert figures.check({"blocks": [{"parts": [part]}]}, "", None) == 0
    assert part["headline"] and part["alt"].startswith("Courbe")


def test_the_writer_cannot_claim_a_harness_origin():
    doc = dsl.parse('# X\n::: chart origin="statistics" type=bar\nA: 1\nB: 2\n:::', "deck")
    assert "origin" not in doc["blocks"][0]["parts"][0]


# ------------------------------------------------------------------ P0-B: one set of rules


@pytest.mark.parametrize(("part", "request_", "kind", "note"), [
    (chart("pie", [[f"Ville {i}", 30 - i] for i in range(12)]), "", "bar", "pie_to_bar:slices"),
    (chart("pie", [["2021", 1.2], ["2022", 1.5], ["2023", 1.9]], "M€"), "", "line", "pie_to_line:time"),
    (chart("line", [["T1", 120], ["T2", 150], ["T3", 170], ["T4", 210]]), "", "bar", "line_to_bar:categories"),
    (chart("line", [["T1", 120], ["T2", 150], ["T3", 170], ["T4", 210]]), "en courbe", "line", None),
    (chart("pie", [["Loyer", 40], ["Salaires", 45], ["Divers", 15]], "%"), "", "pie", None),
    (chart(None, [["2019", 10], ["2020", 12], ["2021", 15]]), "", "line", "type_from_data:line"),
])  # fmt: skip
def test_the_type_fits_the_data(part, request_, kind, note):
    out, notes = cs.sense(part, "fr", request_)
    assert out["type"] == kind
    assert note is None and not [n for n in notes if not n.startswith("sorted")] or note in notes
    assert not cs.guard({**out, "src": {"label": "user"}}, request_)


def test_a_total_row_goes_and_categories_are_sorted():
    out, notes = cs.sense(chart("bar", [["Loyer", 40], ["Salaires", 45], ["Divers", 15], ["Total", 100]]))
    assert [r[0] for r in out["rows"]] == ["Salaires", "Loyer", "Divers"]
    assert "total_dropped:Total" in notes and "sorted_by_value" in notes


def test_periods_keep_their_order_and_at_most_four_series():
    out, _ = cs.sense(chart("bar", [["T1", 3], ["T2", 1], ["T3", 2]]))
    assert [r[0] for r in out["rows"]] == ["T1", "T2", "T3"]
    wide = chart("bar", [["Lun", 1, 2, 3, 4, 5, 6]], cols=["", "a", "b", "c", "d", "e", "f"])
    out, notes = cs.sense(wide)
    assert len(out["columns"]) == 5 and "series_cut:4" in notes


def test_mixed_units_stay_a_table():
    doc = dsl.parse("# Indicateurs\n::: chart\nMarge: 31 %\nCA: 1,2 M€\nClients: 450\n:::", "doc")
    assert doc["blocks"][0]["parts"][0].get("mixed") is True
    repairs: list[str] = []
    cs.settle_doc(doc, "", "fr", repairs)
    assert doc["blocks"][0]["parts"][0]["t"] == "table" and "kept as a table" in repairs[0]


def test_a_header_of_years_puts_time_along_the_axis():
    doc = dsl.parse("# P\n::: chart\n| | 2019 | 2020 | 2021 | 2022 |\n| A | 1 | 2 | 3 | 4 |\n| B | 2 | 3 | 4 | 5 |\n:::")
    part = doc["blocks"][0]["parts"][0]
    assert part["columns"] == ["", "A", "B"] and [r[0] for r in part["rows"]] == ["2019", "2020", "2021", "2022"]


def test_a_chart_kept_from_the_version_before_is_not_reshaped_again():
    base = {"blocks": [{"id": "b1", "parts": [{**chart("bar", [["C", 1], ["A", 3], ["B", 2]]), "origin": "user",
                                               "src": {"label": "user"}}]}]}  # fmt: skip
    doc = {"blocks": [{"id": "b1", "parts": [chart("bar", [["C", 1], ["A", 3], ["B", 2]])]}]}
    assert cs.settle_doc(doc, "", "fr", [], base) == 0
    part = doc["blocks"][0]["parts"][0]
    assert [r[0] for r in part["rows"]] == ["C", "A", "B"] and part["origin"] == "user"  # the person's own order


def test_the_planner_chooses_the_type_and_the_guard_keeps_it_honest():
    plan = {"title": "Chômage", "audience": "élus", "message": "m", "slides": [
        {"title": f"S{i}", "intent": "x", "layout": "bullets", "visual": "none", "data": "none"} for i in range(4)
    ] + [{"title": "Le chômage", "intent": "x", "layout": "chart", "visual": "chart", "data": "statistics",
          "indicator": "unemployment", "places": "France", "chart_type": "pie"}]}  # fmt: skip
    import json

    o = pg.parse_outline(json.dumps(plan), "deck", "présentation sur le chômage en France", "fr", [])
    it = o.items[-1]
    assert it.chart_type == "pie" and "chart_type" in pg.schema("deck")["properties"]["slides"]["items"]["properties"]
    part, _ = bench._pipeline()[1].statistics(it)
    assert part["type"] == "line"  # a pie of years is a known false trigger: the series stays a line


# ------------------------------------------------------------------ P1: one layout, every renderer


def test_look_is_decided_once():
    assert cs.look(chart("bar", [["Auvergne-Rhône-Alpes", 3], ["Bretagne", 5]]))["orient"] == "h"
    assert cs.look(chart("bar", [[f"C{i}", i] for i in range(10)]))["orient"] == "h"
    lk = cs.look(chart("bar", [["A", 80], ["B", 95]]))
    assert lk["ymin"] == 0 and lk["orient"] == "v" and lk["labels"] == "values"
    lk = cs.look(chart("line", [["2020", 8.1], ["2021", 7.9], ["2022", 7.4]], "%"))
    assert lk["break"] is True and lk["ymin"] <= 7.4 and lk["ymax"] >= 8.1
    assert cs.look(chart("line", [[str(2000 + i), i] for i in range(20)]))["labels"] == "axis"


def test_headlines_are_true_statements_on_the_figures():
    part = chart("line", [["2020", 8.1], ["2021", 7.9], ["2022", 7.4]], "%", ["", "Le chômage"])
    assert cs.headlines(part, "fr")[0] == "Le chômage recule de 0,7 pt depuis 2020"
    assert cs.headlines(part, "en")[0] == "Le chômage falls by 0.7 pt since 2020"
    bars = chart("bar", [["Paris", 120], ["Lyon", 80], ["Nice", 45]])
    assert cs.headlines(bars, "fr")[0] == "Paris en tête avec 120"
    assert "2,7 × Nice" in cs.headlines(bars, "fr")[1]


def test_the_text_alternative_says_everything_and_the_source_names_its_licence():
    part, _ = cs.finish({**chart("line", [["2015", 10.4], ["2024", 7.3]], "%", ["", "France"], "Chômage"),
                         "src": {"label": "Eurostat", "dataset": "une_rt_a", "licence": "CC BY 4.0"}})  # fmt: skip
    assert part["alt"] == ("Courbe « Chômage ». 2 points. De 7,3 % à 10,4 %. 2015 → 2024. France recule de "
                           "3,1 pt depuis 2015. Source : Eurostat (une_rt_a) · CC BY 4.0.")  # fmt: skip
    assert cs.source_line({"label": "user"}, "en") == "Source: your figures"
    assert cs.source_line(cs.src_of({"source": "model"})) == ""  # the provenance keywords are never printed


def test_office_files_never_carry_a_chart_of_the_models_own_figures_and_always_name_the_licence():
    for case in bench.OFFICE:
        assert bench.office_ok(case), case


def test_pptx_chart_has_alt_text_and_the_previews_orientation(tmp_path):
    from pptx import Presentation

    from birds.harness import office_media as om
    from birds.harness.office_deck import build

    spec = {"title": "Régions", "type": "bar", "unit": "", "columns": ["", "V"], "source": "request",
            "rows": [["Auvergne-Rhône-Alpes", 42], ["Provence-Alpes-Côte d'Azur", 35]]}  # fmt: skip
    media = [om.chart_media(spec, "c1")]
    assert media[0].spec["look"]["orient"] == "h" and media[0].spec["src"] == {"label": "user", "dataset": "",
                                                                                 "url": "", "licence": ""}  # fmt: skip
    build(tmp_path / "d.pptx", "R", [{"title": "Les régions", "chart": "c1"}], "", "fr", {}, media=media)
    shapes = [sh for s in Presentation(str(tmp_path / "d.pptx")).slides for sh in s.shapes]
    gf = next(sh for sh in shapes if getattr(sh, "has_chart", False) and sh.has_chart)
    assert str(gf.chart.chart_type).startswith("BAR_CLUSTERED")
    assert gf._element.nvGraphicFramePr.cNvPr.get("descr").startswith("Barres horizontales « Régions »")
    assert any("Source : vos chiffres" in sh.text_frame.text.replace("\xa0", " ") for sh in shapes if sh.has_text_frame)


def test_office_bullets_are_charted_only_from_figures_the_run_holds():
    from birds.harness.office_plan import expand_deck

    slide = {"title": "Ventes", "bullets": ["2021 : 120 k€", "2022 : 150 k€", "2023 : 170 k€", "2024 : 210 k€"]}
    out, _ = expand_deck("D", [dict(slide)], [], "fr", None, {"known": "fais un deck sur les ventes", "user": ""})
    assert out[0].get("layout") != "chart"  # figures no one gave: they stay text
    said = "ventes 2021 120 k€, 2022 150 k€, 2023 170 k€, 2024 210 k€"
    out, _ = expand_deck("D", [dict(slide)], [], "fr", None, {"known": said, "user": said})
    assert out[0]["layout"] == "chart" and out[0]["chart"]["src"] == {"label": "user"}
    assert out[0]["chart"]["type"] == "line" and out[0]["chart"]["headline"]


def test_doc_png_follows_the_look(tmp_path):
    from PIL import Image

    from birds.harness.office_media import chart_png

    spec = {"type": "bar", "columns": ["", "V"], "rows": [["Auvergne-Rhône-Alpes", 42], ["Bretagne", None]],
            "unit": "k€", "look": {"orient": "h", "ymin": 0, "ymax": 50, "step": 10}}  # fmt: skip
    png = chart_png(spec, ["1E5BD8"])
    (tmp_path / "c.png").write_bytes(png)
    assert Image.open(tmp_path / "c.png").size == (1600, 820)
    line = {"type": "line", "columns": ["", "V"], "rows": [["2019", 1], ["2020", None], ["2021", 3]], "unit": "%"}
    assert chart_png(line, ["1E5BD8"])  # a gap: two pieces of line, never a fall to zero


def _ratio(a: str, b: str) -> float:
    def lum(h):
        c = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_office_theme_series_colours_read_on_their_background():
    from birds.harness import office

    for name, theme in office.THEMES.items():
        for c in theme["CHART"].split(",")[:5]:
            assert _ratio(c, theme["BG"]) >= 3, (name, c)


def test_the_bench_family_passes_in_full():
    got = bench.score()
    assert got["writer"][0] == got["writer"][1] and got["stats"] == (2, 2) and got["office"] == (3, 3)
    assert got["invented_charts_shown"] == 0 and got["charts_passing_guard"][0] == got["charts_passing_guard"][1]


def test_a_deck_with_a_chart_offers_steps_about_it():
    from birds.canvas import turn
    from birds.harness import nextsteps

    part = {**chart("line", [["2015", 10.4], ["2024", 7.3]], "%", ["", "France"], "Chômage"), "origin": "statistics"}
    doc = {"kind": "deck", "theme": "corporate", "blocks": [{"id": "b1", "title": "Le chômage", "parts": [part]}]}
    steps = nextsteps.demo("deck", "fr", doc, "fais une présentation sur le chômage")
    assert 2 <= len(steps) <= 3
    assert [s["label"] for s in steps[:2]] == ["Commente le graphique", "Passe le graphique en barres"]
    assert nextsteps.demo("deck", "en", doc, "a deck")[0]["label"] == "Comment on the chart"
    plain = {**doc, "blocks": [{"id": "b1", "title": "X", "parts": [{"t": "text", "text": "x"}]}]}
    assert all("graphique" not in s["label"] for s in nextsteps.demo("deck", "fr", plain, "x"))
    assert "graphique « Chômage » (courbe, 2 points)" in turn.describe({"doc": doc, "version": 2}, "fr")


# ------------------------------------------------------------------ review: provenance and language kept on every path


def _official():
    part, _ = bench._pipeline()[1].statistics(pg.Item(title="x", visual="chart", data="statistics",
                                                      indicator="unemployment"))  # fmt: skip
    return part


def test_an_official_chart_redrawn_by_the_writer_keeps_its_source_and_licence():
    from birds.web import canvas_web

    base = dsl.validate({"kind": "deck", "title": "T", "lang": "fr",
                         "blocks": [{"id": "b1", "title": "Le chômage", "parts": [_official()]}]})  # fmt: skip
    # « Passe le graphique en barres »: the writer rewrites the block in the DSL, which never carries a source
    text = "\n".join(dsl._part_dsl(base["blocks"][0]["parts"][0])).replace("type=line", "type=bar")
    new = dsl.parse("# Le chômage\n" + text, "deck")["blocks"][0]["parts"][0]
    assert new["type"] == "bar" and not new["source"] and "origin" not in new
    doc = {**base, "blocks": [{"id": "b1", "title": "Le chômage", "parts": [new]}]}
    words = "passe le graphique en barres"
    assert canvas_web.settle_charts(doc, words, base, "fr", [], words=words) == 0
    p = dsl.validate(doc)["blocks"][0]["parts"][0]
    assert p["type"] == "bar" and p["origin"] == "statistics" and p["src"]["label"] == "Eurostat"
    assert "réutilisation autorisée" in p["source"] and p["columns"][1] == "France"
    assert p["headline"].startswith("France") and not cs.guard(p)
    # a figure that is not the official series: no Eurostat credit for it
    other = dsl.parse("# X\n::: chart type=bar unit=\"%\"\n2015: 10,4\n2019: 9\n:::", "deck")["blocks"][0]["parts"][0]
    doc = {**base, "blocks": [{"id": "b1", "title": "X", "parts": [other]}]}
    canvas_web.settle_charts(doc, "2019 9", base, "fr", [], words="")
    assert all(p.get("origin") != "statistics" for b in doc["blocks"] for p in b["parts"])


def test_a_chart_of_the_chat_placed_in_an_english_document_speaks_english():
    from birds.canvas import inserts

    spec = {**{k: v for k, v in bench.UNEMPLOYMENT.items()}, "title": "Unemployment"}
    part = inserts.chart_part(spec)
    assert part["alt"].startswith("Courbe")  # the browser sends no language: French until it is placed
    doc = {"kind": "doc", "lang": "en", "title": "T", "blocks": [{"id": "b1", "title": "Intro",
                                                                    "parts": [{"t": "text", "text": "x"}]}]}  # fmt: skip
    ops, _, _ = inserts.plan("insert this chart into the document", doc, [part], None, "en")
    got = ops[0]["block"]["parts"][0]
    assert got["headline"] == "France falls by 3.1 pt since 2015"
    assert got["alt"].startswith("Line chart") and "Source: Eurostat" in got["alt"]
    assert got["rows"] == part["rows"]  # placed as it is
    mine = inserts.chart_part({"type": "bar", "title": "Sales", "columns": ["", "Sales"], "source": "request",
                               "rows": [["Boston", 40], ["Denver", 25]]})  # fmt: skip
    ops, _, _ = inserts.plan("insert this chart into the document", doc, [mine], None, "en")
    assert ops[0]["block"]["parts"][0]["source"] == "your figures"


def test_office_tables_of_a_tools_series_are_charted_with_its_source():
    from types import SimpleNamespace

    from birds.harness.tools.files import _options

    ctx = SimpleNamespace(request="un document sur le chômage", said="", message="", fetched=[],
                          charts=[{**bench.UNEMPLOYMENT, "source": "data"}], grounding=None)  # fmt: skip
    opts = _options({}, ctx)
    spec = {"type": "line", "unit": "%", "title": "Chômage", "columns": ["", "France"],
            "rows": [["2015", 10.4], ["2019", 8.4], ["2024", 7.3]]}  # fmt: skip
    out = cs.grounded(spec, opts["known"], opts["user"], "fr", opts["series"])
    assert out is not None and out["src"]["label"] == "Eurostat"  # real figures of the run: drawn, credited
    assert "réutilisation autorisée" in cs.source_line(out["src"])
    model = SimpleNamespace(**{**vars(ctx), "charts": [{**spec, "source": "model"}]})
    assert cs.grounded(spec, _options({}, model)["known"], "", "fr") is None  # the model's own chart is no source


def test_germany_is_offered_once_in_both_languages():
    from birds.harness import nextsteps

    part = {**chart("line", [["2015", 10.4], ["2024", 7.3]], "%", ["", "France"], "Chômage"), "origin": "statistics"}
    doc = {"kind": "deck", "theme": "corporate", "blocks": [{"id": "b1", "title": "X", "parts": [part]}]}
    for lang in ("fr", "en"):
        prompt = nextsteps.DEMO_CHART[lang][2][1]
        assert nextsteps._step_fits(prompt, "chart!statistics", doc, "a deck on jobs")
        for words in ("a deck comparing France and Germany", "la France et l'Allemagne"):
            assert not nextsteps._step_fits(prompt, "chart!statistics", doc, words)
        both = {**part, "columns": ["", "France", "Allemagne"], "rows": [["2015", 10.4, 4.6], ["2024", 7.3, 3.4]]}
        doc2 = {**doc, "blocks": [{"id": "b1", "title": "X", "parts": [both]}]}
        assert not nextsteps._step_fits(prompt, "chart!statistics", doc2, "a deck")


def test_the_data_disclosure_is_not_printed():
    css = (Path(__file__).resolve().parents[1] / "birds/web/static/canvas.css").read_text()
    block = css[css.index("@media print {") : css.index("@media print {") + 1400]
    assert ".cv-print .cv-chart-data" in block
