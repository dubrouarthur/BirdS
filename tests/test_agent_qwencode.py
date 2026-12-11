"""The agent loop the Qwen Code way (docs/measures/agent-vs-qwencode-2026-12-11.md): the harness never pushes the
model to produce after an honest give-up, one failure contract, outcomes reported faithfully, tools that say what
they do. A scripted model plays Bird 35B; the tools that would go online are stubbed."""

from __future__ import annotations

import json

import pytest

from birds.harness import agentfirst, guard
from birds.harness.agent import TOOLS, Agent, Hooks, Step
from birds.harness.config import Config
from birds.harness.tools.web import UNAVAILABLE


def call(tool: str, **args) -> str:
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v)}\n</parameter>\n"
                     for k, v in args.items())  # fmt: skip
    return f"<tool_call>\n<function={tool}>\n{params}</function>\n</tool_call>"


class Scripted:
    def __init__(self, texts):
        self.texts, self.prompts = list(texts), []

    def generate(self, prompt, max_tokens, stop=None, **kw):
        self.prompts.append(json.loads(prompt))
        text = self.texts.pop(0) if self.texts else "Fini."
        return {"text": text, "completion_tokens": 20, "prompt_tokens": 100, "finish_reason": "stop"}


class Tok:
    def __init__(self):
        self.offered = []

    def apply_chat_template(self, msgs, tools=None, add_generation_prompt=True, tokenize=False, **kw):
        self.offered.append(tools or [])
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []],
                           "messages": [{"role": m["role"], "content": m.get("content")} for m in msgs]},
                          ensure_ascii=False)  # fmt: skip


@pytest.fixture(autouse=True)
def _arm(monkeypatch):
    monkeypatch.delenv("BIRD_AGENT_FIRST", raising=False)
    monkeypatch.delenv("BIRD_AGENT_DEFER", raising=False)


@pytest.fixture
def offline(monkeypatch):
    """The measuring session of 11/12/2026: every source of facts is unreachable."""

    def unreachable(args, ctx):
        raise guard.ToolError("the service could not be reached (ConnectError)")

    def search_down(args, ctx):
        ctx.step_info = {"backend": "chain", "label": "X", "code": "search_unavailable"}
        raise guard.ToolError(UNAVAILABLE)

    for name in ("lookup_entity", "get_statistics", "read_page", "find_commune"):
        monkeypatch.setitem(TOOLS, name, unreachable)
    monkeypatch.setitem(TOOLS, "web_search", search_down)


def agent_for(texts, tmp_path):
    cfg = Config(workspace=tmp_path, audit_file=None, agent_first=True)
    llm, tok = Scripted(texts), Tok()
    agent = Agent(llm, tok, cfg, confirm=lambda tool, args: True, search=object(), hooks=Hooks())
    return agent, llm, tok


HONEST = ("Aucune de mes sources n'a répondu (Wikipédia, la recherche web, la statistique officielle) : je ne peux "
          "pas donner de chiffres vérifiés sur Saint-Cloud.")


def test_an_honest_give_up_after_every_source_is_down_stands(offline, tmp_path):
    """J3 bis, before: the give-up was sent back with « make_document » listed as « not tried yet », and the model
    then wrote « 47 221 habitants (2022, INSEE) » into a document. After: three sources down, the honest answer
    stands, no note is sent, no document is made."""
    texts = [call("lookup_entity", name="Saint-Cloud"),
             call("web_search", query="Saint-Cloud population"),
             call("get_statistics", indicator="population", places="Saint-Cloud"),
             HONEST, call("make_document", title="Saint-Cloud", sections=[{"heading": "Population",
                                                                          "content": "47 221 habitants"}])]  # fmt: skip
    agent, llm, _ = agent_for(texts, tmp_path)
    run = agent.run("Crée un document sur Saint-Cloud avec un graphique de population.", lang="fr")
    assert run.stop_reason == "answer" and run.answer.startswith("Aucune de mes sources")
    assert not [n for n in run.notes if n.startswith("agentfirst:giveup")]
    assert len(llm.prompts) == 4 and not run.files
    assert agentfirst.outages(run.steps) == {"lookup_entity", "web_search", "get_statistics"}


def test_the_give_up_guard_never_offers_a_deliverable_tool():
    """make_document, make_slides, make_sheet, create_in_canvas… write what the model holds: never « not tried »."""
    steps = [Step(0, "web_search", {}, error="HTTP 429")]
    available = {"make_document", "make_sheet", "create_in_canvas", "get_statistics", "lookup_entity", "write_file"}
    names = agentfirst.untried(steps, available, ["make_document", "make_sheet", "get_statistics"])
    assert names == ["get_statistics", "lookup_entity"]
    assert not set(names) & agentfirst.PRODUCERS


def test_one_source_down_is_still_sent_back_with_the_others():
    """The production case of 10/12/2026 (a web search refused, the statistics one call away) keeps its guard."""
    steps = [Step(0, "web_search", {}, error=UNAVAILABLE, info={"code": "search_unavailable"})]
    assert agentfirst.should_send_back("Je ne peux pas remplir le tableau.", "tableau PIB", steps)
    steps += [Step(1, "lookup_entity", {}, error="x", info={"code": "tool_unreachable"}),
              Step(2, "get_statistics", {}, error="x", info={"code": "tool_timeout"})]  # fmt: skip
    assert not agentfirst.should_send_back("Je ne peux pas remplir le tableau.", "tableau PIB", steps)


def test_the_give_up_note_keeps_the_honest_answer():
    note = agentfirst.giveup_note(["get_statistics"], "fr")
    assert "pas encore été essayés" in note and "réponse honnête" in note and "source" in note
    assert "honest answer stands" in agentfirst.giveup_note(["get_statistics"], "en")


def test_the_web_search_failure_is_the_one_contract_in_agent_mode(offline, tmp_path):
    """Before: « Answer without searching from what you know » (the 4B's text) reached the 35B, next to « N'invente
    aucune donnée » from the other tools. After: one contract, factual, nothing from memory."""
    agent, llm, _ = agent_for([call("web_search", query="prix timbre lettre verte"), "Je n'ai pas pu vérifier."],
                              tmp_path)  # fmt: skip
    agent.run("Quel est le prix du timbre lettre verte ?", lang="fr")
    seen = llm.prompts[1]["messages"][-1]["content"]
    assert "from what you know" not in seen and "La recherche web" in seen and "N'invente aucune donnée" in seen


def test_the_4b_keeps_its_trained_search_failure(offline, tmp_path):
    cfg = Config(workspace=tmp_path, audit_file=None, agent_first=False)
    llm = Scripted([call("web_search", query="prix timbre"), "Je n'ai pas pu vérifier."])
    Agent(llm, Tok(), cfg, confirm=lambda t, a: True, search=object(), hooks=Hooks()).run("prix du timbre ?",
                                                                                           lang="fr")  # fmt: skip
    assert UNAVAILABLE in llm.prompts[1]["messages"][-1]["content"]


def test_the_method_says_verify_then_report_faithfully():
    for lg in ("fr", "en"):
        assert agentfirst.REPORT[lg] in agentfirst.METHOD[lg]
    fr = agentfirst.METHOD["fr"]
    assert "Rapporte fidèlement" in fr and "aucune promesse d'action après ta réponse" in fr
    assert "=SUM(B2:B6)" in fr and "Report outcomes faithfully" in agentfirst.METHOD["en"]


def test_make_sheet_says_a_formula_cell_is_a_real_formula(tmp_path):
    """J5, before: « avec des formules pour les totaux » for a sheet of values only. The agent's make_sheet now says
    how a formula is written and that its result counts them."""
    agent, llm, tok = agent_for(["Voici."], tmp_path)
    agent.run("Crée un tableau de budget mensuel avec des formules pour les totaux.", lang="fr")
    sheet = next(t for t in tok.offered[0] if t["function"]["name"] == "make_sheet")
    assert "=SUM(B2:B6)" in sheet["function"]["description"] and "row 2" in sheet["function"]["description"]
