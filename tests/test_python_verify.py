"""A Python program pasted to fix, test or run (turnchecks.verify_wanted, catalog « run_code », docs/RUNNER.md
« Environnement de code »): Bird runs it on its computer, reads the real error, fixes it and runs it again. The hint
is a note in the turn while run_python is offered; the router's « run_code » keeps the computer on the turn; the
model decides. Fixed cases: scripts/bench_python_verify.py (also in the trigger bench)."""

import json
import sys
from pathlib import Path

import pytest

from birds.harness import Agent, Config, FakeClient, catalog, router, turnchecks
from tests.test_runner import TOKEN, cfg_for, service  # noqa: F401 - the real runner service, started once

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench_python_verify as BV  # noqa: E402


class Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False,
                            add_generation_prompt=False):  # fmt: skip
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages},
                          ensure_ascii=False)  # fmt: skip


def agent(cfg, outputs):
    return Agent(FakeClient(outputs), Tok(), cfg, search=None)


def py_call(code: str) -> str:
    return "<tool_call>\n" + json.dumps({"name": "run_python", "arguments": {"code": code}}) + "\n</tool_call>"


@pytest.mark.parametrize("words", BV.VERIFY_YES)
def test_the_hint_sees_a_program_to_check(words):
    assert turnchecks.verify_wanted(words)


@pytest.mark.parametrize("words", BV.VERIFY_NO)
def test_the_hint_stays_silent(words):
    assert not turnchecks.verify_wanted(words)


def test_the_words_inside_the_program_never_count():
    # « print », « error », « run » written IN the program are code, not a request
    assert not turnchecks.verify_wanted("voici mon programme\n```python\nprint('error: run test')\n```")


def test_the_note_is_added_only_while_python_can_run(tmp_path):
    ask = "corrige ce code :\n```python\ntotal = sum([1, 2]\nprint(total)\n```"
    on = agent(Config(workspace=tmp_path, audit_file=None, runner_url="https://r.example", runner_token=TOKEN), ["ok"])
    run = on.run(ask)
    first = json.loads(on.llm.prompts[0])
    assert "run_python" in first["tools"] and first["messages"][-1]["content"].endswith(turnchecks.VERIFY_NOTE["fr"])
    assert run.verify_note
    off = agent(Config(workspace=tmp_path, audit_file=None), ["ok"])
    assert not off.run(ask).verify_note
    assert "Note de Bird : tu as un ordinateur" not in off.llm.prompts[0]
    plain = agent(Config(workspace=tmp_path, audit_file=None, runner_url="https://r.example", runner_token=TOKEN), ["ok"])
    assert not plain.run("comment corriger une KeyError en Python ?").verify_note


def test_bird_checks_a_pasted_program_then_answers_with_the_fix(service, tmp_path):  # noqa: F811
    url, _ = service
    ask = "mon script ne marche pas, corrige-le :\n```python\nprix = ['12,5', '7']\nprint(sum(float(p) for p in prix))\n```"
    broken = "prix = ['12,5', '7']\nprint(sum(float(p) for p in prix))"
    fixed = "prix = ['12,5', '7']\nprint(sum(float(p.replace(',', '.')) for p in prix))"
    a = agent(cfg_for(url, tmp_path, cache_salt="verify-1"), [
        py_call(broken), py_call(fixed),
        "La virgule décimale empêchait la conversion : remplace-la par un point. Résultat : 19.5.",
    ])  # fmt: skip
    run = a.run(ask)
    assert [s.tool for s in run.steps] == ["run_python", "run_python"] and run.stop_reason == "answer"
    seen = json.loads(a.llm.prompts[1])["messages"][-1]["content"]
    assert "ValueError at line 2" in seen and "decimal comma" in seen
    assert "19.5" in json.loads(a.llm.prompts[2])["messages"][-1]["content"]


def test_the_router_may_choose_to_run_code(tmp_path, monkeypatch):
    with_runner = Config(workspace=tmp_path, audit_file=None, runner_url="https://r.example", runner_token=TOKEN)
    a = agent(with_runner, ["ok"])
    names = router.available_names(with_runner, a)
    assert "run_code" in names and "- run_code(" in catalog.text("fr", names)
    plain = agent(Config(workspace=tmp_path, audit_file=None), ["ok"])
    assert "run_code" not in router.available_names(plain.cfg, plain)  # nothing can run Python: not in the catalogue
    # a turn the plan reads as a document to write loses the computer (native_first)…
    words = "fais une présentation de 3 diapositives sur les nombres premiers"
    a.run(words)
    offered = json.loads(a.llm.prompts[0])["tools"]
    assert "run_python" not in offered
    # …unless the router chose to run code for it
    decision = router.Decision([router.Call("run_code", {})], "off", False, "model")
    monkeypatch.setattr(router, "plan_turn", lambda *a, **k: router.Plan(decision))
    b = agent(with_runner, ["ok"])
    b.run(words)
    assert "run_python" in json.loads(b.llm.prompts[0])["tools"]
