"""When a resumed writer reuses a path, send its download only once."""

import base64
import threading
import time

import pytest

from birds.harness import FakeClient, deckcode
from birds.harness.agent import Agent, Run, Step
from birds.web.backends import ChatRequest, HarnessBackend, RunContext
from tests.scenarios.model import Tok
from tests.test_office_review_target import package


@pytest.mark.parametrize("event", ["answer", "confirm"])
def test_resumed_file_cards_follow_last_write_order_without_losing_versions(tmp_path, monkeypatch, event):
    a, b = "bird_out/Plan.pptx", "bird_out/Plan-v2.pptx"
    events = []
    data = package("pptx", "Perspectives")
    state = {"messages": [], "files": [a, b]}
    paths = [a, b, a]
    if event == "confirm":
        paths.extend([{}, None, "outside.pptx", "bird_out/../outside.pptx", "bird_out/missing.pptx"])
    run = Run(lang="fr", stop_reason=event, answer="Voici les fichiers.", files=list(paths),
              pending={"tool": "run_command", "arguments": {}}, state=state,
              steps=[Step(0, "make_deck", {}, info={"deck": {"file": "Plan.pptx"},
                                                     "preview": {"kind": "slides", "title": "Perspectives"}})])

    def resume(self, *, resume, decision):
        assert decision and resume["files"] == [a, b]
        # A fresh workspace on resume. The writer can reuse the path from the previous segment.
        folder = self.cfg.workspace
        (folder / "bird_out").mkdir()
        (folder / "outside.pptx").write_bytes(b"not an output")
        for path in (a, b):
            (folder / path).write_bytes(data)  # Identical bytes under different names remain distinct.
        return run

    monkeypatch.setattr(Agent, "run", resume)
    backend = HarnessBackend(FakeClient([]), Tok(), workspace=tmp_path)
    request = ChatRequest(messages=[], resume={"k": "harness", "state": state}, decision=True)
    backend.run(request, RunContext(events.append, threading.Event(), lambda _: "signed", time.monotonic() + 120))
    [cards] = [e["files"] for e in events if e["type"] == event]
    assert [f["name"] for f in cards] == ["Plan-v2.pptx", "Plan.pptx"]
    assert all(base64.b64decode(f["data"]) == data for f in cards)
    assert cards[0]["preview"] is None and cards[1]["preview"]["title"] == "Perspectives"
    assert run.files == paths and state["files"] == [a, b]


@pytest.mark.parametrize("event", ["answer", "confirm"])
def test_repeated_deck_delivery_keeps_download_best_preview_and_real_variants(tmp_path, monkeypatch, event):
    events = []
    names = ["la-tour-eiffel.pptx", "la-tour-eiffel-2.pptx", "la-tour-eiffel-3.pptx",
             "la-tour-eiffel-4.pptx", "la-tour-eiffel-v2.pptx"]
    paths = ["bird_out/" + name for name in names]
    original = package("pptx", "La tour Eiffel")
    other = package("pptx", "Le chantier")
    state = {"messages": [], "files": paths[:]}
    steps = []
    for i, name in enumerate(names):
        info = {"deck": {"file": name, "version": 2 if i == 4 else 1}}
        if i in (1, 3):
            info["preview"] = {"kind": "slides", "rendered": True, "title": f"Preview {i}"}
        steps.append(Step(i, "make_deck", {}, info=info))
    run = Run(lang="fr", stop_reason=event, answer="Voici les fichiers.", files=paths[:], steps=steps,
              pending={"tool": "run_command", "arguments": {}}, state=state)

    def resume(self, *, resume, decision):
        folder = self.cfg.workspace
        (folder / "bird_out").mkdir()
        for i, path in enumerate(paths):
            data = other if i == 3 else original
            manifest = {"title": "La tour Eiffel", "seconds": i + 0.1, "fp": deckcode.fingerprint(data)}
            # A real successful render records its page hashes in the embedded manifest.
            if i in (1, 3):
                manifest["preview_keys"] = ["d123456789abc"]
            if i == 2:
                manifest["design_suggestions"] = ["Use a picture on the cover"]
            (folder / path).write_bytes(deckcode.embed(data, "deck = Deck('La tour Eiffel')", manifest))
        return run

    monkeypatch.setattr(Agent, "run", resume)
    backend = HarnessBackend(FakeClient([]), Tok(), workspace=tmp_path)
    request = ChatRequest(messages=[], resume={"k": "harness", "state": state}, decision=True)
    backend.run(request, RunContext(events.append, threading.Event(), lambda _: "signed", time.monotonic() + 120))
    [cards] = [e["files"] for e in events if e["type"] == event]
    assert [f["name"] for f in cards] == [names[0], names[3], names[4]]
    assert cards[0]["preview"]["title"] == "Preview 1"
    assert cards[1]["preview"]["title"] == "Preview 3"
    assert cards[2]["preview"] is None
    assert deckcode.embedded(base64.b64decode(cards[0]["data"]))[1]["seconds"] == 0.1
    assert run.files == state["files"] == paths
