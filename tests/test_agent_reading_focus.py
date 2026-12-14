"""A simple file read keeps every tool and parameter but defers the three writer manuals."""

import json
from pathlib import Path

import pytest

from birds.canvas.work import SteerBox
from birds.harness import deckcode, doccode
from birds.harness.agent import Agent
from birds.harness.config import Config
from birds.harness.models import BIRD_35B_FAST
from tests.test_agent_first import Scripted, call


class Catalogue:
    def apply_chat_template(self, msgs, tools=None, **kw):
        return json.dumps({"messages": msgs, "tools": tools}, ensure_ascii=False)


@pytest.fixture
def reading(tmp_path, monkeypatch):
    monkeypatch.delenv("BIRD_AGENT_FIRST", raising=False)
    monkeypatch.delenv("BIRD_AGENT_DEFER", raising=False)
    pdf = Path(__file__).parent / "fixtures/knowledge/rapport-annuel-2025.pdf"
    (tmp_path / "source.pdf").write_bytes(pdf.read_bytes())

    def prepare(*replies):
        cfg = Config(workspace=tmp_path, audit_file=None, runner_url="http://runner.test", runner_token="fixture",
                     **BIRD_35B_FAST.config())
        llm = Scripted([*replies, "Voici la synthèse."])
        agent = Agent(llm, Catalogue(), cfg, search=object())
        agent._canvas_ok = True
        return agent, llm

    return prepare


WRITERS = {t["function"]["name"]: t["function"] for t in
           (deckcode.schema(), doccode.schema("docx"), doccode.schema("xlsx"))}


def writers(prompt):
    return {t["function"]["name"]: t["function"] for t in prompt["tools"] if t["function"]["name"] in WRITERS}


@pytest.mark.parametrize("request_text", [
    "Résume ce document PDF", "Peux-tu me résumer le document joint ?", "Summarize this PDF in 5 points.",
])
def test_real_read_keeps_tools_parameters_and_stable_prefix(reading, request_text):
    agent, llm = reading(call("read_file", path="source.pdf"))
    run = agent.run(request_text + "\n[source.pdf]", request_text=request_text, attached=True)
    assert run.steps[0].tool == "read_file" and not run.steps[0].error
    before, after = llm.prompts[:2]
    assert before["tools"] == after["tools"]
    assert "2025" in after["messages"][-1]["content"]
    assert set(writers(before)) == set(WRITERS)
    for name, tool in writers(before).items():
        assert {**tool, "description": WRITERS[name]["description"]} == WRITERS[name]
        assert f"search_tools(query='{name}')" in tool["description"]
    other, normal = reading()
    other.run("Résume ce document PDF et crée un classeur Excel.", attached=True)
    full = normal.prompts[0]["tools"]
    assert [{**t, "function": WRITERS.get(t["function"]["name"], t["function"])} for t in before["tools"]] == full
    assert len(json.dumps(full, ensure_ascii=False)) - len(json.dumps(before["tools"], ensure_ascii=False)) > 18_000


@pytest.mark.parametrize("action", [
    call("search_tools", query="make_word"), call("read_file", path="absent.pdf"), call("calculate", question="2+2"),
])
def test_search_failure_or_unexpected_step_restores_original_guides(reading, action):
    agent, llm = reading(action)
    agent.run("Lis ce PDF", attached=True)
    assert writers(llm.prompts[0]) != WRITERS
    assert writers(llm.prompts[1]) == WRITERS
    if "search_tools" in action:
        assert "Use make_word" in llm.prompts[1]["messages"][-1]["content"]


@pytest.mark.parametrize("case", ["missing", "office", "more_files", "history", "steered", "no_search", "translation"])
def test_ambiguous_or_unrelated_requests_keep_the_original_catalogue(reading, tmp_path, monkeypatch, case):
    agent, llm = reading()
    if case == "more_files":
        (tmp_path / "second.txt").write_text("Notes")
    if case == "no_search":
        monkeypatch.setenv("BIRD_AGENT_DEFER", "0")
    if case == "steered":
        agent._steer_box = SteerBox()
        agent._steer_box.put({"id": "q1", "text": "Prépare plutôt un diaporama."})
    history = [{"role": "user", "content": "Fais une présentation."}] if case == "history" else None
    text = {"office": "Résume ce PDF dans un document Word.", "translation": "Traduis ce PDF en anglais."}
    agent.run(text.get(case, "Résume ce PDF"), attached=case != "missing", history=history)
    assert writers(llm.prompts[0]) == WRITERS
