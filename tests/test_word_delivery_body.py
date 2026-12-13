"""A Word report, a blank form and a cover are different requests. Real writers, scripted model."""

import pytest
from docx import Document

from birds.harness import Agent, Config, Context, docrender, guard, office_doc, office_media
from birds.harness.agent import Step
from birds.harness.deliveries import Batch
from birds.harness.tools.files import make_document
from birds.web.backends import HarnessBackend
from tests.test_loop_recovery import Script, Tok, call
from tests.test_word_chat_images import earlier, picture

REPORT = "Rédige un rapport Word complet sur les ventes."
EN = "Create a detailed Word report on sales."
FR_CLAIM = "Le rapport Word est prêt."
EN_CLAIM = "The Word report is ready."


def context(tmp_path, request=REPORT):
    return Context(config=Config(workspace=tmp_path, audit_file=None), http=None, request=request)


def body(text):
    return {"title": "Suivi", "sections": [] if text is None else [{"heading": "Ventes", "content": text}]}


@pytest.mark.parametrize("text", [None, "", " \t", "\u200b\ufeff", "---", "### Ventes", "![Jardin](plan.png)"])
def test_empty_document_is_returned_to_author_before_saving(tmp_path, text):
    ctx = context(tmp_path)
    ctx.sources = ["https://example.invalid/source"]
    with pytest.raises(guard.ToolError, match="content"):
        make_document(body(text), ctx)
    assert not ctx.files and not list(tmp_path.rglob("*.docx"))


@pytest.mark.parametrize("request_text,text", [
    ("Crée un modèle Word vierge.", None), ("Create a blank Word form.", None),
    ("Un titre seul pour ma page de garde", None), ("Just a title page, please", None),
    ("Pour ce rapport, fais uniquement la page de garde.", None),
    ("For that report, create just a cover page.", None),
    ("Un plan avec les titres des sections", ""), ("A document outline with headings", "### Revenue"),
    ("", None), (REPORT, "OK"), (EN, "| A | B |\n| --- | --- |\n| 2 | 3 |"),
])
def test_no_minimum_word_count_or_unsolicited_restriction(tmp_path, request_text, text):
    ctx = context(tmp_path, request_text)
    make_document(body(text), ctx)
    doc = Document(tmp_path / ctx.files[0])
    assert doc.paragraphs[0].text == "Suivi"
    if text == "OK":
        assert doc.paragraphs[-1].text == "OK"
    if text and text.startswith("|"):
        assert doc.tables[0].cell(1, 1).text == "3"


def test_a_real_figure_alone_is_enough_and_auto_sources_do_not_count_as_slides(tmp_path):
    earlier(tmp_path)
    ctx = context(tmp_path, "Mets le plan de jardin fourni dans un document Word.")
    ctx.sources = ["https://example.invalid/source"]
    result = make_document(body("![Jardin](plan.png)"), ctx)
    assert "slide" not in result and "source" in result
    assert len(Document(tmp_path / ctx.files[0]).inline_shapes) == 1


def test_illustrated_cover_is_not_a_report(tmp_path):
    path = tmp_path / "Orion.docx"
    cover = office_media.prepare(picture(), "f1", "user")
    kwargs = dict(media=[cover], options={"cover":"f1"}, review_body=True)
    with pytest.raises(guard.ToolError, match="content"):
        office_doc.build(path, "Orion", [], request="Un rapport avec une page de garde.", **kwargs)
    assert not path.exists()
    office_doc.build(path, "Orion", [], request="Une page de garde.", **kwargs)
    doc = Document(path)
    assert len(doc.inline_shapes) == 1
    assert not doc.element.xpath('.//w:br[@w:type="page"]')


def run_word(tmp_path, first, lang, outputs):
    llm = Script(outputs)
    cfg = Config(workspace=tmp_path, audit_file=None, allowed_tools=("make_document",),
                 agent_first=first, router="regex")
    run = Agent(llm, Tok(), cfg).run(REPORT if lang == "fr" else EN, lang=lang)
    return run, len(llm.prompts)


@pytest.mark.parametrize("first", [False, True])
@pytest.mark.parametrize("lang,claim", [("fr", FR_CLAIM), ("en", EN_CLAIM)])
def test_correction_delivers_one_real_document_and_no_empty_retry(tmp_path, first, lang, claim):
    run, prompts = run_word(tmp_path, first, lang, [
        call("make_document", **body(None)), call("make_document", **body("Progression.")), claim])
    assert prompts == 3 and len(run.files) == 1 and run.answer == claim
    assert len(list(tmp_path.rglob("*.docx"))) == 1
    assert Document(tmp_path / run.files[0]).paragraphs[-1].text == "Progression."
    event = HarnessBackend._step_event(0, run.steps[0], lang)
    assert event["status"] == "empty" and "sections[]" not in event["summary"]
    assert "Word" in event["summary"] and event["summary"] != HarnessBackend._step_event(
        0, run.steps[0], "fr" if lang == "en" else "en")["summary"]


@pytest.mark.parametrize("first", [False, True])
@pytest.mark.parametrize("lang,claim", [("fr", FR_CLAIM), ("en", EN_CLAIM)])
@pytest.mark.parametrize("bad", [{"title": "Bilan"}, body(None)])
def test_no_delivery_never_announced_as_ready(tmp_path, first, lang, claim, bad):
    run, prompts = run_word(tmp_path, first, lang, [call("make_document", **bad)] + [claim] * 5)
    assert not run.files and claim not in run.answer and prompts <= 3
    assert ("Aucun fichier" if lang == "fr" else "No file") in run.answer
    assert run.messages[-1]["content"] == run.answer


def test_no_attachment_claim_is_distinct_from_discussion_or_inline_text():
    batch = Batch([Step(0, "make_document", {}, error="private")])
    for example in ("Voici le contenu à copier dans Word.", "Le contenu de votre rapport est prêt à copier.",
                    "Here is an outline for your Word report.", "Could you check that the Word report is ready?",
                    "Le document n’est pas prêt.", "Je n’ai pas créé le fichier.", "Word is available on your PC.",
                    "Voici un exemple de document.", "Le texte est prêt.", "> " + FR_CLAIM,
                    "Le fichier joint contient trois phrases.", "Le rapport créé en 2008 décrit la réforme.",
                    "The report created by the board notes a decrease.", "Voici le document à traduire.",
                    "Le document généré par votre équipe présente un risque.", "The attached report is ready to copy.",
                    "Voici le rapport : la marge est de 20 %.", "Here is the report — Revenue reached $1,200.",
                    "Il indique que « le rapport est prêt » depuis mai.", 'He said "the file is ready" in May.'):
        assert batch.settle(example, [], "fr") == example
    assert batch.settle(FR_CLAIM, ["different.docx"], "fr") == FR_CLAIM
    answer = batch.settle("Voici le document rempli avec les conclusions.\n\n- Prévision stable", [], "fr")
    assert answer.startswith("Aucun fichier") and answer.endswith("- Prévision stable")
    assert "private" not in answer


@pytest.mark.parametrize("request_text", [
    "Un rapport de dix pages incluant une page de garde.", "I want a report including a cover page.",
    "Un rapport complet, page de garde, sommaire et synthèse.", "A title page followed by a full report.",
    "Ne crée pas de document vierge, rédige un rapport de 10 pages.",
    "Write a full report, not a blank Word document.",
])
def test_cover_as_part_of_a_report_does_not_replace_it(tmp_path, request_text):
    with pytest.raises(guard.ToolError, match="content"):
        make_document(body(None), context(tmp_path, request_text))
    assert docrender.word_problems(request_text, {"blocks": [{"kind": "cover"}]}, None)


@pytest.mark.parametrize("tool,claim", [
    ("make_word", "Le document Word est prêt."), ("make_sheet", "Le classeur est prêt."),
    ("make_slides", "Your presentation is ready."), ("make_excel", "I have created your spreadsheet."),
    ("make_deck", "Voici votre présentation."), ("make_document", "Le fichier a été créé."),
])
def test_file_claim_after_total_failure(tool, claim):
    batch = Batch([Step(0, tool, {}, error="private")])
    assert batch.settle(claim, [], "en") == "No file was created."
    assert batch.settle("I could not do that.", [], "en") == "I could not do that."


def test_native_invisible_paragraph_is_not_a_body():
    assert docrender.word_problems(REPORT, {"blocks": [{"kind": "para", "text": "\u200b\ufeff"}]}, None)
    assert not docrender.word_problems(REPORT, {"blocks": [{"kind": "para", "text": "0"}]}, None)
    assert not docrender.word_problems("Just a cover page.", {"blocks": [{"kind": "cover"}]}, None)
    assert docrender.word_problems(REPORT, {"blocks": [{"kind": "cover"}]}, None)


@pytest.mark.parametrize("instruction", [
    "Modifie uniquement la page de garde.", "Update the cover page and keep the rest.",
    "Ajoute une page de garde.", "Please change the title page.",
])
def test_editing_the_cover_is_not_an_extraction(instruction):
    cover = {"blocks": [{"kind": "cover"}]}
    full = {"blocks": [*cover["blocks"], {"kind": "para", "text": "Résumé"}]}
    assert docrender.word_problems(instruction, cover, full)
    assert not docrender.word_problems(instruction, cover, cover)
    assert not docrender.word_problems("Keep only the cover page.", cover, full)
    assert not docrender.word_problems("Exporte en PDF.", cover, cover)
    assert docrender.word_problems("Ajoute un chapitre sur la France.", cover, cover)
