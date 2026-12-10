"""The tool loop, reliable and visible (unsloth2 lot A, 10/12/2026): the repeat guard decides call by call, calls past
the per-step cap get a short result instead of silence, and the page learns which tool is being written before its
step starts. Scripted model, no network (tests/tool_loop_scenarios.py is the measured set)."""

import json

import pytest

from birds.harness import repair, toolerrors
from birds.harness.agent import OVER_CAP, AnswerStream
from tests import tool_loop_scenarios as S

# ------------------------------------------------------------------ A1: the repeat guard, call by call


@pytest.mark.parametrize("name,kind,fn", S.SCENARIOS, ids=[s[0] for s in S.SCENARIOS])
def test_the_fixed_scenarios(tmp_path, name, kind, fn):
    got = fn(tmp_path)
    assert got["ran"] == got["expected"], got
    if kind == "legit":
        # only the repeated a.txt of the mixed generation is refused; b.txt of the same generation runs
        assert got["refused"] == (1 if name == "mixed_batch" else 0), got
    else:
        assert got["refused"] >= 1 and got["stop"] in ("answer", "loop"), got


def test_a_true_repeat_still_ends_in_loop_after_its_reminder(tmp_path):
    agent, llm = S._agent(tmp_path, [S.call("web_search", query="x")] * 5)
    run = agent.run("Search x")
    assert run.stop_reason == "loop" and len(run.steps) == 1
    assert S.DUP in json.loads(llm.prompts[2])["messages"][-1]["content"]


def test_a_repeated_test_run_without_a_change_in_between_is_refused(tmp_path):
    (tmp_path / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    outs = [S.call("project_run", command="pytest -q"), S.call("project_run", command="pytest -q"), "Échec."]
    agent, llm = S._agent(tmp_path, outs, extras=S.project(tmp_path))
    run = agent.run("Lance les tests")
    assert [s.tool for s in run.steps] == ["project_run"] and S.DUP in S._tool_messages(llm)[-1]
    # the console tool stays offered: after a change, the same test is new work again
    assert "project_run" in json.loads(llm.prompts[-1])["tools"]


def test_the_mixed_generation_withdraws_only_the_repeated_tool(tmp_path):
    (tmp_path / "a.txt").write_text("alpha\n")
    outs = [S.call("web_search", query="alpha"),
            S.call("web_search", query="alpha") + S.call("read_file", path="a.txt"), "ok"]  # fmt: skip
    agent, llm = S._agent(tmp_path, outs)
    run = agent.run("Cherche alpha et lis a.txt")
    assert [s.tool for s in run.steps] == ["web_search", "read_file"]
    tools = json.loads(llm.prompts[-1])["tools"]
    assert "web_search" not in tools and "read_file" in tools
    msgs = json.loads(llm.prompts[-1])["messages"]
    assert [m["role"] for m in msgs[-3:]] == ["assistant", "tool", "tool"]  # one result per call, in order
    assert S.DUP in msgs[-2]["content"] and "alpha" in msgs[-1]["content"]


def test_canonical_keeps_code_commands_and_paths_exact():
    c = repair.canonical
    assert c("run_python", {"code": 'print("A")'}) != c("run_python", {"code": 'print("a")'})
    one, two = "for i in x:\n    f(i)\n    g(i)", "for i in x:\n    f(i)\ng(i)"
    assert c("run_python", {"code": one}) != c("run_python", {"code": two})
    assert c("run_command", {"command": "ls Docs"}) != c("run_command", {"command": "ls docs"})
    assert c("read_file", {"path": "Notes.txt"}) != c("read_file", {"path": "notes.txt"})
    assert c("project_edit", {"path": "a.py", "search": "x  = 1", "replace": "x = 1"}) != c(
        "project_edit", {"path": "a.py", "search": "x = 1", "replace": "x = 1"})
    # a query, a name, a place: still the same call up to case and spacing
    assert c("web_search", {"query": "Taux  livret A"}) == c("web_search", {"query": "taux livret a"})
    assert c("get_weather", {"place": "Paris"}) == c("get_weather", {"place": "paris "})
    assert c("read_file", {"path": "canvas/kit.css"}) == c("read_file", {"path": "./kit.css"})
    assert c("run_python", {"code": "print(1)\n"}) == c("run_python", {"code": "print(1)"})


def test_a_passing_failure_never_counts_as_done():
    assert toolerrors.transient("the search service could not be reached (ReadTimeout)")
    assert toolerrors.transient("anything", {"code": "tool_timeout"})
    assert toolerrors.transient("x", {"code": "tool_busy"})
    assert not toolerrors.transient("x", {"code": "tool_not_found"})
    assert not toolerrors.transient("x", {"code": "page_scanned"})
    assert not toolerrors.transient("invalid arguments for read_page (url): 'url' is a required property")
    assert not toolerrors.transient("file not found: a.txt")
    assert not toolerrors.transient(None) and not toolerrors.transient("")


# ------------------------------------------------------------------ A2: calls past the cap are never silent


@pytest.mark.parametrize("cap,n", [(6, 9), (3, 5)], ids=["35B", "4B"])
def test_calls_past_the_cap_get_a_short_result(tmp_path, cap, n):
    got = S.over_cap(tmp_path, cap, n)
    assert got["ran"] == cap and got["in_history"] == got["tool_results"] == n and got["silently_dropped"] == 0
    msgs = json.loads(got["prompt"])["messages"]
    tools = [m["content"] for m in msgs if m["role"] == "tool"]
    assert all(t == OVER_CAP["fr"].format(n=cap, name="read_file") for t in tools[cap:])
    assert "Note 1" in tools[0] and not any("Note" in t for t in tools[cap:])  # nothing of a call never run


def test_the_cap_result_follows_the_conversation_language(tmp_path):
    for i in range(3):
        (tmp_path / f"n{i}.txt").write_text(f"n{i}")
    outs = ["".join(S.call("read_file", path=f"n{i}.txt") for i in range(3)), "Done."]
    agent, llm = S._agent(tmp_path, outs, max_calls_per_step=2)
    agent.run("Read the files n0.txt, n1.txt and n2.txt please", lang="en")
    assert S._tool_messages(llm)[-1] == OVER_CAP["en"].format(n=2, name="read_file")
    assert "Call read_file again" in OVER_CAP["en"].format(n=2, name="read_file") and "Rappelle read_file" in OVER_CAP["fr"].format(n=2, name="read_file")


# ------------------------------------------------------------------ A3: the call being written, by its name only


def _stream(text, names=("make_document", "web_search"), chunk=5, clock=None):
    got, shown = [], []
    s = AnswerStream(shown.append, False, pending=lambda tool, n: got.append((tool, n)), names=frozenset(names))
    for i in range(0, len(text), chunk):
        if clock is not None:
            clock[0] += 0.3
        s.feed(text[i : i + chunk])
    s.finish()
    return got, "".join(shown)


def test_the_name_goes_out_once_whole_never_the_arguments(monkeypatch):
    import birds.harness.agent as A

    clock = [100.0]
    monkeypatch.setattr(A.time, "monotonic", lambda: clock[0])
    text = "Voici.\n" + S.call("make_document", title="Plan secret", sections=[{"heading": "H", "content": "x" * 400}])
    got, shown = _stream(text, clock=clock)
    assert shown == "Voici.\n" and got and {t for t, _ in got} == {"make_document"}
    sizes = [n for _, n in got]
    assert sizes == sorted(sizes) and sizes[-1] > 400  # the size grows; the last is the whole call's arguments
    for tool, n in got:  # only a declared name and a number ever leave the stream
        assert isinstance(n, int) and "<" not in tool and "Plan" not in tool


def test_updates_are_throttled_to_a_quarter_second(monkeypatch):
    import birds.harness.agent as A

    clock = [0.0]
    monkeypatch.setattr(A.time, "monotonic", lambda: clock[0])
    got = []
    s = AnswerStream(lambda _: None, False, pending=lambda t, n: got.append(n), names=frozenset({"run_python"}))
    s.feed("<tool_call>\n<function=run_python>\n<parameter=code>\n")
    for _ in range(40):  # 40 chunks in 0.4 s: two updates, not forty
        clock[0] += 0.01
        s.feed("x = 1\n")
    assert len(got) == 2


def test_an_undeclared_name_or_a_partial_one_says_nothing():
    got, _ = _stream(S.call("send_money", to="x"))
    assert got == []
    got = []
    s = AnswerStream(lambda _: None, False, pending=lambda t, n: got.append(t), names=frozenset({"make_document"}))
    s.feed("<tool_call>\n<function=make_docu")
    assert got == []
    s.feed("ment>\n")
    assert got == ["make_document"]


def test_a_json_call_and_a_second_call_of_the_same_generation(monkeypatch):
    import birds.harness.agent as A

    clock = [0.0]
    monkeypatch.setattr(A.time, "monotonic", lambda: clock[0])
    got = []
    s = AnswerStream(lambda _: None, False, pending=lambda t, n: got.append(t),
                     names=frozenset({"web_search", "make_document"}))  # fmt: skip
    s.feed('<tool_call>\n{"name": "web_search", "arguments": {"query": "x"}}\n</tool_call>\n')
    s.feed(S.call("make_document", title="T"))
    assert got == ["web_search", "make_document"]


def test_no_hook_no_work():
    s = AnswerStream(lambda _: None, False)
    s.feed(S.call("make_document", title="T"))
    s.finish()
    assert s.state == "tool"


def test_the_page_gets_step_pending_before_the_step_and_never_markup():
    from fastapi.testclient import TestClient

    from tests.test_web import _tool_call, chat, harness_app

    doc = _tool_call("make_document", title="Plan de formation",
                     sections=[{"heading": "Objectifs", "content": " ".join(f"Point {i} du programme." for i in range(40))}])  # fmt: skip
    app, _ = harness_app([doc, "Voici le document."])
    with TestClient(app) as client:
        events = chat(client, "Rédige un plan de formation en document Word")
    pend = [e for e in events if e["type"] == "step_pending"]
    steps = [e for e in events if e["type"] == "step"]
    assert pend and steps and events.index(pend[0]) < events.index(steps[0])
    assert {e["tool"] for e in pend} == {"make_document"} and pend[0]["index"] == steps[0]["index"]
    assert all(set(e) == {"type", "index", "tool", "chars"} and isinstance(e["chars"], int) for e in pend)
    assert not any("<" in json.dumps(e) or "Point" in json.dumps(e) for e in pend)
