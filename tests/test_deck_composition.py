"""Reopen the native Office shapes, including replays from before the layout change."""

import json

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from birds.canvas import birddeck
from birds.harness import deckcode, deckrender


def test_single_takeaway_does_not_require_padding(tmp_path):
    d = birddeck.Deck("Les horaires du musée", folder=tmp_path)
    d.cover()
    d.closing("Les horaires s’allongent le samedi", ["Les visites sont possibles jusqu’à 20 heures."])
    d.save()
    _, meta = _read(tmp_path)
    roles = [b["role"] for b in meta["slides"][1]["boxes"]]
    assert "index" not in roles and "takeaway" in roles
    assert not deckrender.conflicts(meta)


def test_incompatible_counts_are_caught_in_the_actual_shapes(tmp_path):
    d = birddeck.Deck("Le chantier", folder=tmp_path)
    d.cover()
    d.closing("Bilan du chantier", ["Un seul accident mortel durant la construction",
                                   "Aucun accident mortel durant la construction"])
    d.save()
    _, meta = _read(tmp_path)
    assert "slide 2: conflicting counts" in deckrender.conflicts(meta)[0]
    for b in meta["slides"][1]["boxes"]:
        if b.get("text", "").startswith("Aucun"):
            b["text"] = "Aucun accident mortel durant la rénovation"
    assert not deckrender.conflicts(meta)


def _read(folder):
    data = (folder / "out.pptx").read_bytes()
    manifest = json.loads((folder / "deck.json").read_text())
    prs = Presentation(folder / "out.pptx")
    assert not deckrender.check(data, manifest, [], f"{len(prs.slides)} slides")
    return prs, manifest


def _roles(entry, role):
    return [b for b in entry["boxes"] if b["role"] == role]


@pytest.mark.parametrize(("theme", "amount"), [("corporate", "182 740 000 €"), ("night", "$182,740,000")])
def test_large_amounts_share_a_slide_instead_of_splitting_four_indicators(tmp_path, theme, amount):
    deck = birddeck.Deck("Results", theme=theme, folder=tmp_path)
    deck.cover()
    rows = [(amount, "Revenue", "Down 3%"), ("18.4%", "Operating margin", "Up two points"),
            (138, "New customers", "Including 32 in Europe")]
    grid = [(amount, "Online sales"), ("32%", "Share of sales"), ("+6%", "Annual growth"),
            ("4.6 / 5", "Customer satisfaction")]
    deck.kpis("Margins improve as sales decline", rows, message="Higher margins offset the decline.")
    deck.kpis("Online sales", grid, source="Example budget", notes="Quarterly review")
    deck.save()
    prs, manifest = _read(tmp_path)
    assert not deckrender.structure_problems("Create a presentation with 3 slides.", manifest)
    _, annotated, four = manifest["slides"]
    values = _roles(four, "value")
    assert [b["text"] for b in values] == [v for v, _ in grid]
    assert len({b["x"] for b in values}) == len({b["y"] for b in values}) == 2
    assert len({b["pt"] for b in values}) == 1
    assert all(b["pt"] >= 40 and birddeck.text_width(b["text"], b["pt"], True) < b["w"] for b in values)
    assert [b["text"] for b in _roles(annotated, "detail")] == [row[2] for row in rows]
    assert len({b["y"] for b in _roles(annotated, "value")}) == 3
    assert len(_roles(annotated, "message")) == 1
    assert prs.slides[2].notes_slide.notes_text_frame.text.startswith("Quarterly review")
    fields = {shape.text: shape for shape in prs.slides[2].shapes if shape.has_text_frame}
    assert any("Example budget" in s for s in fields)
    assert all(label in fields and fields[label].left == fields[value].left for value, label in grid)
    fields["+6%"].text = "+7%"
    prs.save(tmp_path / "edit.pptx")
    edited = Presentation(tmp_path / "edit.pptx")
    texts = {shape.text for shape in edited.slides[2].shapes if shape.has_text_frame}
    assert texts == (set(fields) - {"+6%"}) | {"+7%"}


def test_v6_keeps_delivered_kpi_pagination_and_old_column_layout(monkeypatch, tmp_path):
    monkeypatch.setattr(birddeck, "ART_VERSION", 6)
    deck = birddeck.Deck("Bilan", folder=tmp_path)
    deck.cover()
    deck.kpis("Ventes", [("182 740 000 €", "Montant"), ("32 %", "Part en ligne"),
                         ("+6 %", "Croissance"), ("4,6 / 5", "Avis")])
    deck.save()
    _, meta = _read(tmp_path)
    assert deckrender.structure_problems("Fais une présentation de 2 diapositives.", meta)
    _, first, second = meta["slides"]
    assert second["continuation"]
    assert len(_roles(first, "value")) == len(_roles(second, "value")) == 2


def test_annotated_metrics_keep_the_takeaway_and_check_each_detail(tmp_path):
    rows = [("12 M€", "Budget", "Annuel"), ("6 M€", "Dépenses", "Premier semestre"),
            ("6 M€", "Solde", "Fin juin"), (0, "Retards", "Jusqu’en juin")]
    message = "Suivre les dépenses du second semestre."
    deck = birddeck.Deck("Comptes", folder=tmp_path)
    deck.cover()
    deck.kpis("Le budget", rows, message=message)
    deck.save()
    _, meta = _read(tmp_path)
    _, slide = meta["slides"]
    assert [b["text"] for b in _roles(slide, "value")] == [str(r[0]) for r in rows]
    assert [b["text"] for b in _roles(slide, "detail")] == [r[2] for r in rows]
    takeaway, = _roles(slide, "message")
    assert takeaway["text"] == message
    assert all(b["y"] + b["h"] <= takeaway["y"] for b in _roles(slide, "detail"))
    deck.kpis("Prévisions", rows[:3] + [(0, "Retards", "À préciser")], message=message)
    with pytest.raises(birddeck.DeckError, match="placeholder"):
        deck.save()


@pytest.mark.parametrize(("title", "subtitle", "lang"), [
    ("Réindustrialisation", "Quel avenir pour le marché national de la céramique artisanale ?", "fr"),
    ("The neighborhood library", "What readers want from their local branch", "en"),
])
def test_text_cover_keeps_words_whole_and_avoids_a_line_for_the_article(tmp_path, title, subtitle, lang):
    deck = birddeck.Deck(title, subtitle=subtitle, theme="warm", lang=lang, folder=tmp_path)
    deck.cover(kicker="Orion")
    deck.bullets("Budget", ["Ateliers", "Formation"])
    deck.save()
    prs, manifest = _read(tmp_path)
    slide = prs.slides[0]
    assert slide.shapes.title.text == title
    heading, = _roles(manifest["slides"][0], "title")
    assert all(birddeck.text_width(word, heading["pt"], True) < heading["w"] for word in title.split())
    assert len(birddeck.wrap(title, heading["w"], heading["pt"], True)) == (1 if lang == "fr" else 2)
    art, = (shape for shape in slide.shapes if shape.shape_type == MSO_SHAPE_TYPE.GROUP)
    assert all(s.left + s.width <= art.left for s in slide.shapes if s.has_text_frame and s.text)
    assert subtitle in [s.text for s in slide.shapes if s.has_text_frame]


@pytest.mark.parametrize("theme", birddeck.THEMES)
def test_short_lists_keep_native_bodies_sources_and_editable_labels(tmp_path, theme):
    deck = birddeck.Deck("Les ateliers", theme=theme, accent="FCF577", folder=tmp_path)
    deck.cover()
    items = ["Préparer les plantations", "Réserver un emplacement pour le jardin partagé"]
    deck.bullets("Au programme", items, kicker="En pratique", source="Plan de la ville")
    pairs = [("Printemps", "Tracer les allées"), ("Été", "Arroser le potager"), ("Automne", "Récolter les fruits")]
    deck.bullets("Le calendrier", pairs)
    deck.save()
    prs, manifest = _read(tmp_path)
    _, plain, labelled = manifest["slides"]
    assert [b["text"] for b in _roles(plain, "item")] == items
    assert "Plan de la ville" in prs.slides[1].notes_slide.notes_text_frame.text
    head = prs.slides[1].shapes.title
    assert birddeck._contrast(str(head.text_frame.paragraphs[0].runs[0].font.color.rgb), deck.c["tint"]) >= 4.5
    assert _roles(plain, "title")[0]["pt"] > _roles(plain, "item")[0]["pt"] >= 22
    assert [b["text"] for b in _roles(labelled, "label")] == [k for k, _ in pairs]
    cells = {s.text: s for s in prs.slides[2].shapes if s.has_text_frame and s.text}
    for label, detail in pairs:
        assert cells[label].top == cells[detail].top
        assert cells[label].left + cells[label].width < cells[detail].left
        assert label in prs.slides[2].notes_slide.notes_text_frame.text
    cells["Été"].text = "Juillet"
    prs.save(tmp_path / "edited.pptx")
    edited = Presentation(tmp_path / "edited.pptx")
    copy = {s.text for s in edited.slides[2].shapes if s.has_text_frame}
    assert {"Juillet", "Arroser le potager"} <= copy and "Été" not in copy


@pytest.mark.parametrize("variant", ["literal", "v5", "long_word", "long_title"])
def test_short_prose_falls_back_to_full_width_when_needed(monkeypatch, tmp_path, variant):
    if variant == "v5":
        monkeypatch.setattr(birddeck, "ART_VERSION", 5)
    deck = birddeck.Deck("Les projets de la ville", folder=tmp_path)
    deck.cover()
    first = "RapportSurLesMobilitésIntercommunalesEtLesTransports.pdf" if variant == "long_word" else "Mobilité et transports"
    title = "Intergouvernementalisation" if variant == "long_title" else "Le projet"
    deck.bullets(title, [first, "Retour sur la concertation"], literal=variant == "literal")
    deck.save()
    _, manifest = _read(tmp_path)
    cover, content = manifest["slides"]
    assert len(_roles(content, "marker")) == 2
    assert bool(_roles(cover, "page")) == (variant != "v5")


@pytest.mark.parametrize("title", ["La tour Eiffel", "Un nouveau bâtiment"])
def test_spatial_dimensions_are_drawn_as_one_editable_group(tmp_path, title):
    d = birddeck.Deck(title, folder=tmp_path)
    d.cover()
    facts = ["Hauteur de 22 m au dernier étage", "Façade de 48 m côté rue", "Surface de 860 m² au rez-de-chaussée"]
    d.bullets("Les dimensions de la nouvelle aile", facts, kicker="Architecture", source="Plan fourni")
    d.save()
    prs, manifest = _read(tmp_path)
    slide = prs.slides[1]
    drawing, = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.GROUP]
    assert drawing.name == "Bird · Dimensions"
    assert sum(s.shape_type == MSO_SHAPE_TYPE.FREEFORM for s in drawing.shapes) >= 3
    assert not any(s.shape_type == MSO_SHAPE_TYPE.PICTURE for s in drawing.shapes)
    assert slide.shapes.title.top + slide.shapes.title.height < drawing.top
    assert all(f in slide.notes_slide.notes_text_frame.text for f in facts)
    metrics = _roles(manifest["slides"][1], "value")
    assert [b["text"] for b in metrics] == ["22 m", "48 m", "860 m²"]
    assert not _roles(manifest["slides"][1], "measure-bar")


@pytest.mark.parametrize("variant", ["none", "literal", "previous", "source"])
def test_the_artwork_defers_to_the_script_and_available_space(tmp_path, monkeypatch, variant):
    if variant == "previous":
        monkeypatch.setattr(birddeck, "ART_VERSION", 3)
    d = birddeck.Deck("La maison", folder=tmp_path, **({"motif": "none"} if variant == "none" else {}))
    d.cover()
    source = "Plan du chantier établi par le cabinet d’architecture pour la nouvelle résidence de la rue du Bac"
    d.bullets("Les façades", ["Largeur de 12 m sur rue", "Longueur de 34 m sur jardin"],
              literal=variant == "literal", source=source if variant == "source" else None)
    d.save()
    _, meta = _read(tmp_path)
    entry = meta["slides"][1]
    assert not _roles(entry, "motif")
    if variant == "source":
        assert source in _roles(entry, "source")[0]["text"]
    assert bool(_roles(entry, "marker")) == (variant == "literal")


def test_native_bars_preserve_decimal_and_thousands_separators_and_scale(tmp_path):
    d = birddeck.Deck("Les dépenses", folder=tmp_path)
    d.cover()
    d.bullets("Le bilan du mois", ["1 200 € de matériel", "600 € de transport", "300,50 € de livraison"])
    d.save()
    prs, meta = _read(tmp_path)
    entry = meta["slides"][1]
    bars = _roles(entry, "measure-bar")
    assert len({b["x"] for b in bars}) == 1
    assert [b["w"] / bars[0]["w"] for b in bars] == pytest.approx([1, .5, 300.5/1200], abs=.001)
    assert [b["text"] for b in _roles(entry, "value")] == ["1 200 €", "600 €", "300,50 €"]
    assert any(s.has_text_frame and s.text == "300,50 €" for s in prs.slides[1].shapes)


@pytest.mark.parametrize("amount", ["-3 €", "0 €", "1 €", "12,500 €", "12 M€", "12 $", "100 €", "12 € par mois"])
def test_no_proportional_comparison_on_ambiguous_or_incompatible_amounts(tmp_path, amount):
    d = birddeck.Deck("Le budget", folder=tmp_path)
    d.cover()
    d.bullets("Les factures du mois", ["100 € pour le transport", f"{amount} pour le matériel"])
    d.save()
    _, meta = _read(tmp_path)
    assert not _roles(meta["slides"][1], "measure-bar")


@pytest.mark.parametrize("theme", ["warm", "night", "corporate"])
def test_short_statements_and_long_dates_use_their_own_measure(tmp_path, theme):
    deck = birddeck.Deck("Navigation", theme=theme, folder=str(tmp_path))
    deck.cover()
    deck.big_number("88 m", "de hauteur", context="Mesure prise depuis le quai", title="Le mât domine le port")
    deck.timeline("Dates de construction", [("18 février 1691", "Commande du navire"),
                                           ("1695", "Essai en mer"), ("1695", "Première traversée")])
    deck.timeline("Années clés", [("1691", "Commande"), ("1695", "Traversée")])
    deck.two_columns("Temps de traversée", ("Voile", ["Sept semaines"]), ("Vapeur", ["Douze jours"]),
                     message="La liaison devient plus régulière.")
    deck.closing("Les traversées", ["Un trajet plus court", "Un horaire régulier"], call="Le prochain pas")
    deck.save()
    prs, manifest = _read(tmp_path)
    _, stat, dates, years, comparison, end = manifest["slides"]
    assert manifest["art_version"] == 12
    metric, = _roles(stat, "value")
    assert metric["pt"] >= 158 and metric["y"] + metric["h"] <= _roles(stat, "label")[0]["y"]
    date_rows = _roles(dates, "date")
    assert [b["text"] for b in date_rows] == ["18 février 1691", "1695", "1695"]
    assert len({b["y"] for b in date_rows}) == 3
    assert [b["y"] for b in date_rows] == [b["y"] for b in _roles(dates, "event")]
    assert not _roles(dates, "line")
    assert min(b["pt"] for b in _roles(years, "date")) >= 38
    assert len({b["y"] for b in _roles(years, "date")}) == 1
    left, right = _roles(comparison, "item")
    assert left["pt"] == right["pt"] >= 34 and not _roles(comparison, "marker")
    assert not _roles(end, "call") and "Le prochain pas" not in end["notes"]
    assert "Sept semaines" in [s.text for s in prs.slides[4].shapes if s.has_text_frame]
    assert all(sh.shape_type != MSO_SHAPE_TYPE.PICTURE for slide in prs.slides for sh in slide.shapes)


def test_portrait_spans_the_cover_without_cropping_or_obscuring_the_credit(tmp_path):
    Image.new("RGB", (480, 900), "silver").save(tmp_path / "view.png")
    credit = "Photographie du port · CC BY 4.0"
    (tmp_path / "images.json").write_text(json.dumps([{"id": "img1", "file": "view.png", "credit": credit}]))
    deck = birddeck.Deck("Le port au fil du temps", "Histoire du commerce maritime", folder=str(tmp_path))
    deck.cover(image="img1", kicker="Nantes")
    deck.closing("Navigation", ["Les marées", "Les vents"], call="Prochaine étape : choisir le jour du départ.")
    deck.save(sources_slide=False)
    prs, manifest = _read(tmp_path)
    cover = prs.slides[0]
    picture, = (s for s in cover.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE)
    assert picture.height == prs.slide_height and picture.top == 0
    assert picture.left + picture.width == pytest.approx(prs.slide_width, abs=1)
    assert picture.image.blob == (tmp_path / "view.png").read_bytes()
    assert not any((picture.crop_left, picture.crop_right, picture.crop_top, picture.crop_bottom))
    assert all(s.left + s.width <= picture.left for s in cover.shapes if s.has_text_frame and s.text)
    assert credit in cover.notes_slide.notes_text_frame.text
    assert _roles(manifest["slides"][1], "call")[0]["text"].startswith("Prochaine étape : choisir")


def test_replaying_a_previously_delivered_file_keeps_its_layout(monkeypatch, tmp_path):
    script = "from birddeck import Deck"
    assert deckcode._runnable(script) == deckcode._runnable(script, {"art_version": 12})
    assert "_m.ART_VERSION = 11;" in deckcode._runnable(script, {"art_version": 11})
    assert "_m.ART_VERSION = 10;" in deckcode._runnable(script, {"art_version": 10})
    assert "_m.ART_VERSION = 9;" in deckcode._runnable(script, {"art_version": 9})
    assert "_m.ART_VERSION = 8;" in deckcode._runnable(script, {"art_version": 8})
    assert "_m.ART_VERSION = 7;" in deckcode._runnable(script, {"art_version": 7})
    assert "_m.ART_VERSION = 6;" in deckcode._runnable(script, {"art_version": 6})
    assert "_m.ART_VERSION = 5;" in deckcode._runnable(script, {"art_version": 5})
    assert "_m.ART_VERSION = 4;" in deckcode._runnable(script, {"art_version": 4})
    assert "_m.ART_VERSION = 3;" in deckcode._runnable(script, {"art_version": 3})
    assert "_m.ART_VERSION = 2;" in deckcode._runnable(script, {"art_version": 2})
    assert "_m.ART_VERSION = 1;" in deckcode._runnable(script, {})
    assert "untrusted" not in deckcode._runnable(script, {"art_version": "untrusted"})
    monkeypatch.setattr(birddeck, "ART_VERSION", 1)
    deck = birddeck.Deck("Navigation", folder=str(tmp_path))
    deck.cover()
    deck.two_columns("Deux époques", ("Voile", ["Sept semaines"]), ("Vapeur", ["Douze jours"]))
    deck.save()
    _, manifest = _read(tmp_path)
    assert manifest["art_version"] == 1
    assert len(_roles(manifest["slides"][1], "marker")) == 2


@pytest.mark.parametrize("index", [True, False])
def test_title_and_closing_accept_sources_like_other_slide_methods(tmp_path, index):
    deck = birddeck.Deck("Navigation", folder=str(tmp_path))
    deck.source(1, "Archives", "https://example.org/archives")
    deck.cover(notes="Plan de la visite", source=1)
    deck.section("Cartes", source="Atlas du port", notes="Localiser les passes.")
    deck.closing("Deux itinéraires", ["Vers la côte", "Au large"], source=1)
    deck.save(sources_slide=index)
    prs, manifest = _read(tmp_path)
    assert len(prs.slides) == (4 if index else 3)
    assert "Archives" in prs.slides[0].notes_slide.notes_text_frame.text
    assert "Atlas du port" in prs.slides[1].notes_slide.notes_text_frame.text
    assert "Localiser les passes." in prs.slides[1].notes_slide.notes_text_frame.text
    assert "Archives" in _roles(manifest["slides"][2], "source")[0]["text"]
    references = (_roles(manifest["slides"][-1], "source-list")[0]["text"] if index
                  else prs.slides[-1].notes_slide.notes_text_frame.text)
    assert "https://example.org/archives" in references
