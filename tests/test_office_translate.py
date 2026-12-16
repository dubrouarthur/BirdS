"""Word / PowerPoint translation requests: targets, several copies, one attachment among several (audit 16/12/2026,
DOC-1, DOC-2, DOC-3, DOC-5 and the production runs of the same day)."""

import base64
import io

import pytest
from docx import Document

from birds.canvas import pptx_text
from birds.web import office_translate, translate_turn
from tests import test_translate_turn as chat

backend_fixture = chat.backend_fixture


@pytest.mark.parametrize("words", [
    "traduis en anglais en gardant la mise en page",
    "traduis-le en anglais en entier",
    "traduis en anglais en un seul fichier",
])
@pytest.mark.parametrize("ext", [".docx", ".pptx", ".pdf"])
def test_a_target_followed_by_en_keeps_the_layout_path(words, ext):
    assert translate_turn.target(words, ext) == "English"


def test_source_then_target_still_reads_the_target():
    assert translate_turn.target("traduis en français en gardant les images", ".docx") == "French"
    assert translate_turn.target("traduis en anglais vers le français", ".pptx") == "French"
    assert office_translate.targets("traduis de l’anglais vers l’espagnol", ".docx") == ("Spanish",)


@pytest.mark.parametrize(("words", "expected"), [
    ("traduis en allemand", ("German",)),
    ("traduis en espagnol", ("Spanish",)),
    ("Translate this file into Italian", ("Italian",)),
    ("traduis en espagnol en gardant la mise en page", ("Spanish",)),
    ("traduis ce document en anglais et en allemand", ("English", "German")),
    ("traduis-le en anglais puis en chinois", ("English", "Chinese")),
    ("Translate into Spanish and Italian", ("Spanish", "Italian")),
])
def test_office_targets(words, expected):
    assert office_translate.targets(words, ".docx") == expected
    assert office_translate.targets(words, ".pptx") == expected


@pytest.mark.parametrize("words", [
    "traduis le titre en espagnol", "résume en espagnol", "Ne traduis pas en allemand",
    "traduis la page 2 en espagnol", "réponds en italien",
])
def test_partial_or_other_requests_stay_with_the_agent(words):
    assert office_translate.targets(words, ".pptx") is None


def test_one_attachment_designated_among_several():
    both = ["note_service.pdf", "rapport_ventes.docx"]
    plan = office_translate.plan
    assert plan("traduis le document Word en anglais", both, [], []) == ("rapport_ventes.docx", "English")
    assert plan("traduis le premier document en anglais", [], both, []) == ("note_service.pdf", "English")
    assert plan("traduis le premier document en anglais", both[1:], both[:1], []) == ("note_service.pdf", "English")
    assert plan("traduis le deuxième fichier en espagnol", both, [], []) == ("rapport_ventes.docx", "Spanish")
    assert plan("traduis rapport_ventes.docx en italien", both, [], []) == ("rapport_ventes.docx", "Italian")
    assert plan("traduis la présentation en espagnol", ["plan.pptx", "rapport.docx"], [], []) == ("plan.pptx", "Spanish")
    # Still ambiguous: the agent asks, the harness never guesses.
    assert plan("traduis en espagnol", both, [], []) == (None, None)
    assert plan("traduis le document en anglais", ["a.docx", "b.docx"], [], []) == (None, None)
    assert plan("traduis le troisième document en anglais", both, [], []) == (None, None)


def _docx(*paragraphs):
    doc = Document()
    for text in paragraphs:
        doc.add_paragraph(text)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def test_spanish_powerpoint_goes_through_the_native_copy(backend_fixture, monkeypatch):
    result, calls = chat.request_file(
        backend_fixture, monkeypatch, "traduis en espagnol", "plan.pptx", chat.package("pptx", "Our 2025 outlook"),
        lambda batch: dict.fromkeys(batch, "Nuestras perspectivas 2025"),
    )
    (file,) = result["files"]
    assert file["name"] == "plan-ES.pptx" and len(calls) == 1
    assert list(pptx_text.map_text(base64.b64decode(file["data"])).values()) == ["Nuestras perspectivas 2025"]


def test_two_languages_deliver_two_word_copies(backend_fixture, monkeypatch):
    languages = []

    def translate(batch):
        languages.append(len(languages))
        word = "Report" if len(languages) == 1 else "Bericht"
        return {key: value.replace("Rapport", word) for key, value in batch.items()}

    result, _ = chat.request_file(
        backend_fixture, monkeypatch, "traduis ce document en anglais et en allemand", "rapport.docx",
        _docx("Rapport 2026"), translate,
    )
    assert [f["name"] for f in result["files"]] == ["rapport-EN.docx", "rapport-DE.docx"]
    assert "**Anglais**" in result["content"] and "**Allemand**" in result["content"]


def test_file_already_in_the_target_language_is_said_not_refused(backend_fixture, monkeypatch):
    text = "The quarterly report shows that sales in the west are higher than in the other regions of the country."
    result, calls = chat.request_file(
        backend_fixture, monkeypatch, "traduis en anglais", "report.docx", _docx(text), lambda batch: batch,
    )
    assert not result.get("files") and len(calls) == 1
    assert "semble déjà en anglais" in result["content"] and "pas pu vérifier" not in result["content"]


def test_note_names_the_slides_to_reread():
    assert office_translate.note([], "fr") == ""
    assert office_translate.note(["s2.p1", "s2.p3", "s5.t1.r1.c1"], "en") == (
        "3 passages kept their original wording (slides 2, 5): please re-read them.")
    assert office_translate.note(["p4"], "fr") == "1 passage a gardé sa formulation d’origine : à relire."


def test_second_language_starts_again_from_the_upload():
    """Live 16/12/2026: after « traduis en anglais », « traduis en espagnol » went through the edit loop (-v2)
    because the English copy counted as a second document."""
    made = [{"turn": 1, "name": "rapport_ventes-EN.docx"}]
    assert office_translate.plan("traduis en espagnol", [], ["rapport_ventes.docx"], made) == (
        "rapport_ventes.docx", "Spanish")
    # an edited version beside the upload stays the agent's choice, as before; so does another document's copy
    made = [{"turn": 1, "name": "rapport_ventes-EN.docx"}, {"turn": 2, "name": "rapport_ventes-v2.docx"}]
    assert office_translate.plan("traduis en espagnol", [], ["rapport_ventes.docx"], made) == (None, None)
    made = [{"turn": 1, "name": "autre-EN.docx"}]
    assert office_translate.plan("traduis en espagnol", [], ["rapport_ventes.docx"], made) == (None, None)
