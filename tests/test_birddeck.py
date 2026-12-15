"""birddeck (birds/canvas/birddeck.py): Bird's native-PowerPoint deck library, shipped to the Bird Runner with the
model's script. Each layout builds, the file reopens with python-pptx with real titles, native charts and tables and
notes on every slide; long text, placeholders, unknown pictures and sources are refused with a message for the model."""

import io
import json

import pytest
from pptx import Presentation

from birds.canvas import birddeck, tokens
from birds.canvas.birddeck import Deck, DeckError


def _assets(folder):
    from PIL import Image

    Image.new("RGB", (1600, 1000), (120, 140, 170)).save(folder / "img1.jpg")
    (folder / "images.json").write_text(json.dumps([{"id": "img1", "file": "img1.jpg", "alt": "La tour",
                                                     "credit": "Photo : X — CC BY-SA 4.0 — Wikimedia Commons"}]))
    (folder / "sources.json").write_text(json.dumps([{"n": 1, "title": "Wikipédia — Tour Eiffel",
                                                      "url": "https://fr.wikipedia.org/wiki/Tour_Eiffel"}]))


def _full(folder) -> Deck:
    d = Deck("La tour Eiffel", subtitle="330 m de fer devenus le symbole de Paris", folder=str(folder))
    d.cover(image="img1", kicker="Exposé")
    d.section("Une prouesse", number=1)
    d.big_number("330 m", "de hauteur", context="312 m en 1889", title="Un record pendant 41 ans", source=1)
    d.timeline("Deux ans de chantier", [("1887", "Fondations"), ("1889", "Inauguration")], source=1)
    d.bullets("Une dentelle de fer", ["18 038 pièces", ("Poids", "7 300 tonnes")], message="Légère pour sa taille")
    d.kpis("En chiffres", [("7 M", "visiteurs par an"), ("1 665", "marches")])
    d.image_text("Le symbole de Paris", "img1", text="Critiquée en 1887, aimée aujourd'hui.", source=1)
    d.two_columns("Hier et aujourd'hui", ("1887", ["Protestation"]), ("2026", ["Monument préféré"]))
    d.compare("Solaire ou éolien", ["Solaire", "Éolien"], [("Coût", "45 €", "55 €"), ("Emprise", "Forte", "Faible")])
    d.table("Calendrier", ["Étape", "Date"], [["Fondations", "1887"], ["Inauguration", "1889"]])
    d.chart("Un CA en hausse", "column", ["T1", "T2"], {"CA (M€)": [2.1, 2.4]}, message="+12 %", unit="M€",
            source="Chiffres communiqués")
    d.chart("Répartition", "pie", ["A", "B"], {"Part": [60, 40]}, unit="%")
    d.steps("Réagir", [("Vérifier", "l'expéditeur"), ("Signaler", "au service")])
    d.quote("Je devrais être jaloux de la tour.", "Gustave Eiffel", source=1)
    d.closing("À retenir", ["Construite en deux ans", "330 m de haut"], call="Visitez-la")
    return d


def test_steps_accepts_editable_takeaway_without_overlapping_labels(tmp_path):
    from birds.harness.deckrender import _overlap

    d = Deck("Sapin naturel ou artificiel ?", folder=str(tmp_path))
    d.cover()
    line = "La durée d’utilisation change le choix."
    d.steps("Comparer avant d’acheter", [("Mesurer", "La place disponible"), ("Vérifier", "La collecte locale"),
                                          ("Estimer", "La durée de réutilisation")], message=line)
    d.save(sources_slide=False)
    slide = Presentation(tmp_path / "out.pptx").slides[1]
    assert [s.text for s in slide.shapes if s.has_text_frame].count(line) == 1
    boxes = json.loads((tmp_path / "deck.json").read_text())["slides"][1]["boxes"]
    message = next(b for b in boxes if b["role"] == "message")
    assert all(_overlap(message, b) < 0.001 for b in boxes if b is not message and b.get("pt"))


def test_the_palettes_are_birds_design_tokens():
    for name, pal in birddeck.THEMES.items():
        deck = tokens.PRESETS[name]["deck"]
        assert {k: v for k, v in pal.items() if k != "chart"} == deck
        assert pal["chart"] == tokens.PRESETS[name]["office"]["CHART"]


@pytest.mark.parametrize("width,height", [(1920, 720), (1600, 900), (600, 1100)])
def test_complete_native_visual_and_credit_survive_every_image_layout(tmp_path, width, height):
    from PIL import Image
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    from birds.harness.deckrender import _overlap

    _assets(tmp_path)
    Image.new("RGB", (width, height), "white").save(tmp_path / "img1.jpg")
    meta = json.loads((tmp_path / "images.json").read_text())[0]
    credit = "Graphique du trimestre — " + "Auteurs et prestataires, " * 6 + "CC BY-SA 4.0"
    # A revision can bring a new file under the same id with outdated dimensions.
    meta.update(kind="chart", w=800, h=800, credit=credit)
    (tmp_path / "images.json").write_text(json.dumps([meta]))
    d = Deck("Ventes", subtitle="Deuxième trimestre", folder=str(tmp_path))
    d.cover(image="img1", kicker="Librairie")
    d.image_text("La presse progresse", "img1", text="Les ventes augmentent en juin.", source=1)
    d.image_text("Le livre reprend", "img1", items=["Vérifier le stock", ("Priorité", "Réassort")], side="right")
    d.save(sources_slide=False)
    prs = Presentation(tmp_path / "out.pptx")
    manifest = json.loads((tmp_path / "deck.json").read_text())
    for i, slide in enumerate(prs.slides):
        pic = next(s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE)
        assert pic.image.blob == (tmp_path / "img1.jpg").read_bytes()
        assert pic.width / pic.height == pytest.approx(width / height, abs=1e-5)
        assert not any((pic.crop_left, pic.crop_right, pic.crop_top, pic.crop_bottom))
        assert pic._element.nvPicPr.cNvPr.get("descr") == meta["alt"]
        assert credit in slide.notes_slide.notes_text_frame.text
        assert credit in [s.text for s in slide.shapes if s.has_text_frame]
        boxes = manifest["slides"][i]["boxes"]
        image = next(b for b in boxes if b["role"] == "image")
        assert all(_overlap(image, b) < 0.001 for b in boxes if b.get("pt"))
        if i == 0 and width / height > 2.5:
            assert pic.width == prs.slide_width
            assert slide.shapes.title.top > pic.top + pic.height
        elif i == 1:
            assert pic.left + pic.width < slide.shapes.title.left
        elif i == 2:
            assert pic.left > slide.shapes.title.left + slide.shapes.title.width


def test_every_layout_builds_and_reopens_as_a_real_editable_deck(tmp_path):
    _assets(tmp_path)
    d = _full(tmp_path)
    d.save()
    prs = Presentation(str(tmp_path / "out.pptx"))
    man = json.loads((tmp_path / "deck.json").read_text())
    lays = [s["layout"] for s in man["slides"]]
    assert lays[0] == "cover" and lays[-1] == "sources"
    assert {"big_number", "timeline", "chart", "compare", "image_text", "quote", "kpis", "steps"} <= set(lays)
    assert len(prs.slides) == len(lays)
    charts = sum(1 for s in prs.slides for sh in s.shapes if getattr(sh, "has_chart", False) and sh.has_chart)
    tables = sum(1 for s in prs.slides for sh in s.shapes if getattr(sh, "has_table", False) and sh.has_table)
    pictures = sum(1 for s in prs.slides for sh in s.shapes if sh.shape_type == 13)
    assert charts == 2 and tables == 2 and pictures == 2
    for s in prs.slides:  # a real title on every slide, notes on every slide
        assert s.shapes.title is not None and s.shapes.title.text_frame.text.strip()
        assert s.has_notes_slide and s.notes_slide.notes_text_frame.text.strip()
        for sh in s.shapes:  # nothing off the slide
            assert sh.left >= 0 and sh.top >= 0
            assert sh.left + sh.width <= prs.slide_width + 9525 and sh.top + sh.height <= prs.slide_height + 9525
    fonts = {r.font.name for s in prs.slides for sh in s.shapes if sh.has_text_frame
             for p in sh.text_frame.paragraphs for r in p.runs}
    assert fonts == {"Arial"}
    body = [b["pt"] for s in man["slides"] for b in s["boxes"] if b.get("role") in ("item", "text", "event")]
    assert body and min(body) >= birddeck.FLOOR
    # the source cited is on its slide and in the sources slide, the picture's credit too
    assert man["sources"] == {"1": {"title": "Wikipédia — Tour Eiffel", "url": "https://fr.wikipedia.org/wiki/Tour_Eiffel"}}
    last = " ".join(sh.text_frame.text for sh in prs.slides[-1].shapes if sh.has_text_frame)
    assert "Wikipédia — Tour Eiffel" in last and "CC BY-SA" in last


@pytest.mark.parametrize("build,expect", [
    (lambda d: d.bullets("T", ["Objectif : [à préciser]", "b"]), "placeholder"),
    (lambda d: d.bullets("T", []), "at least one item"),
    (lambda d: d.image_text("T", "", text="Légende"), "image id"),
    (lambda d: d.image_text("T", "img1", text="Détails", items=["A", "B"]), "choose text= or items="),
    (lambda d: d.cover(image="eiffel_tower.jpg"), "image 'eiffel_tower.jpg' is unknown"),
    (lambda d: d.big_number("330 m", "haut", source=7), "source 7 is unknown"),
    (lambda d: d.timeline("T", []), "at least one item"),
    (lambda d: d.chart("T", "column", ["a", "b"], {"s": [1, "2 %"]}), "numbers only"),
    (lambda d: d.chart("T", "unknown_plot", ["a"], {"s": [1]}), "kind 'unknown_plot' unknown"),
    (lambda d: d.big_number("Beaucoup", "de gens"), "holds no figure"),
    # live 11/12/2026, after 2: padding with no fact
    (lambda d: d.steps("T", [("Étape 1", "recruter"), ("Étape 2", "ouvrir un site")]), "says nothing"),
    (lambda d: d.steps("T", [("Recruter", "Objectif 2027"), ("Ouvrir", "Objectif 2027")]), "written twice"),
    (lambda d: d.compare("T", ["Avant", "Après"], [("Marge", "—", "18 %"), ("Clients", "—", "3")]),
     "most cells are empty"),
])  # fmt: skip
def test_refusals_name_the_slide_and_the_fix(tmp_path, build, expect):
    _assets(tmp_path)
    d = Deck("Titre", folder=str(tmp_path))
    d.cover()
    build(d)
    with pytest.raises(DeckError) as e:
        d.save()
    assert expect in str(e.value)
    assert "slide 2" in str(e.value) or "slide 1" in str(e.value)
    assert not (tmp_path / "out.pptx").exists()


@pytest.mark.parametrize("decision", ["objectif de progression à définir en séance", "taux à définir en comité"])
def test_decision_with_a_named_meeting_is_not_a_placeholder(tmp_path, decision):
    d = Deck("Revue des ventes", folder=str(tmp_path))
    d.cover()
    d.kpis("Bilan annuel", [("228 k€", "Ventes"), ("210 k€", "Objectif annuel")])
    series = {"Réalisé": [42, 59, 51, 76], "Objectif": [45, 50, 55, 60]}
    d.chart("Écart trimestriel", "column", ["T1", "T2", "T3", "T4"], series, unit="k€")
    d.bullets("Décision", [("Fixer les objectifs", f"Base de 228 k€, avec un {decision}.")])
    d.save(sources_slide=False)
    slides = Presentation(tmp_path / "out.pptx").slides
    assert len(slides) == 4
    chart, = [sh.chart for sh in slides[2].shapes if sh.has_chart]
    assert {s.name: list(s.values) for s in chart.series} == series
    assert any(decision in sh.text for sh in slides[3].shapes if sh.has_text_frame)


@pytest.mark.parametrize("value,marker", [
    ("Taux à définir", "à définir"),
    ("Taux : [à définir en séance]", "[à définir en séance]"),
    ("Taux à définir en séance, avec une révision du budget de référence : TBD", "TBD"),
])
def test_decision_does_not_mask_missing_values(tmp_path, value, marker):
    d = Deck("Budget", folder=str(tmp_path))
    d.cover()
    d.bullets("Décision", [value])
    with pytest.raises(DeckError, match="placeholder") as error:
        d.save()
    assert f"« {marker} »" in str(error.value)
    assert not (tmp_path / "out.pptx").exists()


def test_every_problem_is_listed_at_once(tmp_path):
    d = Deck("T", folder=str(tmp_path))
    d.cover(image="x")
    d.bullets("T", ["TBD"])
    with pytest.raises(DeckError) as e:
        d.save()
    assert len(str(e.value).splitlines()) >= 2


def test_text_that_physically_overflows_is_still_refused(tmp_path):
    _assets(tmp_path)
    d = Deck("T", folder=str(tmp_path))
    d.cover()
    d.image_text("T", "img1", text=" ".join(["développement"] * 120))
    with pytest.raises(DeckError) as e:
        d.save()
    assert "does not fit" in str(e.value) and "words" not in str(e.value)


def test_measured_lists_and_service_labels_survive_translation(tmp_path):
    _assets(tmp_path)
    d = Deck("Les six services proposés aux équipes qui accompagnent les clients dans chacune de nos régions",
             folder=str(tmp_path))
    d.cover()
    sentence = "Chaque équipe peut consulter le résultat de ses ventes et le détail des commandes encore ouvertes."
    d.bullets("Notre activité", [sentence])
    services = ["Conseil", "Formation", "Suivi", "Accompagnement", "Assistance", "Maintenance"]
    d.bullets("Les six services", [(name, f"{name} pour les équipes dans chaque région") for name in services])
    d.bullets("Priorités", services + ["Prévention"])
    d.image_text("Agences", "img1", items=services)
    d.save(sources_slide=False)
    prs = Presentation(tmp_path / "out.pptx")
    assert len(prs.slides) == 5
    texts = [[s.text for s in slide.shapes if s.has_text_frame] for slide in prs.slides]
    assert sentence in texts[1] and "Prévention" in texts[3]
    assert all(all(name in page for name in services) for page in texts[2:])


def test_paginate_without_losing_list_items_notes_or_sources(tmp_path):
    d = Deck("Services", folder=str(tmp_path))
    d.cover()
    points = [f"Direction {i} accompagne les entreprises qui souhaitent automatiser les contrôles de gestion "
              "en préservant les règles de confidentialité et les formules existantes dans leurs classeurs."
              for i in range(1, 21)]
    d.bullets("Organisation", points, notes="Présentation annuelle", source="Rapport annuel",
              message="Un interlocuteur par région")
    d.save(sources_slide=False)
    prs = Presentation(tmp_path / "out.pptx")
    slides = list(prs.slides)[1:]
    assert len(slides) >= 3 and all(e.get("continuation") for e in d.slides[2:])
    text = [s.text for slide in slides for s in slide.shapes if s.has_text_frame]
    assert [s for s in text if s.startswith("Direction ")] == points
    assert text.count("Un interlocuteur par région") == 1
    assert "Présentation annuelle" in slides[0].notes_slide.notes_text_frame.text
    assert all("Rapport annuel" in slide.notes_slide.notes_text_frame.text for slide in slides)


def test_measurement_steps_down_the_scale_then_holds(tmp_path):
    w1 = birddeck.text_width("Une dentelle de fer", 32)
    assert 3.0 < w1 < 5.5  # Liberation Sans / Arial metrics, inches
    assert birddeck.wrap("a b c", 0.2, 32) == ["a", "b", "c"]
    d = Deck("T", folder=str(tmp_path))
    d.cover()
    d.bullets("Un titre", ["court"])
    d.bullets("Un titre", [f"un point {i} de douze mots qui prend de la place sur la ligne" for i in range(5)])
    d.save()
    man = json.loads((tmp_path / "deck.json").read_text())
    sizes = [[b["pt"] for b in s["boxes"] if b.get("role") == "item"] for s in man["slides"][1:3]]
    assert sizes[0][0] >= sizes[1][0] >= 18


def test_custom_slide_is_python_pptx_on_birds_grid(tmp_path):
    from pptx.util import Inches

    d = Deck("T", theme="night", accent="FF5500", folder=str(tmp_path))
    d.cover()
    s = d.custom("Schéma")
    x, y, w, h = d.area
    s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(1)).text_frame.text = "Libre"
    d.save()
    prs = Presentation(io.BytesIO((tmp_path / "out.pptx").read_bytes()))
    assert "Libre" in [sh.text_frame.text for sh in prs.slides[1].shapes if sh.has_text_frame]
    assert d.c["accent"] == "FF5500"


def test_panels_are_flat_and_chart_labels_never_end_on_a_dot(tmp_path):
    """Rendered 11/12/2026: the default shape style's theme effect drew a shadow under every card in LibreOffice;
    « #,##0.## » shows « 3. » for an integer in PowerPoint."""
    d = Deck("T", folder=str(tmp_path))
    d.cover()
    d.kpis("K", [("3", "clients"), ("18 %", "marge")])
    d.chart("C", "column", ["A", "B"], {"N": [3, 4]}, unit="clients")
    d.chart("D", "line", ["A", "B"], {"N": [2.14, 2.4]})
    d.save()
    prs = Presentation(str(tmp_path / "out.pptx"))
    xml = "".join(s._element.xml for s in prs.slides)
    assert "<p:style>" not in xml
    charts = [sh.chart for s in prs.slides for sh in s.shapes if getattr(sh, "has_chart", False) and sh.has_chart]
    fmts = [c.plots[0].data_labels.number_format for c in charts]
    assert fmts == ['#,##0 "clients"', "#,##0.00"]


def test_the_cover_title_and_subtitle_are_one_centred_block(tmp_path):
    for title in ("Court", "Un titre bien plus long qui prend deux lignes sur la couverture"):
        d = Deck(title, subtitle="Une phrase de sous-titre", folder=str(tmp_path))
        d.cover()
        d.save()
        boxes = {b["role"]: b for b in json.loads((tmp_path / "deck.json").read_text())["slides"][0]["boxes"]}
        t, s = boxes["title"], boxes["subtitle"]
        assert 0 < s["y"] - (t["y"] + t["h"]) < 0.5  # the subtitle follows the title, whatever its lines
        assert 2.0 < t["y"] < 3.6  # the block sits in the middle, never pinned to the top


@pytest.mark.parametrize("theme", ["corporate", "night", "warm"])
def test_measured_facts_keep_the_sentence_and_align_native_units(tmp_path, theme):
    from birds.harness import deckrender

    facts = ["Hauteur de 330 m avec les antennes", "Base de 125 m de côté au niveau du sol",
             "Premier étage de 4 220 m² pour 2 500 personnes"]
    deck = Deck("La tour Eiffel", folder=tmp_path, theme=theme, accent="FBDB20")
    deck.cover()
    deck.bullets("Les dimensions de la tour", facts, kicker="Architecture", source="Mesures communiquées")
    deck.save(sources_slide=False)
    path = tmp_path / "out.pptx"
    prs = Presentation(path)
    slide = prs.slides[1]
    meta = json.loads((tmp_path / "deck.json").read_text())
    assert not deckrender.check(path.read_bytes(), meta, [], "2 diapositives")
    assert meta["slides"][1]["layout"] == "kpis"
    assert slide.shapes.title.text == "Les dimensions de la tour"
    assert all(text in slide.notes_slide.notes_text_frame.text for text in facts)
    copy = [s for s in slide.shapes if s.has_text_frame and s.text and s != slide.shapes.title]
    assert copy[0].text == "ARCHITECTURE" and "Mesures communiquées" in copy[-2].text
    labels, values, details = copy[1:10:3], copy[2:10:3], copy[3:10:3]
    assert [s.text for s in values] == ["330 m", "125 m", "4 220 m²"]
    assert [" ".join(s.text for s in row) for row in zip(labels, values, details, strict=True)] == facts
    for column in (labels, values, details):
        assert len({s.left for s in column}) == 1
    for value in values:
        font = value.text_frame.paragraphs[0].runs[0].font
        assert font.bold and font.size.pt >= 36
        assert birddeck._contrast(str(font.color.rgb), deck.c["bg"]) >= 4.5
    values[0].text_frame.paragraphs[0].runs[0].text = "312 m"
    prs.save(path)
    assert "312 m" in [s.text for s in Presentation(path).slides[1].shapes if s.has_text_frame]


def test_measurement_columns_preserve_signs_grouping_and_qualifiers(tmp_path):
    facts = ["−2,5 % de consommation", "+12 % de production", "1 200 kWh échangés"]
    deck = Deck("Énergie", folder=tmp_path)
    deck.cover()
    deck.bullets("Le bilan", facts, notes="Données provisoires.")
    deck.save()
    slide = Presentation(tmp_path / "out.pptx").slides[1]
    assert slide.notes_slide.notes_text_frame.text == "Données provisoires."
    columns = [s for s in slide.shapes if s.has_text_frame and "\n" in s.text]
    assert [s.text.replace("\n", " ") for s in columns] == facts
    assert len({s.top for s in columns}) == 1
    for box in columns:
        value, label = (p.runs[0].font for p in box.text_frame.paragraphs)
        assert value.size.pt >= 40 > label.size.pt >= 18


@pytest.mark.parametrize("items", [
    ["2024 année de lancement", "2025 bilan de la campagne"],
    ["10 à 20 trajets par jour", "20 à 40 livraisons par jour"],
    ["3 sur 4 réutilisent le produit", "2 sur 3 le recommandent"],
    ["6 kg de bois", "La majorité du verre est recyclée"],
    [("Bois", "6 kg"), ("Verre", "8 kg")],
])
def test_uncertain_measurements_keep_the_original_list(tmp_path, items):
    deck = Deck("Bilan", folder=tmp_path)
    deck.cover()
    deck.bullets("Les résultats", items)
    deck.save()
    assert deck.slides[1]["layout"] == "bullets"
    assert sum(b["role"] == "marker" for b in deck.slides[1]["boxes"]) == len(items)


def test_measurements_never_skip_the_existing_copy_checks(tmp_path):
    deck = Deck("Budget", folder=tmp_path)
    deck.cover()
    deck.bullets("Dépenses", ["100 € à préciser", "100 € à préciser"])
    with pytest.raises(DeckError) as err:
        deck.save()
    assert "placeholder" in str(err.value) and "written twice" in str(err.value)


def test_explicit_list_of_numbers_is_respected(tmp_path):
    deck = Deck("Budget", folder=tmp_path)
    deck.cover()
    deck.bullets("Dépenses", ["100 € pour l’eau", "80 € pour le gaz"], literal=True)
    deck.save()
    assert deck.slides[1]["layout"] == "bullets"
    assert sum(b["role"] == "marker" for b in deck.slides[1]["boxes"]) == 2


def test_municipal_deck_preserves_the_figures_without_repeating_the_same_sentence(tmp_path):
    """Live native script. The model gave a redundant cover, one repeated metric and bare endpoints."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    from birds.harness import deckrender

    d = Deck("Mobilité 2027", subtitle="Diapositive de présentation pour une mairie", folder=str(tmp_path))
    d.cover(kicker="Mairie")
    d.bullets("Diagnostic", ["720 trajets par jour"], message="720 trajets par jour à traiter")
    d.kpis("Actions", [("2", "pistes cyclables"), ("3", "arrêts de bus")],
           message="2 pistes cyclables et 3 arrêts de bus")
    d.big_number("120 000 €", "Budget", title="Budget")
    d.timeline("Calendrier", ["Janvier", "Juin"])
    d.save()
    path = tmp_path / "out.pptx"
    slides = Presentation(path).slides
    manifest = json.loads((tmp_path / "deck.json").read_text())
    assert not deckrender.check(path.read_bytes(), manifest, [], "5 diapositives")
    assert [s.shapes.title.text for s in slides] == ["Mobilité 2027", "Diagnostic", "Actions", "Budget", "Calendrier"]
    copy = [[sh.text for sh in s.shapes if sh.has_text_frame and sh.text] for s in slides]
    assert not any("Diapositive de présentation" in t for t in copy[0])
    assert "MAIRIE" in copy[0]
    assert "720" in copy[1] and "trajets par jour à traiter" in copy[1]
    assert sum(t.count("720") for t in copy[1]) == 1
    assert "2" in copy[2] and "3" in copy[2] and "arrêts de bus" in copy[2]
    assert sum(t.count("pistes cyclables") for t in copy[2]) == 1
    assert "120 000 €" in copy[3] and copy[3].count("Budget") == 1
    assert "Janvier" in copy[4] and "Juin" in copy[4]
    assert not any(sh.shape_type == MSO_SHAPE_TYPE.PICTURE for s in slides for sh in s.shapes)
    group = next(sh for sh in slides[0].shapes if sh.shape_type == MSO_SHAPE_TYPE.GROUP)
    assert "a:cubicBezTo" in group._element.xml and "a:cubicBezTo" in slides[-1]._element.xml


@pytest.mark.parametrize("motif", ["waves", "orbit", "arches", "none"])
def test_motif_is_optional_and_specific_wording_is_never_dropped(tmp_path, motif):
    d = Deck("Projet", subtitle="Présentation pour une mairie rurale", motif=motif, folder=str(tmp_path))
    d.cover(kicker="Mairie")
    d.bullets("Diagnostic", ["600 trajets par jour"], message="720 trajets par jour attendus")
    d.kpis("Actions", [("2", "pistes", "près des écoles"), ("3", "arrêts", "près des commerces")],
           message="2 pistes et 3 arrêts supplémentaires")
    d.save()
    slides = Presentation(tmp_path / "out.pptx").slides
    assert ("a:cubicBezTo" in slides[0]._element.xml) == (motif != "none")
    assert "Présentation pour une mairie rurale" in slides[0].shapes._spTree.xml
    assert "600" in slides[1]._element.xml and "720" in slides[1]._element.xml
    assert "supplémentaires" in slides[2]._element.xml and "commerces" in slides[2]._element.xml


def test_exact_slide_count_keeps_all_image_credits_and_urls_with_custom_notes(tmp_path):
    _assets(tmp_path)
    d = Deck("La tour Eiffel", folder=str(tmp_path))
    d.cover(image="img1", notes="Présenter le monument.")
    d.big_number("330 m", "de hauteur", source=1, notes="Préciser que la hauteur inclut les antennes.")
    d.save(sources_slide=False)
    slides = Presentation(tmp_path / "out.pptx").slides
    assert len(slides) == 2 and "a:cubicBezTo" not in slides[0]._element.xml
    notes = [s.notes_slide.notes_text_frame.text for s in slides]
    assert notes[0].startswith("Présenter") and "CC BY-SA" in notes[0]
    assert notes[1].startswith("Préciser") and "https://fr.wikipedia.org/wiki/Tour_Eiffel" in notes[1]
    assert "Wikipédia" in slides[1]._element.xml


@pytest.mark.parametrize("kind", ["column", "bar", "stacked"])
def test_negative_chart_values_keep_their_sign_in_the_native_series_and_preview(tmp_path, kind):
    """Impress can display -10 as a positive bar and label unless inversion is explicitly disabled."""
    from birds.harness import deckrender

    d = Deck("Bilan", folder=str(tmp_path))
    d.cover()
    d.chart("Évolution", kind, ["Centre", "Gare", "Port"], {"Ventes": [-10, 12, 8]}, unit="%")
    d.table("Fréquentation", ["Lieu", "Nombre"], [["Centre", "580"], ["Gare", "412"]], notes="Notes du client.")
    d.save()
    slides = Presentation(tmp_path / "out.pptx").slides
    chart = next(sh.chart for sh in slides[1].shapes if sh.has_chart)
    assert chart.value_axis.minimum_scale is None
    assert not chart.series[0].invert_if_negative and tuple(chart.series[0].values) == (-10, 12, 8)
    assert "Centre -10 %" in slides[1].notes_slide.notes_text_frame.text
    assert slides[2].notes_slide.notes_text_frame.text == "Notes du client."
    man = json.loads((tmp_path / "deck.json").read_text())
    assert not deckrender.missing_figures("Centre -10 %, Gare 12 %, 580 et 412 clients", man)


@pytest.mark.parametrize("kind", ["pie", "doughnut"])
def test_negative_parts_require_a_chart_that_can_show_their_sign(tmp_path, kind):
    d = Deck("Bilan", folder=str(tmp_path))
    d.cover()
    d.chart("Résultats", kind, ["Centre", "Gare"], {"Ventes": [-10, 12]})
    with pytest.raises(DeckError, match="nonnegative parts"):
        d.save()


def test_long_actions_share_space_with_short_dates_without_forcing_a_split(tmp_path):
    """The old equal-height pass rejected this grid even with only four rows."""
    for count in (4, 8):
        d = Deck("Interventions", theme="forest", folder=str(tmp_path))
        d.cover()
        action = "Prévoir des séances pour les collèges en janvier"
        d.table("Suivi des interventions", ["Site", "Action retenue", "Responsable", "Date", "Coût"],
                [["Gare", action, "Léna", "15 janvier", "200 €"],
                 *[[f"Port {i}", "Préparer la salle", "Luc", "18 janvier", "100 €"] for i in range(1, count)]])
        d.save()
        shapes = Presentation(tmp_path / "out.pptx").slides[1].shapes
        table = next(sh.table for sh in shapes if sh.has_table)
        assert len(table.rows) == count + 1 and table.cell(1, 1).text == action
        assert table.columns[1].width > table.columns[0].width * 2
        assert sum(row.height for row in table.rows) <= 4.5 * 914400
        assert table.cell(1, 1).text_frame.paragraphs[0].runs[0].font.size.pt >= 14


def test_bright_accent_is_preserved_in_shapes_with_readable_text(tmp_path):
    d = Deck("Librairies", accent="#FBDB20", theme="modern", folder=str(tmp_path))
    d.cover()
    d.kpis("Résultats", [("18 %", "de marge"), ("312", "nouveaux lecteurs")])
    d.steps("Organisation", ["Prévenir", "Confirmer"])
    d.save()
    slides = Presentation(tmp_path / "out.pptx").slides

    def colour(shape):
        return str(shape.text_frame.paragraphs[0].runs[0].font.color.rgb)

    value = next(sh for sh in slides[1].shapes if sh.has_text_frame and sh.text == "18 %")
    step = next(sh for sh in slides[2].shapes if sh.has_text_frame and sh.text == "1")
    assert str(step.fill.fore_color.rgb) == "FBDB20"
    assert birddeck._contrast(colour(step), "FBDB20") >= 4.5
    assert birddeck._contrast(colour(value), "FFFFFF") >= 4.5


@pytest.mark.parametrize("kind", ["column", "line", "stacked"])
def test_dense_series_use_a_single_live_chart_data_table(tmp_path, kind):
    """The tabulated numbers must follow PowerPoint's Edit Data instead of being copied to static boxes."""
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_TICK_LABEL_POSITION

    d = Deck("Librairies", theme="night", folder=str(tmp_path))
    d.cover()
    cats = [f"M{i}" for i in range(1, 13)]
    d.chart("Les ventes", kind, cats, {"Centre": list(range(20, 32)), "Port": list(range(21, 33))},
            unit="k€", message="Le port arrive en tête.")
    d.save()
    prs = Presentation(tmp_path / "out.pptx")
    chart = next(sh.chart for sh in prs.slides[1].shapes if sh.has_chart)
    assert not chart.has_legend and not chart.plots[0].has_data_labels
    # A left zero tick would straddle the dark slide and the white data table in Impress.
    assert chart.value_axis.tick_label_position == XL_TICK_LABEL_POSITION.HIGH
    assert birddeck._contrast(str(chart.value_axis.tick_labels.font.color.rgb), d.c["bg"]) >= 4.5
    assert chart._chartSpace.xpath(".//c:dTable/c:showKeys")[0].get("val") == "1"
    assert chart._chartSpace.xpath(".//c:numCache/c:formatCode")[0].text == '#,##0 "k€"'
    boxes = json.loads((tmp_path / "deck.json").read_text())["slides"][1]["boxes"]
    box = next(b for b in boxes if b["role"] == "chart")
    assert next(b["y"] for b in boxes if b["role"] == "message") > box["y"] + box["h"]
    revised = CategoryChartData(number_format='#,##0 "k€"')
    revised.categories = cats
    revised.add_series("Centre", list(range(100, 112)))
    revised.add_series("Port", list(range(200, 212)))
    chart.replace_data(revised)
    prs.save(tmp_path / "revised.pptx")
    second = next(sh.chart for sh in Presentation(tmp_path / "revised.pptx").slides[1].shapes if sh.has_chart)
    assert len(second._chartSpace.xpath(".//c:dTable")) == 1
    assert second.value_axis.tick_label_position == XL_TICK_LABEL_POSITION.HIGH
    assert second.series[1].values[0] == 200 and second.series[0].values[-1] == 111


def test_doughnut_shows_each_value_against_its_slice_and_preserves_units(tmp_path):
    d = Deck("Répartition", theme="modern", accent="#FBDB20", folder=str(tmp_path))
    d.cover()
    d.chart("Ventes", "doughnut", ["Livres", "Presse", "Jeux", "Disques"], {"Part": [47, 32, 14, 7]}, unit="%")
    d.chart("Financement", "column", ["A", "B"], {"Budget": [1, 2]}, unit="€ R&D")
    d.save()
    slides = Presentation(tmp_path / "out.pptx").slides
    chart, other = [sh.chart for slide in slides for sh in slide.shapes if sh.has_chart]
    assert chart.plots[0].data_labels.show_value
    assert chart._chartSpace.xpath(".//c:numCache/c:formatCode")[0].text == '#,##0 "%"'
    for point in chart.series[0].points:
        assert birddeck._contrast(str(point.data_label.font.color.rgb), str(point.format.fill.fore_color.rgb)) >= 4.5
    assert other._chartSpace.xpath(".//c:numCache/c:formatCode")[0].text == '#,##0 "€ R&D"'
