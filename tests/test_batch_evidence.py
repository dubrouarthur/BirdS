"""What reaches the chat is checked per format, even after a cut stream or an alternative writer."""

import json

import pytest
from docx import Document

from birds.harness import Agent, Config, plan
from birds.harness.agent import Hooks, Step
from birds.harness.deliveries import Batch
from birds.harness.llm import EndpointError
from tests.test_loop_recovery import Script, Tok
from tests.test_partial_deliveries import BAD, GOOD, LYON
from tests.test_table_continuity import call


@pytest.mark.parametrize("lang,receipt,kept", [
    ("fr", "Le classeur Excel est prêt.", "Les ventes de Lyon sont de 135 €."),
    ("en", "The spreadsheet is ready.", "Sales in Lyon are €135."),
])
@pytest.mark.parametrize("reason", ["timeout", "repetition"])
def test_cut_response_keeps_the_work_and_status_without_a_false_receipt(tmp_path, lang, receipt, kept, reason):
    content = receipt + " " + kept

    class Cut(Script):
        def generate(self, prompt, *args, **kwargs):
            if reason == "timeout" and not self.outputs:
                self.prompts.append(prompt)
                kwargs["on_token"](content + " ... continued")  # the stream holds back the last few characters
                raise EndpointError("timeout", "simulated interruption")
            return super().generate(prompt, *args, **kwargs)

    llm = Cut([LYON, BAD] + ([(content, reason)] if reason != "timeout" else []))
    client = Agent(llm, Tok(), Config(workspace=tmp_path, audit_file=None, agent_first=True, search_default="none",
                                    allowed_tools=("make_document", "make_sheet")), hooks=Hooks(on_token=lambda _: None))
    ask = "Create a Word report and an Excel workbook." if lang == "en" else "Crée un rapport Word et un classeur Excel."
    run = client.run(ask, lang=lang)
    assert len(llm.prompts) == 3 and run.stop_reason == reason
    assert bool(run.partial) == (reason == "timeout")
    assert len(run.files) == 1 and any(p.text == "Lyon" for p in Document(tmp_path / run.files[0]).paragraphs)
    assert receipt not in run.answer and kept in run.answer and "Excel" in run.answer


@pytest.mark.parametrize("lang,claim", [
    ("fr", "Le classeur Excel est prêt."), ("en", "The workbook is ready."),
])
def test_csv_is_useful_but_not_an_excel_delivery(tmp_path, lang, claim):
    data = "City,Sales\nLyon,135\nParis,700"
    csv = call("write_file", name="sales.csv", content=data)
    todos = call("todo_write", todos=[{"text": "CSV", "status": "done"}, {"text": "Excel", "status": "done"}])
    llm = Script([csv, BAD, todos, claim, claim, GOOD])
    client = Agent(llm, Tok(), Config(workspace=tmp_path, audit_file=None, agent_first=True, search_default="none",
                                    allowed_tools=("make_sheet",)))
    ask = "Create a CSV and an Excel workbook." if lang == "en" else "Crée un CSV et un classeur Excel."
    run = client.run(ask, lang=lang)
    assert len(run.files) == 1 and (tmp_path / run.files[0]).read_text() == data
    assert len(run.steps) == 3 and run.steps[1].error
    assert claim not in run.answer and "Excel" in run.answer and run.answer == run.messages[-1]["content"]
    assert run.plan["partial"] and len(run.plan["missing"]) == 1
    assert len(llm.prompts) == 5
    reminder = json.loads(llm.prompts[-1])["messages"][-1]
    assert reminder["role"] == "tool" and "make_sheet" in reminder["content"]


def test_csv_is_kept_when_the_agent_repairs_only_the_xlsx(tmp_path):
    data = "City,Sales\nLyon,135\nParis,700"
    csv = call("write_file", name="sales.csv", content=data)
    claim = "Both files are ready."
    llm = Script([csv, BAD, claim, GOOD, claim])
    client = Agent(llm, Tok(), Config(workspace=tmp_path, audit_file=None, agent_first=True, search_default="none",
                                    allowed_tools=("make_sheet",)))
    run = client.run("Create a CSV and an Excel workbook.", lang="en")
    assert len(llm.prompts) == 5 and run.answer == claim
    assert [s.tool for s in run.steps] == ["write_file", "make_sheet", "make_sheet"]
    assert len(run.files) == 2 and (tmp_path / run.files[0]).read_text() == data
    assert (tmp_path / run.files[1]).suffix == ".xlsx" and (tmp_path / run.files[1]).is_file()


def test_recovery_of_one_format_keeps_other_failures_visible():
    steps = [Step(0, "make_sheet", {}), Step(1, "make_word", {}, error="private"),
             Step(2, "make_deck", {}, error="private"), Step(3, "edit_office_file", {})]
    batch = Batch(steps)
    files = ["sales.xlsx", "report-v2.docx"]
    good = "The Word file and the Excel workbook are ready."
    bad = "The deck is ready."
    text = good + " " + bad
    assert batch.conflicts(text, files) == [bad]
    reminder = batch.evidence(files).reminder()
    assert "make_deck" in reminder and "make_word" not in reminder
    note, safe = batch.settle(text, files, "en").split("\n\n")
    assert "PowerPoint" in note and "Word" not in note and "private" not in note and safe == good
    items = [plan.Item(kind, kind, i) for i, kind in enumerate(("document", "sheet", "slides"))]
    statuses = plan.status(items, steps, "", set(), files=files)
    assert [s["status"] for s in statuses] == ["done", "done", "failed"]
    assert batch.settle(text, [*files, "deck.pptx"], "en") == text


def test_earlier_version_does_not_override_a_refusal_for_another_file():
    steps = [Step(0, "edit_office_file", {}), Step(1, "make_sheet", {"title": "New"}, decision="denied_unconfirmed")]
    files = ["older-v2.xlsx"]
    batch = Batch(steps)
    assert batch.denied and "sheet" in batch.evidence(files).failed
    assert batch.conflicts("All files are ready.", files)
    assert plan.status([plan.Item("sheet", "Excel", 0)], steps, "", set(), files=files)[0]["status"] == "failed"


@pytest.mark.parametrize("editor,writer,ext,kind", [
    ("edit_office_file", "make_sheet", "xlsx", "sheet"),
    ("run_office_script", "make_deck", "pptx", "slides"),
    ("edit_office_file", "make_word", "docx", "document"),
])
def test_only_an_edit_delivered_after_the_failure_can_be_the_repair(editor, writer, ext, kind):
    # One generation can issue several operations. Step order is the source of truth.
    earlier = Step(0, editor, {}, info={"office": {"file": f"Archive-v2.{ext}"}})
    failed = Step(0, writer, {"title": "Budget"}, error="failed")
    repair = Step(0, editor, {}, info={"office": {"file": f"Budget-v2.{ext}"}})
    files = [f"bird_out/Archive-v2.{ext}"]
    items = [plan.Item(kind, "Budget", 0)]
    claim = "All files are ready."
    for steps in ([earlier, failed], [earlier, failed, repair]):
        assert plan.status(items, steps, "", set(), files=files)[0]["status"] == "failed"
        assert Batch(steps).conflicts(claim, files)
    repaired = [earlier, failed, repair]
    files.append(f"bird_out/Budget-v2.{ext}")
    assert plan.status(items, repaired, "", set(), files=files)[0]["status"] == "done"
    assert not Batch(repaired).conflicts(claim, files)
    if writer == "make_sheet":
        # A separate title later retried by its own writer cannot undo the first repair.
        more = [Step(1, writer, {"title": "Forecast"}, error="failed"), Step(1, writer, {"title": "Forecast"})]
        assert not Batch(repaired + more).conflicts(claim, [*files, "bird_out/Forecast.xlsx"])


@pytest.mark.parametrize("files,claim", [
    (["report.docx", "report.docx"], "Both files are ready."),
    (["report.docx", "sales.csv"], "Both Word documents are ready."),
])
def test_duplicate_paths_and_other_formats_cannot_inflate_a_count(files, claim):
    batch = Batch([Step(0, "make_word", {}), Step(1, "make_excel", {}, error="invalid")])
    assert batch.conflicts(claim, files) == [claim]
    assert not batch.conflicts("The Word report is ready.", files)
