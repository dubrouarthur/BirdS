"""A signed interruption should not lose or multiply image, planning or suggestion usage."""
import json
import threading
import time

import pytest

from birds.harness import agentfirst
from birds.harness.agent import Agent, Run
from birds.web import canvas_web, canvas_work
from birds.web.backends import ChatRequest, HarnessBackend, RunContext, _auxiliary_totals
from tests.test_nextsteps import Probeable, Tok

SCAN = dict(prompt_tokens=113, completion_tokens=11, cached_tokens=7, seconds=2, busy_seconds=1.6,
            first_token_seconds=.4, text="Document private transcription")
PLAN = dict(prompt_tokens=50, completion_tokens=6, cached_tokens=10, seconds=1, busy_seconds=.8)
MAIN = dict(prompt_tokens=200, completion_tokens=40, cached_tokens=80, tokens_exact=True,
            generation_seconds=4, busy_seconds=3, tool_calls=3, first_token_seconds=.2)


def scenario(monkeypatch, interruptions, *, scan=SCAN, suggestions=None):
    monkeypatch.setenv("BIRD_ROUTER", "regex")
    monkeypatch.setenv("BIRD_NEXTSTEPS", "on" if suggestions else "off")
    monkeypatch.setattr(agentfirst, "enabled", lambda cfg: True)
    backend = HarnessBackend(Probeable([]), Tok(), model="bird-test", config={"router": "regex"})
    # The first model call hands off to the code canvas after an image was transcribed.
    planning = Run(lang="fr", stop_reason="canvas", usage=[PLAN])
    planning.canvas_ask = {"kind": "code", "request": "Prépare le site."}
    monkeypatch.setattr(Agent, "run", lambda *_a, **_kw: planning)
    monkeypatch.setattr(backend, "_read_scanned_pdfs", lambda *_a, **_kw: [scan])
    monkeypatch.setattr(backend, "_suggest", lambda *_a, **_kw: suggestions)
    stages = iter((*interruptions, "answer"))

    def canvas(*_args, **_kwargs):
        # The main receipt is already cumulative across segments. Never carry it a second time.
        return Run(lang="fr", answer="Voici le plan du séminaire à Annecy. Voulez-vous le budget ou l'invitation ?",
                   stop_reason=next(stages), report=MAIN.copy(), state={"k": "work", "messages": []},
                   pending={"tool": "project_run", "arguments": {}})

    monkeypatch.setattr(canvas_web, "run_canvas", canvas)
    monkeypatch.setattr(canvas_work, "resume_work", canvas)
    signed, events = [], []

    def sign(payload):
        signed.append(json.loads(json.dumps(payload)))
        return "signed"

    for i in range(len(interruptions) + 1):
        ctx = RunContext(events.append, threading.Event(), sign, time.monotonic() + 120)
        request = ChatRequest([{"role": "user", "content": "Prépare un séminaire à Annecy"}],
                              resume=signed[-1] if signed else None, decision=True if signed else None)
        backend.run(request, ctx)
        if i < len(interruptions):
            assert len(signed) == i + 1
            assert not any(e["type"] == "usage" for e in events)
            assert "private transcription" not in json.dumps(signed[-1])
            assert signed[-1]["carry"]["auxiliary"]["prompt_tokens"] == 163
    return [e for e in events if e["type"] == "usage"]


@pytest.mark.parametrize("interruptions", [(), ("continue", "continue"), ("confirm",), ("continue", "confirm")])
def test_same_cumulative_receipt_with_or_without_pauses(monkeypatch, interruptions):
    receipt, = scenario(monkeypatch, interruptions)
    assert receipt["tokens_kind"] == "counted"
    assert (receipt["prompt_tokens"], receipt["completion_tokens"], receipt["cached_tokens"]) == (363, 57, 97)
    assert (receipt["generation_seconds"], receipt["busy_seconds"], receipt["first_token_seconds"]) == (7, 5.4, .4)
    assert receipt["tool_calls"] == 4


def test_late_suggestion_replaces_receipt_with_matching_generation_time(monkeypatch):
    first, last = scenario(monkeypatch, ("continue",),
                           suggestions={"seconds": 2.5, "usage": {"prompt_tokens": 15, "completion_tokens": 4}})
    assert first["completion_tokens"] == 57 and first["generation_seconds"] == 7
    assert last["completion_tokens"] == 61 and last["generation_seconds"] == 9.5
    assert last["busy_seconds"] == 7.9 and last["prompt_tokens"] == 378


def test_incomplete_measurement_cannot_become_exact_on_resume(monkeypatch):
    receipt, = scenario(monkeypatch, ("continue", "confirm"), scan=dict(SCAN, seconds=None, completion_tokens=None))
    assert receipt["tokens_kind"] == "estimated"
    assert receipt["completion_tokens"] == 46


@pytest.mark.parametrize("duration", [None, 0, False, -1, float("inf")])
def test_untimed_output_never_uses_another_generations_time(duration):
    carried = _auxiliary_totals(None, [dict(SCAN, seconds=duration)], [])
    updated = _auxiliary_totals(carried, [], [PLAN])
    assert updated["exact"] and updated["completion_tokens"] == 17
    assert updated["seconds"] is None


def test_untimed_suggestion_hides_speed_but_not_actual_tokens(monkeypatch):
    first, last = scenario(monkeypatch, (), suggestions={"usage": {"prompt_tokens": 15, "completion_tokens": 4}})
    assert first["generation_seconds"] == 7
    assert last["tokens_kind"] == "counted" and last["completion_tokens"] == 61
    assert last["generation_seconds"] is None
