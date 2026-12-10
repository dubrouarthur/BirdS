"""Outils à la demande (birds/harness/toolshelf.py): rare tools named on a shelf, loaded by the model with select_tools.

No network and no model: a scripted client, the router's decision set by the test, the module tools stubbed.
"""

from __future__ import annotations

import json

import pytest

from birds.harness import Agent, Config, router, toolshelf
from birds.harness import agent as A
from birds.harness.extras import ExtraTool
from birds.harness.llm import _cut
from birds.tools import BIRD_TOOL_NAMES, PRODUCT_TOOLS


class Tok:
    """Renders the prompt as JSON: the tools' names and descriptions, and the messages."""

    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False, add_generation_prompt=False):
        return json.dumps({"tools": [{"name": t["function"]["name"], "description": t["function"].get("description", "")}
                                     for t in tools or []], "messages": messages}, ensure_ascii=False)  # fmt: skip


def call(name, **args):
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v)}\n</parameter>\n" for k, v in args.items())
    return f"<tool_call>\n<function={name}>\n{params}</function>\n</tool_call>"


class Script:
    def __init__(self, outputs):
        self.outputs, self.prompts = list(outputs), []

    def generate(self, prompt, max_tokens, stop, *, on_token=None, **kw):
        self.prompts.append(prompt)
        text = _cut(self.outputs.pop(0) if self.outputs else "", stop)
        return {"text": text, "prompt_tokens": len(prompt) // 4, "completion_tokens": 1, "seconds": 0.01,
                "finish_reason": "stop"}  # fmt: skip


def tools_of(prompt: str) -> list[str]:
    return [t["name"] for t in json.loads(prompt)["tools"]]


def shelf_text(prompt: str) -> str:
    return next((t["description"] for t in json.loads(prompt)["tools"] if t["name"] == toolshelf.SELECT), "")


@pytest.fixture
def make(tmp_path, monkeypatch):
    calls = []

    def weather(args, ctx):
        calls.append(("get_weather", dict(args)))
        return "Lyon demain : 12 °C, pluie faible."

    monkeypatch.setitem(A.TOOLS, "get_weather", weather)
    monkeypatch.setitem(A.TOOLS, "find_places", lambda args, ctx: calls.append(("find_places", dict(args))) or "ok")

    def build(outputs, *, modules=(), active=True, extras=None, **cfg):
        decision = router.Decision(modules=list(modules), source="model") if active else None
        monkeypatch.setattr(router, "plan_turn", lambda *a, **k: router.Plan(decision))
        llm = Script(outputs)
        conf = Config(workspace=tmp_path, audit_file=None, allow_python=True, task_plan=False, **{"defer_tools": True, **cfg})
        return Agent(llm, Tok(), conf, extras=extras), llm, calls

    return build


# ------------------------------------------------------------------ the shelf itself


def test_one_line_is_the_first_sentence_cut_at_a_word():
    schema = {"function": {"description": "Make a spreadsheet file (xlsx) from columns and rows. Use it when…"}}
    assert toolshelf.one_line(schema) == "Make a spreadsheet file (xlsx) from columns and rows"
    long = {"function": {"description": "word " * 60}}
    line = toolshelf.one_line(long)
    assert len(line) <= toolshelf.LINE_CHARS + 1 and line.endswith("…") and "  " not in line


def test_nothing_waiting_keeps_the_block_of_before_byte_for_byte():
    shelf = toolshelf.Shelf()
    offered = [t for t in PRODUCT_TOOLS if t["function"]["name"] in BIRD_TOOL_NAMES]
    assert shelf.block(offered) is offered and not shelf and shelf.callable_names() == set()


def test_load_names_back_what_is_unknown_and_what_is_ready():
    shelf = toolshelf.Shelf.make(PRODUCT_TOOLS, set(BIRD_TOOL_NAMES), {"get_weather", "edit_chart"})
    assert shelf.rare == ["make_slides", "make_document", "make_sheet", "run_python"]
    assert shelf.dormant == ["get_weather"]  # an edit of the chart shown is never announced (NEVER)
    got, said = shelf.load(["Get-Weather", "meteo"])
    assert got == ["get_weather"] and "Loaded: get_weather" in said and "Not on the shelf: meteo" in said
    assert "Loadable: make_slides" in said
    got, said = shelf.load(["get_weather"])
    assert got == [] and "Already loaded: get_weather" in said
    assert shelf.load(None)[1].startswith("Nothing to load")
    restored = toolshelf.Shelf.restore(json.loads(json.dumps(shelf.state())))
    assert restored.waiting() == shelf.waiting() and restored.loaded == ["get_weather"]


def test_the_block_names_the_shelf_once_in_a_fixed_order():
    offered = [t for t in PRODUCT_TOOLS if t["function"]["name"] in BIRD_TOOL_NAMES]
    shelf = toolshelf.Shelf.make(PRODUCT_TOOLS, set(BIRD_TOOL_NAMES), {"find_places", "get_weather"},
                                 keep={"make_slides"})  # fmt: skip
    names = [t["function"]["name"] for t in shelf.block(offered)]
    assert names[-1] == toolshelf.SELECT and "make_slides" in names and "make_sheet" not in names
    text = shelf.schema()["function"]["description"]
    assert "- make_sheet: " in text and "Modules on demand: find_places, get_weather." in text
    assert len(json.dumps(shelf.block(offered))) < len(json.dumps(offered))  # fewer characters than before


# ------------------------------------------------------------------ in the agent loop


def test_off_by_default_the_trained_block_is_unchanged(make):
    agent, llm, _ = make(["Bonjour !"], defer_tools=False)
    agent.run("Explique la photosynthèse en deux phrases.", lang="fr")
    names = tools_of(llm.prompts[0])
    assert toolshelf.SELECT not in names and "make_sheet" in names and "run_python" in names


def test_a_turn_the_router_decided_shelves_the_rare_tools_and_names_the_modules(make):
    agent, llm, _ = make(["La photosynthèse transforme la lumière en énergie chimique."])
    run = agent.run("Explique la photosynthèse en deux phrases.", lang="fr")
    names = tools_of(llm.prompts[0])
    assert names[-1] == toolshelf.SELECT
    assert not {"make_slides", "make_document", "make_sheet", "run_python"} & set(names)
    assert {"web_search", "read_page", "draft_email"} <= set(names)
    assert "get_weather" in shelf_text(llm.prompts[0]) and "- make_sheet:" in shelf_text(llm.prompts[0])
    assert run.shelf["rare"] == 4 and run.shelf["loaded"] == [] and run.shelf["dormant"] > 10


def test_the_model_loads_a_module_the_router_missed_and_calls_it(make):
    agent, llm, calls = make([call("select_tools", names=["get_weather"]), call("get_weather", place="Lyon", day="demain"),
                              "Demain à Lyon : 12 °C et une pluie faible."])  # fmt: skip
    run = agent.run("Il me faut un parapluie demain à Lyon ?", lang="fr")
    assert "get_weather" not in tools_of(llm.prompts[0]) and "get_weather" in tools_of(llm.prompts[1])
    assert [s.tool for s in run.steps] == ["select_tools", "get_weather"]
    assert run.steps[0].info == {"loaded": ["get_weather"]} and not run.steps[1].error
    assert calls == [("get_weather", {"place": "Lyon", "day": "demain"})]
    assert run.shelf["loaded"] == ["get_weather"] and run.answer.startswith("Demain à Lyon")


def test_a_direct_call_of_a_module_on_the_shelf_loads_it(make):
    agent, llm, calls = make([call("get_weather", place="Lyon"), "12 °C à Lyon."])
    run = agent.run("Il me faut un parapluie à Lyon ?", lang="fr")
    assert calls and run.steps[0].tool == "get_weather" and not run.steps[0].error
    assert "get_weather" in tools_of(llm.prompts[1])


def test_the_router_veto_still_stops_a_known_false_trigger(make):
    agent, llm, calls = make([call("select_tools", names=["find_places"]), call("find_places", query="projet"),
                              "Le projet avance."])  # fmt: skip
    run = agent.run("Où en est le projet ?", lang="fr")
    assert calls == [] and [s.tool for s in run.steps] == ["select_tools"]
    assert "Not run: find_places does not fit this request" in llm.prompts[2]


def test_a_vetoed_module_is_never_announced(make):
    decision = router.Decision(source="model", meta={"vetoed": ["find_places"]})
    agent, llm, _ = make(["Le projet avance."])
    router.plan_turn = lambda *a, **k: router.Plan(decision)
    agent.run("Où en est le projet ?", lang="fr")
    text = shelf_text(llm.prompts[0])
    assert "find_places" not in text and "get_weather" in text


def test_the_router_office_and_code_choices_keep_their_tools_in_full(make):
    office = router.Call("office", {"kind": "sheet"})
    agent, llm, _ = make(["Voici."], modules=[office])
    agent.run("Fais un tableur des dépenses du mois.", lang="fr")
    names = tools_of(llm.prompts[0])
    assert "make_sheet" in names and "make_slides" not in names
    agent, llm, _ = make(["Voici."], modules=[router.Call("run_code", {})])
    agent.run("Calcule les 30 premiers nombres premiers avec Python.", lang="fr")
    assert "run_python" in tools_of(llm.prompts[0])


def test_without_the_router_the_trained_tools_stay_and_only_modules_wait(make):
    agent, llm, _ = make(["Voici."], active=False)
    agent.run("Explique la photosynthèse en deux phrases.", lang="fr")
    names = tools_of(llm.prompts[0])
    assert {"make_slides", "make_sheet", "run_python"} <= set(names)
    assert names[-1] == toolshelf.SELECT and "- make_sheet" not in shelf_text(llm.prompts[0])


def _mcp(n, read_only=True):
    return [ExtraTool(f"carnet_t{i}", {"type": "function", "function": {
        "name": f"carnet_t{i}", "description": f"Tool {i} of the notebook. Long details " + "x " * 80,
        "parameters": {"type": "object", "properties": {"q": {"type": "string"}}}}}, lambda a: "ok", read_only=read_only)
        for i in range(n)]  # fmt: skip


def test_a_studio_agent_with_many_connector_tools_shelves_them(make):
    agent, llm, _ = make(["Voici."], extras=_mcp(6))
    agent.run("Résume ma semaine.", lang="fr")
    names = tools_of(llm.prompts[0])
    assert not any(n.startswith("carnet_") for n in names) and "- carnet_t0: Tool 0 of the notebook" in shelf_text(llm.prompts[0])
    agent, llm, _ = make(["Voici."], extras=_mcp(3))
    agent.run("Résume ma semaine.", lang="fr")
    assert sum(n.startswith("carnet_") for n in tools_of(llm.prompts[0])) == 3


def test_a_paused_run_resumes_with_the_same_shelf(make):
    tools = _mcp(6, read_only=False)  # a connector's write tool: asked before each call
    agent, llm, _ = make([call("select_tools", names=["carnet_t1"]), call("carnet_t1", q="x"), "Fait."], extras=tools)
    agent.confirm = lambda name, args: A.PAUSE
    run = agent.run("Ajoute une note : rappeler Paul.", lang="fr")
    assert run.stop_reason == "confirm" and run.state["shelf"]["loaded"] == ["carnet_t1"]
    again = agent.run(resume=run.state, decision=False)
    assert again.stop_reason == "answer" and "carnet_t1" in tools_of(llm.prompts[-1])
    assert "carnet_t2" not in tools_of(llm.prompts[-1])
