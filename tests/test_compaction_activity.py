"""Private summaries trigger transient activity, never text or fake activity at a context threshold."""
import json
from types import SimpleNamespace

import pytest

from birds.harness import compaction as C
from birds.harness import history as H
from birds.harness.agent import Run
from birds.web import atelier_turn
from birds.workshop.engine import Mapper
from tests.test_atelier_turn import scenario  # noqa: F401
from tests.test_compaction import TOK, Probe, _empty_cache, conversation  # noqa: F401
from tests.test_reasoning_trim import STOCK, Vllm4B, _agent, _turn
from tests.test_work_qwen import _no_background, call, loop_for, project  # noqa: F401

PAIR = [("compacting", {}), ("compacted", {})]
EVENTS = [{"type": "status", "state": state} for state, _ in PAIR]


def test_only_new_cuts_and_uncached_model_work_are_announced():
    events = []
    sizes = {H.window(conversation(i), 2000)[2]["cut_moved"]: i for i in range(5, 15)}
    for moved, n in sizes.items():
        events.clear()
        with C.progress(lambda *args: events.append(args)) as mark:
            _, note, stats = H.window(conversation(n), 2000, on_compact=mark)
        assert events == (PAIR if moved else [])
        assert note and stats["dropped_turns"]
    assert len(sizes) == 2
    for cached in (False, True):
        events.clear()
        llm = Probe(['{"facts": []}'] * 10)
        with C.progress(lambda *args: events.append(args)) as mark:
            fn = C.facts_for(llm, TOK, max_calls=20, on_start=mark)
            H.window(conversation(sizes[False]), 2000, facts_for=fn, on_compact=mark)
            assert events == ([] if cached else PAIR[:1])
        assert bool(llm.prompts) is not cached
        assert events == ([] if cached else PAIR)


def test_under_budget_and_unusable_context_do_not_announce_any_reduction(tmp_path):
    ag = _agent(tmp_path, Vllm4B(3))
    events = []
    ag.hooks.on_status = lambda *args: events.append(args)
    ag._fit_window(_turn(2, reason=250), [STOCK], True, 1, Run())
    ag._fit_window(_turn(6, reason=4200), [STOCK], False, 1, Run())
    assert events == []
    run = Run()
    ag._fit_window(_turn(6, reason=4200), [STOCK], True, 1, run)
    assert run.think_trimmed and events == PAIR


@pytest.mark.parametrize("fails", [True, False])
def test_project_handoff_is_marked_during_the_quiet_generation_and_cleared_on_fallback(project, tmp_path, fails):  # noqa: F811
    store, token, repo = project
    repo.commit({**repo.files_at(), "js/extra.js": repo.files_at()["js/data.js"]}, "Import")
    calls = "\n".join(call("project_read", path=f"js/{name}.js", from_line=1, to_line=159)
                      for name in ("data", "extra"))
    events, observed = [], []

    def summarize(prompt):
        observed.append(events[-1][0])
        return "" if fails else "Données privées du projet, décisions et informations internes à conserver. " * 2

    loop, messages, _ = loop_for(store, token, [calls, summarize, "Lu."], tmp_path, window=8000, max_tokens=2000)
    loop.agent.hooks.on_status = lambda *args: events.append(args)
    run = loop.run(messages)
    assert run.stop_reason == "answer" and run.report["work"]["compactions"] == 1
    assert observed == ["compacting"] and events == PAIR
    assert run.answer == "Lu."


@pytest.mark.parametrize("closing", [True, False])
def test_atelier_only_forwards_explicit_compaction_signals(scenario, closing):  # noqa: F811
    args, _, _, ws = scenario
    events = []
    args["ctx"].emit = events.append
    records = [
        {"type": "system", "subtype": "status", "status": "compacting", "message": "PRIVATE"},
        {"type": "system", "subtype": "compact_start", "info": "PRIVATE"},
    ]
    if closing:
        records.append({"type": "system", "subtype": "compact_boundary", "summary": "PRIVATE"})
    records.append({"type": "result", "subtype": "success", "result": "Terminé."})
    ws.read = lambda *a, **kw: {"text": "\n".join(map(json.dumps, records)), "status": "done", "exit_code": 0}
    assert atelier_turn.drive(**args)[0].answer == "Terminé."
    assert [ev for ev in events if ev["type"] == "status"] == EVENTS
    assert "PRIVATE" not in repr(events)


def test_a_completion_alone_is_silent_and_disconnect_clears_the_status():
    events = []
    mapper = Mapper()
    with pytest.raises(RuntimeError), atelier_turn.step_stream(SimpleNamespace(emit=events.append)) as steps:
        assert not list(steps(mapper.feed('{"type":"system","subtype":"compact_boundary"}')))
        assert not events
        assert not list(steps(mapper.feed('{"type":"system","subtype":"compaction","phase":"start"}')))
        assert events == EVENTS[:1]
        raise RuntimeError("interrupted")
    assert events == EVENTS


def test_an_idle_signal_only_finishes_a_previously_started_compaction():
    mapper = Mapper()
    idle = '{"type":"system","subtype":"status","status":null}'
    assert not mapper.feed(idle)
    mapper.feed('{"type":"system","subtype":"status","status":"compacting"}')
    assert mapper.feed(idle) == [{"type": "engine", "state": "compacted"}]
    assert not mapper.feed(idle)
