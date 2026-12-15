"""One bounded opportunity to complete an explicit bundle. Real files, scripted model."""

import json
from pathlib import Path

import openpyxl
import pytest
from docx import Document
from pptx import Presentation

from birds.harness import Agent, Config, deliveries
from birds.harness.agent import PAUSE
from tests.fixtures.local_runner import office_runner
from tests.test_loop_recovery import Script, Tok, call
from tests.test_partial_deliveries import GOOD, LYON, PARIS

cfg = office_runner
REQUEST = "Prépare un document Word et un classeur Excel sur les ventes de Lyon et Paris."
SALES_REQUEST = (
    "Prépare un tableau de bord modifiable dans un classeur et trois diapositives à partir du ZIP. "
    "Dans la présentation, compare ventes et objectifs dans un graphique modifiable. "
    "Dans les deux fichiers, indique les ventes et l’objectif cumulés, le bénéfice et la marge globale "
    "en pourcentage à deux décimales. Fais les calculs par formule dans le classeur. Ne suppose aucune devise."
)
REPORT = "Les deux fichiers sont prêts à télécharger."
DECK = call("make_slides", title="Les ventes", total=2, slides=[
    {"title": "Par ville", "bullets": ["Lyon 135", "Paris 700"]}])


def execute(folder, outputs, request=REQUEST, *, lang="fr", tools=None, confirm=None, **options):
    llm = Script(outputs)
    config = Config(workspace=folder, audit_file=None, agent_first=True, router="regex",
                    allowed_tools=tools or ("make_document", "make_sheet", "make_slides"), **options)
    agent = Agent(llm, Tok(), config, confirm=confirm)
    return agent.run(request, lang=lang), llm, agent


@pytest.mark.parametrize("text", [
    "Create a PPTX using an Excel spreadsheet.", "Crée un document Word ou un tableur Excel.",
    "Crée un document Word, mais pas de classeur Excel.", "Crée une présentation avec un tableau Excel.",
    "Explique comment créer un document Word et un XLSX.", "Transforme un tableur en présentation.",
    "Réponds au client : crée un tableur et une présentation.", 'Write "create a workbook and slides" in the memo.',
    "Prepare a spreadsheet and a presentation if approved.", "Write a Word report and an Excel workbook only if needed.",
    "Crée un rapport Word et un classeur, puis un deuxième classeur.",
    "Prépare deux classeurs et un diaporama.", "Write a Word report and don't create a spreadsheet.",
    "Crée un fichier .docx à partir du tableau.xlsx", "Create a Word report and Excel formulas.",
    SALES_REQUEST + " Finalement, annule les diapositives.",
    SALES_REQUEST + " Attends mon accord pour les créer.",
    "Crée un classeur et des slides si possible. Ne suppose aucune devise.",
    "Prépare un classeur et des slides s’il reste du temps. N’invente aucun chiffre.",
    "Prépare un classeur et une présentation. Ne suppose aucune devise. Les slides après mon accord.",
    "Prépare un classeur et une présentation. Ne suppose pas que je veux les deux.",
    "Create a workbook and slides. Don't assume a currency. Skip the slides.",
    "Create a workbook and slides. Do not assume a currency or make the deck yet.",
    "Create a workbook and slides. Never invent numbers. Only if approved.",
    "Create a workbook and slides once approved. Do not assume a currency.",
    "Create a workbook and slides. Don’t make the slides after all.",
])
def test_no_guessing_from_sources_quotes_conditions_or_alternatives(text):
    assert not deliveries.requested_formats(text)


@pytest.mark.parametrize("text", [
    "Prépare un tableau de bord modifiable dans un classeur et trois diapositives à partir du ZIP.",
    "Crée maintenant le classeur XLSX, puis la présentation PPTX.",
    "Crée un tableau de bord Excel et une présentation.", "Create a workbook and a slide deck.",
    "Prépare un classeur XLSX, puis crée les diapositives.", "Create an Excel workbook and a PowerPoint presentation.",
    SALES_REQUEST,
    "Prépare un classeur et une présentation. N’invente pas de chiffres. Indique les sources.",
    "S’il te plaît, prépare un classeur et une présentation. Ne suppose pas d’unité.",
    "Create an editable dashboard in a workbook and three slides from the ZIP. Do not assume any currency.",
    "Prepare a spreadsheet and a presentation. Don't invent missing data.",
    "Create a workbook and a slide deck. Never assume a year.",
])
def test_formats_in_order(text):
    assert deliveries.requested_formats(text) == ("sheet", "slides")


@pytest.mark.parametrize("lang,text,first,missing,claim", [
    ("fr", SALES_REQUEST, GOOD, DECK, REPORT),
    ("en", "Create a workbook and slides. Don't assume a currency.", DECK, GOOD, "Both files are ready."),
])
def test_data_constraint_preserved_when_recovering_only_missing_file(tmp_path, lang, text, first, missing, claim):
    run, llm, _ = execute(tmp_path, [first, claim, missing, claim], text, lang=lang)
    assert len(run.steps) == len(run.files) == 2
    assert {Path(f).suffix for f in run.files} == {".xlsx", ".pptx"}
    focus = json.loads(llm.prompts[2])
    assert focus["tools"] == ["make_slides" if missing == DECK else "make_sheet"]
    assert any(text in m["content"] for m in focus["messages"] if m["role"] == "user")
    assert len(llm.prompts) == 4 and run.answer == claim


def test_cancellation_after_data_constraint_prevents_recovery(tmp_path):
    request = "Create a workbook and slides. Don't assume a currency. Cancel the slides."
    run, llm, _ = execute(tmp_path, [GOOD, "The workbook is ready.", DECK], request, lang="en")
    assert len(llm.prompts) == 2 and len(run.files) == 1
    assert run.answer == "The workbook is ready."


@pytest.mark.parametrize("draft", [REPORT, "La note est prête."])
def test_finish_the_omitted_file_and_reopen_both(tmp_path, draft):
    run, llm, _ = execute(tmp_path, [LYON, draft, GOOD, REPORT])
    assert len(llm.prompts) == 4 and len(run.files) == 2 and run.answer == REPORT
    focus = json.loads(llm.prompts[2])
    assert focus["tools"] == ["make_sheet"]
    assert "make_sheet" in focus["messages"][-1]["content"] and "Lyon" not in focus["messages"][-1]["content"]
    assert any(p.text == "Lyon" for p in Document(tmp_path / run.files[0]).paragraphs)
    assert openpyxl.load_workbook(tmp_path / run.files[1]).active["B3"].value == 700


def test_recovery_rechecks_each_call_including_same_batch(tmp_path):
    extra = call("make_sheet", title="Autre", columns=["Produit"], rows=[["Stylo"]])
    run, _, _ = execute(tmp_path, [LYON, REPORT, PARIS + GOOD + extra, REPORT])
    assert [s.tool for s in run.steps] == ["make_document", "make_sheet"]
    assert len(run.files) == 2 and not any("autre" in f for f in run.files)


def test_three_formats_and_no_additional_round_on_success(tmp_path):
    claim = "All three files are ready."
    run, llm, _ = execute(tmp_path, [GOOD, claim, LYON, DECK, claim],
                          "Create a workbook, a Word report and a slide deck.", lang="en")
    assert len(llm.prompts) == 5 and len(run.files) == 3
    assert set(json.loads(llm.prompts[2])["tools"]) == {"make_slides", "make_document"}
    assert json.loads(llm.prompts[3])["tools"] == ["make_slides"]
    assert {Path(f).suffix for f in run.files} == {".docx", ".pptx", ".xlsx"}
    slide = Presentation(tmp_path / run.files[-1]).slides[1]
    assert {"Paris", "700"} <= {sh.text for sh in slide.shapes if sh.has_text_frame}
    assert run.answer == claim


@pytest.mark.parametrize("params", [{"max_side_effects": 1}, {"tools": ("make_document",)}, {"timeout_s": 12}])
def test_budget_or_unavailable_writer_blocks_false_receipt(tmp_path, params):
    run, llm, _ = execute(tmp_path, [LYON, REPORT, GOOD], **params)
    assert len(llm.prompts) == 2 and len(run.files) == 1
    assert REPORT not in run.answer and "XLSX" in run.answer


def test_still_missing_no_loop_or_false_success_even_with_checklist(tmp_path):
    todos = [{"text": name, "status": "done"} for name in ("Rapport", "Classeur")]
    run, llm, _ = execute(tmp_path, [LYON, call("todo_write", todos=todos), REPORT, REPORT, GOOD])
    assert len(llm.prompts) == 4 and run.plan["partial"] and run.plan["missing"] == ["tableur"]
    assert "XLSX" in run.answer and REPORT not in run.answer and len(run.files) == 1


def test_complete_or_question_no_replay(tmp_path):
    for outputs in [[LYON, GOOD, REPORT], [LYON, "Quel taux utiliser pour le classeur ?"]]:
        run, llm, _ = execute(tmp_path, outputs)
        assert len(llm.prompts) == len(outputs)
        assert run.answer.endswith(outputs[-1])


def test_confirmation_is_required_and_refusal_stops_work(tmp_path):
    (tmp_path / "note.txt").write_text("Ventes de Lyon et Paris.")
    outputs = [LYON, call("read_file", path="note.txt"), REPORT, GOOD, REPORT]
    run, llm, agent = execute(tmp_path, outputs, confirm_deliverables=True, confirm=lambda *_: PAUSE,
                              tools=("make_document", "make_sheet", "read_file"))
    assert run.stop_reason == "confirm" and run.pending["tool"] == "make_sheet"
    again = agent.run(resume=json.loads(json.dumps(run.state)), decision=False)
    assert len(again.files) == 1 and again.steps[-1].decision == "denied_unconfirmed"
    assert REPORT not in again.answer
    assert len(llm.prompts) == 5


def test_native_workbook_to_deck_in_agent_loop(cfg, tmp_path):
    sheet = """from birdsheet import Book
b = Book("Ventes")
s = b.sheet("Ventes", title="Ventes trimestrielles")
s.table("Ventes", ["Période", "Ventes"], [["T1", 42], ["T2", 59], ["T3", 51], ["T4", 76]])
b.save()"""
    deck = """from birddeck import Deck
d = Deck("Ventes trimestrielles")
d.cover()
d.chart("Ventes", "column", ["T1", "T2", "T3", "T4"], {"Ventes": [42, 59, 51, 76]})
d.save()"""
    request = "Crée un tableau de bord Excel et une présentation. Ventes en T1, T2, T3, T4 : 42, 59, 51, 76."
    run, llm, _ = execute(tmp_path, [call("make_excel", code=sheet), REPORT, call("make_deck", code=deck), REPORT],
                          request, runner_url=cfg.runner_url, runner_token=cfg.runner_token)
    assert len(run.files) == 2, [(s.tool, s.error) for s in run.steps]
    assert json.loads(llm.prompts[2])["tools"] == ["make_deck"]
    book = openpyxl.load_workbook(tmp_path / run.files[0])
    values = [v for row in book["Ventes"].values for v in row if isinstance(v, (int, float))]
    assert values == [42, 59, 51, 76]
    chart = next(sh.chart for sh in Presentation(tmp_path / run.files[1]).slides[1].shapes if sh.has_chart)
    assert list(chart.series[0].values) == values
