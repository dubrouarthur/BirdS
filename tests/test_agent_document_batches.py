"""Exercise the chat loop with a scripted model, real tools and native files."""

import hashlib
import json

import openpyxl
import pptx
import pytest
from docx import Document
from pptx.util import Inches

from birds.harness import Agent, Config
from birds.harness.agent import PAUSE, shrink_messages
from birds.harness.llm import EndpointError
from birds.parse import parse_output
from tests.test_loop_recovery import Script, Tok, call


def doc(name):
    return call("make_document", title=name, sections=[{
        "heading": "Repères", "content": f"Les données pour {name} sont provisoires."
    }])


def make(tmp_path, outputs, *, first=False, **cfg):
    llm = Script(outputs)
    agent = Agent(llm, Tok(), Config(workspace=tmp_path, agent_first=first, audit_file=None,
                                     allowed_tools=("make_document",), **cfg))
    return agent, llm


def delivered(tmp_path, run):
    return [" ".join(p.text for p in Document(tmp_path / f).paragraphs) for f in run.files]


@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("cut", ["Paris", "<function=", "<tool_call>"])
def test_incomplete_second_call_continues_before_any_document_is_written(tmp_path, first, cut):
    second = doc("Paris")
    offset = second.index(cut) + len(cut)
    prefix = doc("Lyon") + "\n" + second[:offset]

    def finish(prompt):
        assert not list(tmp_path.rglob("*.docx"))
        assert prompt.endswith(prefix)
        return second[offset:]

    agent, llm = make(tmp_path, [(prefix, "length"), finish, "Les deux fiches sont prêtes."], first=first)
    run = agent.run("Prépare deux fiches Word séparées, une pour Lyon et une pour Paris.", lang="fr")
    assert len(llm.prompts) == 3 and run.stop_reason == "answer"
    texts = delivered(tmp_path, run)
    assert len(texts) == 2 and "Lyon" in texts[0] and "Paris" in texts[1]
    assert [s.tool for s in run.steps] == ["make_document", "make_document"]


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("style", ["native", "json", "mixed"])
def test_unrecoverable_batch_does_not_run_the_valid_prefix_or_announce_success(tmp_path, lang, style):
    tagged = '<tool_call>{"name":"make_document","arguments":{"title":"Lyon","sections":' \
             '[{"heading":"Repères","content":"Rapport de contrôle."}]}}</tool_call>'
    partial = doc("Paris").split("Paris")[0] if style == "native" else '<tool_call>{"name":"make_doc'
    batch = (tagged if style == "json" else doc("Lyon")) + "\n" + partial
    agent, llm = make(tmp_path, [batch, batch, "All done."] * 3)
    run = agent.run("Prepare two Word files about Lyon and Paris.", lang=lang)
    assert not run.steps and not run.files and not list(tmp_path.rglob("*.docx"))
    assert len(llm.prompts) == 2 and run.stop_reason == "malformed_output"
    assert "All done" not in run.answer and "<tool" not in run.answer
    assert ("incompl" in run.answer.lower())


def test_repair_is_requested_once_and_never_resends_the_broken_arguments(tmp_path):
    batch = doc("Lyon") + "\n" + doc("Paris").split("Paris")[0] + "BROKEN_PRIVATE_ARGUMENT"

    def fix(prompt):
        assert not list(tmp_path.rglob("*.docx"))
        assert "BROKEN_PRIVATE_ARGUMENT" not in prompt
        assert "not executed" in prompt
        return doc("Lyon") + "\n" + doc("Paris")

    agent, llm = make(tmp_path, [batch, fix, "Les deux documents sont prêts."], first=True)
    run = agent.run("Prépare deux documents indépendants sur Lyon et Paris.")
    assert len(llm.prompts) == 3 and len(delivered(tmp_path, run)) == 2


def test_no_mixed_batch_when_an_earlier_argument_was_cut_and_the_last_call_is_valid():
    batch = doc("Lyon").split("Lyon")[0] + "\n" + doc("Paris")
    assert not parse_output(batch)["tool_calls"]
    example = "Example: " + chr(96) + "<tool_call><function=read_file>" + chr(96)
    assert len(parse_output(doc("Lyon") + "\n" + example)["tool_calls"]) == 1


@pytest.mark.parametrize("first", [False, True])
def test_third_independent_file_remains_offered_and_opens(tmp_path, first):
    def third(prompt):
        assert "make_document" in json.loads(prompt)["tools"]
        return doc("Lille")

    agent, _ = make(tmp_path, [doc("Lyon"), doc("Paris"), third, "Voici les trois fiches."], first=first)
    run = agent.run("Crée trois documents indépendants sur Lyon, Paris et Lille.", lang="fr")
    texts = delivered(tmp_path, run)
    assert len(texts) == 3 and all(city in t for city, t in zip(["Lyon", "Paris", "Lille"], texts, strict=True))


def test_document_repeat_does_not_hide_the_writer_or_repeat_any_side_effect(tmp_path):
    def second(prompt):
        assert "make_document" in json.loads(prompt)["tools"]
        return doc("Paris")

    agent, _ = make(tmp_path, [doc("Lyon"), doc("Lyon"), second, "Terminé."])
    run = agent.run("Prépare deux documents distincts sur Lyon et Paris.")
    assert len(delivered(tmp_path, run)) == 2
    assert [s.arguments["title"] for s in run.steps] == ["Lyon", "Paris"]


def _retitled(title):
    return call("make_document", title=title, sections=[{"heading": "Vélo", "content": "Le bilan des trajets."}])


@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("parallel", [True, False])
def test_one_requested_document_does_not_create_retitled_copies(tmp_path, first, parallel):
    writes = [_retitled(t) for t in ("Bilan", "Bilan final", "Rapport")]
    if parallel:
        writes = ["\n".join(writes)]
    agent, llm = make(tmp_path, [*writes, "Voici le document."], first=first)
    run = agent.run("Fais un document sur le vélo.")
    assert run.stop_reason == "answer"
    assert [s.arguments["title"] for s in run.steps] == ["Bilan"]
    assert len(delivered(tmp_path, run)) == len(list(tmp_path.rglob("*.docx"))) == 1
    assert "same content" in llm.prompts[-1]


@pytest.mark.parametrize(("request_text", "writer", "payload"), [
    ("Create one spreadsheet about risk.", "make_sheet",
     {"columns": ["Risk", "Count"], "rows": [["Delay", 5]]}),
    ("Crée une présentation sur les risques.", "make_slides",
     {"slides": [{"title": "Risques", "bullets": ["Retard", "Budget"]}]}),
])
def test_retitled_spreadsheet_or_deck_is_not_written_twice(tmp_path, request_text, writer, payload):
    llm = Script([call(writer, title=t, **payload) for t in ("Audit", "Audit final")] + ["OK."])
    cfg = Config(workspace=tmp_path, allowed_tools=(writer,), audit_file=None, router="regex")
    run = Agent(llm, Tok(), cfg).run(request_text)
    assert len(run.files) == len(run.steps) == 1 and not run.steps[0].error
    path = tmp_path / run.files[0]
    if writer == "make_sheet":
        assert openpyxl.load_workbook(path).active["B2"].value == 5
    else:
        assert len(pptx.Presentation(path).slides) >= 2


@pytest.mark.parametrize("request_text", [
    "Crée trois documents avec le même contenu, chacun avec son titre.",
    "Écris un document par client avec la même introduction.",
    "Crée un document pour chacun des clients Lyon, Paris et Lille avec le même texte.",
    "Fais un rapport pour chacune des villes Lyon, Paris et Lille avec la même trame.",
    "Crée un document pour Lyon puis pour Paris et pour Lille avec le même texte.",
    "Make one report for Lyon, then for Paris and for Lille, using the same template.",
    "Make one report for each of the three sites.",
    "Fais un document pour Lyon et un document pour Paris puis un document pour Lille.",
])
def test_requested_copies_can_differ_by_title_only(tmp_path, request_text):
    agent, _ = make(tmp_path, [_retitled(t) for t in ("Lyon", "Paris", "Lille")] + ["Voici les trois fichiers."])
    run = agent.run(request_text)
    assert [s.arguments["title"] for s in run.steps] == ["Lyon", "Paris", "Lille"]
    assert len(delivered(tmp_path, run)) == 3


def test_retitled_retry_after_a_failure_can_deliver(tmp_path, monkeypatch):
    from birds.harness import guard, tools

    original = tools.TOOLS["make_document"]

    def write(args, ctx):
        if args["title"] == "Bilan":
            raise guard.ToolError("invalid title")
        return original(args, ctx)

    monkeypatch.setitem(tools.TOOLS, "make_document", write)
    agent, _ = make(tmp_path, [_retitled("Bilan"), _retitled("Rapport"), "Voici le document."])
    run = agent.run("Fais un document sur le vélo.")
    assert run.steps[0].error and not run.steps[1].error
    assert len(delivered(tmp_path, run)) == 1


def test_a_repeat_on_a_different_file_does_not_abandon_the_remaining_files(tmp_path):
    outputs = [doc(city) for city in ("Lyon", "Lyon", "Paris", "Paris", "Lille")]
    agent, _ = make(tmp_path, [*outputs, "Terminé."])
    run = agent.run("Prépare trois documents distincts sur Lyon, Paris puis Lille.")
    assert [s.arguments["title"] for s in run.steps] == ["Lyon", "Paris", "Lille"]
    assert run.stop_reason == "answer" and len(delivered(tmp_path, run)) == 3


def test_same_writer_arguments_still_stop_a_loop(tmp_path):
    agent, _ = make(tmp_path, [doc("Lyon")] * 5)
    run = agent.run("Prépare une fiche pour Lyon.")
    assert run.stop_reason == "loop" and len(run.steps) == len(delivered(tmp_path, run)) == 1


def test_bare_json_batch_cannot_execute_an_incomplete_subset(tmp_path):
    first = json.dumps(parse_output(doc("Lyon"))["tool_calls"][0])
    batch = first + '\n{"name":"make_document","arguments":{"title":"Par'
    agent, _ = make(tmp_path, [batch, "Les deux documents sont prêts."])
    run = agent.run("Prépare deux documents distincts sur Lyon et Paris.")
    assert not run.steps and not run.files and run.stop_reason == "malformed_output"
    assert "Les deux documents sont prêts" not in run.answer


def test_three_distinct_documents_cannot_exceed_the_action_budget(tmp_path):
    agent, _ = make(tmp_path, [doc("Lyon"), doc("Paris"), doc("Lille"), "Deux fiches."], max_side_effects=2)
    run = agent.run("Prépare trois fiches Word pour Lyon, Paris et Lille.")
    assert len(delivered(tmp_path, run)) == 2
    assert [s.decision for s in run.steps] == ["allow", "allow", "denied_cap"]


@pytest.mark.parametrize("decision", [True, False])
def test_repaired_batch_still_needs_approval_and_never_retries_on_resume(tmp_path, decision):
    (tmp_path / "note.txt").write_text("Notes de l’équipe pour la visite.", encoding="utf-8")
    broken = doc("Lyon") + "\n" + doc("Paris").split("Paris")[0]
    llm = Script([call("read_file", path="note.txt"), broken, doc("Lyon"), broken, doc("Paris")])
    agent = Agent(llm, Tok(), Config(workspace=tmp_path, audit_file=None, confirm_deliverables=True,
                                     allowed_tools=("read_file", "make_document")), confirm=lambda *_: PAUSE)
    run = agent.run("Lis note.txt et prépare les fiches Word de Lyon et Paris.")
    assert run.stop_reason == "confirm" and run.pending["arguments"]["title"] == "Lyon"
    assert not list(tmp_path.rglob("*.docx"))
    resumed = agent.run(resume=json.loads(json.dumps(run.state)), decision=decision)
    assert resumed.stop_reason == "malformed_output" and len(llm.prompts) == 4
    assert len(list(tmp_path.rglob("*.docx"))) == int(decision)


def test_fallback_keeps_the_latest_parallel_results_together_and_their_tails():
    def step(*names):
        return {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": name, "arguments": {}}} for name in names]}

    messages = [
        {"role": "user", "content": "Compare les révisions."},
        step("read_file"), {"role": "tool", "content": "A" * 6500 + "next page: start=80"},
        step("read_file", "edit_office_file"),
        {"role": "tool", "content": "base_revision=v2\n" + "B" * 6500 + "next page: start=42"},
        {"role": "tool", "content": "C" * 6500 + "Error: no changes saved", "images": ["same"]},
        {"role": "user", "content": "Ne modifie pas les chiffres."},
    ]
    latest = [m.copy() for m in messages[3:]]
    assert shrink_messages(messages)
    assert messages[3:] == latest and messages[2]["content"].endswith("next page: start=80")
    assert shrink_messages(messages)
    assert messages[4]["content"].startswith("base_revision=v2") and messages[4]["content"].endswith("start=42")
    assert messages[5]["content"].endswith("Error: no changes saved") and messages[5]["images"] == ["same"]
    assert messages[-1] == latest[-1] and not shrink_messages(messages)


@pytest.mark.parametrize("measured", [False, True])
def test_agent_can_recover_the_middle_of_a_shortened_map_once(tmp_path, measured):
    for name in ("bilan", "projet"):
        source = Document()
        for i in range(60):
            source.add_paragraph(f"Indicateur {name} numéro {i} pour l’année de référence")
        source.save(tmp_path / f"{name}.docx")
    read = call("read_file", path="bilan.docx")
    other = call("read_file", path="projet.docx")
    value = "Indicateur bilan numéro 25"
    overflow = EndpointError("context_full", "test", 400, context=10_000,
                             input_tokens=12_000 if measured else None)

    def request_read(prompt):
        msgs = json.loads(prompt)["messages"]
        results = [m["content"] for m in msgs if m["role"] == "tool"]
        assert value not in results[0] and "base_revision=v1-" in results[0]
        assert "Indicateur projet numéro 25" in results[-1]
        return read

    llm = Script([read, other, overflow, request_read, read, "Fait."])
    agent = Agent(llm, Tok(), Config(workspace=tmp_path, agent_first=True, audit_file=None,
                                     allowed_tools=("read_file",), max_context_chars=50_000))
    run = agent.run("Lis et compare bilan.docx et projet.docx, sans les modifier.", lang="fr")
    assert run.shrunk == 1
    assert [s.arguments["path"] for s in run.steps] == ["bilan.docx", "projet.docx", "bilan.docx"]
    assert value in llm.prompts[-2] and "already called" in llm.prompts[-1]
    assert not run.files


@pytest.mark.parametrize("ext", ["docx", "xlsx", "pptx"])
def test_a_reopened_read_returns_the_manual_revision_with_its_actual_units(tmp_path, ext):
    source = tmp_path / f"Production.{ext}"
    revision = tmp_path / f"Production-v2.{ext}"
    other = tmp_path / "Forecast.docx"
    Document().save(other)

    def save(path, amount):
        labels = [f"Production estimate for site {i:02} over the reference period" for i in range(60)]
        labels[29] = f"Site 29 measured production | {amount} MWh"
        if ext == "xlsx":
            file = openpyxl.Workbook()
            for i, label in enumerate(labels):
                file.active.append(["Site 29 measured production", amount, "MWh"] if i == 29 else [label])
        elif ext == "pptx":
            file = pptx.Presentation()
            for i, label in enumerate(labels):
                if i % 5 == 0:
                    slide = file.slides.add_slide(file.slide_layouts[6])
                slide.shapes.add_textbox(Inches(1), Inches(1 + i % 5), Inches(8), Inches(1)).text = label
        else:
            file = Document()
            for label in labels:
                file.add_paragraph(label)
        file.save(path)

    save(source, 732450)
    original = source.read_bytes()
    read = call("read_file", path=source.name)

    def overflow(prompt):
        assert "732450" in prompt
        save(revision, 732513)
        return EndpointError("context_full", "test", 400, context=16384)

    def reread(prompt):
        assert "732450" not in prompt and "732513" not in prompt
        return read

    def answer(prompt):
        latest = json.loads(prompt)["messages"][-1]["content"]
        row = next(line for line in latest.splitlines() if "Site 29 measured" in line)
        assert "732513" in row and "MWh" in row and "732450" not in latest
        assert "base_revision=v2-" + hashlib.sha256(revision.read_bytes()).hexdigest() in latest
        return "Site 29 produced 732513 MWh."

    llm = Script([read, call("read_file", path=other.name), overflow, reread, answer])
    agent = Agent(llm, Tok(), Config(workspace=tmp_path, agent_first=True, audit_file=None,
                                     allowed_tools=("read_file",), max_context_chars=50_000))
    run = agent.run(f"Read {source.name} and {other.name} and check the latest value.", lang="en", attached=True)
    assert run.shrunk == 1 and run.stop_reason == "answer"
    assert source.read_bytes() == original and len(run.steps) == 3 and not run.files
