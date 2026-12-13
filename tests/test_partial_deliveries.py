"""Partial Office deliveries. A scripted model, real tools and files, no provider."""

import json

import openpyxl
import pytest
from docx import Document

from birds.harness import Agent, Config, agentfirst, deliveries, plan
from birds.harness.agent import PAUSE, Step
from tests.test_loop_recovery import Script, Tok, call


def note(city):
    return call("make_document", title="Note", sections=[{"heading": city, "content": f"Activité à {city}."}])


REQUEST = "Crée deux documents Word de même titre Note, sur Lyon et Paris, et un classeur Excel Budget."
EN_REQUEST = "Create two Word documents named Note, for Lyon and Paris, and an Excel workbook called Budget."
LYON, PARIS = note("Lyon"), note("Paris")
BAD = call("make_sheet", title="BUDGET  ", columns=["Ville", "CA"], rows=[])
GOOD = call("make_sheet", title="Budget", columns=["Ville", "CA"], rows=[["Lyon", 135], ["Paris", 700]])
CLAIM = "Les deux fichiers Word et le classeur Excel ont bien été créés. Les trois fichiers sont prêts à télécharger."
EN_CLAIM = "All three files are ready to download."


def execute(tmp_path, outputs, first, *, lang="fr", **cfg):
    llm = Script(outputs)
    agent = Agent(llm, Tok(), Config(workspace=tmp_path, audit_file=None, allowed_tools=("make_document", "make_sheet"),
                                     agent_first=first, router="regex", **cfg))
    run = agent.run(REQUEST if lang == "fr" else EN_REQUEST, lang=lang)
    return run, llm


def word_cities(tmp_path, run):
    return [[p.text for p in Document(tmp_path / f).paragraphs if p.text in ("Lyon", "Paris")]
            for f in run.files if f.endswith(".docx")]


@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("lang,claim", [("fr", CLAIM), ("en", EN_CLAIM)])
def test_wrong_batch_claim_gives_the_model_one_correction_and_keeps_good_files(tmp_path, first, lang, claim):
    run, llm = execute(tmp_path, [LYON, BAD, PARIS, claim, claim, GOOD], first, lang=lang)
    assert len(llm.prompts) == 5 and run.stop_reason == "answer"
    assert len(run.steps) == 3 and run.steps[1].error
    assert word_cities(tmp_path, run) == [["Lyon"], ["Paris"]]
    assert len(set(run.files)) == 2 and "Excel" in run.answer
    assert "trois fichiers" not in run.answer and "ont bien été créés" not in run.answer and "are ready" not in run.answer
    assert run.messages[-1]["content"] == run.answer
    hint = json.loads(llm.prompts[-1])["messages"][-1]
    assert hint["role"] == "tool" and "make_sheet" in hint["content"] and "BUDGET" not in hint["content"]


@pytest.mark.parametrize("first", [True, False])
def test_model_can_repair_only_the_failed_output(tmp_path, first):
    run, llm = execute(tmp_path, [LYON, BAD, PARIS, CLAIM, GOOD, CLAIM], first)
    assert run.answer == CLAIM and len(llm.prompts) == 6 and len(run.steps) == 4
    assert word_cities(tmp_path, run) == [["Lyon"], ["Paris"]]
    assert len(run.files) == 3
    assert openpyxl.load_workbook(tmp_path / run.files[-1]).active["B3"].value == 700
    assert not (run.plan or {}).get("partial")


@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("honest", ["Les deux documents Word sont prêts. Le classeur Excel n’a pas pu être créé.",
                                    "Le budget manque encore. Voulez-vous que je complète le classeur ?"])
def test_honest_report_is_left_alone(tmp_path, first, honest):
    run, llm = execute(tmp_path, [LYON, BAD, PARIS, honest, GOOD], first)
    assert run.answer == honest and len(llm.prompts) == 4 and len(run.files) == 2


@pytest.mark.parametrize("first", [True, False])
def test_cap_is_final_and_a_success_of_the_same_type_cannot_cover_a_refusal(tmp_path, first):
    run, llm = execute(tmp_path, [LYON, GOOD, PARIS, CLAIM, PARIS], first, max_side_effects=2)
    assert len(llm.prompts) == 4 and run.steps[-1].decision == "denied_cap"
    assert len(run.files) == 2 and "trois fichiers" not in run.answer
    if not first:
        assert run.plan["partial"]
        assert {it["kind"]: it["status"] for it in run.plan["items"]} == {"document": "failed", "sheet": "done"}


@pytest.mark.parametrize("first", [True, False])
def test_rejection_in_the_middle_does_not_repeat_the_first_writer(tmp_path, first):
    invalid = call("make_document", title="DO_NOT_EXPOSE")
    run, llm = execute(tmp_path, [LYON, invalid, GOOD, CLAIM, CLAIM], first)
    assert len(llm.prompts) == 5 and len(run.files) == 2 and "trois fichiers" not in run.answer
    assert "DO_NOT_EXPOSE" not in run.answer and "DO_NOT_EXPOSE" not in json.loads(llm.prompts[-1])["messages"][-1]["content"]
    if not first:
        assert run.plan["partial"] and run.plan["items"][0]["status"] == "failed"


def test_denial_after_confirmation_keeps_the_first_file_and_never_asks_again(tmp_path):
    (tmp_path / "note.txt").write_text("Notes de visite.", encoding="utf-8")
    outputs = [LYON, call("read_file", path="note.txt"), GOOD, "Les deux fichiers sont prêts.", GOOD]
    llm = Script(outputs)
    cfg = Config(workspace=tmp_path, audit_file=None, confirm_deliverables=True,
                 allowed_tools=("read_file", "make_document", "make_sheet"))
    agent = Agent(llm, Tok(), cfg, confirm=lambda *_: PAUSE)
    run = agent.run("Prépare un document Word sur Lyon puis lis note.txt et crée un classeur Excel.")
    assert run.stop_reason == "confirm" and run.pending["tool"] == "make_sheet"
    resumed = agent.run(resume=json.loads(json.dumps(run.state)), decision=False)
    assert resumed.steps[-1].decision == "denied_unconfirmed"
    assert len(llm.prompts) == 4 and len(resumed.files) == 1
    assert "deux fichiers" not in resumed.answer and "Excel" in resumed.answer


def test_a_success_with_a_different_title_neither_proves_a_correction_nor_forces_a_retry(tmp_path):
    other = call("make_sheet", title="Calendrier", columns=["Mois"], rows=[["Mai"]])
    honest = "Les fichiers Word et le calendrier sont prêts."
    run, llm = execute(tmp_path, [LYON, BAD, other, honest, GOOD], False)
    assert len(llm.prompts) == 4 and run.answer == honest
    assert run.plan["partial"] and run.plan["items"][1]["status"] == "failed"


@pytest.mark.parametrize("old,new,kind", [("make_sheet", "make_excel", "sheet"),
                                           ("make_document", "make_word", "document"),
                                           ("make_slides", "make_deck", "slides")])
def test_native_alternative_has_no_title_and_no_retry(old, new, kind):
    steps = [Step(0, old, {"title": "B"}, error="incorrect"), Step(1, new, {"code": "private"})]
    assert not deliveries.Batch(steps).failed
    assert plan.status([plan.Item(kind, kind, 0)], steps, "", {old, new})[0]["status"] == "done"


def test_same_body_does_not_establish_that_two_titles_are_the_same_target():
    body = [{"heading": "Chiffres", "content": "Ventes trimestrielles."}]
    steps = [Step(0, "make_document", {"title": "A", "sections": body}, error="invalid"),
             Step(1, "make_document", {"title": "B", "sections": body})]
    batch = deliveries.Batch(steps)
    assert batch.unmatched == {"document"} and not batch.failed
    assert batch.settle("Les deux fichiers sont prêts.", ["b.docx"], "fr") == "Un fichier est joint à ce message."
    assert batch.settle(CLAIM, ["b.docx", "budget.xlsx"], "fr") == "2 fichiers sont joints à ce message."
    assert batch.settle("Le fichier B est prêt.", ["b.docx"], "fr") == "Le fichier B est prêt."


def test_preserve_markdown_and_unrelated_accurate_statements():
    batch = deliveries.Batch([Step(0, "make_document", {"title": "A"}),
                              Step(1, "make_sheet", {"title": "B"}, error="private")])
    body = "Tous les documents Word sont prêts.\n\n- ligne 1\n- ligne 2"
    assert batch.settle(body, ["a.docx"], "fr") == body
    answer = batch.settle("Le classeur Excel est prêt.\n" + body, ["a.docx"], "fr")
    assert answer.endswith(body) and "est prêt" not in answer and "private" not in answer
    assert batch.settle(CLAIM, ["a.docx", "alternate.xlsx"], "fr") == CLAIM


@pytest.mark.parametrize("sample", [
    "\n```text\nLe classeur est prêt.\n```",
    "\n~~~\nLe classeur est prêt.\n~~~",
    "\n> Le classeur est prêt.",
    "\n| Message |\n| --- |\n| Le classeur est prêt. |",
    "\n    Le classeur est prêt.",
])
def test_user_samples_are_not_delivery_claims(sample):
    batch = deliveries.Batch([Step(0, "make_document", {"title": "A"}),
                              Step(1, "make_sheet", {"title": "B"}, error="private")])
    example = "Texte proposé" + sample
    assert batch.settle(example, ["a.docx"], "fr") == example
    result = batch.settle("Le classeur est prêt.\n" + example, ["a.docx"], "fr")
    assert result.endswith(example) and result.count("Le classeur est prêt.") == 1


@pytest.mark.parametrize("first", [True, False])
def test_insufficient_generation_budget_never_starts_an_extra_attempt(tmp_path, monkeypatch, first):
    monkeypatch.setattr(agentfirst, "AGENT_STEPS", 4)  # agent-first normally raises the minimum above four
    run, llm = execute(tmp_path, [LYON, BAD, PARIS, CLAIM, GOOD], first, max_steps=4)
    assert len(llm.prompts) == 4 and len(run.files) == 2 and "trois fichiers" not in run.answer


def test_model_keeps_its_own_tasks_but_a_failed_delivery_is_visible(tmp_path):
    todos = [{"text": "Préparer les notes", "status": "done"}, {"text": "Faire le budget", "status": "done"}]
    report = "Les notes sont prêtes. Le budget n’a pas pu être créé."
    run, llm = execute(tmp_path, [LYON, BAD, PARIS, call("todo_write", todos=todos), report], True)
    assert len(llm.prompts) == 5 and run.answer == report
    assert run.plan["source"] == "model" and run.plan["partial"] and run.plan["missing"] == ["tableur"]
    assert [it["label"] for it in run.plan["items"]] == [item["text"] for item in todos]
