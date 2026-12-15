"""Presentation edits should not leave stale numbers in auto-generated speaker notes."""

import io
import json

import pytest
from pptx import Presentation

from birds.canvas import pptx_charts
from birds.canvas.birddeck import Deck
from birds.canvas.mirror_notes import sync_notes
from birds.harness import deckcode
from tests.test_native_slides import _package, _parts

SLIDE = "ppt/slides/slide2.xml"
NOTES = "ppt/notesSlides/notesSlide2.xml"
OLD = "Au T2, il manque 15 000 €."
NEW = "Au T2, il manque 5 000 €."


def _deck(folder, notes=None):
    deck = Deck("Pilotage", folder=str(folder))
    deck.cover()
    deck.chart("Chiffre d’affaires", "column", ["T1", "T2"],
               {"Ventes": [125000, 135000], "Objectif": [135000, 150000]}, message=OLD, unit="€ HT", notes=notes)
    deck.save(sources_slide=False)
    data = (folder / "out.pptx").read_bytes()
    meta = json.loads((folder / "deck.json").read_text())
    meta["fp"] = deckcode.fingerprint(data)
    return deckcode.embed(data, "# test", meta)


@pytest.fixture(scope="module")
def original(tmp_path_factory):
    return _deck(tmp_path_factory.mktemp("mirror"))


def _edit(data, *, series=False, explicit=None):
    parts = _parts(data)
    parts[SLIDE] = parts[SLIDE].replace(OLD.encode(), NEW.encode())
    if explicit:
        parts[NOTES] = parts[NOTES].replace(OLD.encode(), explicit.encode())
    edited = _package(parts)
    if series:
        oid, = pptx_charts.values(edited)
        edited = pptx_charts.edit(edited, [{"op": "set_value", "id": oid + "!B3", "value": 145000}], [])
    return edited


def _notes(data):
    return Presentation(io.BytesIO(data)).slides[1].notes_slide.notes_text_frame.text.splitlines()


def test_native_editor_saves_data_and_generated_notes_together(original):
    from birds.web.native_slides import process

    _, blocks = process(original, [])
    chart, = [b for b in blocks if b.get("chartEditable")]
    message, = [b for b in blocks if b.get("text") == OLD]
    edited, result = process(original, [
        {"id": message["id"], "text": NEW},
        {"id": chart["id"], "chartValues": [[125000, 145000], [135000, 150000]]},
    ])
    assert _notes(edited)[1:3] == [NEW, "Ventes T1 125000 € HT · T2 145000 € HT"]
    assert deckcode.embedded(edited) is None
    assert process(edited, [])[1] == result
    assert _notes(original)[1] == OLD


def test_notes_follow_the_visible_text_and_the_native_chart_not_other_matching_numbers(original):
    edited = _edit(original, series=True)
    fixed = sync_notes(original, edited)
    assert _notes(fixed) == [
        "Chiffre d’affaires", NEW, "Ventes T1 125000 € HT · T2 145000 € HT", "Objectif T1 135000 € HT · T2 150000 € HT",
    ]
    parts = _parts(edited)
    assert parts | {NOTES: _parts(fixed)[NOTES]} == _parts(fixed)
    assert sync_notes(original, fixed) == fixed


def test_explicit_note_edits_win_in_either_version(original):
    manual = "Le comité doit valider ce trimestre."
    edited = _edit(original, series=True, explicit=manual)
    fixed = sync_notes(original, edited)
    assert _notes(fixed)[1] == manual and "145000" in _notes(fixed)[2]
    before = _parts(original)
    before[NOTES] = before[NOTES].replace(OLD.encode(), manual.encode())
    raw = _package(before)
    edited = _edit(raw)
    assert sync_notes(raw, edited) == edited


def test_author_notes_matching_one_of_the_visible_phrases_are_not_generated(tmp_path):
    authored = _deck(tmp_path, notes=OLD)
    after = _edit(authored)
    assert sync_notes(authored, after) == after


def test_text_formatting_and_personalised_notes_are_preserved(original):
    parts = _parts(original)
    phrase = b"<a:r><a:t>" + OLD.encode()
    parts[NOTES] = parts[NOTES].replace(phrase, b'<a:r><a:rPr b="1"/><a:t>' + OLD.encode())
    raw = _package(parts)
    fixed = sync_notes(raw, _edit(raw))
    frame = Presentation(io.BytesIO(fixed)).slides[1].notes_slide.notes_text_frame
    assert frame.paragraphs[1].runs[0].font.bold and frame.paragraphs[1].text == NEW


@pytest.mark.parametrize("case", ["import", "no_notes", "broken_manifest", "ambiguous", "break", "duplicate_text"])
def test_no_guessing_or_creating_notes(original, case):
    parts = _parts(original)
    if case == "import":
        del parts["customXml/birdDeck.xml"]
    elif case == "broken_manifest":
        parts["customXml/birdDeck.xml"] = b"<damaged"
    elif case == "no_notes":
        del parts[NOTES]
    elif case == "ambiguous":
        parts[NOTES] = parts[NOTES].replace(b"Au T2, ", b"Au T2, </a:t></a:r><a:r><a:t>")
    elif case == "break":
        parts[NOTES] = parts[NOTES].replace(b"<a:r><a:t>Au T2, ", b"<a:br/><a:r><a:t>Au T2, ")
    else:
        parts[SLIDE] = parts[SLIDE].replace("Chiffre d’affaires".encode(), OLD.encode())
    raw = _package(parts)
    after = _edit(raw)
    assert raw != after
    assert sync_notes(raw, after) == after


def _native(data, value):
    from birds.web.native_slides import process

    chart, = [b for b in process(data, [])[1] if b.get("label") == "chart"]
    updated, blocks = process(data, [{"id": chart["id"], "chartValues": [[125000, value], [135000, 150000]]}])
    assert blocks == process(updated, [])[1]
    assert deckcode.embedded(updated) is None
    return updated


def test_native_repeated_edits_keep_generated_series_after_source_removal(original):
    from lxml import etree

    first = _native(original, 145000)
    assert "T2 145000 € HT" in _notes(first)[2]
    frame = etree.fromstring(_parts(first)[NOTES])
    marker, = frame.iter("{urn:bird:mirror-notes:1}lines")
    assert len(marker) == 0 and not marker.text
    assert all(len(value) == 64 for value in marker.get("digests").split())
    second = _native(first, 148000)
    assert "T2 148000 € HT" in _notes(second)[2]
    assert "T2 149000 € HT" in _notes(_native(second, 149000))[2]


def test_personalised_notes_between_two_native_edits_are_never_overwritten(original):
    first = _native(original, 145000)
    parts = _parts(first)
    parts[NOTES] = parts[NOTES].replace(b"T2 145000", b"T2 145000.0")
    authored = _package(parts)
    assert _parts(_native(authored, 148000))[NOTES] == parts[NOTES]


def test_repeated_text_edit_without_executable_descriptor(original):
    first = _native(original, 145000)
    fixed = sync_notes(first, _edit(first))
    assert _notes(fixed)[1] == NEW
    parts = _parts(fixed)
    parts[SLIDE] = parts[SLIDE].replace(NEW.encode(), b"Un nouvel objectif")
    assert _notes(sync_notes(fixed, _package(parts)))[1] == "Un nouvel objectif"
