"""Exercise the chat-to-Office boundary with a local stand-in for the Atelier launcher."""
import base64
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
from birds.web import canvas_web
from birds.web.backends import ChatRequest, HarnessBackend, RunContext

DECK = "Crée une présentation PowerPoint sur la tour Eiffel."
WORD = "Rédige un document Word sur la tour Eiffel."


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
