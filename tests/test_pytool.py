"""Bird 35B's own run_python description (birds/harness/pytool.py) and the two switches (models.Autonomy)."""

from __future__ import annotations

import copy
import json
import sys
from dataclasses import fields
from types import SimpleNamespace

import pytest

from birds.harness import Agent, models, pytool
from birds.harness.config import Config
from birds.harness.llm import FakeClient
from birds.harness.template import TemplateTokenizer
from birds.tools import PRODUCT_TOOLS

TRAINED = next(t for t in PRODUCT_TOOLS if t["function"]["name"] == "run_python")


@pytest.fixture(autouse=True)
def _no_env(monkeypatch):
    monkeypatch.delenv("BIRD_PY_PROMPT", raising=False)
    monkeypatch.delenv("BIRD_PY_STATE", raising=False)


def _state(monkeypatch, on: bool) -> None:
    """birds/harness/pystate.py (the state wrapper) as a stand-in saying whether state is kept."""
    fake = SimpleNamespace(enabled=lambda cfg: on)
    import birds.harness

    monkeypatch.setitem(sys.modules, "birds.harness.pystate", fake)
    monkeypatch.setattr(birds.harness, "pystate", fake, raising=False)


def _cfg(tmp_path, spec=None, **kw) -> Config:
    extra = spec.config() if spec is not None else {}
    return Config(workspace=tmp_path, audit_file=None, allow_python=True, **{**extra, **kw})


def _tool(agent, name="run_python") -> dict:
    return next(t for t in agent.tools if t["function"]["name"] == name)


def test_switches_default_off_and_on_for_the_35b():
    assert models.Autonomy().py_state is False and models.Autonomy().py_prompt is False
    assert models.LOOSE.py_state is True and models.LOOSE.py_prompt is True
    assert Config(workspace=".").py_state is False and Config(workspace=".").py_prompt is False
    names = [f.name for f in fields(models.Autonomy)]
    # right after runner_wall_s, never next to the code canvas fields other work edits
    assert names[names.index("runner_wall_s") + 1 : names.index("runner_wall_s") + 3] == ["py_state", "py_prompt"]
    for spec in (models.BIRD_35B, models.BIRD_35B_FAST):
        c = Config(workspace=".", **spec.config())
        assert c.py_state is True and c.py_prompt is True
    c = Config(workspace=".", **models.BIRD_S_4B.config())
    assert c.py_state is False and c.py_prompt is False


def test_4b_tool_list_is_the_trained_one_object_for_object(tmp_path):
    agent = Agent(FakeClient([]), TemplateTokenizer(), _cfg(tmp_path))
    product = [t for t in agent.tools if t in PRODUCT_TOOLS]
    assert _tool(agent) is TRAINED  # the very schema, not a copy
    assert all(any(t is p for p in PRODUCT_TOOLS) for t in product)


def test_4b_prompt_is_byte_identical(tmp_path, monkeypatch):
    """The prompt Bird S 4B is sent: the same bytes with the switch absent, off, or the 35B's description built."""

    def prompt(env):
        if env is None:
            monkeypatch.delenv("BIRD_PY_PROMPT", raising=False)
        else:
            monkeypatch.setenv("BIRD_PY_PROMPT", env)
        llm = FakeClient(["Bonjour !"])
        Agent(llm, TemplateTokenizer(), _cfg(tmp_path)).run("Bonjour", thinking=False)
        return llm.prompts[-1]

    base = prompt(None)
    assert base == prompt("0")
    assert TRAINED["function"]["description"] in base and pytool.DESCRIPTION not in base
    # and what the template renders from the trained list, as before this module existed
    want = [t for t in PRODUCT_TOOLS if t["function"]["name"] in Agent(FakeClient([]), TemplateTokenizer(),
                                                                         _cfg(tmp_path))._allowed()]  # fmt: skip
    tok = TemplateTokenizer()
    msgs = [{"role": "user", "content": "x"}]
    agent = Agent(FakeClient([]), tok, _cfg(tmp_path))
    assert tok.apply_chat_template(msgs, tools=agent.tools) == tok.apply_chat_template(msgs, tools=want)


def test_35b_gets_its_description_same_name_place_parameters(tmp_path, monkeypatch):
    _state(monkeypatch, False)  # the state sentence is test_state_sentence_only_when_state_is_kept's (merged builds)
    four = Agent(FakeClient([]), TemplateTokenizer(), _cfg(tmp_path))
    big = Agent(FakeClient([]), TemplateTokenizer(), _cfg(tmp_path, models.BIRD_35B_FAST))
    t = _tool(big)
    assert t["function"]["description"] == pytool.DESCRIPTION  # state off: no sentence promising it
    assert t["function"]["parameters"] == TRAINED["function"]["parameters"]
    assert t["function"]["name"] == "run_python" and t["type"] == TRAINED["type"]
    assert set(t["function"]) == set(TRAINED["function"])
    names = [x["function"]["name"] for x in big.tools]
    assert names.index("run_python") == [x["function"]["name"] for x in four.tools].index("run_python")
    assert "network" in t["function"]["description"] and "scipy" in t["function"]["description"]


def test_state_sentence_only_when_state_is_kept(tmp_path, monkeypatch):
    _state(monkeypatch, True)
    on = _tool(Agent(FakeClient([]), TemplateTokenizer(), _cfg(tmp_path, models.BIRD_35B_FAST)))
    assert on["function"]["description"] == f"{pytool.DESCRIPTION} {pytool.STATE_SENTENCE}"
    _state(monkeypatch, False)
    off = _tool(Agent(FakeClient([]), TemplateTokenizer(), _cfg(tmp_path, models.BIRD_35B_FAST)))
    assert off["function"]["description"] == pytool.DESCRIPTION


def test_env_overrides_the_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("BIRD_PY_PROMPT", "0")
    assert _tool(Agent(FakeClient([]), TemplateTokenizer(), _cfg(tmp_path, models.BIRD_35B_FAST))) is TRAINED
    monkeypatch.setenv("BIRD_PY_PROMPT", "1")
    t = _tool(Agent(FakeClient([]), TemplateTokenizer(), _cfg(tmp_path)))
    assert t["function"]["description"] == pytool.DESCRIPTION
    monkeypatch.setenv("BIRD_PY_PROMPT", "maybe")  # anything else: the profile decides
    assert pytool.enabled(SimpleNamespace(py_prompt=True)) and not pytool.enabled(SimpleNamespace(py_prompt=False))
    assert not pytool.enabled(object())


def test_product_tools_never_mutated(tmp_path, monkeypatch):
    before = copy.deepcopy(PRODUCT_TOOLS)
    _state(monkeypatch, True)
    for spec in (None, models.BIRD_35B, models.BIRD_35B_FAST):
        Agent(FakeClient([]), TemplateTokenizer(), _cfg(tmp_path, spec))
    assert json.dumps(PRODUCT_TOOLS) == json.dumps(before)
    got = pytool.schema_for(SimpleNamespace(py_prompt=True), TRAINED)
    assert got is not TRAINED and got["function"]["parameters"] is not TRAINED["function"]["parameters"]


def test_description_is_short_and_says_what_matters():
    words = pytool.DESCRIPTION.split()
    assert len(words) <= 90
    for must in ("No network", "numpy", "pandas", "scipy", "sympy", "matplotlib", "mental arithmetic",
                 "check a total or a claim", "label", "PNG", "another tool"):  # fmt: skip
        assert must in pytool.DESCRIPTION, must


def test_no_python_no_tool(tmp_path):
    """run_python switched off (no runner, no local Python): nothing is offered, whatever the profile."""
    cfg = Config(workspace=tmp_path, audit_file=None, **models.BIRD_35B_FAST.config())
    agent = Agent(FakeClient([]), TemplateTokenizer(), cfg)
    assert "run_python" not in [t["function"]["name"] for t in agent.tools]
