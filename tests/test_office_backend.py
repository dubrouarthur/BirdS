"""Exercise the chat-to-Office boundary with a local stand-in for the Atelier launcher."""
import base64
import io
import threading
import time
from types import SimpleNamespace

import httpx
import pytest
from docx import Document
from pptx import Presentation

from birds.harness import models, nextsteps
from birds.harness.agent import Agent, Run, Step
from birds.harness.llm import CompletionsClient
from birds.harness.template import TemplateTokenizer
from birds.web import canvas_web, office_turn
from birds.web.backends import ChatRequest, HarnessBackend, RunContext

DECK = "Crée une présentation PowerPoint sur la tour Eiffel."
WORD = "Rédige un document Word sur la tour Eiffel."


@pytest.mark.parametrize("ext,subject", [("docx", "make_word"), ("pptx", "make_deck")])
@pytest.mark.parametrize("pinned", [False, True])
def test_office_followup_passes_only_the_edited_bytes_to_atelier(backend, ext, subject, pinned):
    from tests.test_office_review_target import package

    calls, events = [], []
    name = "Plan-v2." + ext
    data = package(ext, "Retouche manuelle")
    made = [{"name": name, "turn": 2, "content": base64.b64encode(data).decode()}]
    prompt = "Remplace le titre par « Perspectives »."
    if pinned:
        made.append({"name": "Plan-v1." + ext, "turn": 1,
                     "content": base64.b64encode(package(ext, "Original")).decode()})
        prompt = (f"Modifie « {name} ».\nPage 1 — {prompt}\n"
                  "Conserve le reste et fournis une nouvelle version modifiable.")

    def office(**kw):
        calls.append((kw["subject"], kw["revision"], kw["prompt"]))
        run = Run(lang="fr", answer="Quel titre ?", stop_reason="answer",
                  report={"engine_mode": "work-docs", "awaiting_input": True})
        run.harness_answer = True
        return run

    messages = [{"role": "user", "content": DECK if ext == "pptx" else WORD},
                {"role": "assistant", "content": "Voici le fichier."}, {"role": "user", "content": prompt}]
    request = ChatRequest(messages=messages, made=made, lang="fr", runner_ask=False,
                          reflexion="auto", agent_flow="run", atelier_turn=SimpleNamespace(office=office))
    backend.run(request, RunContext(events.append, threading.Event(), lambda _: "signed", time.monotonic() + 180))
    target = prompt if pinned else f"Modifie « {name} ».\n{prompt}"
    assert calls == [(subject, (".bird_made/0002/" + name, data), target)]
    assert any(e.get("awaiting_input") for e in events)


def test_office_followup_cannot_guess_or_overwrite_a_branch():
    from tests.test_office_review_target import package, request_for

    content = base64.b64encode(package("docx", "Retouche")).decode()
    request = SimpleNamespace(made=[{"name": f"Plan-v{i}.docx", "content": content} for i in [1, 2]])
    assert not office_turn._revision(request, "Remplace le titre.")
    assert not office_turn._revision(request, request_for("Plan-v1.docx"))
    assert not office_turn._revision(request, request_for("Absent.docx"))
    request.made.pop()
    assert not office_turn._revision(request, "Remplace le titre de Plan-v2.docx.")
    assert not office_turn._revision(request, "Explique le titre.")
    request.made[0]["content"] = base64.b64encode(b"unreadable").decode()
    assert not office_turn._revision(request, request_for("Plan-v1.docx"))


@pytest.fixture
def backend(monkeypatch):
    for key in ("BIRD_AGENT_FIRST", "BIRD_DECK_NATIVE", "BIRD_DOCS_NATIVE", "BIRD_NEXTSTEPS"):
        monkeypatch.setenv(key, "1")

    def unexpected(*args, **kwargs):
        pytest.fail("A delegated Office turn must not start another writer, model call or suggestions pass")

    monkeypatch.setattr(Agent, "run", unexpected)
    monkeypatch.setattr(nextsteps, "generate", unexpected)
    monkeypatch.setattr(canvas_web, "run_canvas", unexpected)
    monkeypatch.setattr(canvas_web, "adopt_files", unexpected)
    spec = models.BIRD_35B_FAST
    client = CompletionsClient("https://model.example.org/v1", spec.served, stream=True,
                               transport=httpx.MockTransport(unexpected))
    client.route, client.model_spec = "chat", spec
    tok = models.tokenizer_for(TemplateTokenizer(), spec, own=models.template_of(spec))
    config = {"agent_first": True, "router": "regex", "runner_url": "https://runner.test", "runner_token": "fixture"}
    chat = HarnessBackend(client, tok, model=spec.key, config=config)
    chat.model_key = spec.key
    return chat


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_refused_workbook_history_does_not_send_the_request_to_another_writer(backend, monkeypatch, lang):
    from openpyxl import Workbook
    from openpyxl.worksheet.table import Table

    book = Workbook()
    ws = book.active
    ws.title = "Population"
    ws.append(["Année", "France", "Paris"])
    ws.append([2023, 100, 10])
    ws.append([2024, 110, 12])
    ws.add_table(Table(displayName="PopulationTable", ref="A1:C3"))
    other = book.create_sheet("Synthèse")
    other.append(["=Population!B3", "=Population!C3"])
    data = io.BytesIO()
    book.save(data)
    name = "population-france-et-paris.xlsx"
    patches = [{"origin": "user", "ops": [
        {"op": "set_values", "range": sheet + "!B3", "values": [[111]]}
    ]} for sheet in ("Population", "Missing")]
    attachment = {"name": name, "encoding": "base64", "content": base64.b64encode(data.getvalue()).decode(),
                  "patches": patches, "fresh": False}
    prompt = "oui ajoute la vari en %" if lang == "fr" else "yes add the change in %"
    messages = [{"role": "user", "content": "Population France Paris Excel"},
                {"role": "assistant", "content": name}, {"role": "user", "content": prompt}]
    request = ChatRequest(messages=messages, attachments=[attachment], lang=lang, runner_ask=False,
                          reflexion="auto", agent_flow="run")
    events = []
    monkeypatch.setattr("birds.harness.analysis.planner.resolve_mode", lambda *a, **k: ("rules", ""))
    backend.run(request, RunContext(events.append, threading.Event(), lambda _: "signed", time.monotonic() + 180))
    reply, = [e for e in events if e["type"] == "answer"]
    assert name in reply["content"] and ("incomplet" in reply["content"].lower())
    assert not reply["canvas"] and not reply["files"] and not reply.get("widgets")
    assert not any(e["type"] in ("act", "suggestions", "work_steer_open") for e in events)


@pytest.mark.parametrize("with_card", [True, False])
def test_excel_tool_does_not_turn_the_same_workbook_into_a_second_canvas(tmp_path, with_card):
    from birds.harness.config import Config, Context
    from birds.harness.tools.files import make_sheet

    args = {"title": "Population", "columns": ["Année", "France", "Paris"],
            "rows": [[2023, 100, 10], [2024, 110, 12]]}
    ctx = Context(config=Config(workspace=tmp_path, audit_file=None), http=None)
    make_sheet(args, ctx)
    run = Run(lang="fr", answer="Voici votre classeur.", stop_reason="answer")
    run.steps.append(Step(0, "make_sheet", args))
    run.files = list(ctx.files)
    run.widgets = ctx.widgets if with_card else []
    canvas_web.adopt_files(run, None, "fr", "Excel")
    assert not getattr(run, "canvas", None) and not canvas_web.ref(run)
    assert len(run.files) == 1 and run.files[0].endswith(".xlsx")
    if with_card:
        card, = run.widgets
        assert card["type"] == "workbook" and run.files[0].endswith(card["made"]["file"])
    assert not any(c.get("label") == "Ajoute une ligne Total" for c in run.chips or [])


@pytest.mark.parametrize(("brief", "tool", "outcome", "expected"), [
    (DECK, "make_deck", {}, "answer"),
    (WORD, "make_word", {}, "answer"),
    (DECK, "make_deck", {"engine_failure": "timeout"}, "interrupted"),
    (WORD, "make_word", {"atelier_incomplete": True}, "interrupted"),
    (WORD, "make_word", {"awaiting_input": True}, "answer"),
])
def test_office_turn_owns_the_answer_and_original_file(backend, brief, tool, outcome, expected):
    calls, events, originals = [], [], []
    answer = "Le travail a été interrompu." if outcome else "La construction de la tour est présentée par étape."
    if outcome.get("awaiting_input"):
        answer = "Quelle période faut-il couvrir ?"

    def office(*, agent, request, ctx, prompt, lang, subject):
        calls.append((prompt, lang, subject))
        run = Run(lang=lang, answer=answer, stop_reason="answer", report={"engine_mode": "work-docs", **outcome})
        run.harness_answer = True
        if "engine_failure" not in outcome and not outcome.get("awaiting_input"):
            dest = agent.cfg.workspace / "bird_out"
            dest.mkdir(exist_ok=True)
            if subject == "make_deck":
                path, slot = dest / "tour.pptx", "deck"
                doc = Presentation()
                doc.slides.add_slide(doc.slide_layouts[0]).shapes.title.text = "Tour Eiffel"
            else:
                path, slot = dest / "tour.docx", "document"
                doc = Document()
                doc.add_heading("Tour Eiffel")
            doc.save(str(path))
            originals.append((path.name, path.read_bytes()))
            run.files.append("bird_out/" + path.name)
            run.steps.append(Step(0, subject, {}, info={"engine": True, slot: {"file": path.name}}))
        return run

    request = ChatRequest(messages=[{"role": "user", "content": brief}], lang="fr", runner_ask=False,
                          notes={"scope": "conversation", "items": {}},
                          reflexion="auto", agent_flow="run", atelier_turn=SimpleNamespace(office=office))
    ctx = RunContext(events.append, threading.Event(), lambda _: "signed", time.monotonic() + 180)
    backend.run(request, ctx)

    assert calls == [(brief, "fr", tool)]
    reply, = [e for e in events if e["type"] == "answer"]
    assert reply["content"] == answer and reply["stop_reason"] == expected
    assert reply.get("awaiting_input") == outcome.get("awaiting_input")
    assert [(f["name"], base64.b64decode(f["data"])) for f in reply["files"]] == originals
    assert not reply["canvas"]
    assert [e for e in events if e["type"] == "final"] == [{"type": "final", "pending": []}]
    assert not any(e["type"] in ("work_continue", "work_steer_open") for e in events)
