"""Scripted tool-loop scenarios (a fake model, no network): the fixed set of lot A (docs/measures/
unsloth2-A-boucle-outils-fiable-et-visible-2026-12-10.md).

Shared by ``tests/test_tool_loop_guard.py`` and the before/after measure: each scenario returns plain counts, so the
same file runs on the code before and after the change. Nothing here depends on the new guard's API.
"""

from __future__ import annotations

import json

import httpx

from birds.harness import Agent, Config, FakeClient
from birds.harness.extras import ExtraTool
from birds.harness.tools import StaticBackend

DUP = "already called with these exact arguments"


class Tok:
    def apply_chat_template(self, messages, tools=None, enable_thinking=False, tokenize=False,
                            add_generation_prompt=False):  # fmt: skip
        return json.dumps({"tools": [t["function"]["name"] for t in tools or []], "messages": messages},
                          ensure_ascii=False)  # fmt: skip


def call(name, **args):
    params = "".join(
        f"<parameter={k}>\n{v if isinstance(v, str) else json.dumps(v)}\n</parameter>\n" for k, v in args.items()
    )
    return f"<tool_call>\n<function={name}>\n{params}</function>\n</tool_call>"


def _schema(name: str, props: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": name.replace("_", " "),
            "parameters": {"type": "object", "properties": props, "required": required}}}  # fmt: skip


def project(tmp_path):
    """A small code project in the workspace: read, edit (a search/replace), run the tests (passes when fixed)."""
    root = tmp_path

    def run_read(args):
        return (root / args["path"]).read_text()

    def run_edit(args):
        p = root / args["path"]
        text = p.read_text()
        if args["search"] not in text:
            raise ValueError("search text not found")
        p.write_text(text.replace(args["search"], args["replace"], 1))
        return f"{args['path']} changed"

    def run_run(args):
        src = (root / "calc.py").read_text()
        return "1 passed" if "a + b" in src else "1 failed: add(2, 2) == 0"

    s = {"type": "string"}
    return [
        ExtraTool("project_read", _schema("project_read", {"path": s}, ["path"]), run_read, read_only=True),
        ExtraTool("project_edit", _schema("project_edit", {"path": s, "search": s, "replace": s},
                  ["path", "search", "replace"]), run_edit, read_only=True),  # fmt: skip
        ExtraTool("project_run", _schema("project_run", {"command": s}, ["command"]), run_run, read_only=True),
    ]


class FlakySearch(StaticBackend):
    """The search provider is down on its first call (a timeout), then answers."""

    def __init__(self):
        super().__init__([{"title": "Key rate", "url": "https://news.test/rates", "snippet": "The rate moved."}])
        self.calls = 0

    def search(self, query, n, lang=None):
        self.calls += 1
        if self.calls == 1:
            raise httpx.ReadTimeout("search timed out")
        return super().search(query, n, lang)


def _transport(state):
    def handler(req: httpx.Request) -> httpx.Response:
        state["pages"] = state.get("pages", 0) + 1
        if state["pages"] == 1:
            raise httpx.ReadTimeout("timed out")
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"},
                              content=b"<html><body><article><h1>Rates</h1><p>The key rate is 2.5 %.</p>"
                                      b"</article></body></html>")  # fmt: skip

    return httpx.MockTransport(handler)


def _agent(tmp_path, outputs, *, search=None, http_state=None, extras=None, **cfg):
    config = Config(workspace=tmp_path, **cfg)
    llm = FakeClient(outputs)
    http = httpx.Client(transport=_transport(http_state if http_state is not None else {}))
    agent = Agent(llm, Tok(), config, confirm=lambda tool, args: True, http=http,
                  search=search or StaticBackend([{"title": "t", "url": "https://news.test/a", "snippet": "s"}]),
                  extras=extras)  # fmt: skip
    return agent, llm


def _tool_messages(llm) -> list[str]:
    last = json.loads(llm.prompts[-1])["messages"]
    return [str(m.get("content") or "") for m in last if m.get("role") == "tool"]


def _count(run, llm) -> dict:
    tools = _tool_messages(llm)
    return {
        "steps": [s.tool for s in run.steps],
        "ran": len(run.steps),
        "refused": sum(DUP in t for t in tools),
        "stop": run.stop_reason,
    }


# ------------------------------------------------------------------ the 10 scenarios
# each: (name, kind, function(tmp_path) -> counts). kind « legit »: every call should run (a refusal is wrong);
# « dup »: the repeated call must not run a second time


def s_test_edit_test(tmp_path):
    (tmp_path / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    outs = [call("project_run", command="pytest -q"),
            call("project_edit", path="calc.py", search="a - b", replace="a + b"),
            call("project_run", command="pytest -q"), "Les tests passent."]  # fmt: skip
    agent, llm = _agent(tmp_path, outs, extras=project(tmp_path))
    run = agent.run("Corrige calc.py et relance les tests")
    return {**_count(run, llm), "expected": 3}


def s_two_cycles(tmp_path):
    (tmp_path / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    outs = [call("project_run", command="pytest -q"),
            call("project_edit", path="calc.py", search="a - b", replace="a * b"),
            call("project_run", command="pytest -q"),
            call("project_edit", path="calc.py", search="a * b", replace="a + b"),
            call("project_run", command="pytest -q"), "Corrigé."]  # fmt: skip
    agent, llm = _agent(tmp_path, outs, extras=project(tmp_path), max_steps=8)
    run = agent.run("Fais passer les tests de calc.py")
    return {**_count(run, llm), "expected": 5}


def s_reread_rewritten(tmp_path):
    (tmp_path / "notes.txt").write_text("Version 1 du texte.\n")
    outs = [call("read_file", path="notes.txt"),
            call("project_edit", path="notes.txt", search="Version 1", replace="Version 2"),
            call("read_file", path="notes.txt"), "Le fichier dit maintenant « Version 2 »."]  # fmt: skip
    agent, llm = _agent(tmp_path, outs, extras=project(tmp_path))
    run = agent.run("Lis notes.txt, passe-le en version 2 et relis-le")
    return {**_count(run, llm), "expected": 3}


def s_search_after_outage(tmp_path):
    outs = [call("web_search", query="taux directeur BCE"), call("web_search", query="taux directeur BCE"),
            "Le taux directeur est de 2,5 %."]  # fmt: skip
    search = FlakySearch()
    agent, llm = _agent(tmp_path, outs, search=search)
    run = agent.run("Quel est le taux directeur de la BCE aujourd'hui ?")
    return {**_count(run, llm), "expected": 2}


def s_page_after_timeout(tmp_path):
    outs = [call("read_page", url="https://news.test/rates"), call("read_page", url="https://news.test/rates"),
            "Le taux est de 2,5 %."]  # fmt: skip
    agent, llm = _agent(tmp_path, outs, http_state={})
    run = agent.run("Lis https://news.test/rates et donne le taux")
    return {**_count(run, llm), "expected": 2}


def s_case_differs(tmp_path):
    outs = [call("run_python", code='print("A")'), call("run_python", code='print("a")'), "A puis a."]
    agent, llm = _agent(tmp_path, outs, allow_python=True)
    run = agent.run("Affiche A en majuscule puis en minuscule avec Python")
    return {**_count(run, llm), "expected": 2}


def s_indent_differs(tmp_path):
    one = "total = 0\nfor i in range(3):\n    total += i\n    print(total)"
    two = "total = 0\nfor i in range(3):\n    total += i\nprint(total)"
    outs = [call("run_python", code=one), call("run_python", code=two), "0 1 3, puis 3."]
    agent, llm = _agent(tmp_path, outs, allow_python=True)
    run = agent.run("Montre la somme pas à pas puis seulement le total, en Python")
    return {**_count(run, llm), "expected": 2}


def s_mixed_batch(tmp_path):
    (tmp_path / "a.txt").write_text("alpha\n")
    (tmp_path / "b.txt").write_text("beta\n")
    outs = [call("read_file", path="a.txt"),
            call("read_file", path="a.txt") + call("read_file", path="b.txt"),
            "a.txt dit alpha, b.txt dit beta."]  # fmt: skip
    agent, llm = _agent(tmp_path, outs)
    run = agent.run("Lis a.txt puis b.txt")
    # b.txt must run; the repeated a.txt is the only call to refuse
    return {**_count(run, llm), "expected": 2}


def s_true_dup_read(tmp_path):
    (tmp_path / "a.txt").write_text("alpha\n")
    outs = [call("read_file", path="a.txt"), call("read_file", path="a.txt"), call("read_file", path="a.txt"),
            "a.txt dit alpha."]  # fmt: skip
    agent, llm = _agent(tmp_path, outs)
    run = agent.run("Lis a.txt")
    return {**_count(run, llm), "expected": 1}


def s_true_dup_python(tmp_path):
    outs = [call("run_python", code="print(6*7)"), call("run_python", code="print(6*7)"),
            call("run_python", code="print(6*7)"), "42"]  # fmt: skip
    agent, llm = _agent(tmp_path, outs, allow_python=True)
    run = agent.run("Calcule 6*7 en Python")
    return {**_count(run, llm), "expected": 1}


SCENARIOS = [
    ("test_edit_test", "legit", s_test_edit_test),
    ("two_cycles", "legit", s_two_cycles),
    ("reread_rewritten", "legit", s_reread_rewritten),
    ("search_after_outage", "legit", s_search_after_outage),
    ("page_after_timeout", "legit", s_page_after_timeout),
    ("case_differs", "legit", s_case_differs),
    ("indent_differs", "legit", s_indent_differs),
    ("mixed_batch", "legit", s_mixed_batch),
    ("true_dup_read", "dup", s_true_dup_read),
    ("true_dup_python", "dup", s_true_dup_python),
]


# ------------------------------------------------------------------ calls over the per-step cap


def over_cap(tmp_path, cap: int, n: int) -> dict:
    """One generation writes ``n`` file reads with a cap of ``cap``: how many got no tool result at all."""
    names = [f"note{i}.txt" for i in range(1, n + 1)]
    for i, name in enumerate(names, 1):
        (tmp_path / name).write_text(f"Note {i}: {i * 7} euros.\n")
    outs = ["".join(call("read_file", path=name) for name in names), "Voici les montants."]
    agent, llm = _agent(tmp_path, outs, max_calls_per_step=cap)
    run = agent.run("Lis les fichiers " + ", ".join(names) + " et donne chaque montant")
    msgs = json.loads(llm.prompts[-1])["messages"]
    asked = sum(len(m.get("tool_calls") or []) for m in msgs if m.get("role") == "assistant")
    answered = sum(1 for m in msgs if m.get("role") == "tool")
    return {"written": n, "ran": len(run.steps), "in_history": asked, "tool_results": answered,
            "silently_dropped": n - answered, "prompt": llm.prompts[-1]}  # fmt: skip
