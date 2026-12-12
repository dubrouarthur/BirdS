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


def test_the_palettes_are_birds_design_tokens():
    for name, pal in birddeck.THEMES.items():
        deck = tokens.PRESETS[name]["deck"]
        assert {k: v for k, v in pal.items() if k != "chart"} == deck
        assert pal["chart"] == tokens.PRESETS[name]["office"]["CHART"]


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
    (lambda d: d.bullets("T", ["un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze"]),
     "15 words"),
    (lambda d: d.bullets("T", list("abcdefg")), "7 items"),
    (lambda d: d.cover(image="eiffel_tower.jpg"), "image 'eiffel_tower.jpg' is unknown"),
    (lambda d: d.big_number("330 m", "haut", source=7), "source 7 is unknown"),
    (lambda d: d.timeline("T", [(str(1880 + i), "x") for i in range(8)]), "8 dates"),
    (lambda d: d.chart("T", "column", ["a", "b"], {"s": [1, "2 %"]}), "numbers only"),
    (lambda d: d.chart("T", "radar", ["a"], {"s": [1]}), "kind 'radar' unknown"),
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


def test_every_problem_is_listed_at_once(tmp_path):
    d = Deck("T", folder=str(tmp_path))
    d.cover(image="x")
    d.bullets("T", ["TBD"])
    with pytest.raises(DeckError) as e:
        d.save()
    assert len(str(e.value).splitlines()) >= 2


def test_text_too_long_for_its_place_is_refused_with_a_word_count(tmp_path):
    d = Deck("T", folder=str(tmp_path))
    d.cover()
    d.image_text("T", "", text=" ".join(["mot"] * 69))
    d.kpis("T", [("1 234 567 890 123", "x"), ("2", "y")])
    with pytest.raises(DeckError) as e:
        d.save()
    assert "does not fit" in str(e.value) or "words" in str(e.value)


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
