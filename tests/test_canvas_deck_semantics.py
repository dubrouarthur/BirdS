"""When a legacy maker feeds the canvas, every supported fact should survive in editable PowerPoint objects."""

import io

import pytest
from pptx import Presentation

from birds.canvas import convert, dsl, export, layouts, turn
from birds.harness import office_plan


def test_historical_subject_keeps_secondary_measurements_in_native_cells_and_dates_in_a_timeline():
    args = {
        "title": "La tour Eiffel",
        "subtitle": "…",
        "theme": "warm",
        "slides": [
            {"title": "330 m de fer puddlé", "bullets": [
                "Hauteur de 330 m avec ses 116 antennes",
                "Base de 125 m de côté, à 33,5 m au-dessus du niveau de la mer",
                "Premier étage de 4 220 m², pour 2 500 personnes",
            ]},
            {"title": "De 1884 à 1889", "bullets": [
                "1884 : Premiers dessins",
                "28 janvier 1887 : Début des travaux",
                "31 mars 1889 : Inauguration",
            ], "notes": "Comparer les deux étapes du chantier."},
        ],
    }
    doc = convert.from_tool("make_slides", args)
    assert doc["subtitle"] == "" and doc["theme"] == "warm"
    turn.finish_doc(doc, "deck", args["title"], "fr")
    doc = dsl.validate(doc)
    assert layouts.variety(doc) == {"cover": 1, "table": 1, "timeline": 1}
    pptx = Presentation(io.BytesIO(export.export(doc, "pptx", {})[0]))
    cover, facts, dates = pptx.slides
    assert len(cover.shapes) == 1 and cover.shapes.title.text == doc["title"]
    table = next(sh.table for sh in facts.shapes if sh.has_table)
    assert [table.cell(i, 1).text.replace("\u00a0", " ") for i in range(1, 4)] == ["330 m", "125 m", "4 220 m²"]
    assert "116 antennes" in table.cell(1, 2).text and "33,5 m" in table.cell(2, 2).text
    assert "2 500 personnes" in table.cell(3, 2).text.replace("\u00a0", " ")
    assert table.columns[2].width > table.columns[1].width
    assert {"1884", "28 janvier 1887", "31 mars 1889"} <= {x.text for x in dates.shapes if x.has_text_frame}
    assert args["slides"][1]["notes"] in dates.notes_slide.notes_text_frame.text


@pytest.mark.parametrize("placeholder", ["...", " … ", "—", "... …"])
def test_empty_subtitles_removed_from_tool_dsl_and_saved_deck_exports(placeholder):
    doc = dsl.parse("# Model\n- A\n- B", "deck")
    doc.update(title="Model", subtitle=placeholder)
    cover = Presentation(io.BytesIO(export.export(doc, "pptx", {})[0])).slides[0]
    assert len(cover.shapes) == 1
    assert convert.enrich(doc)["subtitle"] == ""
    assert convert.cover_subtitle("Hier… et demain") == "Hier… et demain"


def test_keep_measurements_together_and_refuse_a_lossy_chart():
    parts = convert.slide_parts("Dimensions", ["Height: 125 m", "Area: 88 m²"], "en")
    assert [k["value"] for k in parts[0]["items"]] == ["125 m", "88 m²"]
    rows = ["North: 10 km by road", "West: 20 km by rail", "South: 30 km by road"]
    assert office_plan.series_of("Distances", rows) is None
    assert convert.slide_parts("Distances", rows, "en")[0]["rows"] == [
        ["Item", "Measurement", "Details"],
        ["North", "10 km", "by road"], ["West", "20 km", "by rail"], ["South", "30 km", "by road"],
    ]
    assert office_plan.series_of("Distance", ["A: 10 km", "B: 20 km", "C: 30 km"])["unit"] == "km"
    assert office_plan.series_of("Power", ["A: 10 MW", "B: 20 mW", "C: 30 MW"]) is None
    assert office_plan.series_of("Sales", ["1850: 12", "1860: 14", "1870: 17", "1880: 15"])["type"] == "line"


def test_comparison_ordered_steps_and_historical_dates_do_not_require_specific_topics():
    parts = convert.slide_parts("Before and after", ["Before: 2 days", "After: 3 hours"])
    assert parts[0]["columns"] == [{"title": "Before", "items": ["2 days"]}, {"title": "After", "items": ["3 hours"]}]
    parts = convert.slide_parts("Essai", ["1. Préparer : les données", "2. Tester", "3. Vérifier"])
    assert parts[0]["t"] == "steps" and parts[0]["items"][0] == {"title": "Préparer", "text": "les données"}
    for lines in [["2. A", "3. B", "4. C"], ["1.5 %", "2.6 %", "3.7 %"]]:
        assert convert.slide_parts("Étapes", lines)[0]["t"] != "steps"
    events = ["1660–1665 : Début [1]", "1er mai 1675 : Ouverture", "December 2, 1742: Closing"]
    assert office_plan.timeline_of(events) == [
        ("1660–1665", "Début [1]"), ("1er mai 1675", "Ouverture"), ("December 2, 1742", "Closing"),
    ]


def test_enrichment_preserves_authored_layout_image_and_subtitle():
    doc = dsl.parse("# Détails {bullets}\n- Largeur : 42 cm\n- Hauteur : 60 cm\n"
                    "# Photo\n- Largeur : 42 cm\n- Hauteur : 60 cm\n::: image query=\"fenêtre\"\n:::", "deck")
    doc["subtitle"] = "La façade en 1889"
    convert.enrich(doc)
    assert doc["subtitle"] == "La façade en 1889"
    assert [[x["t"] for x in b["parts"]] for b in doc["blocks"]] == [["list"], ["list", "image"]]


def test_a_standalone_timeline_must_not_hide_the_introductory_sentence():
    doc = dsl.parse("# Dates\nArchives communales\n\n- 1680 : Ouverture\n- 1701 : Incendie\n- 1712 : Travaux", "deck")
    convert.enrich(doc)
    assert [x["t"] for x in doc["blocks"][0]["parts"]] == ["text", "list"]


@pytest.mark.parametrize("count", [5, 6])
@pytest.mark.parametrize("with_detail", [True, False])
def test_two_rows_of_metrics_keep_every_number_in_the_same_slide(count, with_detail):
    part = {"t": "kpi", "items": [
        {"value": f"{100 * i} km", "label": f"Trajet {i}", "delta": f"+{i}%"} for i in range(1, count + 1)
    ]}
    parts = [part]
    if with_detail:
        parts.append({"t": "text", "text": "Données de démonstration"})
    doc = dsl.empty("deck")
    doc.update(title="Trajets", blocks=[{"id": "b1", "title": "Distances", "parts": parts}])
    slide = Presentation(io.BytesIO(export.export(dsl.validate(doc), "pptx", {})[0])).slides[1]
    boxes = {shape.text.replace("\u00a0", " "): shape for shape in slide.shapes if shape.has_text_frame}
    for metric in part["items"]:
        value, label, delta = (boxes[metric[key]] for key in ("value", "label", "delta"))
        assert value.top + value.height <= label.top and label.top + label.height <= delta.top
    assert boxes["400 km"].top > boxes["+1%"].top and boxes["400 km"].left == boxes["100 km"].left
    assert len({boxes[x["value"]].top for x in part["items"]}) == 2
    if with_detail:
        assert boxes["+4%"].top + boxes["+4%"].height < boxes["Données de démonstration"].top
