"""Editable business processes, precise Gantt intervals and dense step pagination."""

import json
import shutil
import subprocess

import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE

from birds.canvas import birddeck
from birds.harness import deckrender

STEPS = [
    ("Recenser les besoins", "Chaque responsable d’agence décrit les tâches à automatiser et le temps consacré à chacune."),
    ("Choisir un pilote", "Le comité retient deux agences aux volumes comparables et fixe les indicateurs avant le lancement."),
    ("Former les équipes", "Un référent montre aux conseillers comment reprendre un dossier incomplet et signaler une anomalie."),
    ("Mesurer les résultats", "Les responsables comparent les délais de traitement et les erreurs sur quatre semaines complètes."),
    ("Décider du déploiement", "La direction valide la suite si la qualité se maintient et si les délais diminuent dans chaque agence."),
]
STAGES = [
    ("Dépôt", "Le client transmet son dossier en ligne."),
    ("Contrôle", "Le conseiller vérifie toutes les pièces."),
    ("Analyse", "Le comité évalue le risque de crédit."),
    ("Décision", "Le client reçoit une réponse motivée."),
]
PHASES = ["Janv.", "Fév.", "Mars", "Avril", "Mai", "Juin"]
TASKS = [
    ("Analyse des dossiers", 1, 2), ("Choix des agences", 2, 2), ("Formation des équipes", 2, 3),
    ("Essai en agence", 3, 4), ("Suivi des délais", 3, 5), ("Décision de lancement", 6, 6),
]
VOLUMES = [
    ("Grenoble", 40, 35, 29, 98, 55, 37), ("Toulouse", 15, 25, 30, 55, 62, 18),
    ("Nantes", 75, 58, 60, 82, 62, 60), ("Lille", 51, 35, 40, 65, 50, 67),
]
DELAYS = [
    ("Grenoble", 4.2, 2.4), ("Toulouse", 6.9, 5.1), ("Lille", 1.3, 1.3), ("Nice", 1.8, 2.4), ("Nantes", 3.9, 1.8),
]
TITLE = "Cinq étapes pour tester le nouveau circuit de validation"
MESSAGE = "Le comité décide du déploiement après quatre semaines de mesure."
NOTE = "Vérifier les délais avant le vote."
SOURCE = "Comité de pilotage"


def _pilot(tmp_path, theme="atlas"):
    deck = birddeck.Deck("Validation des dossiers de prêt", subtitle="Projet pilote en agence", theme=theme,
                         folder=str(tmp_path))
    deck.cover()
    deck.steps(TITLE, STEPS, kicker="Plan de travail", source=SOURCE, notes=NOTE, message=MESSAGE)
    return deck


def _complete(tmp_path, theme):
    deck = _pilot(tmp_path, theme)
    deck.flow("Du dépôt du dossier à la réponse au client", STAGES, "Chaque agence dispose du même parcours de contrôle.",
              "Traitement des prêts", SOURCE)
    deck.roadmap("Le pilote précède la décision de juin", PHASES, TASKS, kicker="Calendrier", source=SOURCE,
                 message="Le comité dispose de trois mois de mesures avant le vote.")
    deck.heatmap("Le volume de demandes se concentre en avril", PHASES, VOLUMES, kicker="Demandes par mois",
                 message="Grenoble a reçu 98 demandes en avril.", source="Données fictives")
    deck.dumbbell("Le temps de réponse baisse dans trois agences", ["Avant", "Après"], DELAYS, unit="j",
                  message="Nantes passe de 3,9 à 1,8 jour par dossier.", source="Données fictives")
    deck.save(sources_slide=False)
    return json.loads((tmp_path / "deck.json").read_text())


def test_five_dense_steps_keep_requested_count_without_reflowing_previous_editions(tmp_path, monkeypatch):
    with monkeypatch.context() as legacy:
        legacy.setattr(birddeck, "ART_VERSION", 8)
        old = _pilot(tmp_path)
        assert len(old.slides) == 3
    deck = _pilot(tmp_path)
    deck.save(sources_slide=False)
    manifest = json.loads((tmp_path / "deck.json").read_text())
    assert not deckrender.structure_problems("Fais 2 diapositives.", manifest)
    slides = Presentation(tmp_path / "out.pptx").slides
    assert len(slides) == 2
    assert NOTE in slides[1].notes_slide.notes_text_frame.text
    texts = [s.text for s in slides[1].shapes if s.has_text_frame and s.text]
    assert texts[:2] == [TITLE, "PLAN DE TRAVAIL"]
    assert texts[2:17] == [s for i, pair in enumerate(STEPS, 1) for s in (str(i), *pair)]
    assert texts[17:19] == [MESSAGE, "Source : " + SOURCE]
    rows = [b for b in manifest["slides"][1]["boxes"] if b["role"] == "step-text"]
    assert len(rows) == 5 and min(b["pt"] for b in rows) >= 16
    assert all(a["y"] + a["h"] < b["y"] for a, b in zip(rows, rows[1:], strict=False))


@pytest.mark.parametrize("theme", ["atlas", "night", "corporate"])
def test_process_chain_and_overlapping_periods_are_native_and_editable(tmp_path, theme):
    manifest = _complete(tmp_path, theme)
    assert [s["layout"] for s in manifest["slides"]] == ["cover", "steps", "flow", "roadmap", "heatmap", "dumbbell"]
    assert not deckrender.check((tmp_path / "out.pptx").read_bytes(), manifest, [], "6 slides", suggestions=[])
    slides = Presentation(tmp_path / "out.pptx").slides
    arrows = [s for s in slides[2].shapes if s.name in dict(STAGES)]
    assert [s.auto_shape_type for s in arrows] == [MSO_SHAPE.PENTAGON] + [MSO_SHAPE.CHEVRON] * 3
    assert [s.text for s in arrows] == [a for a, _ in STAGES]
    assert all(t in slides[2].notes_slide.notes_text_frame.text for _, t in STAGES)
    bars = [s for s in slides[3].shapes if s.name in manifest["slides"][3]["data"]]
    assert len(bars) == len(TASKS)
    assert bars[0].left + bars[0].width == pytest.approx(bars[1].left + bars[1].width, abs=2)
    assert bars[1].left == bars[2].left < bars[3].left == bars[4].left < bars[5].left
    assert bars[1].width == bars[5].width < bars[0].width < bars[4].width
    assert "Formation des équipes · Fév. – Mars" in slides[3].notes_slide.notes_text_frame.text
    assert "Décision de lancement · Juin" in slides[3].notes_slide.notes_text_frame.text
    table, = [s.table for s in slides[4].shapes if s.has_table]
    assert [c.text for c in table.rows[0].cells] == ["", *PHASES]
    for i, record in enumerate(VOLUMES, 1):
        assert [c.text for c in table.rows[i].cells] == list(map(str, record))
        for j in range(1, len(PHASES) + 1):
            cell = table.cell(i, j)
            ink = cell.text_frame.paragraphs[0].runs[0].font.color.rgb
            assert birddeck._contrast(str(ink), str(cell.fill.fore_color.rgb)) >= 4.5
    assert table.cell(2, 2).fill.fore_color.rgb != table.cell(1, 4).fill.fore_color.rgb
    points = [b for b in manifest["slides"][5]["boxes"] if b["role"] == "point"]
    assert len(points) == len(DELAYS) * 2
    for i, (label, before, after) in enumerate(DELAYS):
        first, last = [p["x"] + p["w"] / 2 for p in points[i * 2:i * 2 + 2]]
        assert (first > last) == (before > after)
        assert (first < last) == (before < after)
        assert label in slides[5].notes_slide.notes_text_frame.text


def test_continuations_repeat_only_the_axis_and_dense_flow_keeps_all_words(tmp_path):
    deck = birddeck.Deck("Circuit de validation", folder=str(tmp_path))
    deck.cover()
    stages = [(name, f"{detail} {detail}") for name, detail in STEPS]
    deck.flow(TITLE, stages, message=MESSAGE, notes=NOTE)
    tasks = [*TASKS, ("Publication du bilan", 6, 6)]
    deck.roadmap("Calendrier du projet", PHASES, tasks, message=MESSAGE, notes=NOTE)
    deck.save(sources_slide=False)
    pages = list(Presentation(tmp_path / "out.pptx").slides)[1:]
    content = [[s.text for s in p.shapes if s.has_text_frame and s.text] for p in pages]
    assert [t for page in content[:-2] for t in page if t in dict(stages).values()] == [v for _, v in stages]
    assert [t for page in content[-2:] for t in page if t in PHASES] == PHASES * 2
    assert [t for page in content[-2:] for t in page if t in {task[0] for task in tasks}] == [t[0] for t in tasks]
    assert [i for i, page in enumerate(content) if MESSAGE in page] == [len(pages) - 3, len(pages) - 1]
    assert [i for i, p in enumerate(pages) if NOTE in p.notes_slide.notes_text_frame.text] == [0, len(pages) - 2]


@pytest.mark.parametrize("first,last", [(0, 1), (2, 1), (1, 7), (True, 1), (1, 1.5)])
def test_impossible_durations_are_not_silently_drawn(tmp_path, first, last):
    deck = birddeck.Deck("Projet", folder=str(tmp_path))
    deck.cover()
    deck.roadmap("Calendrier", PHASES, [("Essai", first, last)])
    with pytest.raises(birddeck.DeckError, match="period numbers"):
        deck.save()
    assert not (tmp_path / "out.pptx").exists()


def test_colour_and_point_positions_are_consistent_across_continuations(tmp_path):
    rows = [(f"Agence {name}", first, last) for name, first, last in (
        ("A", -1, 0), ("B", 2, 5), ("C", -1, 1), ("D", 1, 2), ("E", 0, 0), ("F", 3, 8), ("G", -5, 0),
    )]
    deck = birddeck.Deck("Bilan", folder=str(tmp_path))
    deck.cover()
    deck.heatmap("Mesures par agence", ["Juin", "Août"], rows, unit="%")
    deck.dumbbell("Écarts par agence", ["Juin", "Août"], rows, unit="%")
    deck.save(sources_slide=False)
    slides = Presentation(tmp_path / "out.pptx").slides
    assert len(slides) == 5
    a, b = [s.table for page in [slides[1], slides[2]] for s in page.shapes if s.has_table]
    assert a.cell(1, 2).text == b.cell(1, 1).text == "0 %"
    assert a.cell(1, 2).fill.fore_color.rgb == b.cell(1, 1).fill.fore_color.rgb
    assert "Agence G · Juin -5 % · Août 0 %" in slides[4].notes_slide.notes_text_frame.text
    for page in deck.slides[3:]:
        assert [b["text"] for b in page["boxes"] if b["role"] == "axis"] == ["-5 %", "8 %"]
    xs = [[p["x"] + p["w"] / 2 for p in page["boxes"] if p["role"] == "point"] for page in deck.slides[3:]]
    assert xs[0][1] == pytest.approx(xs[1][0])
    assert xs[0][1] == pytest.approx(xs[1][1])
    assert xs[0][1] == pytest.approx(xs[1][4] + (xs[1][3] - xs[1][4]) * 5 / 13)


def test_constant_series_have_coincident_points_without_fictitious_axis_or_range(tmp_path):
    deck = birddeck.Deck("Bilan", folder=str(tmp_path), lang="en")
    deck.cover()
    deck.dumbbell("Targets", ["June", "August"], [("North", 4.5, 4.5), ("South", 4.5, 4.5)], unit="kg")
    deck.save(sources_slide=False)
    boxes = deck.slides[1]["boxes"]
    assert [b["text"] for b in boxes if b["role"] == "axis"] == ["4.5 kg"]
    assert not [b for b in boxes if b["role"] == "span"]
    assert len({round(b["x"] + b["w"] / 2, 4) for b in boxes if b["role"] == "point"}) == 1


@pytest.mark.parametrize("layout", ["heatmap", "dumbbell"])
@pytest.mark.parametrize("values", [(1,), (1, 2, 3), (False, 1), (None, 1), (2, "6 %"), (2, float("nan")), (float("inf"), 0)])
def test_missing_or_invalid_measurements_never_become_zero(tmp_path, layout, values):
    deck = birddeck.Deck("Bilan", folder=str(tmp_path))
    deck.cover()
    getattr(deck, layout)("Mesures par agence", ["Juin", "Août"], [("Nord", *values)])
    with pytest.raises(birddeck.DeckError, match="finite numbers"):
        deck.save()
    assert not (tmp_path / "out.pptx").exists()


@pytest.mark.skipif(not all(shutil.which(exe) for exe in ("soffice", "pdftoppm", "pdftotext")),
                    reason="LibreOffice and Poppler are required")
def test_real_office_render_keeps_all_process_text_and_passes_visual_checks(tmp_path):
    manifest = _complete(tmp_path, "atlas")
    profile = (tmp_path / "profile").as_uri()
    subprocess.run(["soffice", "-env:UserInstallation=" + profile, "--headless", "--convert-to", "pdf", "out.pptx"],
                   cwd=tmp_path, check=True, timeout=40)
    subprocess.run(["pdftoppm", "-scale-to", "1024", "-jpeg", "out.pdf", "page"], cwd=tmp_path,
                   check=True, timeout=20)
    shots = [p.read_bytes() for p in sorted(tmp_path.glob("page-*.jpg"))]
    assert len(shots) == 6
    assert not deckrender.check((tmp_path / "out.pptx").read_bytes(), manifest, shots, "6 slides", suggestions=[])
    text = subprocess.check_output(["pdftotext", "-raw", "out.pdf", "-"], cwd=tmp_path, timeout=10).decode()
    pages = [" ".join(s.split()) for s in text.split("\f")]
    assert all(t in pages[1] for pair in STEPS for t in pair)
    assert all(t in pages[2] for pair in STAGES for t in pair)
    assert all(task in pages[3] for task, _, _ in TASKS)
    assert all(str(t) in pages[4] for r in VOLUMES for t in r)
    assert all(str(t).replace(".", ",") in pages[5] for r in DELAYS for t in r)
