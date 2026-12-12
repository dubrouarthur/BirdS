"""The work loop's tools on the project's Atelier machine (birds/workshop/agent_tools.py) and the shell's guards
(birds/workshop/shellguard.py), docs/ATELIER.md « Outils de l'agent ». The two arms (``project``, ``qwen``): their
schemas, their refusals, then a whole journey of each on the real runner started locally (as
tests/test_workshop_workspace.py)."""

from __future__ import annotations

import json
import time

import pytest
from test_workshop_workspace import SECRET, TOKEN, _install, machine  # noqa: F401 - machine: the local runner fixture

from birds.harness import guard
from birds.web import codegit_web
from birds.workshop import agent_tools, shellguard
from birds.workshop.workspace import Target, Workspace, png_size

QWEN = {"run_shell_command", "read_file", "write_file", "edit", "glob", "grep_search", "list_directory", "todo_write",
        "task_stop", "project_output", "project_diff", "project_undo", "screenshot_page", "convert_document"}  # fmt: skip
PROJECT = {"project_files", "project_read", "project_search", "project_diff", "project_edit", "project_write",
           "project_delete", "project_move", "project_undo", "todo_write", "project_output", "project_run",
           "project_stop", "screenshot_page", "convert_document"}  # fmt: skip


@pytest.fixture(autouse=True)
def _read_first(monkeypatch):
    monkeypatch.delenv("BIRD_WORK_READ_FIRST", raising=False)
    monkeypatch.delenv("BIRD_WORK_TOOLSET", raising=False)


@pytest.fixture
def project(tmp_path):
    st = codegit_web.Store(tmp_path / "projects", SECRET)
    token, repo = st.new("Démo", {"kind": "bird"})
    repo.commit({"main.py": b"def total(xs):\n    return sum(xs)\n\nprint(total([1, 2, 3]))\n",
                 "README.md": b"# Demo\n"}, "Importe")  # fmt: skip
    return st, token, repo


def unreachable():
    raise AssertionError("no machine may be asked for this")


def build(project, arm, connect=unreachable, session="t" * 40):
    st, token, _ = project
    state, live = {}, {}
    ws = Workspace(connect, session=session, store=st, token=token, state=state.setdefault("atelier", {}))
    tools = {t.name: t for t in agent_tools.atelier_tools(st, token, ws, lang="fr", live=live, state=state, arm=arm)}
    return tools, ws, state, live


def call(tools, name, **args):
    out = tools[name].run(args)
    card = tools[name].after() if tools[name].after else {}
    return out, card


# ================================================================== the guards (no machine)


@pytest.mark.parametrize("command,background,refused", [
    ("npm run dev &", False, "amp"), ("npm run dev", False, None), ("a && b", False, None), ("cmd 2>&1", False, None),
    ('echo "&"', False, None), ("sleep 5", False, "sleep"), ("sleep 0.5", False, None),
    ("sleep 5 # intentional-sleep: the API's rate limit", False, None), ("x; sleep 3; y", False, "sleep"),
    ("pkill node", False, "kill"), ("echo pkill", False, None), ("grep 'pkill' notes.txt", False, None),
    ("a && pkill -f vite", False, "kill"), ("sudo killall node", False, "kill"), ("kill -9 -1", False, "kill"),
    ("kill 1234", False, None), ("npm install", True, "install_bg"), ("pip install pandas", True, "install_bg"),
    ("npm run dev", True, None), ("sleep 30", True, None), ("python3 -c 'import time; time.sleep(5)'", False, None),
])  # fmt: skip
def test_the_shell_guards_read_the_command_the_model_chose(command, background, refused):
    got = shellguard.refusal(command, background=background, lang="fr")
    if refused is None:
        assert got is None
    else:
        assert got == shellguard.TEXTS[refused]["fr"].format(n=got.split("« sleep ")[-1].split(" »")[0] if refused == "sleep" else "")
        assert shellguard.refusal(command, background=background, lang="en").startswith("Refused")


def test_a_long_output_keeps_its_start_and_mostly_its_end():
    text = "".join(f"line {i}\n" for i in range(10_000))
    cut, was = shellguard.cut(text, 30_000, "en")
    assert was and cut.startswith("line 0\n") and cut.endswith("line 9999\n") and "[OUTPUT TRUNCATED" in cut
    head, tail = cut.split("[OUTPUT TRUNCATED")
    assert 5_800 <= len(head) <= 6_100 and len(tail) > 23_900
    assert shellguard.cut("short") == ("short", False)
    assert shellguard.slow_hint(70_000, 120, "en").startswith("\nThis command took 70 s")
    assert shellguard.slow_hint(5_000, 120) == "" and shellguard.slow_hint(None, 120) == ""


# ================================================================== the arms (no machine)


def test_each_arm_offers_its_tools_with_strict_schemas(project):
    for arm, names in (("qwen", QWEN), ("project", PROJECT)):
        tools, _, _, live = build(project, arm)
        assert set(tools) == names, arm
        for t in tools.values():
            params = t.schema["function"]["parameters"]
            assert params["type"] == "object" and params["additionalProperties"] is False
            assert set(params["required"]) <= set(params["properties"]) and t.schema["function"]["description"]
        assert tools[("run_shell_command" if arm == "qwen" else "project_run")].risk == "exec"
        assert tools["screenshot_page"].label == "Capturer la page" and tools["screenshot_page"].info["atelier"]
        assert callable(live["bg_poll"]) and callable(live["bg_end"])
    qwen, _, _, live = build(project, "qwen")
    run = qwen["run_shell_command"].schema["function"]["parameters"]["properties"]
    assert run["timeout"]["maximum"] == 600_000 and "is_background" in run and "directory" in run
    assert live["examples"]["read_file"] == {"file_path": "src/app.py", "offset": 0, "limit": 200}
    # what the arm costs in the prompt (plan § 7.3, P6: ≤ 2 500 tokens of schemas, ≈ 4 characters a token)
    size = sum(len(json.dumps(t.schema, ensure_ascii=False)) for t in qwen.values())
    assert size / 4 < 2_500, size  # measured 12/12/2026: 7 993 characters, ≈ 1 998 tokens (with the task list)


def test_the_commands_say_the_network_the_machine_has(project):
    st, token, _ = project
    for arm, name in (("qwen", "run_shell_command"), ("project", "project_run")):
        today, _, _, _ = build(project, arm)
        assert agent_tools.REGISTRIES_ONLY in today[name].schema["function"]["description"]
        ws = Workspace(unreachable, session="t" * 40, store=st, token=token, state={})
        opened = {t.name: t for t in agent_tools.atelier_tools(st, token, ws, arm=arm, network="open")}
        text = opened[name].schema["function"]["description"]
        assert agent_tools.OPEN_NET in text and "registries only" not in text
        assert today["read_file" if arm == "qwen" else "project_read"].schema == \
            opened["read_file" if arm == "qwen" else "project_read"].schema  # fmt: skip


def test_the_arm_comes_from_the_deployment():
    assert agent_tools.toolset({}) == "project" and agent_tools.toolset({"BIRD_WORK_TOOLSET": "qwen"}) == "qwen"
    assert agent_tools.toolset({"BIRD_WORK_TOOLSET": "claude"}) == "project"


def test_the_qwen_arm_speaks_its_own_tool_names():
    text = ('[12 more lines after line 200. To read on: project_read {"path": "a.py", "from_line": 201}]\n'
            "Read it first with project_read, then change part of it with project_edit (or project_write).")
    got = agent_tools.qwen_text(text)
    assert 'read_file {"file_path": "a.py", "offset": 200}' in got and "project_" not in got
    assert "then change part of it with edit (or write_file)" in got
    assert agent_tools.qwen_text('project_read {"path": "a", "from_line": 3, "to_line": 7}') == \
        'read_file {"file_path": "a", "offset": 2, "limit": 5}'  # fmt: skip


def test_refusals_come_before_any_machine(project):
    tools, ws, _, _ = build(project, "qwen")
    for args in ({"command": "npm run dev &"}, {"command": "sleep 10"}, {"command": "pkill node"},
                 {"command": "npm install", "is_background": True}):  # fmt: skip
        with pytest.raises(guard.ToolError, match="Refusé"):
            tools["run_shell_command"].run(args)
    with pytest.raises(guard.ToolError, match="bad_target"):
        tools["screenshot_page"].run({})
    # no background task yet: the list says how to start one, without asking any machine
    out = tools["project_output"].run({})
    assert out.startswith("No background task in this turn") and "is_background: true" in out
    assert ws.stats["execs"] == 0


def test_the_qwen_file_tools_work_on_the_projects_git(project):
    tools, _, state, _ = build(project, "qwen")
    _, _, repo = project
    out, card = call(tools, "read_file", file_path="main.py")
    assert "def total(xs):" in out and "1\t" in out or "1 " in out
    with pytest.raises(guard.ToolError) as e:  # never read: refused, in the arm's words
        tools["write_file"].run({"file_path": "README.md", "content": "x"})
    assert "read_file" in str(e.value) and "project_read" not in str(e.value)
    out, card = call(tools, "edit", file_path="main.py", old_string="return sum(xs)", new_string="return sum(xs) or 0")
    assert repo.files_at(None)["main.py"].startswith(b"def total(xs):\n    return sum(xs) or 0")
    assert card["work"]["kind"] in ("edit", "write") and repo.commit_of(repo.ref()).subject == "Modifier main.py"
    out, _ = call(tools, "edit", file_path="src/new.py", old_string="", new_string="X = 1\n")
    assert repo.files_at(None)["src/new.py"] == b"X = 1\n"
    with pytest.raises(guard.ToolError, match="exact text"):
        tools["edit"].run({"file_path": "main.py", "old_string": "", "new_string": "y"})
    out, _ = call(tools, "glob", pattern="**/*.py")
    assert out.index("src/new.py") < out.index("main.py")  # the most recently changed first
    out, _ = call(tools, "grep_search", pattern=r"def \w+", glob="*.py")
    assert "main.py:1:" in out
    out, _ = call(tools, "list_directory", path="")
    assert "[DIR] src/ (1 files)" in out and "main.py (" in out and "machine only" in out
    out, card = call(tools, "todo_write", todos=[{"id": "1", "content": "Tester", "status": "completed"},
                                                  {"id": "2", "content": "Livrer", "status": "in_progress"}])
    assert state["todos"] == [{"id": "1", "text": "Tester", "status": "done"},
                              {"id": "2", "text": "Livrer", "status": "in_progress"}]  # fmt: skip


# ================================================================== a journey on the real runner


@pytest.fixture
def on_machine(machine, project):  # noqa: F811 - the fixture imported above
    def make(arm):
        session = "j" + str(time.monotonic_ns())[-12:]
        have = _install(machine, session)
        tools, ws, state, live = build(project, arm, lambda: Target(machine, TOKEN, machine=machine), session)
        return tools, ws, state, live, have

    return make


def test_the_qwen_arm_on_the_machine(on_machine, project):
    _, _, repo = project
    tools, ws, state, live, have = on_machine("qwen")
    out, card = call(tools, "run_shell_command", command="python3 main.py && python3 -c \"print('é' * 3)\" > out.txt")
    assert "Exit code: 0" in out and "\n6\n" in out and "Directory: project" in out
    assert card["widget"]["type"] == "terminal" and card["widget"]["files"] == ["out.txt"] and card["runner"]["remote"]
    assert "Fichiers du projet enregistrés" not in out and "Project files saved from the command (1): out.txt" in out
    assert state["last_run"]["ok"] and state["head"] == repo.ref() and repo.ref() in state["made"]
    # a failing command says so, the loop reads it
    out, _ = call(tools, "run_shell_command", command="python3 -c 'raise SystemExit(3)'")
    assert "Exit code: 3" in out and "The command failed" in out and state["last_run"]["ok"] is False
    # a figure the command draws reaches its card, from git's own bytes
    out, card = call(tools, "run_shell_command", command="python3 -c \"import zlib,struct\n"
                     "def c(t,d): return struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d))\n"
                     "open('fig.png','wb').write(b'\\x89PNG\\r\\n\\x1a\\n'+c(b'IHDR',struct.pack('>IIBBBBB',2,2,8,2,0,0,0))"
                     "+c(b'IDAT',zlib.compress(b'\\x00'+b'\\xff\\x00\\x00'*2+b'\\x00'+b'\\x00\\xff\\x00'*2))+c(b'IEND',b''))\"")  # fmt: skip
    assert card["widget"]["images"][0]["name"] == "fig.png" and card["widget"]["images"][0]["mime"] == "image/png"
    # a server in the background, read, pictured, stopped
    repo_files = dict(repo.files_at(None))
    repo_files["www/index.html"] = b"<!doctype html><title>Projet Bird</title><h1>Bonjour</h1>"
    repo.commit(repo_files, "Page")
    out, card = call(tools, "run_shell_command", command="python3 -m http.server 8790 --bind 127.0.0.1 -d www",
                     is_background=True)  # fmt: skip
    tid = card["work"]["id"]
    assert f"started in the background as task {tid}" in out and card["widget"]["bg"]["status"] == "running"
    assert 'task_stop {"task_id": "' + tid + '"}' in out
    out, _ = call(tools, "run_shell_command", command="python3 -c \"import urllib.request as u, time\n"
                  "for i in range(30):\n  try: print(u.build_opener(u.ProxyHandler({})).open('http://127.0.0.1:8790/').status); break\n"
                  "  except Exception: time.sleep(0.2)\"")  # fmt: skip
    assert "200" in out
    out, _ = call(tools, "project_output", id=tid, wait_s=2)
    assert f"Task {tid}" in out and "running" in out
    # without an id: the turn's background tasks, their states read again from the machine
    out, _ = call(tools, "project_output")
    assert out.startswith("Background tasks of this turn (1 running):") and f"- Task {tid} (`python3 -m http.server" in out
    if have["shot"]:
        out, card = call(tools, "screenshot_page", url="http://127.0.0.1:8790/", width=360)
        img = card["widget"]["images"][0]
        assert "360×740 px" in out and "« Projet Bird »" in out and img["mime"] == "image/png"
        import base64

        assert png_size(base64.b64decode(img["data"])) == (360, 740)
    assert live["bg_poll"]() == []  # still running: nothing to tell
    out, card = call(tools, "task_stop", task_id=tid)
    assert f"Task {tid}" in out and card["work"]["kind"] == "bg_stop" and ws.running_task() == ""
    if have["convert"]:
        out, card = call(tools, "convert_document", source="README.md", output="README.html")
        assert "Converted with pandoc: README.html" in out and b"<h1" in repo.files_at(None)["README.html"]


def test_the_project_arm_on_the_machine(on_machine, project):
    _, _, repo = project
    tools, ws, state, live, _ = on_machine("project")
    out, card = call(tools, "project_run", command="python3 main.py", timeout_s=30)
    assert "Exit code: 0" in out and "6" in out and card["work"] == {"kind": "run", "ok": True, "exit": 0}
    out, card = call(tools, "project_run", command="python3 -m http.server 8791 --bind 127.0.0.1", background=True)
    tid = card["work"]["id"]
    assert 'project_stop {"id": "' + tid + '"}' in out
    out, _ = call(tools, "project_stop", id=tid)
    assert "stopped" in out or "finished" in out
    out, _ = call(tools, "project_output")
    assert out.startswith("Background tasks of this turn (0 running):") and f"- Task {tid}" in out
    # the turn's end: nothing left running, the cards follow
    live["bg_end"]([])
    assert ws.running_task() == ""


def test_files_a_command_wrote_but_could_not_be_saved_are_said(on_machine, project):
    # seen live 12/12/2026: a harvest that failed after the command was silent, the files stayed on the machine and
    # the model believed them saved
    _, _, repo = project
    tools, ws, _, _, _ = on_machine("qwen")
    out, _ = call(tools, "run_shell_command", command="echo [] > ../.bird/manifest.json && echo ok > kept.txt")
    assert "Exit code: 0" in out and "could not be saved to the project (AttributeError" in out
    assert "BIRD-SYNC" not in out and "kept.txt" not in repo.files_at(None)
