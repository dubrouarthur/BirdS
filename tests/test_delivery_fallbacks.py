"""Do not confuse an inline alternative with an attachment, even after a partial delivery."""

import pytest

from birds.harness.agent import Step
from birds.harness.deliveries import Batch
from tests.test_partial_deliveries import BAD, GOOD, LYON, PARIS, execute, word_cities


@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("lang,answer", [
    ("fr", "Voici les données à copier dans Excel : Paris, 700 €."),
    ("en", "Here is the data for Excel: Paris, €700."),
    ("fr", "Le rapport Word est prêt pour un import dans Excel."),
    ("en", "The two Word files are ready to import into Excel."),
    ("fr", "Le rapport inclut la mention « Le classeur est prêt. »"),
    ("en", 'The report includes the phrase "The workbook is ready."'),
    ("fr", "Voici les notes sur le classeur original."),
    ("en", "Here is a summary of your original spreadsheet."),
])
def test_inline_alternative_cannot_trigger_another_write(tmp_path, first, lang, answer):
    # A needless retry would create a third file, even though the model settled on a fallback.
    run, llm = execute(tmp_path, [LYON, BAD, PARIS, answer, GOOD, "OK"], first, lang=lang)
    assert len(llm.prompts) == 4 and len(run.steps) == 3
    assert len(run.files) == 2 and word_cities(tmp_path, run) == [["Lyon"], ["Paris"]]
    assert run.answer == run.messages[-1]["content"] == answer


@pytest.mark.parametrize("lang,claim,fallback", [
    ("fr", "Le classeur est prêt.", "Voici les données à copier dans Excel : Paris, 700 €."),
    ("en", "The spreadsheet is ready.", "Here is the data for Excel: Paris, €700."),
    ("fr", "Le classeur est prêt.", "Lisez « Bonjour. Le classeur est prêt. À bientôt. »"),
    ("en", "The spreadsheet is ready.", 'Use the phrase “Hi. The spreadsheet is ready. Thanks.”'),
])
def test_repeated_wrong_claim_loses_only_the_receipt(tmp_path, lang, claim, fallback):
    answer = claim + " " + fallback
    run, llm = execute(tmp_path, [LYON, BAD, PARIS, answer, answer], True, lang=lang)
    assert len(llm.prompts) == 5 and len(run.files) == 2
    assert run.answer.endswith(fallback)
    assert run.answer.count(claim) == fallback.count(claim)
    assert "Excel" in run.answer.removesuffix(fallback)
    assert run.messages[-1]["content"] == run.answer


@pytest.mark.parametrize("writer,reference,claim", [
    ("make_sheet", "Excel est disponible dans Microsoft 365.", "Le fichier Excel est disponible."),
    ("make_word", "Word is available on desktop.", "The Word file is available."),
    ("make_deck", "Voici les données à importer dans PowerPoint.", "Voici la présentation PowerPoint."),
    ("make_slides", "The presentation created in 2008 describes the launch.", "The deck is ready."),
    ("make_excel", "Le classeur créé en 2008 décrit la réforme.", "Le classeur a bien été créé."),
    ("make_document", "Here is the outline to paste into Word.", "Here is your Word document."),
])
def test_application_mentions_are_not_receipts(writer, reference, claim):
    other, file = ("make_sheet", "costs.xlsx") if writer in ("make_word", "make_document") else (
        "make_document", "notes.docx")
    batch = Batch([Step(0, other, {}), Step(1, writer, {}, error="private")])
    assert batch.settle(reference, [file], "fr") == reference
    result = batch.settle(reference + " " + claim, [file], "fr")
    assert reference in result and claim not in result
    assert "private" not in result


@pytest.mark.parametrize("files", [[], ["notes.docx"]])
def test_quote_with_multiple_sentences_preserved_next_to_the_actual_receipt(files):
    steps = [Step(0, "make_document", {})] if files else []
    batch = Batch([*steps, Step(1, "make_sheet", {}, error="invalid")])
    quote = "Veuillez afficher « Bonjour. Le classeur est prêt. À bientôt. »"
    claim = "Le classeur est prêt."
    assert batch.settle(quote, files, "fr") == quote
    answer = batch.settle(claim + " " + quote, files, "fr")
    assert answer.endswith(quote) and answer.count(claim) == 1
    reverse = batch.settle(quote + " " + claim, files, "fr")
    assert reverse.endswith(quote) and reverse.count(claim) == 1


@pytest.mark.parametrize("files", [[], ["notes.docx"]])
@pytest.mark.parametrize("answer", [
    "Voici le classeur Excel : « Paris 700 €, Lyon 135 € »",
    'Here is the spreadsheet — "Paris €700, Lyon €135"',
])
def test_quoted_values_are_inline_content(files, answer):
    steps = [Step(0, "make_document", {})] if files else []
    batch = Batch([*steps, Step(1, "make_sheet", {}, error="invalid")])
    assert batch.settle(answer, files, "fr") == answer


@pytest.mark.parametrize("claim", [
    'The spreadsheet "Budget" is ready.', "Le classeur « Budget » est prêt.",
    "The Excel spreadsheet is attached below.", "All three files are ready below.",
    "Attached is your Excel workbook.", "The Excel spreadsheet has been successfully created.",
    "The workbook is done.", "I have created an Excel spreadsheet.",
    "Les deux fichiers Word et Excel ont été créés.", "Le classeur est terminé.",
    "Les rapports et le budget Excel sont prêts.", "J’ai créé un classeur Excel.",
    "Le fichier Excel est joint.", "Le classeur est disponible ci-dessous.",
])
def test_named_file_claim_still_requires_a_real_attachment(claim):
    batch = Batch([Step(0, "make_document", {}), Step(1, "make_sheet", {}, error="invalid")])
    assert batch.conflicts(claim, ["notes.docx"]) == [claim]
    assert batch.settle(claim, ["notes.docx", "budget.xlsx"], "fr") == claim


@pytest.mark.parametrize("partial", [False, True])
@pytest.mark.parametrize("claim", [
    "The PowerPoint presentation is attached below.", "La présentation est jointe ci-dessous.",
    "Ci-joint le diaporama.", "The deck is attached.", "La présentation est jointe.",
])
def test_explicit_attachment_claim_does_not_erase_an_inline_fallback(partial, claim):
    steps = [Step(0, "make_document", {})] if partial else []
    batch = Batch([*steps, Step(1, "make_deck", {}, error="private")])
    files = ["notes.docx"] if partial else []
    text = "Voici le plan ci-dessous.\n\n1. Introduction\n2. Conclusion"
    answer = batch.settle(claim + "\n" + text, files, "fr")
    assert claim not in answer and answer.endswith(text)
    assert batch.settle(text, files, "fr") == text
    assert batch.settle(claim, [*files, "deck.pptx"], "fr") == claim


@pytest.mark.parametrize("text", [
    "Voici la présentation ci-dessous.", "Here is the presentation below.",
    "La présentation jointe ci-dessous date de 1998.", "The presentation attached below needs editing.",
])
def test_inline_presentation_or_input_never_implies_an_attachment(text):
    batch = Batch([Step(0, "make_deck", {}, error="private")])
    assert batch.settle(text, [], "fr") == text
