"""« L'agent a la main » (birds/harness/agentfirst.py): for Bird 35B a chat turn is one agent loop. The model gets the
tool catalogue, keeps its own to-do list, loads more tools by search, tries another tool after a failure, and can be
steered mid-run; the rule parsers only hint. A scripted model plays the 35B; the tools that would go online are
stubbed (their real code is covered by their own tests)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from birds.canvas import work as workmod
from birds.harness import agentfirst, guard
from birds.harness.agent import TOOLS, Agent, Hooks
from birds.harness.config import Config
from birds.harness.models import BIRD_35B_FAST, BIRD_S_4B, LOOSE, Autonomy

PIB = "crée un tableau du PIB de la France vs le PIB du Japon sur les 10 dernières années"


def call(tool: str, **args) -> str:
    params = "".join(f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v)}\n</parameter>\n"
                     for k, v in args.items())  # fmt: skip
    return f"<tool_call>\n<function={tool}>\n{params}</function>\n</tool_call>"


class Scripted:
    """Answers each generation with the next scripted text and records what it was offered."""

    def __init__(self, texts):
        self.texts, self.prompts = list(texts), []

    def generate(self, prompt, max_tokens, stop=None, **kw):
        self.prompts.append(json.loads(prompt))
        text = self.texts.pop(0) if self.texts else "Fini."
        return {"text": text, "completion_tokens": 20, "prompt_tokens": 100, "finish_reason": "stop"}


class Tok:
    def apply_chat_template(self, msgs, tools=None, add_generation_prompt=True, tokenize=False, **kw):
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []],
                           "messages": [{"role": m["role"], "content": m.get("content")} for m in msgs]},
                          ensure_ascii=False)  # fmt: skip


@pytest.fixture(autouse=True)
def _arm(monkeypatch):
    monkeypatch.delenv("BIRD_AGENT_FIRST", raising=False)
    monkeypatch.delenv("BIRD_AGENT_DEFER", raising=False)


@pytest.fixture
def stubs(monkeypatch):
    """The web refuses (HTTP 429, the production failure); the official statistics answer."""
    calls = []

    def web_search(args, ctx):
        calls.append(("web_search", args))
        raise guard.ToolError("Search unavailable (HTTP 429). Answer without search.")

    def get_statistics(args, ctx):
        calls.append(("get_statistics", args))
        ctx.step_info = {"chart": "c1"}
        ctx.charts.append({"id": "c1", "type": "line", "title": "PIB", "columns": ["Année", "France", "Japon"],
                           "rows": [["2015", "2,4", "4,4"], ["2024", "3,1", "4,0"]]})  # fmt: skip
        return "PIB (World Bank, CC BY 4.0), billions USD: 2015 France 2438, Japan 4445; 2024 France 3130, Japan 4026."

    monkeypatch.setitem(TOOLS, "web_search", web_search)
    monkeypatch.setitem(TOOLS, "get_statistics", get_statistics)
    return calls


def agent_for(texts, tmp_path, *, hooks=None, **cfg_kw):
    cfg = Config(workspace=tmp_path, audit_file=None, agent_first=True, **cfg_kw)
    llm = Scripted(texts)
    agent = Agent(llm, Tok(), cfg, confirm=lambda tool, args: True, search=object(), hooks=hooks or Hooks())
    return agent, llm


def test_the_profiles_and_the_switch():
    assert LOOSE.agent_first is True and Autonomy().agent_first is False
    assert BIRD_35B_FAST.config()["agent_first"] is True and BIRD_S_4B.config()["agent_first"] is False
    cfg = Config(workspace=Path("."), audit_file=None)
    assert not agentfirst.enabled(cfg)
    cfg.agent_first = True
    assert agentfirst.enabled(cfg)
    cfg.canvas_sink = object()  # the canvas's own generations never run the chat's agent loop
    assert not agentfirst.enabled(cfg)


def test_the_switch_forces_an_arm(monkeypatch):
    cfg = Config(workspace=Path("."), audit_file=None, agent_first=True)
    monkeypatch.setenv("BIRD_AGENT_FIRST", "0")
    assert not agentfirst.enabled(cfg)
    monkeypatch.setenv("BIRD_AGENT_FIRST", "1")
    assert agentfirst.enabled(Config(workspace=Path("."), audit_file=None))


def test_the_pib_table_tries_the_statistics_after_the_web_fails(stubs, tmp_path):
    """The production failure of 10/12/2026: « tableau » no longer hides get_statistics, nothing is called before
    the model, and a give-up while the statistics were never tried goes back to the model with them named."""
    plans = []
    texts = [
        call("todo_write", todos=[{"text": "Trouver le PIB des deux pays", "status": "in_progress"},
                                  {"text": "Faire le tableau", "status": "pending"}]),
        call("web_search", query="PIB France Japon 10 ans"),
        "Je ne peux pas remplir le tableau : la recherche web est indisponible.",
        call("get_statistics", indicator="PIB", places="France, Japon", since="2015"),
        call("todo_write", todos=[{"text": "Trouver le PIB des deux pays", "status": "done"},
                                  {"text": "Faire le tableau", "status": "done"}]),
        "| Année | France | Japon |\n|---|---|---|\n| 2015 | 2 438 | 4 445 |\n| 2024 | 3 130 | 4 026 |\n\n"
        "Source : Banque mondiale.",
    ]  # fmt: skip
    agent, llm = agent_for(texts, tmp_path, hooks=Hooks(on_plan=plans.append))
    run = agent.run(PIB, lang="fr")
    assert run.stop_reason == "answer" and "| 2015 |" in run.answer
    assert [s.tool for s in run.steps] == ["todo_write", "web_search", "get_statistics", "todo_write"]
    assert not any((s.info or {}).get("auto") for s in run.steps)  # every call is the model's own
    first = llm.prompts[0]
    assert "get_statistics" in first["tools"] and "web_search" in first["tools"]
    assert "todo_write" in first["tools"] and "list_environment" in first["tools"]
    assert agentfirst.METHOD["fr"][:40] in first["messages"][0]["content"]
    sent_back = llm.prompts[3]["messages"][-1]["content"]
    assert "get_statistics" in sent_back and "pas encore été essayés" in sent_back
    assert [n for n in run.notes if n.startswith("agentfirst:giveup")]
    assert plans and plans[-1]["source"] == "model" and plans[-1]["done"] == 2
    assert run.plan and run.plan["final"] and run.plan["total"] == 2
    assert run.charts and run.charts[0]["id"] == "c1"  # the module comes from the tool's result
    assert not any(m.get("role") == "router" for m in run.usage) and not run.router


def test_small_talk_calls_no_tool(stubs, tmp_path):
    agent, llm = agent_for(["Bonjour ! Très bien, merci. Que puis-je faire pour vous ?"], tmp_path)
    run = agent.run("Bonjour, ça va ?", lang="fr")
    assert run.stop_reason == "answer" and not run.steps and len(llm.prompts) == 1


def test_the_give_up_guard_lets_a_true_impossibility_through(stubs, tmp_path):
    """Sent back at most GIVEUP_ROUNDS times, and only while tools were never tried: then the answer stands."""
    gave_up = "Je ne peux pas trouver cette information."
    texts = [gave_up] * (agentfirst.GIVEUP_ROUNDS + 1)
    agent, llm = agent_for(texts, tmp_path)
    run = agent.run("quel est le chiffre secret de mon voisin ?", lang="fr")
    assert run.stop_reason == "answer" and len(llm.prompts) == agentfirst.GIVEUP_ROUNDS + 1


def test_tools_past_the_core_are_loaded_by_search(stubs, tmp_path, monkeypatch):
    monkeypatch.setenv("BIRD_AGENT_DEFER", "1")
    seen = []
    monkeypatch.setitem(TOOLS, "find_company", lambda args, ctx: seen.append(args) or "Michelin, SIREN 855200887.")
    texts = [call("search_tools", query="entreprise SIREN"), call("find_company", name="Michelin"),
             "Michelin : SIREN 855200887."]  # fmt: skip
    agent, llm = agent_for(texts, tmp_path)
    run = agent.run("donne-moi la fiche de l'entreprise Michelin", lang="fr")
    first, second = llm.prompts[0]["tools"], llm.prompts[1]["tools"]
    assert "find_company" not in first and "search_tools" in first and "get_statistics" in first
    assert "find_company" in second  # loaded: offered from the next generation on
    assert seen and run.stop_reason == "answer"


def test_a_deferred_tool_called_by_name_is_never_refused(stubs, tmp_path, monkeypatch):
    monkeypatch.setenv("BIRD_AGENT_DEFER", "1")
    monkeypatch.setitem(TOOLS, "find_company", lambda args, ctx: "Michelin, SIREN 855200887.")
    agent, _ = agent_for([call("find_company", name="Michelin"), "Michelin : SIREN 855200887."], tmp_path)
    run = agent.run("fiche Michelin", lang="fr")
    assert run.steps[0].tool == "find_company" and not run.steps[0].error


def test_write_then_edit_a_file_by_exact_replacement(stubs, tmp_path):
    texts = [call("write_file", name="notes.md", content="# Notes\n\nBonjour Paul.\n"),
             call("edit_file", path="bird_out/notes.md", old="Bonjour Paul.", new="Bonjour Léa."),
             call("edit_file", path="bird_out/notes.md", old="absent", new="x"),
             "C'est fait : notes.md dit maintenant « Bonjour Léa »."]  # fmt: skip
    agent, llm = agent_for(texts, tmp_path)
    run = agent.run("écris une note pour Paul puis remplace Paul par Léa", lang="fr")
    assert (tmp_path / "bird_out" / "notes.md").read_text(encoding="utf-8") == "# Notes\n\nBonjour Léa.\n"
    assert run.files == ["bird_out/notes.md"]
    assert run.steps[2].error and "not found" in run.steps[2].error  # a miss says so, nothing is changed


def test_a_file_outside_the_text_formats_is_refused(stubs, tmp_path):
    agent, _ = agent_for([call("write_file", name="x.exe", content="MZ"), "Non."], tmp_path)
    run = agent.run("écris un exe", lang="fr")
    assert run.steps[0].error and not (tmp_path / "bird_out" / "x.exe").exists()


def test_environment_lists_the_conversation(stubs, tmp_path):
    (tmp_path / "facture.pdf").write_bytes(b"%PDF-1.4")
    agent, llm = agent_for([call("list_environment"), "Vous avez joint facture.pdf."], tmp_path)
    agent._canvas_ok = True
    run = agent.run("qu'est-ce que j'ai sous la main ?", lang="fr")
    told = llm.prompts[1]["messages"][-1]["content"]
    assert '"facture.pdf"' in told and "Canvas: available" in told and run.stop_reason == "answer"


def test_create_in_canvas_hands_the_turn_to_the_canvas(stubs, tmp_path):
    agent, llm = agent_for([call("create_in_canvas", kind="deck", request="5 diapos sur l'énergie solaire"),
                            "ne doit jamais être lu"], tmp_path)  # fmt: skip
    agent._canvas_ok = True
    run = agent.run("fais une présentation de 5 diapos sur l'énergie solaire", lang="fr")
    assert run.stop_reason == "canvas" and run.answer == ""
    assert run.canvas_ask == {"kind": "deck", "request": "5 diapos sur l'énergie solaire"}
    assert len(llm.prompts) == 1


def test_create_in_canvas_is_offered_only_where_there_is_a_canvas(stubs, tmp_path):
    agent, llm = agent_for(["Voici."], tmp_path)
    agent.run("bonjour", lang="fr")
    assert "create_in_canvas" not in llm.prompts[0]["tools"]


def test_the_person_steers_between_two_steps(stubs, tmp_path):
    seen_events = []
    box = workmod.SteerBox()
    texts = [call("get_statistics", indicator="PIB", places="France"), "Voici le PIB de l'Allemagne aussi."]
    agent, llm = agent_for(texts, tmp_path)
    agent._steer_box, agent._steer_emit = box, seen_events.append
    box.put({"id": "q1", "text": "ajoute aussi l'Allemagne"})
    agent.run("PIB de la France", lang="fr")
    asked = llm.prompts[0]["messages"]
    assert asked[-1] == {"role": "user", "content": "ajoute aussi l'Allemagne"}
    assert seen_events == [{"type": "work_steer_seen", "ids": ["q1"]}]


def test_hint_names_a_tool_and_never_calls_it(stubs, tmp_path):
    agent, llm = agent_for(["Il fera beau."], tmp_path)
    run = agent.run("quel temps fera-t-il à Lyon demain ?", lang="fr")
    assert "get_weather" in llm.prompts[0]["messages"][-1]["content"]
    assert not run.steps  # a hint: the model decided to answer without the tool


def test_the_4b_keeps_its_rule_path(stubs, tmp_path):
    cfg = Config(workspace=tmp_path, audit_file=None)  # agent_first off: the 4B's default profile
    llm = Scripted(["Bonjour !"])
    Agent(llm, Tok(), cfg, confirm=lambda t, a: True, search=object()).run("Bonjour", lang="fr")
    assert "todo_write" not in llm.prompts[0]["tools"]
    assert agentfirst.METHOD["fr"][:40] not in llm.prompts[0]["messages"][0]["content"]


def test_an_empty_generation_after_a_result_goes_on(stubs, tmp_path):
    """Live 10/12/2026: after a tool result the reasoning ended with neither text nor call, and the turn fell to the
    tool-less salvage. The model is asked once to go on."""
    texts = [call("get_statistics", indicator="PIB", places="France", since="2015"), "",
             "Le PIB de la France est passé de 2 438 à 3 130 milliards USD (Banque mondiale)."]  # fmt: skip
    agent, llm = agent_for(texts, tmp_path)
    run = agent.run("PIB de la France depuis 2015", lang="fr")
    assert run.stop_reason == "answer" and "3 130" in run.answer and not run.salvaged
    assert llm.prompts[2]["messages"][-1]["content"] == agentfirst.GO_ON["fr"]


def test_a_failed_tool_tells_the_model_to_try_another(stubs, tmp_path, monkeypatch):
    """A provider outage: the 4B reads « dis-le en une ou deux phrases »; the 35B agent reads « try another tool »."""

    def down(args, ctx):
        raise guard.ToolError("HTTP 503 Service Unavailable")

    monkeypatch.setitem(TOOLS, "get_statistics", down)
    texts = [call("get_statistics", indicator="PIB", places="France"), "Rien trouvé."]
    agent, llm = agent_for(texts, tmp_path)
    agent.run("PIB de la France", lang="fr")
    seen = llm.prompts[1]["messages"][-1]["content"]
    assert "essaie-le" in seen and "N'invente" in seen and "une ou deux phrases" not in seen
