"""The repetition ladder of the stateful runner tools (birds/harness/repeats.py) and its place in the chat loop."""

from __future__ import annotations

import json

import pytest

from birds.harness import models, repair, repeats
from birds.harness.config import Config
from tests.test_harness import call, make

KEY = repair.canonical("run_python", {"code": "print(1)"})
OTHER = repair.canonical("web_search", {"query": "x"})


@pytest.fixture(autouse=True)
def _no_env(monkeypatch):
    monkeypatch.delenv("BIRD_REPEAT_LADDER", raising=False)


def test_switch_default_off_on_for_the_35b(monkeypatch):
    assert models.Autonomy().repeat_ladder is False and models.LOOSE.repeat_ladder is True
    assert Config(workspace=".").repeat_ladder is False
    assert Config(workspace=".", **models.BIRD_35B_FAST.config()).repeat_ladder is True
    assert Config(workspace=".", **models.BIRD_S_4B.config()).repeat_ladder is False
    assert repeats.enabled(Config(workspace=".")) is False
    monkeypatch.setenv("BIRD_REPEAT_LADDER", "1")
    assert repeats.enabled(Config(workspace=".")) is True
    monkeypatch.setenv("BIRD_REPEAT_LADDER", "0")
    assert repeats.enabled(Config(workspace=".", repeat_ladder=True)) is False


def test_ladder_rungs_3_5_8_12():
    lad = repeats.Ladder(True)
    seen = []
    for n in range(1, 13):
        assert lad.step([KEY, OTHER]) == {KEY: n}  # only the stateful tool is counted
        seen.append((bool(lad.note(KEY)), lad.held(KEY) > 0, lad.stop()))
    assert [i + 1 for i, s in enumerate(seen) if s[0]] == [3, 4, 5, 6, 7]
    assert [i + 1 for i, s in enumerate(seen) if s[1]] == [8, 9, 10, 11, 12]
    assert [i + 1 for i, s in enumerate(seen) if s[2]] == [12]
    lad3 = repeats.Ladder(True)
    for _ in range(3):
        lad3.step([KEY])
    assert "3rd identical run_python call" in lad3.note(KEY)
    for _ in range(2):
        lad3.step([KEY])
    assert "Choose now" in lad3.note(KEY)
    for _ in range(3):
        lad3.step([KEY])
    assert lad3.note(KEY) == "" and lad3.hold_text(KEY).startswith("Not run: 8 identical run_python")


def test_a_generation_without_the_call_resets_it():
    lad = repeats.Ladder(True)
    for _ in range(4):
        lad.step([KEY])
    lad.step([OTHER])
    assert lad.step([KEY]) == {KEY: 1} and lad.note(KEY) == ""


def test_off_counts_nothing_and_exempts_nothing():
    lad = repeats.Ladder(False, {KEY: 7})
    assert lad.step([KEY]) == {} and lad.exempt([KEY]) == set() and not lad.stop() and lad.state() == {}
    on = repeats.Ladder(True, repeats.Ladder(True, {KEY: 7}).state())  # a paused run resumes its counts
    assert on.step([KEY]) == {KEY: 8} and on.held(KEY) == 8 and on.exempt([KEY, OTHER]) == {KEY}


def _python_loop(tmp_path, n, **cfg):
    return make(tmp_path, [call("run_python", code="print(6*7)")] * n + ["42."], allow_python=True,
                python_wall_s=5, max_steps=20, max_side_effects=20, **cfg)  # fmt: skip


def test_one_strike_unchanged_when_off(tmp_path):
    agent, llm = _python_loop(tmp_path, 5)
    run = agent.run("Compute 6*7")
    assert run.stop_reason == "loop" and len(run.steps) == 1
    assert "already called" in json.loads(llm.prompts[2])["messages"][-1]["content"]


def test_ladder_in_the_loop(tmp_path):
    agent, llm = _python_loop(tmp_path, 14, repeat_ladder=True)
    run = agent.run("Compute 6*7")
    ran = [s for s in run.steps if s.tool == "run_python"]
    assert len(ran) == 7 and all(s.error is None for s in ran)  # 1-7 run, 8-11 held, the 12th stops the run
    assert run.stop_reason == "loop"
    tool_msgs = [m["content"] for m in json.loads(llm.prompts[11])["messages"] if m.get("role") == "tool"]
    assert len(tool_msgs) == 11 and tool_msgs[0].endswith("\n42") and tool_msgs[1] == tool_msgs[0]  # 1-2: nothing said
    assert tool_msgs[2].startswith(tool_msgs[0] + "\n\nNote: this is the 3rd identical run_python call")
    assert "Choose now" in tool_msgs[4] and all(t.startswith("Not run: ") for t in tool_msgs[7:])
    assert not any("already called" in t for t in tool_msgs)


def test_ladder_answer_after_a_reminder(tmp_path):
    agent, _ = _python_loop(tmp_path, 3, repeat_ladder=True)
    run = agent.run("Compute 6*7")
    assert run.stop_reason == "answer" and len(run.steps) == 3 and "42" in run.answer


def test_other_tools_keep_one_strike_with_the_ladder_on(tmp_path):
    agent, _ = make(tmp_path, [call("web_search", query="x")] * 5, repeat_ladder=True)
    run = agent.run("Search x")
    assert run.stop_reason == "loop" and len(run.steps) == 1
