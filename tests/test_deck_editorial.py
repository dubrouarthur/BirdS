"""First-draft feedback from native scripts. No language guessing or whole-deck rewrite."""

import io
import json

import pytest
from pptx import Presentation

from birds.canvas.birddeck import Deck
from birds.engine import skills
from birds.harness import deckrender

POINTS = ["L’atelier du matin accueille les familles du quartier",
          "Les réservations en ligne ferment le vendredi soir"]


def _render(folder, repeated):
    deck = Deck("Les ateliers du musée", lang="fr", folder=str(folder))
    deck.cover()
    deck.bullets("Avant la visite", POINTS)
    deck.big_number("15 min", "de préparation", title="La salle ouvre avant la séance")
    left = [POINTS[1].upper() + ".", POINTS[0].replace("’", "'")] if repeated else [
        "Les familles repartent avec une carte du musée", "Une visite guidée précède la mise en pratique"]
    deck.two_columns("Deux parcours au choix", ("Open Studio", left),
                     ("Design Lab", ["Les adultes dessinent leur premier objet sur place"]))
    deck.save()
    return (folder / "out.pptx").read_bytes(), json.loads((folder / "deck.json").read_text())


def test_native_two_columns_prompts_one_local_fix_on_a_new_deck_only(tmp_path):
    raw, meta = _render(tmp_path, True)
    issues = deckrender.check(raw, meta, [], "Prépare 4 diapositives.")
    assert len(issues) == 1 and "slide 4: 2 points repeat slide 2" in issues[0]
    assert "d.compare" in issues[0] and "requested language" in issues[0]
    assert not deckrender.check(raw, meta, [], "Modifie le titre.", previous=meta)
    meta["slides"].append(meta["slides"][-1])
    assert len(deckrender.editorial_issues(meta)) == 1
    for request in ("Répète les consignes", "Reproduis les puces mot pour mot", "Repeat the instructions"):
        assert not deckrender.editorial_issues(meta, request)


def test_proper_names_are_printed_verbatim_and_never_trigger_a_fix(tmp_path):
    raw, meta = _render(tmp_path, False)
    assert not deckrender.check(raw, meta, [], "Prépare 4 diapositives.")
    slide = Presentation(tmp_path / "out.pptx").slides[3]
    assert {"Open Studio", "Design Lab"} <= {s.text for s in slide.shapes if s.has_text_frame}


def test_recap_single_echo_short_labels_and_different_amounts_are_not_duplicates():
    def slide(lines, title="Les horaires"):
        return {"layout": "bullets", "title": title, "boxes": [{"role": "item", "text": t} for t in lines]}

    cost = "La visite de groupe coûte désormais %s euros"
    first = slide([*POINTS, cost % "12,50", "Matin", "Soir"])
    for second in (slide(POINTS, "Récapitulatif"), slide([POINTS[1], cost % "12,05", "Matin", "Soir"]),
                   slide(["Matin", "Soir"]), slide([*POINTS, "Salle verte", "Salle bleue"])):
        assert not deckrender.editorial_issues({"slides": [first, second]})


@pytest.mark.parametrize(("lang", "phrase"), [("fr", "dans la langue demandée"), ("en", "in the requested language")])
def test_first_draft_guidance_covers_headers_and_shared_criteria(lang, phrase):
    guide = skills.render("bird-deck", lang)
    assert phrase in guide and "d.compare" in guide
    hint = deckrender.draft_hint("Prépare une présentation pour choisir un trajet.")
    assert "headers in the requested language" in hint and "d.compare" in hint


def _saved(folder, deck):
    deck.save()
    return (folder / "out.pptx").read_bytes(), json.loads((folder / "deck.json").read_text())


@pytest.mark.parametrize(("request_text", "attached"), [
    ("améliore cette présentationmet la en francais", True),
    ("Mets-la en français", True),
    ("Traduis Bird-Investors-EN.pdf en français.", False),
    ("Translate this deck into French.", False),
    ("Put it in English.", True),
])
def test_translation_can_keep_the_source_length_and_layout(tmp_path, request_text, attached):
    deck = Deck("Services", lang="fr", folder=str(tmp_path))
    deck.cover()
    for service in ("Recherche", "Révision", "Création", "Formation"):
        deck.bullets(service, [f"{service} en équipe", f"{service} en autonomie"])
    data, meta = _saved(tmp_path, deck)
    assert not deckrender.check(data, meta, [], request_text, attached=attached)
    short = {**meta, "slides": meta["slides"][:2]}
    assert not deckrender.check(data, short, [], request_text, attached=attached)


def test_translation_keeps_physical_editorial_and_fact_checks(tmp_path):
    raw, meta = _render(tmp_path, True)
    prs = Presentation(io.BytesIO(raw))
    prs.slides[0].shapes[0].left = prs.slide_width
    out = io.BytesIO()
    prs.save(out)
    item = next(b for b in meta["slides"][1]["boxes"] if b["role"] == "item")
    item["pt"] = 10
    ask = "Traduis cette présentation en anglais, conserve le budget de 45 000 €."
    issues = deckrender.check(out.getvalue(), meta, [], ask, attached=True)
    assert any("past the edge" in issue for issue in issues)
    assert any("under 14 pt" in issue for issue in issues)
    assert any("points repeat" in issue for issue in issues)
    assert any("figures of the request are missing" in issue for issue in issues)
    assert deckrender.structure_problems("Translate this deck into exactly 3 slides", meta)


def _layout(kind, continuation=False):
    return {"layout": kind, "continuation": continuation, "boxes": [{"role": "body", "text": "Test", "pt": 18}]}


@pytest.mark.parametrize(("request_text", "attached"), [
    ("Crée une présentation en français sur ces chiffres.", True),
    ("Fais un exposé sur la traduction automatique.", True),
    ("Prepare a presentation in English.", False),
    ("Create a deck about how to translate books.", True),
    ("Mets les résultats en français sur une nouvelle diapositive.", False),
])
def test_new_decks_still_need_substance_and_variety(request_text, attached):
    meta = {"slides": [_layout("bullets")]}
    assert any("only 1 content" in e for e in deckrender.check(b"", meta, [], request_text, attached=attached))
    meta["slides"] *= 4
    issues = deckrender.check(b"", meta, [], request_text, attached=attached)
    for reason in ("three bullets", "too many lists", "no visual slide"):
        assert any(reason in issue for issue in issues)


def test_continuations_count_as_pages_but_not_separate_layout_choices():
    slides = [_layout("bullets"), _layout("bullets", True), _layout("bullets", True), _layout("chart")]
    assert not deckrender.check(b"", {"slides": slides}, [], "Fais une présentation.")
    assert deckrender.structure_problems("Crée exactement 3 slides", {"slides": slides})
    slides.extend([_layout("timeline"), _layout("quote")])
    assert not deckrender.check(b"", {"slides": slides}, [], "Fais une présentation.")
    slides[3:3] = [_layout("bullets"), _layout("bullets")]
    issues = deckrender.check(b"", {"slides": slides}, [], "Fais une présentation.")
    assert any("slides 1-5: three bullets" in issue for issue in issues)
    assert any("too many lists" in issue for issue in issues)


def test_sapins_flags_both_problems_in_one_pass_then_reads_the_actual_fixed_shapes(tmp_path):
    deck = Deck("Sapin de Noël, naturel ou plastique ?", lang="fr", folder=str(tmp_path))
    deck.cover()
    facts = ["Le sapin de Nordmann et l’épicéa sont utilisés", "L’arbre naturel peut être broyé après les fêtes"]
    deck.bullets("Deux familles d’arbres", facts)
    deck.two_columns("Les atouts de chaque option", ("Natural", facts),
                     ("Plastic", ["Le modèle en plastique peut resservir chaque année"]))
    data, meta = _saved(tmp_path, deck)
    ask = "Prépare 3 diapositives en français."
    issues = deckrender.check(data, meta, [], ask)
    assert len(issues) == 2
    assert "slide 3: 2 column headers switch language" in issues[0] and "French" in issues[0]
    assert "slide 3: 2 points repeat slide 2" in issues[1]
    assert not any("Nordmann" in issue or "Plastic" in issue for issue in issues)
    assert not deckrender.check(data, meta, [], "Modifie la couverture.", previous=meta)

    # Keep a stale manifest intentionally. Correcting only text in the actual file must clear both defects.
    prs = Presentation(io.BytesIO(data))
    changes = {"Natural": "Naturel", "Plastic": "Plastique", facts[0]: "Choisir une collecte de proximité"}
    for shape in prs.slides[-1].shapes:
        if shape.has_text_frame and shape.text in changes:
            shape.text = changes[shape.text]
    out = io.BytesIO()
    prs.save(out)
    assert deckrender.check(out.getvalue(), meta, [], ask) == []


@pytest.mark.parametrize(("lang", "title", "labels", "language"), [
    ("fr", "Le coût et la durée du trajet", ["Cost", "Duration"], "French"),
    ("en", "The risks and advantages of rail", ["Risques", "Avantages"], "English"),
])
def test_language_evidence_in_native_table_not_a_stale_manifest(tmp_path, lang, title, labels, language):
    deck = Deck(title, lang=lang, folder=str(tmp_path))
    deck.cover()
    deck.table(title, ["A", "B"], [["30 €", "2 h"]])
    data, meta = _saved(tmp_path, deck)
    assert not deckrender.check(data, meta, [], "2 slides")
    prs = Presentation(io.BytesIO(data))
    table = next(s.table for s in prs.slides[-1].shapes if s.has_table)
    for j, label in enumerate(labels):
        table.cell(0, j).text = label
    out = io.BytesIO()
    prs.save(out)
    issues = deckrender.check(out.getvalue(), meta, [], "2 slides")
    assert len(issues) == 1 and language in issues[0] and "slide 2" in issues[0]
    for request in ("2 slides bilingues", "2 slides FR/EN", "2 slides verbatim", "2 slides " + labels[0]):
        assert not deckrender.check(out.getvalue(), meta, [], request)


def test_notes_alone_are_not_evidence_for_translating_labels(tmp_path):
    deck = Deck("Deux parcours de visite", lang="fr", folder=str(tmp_path))
    deck.cover()
    deck.compare("Le coût des visites", ["Cost", "Duration"], [("A", "1 €", "1 h"), ("B", "2 €", "2 h")],
                 notes="La durée et le coût varient en été.")
    data, meta = _saved(tmp_path, deck)
    assert not deckrender.check(data, meta, [], "2 slides")


def test_shared_ending_is_advice_only_with_an_exact_duplicate_and_honours_the_sign(tmp_path):
    deck = Deck("Trois sites", lang="fr", folder=str(tmp_path))
    deck.cover()
    ending = " dépend du mode de fabrication, de la culture, du transport et de la durée d’utilisation"
    deck.bullets("La méthode", POINTS, message="Le choix" + ending)
    deck.compare("Les facteurs", ["A", "B"], [("Coût", "12 €", "10 €"), ("Durée", "2 h", "3 h")],
                 message="L’impact" + ending)
    deck.two_columns("Les étapes", ("A", ["Départ en gare"]), ("B", ["Retour au dépôt"]), message="L’impact" + ending)
    data, meta = _saved(tmp_path, deck)
    issues = deckrender.check(data, meta, [], "4 slides")
    assert len(issues) == 1 and "slide 4: takeaway repeats slide 3" in issues[0]
    assert "ending also appears on slide 2" in issues[0]
    assert not deckrender.check(data, meta, [], "4 slides, mot pour mot.")
    assert not deckrender.editorial_issues({"slides": meta["slides"][:3]})
    slides = [{"boxes": [{"role": "message", "text": f"Le volume des visites évolue de {value} % sur un an."}]}
              for value in ("+12", "-12", "1,2")]
    assert not deckrender.editorial_issues({"slides": slides})
