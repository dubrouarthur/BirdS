"""When a resumed writer reuses a path, send its download only once."""

import base64
import threading
import time

import pytest

from birds.harness import FakeClient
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
