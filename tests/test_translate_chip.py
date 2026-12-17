"""The « Traduire » chip under the message box (birds/web/static/quick-actions.js): the exact request it puts in
the box, in French and in English, is a whole-file translation for the server, so the copy keeps the file's format
(PDF, Word, PowerPoint). The person may type another language over the selected one."""

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.web import office_translate, translate_turn

STATIC = Path(translate_turn.__file__).parent / "static"
AGENT = SimpleNamespace(_allowed=lambda: {"read_file", "make_document", "make_slides"})


def _chip(key):
    """The two values of an i18n key, French block first (i18n.js)."""
    found = re.findall(rf'^\s*"{re.escape(key)}": "([^"]+)",$', (STATIC / "i18n.js").read_text(encoding="utf-8"), re.M)
    assert len(found) == 2, key
    return found


FR, EN = _chip("qa.translate.doc")
FR_SEL, EN_SEL = _chip("qa.translate.doc.sel")


def test_the_chip_says_what_it_does_in_both_languages():
    assert _chip("qa.translate") == ["Traduire", "Translate"]
    assert (FR, EN) == ("Traduis ce document en anglais.", "Translate this document into French.")
    assert FR.count(FR_SEL) == 1 and EN.count(EN_SEL) == 1  # the language, selected in the message box
    assert re.search(r"^\s*translate:\s*$", (STATIC / "core.js").read_text(encoding="utf-8"), re.M)  # its icon


@pytest.mark.parametrize(("prompt", "language"), [(FR, "English"), (EN, "French")])
@pytest.mark.parametrize("name", ["Contrat.pdf", "Rapport.docx", "Plan.pptx"])
def test_the_chip_request_is_a_whole_file_translation_that_keeps_the_format(prompt, language, name):
    assert translate_turn.plan(AGENT, prompt, [name], [], []) == (name, language)
    assert office_translate.plan(prompt, [name], [], []) == (name, language)
    if name.endswith(".pdf"):
        assert translate_turn._pdf_request(prompt, [name], [], [], []) == (name, language)
        assert translate_turn.rebuilt_elsewhere(prompt, [name], [], [], []) is True


@pytest.mark.parametrize(("typed", "language"), [
    ("espagnol", "Spanish"), ("allemand", "German"), ("italien", "Italian"), ("français", "French"),
])
@pytest.mark.parametrize("name", ["Contrat.pdf", "Rapport.docx", "Plan.pptx"])
def test_another_language_typed_over_the_selected_one_keeps_the_same_path(typed, language, name):
    assert translate_turn.plan(AGENT, FR.replace(FR_SEL, typed), [name], [], []) == (name, language)


@pytest.mark.parametrize(("typed", "language"), [("Spanish", "Spanish"), ("German", "German"), ("English", "English")])
@pytest.mark.parametrize("name", ["Contrat.pdf", "Rapport.docx", "Plan.pptx"])
def test_another_language_typed_in_english_keeps_the_same_path(typed, language, name):
    assert translate_turn.plan(AGENT, EN.replace(EN_SEL, typed), [name], [], []) == (name, language)
