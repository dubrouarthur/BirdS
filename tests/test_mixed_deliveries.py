"""Mixed Office summaries. Keep useful text while the model can retry only the missing output."""

import openpyxl
import pytest

from birds.harness.agent import Step
from birds.harness.deliveries import Batch
from tests.test_partial_deliveries import BAD, GOOD, LYON, PARIS, execute, word_cities


@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("lang,answer", [
    ("fr", "Les deux rapports sont prêts et le classeur reste à créer."),
    ("en", "Both Word documents are ready and the spreadsheet is still pending."),
    ("fr", "Le rapport est prêt, le classeur Excel sera disponible plus tard."),
    ("en", "The reports are ready, the workbook still needs to be created."),
])
def test_pending_workbook_does_not_inherit_the_report_status(tmp_path, first, lang, answer):
    # A false alarm would let the model take an extra action after its honest answer.
    run, llm = execute(tmp_path, [LYON, BAD, PARIS, answer, GOOD, "OK"], first, lang=lang)
    assert len(llm.prompts) == 4 and len(run.steps) == 3
    assert run.answer == run.messages[-1]["content"] == answer
    assert len(run.files) == 2 and word_cities(tmp_path, run) == [["Lyon"], ["Paris"]]


@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("lang,answer,kept", [
    ("fr", "Le classeur est prêt mais le PDF manque.", "Le PDF manque."),
    ("en", "The PDF failed, but the spreadsheet is ready.", "The PDF failed."),
    ("fr", "Les rapports sont prêts, le classeur est prêt, mais le PDF n’a pas pu être créé.",
     "Les rapports sont prêts, mais le PDF n’a pas pu être créé."),
    ("en", "The workbook is ready; here is the data to copy: Paris, €700, Lyon, €135.",
     "Here is the data to copy: Paris, €700, Lyon, €135."),
])
def test_repeated_false_claim_keeps_the_other_clauses(tmp_path, first, lang, answer, kept):
    run, llm = execute(tmp_path, [LYON, BAD, PARIS, answer, answer, GOOD], first, lang=lang)
    assert len(llm.prompts) == 5 and len(run.steps) == 3
    assert len(run.files) == 2 and word_cities(tmp_path, run) == [["Lyon"], ["Paris"]]
    note, remaining = run.answer.split("\n\n")
    assert "Excel" in note and remaining == kept
    assert run.messages[-1]["content"] == run.answer


@pytest.mark.parametrize("first", [True, False])
def test_a_repair_still_belongs_to_the_agent(tmp_path, first):
    mixed = "Les deux rapports sont prêts et le classeur est créé, mais le PDF manque."
    corrected = "Les deux rapports sont prêts et le classeur est créé."
    run, llm = execute(tmp_path, [LYON, BAD, PARIS, mixed, GOOD, corrected], first)
    assert len(llm.prompts) == 6 and run.answer == corrected
    assert len(run.files) == 3 and word_cities(tmp_path, run) == [["Lyon"], ["Paris"]]
    assert openpyxl.load_workbook(tmp_path / run.files[-1]).active["B3"].value == 700


@pytest.mark.parametrize("partial", [True, False])
@pytest.mark.parametrize("answer,kept", [
    ("Le calcul donne 19,75 € et le classeur est prêt.", "Le calcul donne 19,75 €."),
    ("The cost is €19.75 and the spreadsheet is ready.", "The cost is €19.75."),
    ("La note dit « Le classeur est prêt mais le PDF manque » et le classeur est prêt.",
     "La note dit « Le classeur est prêt mais le PDF manque »."),
    ("The spreadsheet is attached, but here is the text to paste: “Lyon, €135; Paris, €700”.",
     "Here is the text to paste: “Lyon, €135; Paris, €700”."),
    ("La somme atteint 150 € et le classeur est prêt.", "La somme atteint 150 €."),
    ("Le classeur est prêt, mais copiez les montants : 150 €, 175 €.", "Copiez les montants : 150 €, 175 €."),
    ("Le classeur est prêt, mais le rapport dit « Le fichier manque. ».", "Le rapport dit « Le fichier manque. »."),
    ("The workbook is ready but I couldn’t generate the PDF.", "I couldn’t generate the PDF."),
    ("Je n’ai pas pu produire le PDF, mais le classeur est prêt.", "Je n’ai pas pu produire le PDF."),
    ("The workbook is ready, but the PDF was not generated.", "The PDF was not generated."),
    ("The note reads “It worked.” but the workbook is ready.", "The note reads “It worked.”"),
])
def test_keep_quotes_and_data_byte_for_byte(partial, answer, kept):
    steps = [Step(0, "make_document", {})] if partial else []
    batch = Batch([*steps, Step(1, "make_sheet", {}, error="private")])
    files = ["report.docx"] if partial else []
    assert batch.settle(answer, files, "en").split("\n\n")[1] == kept


@pytest.mark.parametrize("text", [
    "Le classeur n’a pas pu être créé, mais le document Word est prêt.",
    "The workbook is missing but the Word file is ready.",
    "Tout est prêt, mais pas le classeur.", "Everything is ready except the spreadsheet.",
    "The Word report is ready and the spreadsheet isn't.",
    "Si la note est complète et le classeur est prêt, préviens-moi.",
    "Could you check whether the report is ready and the workbook is attached?",
    "Voici un exemple : le classeur est prêt mais le PDF manque.",
    'The note reads “the workbook is ready but the PDF is missing”.',
    'Voici la ligne à copier : "Lyon, 135", le classeur est prêt.',
    "The workbook is not ready and the Word files are attached.",
    "Le classeur reste à créer et le rapport est prêt.",
    "Le rapport Word est prêt, le classeur ne l’est pas.",
    "Le rapport est prêt et le classeur suivra demain.",
    "Le document Word est prêt et le tableur en attente.",
    "The Word file is ready, the workbook pending.",
    "Le document Word est prêt et le fichier Excel, lui, reste en attente.",
    "Le rapport est prêt, je peux ensuite créer le classeur.",
    "The report is ready, I can create the workbook next.",
    "All files are ready, but not the workbook.",
    "All the reports are ready, but the spreadsheet is missing.",
    "The report is ready and the spreadsheet from 2022 contains the old forecast.",
    "Tout est prêt, à l’exception du classeur Excel.",
    "Voici un fichier Word et une trame à recopier dans le classeur Excel.",
    "Voici le classeur « La somme est de 75 €. »",
    "Here is the spreadsheet “The amount is €75.” while the Word file is ready.",
])
def test_honest_limits_and_user_content_are_preserved(text):
    batch = Batch([Step(0, "make_document", {}), Step(1, "make_sheet", {}, error="private")])
    assert not batch.conflicts(text, ["report.docx"])
    assert batch.settle(text, ["report.docx"], "en") == text


@pytest.mark.parametrize("text", [
    "Le rapport Word et le classeur Excel sont prêts.",
    "The Word report and the Excel workbook are attached.",
    "J’ai créé le rapport Word et le classeur Excel.",
    "All three files are ready.",
])
def test_a_shared_predicate_still_covers_both_files(text):
    batch = Batch([Step(0, "make_document", {}), Step(1, "make_sheet", {}, error="private")])
    assert batch.conflicts(text, ["report.docx"]) == [text]


def test_a_true_failure_does_not_hide_inflated_counts():
    batch = Batch([Step(0, "make_document", {}), Step(1, "make_sheet", {}, error="private")])
    text = "Le classeur n’a pas pu être créé, mais les deux documents Word sont prêts."
    assert batch.conflicts(text, ["report.docx"]) == [text]
    assert not batch.conflicts(text, ["lyon.docx", "paris.docx"])


@pytest.mark.parametrize("writer,failed,file,answer,remaining", [
    ("make_document", "make_sheet", "notes.docx",
     "Tous les fichiers Word sont prêts, mais le classeur est prêt aussi.", "Tous les fichiers Word sont prêts."),
    ("make_sheet", "make_document", "budget.xlsx",
     "The workbook is ready and the Word file is attached.", "The workbook is ready."),
    ("make_sheet", "make_document", "budget.xlsx",
     "Le document Word est prêt, mais voici un exemple : Paris, 700 €.", "Voici un exemple : Paris, 700 €."),
])
def test_correct_only_the_false_receipt_even_when_the_same_sentence_is_quoted(writer, failed, file, answer, remaining):
    batch = Batch([Step(0, writer, {}), Step(1, failed, {}, error="private")])
    text = f"{answer}\n\n> {answer}\n\n```\n{answer}\n```"
    note, corrected = batch.settle(text, [file], "fr").split("\n\n", 1)
    assert "private" not in note
    assert corrected == text.replace(answer, remaining, 1)
