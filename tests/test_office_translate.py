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
    # One rule: a language copy never counts as a source; the latest edited version of the person's document is
    # what they are looking at, so it is the one translated; a named file or version wins.
    made = [{"turn": 1, "name": "rapport_ventes-EN.docx"}, {"turn": 2, "name": "rapport_ventes-v2.docx"}]
    upload, edited = "rapport_ventes.docx", ".bird_made/0002/rapport_ventes-v2.docx"
    assert office_translate.plan("traduis en espagnol", [], [upload], made) == (edited, "Spanish")
    assert office_translate.plan("traduis la version 2 en espagnol", [], [upload], made) == (edited, "Spanish")
    assert office_translate.plan("traduis rapport_ventes-v2.docx en espagnol", [], [upload], made) == (edited, "Spanish")
    assert office_translate.plan("traduis la v1 en espagnol", [], [upload], made) == (upload, "Spanish")
    assert office_translate.plan("traduis rapport_ventes.docx en espagnol", [], [upload], made) == (upload, "Spanish")
    # another document's copy, or several distinct uploads with none designated: the agent decides
    made = [{"turn": 1, "name": "autre-EN.docx"}]
    assert office_translate.plan("traduis en espagnol", [], [upload], made) == (None, None)
    assert office_translate.plan("traduis en espagnol", [], [upload, "contrat.docx"], []) == (None, None)


@pytest.mark.parametrize("words", [
    "traduis ce contrat en anglais. L'original est en allemand.", "traduis ce document en anglais, pas en allemand",
    "ce document est en espagnol, traduis-le en français", "ce document est en espagnol, traduis-le",
    "compare la version en anglais et en allemand", "traduis ce document en anglais (il est en allemand)",
    "ce document a été traduit en allemand, vérifie la traduction", "translate the German parts to English",
    "traduis ce document en espagnol et en arabe", "traduis ce document en anglais et en japonais",
    "traduis ce document en japonais", "translate this document into Spanish and Korean",
    "traduis-le en anglais et envoie-le à Pierre en allemand", "traduis ce document en chinois traditionnel",
])
def test_a_language_named_elsewhere_is_no_second_target_and_none_is_dropped(words):
    """Review 16/12/2026: « L'original est en allemand » became a German copy, « et en arabe » vanished."""
    for ext in (".docx", ".pptx"):
        assert office_translate.targets(words, ext) is None


@pytest.mark.parametrize(("words", "expected"), [
    ("traduis ce document en anglais et en allemand", ("English", "German")),
    ("translate this document from German into Spanish and Italian", ("Spanish", "Italian")),
    ("traduis ce document de l'anglais vers l'espagnol", ("Spanish",)),
    ("traduis ce document en néerlandais sans changer la mise en page", ("Dutch",)),
    ("traduis ce document en espagnol en gardant la mise en page", ("Spanish",)),
    ("Fais une version en français", ("French",)),
])
def test_one_asked_list_gives_every_target(words, expected):
    assert office_translate.targets(words, ".docx") == expected


def _effort(mapping, language, reply):
    import json
    from types import SimpleNamespace

    run = SimpleNamespace()
    translate_turn_usage = translate_turn._translation_usage
    translate_turn._translation_usage = lambda run, out: None
    try:
        changes = office_translate.best_effort(
            run, mapping, list(translate_turn._groups(mapping)), language,
            lambda batch, retry=False: {"text": json.dumps({k: reply(k, v) for k, v in batch.items()})})
    finally:
        translate_turn._translation_usage = translate_turn_usage
    return changes, run.office_kept


EN = {f"p{i}": f"The quarterly report number {i} shows that revenue grew strongly across all the regions this year."
      for i in range(20)}
DE = {f"p{i}": f"Der Quartalsbericht Nummer {i} zeigt, dass der Umsatz in allen Regionen stark gestiegen ist."
      for i in range(20)}


@pytest.mark.parametrize(("mapping", "language"), [(EN, "Spanish"), (DE, "Spanish"), (EN, "Italian"), (EN, "Dutch"),
                                                   (DE, "Portuguese"), (DE, "English")])
def test_prose_echoed_unchanged_is_never_delivered_as_translated(mapping, language):
    """Review 16/12/2026: 1 passage of 20 translated was delivered as a translation, with no note."""
    def one(key, value):
        return f"Informe trimestral número {key[1:]} traducido." if key == "p0" else value

    with pytest.raises(translate_turn.Incomplete):
        _effort(mapping, language, one)
    with pytest.raises(translate_turn.Incomplete):
        _effort(mapping, language, lambda key, value: value)
    assert not office_translate.already(mapping, language)  # a German file is not « déjà en anglais »


def test_a_few_echoed_passages_are_kept_and_said():
    def most(key, value):
        return value if key in ("p3", "p7") else f"El informe trimestral número {key[1:]} muestra un fuerte aumento."

    changes, kept = _effort(EN, "Spanish", most)
    assert len(changes) == 18 and kept == ["p3", "p7"]
    assert office_translate.note(kept, "fr").startswith("2 passages ont gardé leur formulation d’origine")


def test_a_reply_in_another_language_is_refused():
    french = "Le rapport trimestriel numéro {} montre une forte croissance dans toutes les régions cette année."
    with pytest.raises(translate_turn.Incomplete):
        _effort(EN, "Spanish", lambda key, value: french.format(key[1:]))
    assert office_translate.language_of(french.format(3)) == "French"
    assert office_translate.language_of("El informe muestra que las ventas son muy altas para este año") == "Spanish"
    assert office_translate.language_of("Budget 2027") is None
